"""Výpočetní jádro statistik.

Přijímá už sestavené datové objekty a vrací ukazatele. Nepřistupuje
k databázi, k uživatelskému rozhraní ani k systémovému datu.
"""

from moduly.statistiky.jadro.druhy import (
    DRUH_BEZ_PRACOVNI_NESCHOPNOSTI,
    DRUH_S_DPN_DELSI_NEZ_3,
    DRUH_S_DPN_NEPRESAHUJICI_3,
    DRUH_SMRTELNY,
    DRUH_ZAVAZNY,
)
from moduly.statistiky.jadro.modely import (
    ZDROJ_HISTORICKY,
    ZDROJ_KNIHA_URAZU,
    AnonymizovanyPracovniUraz,
    MesicniStatistickyVstup,
    SledovaneObdobi,
)
from moduly.statistiky.jadro.relativni import (
    DUVOD_CHYBEJICI_HODINY,
    DUVOD_CHYBEJICI_POCET_ZAMESTNANCU,
    DUVOD_HODINY_NEUPLNEHO_OBDOBI,
    DUVOD_NEJEDNOZNACNA_KLASIFIKACE,
    DUVOD_NULOVY_POCET_URAZU,
    DUVOD_NULOVY_POCET_ZAMESTNANCU,
    DUVOD_ZADNA_UKONCENA_DPN,
    DUVOD_ZADNY_UPLNY_MESIC,
    VYCHOZI_KOEFICIENT_CETNOSTI,
    DostupnyVysledek,
    VstupySledovanehoObdobi,
    ZakladniUkazatele,
    sestavit_vstupy_obdobi,
    spocitat_zakladni_ukazatele,
)
from moduly.statistiky.jadro.vypocet import (
    AbsolutniUkazateleUrazovosti,
    KlasifikacePracovnihoUrazu,
    klasifikovat_pracovni_uraz,
    spocitat_absolutni_ukazatele,
)

__all__ = [
    "AbsolutniUkazateleUrazovosti",
    "AnonymizovanyPracovniUraz",
    "DRUH_BEZ_PRACOVNI_NESCHOPNOSTI",
    "DRUH_S_DPN_DELSI_NEZ_3",
    "DRUH_S_DPN_NEPRESAHUJICI_3",
    "DRUH_SMRTELNY",
    "DRUH_ZAVAZNY",
    "KlasifikacePracovnihoUrazu",
    "MesicniStatistickyVstup",
    "SledovaneObdobi",
    "ZDROJ_HISTORICKY",
    "ZDROJ_KNIHA_URAZU",
    "DUVOD_CHYBEJICI_HODINY",
    "DUVOD_CHYBEJICI_POCET_ZAMESTNANCU",
    "DUVOD_HODINY_NEUPLNEHO_OBDOBI",
    "DUVOD_NEJEDNOZNACNA_KLASIFIKACE",
    "DUVOD_NULOVY_POCET_URAZU",
    "DUVOD_NULOVY_POCET_ZAMESTNANCU",
    "DUVOD_ZADNA_UKONCENA_DPN",
    "DUVOD_ZADNY_UPLNY_MESIC",
    "DostupnyVysledek",
    "VYCHOZI_KOEFICIENT_CETNOSTI",
    "VstupySledovanehoObdobi",
    "ZakladniUkazatele",
    "klasifikovat_pracovni_uraz",
    "sestavit_vstupy_obdobi",
    "spocitat_absolutni_ukazatele",
    "spocitat_zakladni_ukazatele",
]
