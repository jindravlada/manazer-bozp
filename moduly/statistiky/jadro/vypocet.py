"""Absolutní ukazatele pracovní úrazovosti.

Každý evidovaný případ jedné osoby se počítá jednou. Závažný a smrtelný
úraz se smí překrývat s jednoznačně určenou DPN. Kategorie s DPN a bez DPN
se nepřekrývají. Chybějící údaj není potvrzená neexistence DPN.

Druh nepřesahující 3 kalendářní dny bez začátku i konce DPN je úraz bez DPN
jen u záznamu ze současné Knihy úrazů. U historického a neznámého zdroje
tento druh sám neexistenci DPN nepotvrzuje. Stejný druh s platným začátkem
k rozhodnému dni je úraz s DPN. Druh delší než 3 kalendářní dny bez začátku
DPN je metodicky nejednoznačný.

Kategorie nad 3 dny se k rozhodnému dni řídí délkou do tohoto dne včetně.
Dny po rozhodném dni se nezapočítávají ani u už ukončené DPN. Celková délka
ukončené DPN se vede zvlášť. Rozpor s druhem se u ukončené DPN posuzuje
podle této celkové délky, u neukončené podle délky k rozhodnému dni.

    Délka je v kalendářních dnech včetně obou krajů. Začátek po rozhodném dni
    ještě nevznikl. Vyplněný konec bez začátku je nejednoznačný a délku nemá.
    Historický úraz s potvrzenou DPN je úraz s DPN i bez intervalu. Známá
    historická délka určí hranici nad 3 dny, pokud interval chybí. Potvrzený
    údaj DPN delší než 3 dny tuto hranici určí i bez délky. Chybějící délka
    i nezjištěný údaj hranici neurčí a počet dnů DPN se z příznaku nedopočítá.
    Pravidla jsou pevná a nečtou uživatelské nastavení.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from moduly.statistiky.jadro.druhy import (
    druh_je_smrtelny,
    druh_je_zavazny,
    druh_rika_bez_dpn,
    druh_rika_dpn_delsi_nez_3,
    druh_rika_dpn_nepresahujici_3,
)
from moduly.statistiky.jadro.modely import (
    ZDROJ_HISTORICKY,
    ZDROJ_KNIHA_URAZU,
    AnonymizovanyPracovniUraz,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.obdobi_dpn import (
    celkova_delka_ukoncenych_obdobi,
    chybi_zacatek_dpn,
    delka_dpn_k_rozhodnemu_dni,
    dpn_vznikla_k_dni,
    ma_zaznam_obdobi_dpn,
    neplatny_interval_dpn,
    zacatek_dpn_po_rozhodnem_dni,
)


@dataclass(frozen=True, slots=True)
class KlasifikacePracovnihoUrazu:
    """Zařazení jednoho případu k rozhodnému dni.

    ``metodicky_nejednoznacny`` znamená rozpor, neplatný nebo neúplný interval
    nebo druh delší než 3 dny bez vzniklé DPN. Rozpor „bez DPN“ a vzniklé DPN
    nedává ani jednu z těchto kategorií. Hranici nad 3 dny určuje délka
    k rozhodnému dni. ``celkova_delka_ukoncene_dpn`` je celý platný interval
    a do této hranice se nepočítá. Délka se z druhu nedopočítává.
    """

    zapocten: bool
    bez_dpn: bool
    s_dpn: bool
    dpn_delsi_nez_3_kalendarni_dny: bool
    zavazny: bool
    smrtelny: bool
    metodicky_nejednoznacny: bool
    delka_dpn_k_rozhodnemu_dni: int | None
    celkova_delka_ukoncene_dpn: int | None
    dpn_urceno: bool = True
    nad_tri_urceno: bool = True
    druh_urcen: bool = True


@dataclass(frozen=True, slots=True)
class AbsolutniUkazateleUrazovosti:
    celkem: int
    bez_dpn: int
    s_dpn: int
    dpn_delsi_nez_3_kalendarni_dny: int
    zavazne: int
    smrtelne: int
    metodicky_nejednoznacne: int
    celkem_uplny: bool = True
    bez_dpn_uplny: bool = True
    s_dpn_uplny: bool = True
    nad_tri_uplny: bool = True
    zavazne_uplny: bool = True
    smrtelne_uplny: bool = True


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
    bez_dpn_uplny = True
    s_dpn_uplny = True
    nad_tri_uplny = True
    zavazne_uplny = True
    smrtelne_uplny = True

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
        if not klasifikace.dpn_urceno:
            bez_dpn_uplny = False
            s_dpn_uplny = False
            nad_tri_uplny = False
        if not klasifikace.nad_tri_urceno:
            nad_tri_uplny = False
        if not klasifikace.druh_urcen:
            zavazne_uplny = False
            smrtelne_uplny = False

    return AbsolutniUkazateleUrazovosti(
        celkem=celkem,
        bez_dpn=bez_dpn,
        s_dpn=s_dpn,
        dpn_delsi_nez_3_kalendarni_dny=dpn_delsi_nez_3,
        zavazne=zavazne,
        smrtelne=smrtelne,
        metodicky_nejednoznacne=nejednoznacne,
        bez_dpn_uplny=bez_dpn_uplny,
        s_dpn_uplny=s_dpn_uplny,
        nad_tri_uplny=nad_tri_uplny,
        zavazne_uplny=zavazne_uplny,
        smrtelne_uplny=smrtelne_uplny,
    )


def uraz_patri_do_obdobi(
    uraz: AnonymizovanyPracovniUraz,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> bool:
    """Zařadí úraz jen podle známé přesnosti. Chybějící datum nedoplňuje.

    Úraz se známým datem patří do období, jen když datum leží v období.
    Úraz známý jen rokem nebo měsícem se započte jen tehdy, když sledované
    období pokrývá celý známý úsek a ten úsek už k rozhodnému dni skončil.
    """
    if uraz.datum_vzniku is not None:
        return obdobi.obsahuje(uraz.datum_vzniku)
    zacatek, konec = _znamy_usek(uraz)
    if zacatek is None or konec is None:
        return False
    if konec > rozhodny_den:
        return False
    return obdobi.zacatek <= zacatek and konec <= obdobi.konec


def uraz_muze_patrit_do_obdobi(
    uraz: AnonymizovanyPracovniUraz,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> bool:
    """Řekne, zda úraz bez přesného data může do období patřit."""
    if uraz_patri_do_obdobi(uraz, obdobi, rozhodny_den):
        return False
    if uraz.datum_vzniku is not None:
        return False
    zacatek, konec = _znamy_usek(uraz)
    if zacatek is None or konec is None:
        return False
    if zacatek > rozhodny_den:
        return False
    return not (konec < obdobi.zacatek or zacatek > obdobi.konec)


def _znamy_usek(
    uraz: AnonymizovanyPracovniUraz,
) -> tuple[date | None, date | None]:
    from calendar import monthrange

    rok = uraz.rok_vzniku
    if rok is None:
        return None, None
    if uraz.mesic_vzniku is None:
        return date(rok, 1, 1), date(rok, 12, 31)
    posledni = monthrange(rok, uraz.mesic_vzniku)[1]
    return date(rok, uraz.mesic_vzniku, 1), date(rok, uraz.mesic_vzniku, posledni)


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
    vznikla, zacatek_po_rozhodnem, delka_k_dni, celkova = _datova_dpn(
        uraz, rozhodny_den
    )
    druh_do_3 = druh_rika_dpn_nepresahujici_3(uraz.druh_urazu)
    druh_nad_3 = druh_rika_dpn_delsi_nez_3(uraz.druh_urazu)
    obe_data_prazdna = not ma_zaznam_obdobi_dpn(uraz)
    # Pravidlo Knihy se nevztahuje na historický ani neznámý zdroj.
    bez_z_knihy = (
        uraz.zdroj == ZDROJ_KNIHA_URAZU and druh_do_3 and obe_data_prazdna
    )
    bez_narok = (
        druh_rika_bez_dpn(uraz.druh_urazu)
        or uraz.bez_pracovni_neschopnosti is True
        or bez_z_knihy
    )
    historicky = uraz.zdroj == ZDROJ_HISTORICKY
    historicka_delka = (
        uraz.znama_delka_dpn
        if historicky and obe_data_prazdna and uraz.znama_delka_dpn is not None
        else None
    )
    historicky_nad3 = uraz.dpn_delsi_nez_3 if historicky else None
    s_z_historie = uraz.s_pracovni_neschopnosti is True or (
        historicka_delka is not None and historicka_delka > 0
    ) or historicky_nad3 is True
    s_narok = vznikla or s_z_historie
    # U ukončené DPN druh porovnáváme s celou délkou, hranici nad 3 dny
    # v této klasifikaci určuje jen délka k rozhodnému dni.
    delka_pro_rozpor = celkova if celkova is not None else delka_k_dni
    if delka_pro_rozpor is None:
        delka_pro_rozpor = historicka_delka
    nad3_k_dni = delka_k_dni is not None and delka_k_dni > 3
    if delka_k_dni is None and historicka_delka is not None:
        nad3_k_dni = historicka_delka > 3
    elif (
        delka_k_dni is None
        and historicka_delka is None
        and historicky_nad3 is True
    ):
        nad3_k_dni = True
    nad3_pro_rozpor = delka_pro_rozpor is not None and delka_pro_rozpor > 3
    ne_nad3_pro_rozpor = delka_pro_rozpor is not None and delka_pro_rozpor <= 3
    neplatny_interval = neplatny_interval_dpn(uraz)
    chybi_zacatek = chybi_zacatek_dpn(uraz)
    spor_historicke_nuly = (
        uraz.s_pracovni_neschopnosti is True and historicka_delka == 0
    )

    spor_bez_a_s = bez_narok and (
        s_narok or zacatek_po_rozhodnem or druh_nad_3 or historicky_nad3 is True
    )
    druh_nad_3_bez_vznikle_dpn = druh_nad_3 and not s_narok
    spor_priznaku_nad3 = (
        (historicky_nad3 is True and (bez_narok or ne_nad3_pro_rozpor))
        or (historicky_nad3 is False and nad3_pro_rozpor)
    )
    spor_delky = (
        s_narok
        and not spor_bez_a_s
        and (
            (druh_nad_3 and ne_nad3_pro_rozpor)
            or (druh_do_3 and nad3_pro_rozpor)
            or (historicky_nad3 is True and ne_nad3_pro_rozpor)
            or (historicky_nad3 is False and nad3_pro_rozpor)
        )
    )

    if chybi_zacatek:
        bez_dpn = False
        s_dpn = False
        delsi_nez_3 = False
        nejednoznacny = True
        delka_k_dni = None
        celkova = None
    elif (
        spor_bez_a_s
        or druh_nad_3_bez_vznikle_dpn
        or spor_historicke_nuly
        or spor_priznaku_nad3
    ):
        bez_dpn = False
        s_dpn = False
        delsi_nez_3 = False
        nejednoznacny = True
    elif spor_delky or neplatny_interval:
        bez_dpn = False
        s_dpn = s_narok
        delsi_nez_3 = s_dpn and nad3_k_dni
        nejednoznacny = True
    else:
        bez_dpn = bez_narok
        s_dpn = s_narok
        delsi_nez_3 = s_dpn and nad3_k_dni
        nejednoznacny = False

    dpn_urceno = (bez_dpn or s_dpn) and not nejednoznacny
    if (
        s_dpn
        and delka_k_dni is None
        and historicka_delka is None
        and obe_data_prazdna
        and historicky_nad3 is None
    ):
        nad_tri_urceno = False
    elif s_dpn and neplatny_interval:
        nad_tri_urceno = False
    elif not dpn_urceno:
        nad_tri_urceno = False
    else:
        nad_tri_urceno = True
    druh_urcen = bool(uraz.druh_urazu.strip())

    zapocten = uraz_patri_do_obdobi(uraz, obdobi, rozhodny_den)
    return KlasifikacePracovnihoUrazu(
        zapocten=zapocten,
        bez_dpn=bez_dpn,
        s_dpn=s_dpn,
        dpn_delsi_nez_3_kalendarni_dny=delsi_nez_3,
        zavazny=druh_je_zavazny(uraz.druh_urazu),
        smrtelny=druh_je_smrtelny(uraz.druh_urazu),
        metodicky_nejednoznacny=nejednoznacny,
        delka_dpn_k_rozhodnemu_dni=delka_k_dni,
        celkova_delka_ukoncene_dpn=celkova,
        dpn_urceno=dpn_urceno,
        nad_tri_urceno=nad_tri_urceno,
        druh_urcen=druh_urcen,
    )


def _datova_dpn(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
) -> tuple[bool, bool, int | None, int | None]:
    """Vrátí vznik, začátek po rozhodném dni, délku k němu a celkovou délku.

    Délka k rozhodnému dni končí tímto dnem i u už ukončené DPN. Celková
    délka je součet jedinečných dnů všech uzavřených období a na rozhodném
    dni nezávisí. Začátek až po rozhodném dni není vzniklá DPN. Neplatné
    nebo neúplné období délku k rozhodnému dni nemá. Mezera mezi obdobími
    se nezapočítá a stejný den se započte jen jednou.
    """
    celkova = celkova_delka_ukoncenych_obdobi(uraz)
    if chybi_zacatek_dpn(uraz):
        return False, False, None, None
    if not ma_zaznam_obdobi_dpn(uraz):
        return False, False, None, None
    if zacatek_dpn_po_rozhodnem_dni(uraz, rozhodny_den):
        return False, True, None, celkova
    if not dpn_vznikla_k_dni(uraz, rozhodny_den):
        return False, False, None, celkova
    if neplatny_interval_dpn(uraz):
        return True, False, None, None
    return True, False, delka_dpn_k_rozhodnemu_dni(uraz, rozhodny_den), celkova
