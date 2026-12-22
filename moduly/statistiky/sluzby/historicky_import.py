"""Import historické evidence pracovních úrazů.

Služba načte verzovaný JSON, celý soubor ověří a teprve potom zapíše
jednu dávku. Náhled do databáze nezapisuje. Neplatná data neopravuje,
chybějící hodnotu nenahrazuje nulou a nepoužívá AI ani internet.
"""

from __future__ import annotations

import hashlib
import json
import zipfile
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from moduly.kniha_urazu.services.ciselnik_service import kniha_urazu_ciselnik_service
from moduly.nastaveni.constants.workplace_hierarchy_constants import (
    WORKPLACE_ITEM_TYPE_LABELS,
)
from moduly.nastaveni.modely.workplace import Workplace
from moduly.statistiky.jadro.druhy import (
    DRUH_BEZ_PRACOVNI_NESCHOPNOSTI,
    DRUH_S_DPN_DELSI_NEZ_3,
    DRUH_S_DPN_NEPRESAHUJICI_3,
    DRUH_SMRTELNY,
    DRUH_ZAVAZNY,
)
from moduly.statistiky.jadro.nemoci import STAV_NEZJISTENO
from moduly.statistiky.sluzby.historicka_evidence import (
    CHYBA_OPAKOVANY,
    HistorickaEvidenceChyba,
    ObdobiHistorickeDpn,
    ObdobiHistorickeHospitalizace,
    _pripravit_uraz,
    otisk_importu_existuje,
    zapsat_importni_davku,
)

FORMAT = "manazer-bozp-historicke-urazy"
VERZE = "1.0"
UROVEN_CHYBA = "chyba"
UROVEN_UPOZORNENI = "upozorneni"

_KOREN = Path(__file__).resolve().parent.parent / "import"
_SCHEMA = _KOREN / "historicke_urazy_v1.schema.json"
_PRIKLAD = _KOREN / "priklad_historicke_urazy_v1.json"
_INSTRUKCE = _KOREN / "priprava_dat.md"
_PREVOD = _KOREN / "prevod_excel_externi_ai.md"
_DATA_CISELNIKU = Path(__file__).resolve().parents[2] / "kniha_urazu" / "data"

_OSOBNI_KLICE = frozenset(
    {
        "jmeno",
        "prijmeni",
        "jmeno_prijmeni",
        "osobni_cislo",
        "rodne_cislo",
        "datum_narozeni",
        "adresa",
        "adresa_pobytu",
        "telefon",
        "email",
        "telefon_email",
        "zdravotni_pojistovna",
        "svedci",
    }
)
_POVOLENE_KOREN = frozenset({"format", "verze", "davka", "urazy", "souhrny", "vstupy"})
_STAVY = frozenset({"Nezjištěno", "Ne", "Ano"})
_URAZ_KLICE = frozenset(
    {
        "rok_vzniku",
        "mesic_vzniku",
        "datum_vzniku",
        "druh_urazu",
        "dpn_stav",
        "dpn_od",
        "dpn_do",
        "znama_delka_dpn",
        "dpn_delsi_nez_3",
        "dalsi_obdobi_dpn",
        "stav_hospitalizace",
        "hospitalizace",
        "zsu_stav",
        "zsu_datum",
        "umrti_stav",
        "umrti_datum",
        "pracoviste",
        "charakteristika_pracoviste",
        "okres_pracoviste",
        "ekonomicka_cinnost_pracoviste",
        "uraz_pracoviste_zamestnavatele",
        "druh_vykonavane_prace",
        "cz_isco_kod",
        "cz_isco_nazev",
        "pohlavi",
        "statni_obcanstvi",
        "vztah_k_zamestnavateli",
        "druh_zraneni",
        "zranena_cast_tela",
        "cinnost_pri_urazu",
        "zdroj_urazu",
        "pricina_urazu",
        "klasifikace_zdroju",
        "klasifikace_pricin",
        "hromadny_uraz",
        "celkovy_pocet_zranenych",
        "vek_let",
        "delka_zamestnani_mesice",
        "doba_od_zacatku_smeny",
        "cas_urazu",
        "misto_urazu",
    }
)
_SOUHRN_KLICE = frozenset(
    {
        "rok",
        "mesic",
        "pocet_celkem",
        "pocet_bez_dpn",
        "pocet_s_dpn",
        "pocet_dpn_delsi_nez_3",
        "pocet_zavaznych",
        "pocet_smrtelnych",
        "pocet_zsu",
        "pocet_umrti",
        "dny_dpn",
        "dny_hospitalizace",
        "prumerna_delka_ukoncene_dpn",
        "klasifikace_zdroju",
        "klasifikace_pricin",
    }
)
_VSTUP_KLICE = frozenset(
    {"rok", "mesic", "prumerny_pocet_zamestnancu", "odpracovane_hodiny"}
)
_CISELNIKY_UPOZORNENI = {
    "zdroj_urazu": "zdroj_urazu",
    "pricina_urazu": "pricina_urazu",
    "druh_zraneni": "druh_zraneni",
    "zranena_cast_tela": "zranena_cast_tela",
    "cinnost_pri_urazu": "cinnost_pri_urazu",
    "charakteristika_pracoviste": "charakteristika_pracoviste",
}


@dataclass(frozen=True, slots=True)
class PolozkaValidaceImportu:
    uroven: str
    umisteni: str
    zprava: str


@dataclass(frozen=True, slots=True)
class VysledekValidaceImportu:
    platny: bool
    chyby: tuple[PolozkaValidaceImportu, ...]
    upozorneni: tuple[PolozkaValidaceImportu, ...]
    pocet_urazu: int
    pocet_souhrnu: int
    pocet_vstupu: int
    otisk: str | None
    oznaceni: str | None


class HistorickyImportChyba(Exception):
    """Import nelze provést. Databáze zůstává beze změny."""


def nahled_importu(zdroj: str | Path | dict) -> VysledekValidaceImportu:
    """Ověří import a vrátí chyby i upozornění. Do databáze nic nezapíše."""
    return _overit(zdroj).vysledek


def importovat_historicka_data(zdroj: str | Path | dict) -> int:
    """Zapíše celou dávku, jen když je celý import platný."""
    priprava = _overit(zdroj)
    if not priprava.vysledek.platny:
        raise HistorickyImportChyba(_souhrn_chyb(priprava.vysledek))
    try:
        return zapsat_importni_davku(
            oznaceni=priprava.vysledek.oznaceni or "",
            otisk=priprava.vysledek.otisk or "",
            format_verze=VERZE,
            urazy=priprava.urazy,
            souhrny=priprava.souhrny,
            vstupy=priprava.vstupy,
        )
    except HistorickaEvidenceChyba as exc:
        raise HistorickyImportChyba(str(exc)) from exc


def vytvorit_importni_balicek(cil: str | Path) -> Path:
    """Vytvoří ZIP se schématem, vzorem, instrukcemi, číselníky a strukturou."""
    cesta = Path(cil)
    cesta.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(cesta, "w", compression=zipfile.ZIP_DEFLATED) as balik:
        balik.write(_SCHEMA, "schema/historicke_urazy_v1.schema.json")
        balik.write(_PRIKLAD, "priklady/priklad_historicke_urazy_v1.json")
        balik.write(_INSTRUKCE, "instrukce/priprava_dat.md")
        balik.write(_PREVOD, "instrukce/prevod_excel_externi_ai.md")
        balik.writestr("README.md", _readme())
        balik.writestr(
            "ciselniky/aktualni_ciselniky.json",
            json.dumps(_ciselniky_pro_balicek(), ensure_ascii=False, indent=2),
        )
        balik.writestr(
            "organizace/struktura.json",
            json.dumps(_organizacni_struktura(), ensure_ascii=False, indent=2),
        )
        for soubor in sorted(_DATA_CISELNIKU.glob("*.json")):
            balik.write(soubor, f"ciselniky/zdroje/{soubor.name}")
    return cesta


def vytvorit_podklady_pro_externi_ai(cil: str | Path) -> Path:
    """Vytvoří jeden JSON s instrukcemi, schématem, příkladem a číselníky."""
    cesta = Path(cil)
    cesta.parent.mkdir(parents=True, exist_ok=True)
    podklady = {
        "format": "manazer-bozp-podklady-historicke-urazy",
        "verze": VERZE,
        "ucel": (
            "Kompletní podklady pro zpracování historických dat pomocí externí AI. "
            "Manažer BOZP AI ani internet nepoužívá."
        ),
        "instrukce": {
            "priprava_dat": _INSTRUKCE.read_text(encoding="utf-8"),
            "prevod_excel_externi_ai": _PREVOD.read_text(encoding="utf-8"),
            "readme": _readme(),
        },
        "schema": json.loads(_SCHEMA.read_text(encoding="utf-8")),
        "priklad": json.loads(_PRIKLAD.read_text(encoding="utf-8")),
        "ciselniky": _ciselniky_pro_balicek(),
        "ciselniky_zdroje": {
            soubor.name: json.loads(soubor.read_text(encoding="utf-8"))
            for soubor in sorted(_DATA_CISELNIKU.glob("*.json"))
        },
        "organizace": _organizacni_struktura(),
    }
    cesta.write_text(
        json.dumps(podklady, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return cesta


@dataclass(frozen=True, slots=True)
class _PripravaImportu:
    vysledek: VysledekValidaceImportu
    urazy: tuple[dict, ...]
    souhrny: tuple[dict, ...]
    vstupy: tuple[dict, ...]


def _overit(zdroj: str | Path | dict) -> _PripravaImportu:
    chyby: list[PolozkaValidaceImportu] = []
    upozorneni: list[PolozkaValidaceImportu] = []
    data = _nacist(zdroj, chyby)
    if data is None:
        return _vysledek(chyby, upozorneni, 0, 0, 0, None, None)
    _osobni_udaje(data, "", chyby)
    _schema(data, chyby)
    oznaceni = None
    if type(data) is dict and type(data.get("davka")) is dict:
        oznaceni = data["davka"].get("oznaceni")
        if type(oznaceni) is str:
            oznaceni = oznaceni.strip() or None
    urazy_raw = data.get("urazy", []) if type(data) is dict else []
    souhrny_raw = data.get("souhrny", []) if type(data) is dict else []
    vstupy_raw = data.get("vstupy", []) if type(data) is dict else []
    if type(urazy_raw) is not list:
        urazy_raw = []
    if type(souhrny_raw) is not list:
        souhrny_raw = []
    if type(vstupy_raw) is not list:
        vstupy_raw = []
    if not urazy_raw and not souhrny_raw and not vstupy_raw and not chyby:
        chyby.append(
            PolozkaValidaceImportu(
                UROVEN_CHYBA,
                "",
                "Import musí obsahovat aspoň jeden úraz, souhrn, nebo vstup.",
            )
        )
    urazy = []
    souhrny = []
    vstupy = []
    if not chyby:
        for index, polozka in enumerate(urazy_raw):
            pripraveny = _pripravit_uraz_importu(polozka, f"urazy[{index}]", chyby, upozorneni)
            if pripraveny is not None:
                urazy.append(pripraveny)
        for index, polozka in enumerate(souhrny_raw):
            pripraveny = _pripravit_souhrn_importu(polozka, f"souhrny[{index}]", chyby)
            if pripraveny is not None:
                souhrny.append(pripraveny)
        for index, polozka in enumerate(vstupy_raw):
            pripraveny = _pripravit_vstup_importu(polozka, f"vstupy[{index}]", chyby)
            if pripraveny is not None:
                vstupy.append(pripraveny)
        _prekryv_v_souboru(urazy, souhrny, vstupy, chyby)
        _proti_evidenci(urazy, souhrny, vstupy, chyby)
    otisk = _otisk(data) if type(data) is dict else None
    if otisk is not None and otisk_importu_existuje(otisk):
        chyby.append(PolozkaValidaceImportu(UROVEN_CHYBA, "", CHYBA_OPAKOVANY))
    if chyby:
        otisk = None
    return _vysledek(
        chyby,
        upozorneni,
        len(urazy_raw),
        len(souhrny_raw),
        len(vstupy_raw),
        otisk,
        oznaceni if type(oznaceni) is str else None,
        tuple(urazy),
        tuple(souhrny),
        tuple(vstupy),
    )


def _vysledek(
    chyby,
    upozorneni,
    pocet_urazu,
    pocet_souhrnu,
    pocet_vstupu,
    otisk,
    oznaceni,
    urazy=(),
    souhrny=(),
    vstupy=(),
) -> _PripravaImportu:
    vysledek = VysledekValidaceImportu(
        platny=not chyby,
        chyby=tuple(chyby),
        upozorneni=tuple(upozorneni),
        pocet_urazu=pocet_urazu,
        pocet_souhrnu=pocet_souhrnu,
        pocet_vstupu=pocet_vstupu,
        otisk=otisk,
        oznaceni=oznaceni,
    )
    return _PripravaImportu(vysledek, urazy, souhrny, vstupy)


def _nacist(zdroj, chyby) -> dict | None:
    if type(zdroj) is dict:
        return zdroj
    try:
        text = Path(zdroj).read_text(encoding="utf-8")
    except OSError:
        chyby.append(
            PolozkaValidaceImportu(UROVEN_CHYBA, "", "Importní soubor nelze načíst.")
        )
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        chyby.append(
            PolozkaValidaceImportu(UROVEN_CHYBA, "", "Importní soubor není platný JSON.")
        )
        return None
    if type(data) is not dict:
        chyby.append(
            PolozkaValidaceImportu(UROVEN_CHYBA, "", "Kořen importu musí být objekt.")
        )
        return None
    return data


def _schema(data: dict, chyby) -> None:
    schema = json.loads(_SCHEMA.read_text(encoding="utf-8"))
    _overit_schema(data, schema, schema, "", chyby)
    if data.get("format") != FORMAT:
        chyby.append(
            PolozkaValidaceImportu(
                UROVEN_CHYBA,
                "format",
                "Importní formát musí být manazer-bozp-historicke-urazy.",
            )
        )
    if data.get("verze") != VERZE:
        chyby.append(
            PolozkaValidaceImportu(
                UROVEN_CHYBA,
                "verze",
                "Podporovaná verze importu je 1.0.",
            )
        )
    for klic in data:
        if klic not in _POVOLENE_KOREN:
            chyby.append(
                PolozkaValidaceImportu(
                    UROVEN_CHYBA,
                    klic,
                    "Import obsahuje nepovolené pole.",
                )
            )


def _overit_schema(hodnota, schema, koren, umisteni, chyby) -> None:
    if "$ref" in schema:
        schema = _rozref(koren, schema["$ref"])
    if "const" in schema and hodnota != schema["const"]:
        chyby.append(
            PolozkaValidaceImportu(UROVEN_CHYBA, umisteni, "Hodnota neodpovídá schématu.")
        )
        return
    if "enum" in schema and hodnota not in schema["enum"]:
        chyby.append(
            PolozkaValidaceImportu(UROVEN_CHYBA, umisteni, "Hodnota není v povoleném výčtu.")
        )
        return
    ocekavany = schema.get("type")
    if ocekavany is not None and not _typ_sedi(hodnota, ocekavany):
        chyby.append(
            PolozkaValidaceImportu(UROVEN_CHYBA, umisteni, "Hodnota má neplatný typ.")
        )
        return
    if hodnota is None:
        return
    if type(hodnota) is dict:
        vlastnosti = schema.get("properties", {})
        for povinne in schema.get("required", []):
            if povinne not in hodnota:
                chyby.append(
                    PolozkaValidaceImportu(
                        UROVEN_CHYBA,
                        _cesta(umisteni, povinne),
                        "Povinné pole chybí.",
                    )
                )
        if schema.get("additionalProperties") is False:
            for klic in hodnota:
                if klic not in vlastnosti:
                    chyby.append(
                        PolozkaValidaceImportu(
                            UROVEN_CHYBA,
                            _cesta(umisteni, klic),
                            "Pole není v importním schématu.",
                        )
                    )
        for klic, polozka in hodnota.items():
            if klic in vlastnosti:
                _overit_schema(polozka, vlastnosti[klic], koren, _cesta(umisteni, klic), chyby)
    if type(hodnota) is list and "items" in schema:
        for index, polozka in enumerate(hodnota):
            _overit_schema(
                polozka,
                schema["items"],
                koren,
                f"{umisteni}[{index}]",
                chyby,
            )
    if type(hodnota) is str:
        if "minLength" in schema and len(hodnota.strip()) < schema["minLength"]:
            chyby.append(
                PolozkaValidaceImportu(UROVEN_CHYBA, umisteni, "Text nesmí být prázdný.")
            )
        if "pattern" in schema and not _sedi_vzor(hodnota, schema["pattern"]):
            chyby.append(
                PolozkaValidaceImportu(
                    UROVEN_CHYBA,
                    umisteni,
                    _zprava_vzoru(schema["pattern"]),
                )
            )
    if type(hodnota) is int and type(hodnota) is not bool:
        if "minimum" in schema and hodnota < schema["minimum"]:
            chyby.append(
                PolozkaValidaceImportu(UROVEN_CHYBA, umisteni, "Číslo je mimo povolený rozsah.")
            )
        if "maximum" in schema and hodnota > schema["maximum"]:
            chyby.append(
                PolozkaValidaceImportu(UROVEN_CHYBA, umisteni, "Číslo je mimo povolený rozsah.")
            )


def _rozref(koren: dict, odkaz: str) -> dict:
    uzel = koren
    for cast in odkaz.removeprefix("#/").split("/"):
        uzel = uzel[cast]
    return uzel


def _typ_sedi(hodnota, ocekavany) -> bool:
    typy = ocekavany if type(ocekavany) is list else [ocekavany]
    for typ in typy:
        if typ == "null" and hodnota is None:
            return True
        if typ == "string" and type(hodnota) is str:
            return True
        if typ == "integer" and type(hodnota) is int and type(hodnota) is not bool:
            return True
        if typ == "number" and type(hodnota) in (int, float) and type(hodnota) is not bool:
            return True
        if typ == "object" and type(hodnota) is dict:
            return True
        if typ == "array" and type(hodnota) is list:
            return True
        if typ == "boolean" and type(hodnota) is bool:
            return True
    return False


def _sedi_vzor(hodnota: str, vzor: str) -> bool:
    if vzor == "^[0-9]{4}-[0-9]{2}-[0-9]{2}$":
        if len(hodnota) != 10 or hodnota[4] != "-" or hodnota[7] != "-":
            return False
        return hodnota[:4].isdigit() and hodnota[5:7].isdigit() and hodnota[8:].isdigit()
    if vzor == "^[0-9]+:[0-5][0-9]$":
        casti = hodnota.split(":")
        return (
            len(casti) == 2
            and casti[0].isdigit()
            and len(casti[1]) == 2
            and casti[1].isdigit()
            and int(casti[1]) <= 59
        )
    if vzor == "^([01][0-9]|2[0-3]):[0-5][0-9]$":
        return (
            len(hodnota) == 5
            and hodnota[2] == ":"
            and hodnota[:2].isdigit()
            and hodnota[3:].isdigit()
            and 0 <= int(hodnota[:2]) <= 23
            and 0 <= int(hodnota[3:]) <= 59
        )
    return True


def _zprava_vzoru(vzor: str) -> str:
    if vzor == "^[0-9]+:[0-5][0-9]$":
        return "Odpracovaná doba od začátku směny musí být ve tvaru HH:MM."
    if vzor == "^([01][0-9]|2[0-3]):[0-5][0-9]$":
        return (
            "Čas vzniku úrazu musí být ve tvaru HH:MM v rozsahu 00:00 až 23:59."
        )
    return "Datum musí být ve tvaru RRRR-MM-DD."


def _osobni_udaje(hodnota, umisteni, chyby) -> None:
    if type(hodnota) is dict:
        for klic, polozka in hodnota.items():
            cesta = _cesta(umisteni, str(klic))
            if str(klic).casefold() in _OSOBNI_KLICE:
                chyby.append(
                    PolozkaValidaceImportu(
                        UROVEN_CHYBA,
                        cesta,
                        "Import nesmí obsahovat osobní ani identifikační údaje.",
                    )
                )
            _osobni_udaje(polozka, cesta, chyby)
    elif type(hodnota) is list:
        for index, polozka in enumerate(hodnota):
            _osobni_udaje(polozka, f"{umisteni}[{index}]", chyby)


def _pripravit_uraz_importu(polozka, umisteni, chyby, upozorneni) -> dict | None:
    if type(polozka) is not dict:
        return None
    try:
        udaje = _uraz_z_json(polozka)
        _pripravit_uraz(davka_id=1, **udaje)
    except (HistorickaEvidenceChyba, ValueError, TypeError) as exc:
        chyby.append(PolozkaValidaceImportu(UROVEN_CHYBA, umisteni, str(exc)))
        return None
    _upozorneni_ciselniku(polozka, umisteni, upozorneni)
    if polozka.get("datum_vzniku") is None and polozka.get("mesic_vzniku") is None:
        upozorneni.append(
            PolozkaValidaceImportu(
                UROVEN_UPOZORNENI,
                umisteni,
                "Úraz má jen rok vzniku. Datum se nedoplňuje.",
            )
        )
    return udaje


def _uraz_z_json(polozka: dict) -> dict:
    return {
        "rok_vzniku": polozka.get("rok_vzniku"),
        "mesic_vzniku": polozka.get("mesic_vzniku"),
        "datum_vzniku": _datum(polozka.get("datum_vzniku")),
        "druh_urazu": polozka.get("druh_urazu"),
        "dpn_stav": polozka.get("dpn_stav", STAV_NEZJISTENO),
        "dpn_od": _datum(polozka.get("dpn_od")),
        "dpn_do": _datum(polozka.get("dpn_do")),
        "znama_delka_dpn": polozka.get("znama_delka_dpn"),
        "dpn_delsi_nez_3": polozka.get("dpn_delsi_nez_3", STAV_NEZJISTENO),
        "dalsi_obdobi_dpn": tuple(
            ObdobiHistorickeDpn(_datum(obdobi.get("zahajeni")), _datum(obdobi.get("ukonceni")))
            for obdobi in polozka.get("dalsi_obdobi_dpn", [])
        ),
        "stav_hospitalizace": polozka.get("stav_hospitalizace", STAV_NEZJISTENO),
        "hospitalizace": tuple(
            ObdobiHistorickeHospitalizace(
                _datum(obdobi.get("zahajeni")),
                _datum(obdobi.get("ukonceni")),
            )
            for obdobi in polozka.get("hospitalizace", [])
        ),
        "zsu_stav": polozka.get("zsu_stav", STAV_NEZJISTENO),
        "zsu_datum": _datum(polozka.get("zsu_datum")),
        "umrti_stav": polozka.get("umrti_stav", STAV_NEZJISTENO),
        "umrti_datum": _datum(polozka.get("umrti_datum")),
        "pracoviste": polozka.get("pracoviste"),
        "charakteristika_pracoviste": polozka.get("charakteristika_pracoviste"),
        "okres_pracoviste": polozka.get("okres_pracoviste"),
        "ekonomicka_cinnost_pracoviste": polozka.get("ekonomicka_cinnost_pracoviste"),
        "uraz_pracoviste_zamestnavatele": polozka.get("uraz_pracoviste_zamestnavatele"),
        "druh_vykonavane_prace": polozka.get("druh_vykonavane_prace"),
        "cz_isco_kod": polozka.get("cz_isco_kod"),
        "cz_isco_nazev": polozka.get("cz_isco_nazev"),
        "pohlavi": polozka.get("pohlavi"),
        "statni_obcanstvi": polozka.get("statni_obcanstvi"),
        "vztah_k_zamestnavateli": polozka.get("vztah_k_zamestnavateli"),
        "druh_zraneni": polozka.get("druh_zraneni"),
        "zranena_cast_tela": polozka.get("zranena_cast_tela"),
        "cinnost_pri_urazu": polozka.get("cinnost_pri_urazu"),
        "zdroj_urazu": polozka.get("zdroj_urazu"),
        "pricina_urazu": polozka.get("pricina_urazu"),
        "klasifikace_zdroju": polozka.get("klasifikace_zdroju"),
        "klasifikace_pricin": polozka.get("klasifikace_pricin"),
        "hromadny_uraz": polozka.get("hromadny_uraz"),
        "celkovy_pocet_zranenych": polozka.get("celkovy_pocet_zranenych"),
        "vek_let": polozka.get("vek_let"),
        "delka_zamestnani_mesice": polozka.get("delka_zamestnani_mesice"),
        "doba_od_zacatku_smeny": polozka.get("doba_od_zacatku_smeny"),
        "cas_urazu": polozka.get("cas_urazu"),
        "misto_urazu": polozka.get("misto_urazu"),
    }


def _pripravit_souhrn_importu(polozka, umisteni, chyby) -> dict | None:
    if type(polozka) is not dict:
        return None
    vysledek = {klic: polozka.get(klic) for klic in _SOUHRN_KLICE}
    vysledek["prumerna_delka_ukoncene_dpn"] = _cislo(
        polozka.get("prumerna_delka_ukoncene_dpn")
    )
    if all(
        vysledek.get(klic) is None
        for klic in _SOUHRN_KLICE
        if klic not in {"rok", "mesic", "klasifikace_zdroju", "klasifikace_pricin"}
    ):
        chyby.append(
            PolozkaValidaceImportu(
                UROVEN_CHYBA,
                umisteni,
                "Souhrnný údaj musí obsahovat aspoň jednu hodnotu.",
            )
        )
        return None
    return vysledek


def _pripravit_vstup_importu(polozka, umisteni, chyby) -> dict | None:
    if type(polozka) is not dict:
        return None
    vysledek = {
        "rok": polozka.get("rok"),
        "mesic": polozka.get("mesic"),
        "prumerny_pocet_zamestnancu": _cislo(polozka.get("prumerny_pocet_zamestnancu")),
        "odpracovane_hodiny": polozka.get("odpracovane_hodiny"),
    }
    if (
        vysledek["prumerny_pocet_zamestnancu"] is None
        and vysledek["odpracovane_hodiny"] is None
    ):
        chyby.append(
            PolozkaValidaceImportu(
                UROVEN_CHYBA,
                umisteni,
                "Historický statistický vstup musí obsahovat aspoň jeden údaj.",
            )
        )
        return None
    return vysledek


def _datum(value):
    if value is None:
        return None
    if type(value) is not str:
        raise HistorickaEvidenceChyba("Datum musí být text RRRR-MM-DD, nebo chybět.")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HistorickaEvidenceChyba("Datum není platný kalendářní den.") from exc


def _cislo(value):
    if value is None:
        return None
    if type(value) is bool:
        return value
    if type(value) is int:
        return Decimal(value)
    if type(value) is float:
        return Decimal(str(value))
    return value


def _upozorneni_ciselniku(polozka, umisteni, upozorneni) -> None:
    zdroje = {
        "zdroj_urazu": set(kniha_urazu_ciselnik_service.zdroj_urazu()),
        "pricina_urazu": set(kniha_urazu_ciselnik_service.pricina_urazu()),
        "druh_zraneni": set(kniha_urazu_ciselnik_service.druh_zraneni()),
        "zranena_cast_tela": set(kniha_urazu_ciselnik_service.zranena_cast_tela()),
        "cinnost_pri_urazu": set(kniha_urazu_ciselnik_service.cinnost_pri_urazu()),
        "charakteristika_pracoviste": set(
            kniha_urazu_ciselnik_service.charakteristika_pracoviste()
        ),
    }
    for klic, hodnoty in zdroje.items():
        hodnota = polozka.get(klic)
        if type(hodnota) is str and hodnota.strip() and hodnota not in hodnoty:
            upozorneni.append(
                PolozkaValidaceImportu(
                    UROVEN_UPOZORNENI,
                    f"{umisteni}.{klic}",
                    "Hodnota není v současném číselníku. Původní údaj zůstane beze změny.",
                )
            )
    druh = polozka.get("druh_urazu")
    zname = {
        DRUH_BEZ_PRACOVNI_NESCHOPNOSTI,
        DRUH_S_DPN_NEPRESAHUJICI_3,
        DRUH_S_DPN_DELSI_NEZ_3,
        DRUH_ZAVAZNY,
        DRUH_SMRTELNY,
    }
    if type(druh) is str and druh.strip() and druh not in zname:
        upozorneni.append(
            PolozkaValidaceImportu(
                UROVEN_UPOZORNENI,
                f"{umisteni}.druh_urazu",
                "Druh úrazu není v současném číselníku. Původní údaj zůstane beze změny.",
            )
        )


def _prekryv_v_souboru(urazy, souhrny, vstupy, chyby) -> None:
    for uraz in urazy:
        for souhrn in souhrny:
            if _obdobi_se_prekryvaji(
                uraz["rok_vzniku"],
                uraz["mesic_vzniku"]
                if uraz["datum_vzniku"] is None
                else uraz["datum_vzniku"].month,
                souhrn["rok"],
                souhrn.get("mesic"),
            ):
                chyby.append(
                    PolozkaValidaceImportu(
                        UROVEN_CHYBA,
                        "",
                        "Jednotlivé úrazy a souhrnné údaje se v importu překrývají.",
                    )
                )
                return
    videné_souhrny = []
    for souhrn in souhrny:
        for predchozi in videné_souhrny:
            if souhrn["rok"] == predchozi["rok"] and (
                souhrn.get("mesic") == predchozi.get("mesic")
                or souhrn.get("mesic") is None
                or predchozi.get("mesic") is None
            ):
                chyby.append(
                    PolozkaValidaceImportu(
                        UROVEN_CHYBA,
                        "",
                        "Souhrnné údaje se v importu překrývají.",
                    )
                )
                return
        videné_souhrny.append(souhrn)
    videne_vstupy = []
    for vstup in vstupy:
        for predchozi in videne_vstupy:
            if vstup["rok"] == predchozi["rok"] and (
                vstup.get("mesic") == predchozi.get("mesic")
                or vstup.get("mesic") is None
                or predchozi.get("mesic") is None
            ):
                chyby.append(
                    PolozkaValidaceImportu(
                        UROVEN_CHYBA,
                        "",
                        "Historické statistické vstupy se v importu překrývají.",
                    )
                )
                return
        videne_vstupy.append(vstup)


def _proti_evidenci(urazy, souhrny, vstupy, chyby) -> None:
    from core.database.session import get_session
    from moduly.statistiky.sluzby import historicka_evidence as evidence

    session = get_session()
    try:
        for uraz in urazy:
            mesic = uraz["mesic_vzniku"]
            if uraz["datum_vzniku"] is not None and mesic is None:
                mesic = uraz["datum_vzniku"].month
            try:
                evidence._overit_hranici_obdobi(
                    session, uraz["rok_vzniku"], mesic, uraz["datum_vzniku"]
                )
                evidence._overit_knihu(
                    session, uraz["rok_vzniku"], mesic, uraz["datum_vzniku"]
                )
                evidence._overit_souhrn_proti_urazu(session, uraz["rok_vzniku"], mesic)
            except HistorickaEvidenceChyba as exc:
                chyby.append(PolozkaValidaceImportu(UROVEN_CHYBA, "urazy", str(exc)))
        for souhrn in souhrny:
            try:
                evidence._overit_hranici_obdobi(
                    session, souhrn["rok"], souhrn.get("mesic"), None
                )
                evidence._overit_knihu(session, souhrn["rok"], souhrn.get("mesic"), None)
                evidence._overit_uraz_proti_souhrnu(
                    session, souhrn["rok"], souhrn.get("mesic")
                )
                evidence._overit_souhrn_obdobi(
                    session, souhrn["rok"], souhrn.get("mesic"), None
                )
            except HistorickaEvidenceChyba as exc:
                chyby.append(PolozkaValidaceImportu(UROVEN_CHYBA, "souhrny", str(exc)))
        for vstup in vstupy:
            try:
                evidence._overit_hranici_obdobi(
                    session, vstup["rok"], vstup.get("mesic"), None
                )
                evidence._overit_vstup_obdobi(
                    session, vstup["rok"], vstup.get("mesic"), None
                )
                evidence._overit_zivy_vstup(session, vstup["rok"], vstup.get("mesic"))
            except HistorickaEvidenceChyba as exc:
                chyby.append(PolozkaValidaceImportu(UROVEN_CHYBA, "vstupy", str(exc)))
    finally:
        session.close()


def _obdobi_se_prekryvaji(rok_a, mesic_a, rok_b, mesic_b) -> bool:
    if rok_a != rok_b:
        return False
    if mesic_a is None or mesic_b is None:
        return True
    return mesic_a == mesic_b


def _otisk(data: dict) -> str:
    telo = {
        "urazy": data.get("urazy", []),
        "souhrny": data.get("souhrny", []),
        "vstupy": data.get("vstupy", []),
    }
    kanon = json.dumps(telo, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(kanon.encode("utf-8")).hexdigest()


def _souhrn_chyb(vysledek: VysledekValidaceImportu) -> str:
    if not vysledek.chyby:
        return "Import nelze provést."
    prvni = vysledek.chyby[0]
    if prvni.umisteni:
        return f"{prvni.umisteni}: {prvni.zprava}"
    return prvni.zprava


def _cesta(zaklad: str, dalsi: str) -> str:
    return dalsi if not zaklad else f"{zaklad}.{dalsi}"


def _readme() -> str:
    return (
        "Importní balíček historické evidence pracovních úrazů\n\n"
        "Manažer BOZP tento balíček jen vytvoří. Import zpracuje sám,\n"
        "bez AI a bez internetové služby.\n"
        "Schéma je ve složce schema, vzor ve složce priklady,\n"
        "instrukce ve složce instrukce. Číselníky a organizační\n"
        "struktura jsou podklady. Balíček neobsahuje osobní údaje.\n"
    )


def _ciselniky_pro_balicek() -> dict:
    return {
        "poznamka": (
            "Současné číselníky jsou podklad. Staré kódy se při importu "
            "nepřevádějí a zůstanou s označením použité klasifikace."
        ),
        "druh_urazu": [
            DRUH_BEZ_PRACOVNI_NESCHOPNOSTI,
            DRUH_S_DPN_NEPRESAHUJICI_3,
            DRUH_S_DPN_DELSI_NEZ_3,
            DRUH_ZAVAZNY,
            DRUH_SMRTELNY,
        ],
        "zdroj_urazu": kniha_urazu_ciselnik_service.zdroj_urazu(),
        "pricina_urazu": kniha_urazu_ciselnik_service.pricina_urazu(),
        "druh_zraneni": kniha_urazu_ciselnik_service.druh_zraneni(),
        "zranena_cast_tela": kniha_urazu_ciselnik_service.zranena_cast_tela(),
        "cinnost_pri_urazu": kniha_urazu_ciselnik_service.cinnost_pri_urazu(),
        "charakteristika_pracoviste": kniha_urazu_ciselnik_service.charakteristika_pracoviste(),
        "cz_isco": kniha_urazu_ciselnik_service.cz_isco(),
        "statni_obcanstvi": kniha_urazu_ciselnik_service.statni_obcanstvi(),
        "vztah_k_zamestnavateli": [
            polozka
            for polozka in kniha_urazu_ciselnik_service.vztahy_k_zamestnavateli()
            if polozka
        ],
        "okresy": kniha_urazu_ciselnik_service.okresy(),
    }


def _organizacni_struktura() -> dict:
    from core.database.session import get_session
    from sqlalchemy import select

    session = get_session()
    try:
        rows = session.scalars(select(Workplace).order_by(Workplace.id)).all()
        return {
            "poznamka": "Organizační struktura bez osobních údajů.",
            "polozky": [
                {
                    "id": row.id,
                    "parent_id": row.parent_id,
                    "typ": WORKPLACE_ITEM_TYPE_LABELS.get(row.item_type, row.item_type),
                    "nazev": row.name,
                    "aktivni": bool(row.active),
                }
                for row in rows
            ],
        }
    finally:
        session.close()
