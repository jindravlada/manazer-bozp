"""Diagnostika kvality dat pro statistiky.

Služba jen čte existující evidenci a používá už zavedené výpočty
a validační důvody. Nic neukládá a měsíční vstupy nedoplňuje.
Aktuální počet zaměstnanců nenahrazuje průměrný měsíční počet.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date
from decimal import Decimal

from moduly.kniha_urazu.sluzby.accident_service import accident_service
from moduly.nastaveni.sluzby.settings_service import settings_service
from moduly.statistiky.jadro.dny_dpn import DUVOD_NEPLATNY_INTERVAL
from moduly.statistiky.jadro.hospitalizace import (
    DUVOD_HOSPITALIZACE_BEZ_DELKY,
    DUVOD_NEPLATNY_INTERVAL_HOSPITALIZACE,
    DUVOD_ROZPOR_HOSPITALIZACE,
    spocitat_hospitalizaci,
)
from moduly.statistiky.jadro.kvalita_dat import (
    OBLAST_HISTORIE,
    OBLAST_UPLNOST_OBDOBI,
    OBLAST_NEJEDNOZNACNE,
    OBLAST_NEMOCI,
    OBLAST_URAZY,
    OBLAST_VSTUPY,
    OBLAST_ZAMESTNANCI,
    OBLASTI,
    POZNAMKA_VOLITELNY,
    STAV_NEUPLNY,
    STAV_ROZPORNY,
    STAV_UPLNY,
    NalezKvality,
    PrehledKvalityDat,
    sestavit_oblast,
    stav_z_duvodu,
)
from moduly.statistiky.jadro.modely import (
    STAV_HOSPITALIZACE_ANO,
    ZDROJ_HISTORICKY,
    MesicniStatistickyVstup,
    RocniStatistickyVstup,
    SledovaneObdobi,
    SouhrnnyStatistickyUdaj,
)
from moduly.kniha_urazu.sluzby.accident_umrti_vazba import je_smrtelny_druh
from moduly.kniha_urazu.sluzby.cz_isco_urazu import (
    DUVOD_ROZPOR_CZ_ISCO,
    cz_isco_v_rozporu_s_druhem,
)
from moduly.statistiky.jadro.nasledky_urazu import (
    DUVOD_ROZPOR_UMRTI_SMRTELNY,
    DUVOD_UMRTI_URAZU_BEZ_DATA,
    DUVOD_ZSU_URAZU_BEZ_DATA,
)
from moduly.statistiky.jadro.nemoci import (
    DUVOD_DPN_BEZ_OBDOBI,
    DUVOD_NEZJISTENA_DPN,
    DUVOD_UMRTI_BEZ_DATA,
    DUVOD_ZSU_BEZ_DATA,
    STAV_ANO,
    STAV_NE,
    STAV_NEZJISTENO,
    _usek_k_dni,
)
from moduly.statistiky.jadro.obdobi_dpn import chybi_zacatek_dpn, neplatny_interval_dpn
from moduly.statistiky.jadro.relativni import (
    DUVOD_CHYBEJICI_HODINY,
    DUVOD_CHYBEJICI_POCET_ZAMESTNANCU,
    sestavit_vstupy_obdobi,
)
from moduly.statistiky.jadro.souhrny import (
    DUVOD_CHYBEJICI_UDAJ_SOUHRNU,
    DUVOD_SOUHRN_MIMO_CELE_OBDOBI,
    DUVOD_SOUHRN_PO_ROZHODNEM_DNI,
    souhrn_muze_patrit_do_obdobi,
    souhrn_patri_do_obdobi,
    usek_souhrnu,
)
from moduly.statistiky.jadro.vypocet import (
    klasifikovat_pracovni_uraz,
    uraz_muze_patrit_do_obdobi,
    uraz_patri_do_obdobi,
)
from moduly.statistiky.sluzby.historicka_evidence import (
    nacti_historicke_urazy,
    nacti_historicke_vstupy,
    nacti_souhrnne_udaje,
)
from moduly.statistiky.sluzby.nemoci_souvisejici import nacti_nemoci
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import (
    DUVOD_NEURCENY_URAZ,
    DUVOD_PREKRYV_KNIHY,
    DUVOD_REZIM,
    REZIM_HISTORICKA,
    REZIM_SPOLECNA,
    REZIM_ZIVA,
    _historicky_uraz,
    _nastal_k_rozhodnemu_dni,
    _patri_do_ziveho_rezimu,
    _prekryva_knihu,
    _useky_knihy,
    _vstupy_rezimu,
)
from moduly.statistiky.sluzby.statisticke_zazemi import (
    nacti_hranici_zive_evidence,
    nacti_mesicni_vstupy,
)
from moduly.statistiky.sluzby.snimek_evidence import se_snimkem_evidence
from moduly.statistiky.sluzby.ziva_evidence import nacti_urazy

_REZIMY = frozenset({REZIM_ZIVA, REZIM_HISTORICKA, REZIM_SPOLECNA})
_SOUHRNNE_POCTY = (
    "pocet_celkem",
    "pocet_bez_dpn",
    "pocet_s_dpn",
    "pocet_dpn_delsi_nez_3",
    "pocet_zavaznych",
    "pocet_smrtelnych",
)

DUVOD_CHYBI_DATUM = "Chybí datum vzniku úrazu."
DUVOD_CHYBI_DRUH = "Chybí druh úrazu."
DUVOD_CHYBI_PRACOVISTE = "Chybí organizační zařazení."
DUVOD_CHYBI_CZ_ISCO = "Chybí CZ-ISCO."
DUVOD_CHYBI_POHLAVI = "Chybí pohlaví."
DUVOD_CHYBI_VEK = "Chybí věk nebo datum narození."
DUVOD_CHYBI_DELKA = "Chybí délka zaměstnání nebo datum nástupu."
DUVOD_CHYBI_ZRANENI = "Chybí druh zranění."
DUVOD_CHYBI_CAST = "Chybí zraněná část těla."
DUVOD_CHYBI_CINNOST = "Chybí činnost při úrazu."
DUVOD_CHYBI_ZDROJ = "Chybí zdroj úrazu."
DUVOD_CHYBI_PRICINA = "Chybí příčina úrazu."
DUVOD_CHYBI_MISTO = "Chybí místo úrazu."
DUVOD_CHYBI_CAS = "Chybí čas úrazu."
DUVOD_CHYBI_ZACIATEK_DPN = "Vyplněný konec DPN nemá začátek."
DUVOD_ROZPOR_KLASIFIKACE = (
    "Klasifikace úrazu je k rozhodnému dni metodicky nejednoznačná nebo rozporná."
)
DUVOD_ZAMESTNANEC_POHLAVI = "Chybí pohlaví."
DUVOD_ZAMESTNANEC_NAROZENI = "Chybí datum narození."
DUVOD_ZAMESTNANEC_NASTUP = "Chybí datum nástupu."
DUVOD_ZAMESTNANEC_NASTUP_POZDEJI = "Datum nástupu je po dni vyhodnocení."
DUVOD_ZAMESTNANEC_NAROZENI_POZDEJI = "Datum narození je po dni vyhodnocení."
DUVOD_ZAMESTNANEC_CZ_ISCO = "Chybí CZ-ISCO."
DUVOD_ZAMESTNANEC_ZARAZENI = "Chybí organizační zařazení."
POZNAMKA_HISTORIE_ZIVA = (
    "Při zdroji Pouze živá evidence se historická statistická data nevyhodnocují."
)


@se_snimkem_evidence
def sestavit_prehled_kvality_dat(
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
    rezim: str,
    dnes: date,
) -> PrehledKvalityDat:
    if type(obdobi) is not SledovaneObdobi:
        raise TypeError("Sledované období musí být SledovaneObdobi.")
    if type(rozhodny_den) is not date or type(dnes) is not date:
        raise TypeError("Rozhodný den musí být datum.")
    if rezim not in _REZIMY:
        raise ValueError(DUVOD_REZIM)
    urazy = _urazy_v_obdobi(obdobi, rozhodny_den, rezim)
    historie_poznamka = (
        POZNAMKA_HISTORIE_ZIVA if rezim == REZIM_ZIVA else POZNAMKA_VOLITELNY
    )
    return PrehledKvalityDat(
        oblasti=(
            sestavit_oblast(
                OBLAST_URAZY,
                dict(OBLASTI)[OBLAST_URAZY],
                _nalezy_urazu(urazy),
                poznamka=POZNAMKA_VOLITELNY,
            ),
            sestavit_oblast(
                OBLAST_NEJEDNOZNACNE,
                dict(OBLASTI)[OBLAST_NEJEDNOZNACNE],
                _nalezy_nejednoznacne(urazy, obdobi, rozhodny_den),
            ),
            sestavit_oblast(
                OBLAST_HISTORIE,
                dict(OBLASTI)[OBLAST_HISTORIE],
                _nalezy_historie(obdobi, rozhodny_den, rezim),
                poznamka=historie_poznamka,
            ),
            sestavit_oblast(
                OBLAST_UPLNOST_OBDOBI,
                dict(OBLASTI)[OBLAST_UPLNOST_OBDOBI],
                _nalezy_uplnosti_obdobi(obdobi, rezim),
                poznamka=(
                    "Nepotvrzená úplnost období není chybou jednotlivých záznamů. "
                    "Potvrzení nenahrazuje chybějící statistické vstupy."
                ),
            ),
            sestavit_oblast(
                OBLAST_VSTUPY,
                dict(OBLASTI)[OBLAST_VSTUPY],
                _nalezy_vstupu(obdobi, rezim),
            ),
            sestavit_oblast(
                OBLAST_NEMOCI,
                dict(OBLASTI)[OBLAST_NEMOCI],
                _nalezy_nemoci(obdobi, rozhodny_den),
                poznamka=POZNAMKA_VOLITELNY,
            ),
            sestavit_oblast(
                OBLAST_ZAMESTNANCI,
                dict(OBLASTI)[OBLAST_ZAMESTNANCI],
                _nalezy_zamestnancu(dnes),
                poznamka=POZNAMKA_VOLITELNY,
            ),
        )
    )


def _nalezy_urazu(urazy: tuple[tuple[str, object, dict], ...]) -> tuple[NalezKvality, ...]:
    nalezy: list[NalezKvality] = []
    for identifikace, uraz, udaje in urazy:
        duvody = _duvody_uplnosti_urazu(uraz, udaje)
        nalezy.append(
            NalezKvality(
                identifikace,
                stav_z_duvodu(neuplne=duvody, rozporne=()),
                duvody,
                accident_id=udaje.get("accident_id"),
            )
        )
    return tuple(nalezy)


def _nalezy_nejednoznacne(
    urazy: tuple[tuple[str, object, dict], ...],
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> tuple[NalezKvality, ...]:
    nalezy: list[NalezKvality] = []
    for identifikace, uraz, udaje in urazy:
        klasifikace = klasifikovat_pracovni_uraz(
            uraz, obdobi, rozhodny_den=rozhodny_den
        )
        hospitalizace = spocitat_hospitalizaci(
            (uraz,),
            obdobi,
            rozhodny_den=rozhodny_den,
        )
        duvod_hospitalizace = hospitalizace.pocet_urazu.duvod or ""
        rozpory: list[str] = []
        if chybi_zacatek_dpn(uraz):
            rozpory.append(DUVOD_CHYBI_ZACIATEK_DPN)
        if neplatny_interval_dpn(uraz):
            rozpory.append(DUVOD_NEPLATNY_INTERVAL)
        if DUVOD_ROZPOR_HOSPITALIZACE in duvod_hospitalizace:
            rozpory.append(DUVOD_ROZPOR_HOSPITALIZACE)
        if DUVOD_NEPLATNY_INTERVAL_HOSPITALIZACE in duvod_hospitalizace:
            rozpory.append(DUVOD_NEPLATNY_INTERVAL_HOSPITALIZACE)
        if klasifikace.metodicky_nejednoznacny and not rozpory:
            rozpory.append(DUVOD_ROZPOR_KLASIFIKACE)
        elif klasifikace.metodicky_nejednoznacny:
            rozpory.append(DUVOD_ROZPOR_KLASIFIKACE)
        if cz_isco_v_rozporu_s_druhem(
            udaje.get("druh_prace"),
            udaje.get("cz_isco_kod"),
            udaje.get("cz_isco_nazev"),
        ):
            rozpory.append(DUVOD_ROZPOR_CZ_ISCO)
        if je_smrtelny_druh(uraz.druh_urazu) and udaje.get("umrti_stav") != STAV_ANO:
            rozpory.append(DUVOD_ROZPOR_UMRTI_SMRTELNY)
        nalezy.append(
            NalezKvality(
                identifikace,
                stav_z_duvodu(neuplne=(), rozporne=tuple(dict.fromkeys(rozpory))),
                tuple(dict.fromkeys(rozpory)),
                accident_id=udaje.get("accident_id"),
            )
        )
    return tuple(nalezy)


def _nalezy_historie(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    rezim: str,
) -> tuple[NalezKvality, ...]:
    if rezim == REZIM_ZIVA:
        return ()
    nalezy: list[NalezKvality] = []
    zive = nacti_urazy(obdobi, rozhodny_den=rozhodny_den)
    kniha_useky = _useky_knihy(zive)
    for ulozeny in nacti_historicke_urazy():
        uraz = _historicky_uraz(ulozeny, rozhodny_den)
        if not _nastal_k_rozhodnemu_dni(uraz, rozhodny_den):
            continue
        identifikace = f"Historický úraz {ulozeny.id}"
        if _prekryva_knihu(ulozeny, kniha_useky):
            nalezy.append(
                NalezKvality(identifikace, STAV_ROZPORNY, (DUVOD_PREKRYV_KNIHY,))
            )
            continue
        if uraz_muze_patrit_do_obdobi(uraz, obdobi, rozhodny_den):
            nalezy.append(
                NalezKvality(identifikace, STAV_NEUPLNY, (DUVOD_NEURCENY_URAZ,))
            )
            continue
        if not uraz_patri_do_obdobi(uraz, obdobi, rozhodny_den):
            continue
        duvody = []
        if ulozeny.datum_vzniku is None:
            duvody.append(DUVOD_NEURCENY_URAZ)
        nalezy.append(
            NalezKvality(
                identifikace,
                stav_z_duvodu(neuplne=tuple(duvody), rozporne=()),
                tuple(duvody),
            )
        )
    for souhrn in nacti_souhrnne_udaje():
        jadro = _souhrn_jadra(souhrn)
        identifikace = (
            f"Souhrn {souhrn.rok}"
            if souhrn.mesic is None
            else f"Souhrn {souhrn.mesic:02d}/{souhrn.rok}"
        )
        if _prekryva_usek(usek_souhrnu(jadro), kniha_useky):
            if souhrn_patri_do_obdobi(jadro, obdobi, rozhodny_den) or souhrn_muze_patrit_do_obdobi(
                jadro, obdobi, rozhodny_den
            ):
                nalezy.append(
                    NalezKvality(identifikace, STAV_ROZPORNY, (DUVOD_PREKRYV_KNIHY,))
                )
            continue
        if souhrn_muze_patrit_do_obdobi(jadro, obdobi, rozhodny_den):
            zacatek, konec = usek_souhrnu(jadro)
            duvod = (
                DUVOD_SOUHRN_PO_ROZHODNEM_DNI
                if konec > rozhodny_den
                else DUVOD_SOUHRN_MIMO_CELE_OBDOBI
            )
            nalezy.append(NalezKvality(identifikace, STAV_NEUPLNY, (duvod,)))
            continue
        if not souhrn_patri_do_obdobi(jadro, obdobi, rozhodny_den):
            continue
        duvody = []
        if any(getattr(souhrn, klic) is None for klic in _SOUHRNNE_POCTY):
            duvody.append(DUVOD_CHYBEJICI_UDAJ_SOUHRNU)
        nalezy.append(
            NalezKvality(
                identifikace,
                stav_z_duvodu(neuplne=tuple(duvody), rozporne=()),
                tuple(duvody),
            )
        )
    return tuple(nalezy)


def _nalezy_uplnosti_obdobi(
    obdobi: SledovaneObdobi,
    rezim: str,
) -> tuple[NalezKvality, ...]:
    from moduly.statistiky.sluzby.uplnost_evidence import (
        DUVOD_CASTECNE_OBDOBI,
        DUVOD_NEPOTVRZENE_OBDOBI,
        mesic_je_castecne_potvrzen,
        mesic_je_cely_potvrzen,
    )

    if rezim == REZIM_ZIVA:
        return ()
    hranice = nacti_hranici_zive_evidence()
    if hranice is None:
        return ()
    nalezy: list[NalezKvality] = []
    rok, mesic = obdobi.zacatek.year, obdobi.zacatek.month
    while (rok, mesic) <= (obdobi.konec.year, obdobi.konec.month):
        prvni = date(rok, mesic, 1)
        posledni = date(rok, mesic, monthrange(rok, mesic)[1])
        if posledni < hranice and posledni >= obdobi.zacatek and prvni <= obdobi.konec:
            identifikace = f"{mesic:02d}/{rok}"
            if mesic_je_cely_potvrzen(rok, mesic):
                nalezy.append(NalezKvality(identifikace, STAV_UPLNY, ()))
            elif mesic_je_castecne_potvrzen(rok, mesic):
                nalezy.append(
                    NalezKvality(identifikace, STAV_NEUPLNY, (DUVOD_CASTECNE_OBDOBI,))
                )
            else:
                nalezy.append(
                    NalezKvality(identifikace, STAV_NEUPLNY, (DUVOD_NEPOTVRZENE_OBDOBI,))
                )
        if mesic == 12:
            rok += 1
            mesic = 1
        else:
            mesic += 1
    return tuple(nalezy)


def _nalezy_vstupu(obdobi: SledovaneObdobi, rezim: str) -> tuple[NalezKvality, ...]:
    mesicni, rocni = _vstupy_rezimu(
        rezim,
        nacti_mesicni_vstupy(),
        nacti_historicke_vstupy(),
    )
    sestavit_vstupy_obdobi(obdobi, mesicni, rocni)
    podle_mesice = {(item.rok, item.mesic): item for item in mesicni}
    podle_roku = {item.rok: item for item in rocni}
    nalezy: list[NalezKvality] = []
    rok, mesic = obdobi.zacatek.year, obdobi.zacatek.month
    while (rok, mesic) <= (obdobi.konec.year, obdobi.konec.month):
        posledni = monthrange(rok, mesic)[1]
        prvni_den = date(rok, mesic, 1)
        posledni_den = date(rok, mesic, posledni)
        zacatek = obdobi.zacatek if obdobi.zacatek > prvni_den else prvni_den
        konec_casti = obdobi.konec if obdobi.konec < posledni_den else posledni_den
        uplny = zacatek == prvni_den and konec_casti == posledni_den
        pocet, hodiny = _hodnoty_vstupu(
            rok, mesic, obdobi, podle_mesice, podle_roku
        )
        duvody = []
        if pocet is None:
            duvody.append(DUVOD_CHYBEJICI_POCET_ZAMESTNANCU)
        if uplny and hodiny is None:
            duvody.append(DUVOD_CHYBEJICI_HODINY)
        nalezy.append(
            NalezKvality(
                f"{mesic:02d}/{rok}",
                stav_z_duvodu(neuplne=tuple(duvody), rozporne=()),
                tuple(duvody),
            )
        )
        if mesic == 12:
            rok += 1
            mesic = 1
        else:
            mesic += 1
    return tuple(nalezy)


def _hodnoty_vstupu(
    rok: int,
    mesic: int,
    obdobi: SledovaneObdobi,
    podle_mesice: dict[tuple[int, int], MesicniStatistickyVstup],
    podle_roku: dict[int, RocniStatistickyVstup],
) -> tuple[Decimal | None, int | None]:
    if (
        obdobi.zacatek <= date(rok, 1, 1)
        and date(rok, 12, 31) <= obdobi.konec
        and rok in podle_roku
    ):
        rocni = podle_roku[rok]
        return rocni.prumerny_pocet_zamestnancu, rocni.odpracovane_hodiny
    vstup = podle_mesice.get((rok, mesic))
    if vstup is None:
        return None, None
    return vstup.prumerny_pocet_zamestnancu, vstup.odpracovane_hodiny


def _nalezy_nemoci(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> tuple[NalezKvality, ...]:
    nalezy: list[NalezKvality] = []
    for ulozena in nacti_nemoci():
        nemoc = ulozena.nemoc
        if not _nemoc_vstupuje_do_obdobi(nemoc, obdobi, rozhodny_den):
            continue
        duvody = []
        if nemoc.dpn_stav == STAV_NEZJISTENO:
            duvody.append(DUVOD_NEZJISTENA_DPN)
        if nemoc.dpn_stav == STAV_ANO and not nemoc.obdobi_dpn:
            duvody.append(DUVOD_DPN_BEZ_OBDOBI)
        if nemoc.zsu_stav == STAV_ANO and nemoc.zsu_datum is None:
            duvody.append(DUVOD_ZSU_BEZ_DATA)
        if nemoc.umrti_stav == STAV_ANO and nemoc.umrti_datum is None:
            duvody.append(DUVOD_UMRTI_BEZ_DATA)
        nalezy.append(
            NalezKvality(
                f"Případ {ulozena.id}, uznání {nemoc.datum_uznani.strftime('%d.%m.%Y')}",
                stav_z_duvodu(neuplne=tuple(duvody), rozporne=()),
                tuple(duvody),
            )
        )
    return tuple(nalezy)


def _nalezy_zamestnancu(dnes: date) -> tuple[NalezKvality, ...]:
    pracoviste = {
        item.id: item.name
        for item in settings_service.get_workplaces(include_inactive=True)
    }
    nalezy: list[NalezKvality] = []
    for worker in settings_service.get_workers(include_inactive=False):
        duvody = []
        pohlavi = _text(getattr(worker, "pohlavi", None))
        if pohlavi not in {"Muž", "Žena"}:
            duvody.append(DUVOD_ZAMESTNANEC_POHLAVI)
        narozeni = getattr(worker, "birth_date", None)
        if narozeni is None:
            duvody.append(DUVOD_ZAMESTNANEC_NAROZENI)
        elif narozeni > dnes:
            duvody.append(DUVOD_ZAMESTNANEC_NAROZENI_POZDEJI)
        nastup = getattr(worker, "employment_start_date", None)
        if nastup is None:
            duvody.append(DUVOD_ZAMESTNANEC_NASTUP)
        elif nastup > dnes:
            duvody.append(DUVOD_ZAMESTNANEC_NASTUP_POZDEJI)
        if not _text(getattr(worker, "cz_isco_kod", None)) and not _text(
            getattr(worker, "cz_isco_nazev", None)
        ):
            duvody.append(DUVOD_ZAMESTNANEC_CZ_ISCO)
        if not worker.workplace_id or worker.workplace_id not in pracoviste:
            duvody.append(DUVOD_ZAMESTNANEC_ZARAZENI)
        nalezy.append(
            NalezKvality(
                worker.display_name,
                stav_z_duvodu(neuplne=tuple(duvody), rozporne=()),
                tuple(duvody),
                worker_id=int(worker.id),
            )
        )
    return tuple(nalezy)


def _urazy_v_obdobi(
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
    rezim: str,
) -> tuple[tuple[str, object, dict], ...]:
    vysledek: list[tuple[str, object, dict]] = []
    hranice = nacti_hranici_zive_evidence()
    zive = nacti_urazy(obdobi, rozhodny_den=rozhodny_den)
    kniha_useky = _useky_knihy(zive)
    if rezim in {REZIM_ZIVA, REZIM_SPOLECNA}:
        for polozka in zive:
            if not _patri_do_ziveho_rezimu(polozka, hranice, rezim):
                continue
            _pridat_zivy(vysledek, polozka, obdobi, rozhodny_den)
    if rezim == REZIM_HISTORICKA:
        for polozka in zive:
            if polozka.uraz.zdroj != ZDROJ_HISTORICKY:
                continue
            _pridat_zivy(vysledek, polozka, obdobi, rozhodny_den)
    if rezim in {REZIM_HISTORICKA, REZIM_SPOLECNA}:
        for ulozeny in nacti_historicke_urazy():
            uraz = _historicky_uraz(ulozeny, rozhodny_den)
            if _prekryva_knihu(ulozeny, kniha_useky):
                continue
            if not _nastal_k_rozhodnemu_dni(uraz, rozhodny_den):
                continue
            if not (
                uraz_patri_do_obdobi(uraz, obdobi, rozhodny_den)
                or uraz_muze_patrit_do_obdobi(uraz, obdobi, rozhodny_den)
            ):
                continue
            vysledek.append(
                (
                    f"Historický úraz {ulozeny.id}",
                    uraz,
                    {
                        "pracoviste": ulozeny.pracoviste,
                        "cz_isco": ulozeny.cz_isco_kod or ulozeny.cz_isco_nazev,
                        "cz_isco_kod": ulozeny.cz_isco_kod,
                        "cz_isco_nazev": ulozeny.cz_isco_nazev,
                        "druh_prace": ulozeny.druh_vykonavane_prace,
                        "pohlavi": ulozeny.pohlavi,
                        "vek": ulozeny.vek_let,
                        "delka": ulozeny.delka_zamestnani_mesice,
                        "druh_zraneni": ulozeny.druh_zraneni,
                        "cast_tela": ulozeny.zranena_cast_tela,
                        "cinnost": ulozeny.cinnost_pri_urazu,
                        "zdroj": ulozeny.zdroj_urazu,
                        "pricina": ulozeny.pricina_urazu,
                        "misto": ulozeny.misto_urazu,
                        "charakteristika": ulozeny.charakteristika_pracoviste,
                        "cas": ulozeny.cas_urazu,
                        "zsu_stav": ulozeny.zsu_stav,
                        "zsu_datum": ulozeny.zsu_datum,
                        "umrti_stav": ulozeny.umrti_stav,
                        "umrti_datum": ulozeny.umrti_datum,
                        "ziva": False,
                        "accident_id": None,
                    },
                )
            )
    return tuple(vysledek)


def _pridat_zivy(vysledek, polozka, obdobi, rozhodny_den) -> None:
    if not _nastal_k_rozhodnemu_dni(polozka.uraz, rozhodny_den):
        return
    if not (
        uraz_patri_do_obdobi(polozka.uraz, obdobi, rozhodny_den)
        or uraz_muze_patrit_do_obdobi(polozka.uraz, obdobi, rozhodny_den)
    ):
        return
    accident = accident_service.get_by_id(polozka.accident_id)
    cislo = (getattr(accident, "number", "") or "").strip() or str(polozka.accident_id)
    datum = (
        polozka.uraz.datum_vzniku.strftime("%d.%m.%Y")
        if polozka.uraz.datum_vzniku
        else "bez data"
    )
    vysledek.append(
        (
            f"Úraz {cislo}, {datum}",
            polozka.uraz,
            {
                "pracoviste": polozka.charakteristika.pracoviste,
                "cz_isco": polozka.charakteristika.cz_isco_kod
                or polozka.charakteristika.cz_isco_nazev,
                "cz_isco_kod": polozka.charakteristika.cz_isco_kod,
                "cz_isco_nazev": polozka.charakteristika.cz_isco_nazev,
                "druh_prace": polozka.charakteristika.druh_vykonavane_prace,
                "pohlavi": polozka.charakteristika.pohlavi,
                "vek": polozka.vek_let,
                "delka": polozka.delka_zamestnani_mesice,
                "druh_zraneni": polozka.charakteristika.druh_zraneni,
                "cast_tela": polozka.charakteristika.zranena_cast_tela,
                "cinnost": polozka.charakteristika.cinnost_pri_urazu,
                "zdroj": polozka.charakteristika.zdroj_urazu,
                "pricina": polozka.charakteristika.pricina_urazu,
                "misto": polozka.charakteristika.misto_urazu,
                "charakteristika": polozka.charakteristika.charakteristika_pracoviste,
                "cas": polozka.charakteristika.cas_urazu,
                "zsu_stav": polozka.zsu_stav,
                "zsu_datum": polozka.zsu_datum,
                "umrti_stav": polozka.umrti_stav,
                "umrti_datum": polozka.umrti_datum,
                "ziva": True,
                "accident_id": polozka.accident_id,
            },
        )
    )


def _duvody_uplnosti_urazu(uraz, udaje: dict) -> tuple[str, ...]:
    duvody: list[str] = []
    if uraz.datum_vzniku is None:
        duvody.append(DUVOD_CHYBI_DATUM if udaje["ziva"] else DUVOD_NEURCENY_URAZ)
    if not _text(uraz.druh_urazu):
        duvody.append(DUVOD_CHYBI_DRUH)
    if not _text(udaje["pracoviste"]):
        duvody.append(DUVOD_CHYBI_PRACOVISTE)
    if not _text(udaje["cz_isco"]):
        duvody.append(DUVOD_CHYBI_CZ_ISCO)
    if not _text(udaje["pohlavi"]):
        duvody.append(DUVOD_CHYBI_POHLAVI)
    if udaje["vek"] is None:
        duvody.append(DUVOD_CHYBI_VEK)
    if udaje["delka"] is None:
        duvody.append(DUVOD_CHYBI_DELKA)
    if not _text(udaje["druh_zraneni"]):
        duvody.append(DUVOD_CHYBI_ZRANENI)
    if not _text(udaje["cast_tela"]):
        duvody.append(DUVOD_CHYBI_CAST)
    if not _text(udaje["cinnost"]):
        duvody.append(DUVOD_CHYBI_CINNOST)
    if not _text(udaje["zdroj"]):
        duvody.append(DUVOD_CHYBI_ZDROJ)
    if not _text(udaje["pricina"]):
        duvody.append(DUVOD_CHYBI_PRICINA)
    if not _text(udaje["misto"]) and (
        udaje["ziva"] or not _text(udaje.get("charakteristika"))
    ):
        duvody.append(DUVOD_CHYBI_MISTO)
    if not _text(udaje["cas"]):
        duvody.append(DUVOD_CHYBI_CAS)
    if _hospitalizace_ano_bez_udaju(uraz):
        duvody.append(DUVOD_HOSPITALIZACE_BEZ_DELKY)
    if udaje["zsu_stav"] == STAV_ANO and udaje["zsu_datum"] is None:
        duvody.append(DUVOD_ZSU_URAZU_BEZ_DATA)
    if udaje["umrti_stav"] == STAV_ANO and udaje["umrti_datum"] is None:
        duvody.append(DUVOD_UMRTI_URAZU_BEZ_DATA)
    return tuple(duvody)


def _hospitalizace_ano_bez_udaju(uraz) -> bool:
    """Potvrzená hospitalizace bez období nebo známé délky je neúplná.

    Neplatný interval se diagnostikuje jako rozpor, proto sem nepatří.
    """
    if uraz.stav_hospitalizace != STAV_HOSPITALIZACE_ANO:
        return False
    for epizoda in uraz.hospitalizace:
        if (
            epizoda.zahajeni is not None
            or epizoda.ukonceni is not None
            or epizoda.znama_delka is not None
        ):
            return False
    return True


def _souhrn_jadra(souhrn) -> SouhrnnyStatistickyUdaj:
    return SouhrnnyStatistickyUdaj(
        rok=souhrn.rok,
        mesic=souhrn.mesic,
        pocet_celkem=souhrn.pocet_celkem,
        pocet_bez_dpn=souhrn.pocet_bez_dpn,
        pocet_s_dpn=souhrn.pocet_s_dpn,
        pocet_dpn_delsi_nez_3=souhrn.pocet_dpn_delsi_nez_3,
        pocet_zavaznych=souhrn.pocet_zavaznych,
        pocet_smrtelnych=souhrn.pocet_smrtelnych,
        dny_dpn=souhrn.dny_dpn,
        pocet_zsu=souhrn.pocet_zsu,
        pocet_umrti=souhrn.pocet_umrti,
        dny_hospitalizace=souhrn.dny_hospitalizace,
        prumerna_delka_ukoncene_dpn=souhrn.prumerna_delka_ukoncene_dpn,
    )


def _prekryva_usek(
    usek: tuple[date, date],
    kniha_useky: tuple[tuple[date, date], ...],
) -> bool:
    zacatek, konec = usek
    return any(not (konec < kniha[0] or zacatek > kniha[1]) for kniha in kniha_useky)


def _nemoc_vstupuje_do_obdobi(nemoc, obdobi: SledovaneObdobi, rozhodny_den: date) -> bool:
    """Případ patří do diagnostiky, pokud vstupuje do statistiky období.

    Uznání v období nestačí. Dříve uznaný případ se bere i tehdy, když
    jeho ZSU, úmrtí nebo DPN vstupují do ukazatelů sledovaného období,
    nebo když potvrzený následek nemá potřebné datum.
    """
    if nemoc.datum_uznani > rozhodny_den:
        return False
    if obdobi.obsahuje(nemoc.datum_uznani):
        return True
    if nemoc.zsu_stav == STAV_ANO and (
        nemoc.zsu_datum is None
        or (nemoc.zsu_datum <= rozhodny_den and obdobi.obsahuje(nemoc.zsu_datum))
    ):
        return True
    if nemoc.umrti_stav == STAV_ANO and (
        nemoc.umrti_datum is None
        or (nemoc.umrti_datum <= rozhodny_den and obdobi.obsahuje(nemoc.umrti_datum))
    ):
        return True
    if nemoc.dpn_stav == STAV_NE:
        return False
    if not nemoc.obdobi_dpn:
        return True
    return any(
        _usek_k_dni(obdobi_dpn, rozhodny_den, obdobi) is not None
        for obdobi_dpn in nemoc.obdobi_dpn
    )


def _text(hodnota: object) -> str | None:
    if type(hodnota) is not str:
        return None
    text = hodnota.strip()
    return text or None
