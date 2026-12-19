from core.modules.module_definition import ModuleDefinition
from moduly.statistiky.ui.statistiky_page import StatistikyPage


def get_module_definition() -> ModuleDefinition:
    return ModuleDefinition(
        key="statistiky",
        name="Statistiky a přehledy",
        description="Souhrnné statistiky pracovní úrazovosti.",
        page_factory=StatistikyPage,
        enabled=True,
    )
