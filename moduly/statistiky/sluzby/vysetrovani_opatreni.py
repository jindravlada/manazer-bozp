"""Přehled vyšetřování pracovních úrazů a nápravných opatření.

Služba jen čte. Úrazy vybírá podle data vzniku ve sledovaném období.
Stav vyšetřování a opatření vyhodnotí k rozhodnému dni. Chybějící údaj
nenahrazuje nulou. Historický úraz bez údajů o vyšetřování nepovažuje
za nevyšetřený.
"""

from __future__ import annotations

import json
from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select

from core.database.session import get_session
from core.shared.constants import ENTITY_FINDING, ENTITY_MU_INVESTIGATION
from core.shared.modely.finding import Finding
from moduly.statistiky.jadro.modely import ZDROJ_HISTORICKY, SledovaneObdobi
from moduly.statistiky.jadro.profil import StatistickyProfil
from moduly.statistiky.jadro.vypocet import klasifikovat_pracovni_uraz, uraz_patri_do_obdobi
from moduly.statistiky.sluzby.historicka_evidence import nacti_historicke_urazy
from moduly.statistiky.sluzby.prehled import (
    STAV_NEDOSTUPNY_ZOBRAZENI,
    STAV_NEUPLNY_ZOBRAZENI,
    STAV_UPLNY_ZOBRAZENI,
    BodGrafu,
)
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import (
    REZIM_HISTORICKA,
    REZIM_SPOLECNA,
    REZIM_ZIVA,
    _historicky_uraz,
    _nastal_k_rozhodnemu_dni,
    _patri_do_ziveho_rezimu,
    _prekryva_knihu,
    _useky_knihy,
    spocitat_spolecne_vyhodnoceni,
)
from moduly.statistiky.sluzby.statisticke_zazemi import nacti_hranici_zive_evidence
from moduly.statistiky.sluzby.snimek_evidence import se_snimkem_evidence
from moduly.statistiky.sluzby.ziva_evidence import nacti_urazy
from moduly.ukoly.constants import TASK_TYPE_CORRECTIVE
from moduly.ukoly.modely.task import Task
from moduly.vysetrovani_mu.constants import (
    MU_STATUS_DOKONCENO,
    MU_STATUS_ODLOZENO,
    MU_STATUS_PROBIHA,
    SOURCE_TYPE_ACCIDENT,
)
from moduly.vysetrovani_mu.modely.mu_investigation import MuInvestigation

ZOBRAZENI_VYSETROVANI = "vysetrovani"
ZOBRAZENI_OPATRENI = "opatreni"
ZOBRAZENI_VYVOJ = "vyvoj"
ZOBRAZENI = (
    (ZOBRAZENI_VYSETROVANI, "Stav vyšetřování pracovních úrazů"),
    (ZOBRAZENI_OPATRENI, "Stav nápravných opatření"),
    (ZOBRAZENI_VYVOJ, "Časový vývoj plnění nápravných opatření"),
)

NEZJISTENO = "Nezjištěno"
_LEGACY_MEASURE_SOURCE = "kniha_urazu_opatreni"
_DVE_MISTA = Decimal("0.01")
_MESICE = (
    "Leden",
    "Únor",
    "Březen",
    "Duben",
    "Květen",
    "Červen",
    "Červenec",
    "Srpen",
    "Září",
    "Říjen",
    "Listopad",
    "Prosinec",
)


@dataclass(frozen=True, slots=True)
class PrehledVysetrovaniOpatreni:
    informace: str
    nazev_grafu: str
    zobrazeni: str
    sloupce: tuple[str, ...]
    radky: tuple[tuple[str, ...], ...]
    skupiny: tuple[tuple[str, int], ...]
    body: tuple[BodGrafu, ...]
    pocet_urazu: int
    urazy_s_vysetrovanim: int
    urazy_bez_vysetrovani: int
    urazy_s_dokoncenym: int
    urazy_nezjistene: int
    vysetrovani_rozpracovana: int
    vysetrovani_odlozena: int
    vysetrovani_dokoncena: int
    podil_dokoncenych: str
    pocet_opatreni: int | None
    opatreni_splnena: int | None
    opatreni_nesplnena_v_terminu: int | None
    opatreni_nesplnena_po_terminu: int | None
    opatreni_ceka_kontrola: int | None
    podil_splnenych: str
    podil_v_terminu: str
    stav: str


@dataclass(frozen=True, slots=True)
class _Uraz:
    accident_id: int | None
    historicky_bez_vazby: bool


@dataclass(frozen=True, slots=True)
class _Vysetrovani:
    id: int
    accident_id: int
    stav: str
    odlozene: bool


@dataclass(frozen=True, slots=True)
class _Opatreni:
    id: int
    splnene: bool
    ceka_kontrolu: bool
    v_terminu: bool | None
    po_terminu: bool | None
    datum_splneni: date | None
    termin: date | None
    vcasnost: bool | None
    stav_nezjisteny: bool


@se_snimkem_evidence
def sestavit_prehled_vysetrovani_opatreni(
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
    rezim: str,
    profil: StatistickyProfil,
    zobrazeni: str = ZOBRAZENI_VYSETROVANI,
) -> PrehledVysetrovaniOpatreni:
    if zobrazeni not in dict(ZOBRAZENI):
        zobrazeni = ZOBRAZENI_VYSETROVANI
    vyhodnoceni = spocitat_spolecne_vyhodnoceni(
        obdobi,
        rozhodny_den=rozhodny_den,
        rezim=rezim,
        profil=profil,
    )
    urazy = _nacti_urazy(obdobi, rozhodny_den, rezim)
    kniha_ids = tuple(sorted({uraz.accident_id for uraz in urazy if uraz.accident_id}))
    vysetrovani = _nacti_vysetrovani(kniha_ids, rozhodny_den)
    podle_urazu: dict[int, list[_Vysetrovani]] = {}
    for polozka in vysetrovani:
        podle_urazu.setdefault(polozka.accident_id, []).append(polozka)

    s_vysetrovanim = 0
    bez_vysetrovani = 0
    s_dokoncenym = 0
    nezjistene = 0
    for uraz in urazy:
        stav = _stav_urazu(uraz, podle_urazu.get(uraz.accident_id or 0, ()))
        if stav == "s_vysetrovanim":
            s_vysetrovanim += 1
        elif stav == "bez_vysetrovani":
            bez_vysetrovani += 1
        elif stav == "dokoncene":
            s_vysetrovanim += 1
            s_dokoncenym += 1
        else:
            nezjistene += 1
    souhrny = vyhodnoceni.prispevek_souhrnu.pocet_celkem
    nezjistene += souhrny
    pocet_urazu = len(urazy) + souhrny

    rozpracovana = sum(1 for polozka in vysetrovani if polozka.stav == "rozpracovane")
    odlozena = sum(1 for polozka in vysetrovani if polozka.odlozene)
    dokoncena = sum(1 for polozka in vysetrovani if polozka.stav == "dokoncene")
    znamy_stav = s_vysetrovanim + bez_vysetrovani
    podil_dokoncenych = _podil(s_dokoncenym, znamy_stav)

    opatreni = _nacti_opatreni(kniha_ids, rozhodny_den) if kniha_ids else ()
    jen_bez_vazby = not kniha_ids and (
        any(uraz.historicky_bez_vazby for uraz in urazy) or souhrny > 0
    )
    opatreni_dostupna = not jen_bez_vazby
    if opatreni_dostupna:
        pocet_opatreni = len(opatreni)
        splnena = sum(1 for polozka in opatreni if polozka.splnene)
        v_terminu = sum(1 for polozka in opatreni if polozka.v_terminu is True)
        po_terminu = sum(1 for polozka in opatreni if polozka.po_terminu is True)
        ceka = sum(1 for polozka in opatreni if polozka.ceka_kontrolu)
        znamy_stav_opatreni = sum(1 for polozka in opatreni if not polozka.stav_nezjisteny)
        podil_splnenych = _podil(splnena, znamy_stav_opatreni)
        hodnotitelna = tuple(polozka for polozka in opatreni if polozka.vcasnost is not None)
        podil_v_terminu = _podil(
            sum(1 for polozka in hodnotitelna if polozka.vcasnost is True),
            len(hodnotitelna),
        )
    else:
        pocet_opatreni = None
        splnena = None
        v_terminu = None
        po_terminu = None
        ceka = None
        podil_splnenych = "Nedostupné"
        podil_v_terminu = "Nedostupné"

    skupiny_vysetrovani = (
        ("S dokončeným vyšetřováním", s_dokoncenym),
        ("S rozpracovaným vyšetřováním", s_vysetrovanim - s_dokoncenym),
        ("Bez evidovaného vyšetřování", bez_vysetrovani),
        (NEZJISTENO, nezjistene),
    )
    skupiny_opatreni = ()
    if opatreni_dostupna:
        skupiny_opatreni = (
            ("Splněná", splnena or 0),
            ("Čeká na kontrolu", ceka or 0),
            (
                "Nesplněná v termínu",
                sum(
                    1
                    for polozka in opatreni
                    if polozka.v_terminu is True and not polozka.ceka_kontrolu
                ),
            ),
            (
                "Nesplněná po termínu",
                sum(
                    1
                    for polozka in opatreni
                    if polozka.po_terminu is True and not polozka.ceka_kontrolu
                ),
            ),
            (
                "Nesplněná bez termínu",
                sum(
                    1
                    for polozka in opatreni
                    if not polozka.splnene
                    and not polozka.ceka_kontrolu
                    and polozka.v_terminu is None
                    and polozka.po_terminu is None
                ),
            ),
        )
    body = _body_vyvoje(opatreni, obdobi, rozhodny_den) if opatreni_dostupna else ()

    if zobrazeni == ZOBRAZENI_OPATRENI:
        skupiny = tuple((nazev, pocet) for nazev, pocet in skupiny_opatreni if pocet)
        nazev_grafu = "Stav nápravných opatření pracovních úrazů"
        radky = _radky_opatreni(
            pocet_opatreni,
            splnena,
            v_terminu,
            po_terminu,
            ceka,
            podil_splnenych,
            podil_v_terminu,
            opatreni,
        )
    elif zobrazeni == ZOBRAZENI_VYVOJ:
        skupiny = ()
        nazev_grafu = "Kumulativní vývoj plnění nápravných opatření"
        radky = _radky_vyvoje(body)
    else:
        skupiny = tuple((nazev, pocet) for nazev, pocet in skupiny_vysetrovani if pocet)
        nazev_grafu = "Stav vyšetřování pracovních úrazů"
        radky = _radky_vysetrovani(
            pocet_urazu,
            s_vysetrovanim,
            bez_vysetrovani,
            rozpracovana,
            odlozena,
            dokoncena,
            s_dokoncenym,
            nezjistene,
            podil_dokoncenych,
        )

    stav = STAV_UPLNY_ZOBRAZENI
    if pocet_urazu == 0:
        stav = STAV_NEDOSTUPNY_ZOBRAZENI
    elif nezjistene or not opatreni_dostupna or any(
        polozka.stav_nezjisteny
        or (
            polozka.v_terminu is None
            and polozka.po_terminu is None
            and not polozka.splnene
        )
        for polozka in opatreni
    ):
        stav = STAV_NEUPLNY_ZOBRAZENI

    return PrehledVysetrovaniOpatreni(
        informace=_informace(
            profil,
            pocet_urazu,
            nezjistene,
            souhrny,
            opatreni_dostupna,
            zobrazeni,
            body,
        ),
        nazev_grafu=nazev_grafu,
        zobrazeni=zobrazeni,
        sloupce=("Ukazatel", "Hodnota", "Poznámka"),
        radky=radky,
        skupiny=skupiny,
        body=body,
        pocet_urazu=pocet_urazu,
        urazy_s_vysetrovanim=s_vysetrovanim,
        urazy_bez_vysetrovani=bez_vysetrovani,
        urazy_s_dokoncenym=s_dokoncenym,
        urazy_nezjistene=nezjistene,
        vysetrovani_rozpracovana=rozpracovana,
        vysetrovani_odlozena=odlozena,
        vysetrovani_dokoncena=dokoncena,
        podil_dokoncenych=podil_dokoncenych,
        pocet_opatreni=pocet_opatreni,
        opatreni_splnena=splnena,
        opatreni_nesplnena_v_terminu=v_terminu,
        opatreni_nesplnena_po_terminu=po_terminu,
        opatreni_ceka_kontrola=ceka,
        podil_splnenych=podil_splnenych,
        podil_v_terminu=podil_v_terminu,
        stav=stav,
    )


def _nacti_urazy(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    rezim: str,
) -> tuple[_Uraz, ...]:
    hranice = nacti_hranici_zive_evidence()
    zive = nacti_urazy(obdobi, rozhodny_den=rozhodny_den)
    kniha_useky = _useky_knihy(zive)
    urazy: list[_Uraz] = []
    if rezim in {REZIM_ZIVA, REZIM_SPOLECNA}:
        for polozka in zive:
            if not _patri_do_ziveho_rezimu(polozka, hranice, rezim):
                continue
            if not _nastal_k_rozhodnemu_dni(polozka.uraz, rozhodny_den):
                continue
            if not _patri(polozka.uraz, obdobi, rozhodny_den):
                continue
            urazy.append(_Uraz(polozka.accident_id, False))
    if rezim == REZIM_HISTORICKA:
        for polozka in zive:
            if polozka.uraz.zdroj != ZDROJ_HISTORICKY:
                continue
            if not _nastal_k_rozhodnemu_dni(polozka.uraz, rozhodny_den):
                continue
            if not _patri(polozka.uraz, obdobi, rozhodny_den):
                continue
            urazy.append(_Uraz(polozka.accident_id, False))
    if rezim in {REZIM_HISTORICKA, REZIM_SPOLECNA}:
        for ulozeny in nacti_historicke_urazy():
            if _prekryva_knihu(ulozeny, kniha_useky):
                continue
            uraz = _historicky_uraz(ulozeny, rozhodny_den)
            if not _nastal_k_rozhodnemu_dni(uraz, rozhodny_den):
                continue
            if not _patri(uraz, obdobi, rozhodny_den):
                continue
            urazy.append(_Uraz(None, True))
    return tuple(urazy)


def _patri(uraz, obdobi: SledovaneObdobi, rozhodny_den: date) -> bool:
    klasifikace = klasifikovat_pracovni_uraz(uraz, obdobi, rozhodny_den=rozhodny_den)
    return bool(klasifikace.zapocten and uraz_patri_do_obdobi(uraz, obdobi, rozhodny_den))


def _nacti_vysetrovani(
    accident_ids: tuple[int, ...],
    rozhodny_den: date,
) -> tuple[_Vysetrovani, ...]:
    if not accident_ids:
        return ()
    with get_session() as session:
        zaznamy = session.scalars(
            select(MuInvestigation).where(
                MuInvestigation.source_type == SOURCE_TYPE_ACCIDENT,
                MuInvestigation.source_id.in_(accident_ids),
            )
        ).all()
        vysledek = []
        videno: set[int] = set()
        for zaznam in zaznamy:
            if zaznam.id in videno or zaznam.source_id not in accident_ids:
                continue
            videno.add(zaznam.id)
            vysledek.append(
                _Vysetrovani(
                    zaznam.id,
                    int(zaznam.source_id),
                    _stav_vysetrovani(zaznam, rozhodny_den),
                    (zaznam.status or "") == MU_STATUS_ODLOZENO,
                )
            )
        return tuple(vysledek)


def _stav_vysetrovani(zaznam: MuInvestigation, rozhodny_den: date) -> str:
    stav = (zaznam.status or "").strip()
    if stav in {MU_STATUS_PROBIHA, MU_STATUS_ODLOZENO}:
        return "rozpracovane"
    if stav != MU_STATUS_DOKONCENO:
        return "nezjistene"
    uzavreni = _datum_uzavreni(zaznam.zaver_json)
    if uzavreni is None:
        return "nezjistene"
    if uzavreni > rozhodny_den:
        return "rozpracovane"
    return "dokoncene"


def _datum_uzavreni(zaver_json: str | None) -> date | None:
    try:
        payload = json.loads(zaver_json or "{}")
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    hodnota = payload.get("uzavreni_datum")
    if isinstance(hodnota, date):
        return hodnota
    text = str(hodnota or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _stav_urazu(uraz: _Uraz, vysetrovani: tuple[_Vysetrovani, ...] | list[_Vysetrovani]) -> str:
    if uraz.historicky_bez_vazby or uraz.accident_id is None:
        return "nezjistene"
    if not vysetrovani:
        return "bez_vysetrovani"
    if any(polozka.stav == "nezjistene" for polozka in vysetrovani):
        return "nezjistene"
    if any(polozka.stav == "rozpracovane" for polozka in vysetrovani):
        return "s_vysetrovanim"
    if all(polozka.stav == "dokoncene" for polozka in vysetrovani):
        return "dokoncene"
    return "nezjistene"


def _nacti_opatreni(accident_ids: tuple[int, ...], rozhodny_den: date) -> tuple[_Opatreni, ...]:
    ids = set(accident_ids)
    with get_session() as session:
        task_ids = {
            task_id
            for task_id in session.scalars(
                select(Task.id).where(
                    Task.source_module == _LEGACY_MEASURE_SOURCE,
                    Task.source_record_id.in_(ids),
                )
            ).all()
            if isinstance(task_id, int) and task_id > 0
        }
        investigation_ids = {
            investigation_id
            for investigation_id in session.scalars(
                select(MuInvestigation.id).where(
                    MuInvestigation.source_type == SOURCE_TYPE_ACCIDENT,
                    MuInvestigation.source_id.in_(ids),
                )
            ).all()
            if isinstance(investigation_id, int) and investigation_id > 0
        }
        if investigation_ids:
            findings = session.scalars(
                select(Finding).where(
                    Finding.entity_type == ENTITY_MU_INVESTIGATION,
                    Finding.entity_id.in_(investigation_ids),
                )
            ).all()
            finding_ids = {
                finding.id
                for finding in findings
                if isinstance(finding.id, int) and finding.id > 0
            }
            task_ids.update(
                finding.task_id
                for finding in findings
                if isinstance(finding.task_id, int) and finding.task_id > 0
            )
            if finding_ids:
                task_ids.update(
                    task_id
                    for task_id in session.scalars(
                        select(Task.id).where(
                            Task.source_module == ENTITY_FINDING,
                            Task.source_record_id.in_(finding_ids),
                        )
                    ).all()
                    if isinstance(task_id, int) and task_id > 0
                )
        if not task_ids:
            return ()
        ukoly = session.scalars(select(Task).where(Task.id.in_(task_ids))).all()
    vysledek = []
    videno: set[int] = set()
    for ukol in ukoly:
        if ukol.id in videno or ukol.canceled:
            continue
        task_type = str(ukol.task_type or "").strip()
        if task_type not in ("", TASK_TYPE_CORRECTIVE):
            continue
        videno.add(ukol.id)
        vysledek.append(_vyhodnotit_opatreni(ukol, rozhodny_den))
    return tuple(vysledek)


def _vyhodnotit_opatreni(ukol: Task, rozhodny_den: date) -> _Opatreni:
    splneno_k_datu = bool(
        ukol.completed
        and ukol.completed_date is not None
        and ukol.completed_date <= rozhodny_den
    )
    if ukol.completed and ukol.completed_date is None:
        return _Opatreni(
            ukol.id, False, False, None, None, None, ukol.due_date, None, True
        )
    ceka = False
    ukonceno = False
    datum_splneni = None
    if splneno_k_datu:
        if not ukol.requires_verification:
            ukonceno = True
            datum_splneni = ukol.completed_date
        elif ukol.checked_date is not None and ukol.checked_date <= rozhodny_den:
            ukonceno = True
            datum_splneni = ukol.checked_date
        else:
            ceka = True
    v_terminu = None
    po_terminu = None
    if not ukonceno:
        if ukol.due_date is None:
            v_terminu = None
            po_terminu = None
        elif ukol.due_date >= rozhodny_den:
            v_terminu = True
            po_terminu = False
        else:
            v_terminu = False
            po_terminu = True
    vcasnost = None
    if ukonceno and ukol.due_date is not None and ukol.completed_date is not None:
        vcasnost = ukol.completed_date <= ukol.due_date
    elif po_terminu is True:
        vcasnost = False
    return _Opatreni(
        ukol.id,
        ukonceno,
        ceka,
        v_terminu,
        po_terminu,
        datum_splneni,
        ukol.due_date,
        vcasnost,
        False,
    )


def _body_vyvoje(
    opatreni: tuple[_Opatreni, ...],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> tuple[BodGrafu, ...]:
    if not opatreni:
        return ()
    if any(polozka.stav_nezjisteny for polozka in opatreni):
        return ()
    if any(polozka.splnene and polozka.datum_splneni is None for polozka in opatreni):
        return ()
    konec = min(obdobi.konec, rozhodny_den)
    if konec < obdobi.zacatek:
        return ()
    body = []
    rok, mesic = obdobi.zacatek.year, obdobi.zacatek.month
    while (rok, mesic) <= (konec.year, konec.month):
        posledni = date(rok, mesic, monthrange(rok, mesic)[1])
        hranice = min(posledni, konec)
        splnena = sum(
            1
            for polozka in opatreni
            if (
                polozka.splnene
                and polozka.datum_splneni is not None
                and polozka.datum_splneni <= hranice
            )
        )
        popisek = (
            _MESICE[mesic - 1]
            if obdobi.zacatek.year == obdobi.konec.year
            else f"{mesic:02d}/{rok}"
        )
        body.append(
            BodGrafu(
                popisek,
                splnena,
                STAV_UPLNY_ZOBRAZENI,
                f"Opatření splněná do {hranice.day}.{hranice.month}.{hranice.year}.",
            )
        )
        if mesic == 12:
            rok += 1
            mesic = 1
        else:
            mesic += 1
    return tuple(body)


def _podil(pocet: int, zaklad: int) -> str:
    if zaklad <= 0:
        return "Nedostupné"
    hodnota = (Decimal(pocet) * Decimal(100) / Decimal(zaklad)).quantize(
        _DVE_MISTA, rounding=ROUND_HALF_UP
    )
    return f"{hodnota:.2f} %".replace(".", ",")


def _text_poctu(hodnota: int | None) -> str:
    if hodnota is None:
        return "Nedostupné"
    return str(hodnota)


def _radky_vysetrovani(
    pocet_urazu,
    s_vysetrovanim,
    bez_vysetrovani,
    rozpracovana,
    odlozena,
    dokoncena,
    s_dokoncenym,
    nezjistene,
    podil,
) -> tuple[tuple[str, ...], ...]:
    return (
        ("Pracovní úrazy", str(pocet_urazu), "Úrazy se vznikem ve sledovaném období."),
        (
            "Úrazy s evidovaným vyšetřováním",
            str(s_vysetrovanim),
            "Úraz se započte jednou, i když má více vyšetřování MU.",
        ),
        (
            "Úrazy bez evidovaného vyšetřování",
            str(bez_vysetrovani),
            "Absence evidovaného vyšetřování není nesplnění právní povinnosti.",
        ),
        (
            "Úrazy s dokončeným vyšetřováním",
            str(s_dokoncenym),
            "Dokončený jen tehdy, když k rozhodnému dni není žádné vyšetřování otevřené.",
        ),
        (
            "Rozpracovaná vyšetřování",
            str(rozpracovana),
            f"Z toho odložená: {odlozena}. Počítají se jednotlivé spisy.",
        ),
        (
            "Dokončená vyšetřování",
            str(dokoncena),
            "Dokončení se posuzuje podle data uzavření a rozhodného dne.",
        ),
        (
            "Úrazy s nezjištěným stavem vyšetřování",
            str(nezjistene),
            "Historický úraz bez údajů o vyšetřování není automaticky nevyšetřený.",
        ),
        (
            "Podíl úrazů s dokončeným vyšetřováním",
            podil,
            "Podíl se počítá z úrazů se známým stavem vyšetřování.",
        ),
    )


def _radky_opatreni(
    pocet,
    splnena,
    v_terminu,
    po_terminu,
    ceka,
    podil_splnenych,
    podil_v_terminu,
    opatreni: tuple[_Opatreni, ...],
) -> tuple[tuple[str, ...], ...]:
    bez_terminu = sum(
        1
        for polozka in opatreni
        if not polozka.splnene and polozka.v_terminu is None and polozka.po_terminu is None
    )
    return (
        ("Nápravná opatření", _text_poctu(pocet), "Každé opatření se započte jednou."),
        ("Splněná opatření", _text_poctu(splnena), "Splněné je ukončené opatření k rozhodnému dni."),
        (
            "Nesplněná opatření v termínu",
            _text_poctu(v_terminu),
            "Termín k rozhodnému dni ještě neuplynul.",
        ),
        (
            "Nesplněná opatření po termínu",
            _text_poctu(po_terminu),
            "Termín k rozhodnému dni už uplynul.",
        ),
        (
            "Opatření čekající na kontrolu",
            _text_poctu(ceka),
            "Splněno – čeká na kontrolu se počítá mezi nesplněná a uvádí se zvlášť.",
        ),
        (
            "Nesplněná opatření bez termínu",
            str(bez_terminu) if pocet is not None else "Nedostupné",
            "Chybějící termín není nula a opatření se nezařadí mezi včasná ani opožděná.",
        ),
        ("Podíl splněných opatření", podil_splnenych, "Podíl ze všech započtených opatření."),
        (
            "Podíl opatření splněných v termínu",
            podil_v_terminu,
            "Podíl z opatření, u nichž lze včasnost rozhodnout, včetně nesplněných po termínu.",
        ),
    )


def _radky_vyvoje(body: tuple[BodGrafu, ...]) -> tuple[tuple[str, ...], ...]:
    if not body:
        return (
            (
                "Časový vývoj plnění",
                "Nedostupné",
                "Vývoj lze vyhodnotit jen tehdy, když jsou známá data splnění opatření.",
            ),
        )
    return tuple(
        (bod.popisek, "Nedostupné" if bod.hodnota is None else str(bod.hodnota), bod.doplnek)
        for bod in body
    )


def _informace(
    profil: StatistickyProfil,
    pocet_urazu: int,
    nezjistene: int,
    souhrny: int,
    opatreni_dostupna: bool,
    zobrazeni: str,
    body: tuple[BodGrafu, ...],
) -> str:
    casti = [
        f"Pracovní úrazy ve sledovaném období: {pocet_urazu}.",
        f"Metodický profil: {profil.nazev}.",
        "Úrazy se vybírají podle data vzniku. Stav vyšetřování a opatření se vyhodnotí k rozhodnému dni.",
        "Absence evidovaného vyšetřování není automaticky nesplnění právní povinnosti.",
    ]
    if nezjistene:
        casti.append(
            "Úrazy bez údajů o vyšetřování jsou vedeny jako Nezjištěno a nepovažují se za nevyšetřené."
        )
    if souhrny:
        casti.append(
            f"Historické souhrny obsahují {souhrny} úrazů a údaje o vyšetřování u nich nelze doplnit."
        )
    if not opatreni_dostupna:
        casti.append("Nápravná opatření historických úrazů bez vazby na Knihu úrazů nejsou dostupná.")
    if zobrazeni == ZOBRAZENI_VYVOJ and not body:
        casti.append("Časový vývoj plnění opatření nelze z dostupných dat spolehlivě sestavit.")
    if not pocet_urazu:
        casti.append("Ve sledovaném období nejsou evidované pracovní úrazy.")
    return " ".join(casti)
