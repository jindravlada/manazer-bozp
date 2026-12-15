"""Absolutní ukazatele pracovní úrazovosti.

Každý evidovaný případ jedné osoby se počítá jednou. Závažný a smrtelný
úraz se smí překrývat s jednoznačně určenou DPN. Kategorie s DPN a bez DPN
se nepřekrývají. Při rozporu vstupů není úraz ani v jedné z nich a je
metodicky nejednoznačný. Chybějící údaj kategorii nezaloží. Délka
neukončené pracovní neschopnosti se počítá k předanému rozhodnému dni.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from moduly.statistiky.jadro.druhy import (
    druh_je_smrtelny,
    druh_je_zavazny,
    druh_rika_bez_dpn,
    druh_rika_dpn_delsi_nez_3,
    druh_rika_dpn_ne_delsi_nez_3,
    druh_rika_s_dpn,
)
from moduly.statistiky.jadro.modely import AnonymizovanyPracovniUraz, SledovaneObdobi


@dataclass(frozen=True, slots=True)
class KlasifikacePracovnihoUrazu:
    """Zařazení jednoho případu k rozhodnému dni.

    ``metodicky_nejednoznacny`` znamená, že se údaje o DPN rozcházejí.
    Takový úraz není zároveň s DPN a bez DPN. Délka se z druhu nedopočítává.
    """

    zapocten: bool
    bez_dpn: bool
    s_dpn: bool
    dpn_delsi_nez_3_kalendarni_dny: bool
    zavazny: bool
    smrtelny: bool
    metodicky_nejednoznacny: bool


@dataclass(frozen=True, slots=True)
class AbsolutniUkazateleUrazovosti:
    celkem: int
    bez_dpn: int
    s_dpn: int
    dpn_delsi_nez_3_kalendarni_dny: int
    zavazne: int
    smrtelne: int
    metodicky_nejednoznacne: int


def klasifikovat_pracovni_uraz(
    uraz: AnonymizovanyPracovniUraz,
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
) -> KlasifikacePracovnihoUrazu:
    """Zařadí jeden úraz. Mimo období zůstane ``zapocten`` nepravda."""
    _zkontrolovat_vstupy(uraz, obdobi, rozhodny_den)
    return _klasifikovat(uraz, obdobi, rozhodny_den)


def spocitat_absolutni_ukazatele(
    urazy: list[AnonymizovanyPracovniUraz] | tuple[AnonymizovanyPracovniUraz, ...],
    obdobi: SledovaneObdobi,
    *,
    rozhodny_den: date,
) -> AbsolutniUkazateleUrazovosti:
    """Spočítá absolutní ukazatele úrazů se vznikem ve sledovaném období."""
    if type(obdobi) is not SledovaneObdobi:
        raise TypeError("Sledované období musí být SledovaneObdobi.")
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být datum.")

    celkem = 0
    bez_dpn = 0
    s_dpn = 0
    dpn_delsi_nez_3 = 0
    zavazne = 0
    smrtelne = 0
    nejednoznacne = 0

    for uraz in urazy:
        if type(uraz) is not AnonymizovanyPracovniUraz:
            raise TypeError("Úraz musí být AnonymizovanyPracovniUraz.")
        klasifikace = _klasifikovat(uraz, obdobi, rozhodny_den)
        if not klasifikace.zapocten:
            continue
        celkem += 1
        bez_dpn += klasifikace.bez_dpn
        s_dpn += klasifikace.s_dpn
        dpn_delsi_nez_3 += klasifikace.dpn_delsi_nez_3_kalendarni_dny
        zavazne += klasifikace.zavazny
        smrtelne += klasifikace.smrtelny
        nejednoznacne += klasifikace.metodicky_nejednoznacny

    return AbsolutniUkazateleUrazovosti(
        celkem=celkem,
        bez_dpn=bez_dpn,
        s_dpn=s_dpn,
        dpn_delsi_nez_3_kalendarni_dny=dpn_delsi_nez_3,
        zavazne=zavazne,
        smrtelne=smrtelne,
        metodicky_nejednoznacne=nejednoznacne,
    )


def _zkontrolovat_vstupy(
    uraz: AnonymizovanyPracovniUraz,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> None:
    if type(uraz) is not AnonymizovanyPracovniUraz:
        raise TypeError("Úraz musí být AnonymizovanyPracovniUraz.")
    if type(obdobi) is not SledovaneObdobi:
        raise TypeError("Sledované období musí být SledovaneObdobi.")
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být datum.")


def _klasifikovat(
    uraz: AnonymizovanyPracovniUraz,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> KlasifikacePracovnihoUrazu:
    vznikla, zacatek_po_rozhodnem, delka = _datova_dpn(uraz, rozhodny_den)
    bez_z_druhu = druh_rika_bez_dpn(uraz.druh_urazu)
    s_z_druhu = druh_rika_s_dpn(uraz.druh_urazu)
    nad3_z_druhu = druh_rika_dpn_delsi_nez_3(uraz.druh_urazu)
    ne_nad3_z_druhu = druh_rika_dpn_ne_delsi_nez_3(uraz.druh_urazu)
    bez_narok = bez_z_druhu or uraz.bez_pracovni_neschopnosti is True
    # Textový druh nesmí založit DPN, která k rozhodnému dni ještě nezačala.
    s_z_druhu_k_dni = s_z_druhu and not zacatek_po_rozhodnem
    s_narok = vznikla or s_z_druhu_k_dni
    nad3_z_dat = delka is not None and delka > 3
    ne_nad3_z_dat = delka is not None and delka <= 3

    spor_bez_a_s = bez_narok and (s_z_druhu or vznikla or zacatek_po_rozhodnem)
    spor_druh_a_budouci_zacatek = s_z_druhu and zacatek_po_rozhodnem
    spor_delky = (
        not spor_bez_a_s
        and not spor_druh_a_budouci_zacatek
        and s_narok
        and (
            (nad3_z_druhu and ne_nad3_z_dat)
            or (ne_nad3_z_druhu and nad3_z_dat)
        )
    )

    if spor_bez_a_s or spor_druh_a_budouci_zacatek:
        bez_dpn = False
        s_dpn = False
        delsi_nez_3 = False
        nejednoznacny = True
    elif spor_delky:
        bez_dpn = False
        s_dpn = True
        delsi_nez_3 = False
        nejednoznacny = True
    else:
        bez_dpn = bez_narok
        s_dpn = s_narok
        delsi_nez_3 = s_dpn and (nad3_z_dat or (nad3_z_druhu and delka is None))
        nejednoznacny = False

    zapocten = uraz.datum_vzniku is not None and obdobi.obsahuje(uraz.datum_vzniku)
    return KlasifikacePracovnihoUrazu(
        zapocten=zapocten,
        bez_dpn=bez_dpn,
        s_dpn=s_dpn,
        dpn_delsi_nez_3_kalendarni_dny=delsi_nez_3,
        zavazny=druh_je_zavazny(uraz.druh_urazu),
        smrtelny=druh_je_smrtelny(uraz.druh_urazu),
        metodicky_nejednoznacny=nejednoznacny,
    )


def _datova_dpn(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
) -> tuple[bool, bool, int | None]:
    """Vrátí (vznikla k rozhodnému dni, začátek je až po něm, známá délka).

    Začátek až po rozhodném dni není vzniklá DPN a délku nezakládá.
    Neplatný interval délku nemá. Chybějící začátek není úraz bez DPN.
    """
    if uraz.dpn_od is None:
        return False, False, None
    if uraz.dpn_od > rozhodny_den:
        return False, True, None
    if uraz.dpn_do is None:
        return True, False, (rozhodny_den - uraz.dpn_od).days + 1
    if uraz.dpn_do < uraz.dpn_od:
        return True, False, None
    return True, False, (uraz.dpn_do - uraz.dpn_od).days + 1
