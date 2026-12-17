"""Jednorázový převod historické aktualizace záznamu do verzí.

Standardní aktualizace databáze ji spouští až po ověřené záloze. Příznak
dokončení je jediný spínač nové evidence. Když převod selže, příznak se
nezapíše, JSON zůstane a nové rozhraní, automatika ani upozornění se nezapnou.
Převod zapíše nejvýš jednu aktualizaci na úraz vzniklý od 1. 1. 2026
a referenční prvotní záznam bez jeho povinností. Doplnění zákonné pojišťovně
se přenese jen na tuto jednu aktualizaci.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from moduly.kniha_urazu.modely.accident_record_version import (
    DRUH_AKTUALIZACE,
    DRUH_PRVOTNI,
    KLIC_PODEPSANY_AKTUALIZOVANY_ZAZNAM,
    NAZEV_PODEPSANY_AKTUALIZOVANY_ZAZNAM,
    PORADI_PRVOTNIHO_ZAZNAMU,
    STAV_NEODESLANA,
    STAV_ODESLANA,
    STAV_SPLNENA,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    DPN_RECORD_UPDATE_SIGNED_DATE,
    DPN_RECORD_UPDATE_SIGNED_DONE,
    OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
    OBLIGATION_AKTUALIZACE_ZAZNAMU_PO_DPN,
    OBLIGATION_LABELS,
    OBLIGATION_OIP_OBU_ZASLANI,
    OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU,
    OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
    POST_DPN_OBLIGATION_KEYS,
    POST_DPN_SOURCE_OBLIGATION,
    RECORD_DUTY_GENERATION_COMBINED,
    SECTION_AKTUALIZACE_PO_DPN,
    SECTION_ZAKONNA_POJISTOVNA,
    accident_event_date,
    dpn_record_update_from_saved_data,
    employer_union_organization_active,
    is_cizi_zamestnanec_na_nasem_pracovisti,
    is_dpn_ended,
    is_dpn_record_update_relevant,
    is_post_dpn_obligation_relevant,
    je_novy_rezim_druhu_urazu,
    obligation_key_from_row,
    parse_saved_date,
    post_dpn_row_is_historical_record,
    requires_accident_record,
    resolve_record_duty_generation,
    row_is_done,
    signed_record_has_progress,
)

MIGRACE_VERZI_ZAZNAMU = "accident_record_version_history_2026"
ZALOHA_VERZI_PREFIX = "pred-migraci-verzi-zaznamu"
PROTOKOL_NAZEV = "migrace-verzi-zaznamu.json"

KOD_DALSI_VYSKYT = "dalsi_vyskyt_klice"
KOD_SOUHRNNY = "souhrnny_radek"
KOD_NEROZPOZNANY = "nerozpoznany_radek"

_CHYBA_NESHODA = (
    "Migraci verzí záznamu nelze provést. V databázi už jsou verze "
    "bez dokončené migrace a neshodují se s převodem původní evidence."
)
_CHYBA_ZALOHA = (
    "Migrace verzí záznamu se nespustila, protože se nepodařilo vytvořit "
    "nebo ověřit zálohu."
)
_CHYBA_OVERENI = "Převod verzí záznamu neprošel kontrolou úplnosti."


class MigraceVerziChyba(Exception):
    """Převod se neprovedl. Databáze zůstává ve stavu před jeho zápisem."""


@dataclass(frozen=True)
class IgnorovanyRadek:
    accident_id: int
    seznam: str
    klic: str
    kod: str


@dataclass(frozen=True)
class _Povinnost:
    klic: str
    nazev: str
    sekce: str
    predano: int
    kompletni: int
    lhuta: str
    datum: str
    cas: str
    zpusob: str
    upresneni: str
    ovlivnuje_splneni: bool


@dataclass(frozen=True)
class _Uraz:
    accident_id: int
    stav: str
    povinnosti: tuple[_Povinnost, ...]


@dataclass(frozen=True)
class _Plan:
    urazy: tuple[_Uraz, ...]
    ignorovane: tuple[IgnorovanyRadek, ...]


@dataclass(frozen=True)
class _Snimek:
    json_setreni: tuple[tuple[int, str], ...]
    urazy: tuple[tuple[int, str, int, str], ...]
    pocty: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class VysledekMigraceVerzi:
    provedeno: bool
    jiz_dokonceno: bool
    zaloha: Path | None
    pocet_aktualizaci: int
    ignorovane: tuple[IgnorovanyRadek, ...]


def migrovat_historii_verzi_zaznamu() -> VysledekMigraceVerzi:
    """Převede historické aktualizace. Volá ji standardní aktualizace databáze.

    Příznak dokončení se zapíše v téže transakci jako data. Bez něj se
    existující verze samy o sobě za hotovou migraci nepovažují.
    """
    if _priznak_existuje():
        return VysledekMigraceVerzi(
            provedeno=False,
            jiz_dokonceno=True,
            zaloha=None,
            pocet_aktualizaci=0,
            ignorovane=(),
        )
    zaloha = _zaloha_pred_zapisem()
    from core.database.session import transaction

    with transaction() as session:
        plan, snimek = _sestavit(session)
        _odmitnout_neshodne_verze(session, plan)
        _zapsat_chybejici(session, plan)
        _overit_prevod(session, plan, snimek)
        _zapsat_priznak(session)
    _zapsat_protokol(plan.ignorovane)
    return VysledekMigraceVerzi(
        provedeno=True,
        jiz_dokonceno=False,
        zaloha=zaloha,
        pocet_aktualizaci=len(plan.urazy),
        ignorovane=plan.ignorovane,
    )


def _priznak_existuje() -> bool:
    from core.database.database_initializer import _data_migration_applied

    return _data_migration_applied(MIGRACE_VERZI_ZAZNAMU)


def evidence_aktualizaci_je_aktivni() -> bool:
    """Nová evidence platí jen po příznaku zapsaném v transakci migrace."""
    return _priznak_existuje()


def nove_rozhrani_aktualizaci_je_aktivni(accident) -> bool:
    """Produkční rozhraní aktualizací jen u úrazu od 1. 1. 2026 po migraci."""
    if accident is None or getattr(accident, "id", None) is None:
        return False
    if not evidence_aktualizaci_je_aktivni():
        return False
    return je_novy_rezim_druhu_urazu(accident_event_date(accident))


def _zaloha_pred_zapisem() -> Path | None:
    from core.backup.safety_backup import create_verified_application_safety_backup
    from core.database.release_4_3_1_update_backup import _has_historical_user_data
    from core.services.storage_service import storage_service

    storage_service.ensure_structure()
    if not _has_historical_user_data(
        storage_service.database_path,
        storage_service.attachments_dir,
    ):
        return None
    try:
        path, _manifest = create_verified_application_safety_backup(
            filename_prefix=ZALOHA_VERZI_PREFIX,
            blocked_operation="Migrace verzí záznamu nebyla spuštěna.",
            backups_dir=storage_service.backups_dir,
        )
    except ValueError as exc:
        raise MigraceVerziChyba(f"{_CHYBA_ZALOHA}\n\n{exc}") from exc
    return path


def _sestavit(session: Session) -> tuple[_Plan, _Snimek]:
    from moduly.kniha_urazu.modely.accident import Accident

    snimek = _nacist_snimek(session)
    odbory = employer_union_organization_active()
    urazy: list[_Uraz] = []
    ignorovane: list[IgnorovanyRadek] = []
    accidents = session.scalars(select(Accident).order_by(Accident.id))
    for accident in accidents:
        if not je_novy_rezim_druhu_urazu(accident_event_date(accident)):
            continue
        saved = _json_urazu(session, int(accident.id))
        radky, pojistovna, poznamky = _radky_aktualizaci(int(accident.id), saved)
        ignorovane.extend(poznamky)
        rozhodnuti = _rozhodnout(accident, saved, radky, odbory)
        if rozhodnuti is None:
            continue
        urazy.append(_doplnit_zakonnou_pojistovnu(accident, rozhodnuti, pojistovna))
    return (
        _Plan(urazy=tuple(urazy), ignorovane=tuple(ignorovane)),
        snimek,
    )


def _rozhodnout(accident, saved: dict, radky: dict[str, dict], odbory: bool) -> _Uraz | None:
    vecne = any(post_dpn_row_is_historical_record(row) for row in radky.values())
    podpisy = signed_record_has_progress(dpn_record_update_from_saved_data(saved))
    vznikla = _varianta_c(accident, saved)
    if not vecne and not podpisy and not vznikla:
        return None
    povinnosti = _povinnosti(accident, saved, radky, odbory)
    return _Uraz(
        accident_id=int(accident.id),
        stav=_stav(povinnosti),
        povinnosti=tuple(povinnosti),
    )


def _varianta_c(accident, saved: dict) -> bool:
    """Prázdná aktualizace jen když povinnost vznikla a DPN skončila až po odeslání.

    Stejné datum nebo chybějící datum při už evidovaném odeslání pořadí
    nedokazuje. Pak platí dosavadní vznik povinnosti po ukončené DPN.
    """
    if not requires_accident_record(accident):
        return False
    if is_cizi_zamestnanec_na_nasem_pracovisti(accident):
        return False
    if not is_dpn_ended(getattr(accident, "dpn_do", None)):
        return False
    odeslano, datum_odeslani = _odeslani_prvotniho_zaznamu(saved)
    if not odeslano:
        return False
    konec = getattr(accident, "dpn_do", None)
    if datum_odeslani is None or konec == datum_odeslani:
        return is_dpn_record_update_relevant(accident)
    if konec < datum_odeslani:
        return False
    return True


def _odeslani_prvotniho_zaznamu(saved: dict) -> tuple[bool, date | None]:
    generation = resolve_record_duty_generation(saved)
    key = (
        OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU
        if generation == RECORD_DUTY_GENERATION_COMBINED
        else OBLIGATION_OIP_OBU_ZASLANI
    )
    row = _prvni_radek(saved, key)
    if not row_is_done(row):
        return False, None
    return True, parse_saved_date(row.get("datum"))


def _prvni_radek(saved: dict, key: str) -> dict:
    for _seznam, row in _prochazet_radky(saved):
        if obligation_key_from_row(row) == key:
            return row
    return {}


def _radky_aktualizaci(
    accident_id: int,
    saved: dict,
) -> tuple[dict[str, dict], dict, list[IgnorovanyRadek]]:
    vybrane: dict[str, dict] = {}
    pojistovna: dict = {}
    ignorovane: list[IgnorovanyRadek] = []
    for seznam, row in _prochazet_radky(saved):
        key = obligation_key_from_row(row)
        if key == OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU:
            if pojistovna:
                ignorovane.append(
                    IgnorovanyRadek(accident_id, seznam, key, KOD_DALSI_VYSKYT)
                )
                continue
            pojistovna = row
            continue
        if key in POST_DPN_OBLIGATION_KEYS:
            if key in vybrane:
                ignorovane.append(
                    IgnorovanyRadek(accident_id, seznam, key, KOD_DALSI_VYSKYT)
                )
                continue
            vybrane[key] = row
            continue
        kod = _kod_ignorovaneho_radku(row, key)
        if kod:
            ignorovane.append(
                IgnorovanyRadek(accident_id, seznam, key, kod)
            )
    return vybrane, pojistovna, ignorovane


def _kod_ignorovaneho_radku(row: dict, key: str) -> str:
    nazev = str(row.get("nazev") or "")
    sekce = str(row.get("section") or "")
    if key == OBLIGATION_AKTUALIZACE_ZAZNAMU_PO_DPN or nazev == (
        "Aktualizace záznamu po ukončení DPN"
    ):
        return KOD_SOUHRNNY
    if key:
        return ""
    if sekce == SECTION_AKTUALIZACE_PO_DPN or "aktualizac" in nazev.lower():
        return KOD_NEROZPOZNANY
    return ""


def _prochazet_radky(saved: dict):
    for seznam in ("admin_ohlaseni", "admin_zaslani"):
        rows = saved.get(seznam) or []
        if not isinstance(rows, list):
            continue
        for row in rows:
            if isinstance(row, dict):
                yield seznam, row


def _doplnit_zakonnou_pojistovnu(accident, uraz: _Uraz, row: dict) -> _Uraz:
    """Doplnění ZoÚ patří k jediné zakládané aktualizaci. Samo aktualizaci nezaloží."""
    povinnost = _povinnost_zakonne_pojistovny(accident, row)
    if povinnost is None:
        return uraz
    return _Uraz(
        accident_id=uraz.accident_id,
        stav=_stav([*uraz.povinnosti, povinnost]),
        povinnosti=(*uraz.povinnosti, povinnost),
    )


def _povinnost_zakonne_pojistovny(accident, row: dict) -> _Povinnost | None:
    relevantni = not is_cizi_zamestnanec_na_nasem_pracovisti(accident)
    vecny = post_dpn_row_is_historical_record(row)
    if not vecny and not relevantni:
        return None
    nazev = OBLIGATION_LABELS[OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU]
    if vecny:
        return _Povinnost(
            klic=OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
            nazev=nazev,
            sekce=SECTION_ZAKONNA_POJISTOVNA,
            predano=_bit(row.get("predano")),
            kompletni=_bit(row.get("kompletni")),
            lhuta="",
            datum=_text(row.get("datum")),
            cas=_text(row.get("cas")),
            zpusob=_text(row.get("zpusob")),
            upresneni=_text(row.get("upresneni")),
            ovlivnuje_splneni=relevantni,
        )
    return _Povinnost(
        klic=OBLIGATION_ZAKONNA_POJISTOVNA_AKTUALIZACE_ZOU,
        nazev=nazev,
        sekce=SECTION_ZAKONNA_POJISTOVNA,
        predano=0,
        kompletni=0,
        lhuta="",
        datum="",
        cas="",
        zpusob="",
        upresneni="",
        ovlivnuje_splneni=True,
    )


def _povinnosti(accident, saved: dict, radky: dict[str, dict], odbory: bool) -> list[_Povinnost]:
    vysledek: list[_Povinnost] = []
    for key in POST_DPN_SOURCE_OBLIGATION:
        row = radky.get(key) or {}
        relevantni = is_post_dpn_obligation_relevant(
            accident,
            key,
            union_organization_active=odbory,
            saved_data=saved,
        )
        vecny = post_dpn_row_is_historical_record(row)
        if vecny:
            vysledek.append(_kopie_povinnosti(key, row, ovlivnuje_splneni=relevantni))
        elif relevantni:
            vysledek.append(_prazdna_povinnost(key))
    vysledek.append(_povinnost_podpisu(saved))
    return vysledek


def _kopie_povinnosti(key: str, row: dict, *, ovlivnuje_splneni: bool) -> _Povinnost:
    return _Povinnost(
        klic=key,
        nazev=_text(row.get("nazev")) or OBLIGATION_LABELS.get(key, key),
        sekce=_text(row.get("section")) or SECTION_AKTUALIZACE_PO_DPN,
        predano=_bit(row.get("predano")),
        kompletni=_bit(row.get("kompletni")),
        lhuta=_text(row.get("lhuta")),
        datum=_text(row.get("datum")),
        cas=_text(row.get("cas")),
        zpusob=_text(row.get("zpusob")),
        upresneni=_text(row.get("upresneni")),
        ovlivnuje_splneni=ovlivnuje_splneni,
    )


def _prazdna_povinnost(key: str) -> _Povinnost:
    return _Povinnost(
        klic=key,
        nazev=OBLIGATION_LABELS.get(key, key),
        sekce=SECTION_AKTUALIZACE_PO_DPN,
        predano=0,
        kompletni=0,
        lhuta="",
        datum="",
        cas="",
        zpusob="",
        upresneni="",
        ovlivnuje_splneni=True,
    )


def _povinnost_podpisu(saved: dict) -> _Povinnost:
    stored = dpn_record_update_from_saved_data(saved)
    datum = stored.get(DPN_RECORD_UPDATE_SIGNED_DATE) or ""
    return _Povinnost(
        klic=KLIC_PODEPSANY_AKTUALIZOVANY_ZAZNAM,
        nazev=NAZEV_PODEPSANY_AKTUALIZOVANY_ZAZNAM,
        sekce=SECTION_AKTUALIZACE_PO_DPN,
        predano=_bit(stored.get(DPN_RECORD_UPDATE_SIGNED_DONE)),
        kompletni=0,
        lhuta="",
        datum=_text(datum),
        cas="",
        zpusob="",
        upresneni="",
        ovlivnuje_splneni=True,
    )


def _stav(povinnosti: list[_Povinnost]) -> str:
    portal = next(
        (item for item in povinnosti if item.klic == OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL),
        None,
    )
    portal_splnen = _povinnost_splnena(portal)
    rozhodujici = [item for item in povinnosti if item.ovlivnuje_splneni]
    if portal_splnen and rozhodujici and all(_povinnost_splnena(item) for item in rozhodujici):
        return STAV_SPLNENA
    if portal_splnen:
        return STAV_ODESLANA
    return STAV_NEODESLANA


def _povinnost_splnena(item: _Povinnost | None) -> bool:
    if item is None:
        return False
    return row_is_done(
        {
            "predano": bool(item.predano),
            "kompletni": bool(item.kompletni),
            "datum": item.datum,
        }
    )


def _odmitnout_neshodne_verze(session: Session, plan: _Plan) -> None:
    ulozene = _ulozene_verze(session)
    ocekavane = {uraz.accident_id for uraz in plan.urazy}
    if set(ulozene) - ocekavane:
        raise MigraceVerziChyba(_CHYBA_NESHODA)
    for uraz in plan.urazy:
        existujici = ulozene.get(uraz.accident_id)
        if existujici is None:
            continue
        if existujici != _ocekavany_obsah(uraz):
            raise MigraceVerziChyba(_CHYBA_NESHODA)


def _zapsat_chybejici(session: Session, plan: _Plan) -> None:
    ulozene = _ulozene_verze(session)
    for uraz in plan.urazy:
        if uraz.accident_id in ulozene:
            continue
        _vlozit_uraz(session, uraz)


def _vlozit_uraz(session: Session, uraz: _Uraz) -> None:
    _vlozit_verzi(
        session,
        accident_id=uraz.accident_id,
        poradi=PORADI_PRVOTNIHO_ZAZNAMU,
        druh=DRUH_PRVOTNI,
        stav=STAV_NEODESLANA,
    )
    aktualizace_id = _vlozit_verzi(
        session,
        accident_id=uraz.accident_id,
        poradi=1,
        druh=DRUH_AKTUALIZACE,
        stav=uraz.stav,
    )
    for povinnost in uraz.povinnosti:
        session.execute(
            text(
                """
                INSERT INTO accident_record_obligations (
                    version_id, klic, nazev, sekce, predano, kompletni,
                    lhuta, datum, cas, zpusob, upresneni, ovlivnuje_splneni
                ) VALUES (
                    :version_id, :klic, :nazev, :sekce, :predano, :kompletni,
                    :lhuta, :datum, :cas, :zpusob, :upresneni, :ovlivnuje_splneni
                )
                """
            ),
            {
                "version_id": aktualizace_id,
                "klic": povinnost.klic,
                "nazev": povinnost.nazev,
                "sekce": povinnost.sekce,
                "predano": povinnost.predano,
                "kompletni": povinnost.kompletni,
                "lhuta": povinnost.lhuta,
                "datum": povinnost.datum,
                "cas": povinnost.cas,
                "zpusob": povinnost.zpusob,
                "upresneni": povinnost.upresneni,
                "ovlivnuje_splneni": 1 if povinnost.ovlivnuje_splneni else 0,
            },
        )


def _vlozit_verzi(
    session: Session,
    *,
    accident_id: int,
    poradi: int,
    druh: str,
    stav: str,
) -> int:
    result = session.execute(
        text(
            """
            INSERT INTO accident_record_versions (
                accident_id, poradi, druh, stav, datum_zjisteni,
                poznamka_zjisteni, zalozeno, vznik_migraci
            ) VALUES (
                :accident_id, :poradi, :druh, :stav, NULL, '', NULL, 1
            )
            """
        ),
        {
            "accident_id": accident_id,
            "poradi": poradi,
            "druh": druh,
            "stav": stav,
        },
    )
    return int(result.lastrowid)


def _overit_prevod(session: Session, plan: _Plan, snimek: _Snimek) -> None:
    if _nacist_snimek(session) != snimek:
        raise MigraceVerziChyba(_CHYBA_OVERENI)
    ulozene = _ulozene_verze(session)
    if set(ulozene) != {uraz.accident_id for uraz in plan.urazy}:
        raise MigraceVerziChyba(_CHYBA_OVERENI)
    for uraz in plan.urazy:
        if ulozene.get(uraz.accident_id) != _ocekavany_obsah(uraz):
            raise MigraceVerziChyba(_CHYBA_OVERENI)
    reasons = session.execute(
        text("SELECT COUNT(*) FROM accident_record_version_reasons")
    ).scalar_one()
    if int(reasons or 0) != 0:
        raise MigraceVerziChyba(_CHYBA_OVERENI)


def _ocekavany_obsah(uraz: _Uraz) -> tuple:
    verze = (
        (PORADI_PRVOTNIHO_ZAZNAMU, DRUH_PRVOTNI, STAV_NEODESLANA),
        (1, DRUH_AKTUALIZACE, uraz.stav),
    )
    povinnosti = tuple(
        (
            item.klic,
            item.nazev,
            item.sekce,
            item.predano,
            item.kompletni,
            item.lhuta,
            item.datum,
            item.cas,
            item.zpusob,
            item.upresneni,
        )
        for item in uraz.povinnosti
    )
    return (verze, povinnosti)


def _ulozene_verze(session: Session) -> dict[int, tuple]:
    verze_radky = session.execute(
        text(
            """
            SELECT id, accident_id, poradi, druh, stav, datum_zjisteni,
                   poznamka_zjisteni, zalozeno, vznik_migraci
            FROM accident_record_versions
            ORDER BY accident_id, poradi, id
            """
        )
    ).fetchall()
    povinnosti = session.execute(
        text(
            """
            SELECT version_id, klic, nazev, sekce, predano, kompletni,
                   lhuta, datum, cas, zpusob, upresneni
            FROM accident_record_obligations
            ORDER BY version_id, id
            """
        )
    ).fetchall()
    podle_verze: dict[int, list[tuple]] = {}
    for row in povinnosti:
        podle_verze.setdefault(int(row.version_id), []).append(
            (
                str(row.klic),
                str(row.nazev),
                str(row.sekce),
                int(row.predano or 0),
                int(row.kompletni or 0),
                str(row.lhuta or ""),
                str(row.datum or ""),
                str(row.cas or ""),
                str(row.zpusob or ""),
                str(row.upresneni or ""),
            )
        )
    podle_urazu: dict[int, dict] = {}
    for row in verze_radky:
        if row.datum_zjisteni not in (None, "") or row.zalozeno not in (None, ""):
            # Historická migrace tato pole nevyplňuje. Cizí hodnota je neshoda.
            raise MigraceVerziChyba(_CHYBA_NESHODA)
        if str(row.poznamka_zjisteni or "") or int(row.vznik_migraci or 0) != 1:
            raise MigraceVerziChyba(_CHYBA_NESHODA)
        zaznam = podle_urazu.setdefault(int(row.accident_id), {"verze": [], "povinnosti": []})
        zaznam["verze"].append((int(row.poradi), str(row.druh), str(row.stav)))
        if int(row.poradi) == 1:
            zaznam["povinnosti"].extend(podle_verze.get(int(row.id), []))
        elif podle_verze.get(int(row.id)):
            raise MigraceVerziChyba(_CHYBA_NESHODA)
    return {
        accident_id: (tuple(data["verze"]), tuple(data["povinnosti"]))
        for accident_id, data in podle_urazu.items()
    }


def _zapsat_priznak(session: Session) -> None:
    session.execute(
        text(
            """
            INSERT INTO data_migration_flags (name, applied_at)
            VALUES (:name, :applied_at)
            """
        ),
        {"name": MIGRACE_VERZI_ZAZNAMU, "applied_at": datetime.now()},
    )


def _nacist_snimek(session: Session) -> _Snimek:
    json_radky = session.execute(
        text(
            """
            SELECT accident_id, COALESCE(zajisteni_dukazu_json, '')
            FROM accident_investigations
            ORDER BY accident_id
            """
        )
    ).fetchall()
    urazy = session.execute(
        text(
            """
            SELECT id, COALESCE(druh_urazu, ''), COALESCE(closed, 0),
                   COALESCE(CAST(accident_date AS TEXT), '')
            FROM accidents
            ORDER BY id
            """
        )
    ).fetchall()
    pocty = []
    for table in (
        "tasks",
        "attachments",
        "accident_dpn_periods",
        "accident_hospitalizations",
        "accident_dpn_record_updates",
        "accident_dpn_care_returns",
    ):
        pocty.append(
            (
                table,
                int(
                    session.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar_one()
                    or 0
                ),
            )
        )
    return _Snimek(
        json_setreni=tuple((int(row[0]), str(row[1])) for row in json_radky),
        urazy=tuple(
            (int(row[0]), str(row[1]), int(row[2] or 0), str(row[3])) for row in urazy
        ),
        pocty=tuple(pocty),
    )


def _json_urazu(session: Session, accident_id: int) -> dict:
    raw = session.execute(
        text(
            """
            SELECT zajisteni_dukazu_json FROM accident_investigations
            WHERE accident_id = :accident_id
            """
        ),
        {"accident_id": accident_id},
    ).scalar()
    if not raw or not str(raw).strip():
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _zapsat_protokol(ignorovane: tuple[IgnorovanyRadek, ...]) -> None:
    from core.services.storage_service import storage_service

    storage_service.ensure_structure()
    path = storage_service.logs_dir / PROTOKOL_NAZEV
    payload = {
        "ignorovane": [
            {
                "accident_id": item.accident_id,
                "seznam": item.seznam,
                "klic": item.klic,
                "kod": item.kod,
            }
            for item in ignorovane
        ]
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value).strip()


def _bit(value) -> int:
    return 1 if value in (True, 1) else 0
