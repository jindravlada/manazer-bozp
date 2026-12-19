from moduly.dashboard.module import get_module_definition as dashboard_module
from moduly.agenda.module import get_module_definition as agenda_module
from moduly.ukoly.module import get_module_definition as ukoly_module
from moduly.kniha_urazu.module import get_module_definition as kniha_urazu_module
from moduly.statistiky.module import get_module_definition as statistiky_module
from moduly.kontroly.module import get_module_definition as kontroly_module
from moduly.audity.module import get_module_definition as audity_module
from moduly.proverky.module import get_module_definition as proverky_module
from moduly.rizeni_rizik.module import get_module_definition as rizeni_rizik_module
from moduly.koordinace_bozp.module import get_module_definition as koordinace_bozp_module
from moduly.schuzky.module import get_module_definition as schuzky_module
from moduly.sablony_udalosti.module import get_module_definition as sablony_udalosti_module
from moduly.vysetrovani_mu.module import get_module_definition as vysetrovani_mu_module
from moduly.pravni_pozadavky.module import get_module_definition as pravni_pozadavky_module
from moduly.testy.module import get_module_definition as testy_module
from moduly.smlouvy_ozo.module import get_module_definition as smlouvy_ozo_module
from moduly.sprava_dat.module import get_module_definition as sprava_dat_module
from moduly.nastaveni.module import get_module_definition as nastaveni_module


class ModuleManager:
    def __init__(self):
        self.modules = [
            dashboard_module(),
            agenda_module(),
            ukoly_module(),
            schuzky_module(),
            sablony_udalosti_module(),
            kniha_urazu_module(),
            statistiky_module(),
            kontroly_module(),
            audity_module(),
            proverky_module(),
            rizeni_rizik_module(),
            koordinace_bozp_module(),
            pravni_pozadavky_module(),
            testy_module(),
            vysetrovani_mu_module(),
            smlouvy_ozo_module(),
            sprava_dat_module(),
            nastaveni_module(),
        ]

    def get_modules(self):
        return self.modules
