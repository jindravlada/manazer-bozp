import shiboken6
from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QFont, QFontMetrics, QIcon, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.resources.app_icon import load_app_icon
from moduly.dashboard.ui.nastaveni_plochy_dialog import (
    NastaveniPlochyDialog,
    ikona_ozubeneho_kola,
)
from moduly.dashboard.ui.complete_backup_dialog import (
    ACTION_CANCEL,
    ACTION_GO_TO_SPRAVA_DAT,
    ACTION_PROCEED,
    CompleteBackupConfirmDialog,
    CompleteRestoreConfirmDialog,
)
from moduly.sprava_dat.sluzby.instance_backup_workflow_service import (
    instance_backup_workflow_service,
)
from moduly.sprava_dat.ui.tab_constants import TAB_BACKUP

from core.dashboard.viditelnost_panelu import (
    ROZTAHOVANE_PANELY,
    NastaveniPlochy,
    nacti_nastaveni_plochy,
    nacti_usporadani_panelu,
    nacti_viditelnost_panelu,
    uloz_nastaveni_plochy,
    uloz_viditelnost_panelu,
)
from core.dashboard.widget_exam_retraining import is_testy_module_enabled
from core.dashboard import (
    AccidentDutiesWidget,
    AccidentsWidget,
    CalendarPlaceholderWidget,
    ControlsWidget,
    DaysWithoutAccidentWidget,
    NovinkyDashboardCard,
    ExamRetrainingWidget,
    RecentActivityWidget,
    StatisticsPlaceholderWidget,
    SummaryWidget,
    TodayWidget,
    UpcomingTasksWidget,
)

_MAX_SIRKA = 16777215


class DashboardPage(QWidget):
    """Pracovní plocha Manažer BOZP – dashboard složený z menších widgetů."""

    def __init__(
        self,
        open_tasks_callback=None,
        open_new_meeting_callback=None,
        open_task_by_id_callback=None,
        open_attention_callback=None,
        open_accidents_callback=None,
        open_kontroly_callback=None,
        open_kniha_urazu_callback=None,
        open_agenda_callback=None,
        open_sprava_dat_callback=None,
        refresh_sprava_dat_callback=None,
        open_exam_validity_callback=None,
        open_novinky_callback=None,
        open_accident_by_id_callback=None,
    ) -> None:
        super().__init__()
        self.open_tasks_callback = open_tasks_callback
        self.open_new_meeting_callback = open_new_meeting_callback
        self.open_task_by_id_callback = open_task_by_id_callback
        self.open_attention_callback = open_attention_callback
        self.open_accidents_callback = open_accidents_callback
        self.open_kontroly_callback = open_kontroly_callback
        self.open_kniha_urazu_callback = open_kniha_urazu_callback
        self.open_agenda_callback = open_agenda_callback
        self.open_sprava_dat_callback = open_sprava_dat_callback
        self.refresh_sprava_dat_callback = refresh_sprava_dat_callback
        self.open_exam_validity_callback = open_exam_validity_callback
        self.open_novinky_callback = open_novinky_callback
        self.open_accident_by_id_callback = open_accident_by_id_callback
        self._top_sync_pending = False
        self._top_syncing = False
        self._top_sync_passes = 0
        self._quick_rows = 1
        self._quick_one_row_width = 0
        self._applied_icon_size = 0
        self._header_icon = None
        self._header_icon_base = None
        self._header_icon_section = None
        self._header_title = None
        self._header_subtitle = None

        self.setStyleSheet("""
            QFrame#HeaderCard,
            QFrame#DashboardPanel,
            QFrame#DashboardCard,
            QFrame#novinky-dashboard-karta {
                border: 1px solid #d6dce5;
                border-radius: 10px;
                background: #ffffff;
            }

            QLabel#PageTitle {
                font-size: 28px;
                font-weight: 700;
                color: #174a8b;
            }

            QLabel#InfoText {
                color: #555;
            }

            QLabel#DashboardCardTitle,
            QLabel#DashboardPanelTitle {
                font-weight: 700;
                color: #174a8b;
            }

            QLabel#DashboardCardTitle {
                font-size: 11px;
            }

            QLabel#NovinkyCardTitle {
                font-size: 18px;
                font-weight: 700;
                color: #174a8b;
            }

            QLabel#DashboardCardValue {
                font-size: 28px;
                font-weight: 800;
            }

            QLabel#DashboardCardSubtitle {
                color: #666;
                font-size: 11px;
            }

            QFrame#IndicatorSeparator {
                background: #d6dce5;
                border: none;
                border-radius: 0px;
            }

            QPushButton#QuickButton {
                min-height: 34px;
                font-weight: 600;
            }

            QPushButton#NastaveniPracovniPlochy {
                min-height: 26px;
                max-height: 28px;
                padding: 1px 8px;
                font-size: 12px;
                font-weight: 600;
                color: #174a8b;
            }

            QFrame#HeaderIconSection {
                border-right: 1px solid #e8ecf1;
            }
        """)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        root_layout.addWidget(self.scroll_area)

        content = QWidget()
        self.scroll_area.setWidget(content)
        content.installEventFilter(self)

        layout = QVBoxLayout(content)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)

        top_row = QHBoxLayout()
        top_row.setSpacing(14)
        self._top_layout = top_row
        self.header = self._create_header()
        self.novinky = NovinkyDashboardCard(open_callback=self.open_novinky_callback)
        self.days_without_accident = DaysWithoutAccidentWidget(compact=True)
        self.quick_actions = self._create_quick_actions()
        # Vlastní šířky horní řady. Zbytek za nimi spolkne pružina,
        # aby Novinky neskákaly, když se objeví svislý posuvník.
        top_row.addWidget(self.header, 0)
        top_row.addWidget(self.novinky, 0)
        top_row.addWidget(self.days_without_accident, 0)
        top_row.addWidget(self.quick_actions, 0)
        top_row.addStretch(1)
        layout.addLayout(top_row)

        self.summary = SummaryWidget()
        self.exam_separator = self._create_indicator_separator()
        self.exam_retraining = ExamRetrainingWidget(
            open_callback=self.open_exam_validity_callback,
        )
        self._indicators = QWidget()
        indicators = QHBoxLayout(self._indicators)
        indicators.setContentsMargins(0, 0, 0, 0)
        indicators.setSpacing(14)
        indicators.addWidget(self.summary, 1)
        indicators.addWidget(self.exam_separator, 0)
        indicators.addWidget(self.exam_retraining, 1)
        layout.addWidget(self._indicators)
        self._sync_indicator_halves()

        self.today = TodayWidget(
            open_task_callback=self.open_task_by_id_callback,
            open_attention_callback=self.open_attention_callback,
        )
        self.upcoming = UpcomingTasksWidget(
            open_task_callback=self.open_task_by_id_callback,
            open_attention_callback=self.open_attention_callback,
            open_agenda_callback=self.open_agenda_callback,
        )
        self.accident_duties = AccidentDutiesWidget(
            open_attention_callback=self.open_attention_callback,
            open_accident_callback=self.open_accident_by_id_callback,
        )
        self.calendar = CalendarPlaceholderWidget()
        self.activity = RecentActivityWidget()
        self.stats = StatisticsPlaceholderWidget()
        self.controls = ControlsWidget(open_kontroly_callback=self.open_kontroly_callback)
        self.accidents = AccidentsWidget(open_kniha_urazu_callback=self.open_kniha_urazu_callback)

        # Pevné výšky u panelů, které nemají roztahovat celou pracovní plochu.
        self.today.setFixedHeight(170)
        self.stats.setFixedHeight(130)
        self.controls.setMinimumHeight(220)
        self.accidents.setFixedHeight(170)
        # 97a: vyšší panel pozornosti (~+30 %), nižší Poslední aktivita (~3 položky).
        self.upcoming.setMinimumHeight(340)
        self.activity.setMinimumHeight(140)
        self.activity.setMaximumHeight(160)

        self._parking = QWidget(self)
        self._parking.hide()
        self._sestav_dolni_cast()
        layout.addWidget(self._lower, 1)
        self._aplikuj_viditelnost_panelu()

    def _create_header(self) -> QFrame:
        header_icon_size = 60

        header = QFrame()
        header.setObjectName("HeaderCard")
        # Výška pojme nadpis, pozdrav a tlačítko nastavení i v úzké hlavičce.
        header.setFixedHeight(128)
        header.setMinimumWidth(220)

        layout = QHBoxLayout(header)
        layout.setContentsMargins(18, 16, 20, 16)
        layout.setSpacing(0)

        icon_section = QFrame()
        icon_section.setObjectName("HeaderIconSection")
        icon_layout = QHBoxLayout(icon_section)
        icon_layout.setContentsMargins(0, 0, 18, 0)
        icon_layout.setSpacing(0)

        app_icon = load_app_icon()
        if not app_icon.isNull():
            icon_pixmap = app_icon.pixmap(
                header_icon_size,
                header_icon_size,
                QIcon.Mode.Normal,
                QIcon.State.Off,
            )
            if not icon_pixmap.isNull():
                icon_label = QLabel()
                icon_label.setPixmap(icon_pixmap)
                icon_label.setFixedSize(header_icon_size, header_icon_size)
                icon_label.setScaledContents(False)
                icon_layout.addWidget(icon_label, 0, Qt.AlignmentFlag.AlignTop)

        text_section = QWidget()
        text_layout = QVBoxLayout(text_section)
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(6)

        title = QLabel("Pracovní plocha")
        title.setObjectName("PageTitle")
        title.setWordWrap(False)
        title.setMinimumWidth(0)
        title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        subtitle = QLabel("Dobrý den. Co dnes budeme řešit?")
        subtitle.setObjectName("InfoText")
        subtitle.setWordWrap(True)
        subtitle.setMinimumWidth(0)
        subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        self.settings_button = QPushButton("Nastavení pracovní plochy")
        self.settings_button.setObjectName("NastaveniPracovniPlochy")
        self.settings_button.setIcon(ikona_ozubeneho_kola(16))
        self.settings_button.setIconSize(QSize(16, 16))
        self.settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_button.setSizePolicy(
            QSizePolicy.Policy.Maximum,
            QSizePolicy.Policy.Fixed,
        )
        self.settings_button.clicked.connect(self._otevri_nastaveni_plochy)

        text_layout.addWidget(title, 0, Qt.AlignmentFlag.AlignTop)
        text_layout.addWidget(subtitle, 0, Qt.AlignmentFlag.AlignTop)
        text_layout.addWidget(self.settings_button, 0, Qt.AlignmentFlag.AlignLeft)
        text_layout.addStretch(1)

        self._header_title = title
        self._header_subtitle = subtitle
        self._header_icon_section = None
        self._header_icon = None
        self._header_icon_base = None
        if icon_layout.count() > 0:
            icon_label = icon_layout.itemAt(0).widget()
            if isinstance(icon_label, QLabel) and icon_label.pixmap() is not None:
                self._header_icon = icon_label
                self._header_icon_base = QPixmap(icon_label.pixmap())
                self._applied_icon_size = header_icon_size
            self._header_icon_section = icon_section
            layout.addWidget(icon_section, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(text_section, 1, Qt.AlignmentFlag.AlignTop)

        return header

    def _create_indicator_separator(self) -> QFrame:
        line = QFrame()
        line.setObjectName("IndicatorSeparator")
        line.setFixedWidth(1)
        line.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        return line

    def _sync_indicator_halves(self) -> None:
        summary_on = not self.summary.isHidden()
        exam_on = not self.exam_retraining.isHidden()
        self.exam_separator.setVisible(summary_on and exam_on)
        self._indicators.setVisible(summary_on or exam_on)
        if self.isVisible():
            self._schedule_top_sync()

    def _sestav_dolni_cast(self) -> None:
        """Dva trvalé sloupce. Panely se do nich jen přesouvají."""
        self._column_left = QWidget()
        self._column_left.setObjectName("SloupecLevy")
        self._column_left_layout = QVBoxLayout(self._column_left)
        self._column_right = QWidget()
        self._column_right.setObjectName("SloupecPravy")
        self._column_right_layout = QVBoxLayout(self._column_right)
        for column in (self._column_left, self._column_right):
            column_layout = column.layout()
            column_layout.setContentsMargins(0, 0, 0, 0)
            column_layout.setSpacing(14)
            column.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Expanding,
            )
        self._lower = QWidget()
        self._lower.setObjectName("DolniCastPlochy")
        self._lower_layout = QHBoxLayout(self._lower)
        self._lower_layout.setContentsMargins(0, 0, 0, 0)
        self._lower_layout.setSpacing(14)
        self._lower_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._lower_layout.addWidget(self._column_left, 1)
        self._lower_layout.addWidget(self._column_right, 1)

    def _odeber_dolni_panel(self, widget: QWidget) -> None:
        videt = not widget.isHidden()
        for layout in (self._column_left_layout, self._column_right_layout):
            layout.removeWidget(widget)
        widget.setParent(self._parking)
        # Změna rodiče widget schová. Volba uživatele má zůstat.
        widget.setVisible(videt)
        widget.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Preferred,
        )

    def _prepocitej_rozlozeni(self) -> None:
        """Složí dolní panely podle uloženého sloupce a pořadí."""
        mapping = dict(self._panely_obsahu())
        usporadani = nacti_usporadani_panelu()
        for klic in usporadani.levy + usporadani.pravy:
            widget = mapping.get(klic)
            if widget is not None:
                self._odeber_dolni_panel(widget)
        self._vloz_sloupec(self._column_left_layout, usporadani.levy, mapping)
        self._vloz_sloupec(self._column_right_layout, usporadani.pravy, mapping)
        levy_obsazen = self._column_left_layout.count() > 0
        pravy_obsazen = self._column_right_layout.count() > 0
        self._column_left.setVisible(levy_obsazen)
        self._column_right.setVisible(pravy_obsazen)
        self._lower.setVisible(levy_obsazen or pravy_obsazen)

    def _vloz_sloupec(
        self,
        layout: QVBoxLayout,
        klice: list[str],
        mapping: dict[str, QWidget],
    ) -> None:
        for klic in klice:
            widget = mapping.get(klic)
            if widget is None or widget.isHidden():
                continue
            if klic in ROZTAHOVANE_PANELY:
                widget.setSizePolicy(
                    QSizePolicy.Policy.Expanding,
                    QSizePolicy.Policy.Expanding,
                )
                layout.addWidget(widget, 1)
            else:
                layout.addWidget(widget, 0)
            # Změna rodiče widget schová. Do sloupce se vrací viditelný.
            widget.setVisible(True)

    def _panely_obsahu(self) -> list[tuple[str, QWidget]]:
        return [
            ("novinky", self.novinky),
            ("dny_bez_urazu", self.days_without_accident),
            ("rychle_akce", self.quick_actions),
            ("souhrn", self.summary),
            ("zkousky", self.exam_retraining),
            ("pripominky", self.today),
            ("nadchazejici", self.upcoming),
            ("povinnosti_urazu", self.accident_duties),
            ("posledni_aktivita", self.activity),
            ("kalendar", self.calendar),
            ("statistiky", self.stats),
            ("kontroly", self.controls),
            ("urazy", self.accidents),
        ]

    def _aplikuj_viditelnost_panelu(self) -> None:
        """Skryje panely podle uložené volby. Hlavička zůstává.

        Vypnutý modul přezkoušení panel zkoušek nenechá zobrazit,
        i když ho uživatel má zaškrtnutý.
        """
        volba = nacti_viditelnost_panelu()
        zkousky_povolene = is_testy_module_enabled()
        for klic, widget in self._panely_obsahu():
            videt = bool(volba.get(klic, True))
            if klic == "zkousky" and not zkousky_povolene:
                videt = False
            widget.setVisible(videt)
            if klic in ("novinky", "dny_bez_urazu", "rychle_akce") and not videt:
                self._uvolni_pevnou_sirku(widget)
        self._prepocitej_rozlozeni()
        self._sync_indicator_halves()
        self._slad_duplicity_prehledu()

    def _slad_duplicity_prehledu(self) -> None:
        """Viditelný panel povinností a Nadcházející nesdílejí stejné položky.

        Rozhoduje zařazení do sloupce, ne jen příznak skrytí: přesun mezi
        sloupci widget na chvíli schová a položky by se vrátily do obou tabulek.
        """
        ve_sloupci = self.accident_duties.parent() in (
            self._column_left,
            self._column_right,
        )
        identity = getattr(self.accident_duties, "identity_zobrazenych", ())
        self.upcoming.nastav_vynechani_povinnosti_urazu(
            ve_sloupci,
            identity=identity,
            vynutit=True,
        )

    def _otevri_nastaveni_plochy(self) -> None:
        dialog = NastaveniPlochyDialog(nacti_nastaveni_plochy(), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._pouzit_viditelnost_panelu(dialog.volba())

    def _pouzit_viditelnost_panelu(self, volba: NastaveniPlochy | dict[str, bool]) -> None:
        if isinstance(volba, NastaveniPlochy):
            uloz_nastaveni_plochy(volba)
        else:
            uloz_viditelnost_panelu(volba)
        self._aplikuj_viditelnost_panelu()

    def _uvolni_pevnou_sirku(self, widget: QWidget) -> None:
        widget.setMinimumWidth(0)
        widget.setMaximumWidth(_MAX_SIRKA)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._schedule_top_sync()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._schedule_top_sync()

    def _schedule_top_sync(self) -> None:
        if self._top_sync_pending:
            return
        self._top_sync_pending = True
        QTimer.singleShot(0, self, self._run_top_sync)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        content = self.scroll_area.widget()
        if (
            watched is content
            and event.type() == QEvent.Type.Resize
            and not self._top_syncing
        ):
            self._schedule_top_sync()
        return super().eventFilter(watched, event)

    def _run_top_sync(self) -> None:
        self._top_sync_pending = False
        if not shiboken6.isValid(self) or not self.isVisible():
            return
        predchozi = None
        for _ in range(4):
            self._sync_top_row()
            content = self.scroll_area.widget()
            if content is not None and content.layout() is not None:
                content.layout().activate()
            aktualni = self._sirky_horni_rady()
            viewport = self.scroll_area.viewport()
            obsah_ok = (
                viewport is None
                or content is None
                or content.width() <= viewport.width() + 2
            )
            if aktualni == predchozi and obsah_ok:
                break
            predchozi = aktualni
        self._top_sync_passes = 0

    def _sirky_horni_rady(self) -> tuple[int, int, int, int]:
        return (
            self.header.width(),
            0 if self.novinky.isHidden() else self.novinky.width(),
            0 if self.days_without_accident.isHidden() else self.days_without_accident.width(),
            0 if self.quick_actions.isHidden() else self.quick_actions.width(),
        )

    def _top_row_area(self) -> int:
        """Šířka horní řady z okna. Dlaždice ani svislý posuvník ji nemění.

        Posuvník se odečte vždy, i když zrovna není vidět. Jeho objevení
        po zapnutí Souhrnu nebo Přezkoušení by jinak posunulo Novinky.
        """
        content = self.scroll_area.widget()
        if content is None or content.layout() is None:
            return 0
        width = self.scroll_area.width()
        if width < 80:
            width = content.width()
        bar = self.scroll_area.verticalScrollBar()
        if bar is not None:
            width -= max(bar.sizeHint().width(), 0)
        margins = content.layout().contentsMargins()
        visible = [
            widget
            for widget in (
                self.header,
                self.novinky,
                self.days_without_accident,
                self.quick_actions,
            )
            if not widget.isHidden()
        ]
        spacing = self._top_layout.spacing()
        if spacing < 0:
            spacing = 14
        gaps = spacing * max(0, len(visible) - 1)
        return max(0, width - margins.left() - margins.right() - gaps)

    def _width_for_height(self, label: QLabel, max_height: int, cap: int = 420) -> int:
        if max_height <= 0 or not label.text():
            return 0
        if label.heightForWidth(cap) > max_height:
            return cap
        low, high = 40, cap
        while low < high:
            mid = (low + high) // 2
            if label.heightForWidth(mid) <= max_height:
                high = mid
            else:
                low = mid + 1
        return low

    def _days_floor_width(self) -> int:
        panel = self.days_without_accident
        margins = panel.layout.contentsMargins()
        budget = panel.height() - margins.top() - margins.bottom()
        if budget <= 0:
            budget = 100 - margins.top() - margins.bottom()
        inner = self._width_for_height(panel.content, budget)
        return inner + margins.left() + margins.right() + 4

    def _news_floor_width(self) -> int:
        card = self.novinky
        margins = card.layout().contentsMargins()
        spacing = card.layout().spacing()
        title_h = max(card.title_label.fontMetrics().height(), 18)
        value_h = max(card.value_label.fontMetrics().height(), 20)
        card_h = card.height() if card.height() > 0 else 100
        budget = card_h - margins.top() - margins.bottom() - title_h - value_h - spacing * 2
        budget = max(budget, card.subtitle_label.fontMetrics().height())
        subtitle_w = 0
        if card.subtitle_label.isVisible() and card.subtitle_label.text():
            subtitle_w = self._width_for_height(card.subtitle_label, budget)
        title_w = card.title_label.fontMetrics().horizontalAdvance(card.title_label.text()) + 2
        value_w = card.value_label.fontMetrics().horizontalAdvance(card.value_label.text()) + 2
        inner = max(title_w, value_w, subtitle_w)
        # Horní mez, aby zalamovaný popisek nerozšířil kartu na úkor ostatních.
        inner = min(inner, max(title_w, value_w, 220))
        return inner + margins.left() + margins.right() + 4

    def _quick_row_width(self, buttons: list[QPushButton], horizontal_margin: int) -> int:
        spacing = self._quick_layout.horizontalSpacing()
        if spacing < 0:
            spacing = 10
        if not buttons:
            return horizontal_margin * 2
        total = sum(button.sizeHint().width() for button in buttons)
        total += spacing * (len(buttons) - 1)
        return total + horizontal_margin * 2

    def _set_quick_rows(self, rows: int) -> None:
        if rows == self._quick_rows:
            return
        compact = (
            "min-height: 30px; max-height: 32px; padding: 2px 10px; font-weight: 600;"
            if rows == 2
            else ""
        )
        for button in self._quick_buttons:
            if button.styleSheet() != compact:
                button.setStyleSheet(compact)
                button.style().unpolish(button)
                button.style().polish(button)
                button.updateGeometry()
        layout = self._quick_layout
        for button in self._quick_buttons:
            layout.removeWidget(button)
        while layout.count():
            layout.takeAt(0)
        for column in range(8):
            layout.setColumnStretch(column, 0)
        if rows == 1:
            layout.setContentsMargins(16, 12, 16, 12)
            for column, button in enumerate(self._quick_buttons):
                layout.addWidget(button, 0, column, Qt.AlignmentFlag.AlignVCenter)
            layout.setColumnStretch(len(self._quick_buttons), 1)
        else:
            layout.setContentsMargins(12, 8, 12, 8)
            for index, button in enumerate(self._quick_buttons):
                layout.addWidget(
                    button,
                    index // 3,
                    index % 3,
                    Qt.AlignmentFlag.AlignVCenter,
                )
            layout.setColumnStretch(3, 1)
        self._quick_rows = rows

    def _apply_header_metrics(
        self,
        icon_size: int,
        title_px: int,
        left: int,
        right: int,
        gap: int,
        top: int = 16,
    ) -> None:
        layout = self.header.layout()
        layout.setContentsMargins(left, top, right, top)
        if self._header_icon_section is not None:
            self._header_icon_section.layout().setContentsMargins(0, 0, gap, 0)
        if self._header_icon is not None and self._header_icon_base is not None:
            if icon_size != self._applied_icon_size:
                scaled = self._header_icon_base.scaled(
                    icon_size,
                    icon_size,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self._header_icon.setPixmap(scaled)
                self._header_icon.setFixedSize(icon_size, icon_size)
                self._applied_icon_size = icon_size
        style = f"font-size: {title_px}px; font-weight: 700; color: #174a8b;"
        title = self._header_title
        if title is not None and title.styleSheet() != style:
            title.setStyleSheet(style)
            title.style().unpolish(title)
            title.style().polish(title)
        layout.activate()

    def _fit_header(self, width: int) -> None:
        """Zmenší logo a nadpis, jen když se původní velikost do šířky nevejde."""
        candidates = self._header_fit_candidates()
        subtitle = self._header_subtitle
        for icon_size, title_px, left, right, gap, top in candidates:
            for compact in (False, True):
                self._set_settings_button_compact(compact)
                if not self._header_candidate_fits(
                    width, icon_size, title_px, left, right, gap, top
                ):
                    continue
                if subtitle is not None:
                    subtitle.setMinimumHeight(0)
                self._apply_header_metrics(icon_size, title_px, left, right, gap, top)
                self._reserve_subtitle_height(width, icon_size, left, right, gap)
                return
        self._set_settings_button_compact(True)
        self._apply_header_metrics(*candidates[-1])

    def _text_column_width(
        self,
        header_width: int,
        icon_size: int,
        left: int,
        right: int,
        gap: int,
    ) -> int:
        icon_block = icon_size + gap if icon_size > 0 and self._header_icon is not None else 0
        return max(0, header_width - left - right - icon_block)

    def _header_candidate_fits(
        self,
        header_width: int,
        icon_size: int,
        title_px: int,
        left: int,
        right: int,
        gap: int,
        top: int,
    ) -> bool:
        """Rozhoduje z rozměrů kandidáta, ne z právě vykreslené šířky."""
        column = self._text_column_width(header_width, icon_size, left, right, gap)
        title = self._header_title
        if title is None or column <= 0:
            return False
        font = QFont(title.font())
        font.setPixelSize(title_px)
        font.setWeight(QFont.Weight.Bold)
        if QFontMetrics(font).horizontalAdvance(title.text()) > column + 1:
            return False
        button = self.settings_button
        button_h = 0
        if button is not None and not button.isHidden():
            hint = button.sizeHint()
            if hint.width() > column:
                return False
            button_h = hint.height()
        subtitle = self._header_subtitle
        if subtitle is None or not subtitle.text():
            return True
        text_layout = title.parentWidget().layout() if title.parentWidget() else None
        text_gap = text_layout.spacing() if text_layout is not None else 6
        gaps = text_gap + (text_gap if button_h else 0)
        available = (
            self.header.height()
            - top
            - top
            - QFontMetrics(font).height()
            - gaps
            - button_h
        )
        needed = subtitle.heightForWidth(column)
        return available + 2 >= needed

    def _reserve_subtitle_height(
        self,
        header_width: int,
        icon_size: int,
        left: int,
        right: int,
        gap: int,
    ) -> None:
        subtitle = self._header_subtitle
        column = self._text_column_width(header_width, icon_size, left, right, gap)
        if subtitle is None or not subtitle.text() or column <= 0:
            return
        subtitle.setMinimumHeight(subtitle.heightForWidth(column))

    def _set_settings_button_compact(self, compact: bool) -> None:
        button = self.settings_button
        if button is None:
            return
        style = (
            "min-height: 22px; padding: 0px 4px; font-size: 11px; "
            "font-weight: 600; color: #174a8b;"
            if compact
            else ""
        )
        if button.styleSheet() != style:
            button.setStyleSheet(style)
            button.style().unpolish(button)
            button.style().polish(button)
            button.updateGeometry()
        icon = 14 if compact else 16
        if button.iconSize().width() != icon:
            button.setIcon(ikona_ozubeneho_kola(icon))
            button.setIconSize(QSize(icon, icon))

    def _settings_button_fits(self) -> bool:
        button = self.settings_button
        if button is None or button.isHidden():
            return True
        return button.width() + 1 >= button.sizeHint().width()

    def _sync_top_row(self) -> None:
        """Horní řada má vlastní šířky. Dlaždice Souhrnu do nich nezasahují."""
        if self._top_syncing:
            return
        self._top_syncing = True
        try:
            self._sync_top_row_now()
        finally:
            self._top_syncing = False

    def _sync_top_row_now(self) -> None:
        for widget in (
            self.novinky,
            self.days_without_accident,
            self.quick_actions,
        ):
            if widget.isHidden():
                self._uvolni_pevnou_sirku(widget)
        area = self._top_row_area()
        if area < 200 or not self._quick_buttons:
            return
        self._rozloz_horniradu(area)

    def _rozloz_horniradu(self, area: int) -> None:
        """Hlavička drží původní logo a nadpis. Novinky berou zbytek šířky."""
        novinky = not self.novinky.isHidden()
        dny = not self.days_without_accident.isHidden()
        akce = not self.quick_actions.isHidden()
        self._uvolni_pevnou_sirku(self.novinky)

        hlavicka = self._sirka_puvodni_hlavicky()
        dny_sirka = self._sirka_dnu(area) if dny else 0
        novinky_min = self._news_floor_width() if novinky else 0
        if akce:
            jedna = self._quick_min_width(1)
            if hlavicka + dny_sirka + jedna + novinky_min <= area:
                akce_sirka = jedna
            else:
                akce_sirka = self._quick_min_width(2)
        else:
            akce_sirka = 0

        if dny and hlavicka + dny_sirka + akce_sirka + novinky_min > area:
            dny_sirka = max(96, area - hlavicka - akce_sirka - novinky_min)
        if novinky and hlavicka + dny_sirka + akce_sirka + novinky_min > area:
            novinky_min = min(
                novinky_min,
                max(80, area - 160 - dny_sirka - akce_sirka),
            )
        zbyva_na_hlavicku = area - dny_sirka - akce_sirka - novinky_min
        if zbyva_na_hlavicku < hlavicka:
            hlavicka = max(160, zbyva_na_hlavicku)
            self.header.setFixedWidth(hlavicka)
            self._fit_header(hlavicka)
        else:
            self.header.setFixedWidth(hlavicka)
            self._aplikuj_puvodni_hlavicku(hlavicka)
        if dny:
            self.days_without_accident.setFixedWidth(max(dny_sirka, 1))
        if akce:
            self.quick_actions.setFixedWidth(max(akce_sirka, 1))
        if novinky:
            zbytek = area - self.header.width() - dny_sirka - akce_sirka
            self.novinky.setFixedWidth(max(zbytek, 1))

    def _sirka_dnu(self, area: int) -> int:
        """Přiměřená šířka textu. S širším oknem karta mírně roste."""
        podlaha = max(96, min(self._days_floor_width(), 220))
        return min(max(podlaha, int(area * 0.16)), 280)

    def _sirka_puvodni_hlavicky(self) -> int:
        """První varianta: logo 60 a nadpis 28 px. Menší písmo jen když se nevejde."""
        icon, title_px, left, right, gap, top = self._header_fit_candidates()[0]
        self._set_settings_button_compact(False)
        low, high = 180, 720
        best = high
        while low <= high:
            mid = (low + high) // 2
            if self._header_candidate_fits(mid, icon, title_px, left, right, gap, top):
                best = mid
                high = mid - 1
            else:
                low = mid + 1
        # Rám karty a zaokrouhlení, ať se nadpis vejde do skutečné šířky popisku.
        return best + max(self.header.frameWidth() * 2, 0) + 12

    def _aplikuj_puvodni_hlavicku(self, width: int) -> None:
        icon, title_px, left, right, gap, top = self._header_fit_candidates()[0]
        self._set_settings_button_compact(False)
        if self._header_subtitle is not None:
            self._header_subtitle.setMinimumHeight(0)
        self._apply_header_metrics(icon, title_px, left, right, gap, top)
        self._reserve_subtitle_height(width, icon, left, right, gap)

    def _quick_min_width(self, rows: int) -> int:
        self._set_quick_rows(rows)
        if rows == 1:
            return max(80, self._quick_row_width(self._quick_buttons, 16))
        columns = [0, 0, 0]
        for index, button in enumerate(self._quick_buttons):
            columns[index % 3] = max(columns[index % 3], button.sizeHint().width())
        spacing = self._quick_layout.horizontalSpacing()
        if spacing < 0:
            spacing = 10
        margins = self._quick_layout.contentsMargins()
        return max(
            80,
            sum(columns) + spacing * (len(columns) - 1) + margins.left() + margins.right(),
        )

    def _header_fit_candidates(self):
        candidates = (
            (60, 28, 18, 20, 18, 16),
            (60, 28, 14, 16, 12, 12),
            (60, 28, 12, 12, 10, 10),
            (60, 24, 12, 12, 10, 8),
            (60, 22, 12, 12, 10, 8),
            (60, 20, 12, 12, 10, 8),
            (60, 18, 10, 10, 8, 6),
            (48, 18, 10, 10, 8, 6),
            (40, 16, 8, 8, 6, 6),
            (40, 14, 8, 8, 6, 4),
        )
        if self._header_icon is None:
            return tuple(
                (0, title_px, left, right, 0, top)
                for _, title_px, left, right, _gap, top in candidates
            )
        return candidates

    def _create_quick_actions(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("DashboardPanel")
        panel.setFixedHeight(100)
        panel.setMinimumWidth(0)

        layout = QGridLayout(panel)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setHorizontalSpacing(10)
        layout.setVerticalSpacing(6)
        self._quick_layout = layout
        self._quick_buttons: list[QPushButton] = []
        self._quick_rows = 1

        buttons = [
            ("+ Úraz", True),
            ("Nový úkol", True),
            ("Nová událost", True),
            ("💾 Záloha", True),
            ("♻ Obnova", True),
        ]

        for column, (text, enabled) in enumerate(buttons):
            button = QPushButton(text)
            button.setObjectName("QuickButton")
            button.setEnabled(enabled)
            button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

            if text == "+ Úraz" and self.open_accidents_callback:
                button.clicked.connect(self.open_accidents_callback)
            elif text == "Nový úkol" and self.open_tasks_callback:
                button.clicked.connect(self.open_tasks_callback)
            elif text == "Nová událost" and self.open_new_meeting_callback:
                button.clicked.connect(self.open_new_meeting_callback)
            elif text == "💾 Záloha":
                button.clicked.connect(self._show_backup_dialog)
            elif text == "♻ Obnova":
                button.clicked.connect(self._show_restore_dialog)

            self._quick_buttons.append(button)
            layout.addWidget(button, 0, column, Qt.AlignmentFlag.AlignVCenter)

        layout.setColumnStretch(len(buttons), 1)
        return panel

    def _show_backup_dialog(self) -> None:
        dialog = CompleteBackupConfirmDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        if dialog.action == ACTION_CANCEL:
            return
        if dialog.action == ACTION_GO_TO_SPRAVA_DAT:
            self._open_sprava_dat(TAB_BACKUP)
            return
        if dialog.action == ACTION_PROCEED:
            if instance_backup_workflow_service.create_instance_backup_ui(self):
                self._refresh_sprava_dat_status()

    def _show_restore_dialog(self) -> None:
        dialog = CompleteRestoreConfirmDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        if dialog.action == ACTION_CANCEL:
            return
        if dialog.action == ACTION_GO_TO_SPRAVA_DAT:
            self._open_sprava_dat(TAB_BACKUP)
            return
        if dialog.action == ACTION_PROCEED:
            if instance_backup_workflow_service.restore_instance_backup_ui(self):
                self._refresh_sprava_dat_status()

    def _open_sprava_dat(self, tab_key: str) -> None:
        if callable(self.open_sprava_dat_callback):
            self.open_sprava_dat_callback(tab_key)

    def _refresh_sprava_dat_status(self) -> None:
        if callable(self.refresh_sprava_dat_callback):
            self.refresh_sprava_dat_callback()

    def _placeholder_panel(self, title: str, text: str) -> QFrame:
        panel = QFrame()
        panel.setObjectName("DashboardPanel")

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(18, 14, 18, 14)

        title_label = QLabel(title)
        title_label.setObjectName("DashboardPanelTitle")

        text_label = QLabel(text)
        text_label.setObjectName("InfoText")
        text_label.setWordWrap(True)

        layout.addWidget(title_label)
        layout.addWidget(text_label)
        return panel

    def refresh(self):
        for widget in [
            self.summary,
            self.today,
            self.upcoming,
            self.accident_duties,
            self.calendar,
            self.activity,
            self.stats,
            self.controls,
            self.accidents,
            self.days_without_accident,
            self.novinky,
            self.exam_retraining,
        ]:
            if hasattr(widget, "refresh"):
                widget.refresh()
        self._aplikuj_viditelnost_panelu()
