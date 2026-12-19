from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton

from datetime import date

from core.dashboard.widget_base import DashboardPanel
from moduly.kniha_urazu.sluzby.accident_service import accident_service
from moduly.statistiky.sluzby.odstup_urazu import spocitat_odstup_pro_evidenci


class AccidentsWidget(DashboardPanel):
    def __init__(self, open_kniha_urazu_callback=None):
        super().__init__("Pracovní úrazy")
        self.open_kniha_urazu_callback = open_kniha_urazu_callback

        self.content = QLabel()
        self.content.setWordWrap(True)
        self.content.setTextFormat(Qt.TextFormat.RichText)
        self.content.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        self.open_button = QPushButton("Otevřít Knihu úrazů")
        if self.open_kniha_urazu_callback:
            self.open_button.clicked.connect(self.open_kniha_urazu_callback)

        self.layout.addWidget(self.content)
        self.layout.addWidget(self.open_button)

        self.refresh()

    def refresh(self):
        summary = accident_service.get_dashboard_summary()
        odstup = spocitat_odstup_pro_evidenci(rozhodny_den=date.today())
        dny = odstup.od_posledniho_urazu
        if dny.hodnota is None:
            text_dnu = dny.duvod or "Není evidován žádný pracovní úraz."
        else:
            text_dnu = str(dny.hodnota)
            if dny.duvod:
                text_dnu = f"{text_dnu}. {dny.duvod}"

        if not summary.has_accidents and dny.hodnota is None:
            self.content.setText(text_dnu)
            return

        self.content.setText(
            f"Celkem letos: <b>{summary.total_this_year}</b><br>"
            f"Posledních 30 dní: <b>{summary.last_30_days}</b><br>"
            f"Dny bez pracovního úrazu: <b>{text_dnu}</b>"
        )
