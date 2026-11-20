"""Stáhne veřejné novinky a uloží jen ověřený seznam.

Platný prázdný seznam nahradí místní evidenci. Záložní kopie se vrátí jen
tehdy, když souhlasí s uloženým pořadím a otiskem.

Volání samo nic nespouští, neotevírá okno a nezapisuje do databáze.
Při chybě sítě nebo neplatných datech vrátí poslední platný místní stav.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import ssl
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

FORMAT_INDEX = "manazer-bozp-novinky-index"
FORMAT_REVIEW = "manazer-bozp-novinky-prehled"
FORMAT_STATE = "manazer-bozp-novinky-local-state"
FORMAT_READ = "manazer-bozp-novinky-precteno"
FORMAT_VERSION = 1
FEED_ID = "manazer-bozp-novinky"
FEED_INDEX_URL = "https://jindravlada.github.io/manazer-bozp-novinky/index.json"
ALLOWED_HOST = "jindravlada.github.io"
ALLOWED_PREFIX = "/manazer-bozp-novinky/"
AI_NOTICE = (
    "Tento přehled byl vytvořen pomocí umělé inteligence. "
    "Může obsahovat nepřesnosti nebo opomenutí. "
    "Před použitím informací v praxi ověřte jejich správnost a aktuálnost "
    "v oficiálních zdrojích."
)
CATEGORIES = frozenset(
    {
        "pravni_predpis",
        "metodicky_pokyn",
        "kontrolni_cinnost",
        "technicka_norma",
        "evropsky_predpis",
        "ostatni",
    }
)
WEEK_ID_PATTERN = re.compile(r"20\d{2}-W(?:0[1-9]|[1-4]\d|5[0-3])")
HOST_PATTERN = re.compile(
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+"
)
SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")
MAX_INDEX_BYTES = 65_536
MAX_REVIEW_BYTES = 262_144
MAX_REVIEWS = 104
MAX_ITEMS = 30
MAX_SEQUENCE = 100_000
MAX_SEQUENCE_STEP = 520
MAX_VALIDITY_DAYS = 120
MAX_FUTURE_DAYS = 2
MAX_ISSUE_LAG_DAYS = 14
TRANSPORT_PRODUCTION = "production"
TRANSPORT_LOOPBACK = "loopback"
ENV_MISTNI_ZDROJ = "MANAZER_BOZP_NOVINKY_ZDROJ"
_MISTNI_SOUBOR = re.compile(
    r"index\.json|prehledy/20\d{2}-W(?:0[1-9]|[1-4]\d|5[0-3])\.json"
)
STAV_ULOZENO = "ulozeno"
STAV_BEZE_ZMENY = "beze_zmeny"
STAV_ZACHOVAN = "zachovan_stav"


class PrijemError(Exception):
    """Příjem nelze dokončit. Uložená kopie se nemá měnit."""


class OvereniError(PrijemError):
    """Data neodpovídají veřejnému formátu nebo otisku."""


class SitError(PrijemError):
    """Server novinek je nedostupný nebo odpověď nelze přijmout."""


@dataclass(frozen=True)
class Vysledek:
    stav: str
    tydny: tuple[str, ...]
    duvod: str = ""


@dataclass(frozen=True)
class _Odkaz:
    week_id: str
    issued_at: date
    period_start: date
    period_end: date
    file: str
    sha256: str


@dataclass(frozen=True)
class _Seznam:
    sequence: int
    issued_at: date
    expires_at: date
    reviews: tuple[_Odkaz, ...]
    sha256: str
    raw: bytes


def distribuovana_aplikace() -> bool:
    """AppImage a zmrazená instalace. Vývojový běh ze zdrojů sem nepatří."""
    if getattr(sys, "frozen", False):
        return True
    return bool(os.environ.get("APPIMAGE") or os.environ.get("APPDIR"))


def mistni_zdroj() -> Path | None:
    """Složka místo GitHub Pages. V distribuované aplikaci se proměnná ignoruje."""
    if distribuovana_aplikace():
        return None
    raw = os.environ.get(ENV_MISTNI_ZDROJ, "").strip()
    if not raw:
        return None
    path = Path(raw)
    if path.is_symlink() or not path.is_dir():
        raise SitError("místní zdroj novinek není dostupná složka")
    return path


def prijmi(
    uloziste: Path,
    *,
    url: str = FEED_INDEX_URL,
    today: date | None = None,
    timeout: float = 8.0,
    transport: str = TRANSPORT_PRODUCTION,
) -> Vysledek:
    """Stáhne jen chybějící týdny. Při chybě vrátí dosavadní platné týdny."""
    den = today or date.today()
    try:
        if transport == TRANSPORT_PRODUCTION and url == FEED_INDEX_URL:
            zdroj = mistni_zdroj()
            if zdroj is not None:
                return _prijmi_ze_slozky(Path(uloziste), zdroj, den)
        return _prijmi(Path(uloziste), url, den, timeout, transport)
    except PrijemError as exc:
        return Vysledek(STAV_ZACHOVAN, _platne_tydny(Path(uloziste)), str(exc))


def nacti(uloziste: Path, *, today: date | None = None) -> Vysledek:
    """Přečte místní kopii. Na síť se nepřipojuje."""
    tydny = _platne_tydny(Path(uloziste))
    return Vysledek(STAV_BEZE_ZMENY, tydny)


@dataclass(frozen=True)
class Polozka:
    id: str
    category: str
    title: str
    text: str
    source_name: str
    source_url: str
    published_at: str
    effective_at: str | None
    practical_meaning: str
    recommendation: str


@dataclass(frozen=True)
class Prehled:
    week_id: str
    issued_at: str
    period_start: str
    period_end: str
    status: str
    summary: str
    ai_notice: str
    content_markdown: str
    items: tuple[Polozka, ...]


_FIKTIVNI_DOKLAD = "fiktivn"


def je_fiktivni_prehled(prehled: Prehled) -> bool:
    """Zkušební přehled prozrazuje vlastní text, ne číslo týdne."""
    texty = [prehled.summary, prehled.content_markdown]
    for polozka in prehled.items:
        texty.extend(
            (
                polozka.title,
                polozka.text,
                polozka.source_name,
                polozka.practical_meaning,
                polozka.recommendation,
            )
        )
    return any(_FIKTIVNI_DOKLAD in text.casefold() for text in texty)


def viditelne_prehledy(prehledy: tuple[Prehled, ...]) -> tuple[Prehled, ...]:
    """Fiktivní zkušební text se neukazuje a nepočítá se jako nepřečtený."""
    return tuple(item for item in prehledy if not je_fiktivni_prehled(item))


def nacti_prehledy(uloziste: Path) -> tuple[Prehled, ...]:
    """Vrátí platné místní přehledy od nejnovějšího. Na síť se nepřipojuje."""
    strom = _nacti_platny_strom(Path(uloziste))
    if strom is None or "index.json" not in strom:
        return ()
    try:
        seznam = _over_seznam(strom["index.json"])
        prehledy = tuple(_sestav_prehled(strom[odkaz.file], odkaz) for odkaz in seznam.reviews)
    except (PrijemError, KeyError):
        return ()
    return tuple(sorted(prehledy, key=lambda item: item.week_id, reverse=True))


def prectene_tydny(uloziste: Path) -> frozenset[str]:
    """Vrátí týdny, které už uživatel otevřel. Poškozený soubor se bere jako prázdný."""
    path = Path(uloziste) / "precteno.json"
    if not path.is_file() or path.is_symlink():
        return frozenset()
    try:
        obj = _objekt(_json(path.read_bytes()), {"format", "format_version", "weeks"})
        _verze(obj["format_version"])
    except PrijemError:
        return frozenset()
    if obj["format"] != FORMAT_READ or type(obj["weeks"]) is not list:
        return frozenset()
    weeks = []
    for week_id in obj["weeks"]:
        if type(week_id) is str and WEEK_ID_PATTERN.fullmatch(week_id) is not None:
            weeks.append(week_id)
    return frozenset(weeks)


def oznac_precteno(uloziste: Path, week_id: str) -> None:
    """Zapamatuje přečtený týden mimo stažené přehledy."""
    if type(week_id) is not str or WEEK_ID_PATTERN.fullmatch(week_id) is None:
        raise OvereniError("neplatný identifikátor týdne")
    root = Path(uloziste)
    if root.is_symlink():
        raise PrijemError("úložiště je symbolický odkaz")
    weeks = set(prectene_tydny(root))
    weeks.add(week_id)
    payload = {
        "format": FORMAT_READ,
        "format_version": FORMAT_VERSION,
        "weeks": sorted(weeks),
    }
    root.mkdir(parents=True, exist_ok=True)
    _zapis(
        root / "precteno.json",
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8") + b"\n",
    )


def _prijmi(root: Path, url: str, den: date, timeout: float, transport: str) -> Vysledek:
    _kontrola_adresy(url, transport)

    def _index() -> bytes:
        return _stahni(url, transport, timeout, MAX_INDEX_BYTES)

    def _soubor(odkaz: _Odkaz) -> bytes:
        review_url = _sousedni_adresa(url, odkaz.file)
        _kontrola_adresy(review_url, transport)
        return _stahni(review_url, transport, timeout, MAX_REVIEW_BYTES)

    return _zpracuj(root, den, _index, _soubor)


def _prijmi_ze_slozky(root: Path, zdroj: Path, den: date) -> Vysledek:
    def _index() -> bytes:
        return _cti_soubor_zdroje(zdroj, "index.json", MAX_INDEX_BYTES)

    def _soubor(odkaz: _Odkaz) -> bytes:
        return _cti_soubor_zdroje(zdroj, odkaz.file, MAX_REVIEW_BYTES)

    return _zpracuj(root, den, _index, _soubor)


def _zpracuj(root: Path, den: date, index_loader, file_loader) -> Vysledek:
    index_raw = index_loader()
    seznam = _over_seznam(index_raw)
    _vyzaduj_platnost(seznam, den)
    _kontrola_poradi(root, seznam)
    lokalni = _nacti_platny_strom(root)
    soubory: dict[str, bytes] = {}
    for odkaz in seznam.reviews:
        ulozeny = None if lokalni is None else lokalni.get(odkaz.file)
        if ulozeny is not None and hashlib.sha256(ulozeny).hexdigest() == odkaz.sha256:
            soubory[odkaz.file] = ulozeny
            continue
        raw = file_loader(odkaz)
        if hashlib.sha256(raw).hexdigest() != odkaz.sha256:
            raise OvereniError("otisk týdenního přehledu nesouhlasí")
        _over_prehled(raw, odkaz)
        soubory[odkaz.file] = raw
    stejne = lokalni is not None and lokalni.get("index.json") == seznam.raw and all(
        lokalni.get(name) == raw for name, raw in soubory.items()
    )
    if stejne:
        return Vysledek(STAV_BEZE_ZMENY, tuple(odkaz.week_id for odkaz in seznam.reviews))
    _uloz(root, seznam, soubory)
    return Vysledek(STAV_ULOZENO, tuple(odkaz.week_id for odkaz in seznam.reviews))


def _cti_soubor_zdroje(zdroj: Path, relative: str, limit: int) -> bytes:
    if zdroj.is_symlink() or not zdroj.is_dir():
        raise SitError("místní zdroj novinek není dostupná složka")
    if _MISTNI_SOUBOR.fullmatch(relative) is None or ".." in relative.split("/"):
        raise SitError("nepovolená cesta místního zdroje")
    current = zdroj
    for part in relative.split("/"):
        current = current / part
        if current.is_symlink():
            raise SitError("místní zdroj nesmí být symbolický odkaz")
    if not current.is_file():
        raise SitError("soubor místního zdroje chybí")
    if current.stat().st_size > limit:
        raise SitError("odpověď překračuje povolenou velikost")
    data = current.read_bytes()
    if len(data) > limit:
        raise SitError("odpověď překračuje povolenou velikost")
    return data


def _over_seznam(data: bytes) -> _Seznam:
    obj = _objekt(
        _json(data),
        {"format", "format_version", "feed", "sequence", "issued_at", "expires_at", "reviews"},
    )
    if obj["format"] != FORMAT_INDEX or obj["feed"] != FEED_ID:
        raise OvereniError("neznámý seznam")
    _verze(obj["format_version"])
    sequence = _poradi(obj["sequence"])
    issued_at = _datum(obj["issued_at"], "issued_at")
    expires_at = _datum(obj["expires_at"], "expires_at")
    validity = (expires_at - issued_at).days
    if validity < 1 or validity > MAX_VALIDITY_DAYS:
        raise OvereniError("doba platnosti seznamu je mimo povolený rozsah")
    reviews_value = obj["reviews"]
    if type(reviews_value) is not list or len(reviews_value) > MAX_REVIEWS:
        raise OvereniError("neplatný seznam přehledů")
    reviews = tuple(_odkaz(item) for item in reviews_value)
    ids = [item.week_id for item in reviews]
    if len(ids) != len(set(ids)) or ids != sorted(ids):
        raise OvereniError("přehledy nejsou jednoznačně seřazené")
    if reviews and issued_at < max(item.issued_at for item in reviews):
        raise OvereniError("seznam je starší než některý přehled")
    return _Seznam(sequence, issued_at, expires_at, reviews, hashlib.sha256(data).hexdigest(), data)


def _vyzaduj_platnost(seznam: _Seznam, den: date) -> None:
    if seznam.issued_at > den + timedelta(days=MAX_FUTURE_DAYS):
        raise OvereniError("datum vydání je v budoucnosti")
    if seznam.expires_at < den:
        raise OvereniError("seznamu vypršela platnost")


def _odkaz(value: object) -> _Odkaz:
    obj = _objekt(value, {"id", "issued_at", "period_start", "period_end", "file", "sha256"})
    week_id = _tyden(obj["id"])
    issued_at = _datum(obj["issued_at"], "issued_at")
    start = _datum(obj["period_start"], "period_start")
    end = _datum(obj["period_end"], "period_end")
    _iso_tyden(week_id, start, end)
    file_name = f"prehledy/{week_id}.json"
    if obj["file"] != file_name:
        raise OvereniError("nepovolená cesta souboru")
    digest = obj["sha256"]
    if type(digest) is not str or SHA256_PATTERN.fullmatch(digest) is None:
        raise OvereniError("neplatný otisk souboru")
    if issued_at < end or issued_at > end + timedelta(days=MAX_ISSUE_LAG_DAYS):
        raise OvereniError("datum vydání neodpovídá sledovanému období")
    return _Odkaz(week_id, issued_at, start, end, file_name, digest)


def _sestav_prehled(data: bytes, odkaz: _Odkaz) -> Prehled:
    _over_prehled(data, odkaz)
    obj = _json(data)
    if type(obj) is not dict:
        raise OvereniError("přehled musí být objekt")
    items = tuple(_polozka_z_objektu(item) for item in obj["items"])
    markdown = obj.get("content_markdown") or ""
    summary = obj.get("summary") or ""
    return Prehled(
        week_id=odkaz.week_id,
        issued_at=str(obj["issued_at"]),
        period_start=str(obj["period"]["start"]),
        period_end=str(obj["period"]["end"]),
        status=str(obj["status"]),
        summary=str(summary),
        ai_notice=str(obj["ai_notice"]),
        content_markdown=str(markdown),
        items=items,
    )


def _polozka_z_objektu(value: object) -> Polozka:
    if type(value) is not dict:
        raise OvereniError("očekáván objekt JSON")
    source = value["source"]
    if type(source) is not dict:
        raise OvereniError("očekáván objekt JSON")
    effective = value["effective_at"]
    return Polozka(
        id=str(value["id"]),
        category=str(value["category"]),
        title=str(value["title"]),
        text=str(value["text"]),
        source_name=str(source["name"]),
        source_url=str(source["url"]),
        published_at=str(source["published_at"]),
        effective_at=None if effective is None else str(effective),
        practical_meaning=str(value["practical_meaning"]),
        recommendation=str(value["recommendation"]),
    )


def _over_prehled(data: bytes, odkaz: _Odkaz) -> None:
    value = _json(data)
    if type(value) is not dict:
        raise OvereniError("přehled musí být objekt")
    status = value.get("status")
    required = {
        "format",
        "format_version",
        "id",
        "issued_at",
        "period",
        "status",
        "ai_notice",
        "items",
    }
    if status == "bez_podstatnych_novinek":
        required.add("summary")
    elif status != "novinky":
        raise OvereniError("neznámý stav přehledu")
    obj = _objekt(value, required, optional={"content_markdown"})
    if obj["format"] != FORMAT_REVIEW:
        raise OvereniError("neznámý druh přehledu")
    _verze(obj["format_version"])
    if _tyden(obj["id"]) != odkaz.week_id:
        raise OvereniError("týdenní soubor neodpovídá seznamu")
    if _datum(obj["issued_at"], "issued_at") != odkaz.issued_at:
        raise OvereniError("týdenní soubor neodpovídá seznamu")
    period = _objekt(obj["period"], {"start", "end"})
    if (
        _datum(period["start"], "period.start") != odkaz.period_start
        or _datum(period["end"], "period.end") != odkaz.period_end
    ):
        raise OvereniError("týdenní soubor neodpovídá seznamu")
    if obj["ai_notice"] != AI_NOTICE:
        raise OvereniError("chybí povinné upozornění na zpracování AI")
    markdown = obj.get("content_markdown")
    if markdown is not None:
        _text(markdown, 20_000, True, "content_markdown")
        _bez_aktivniho_obsahu(markdown)
    items = obj["items"]
    if type(items) is not list:
        raise OvereniError("items musí být seznam")
    if status == "bez_podstatnych_novinek":
        if items:
            raise OvereniError("prázdný týden nesmí obsahovat položky")
        _text(obj["summary"], 1000, True, "summary")
        return
    if not items or len(items) > MAX_ITEMS:
        raise OvereniError("počet položek je mimo povolený rozsah")
    seen: set[str] = set()
    for item in items:
        item_id = _polozka(item, odkaz)
        if item_id in seen:
            raise OvereniError("duplicitní identifikátor položky")
        seen.add(item_id)
        if markdown is not None and item["title"] not in markdown:
            raise OvereniError("strukturovaný text není v původním přehledu")


def _polozka(value: object, odkaz: _Odkaz) -> str:
    obj = _objekt(
        value,
        {
            "id",
            "category",
            "title",
            "text",
            "source",
            "effective_at",
            "practical_meaning",
            "recommendation",
        },
    )
    item_id = obj["id"]
    if type(item_id) is not str or not re.fullmatch(rf"{odkaz.week_id}-\d{{3}}", item_id):
        raise OvereniError("neplatný identifikátor položky")
    if obj["category"] not in CATEGORIES:
        raise OvereniError("neznámá kategorie")
    _text(obj["title"], 180, False, "title")
    _text(obj["text"], 4000, True, "text")
    _text(obj["practical_meaning"], 1500, True, "practical_meaning")
    _text(obj["recommendation"], 1500, True, "recommendation")
    source = _objekt(obj["source"], {"name", "url", "published_at"})
    _text(source["name"], 200, False, "source.name")
    _https(source["url"])
    published = _datum(source["published_at"], "source.published_at")
    if published < odkaz.period_start or published > odkaz.period_end:
        raise OvereniError("datum zveřejnění zdroje je mimo sledované období")
    if obj["effective_at"] is not None:
        effective = _datum(obj["effective_at"], "effective_at")
        if abs((effective - odkaz.issued_at).days) > 365 * 20:
            raise OvereniError("datum účinnosti je mimo povolený rozsah")
    return item_id


def _kontrola_poradi(root: Path, seznam: _Seznam) -> None:
    stav = _precti_stav(root / "stav.json")
    if stav is None:
        return
    sequence, digest = stav
    if seznam.sequence < sequence:
        raise OvereniError("odmítnut starší přehled")
    if seznam.sequence == sequence and seznam.sha256 != digest:
        raise OvereniError("stejné pořadí má jiný obsah")
    if seznam.sequence > sequence + MAX_SEQUENCE_STEP:
        raise OvereniError("skok pořadového čísla je příliš velký")


def _adresar_sedi(directory: Path, stav: tuple[int, str] | None) -> bool:
    """Platná kopie má shodný stav, index i otisky a neobsahuje symbolický odkaz."""
    if stav is None or not directory.is_dir() or directory.is_symlink():
        return False
    try:
        index_path = directory / "index.json"
        if not index_path.is_file() or index_path.is_symlink():
            return False
        index_raw = index_path.read_bytes()
        if hashlib.sha256(index_raw).hexdigest() != stav[1]:
            return False
        seznam = _over_seznam(index_raw)
        if seznam.sequence != stav[0]:
            return False
        for odkaz in seznam.reviews:
            path = directory / odkaz.file
            if not path.is_file() or path.is_symlink():
                return False
            if hashlib.sha256(path.read_bytes()).hexdigest() != odkaz.sha256:
                return False
    except (PrijemError, OSError):
        return False
    return True


def _smaz_bezpecne(path: Path) -> None:
    if path.is_symlink():
        return
    if path.exists():
        shutil.rmtree(path)


def _opravit_nedokoncenou(root: Path) -> None:
    """Vrátí poslední kopii, která sedí se stavem. Hotovou aktuální kopii nemění."""
    if root.is_symlink() or not root.is_dir():
        return
    current = root / "current"
    previous = root / "previous"
    staging = root / ".staging"
    if current.is_symlink() or previous.is_symlink():
        return
    stav = _precti_stav(root / "stav.json")
    if _adresar_sedi(current, stav):
        _smaz_bezpecne(staging)
        return
    if not _adresar_sedi(previous, stav):
        return
    broken = root / ".nedokoncene"
    try:
        _smaz_bezpecne(broken)
        if current.exists():
            os.replace(current, broken)
        os.replace(previous, current)
    except OSError:
        return
    _smaz_bezpecne(broken)
    _smaz_bezpecne(staging)


def _uloz(root: Path, seznam: _Seznam, soubory: dict[str, bytes]) -> None:
    if root.is_symlink():
        raise PrijemError("úložiště je symbolický odkaz")
    root.mkdir(parents=True, exist_ok=True)
    staging = root / ".staging"
    if staging.is_symlink():
        raise PrijemError("dočasná složka je symbolický odkaz")
    _smaz_bezpecne(staging)
    current = root / "current"
    previous = root / "previous"
    if previous.is_symlink():
        raise PrijemError("záložní kopie je symbolický odkaz")
    if current.is_symlink():
        raise PrijemError("aktuální kopie je symbolický odkaz")
    vymeneno = False
    try:
        (staging / "prehledy").mkdir(parents=True)
        _zapis(staging / "index.json", seznam.raw)
        for name, raw in soubory.items():
            _zapis(staging / name, raw)
        _smaz_bezpecne(previous)
        if current.exists():
            os.replace(current, previous)
        os.replace(staging, current)
        vymeneno = True
        _zapis(root / "stav.json", _stav_bytes(seznam.sequence, seznam.sha256))
    except OSError as exc:
        _opravit_nedokoncenou(root)
        if vymeneno and not _adresar_sedi(current, _precti_stav(root / "stav.json")):
            _smaz_bezpecne(current)
        _smaz_bezpecne(staging)
        raise PrijemError("aktualizaci se nepodařilo dokončit") from exc
    except PrijemError:
        _opravit_nedokoncenou(root)
        _smaz_bezpecne(staging)
        raise


def _nacti_platny_strom(root: Path) -> dict[str, bytes] | None:
    _opravit_nedokoncenou(root)
    current = root / "current"
    if not current.is_dir() or current.is_symlink():
        return None
    try:
        index_path = current / "index.json"
        if not index_path.is_file() or index_path.is_symlink():
            return None
        index_raw = index_path.read_bytes()
        stav = _precti_stav(root / "stav.json")
        if stav is None or hashlib.sha256(index_raw).hexdigest() != stav[1]:
            return None
        seznam = _over_seznam(index_raw)
        soubory = {"index.json": index_raw}
        for odkaz in seznam.reviews:
            path = current / odkaz.file
            if not path.is_file() or path.is_symlink():
                return None
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != odkaz.sha256:
                return None
            soubory[odkaz.file] = raw
        return soubory
    except PrijemError:
        return None


def _platne_tydny(root: Path) -> tuple[str, ...]:
    strom = _nacti_platny_strom(root)
    if strom is None or "index.json" not in strom:
        return ()
    try:
        seznam = _over_seznam(strom["index.json"])
    except PrijemError:
        return ()
    return tuple(item.week_id for item in seznam.reviews)


def _precti_stav(path: Path) -> tuple[int, str] | None:
    if not path.is_file() or path.is_symlink():
        return None
    try:
        obj = _objekt(
            _json(path.read_bytes()),
            {"format", "format_version", "sequence", "index_sha256"},
        )
    except PrijemError:
        return None
    if obj["format"] != FORMAT_STATE:
        return None
    try:
        _verze(obj["format_version"])
        sequence = _poradi(obj["sequence"])
    except PrijemError:
        return None
    digest = obj["index_sha256"]
    if type(digest) is not str or SHA256_PATTERN.fullmatch(digest) is None:
        return None
    return sequence, digest


def _stav_bytes(sequence: int, digest: str) -> bytes:
    payload = {
        "format": FORMAT_STATE,
        "format_version": FORMAT_VERSION,
        "sequence": sequence,
        "index_sha256": digest,
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8") + b"\n"


def _kontrola_adresy(url: str, transport: str) -> None:
    if type(url) is not str or len(url) > 200:
        raise SitError("adresa požadavku je příliš dlouhá")
    parts = urllib.parse.urlsplit(url)
    if parts.query or parts.fragment or parts.username or parts.password or ".." in parts.path.split("/"):
        raise SitError("požadavek má nepovolený tvar")
    host = parts.hostname
    if transport == TRANSPORT_PRODUCTION:
        if parts.scheme != "https" or host != ALLOWED_HOST or parts.netloc != host or not parts.path.startswith(ALLOWED_PREFIX):
            raise SitError("povolena je jen adresa GitHub Pages projektu")
        return
    if transport == TRANSPORT_LOOPBACK and parts.scheme == "http" and host == "127.0.0.1" and parts.port is not None:
        return
    raise SitError("neznámý nebo nepovolený režim přenosu")


def _sousedni_adresa(index_url: str, relative_file: str) -> str:
    parts = urllib.parse.urlsplit(index_url)
    parent = parts.path.rsplit("/", 1)[0]
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, f"{parent}/{relative_file}", "", ""))


class _BezPresmerovani(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SitError("přesměrování není povoleno")


def _stahni(url: str, transport: str, timeout: float, limit: int) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "ManazerBOZP-Novinky/1"},
        method="GET",
    )
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _BezPresmerovani(),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            if response.status != 200:
                raise SitError("server vrátil chybný stav")
            if response.headers.get_content_type() != "application/json":
                raise SitError("odpověď není JSON")
            return _cti_omezit(response, limit)
    except SitError:
        raise
    except (urllib.error.URLError, TimeoutError, ssl.SSLError):
        raise SitError("server novinek je nedostupný") from None


def _cti_omezit(response, limit: int) -> bytes:
    declared = response.headers.get("Content-Length")
    if declared is not None and (not declared.strip().isdigit() or int(declared) > limit):
        raise SitError("odpověď překračuje povolenou velikost")
    chunks: list[bytes] = []
    total = 0
    while True:
        block = response.read(8192)
        if not block:
            break
        total += len(block)
        if total > limit:
            raise SitError("odpověď překračuje povolenou velikost")
        chunks.append(block)
    return b"".join(chunks)


def _zapis(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        with temporary.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _json(data: bytes) -> object:
    if data.startswith(b"\xef\xbb\xbf"):
        raise OvereniError("JSON nesmí začínat BOM")
    try:
        text = data.decode("utf-8")
        value, end = json.JSONDecoder(object_pairs_hook=_pary).raw_decode(text)
    except OvereniError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise OvereniError("poškozený JSON") from None
    if text[end:].strip():
        raise OvereniError("data za koncem JSON")
    return value


def _pary(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if type(key) is not str or key in result:
            raise OvereniError("duplicitní nebo neplatný klíč")
        result[key] = value
    return result


def _objekt(value: object, required: set[str], optional: set[str] | None = None) -> dict:
    if type(value) is not dict:
        raise OvereniError("očekáván objekt JSON")
    allowed = set(required)
    if optional:
        allowed.update(optional)
    if not required <= set(value) or not set(value) <= allowed:
        raise OvereniError("neočekávaná nebo chybějící pole")
    return value


def _verze(value: object) -> None:
    if type(value) is not int or isinstance(value, bool) or value != FORMAT_VERSION:
        raise OvereniError("nepodporovaná verze formátu")


def _poradi(value: object) -> int:
    if type(value) is not int or isinstance(value, bool) or not 1 <= value <= MAX_SEQUENCE:
        raise OvereniError("pořadí je mimo povolený rozsah")
    return value


def _datum(value: object, field: str) -> date:
    if type(value) is not str or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise OvereniError(f"{field} musí být datum")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise OvereniError(f"{field} není platné datum") from None


def _tyden(value: object) -> str:
    if type(value) is not str or WEEK_ID_PATTERN.fullmatch(value) is None:
        raise OvereniError("neplatný identifikátor týdne")
    return value


def _iso_tyden(week_id: str, start: date, end: date) -> None:
    year = int(week_id[:4])
    week = int(week_id[6:])
    try:
        expected_start = date.fromisocalendar(year, week, 1)
        expected_end = date.fromisocalendar(year, week, 7)
    except ValueError:
        raise OvereniError("neplatný identifikátor týdne") from None
    if start != expected_start or end != expected_end:
        raise OvereniError("období neodpovídá ISO týdnu")


def _text(value: object, max_len: int, multiline: bool, field: str) -> str:
    if type(value) is not str or len(value) > max_len or value != value.strip() or value == "":
        raise OvereniError(f"{field} má nepovolený text")
    for char in value:
        if unicodedata.category(char).startswith("C") and not (multiline and char in "\n\t"):
            raise OvereniError(f"{field} obsahuje nepovolený znak")
    return value


def _https(value: object) -> None:
    text = _text(value, 300, False, "source.url")
    parts = urllib.parse.urlsplit(text)
    try:
        port = parts.port
    except ValueError:
        raise OvereniError("odkaz musí být https bez přihlášení a portu") from None
    if parts.scheme != "https" or parts.username or parts.password or port is not None:
        raise OvereniError("odkaz musí být https bez přihlášení a portu")
    host = parts.hostname
    if host is None or parts.netloc != host or HOST_PATTERN.fullmatch(host) is None:
        raise OvereniError("nepovolené jméno serveru v odkazu")


def _bez_aktivniho_obsahu(value: str) -> None:
    lowered = value.casefold()
    if "<script" in lowered or "<iframe" in lowered or "javascript:" in lowered or "http://" in lowered:
        raise OvereniError("přehled obsahuje nepovolený obsah")
