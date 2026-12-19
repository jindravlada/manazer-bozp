"""Načtení struktury zaměstnanců z centrální evidence.

Služba jen čte aktivní zaměstnance a přiřazené položky hierarchie.
Měsíční statistické vstupy ani průměrný měsíční počet nemění.
"""

from __future__ import annotations

from datetime import date

from moduly.nastaveni.sluzby.settings_service import settings_service
from moduly.statistiky.jadro.struktura_zamestnancu import (
    KategorieStruktury,
    StrukturaZamestnancu,
    ZamestnanecProStrukturu,
    spocitat_strukturu_zamestnancu,
)
from moduly.statistiky.sluzby.statisticke_zazemi import (
    nacti_kategorie_delky_zamestnani,
    nacti_vekove_kategorie,
    zajistit_doporucene_kategorie_pri_prvnim_pouziti,
)


def sestavit_strukturu_zamestnancu(rozhodny_den: date) -> StrukturaZamestnancu:
    if type(rozhodny_den) is not date:
        raise TypeError("Rozhodný den musí být date.")
    zajistit_doporucene_kategorie_pri_prvnim_pouziti()
    pracoviste = {
        item.id: item.name
        for item in settings_service.get_workplaces(include_inactive=True)
    }
    zamestnanci = tuple(
        ZamestnanecProStrukturu(
            pohlavi=getattr(worker, "pohlavi", None),
            datum_narozeni=getattr(worker, "birth_date", None),
            datum_nastupu=getattr(worker, "employment_start_date", None),
            cz_isco_kod=getattr(worker, "cz_isco_kod", None),
            cz_isco_nazev=getattr(worker, "cz_isco_nazev", None),
            pracoviste=pracoviste.get(worker.workplace_id) if worker.workplace_id else None,
        )
        for worker in settings_service.get_workers(include_inactive=False)
    )
    return spocitat_strukturu_zamestnancu(
        zamestnanci,
        rozhodny_den=rozhodny_den,
        vekove_kategorie=tuple(
            KategorieStruktury(item.nazev, item.dolni, item.horni)
            for item in nacti_vekove_kategorie()
        ),
        kategorie_delky=tuple(
            KategorieStruktury(item.nazev, item.dolni, item.horni)
            for item in nacti_kategorie_delky_zamestnani()
        ),
    )
