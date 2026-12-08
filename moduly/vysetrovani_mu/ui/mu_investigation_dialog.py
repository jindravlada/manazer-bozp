from datetime import date
import copy
import json

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.navigation.source_navigator import ACCIDENT_OPEN_RECORD, source_navigator
from core.shared.constants import ENTITY_ACCIDENT, ENTITY_AUDITY, ENTITY_MU_INVESTIGATION
from core.shared.sluzby.finding_service import finding_service
from core.widgets.nullable_date_edit import NullableDateEdit
from core.widgets.thp_worker_selector import ThpWorkerSelector
from moduly.vysetrovani_mu.constants import (
    DEFAULT_EVENT_CHARACTER,
    DEFAULT_MU_STATUS,
    DEFAULT_SOURCE_TYPE,
    EVENT_CHARACTER_URAZ,
    EVENT_CHARACTERS,
    MU_STATUS_DOKONCENO,
    MU_STATUS_ODLOZENO,
    MU_STATUS_PROBIHA,
    SOURCE_TYPE_ACCIDENT,
    SOURCE_TYPE_AUDIT,
    SOURCE_TYPE_CONTROL,
    SOURCE_TYPE_MANUAL,
    SOURCE_TYPE_LABELS,
    SOURCE_TYPES,
)
from moduly.vysetrovani_mu.ui.mu_findings_widget import MuFindingsWidget
from moduly.vysetrovani_mu.ui.mu_time_edit import MuTimeLineEdit
from moduly.vysetrovani_mu.ui.mu_investigation_source_panel import MuInvestigationSourcePanel
from moduly.vysetrovani_mu.ui.mu_ishikawa_widget import MuIshikawaWidget
from moduly.vysetrovani_mu.ui.mu_ohledani_mista_widget import MuOhledaniMistaWidget
from moduly.vysetrovani_mu.ui.mu_oznameni_widget import MuOznameniWidget
from moduly.vysetrovani_mu.ui.mu_prilohy_widget import MuPrilohyWidget
from moduly.vysetrovani_mu.ui.mu_source_selector_widget import MuSourceSelectorWidget
from moduly.vysetrovani_mu.ui.mu_casova_osa_widget import MuCasovaOsaWidget
from moduly.vysetrovani_mu.ui.mu_dodrzovani_predpisu_widget import MuDodrzovaniPredpisuWidget
from moduly.vysetrovani_mu.ui.mu_kontrola_souladu_widget import MuKontrolaSouladuWidget
from moduly.vysetrovani_mu.ui.mu_svedci_widget import MuSvedciWidget
from moduly.vysetrovani_mu.ui.mu_zaver_widget import MuZaverWidget
from core.widgets.editor_dialog_controller import (
    EDITOR_CLOSE_LABEL,
    EDITOR_SAVE_LABEL,
    configure_editor_close_button,
    configure_editor_save_button,
    confirm_unsaved_editor_close,
)
from moduly.vysetrovani_mu.sluzby.mu_investigation_service import (
    InvestigationStatusError,
    mu_investigation_service,
)
from moduly.vysetrovani_mu.sluzby.mu_report_service import (
    mu_report_service,
    report_action_label,
)
from moduly.vysetrovani_mu.ui.mu_zajisteni_dukazu_widget import MuZajisteniDukazuWidget
from moduly.vysetrovani_mu.sluzby.mu_source_context import (
    resolve_mu_event_origin,
    resolve_mu_source_context,
)
from moduly.vysetrovani_mu.sluzby.mu_investigation_check import InvestigationCheckResult

_SAVE_CLOSE_LABEL = "Uložit a zavřít"
_UNSAVED_ABORT_LABEL = "Zpět"
_SAVE_CONFIRMATION_TEXT = "Změny byly úspěšně uloženy."


def _exec_message_box(box: QMessageBox) -> int:
    return int(box.exec())


class MuInvestigationDialog(QDialog):
    _SOURCE_ENTITY_TYPES = {
        SOURCE_TYPE_ACCIDENT: ENTITY_ACCIDENT,
        SOURCE_TYPE_AUDIT: ENTITY_AUDITY,
    }
    _OPEN_BUTTON_LABELS = {
        SOURCE_TYPE_ACCIDENT: "Otevřít zdrojový záznam",
        SOURCE_TYPE_AUDIT: "Otevřít audit",
    }

    def __init__(self, parent=None, investigation=None, *, accident_id: int | None = None):
        super().__init__(parent)

        self.investigation = investigation
        self._preset_accident_id = accident_id
        self._suppress_event_character_source_switch = False
        self._baseline: object | None = None
        self._closing = False
        self._was_saved = False

        self.setWindowTitle("Vyšetřování mimořádné události")
        self.resize(860, 720)

        layout = QVBoxLayout(self)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._basic_tab(), "Spis")
        self.oznameni_widget = MuOznameniWidget()
        self.tabs.addTab(self.oznameni_widget, "Oznámení")
        self.zajisteni_dukazu_widget = MuZajisteniDukazuWidget()
        self.tabs.addTab(self.zajisteni_dukazu_widget, "Zajištění důkazů")
        self.ohledani_mista_widget = MuOhledaniMistaWidget()
        self.tabs.addTab(self.ohledani_mista_widget, "Ohledání místa")
        self.svedci_widget = MuSvedciWidget()
        self.tabs.addTab(self.svedci_widget, "Svědci")
        self.casova_osa_widget = MuCasovaOsaWidget()
        self.tabs.addTab(self.casova_osa_widget, "Časová osa")
        self.dodrzovani_predpisu_widget = MuDodrzovaniPredpisuWidget()
        self.tabs.addTab(self.dodrzovani_predpisu_widget, "Dodržování předpisů")
        self.kontrola_souladu_widget = MuKontrolaSouladuWidget()
        self.tabs.addTab(self.kontrola_souladu_widget, "Kontrola souladu")
        # MU-UX-HYPOTHESIS-TABS-2 – hlavní záložky; mezi ně lze později vložit Bariéry.
        self.ishikawa_widget = MuIshikawaWidget(on_findings_changed=self._refresh_findings_tab)
        self.tabs.addTab(self.ishikawa_widget, "Hypotézy")
        self.findings_widget = MuFindingsWidget()
        self.tabs.addTab(self.findings_widget, "Zjištění")
        self.zaver_widget = MuZaverWidget()
        self.tabs.addTab(self.zaver_widget, "Závěr")
        self.prilohy_widget = MuPrilohyWidget()
        self.tabs.addTab(self.prilohy_widget, "Přílohy")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self.tabs)

        layout.addLayout(self._build_footer())

        self.started_at_edit.dateChanged.connect(self._sync_casova_osa_started_at)
        self.event_date_edit.dateChanged.connect(self._sync_casova_osa_event_origin)
        self.event_time_edit.textChanged.connect(self._sync_casova_osa_event_origin)
        self.oznameni_widget.oznameni_datum.dateChanged.connect(self._sync_casova_osa_oznameni)
        self.oznameni_widget.oznameni_cas.textChanged.connect(self._sync_casova_osa_oznameni)
        self.zajisteni_dukazu_widget.dukazy_datum.dateChanged.connect(self._sync_casova_osa_zajisteni)
        self.zajisteni_dukazu_widget.dukazy_cas.textChanged.connect(self._sync_casova_osa_zajisteni)
        self.zajisteni_dukazu_widget.dukazy_datum_fotek.dateChanged.connect(self._sync_casova_osa_zajisteni)
        self.zajisteni_dukazu_widget.dukazy_cas_fotek.textChanged.connect(self._sync_casova_osa_zajisteni)

        investigation_id = investigation.id if investigation is not None else None
        self.ishikawa_widget.set_investigation_id(investigation_id)
        self.findings_widget.set_investigation_id(investigation_id)
        self.zaver_widget.set_investigation_id(investigation_id)

        if investigation is not None:
            number = investigation.number or "—"
            self.number_header.setText(f"Číslo: {number}")
            self.title_edit.setText(investigation.title or "")
            self._set_event_character(investigation.event_character or DEFAULT_EVENT_CHARACTER)
            self._set_source_type(investigation.source_type or DEFAULT_SOURCE_TYPE)
            self.source_selector.set_source(
                investigation.source_type or DEFAULT_SOURCE_TYPE,
                investigation.source_id,
                investigation.source_label or "",
            )
            self.started_at_edit.set_date_value(investigation.started_at)
            self._set_event_origin_widgets(
                *resolve_mu_event_origin(
                    investigation,
                    investigation.source_type or DEFAULT_SOURCE_TYPE,
                    investigation.source_id,
                )
            )
            self.lead_thp_worker_selector.set_person_id(investigation.lead_thp_worker_id)
            self.short_description_edit.setPlainText(investigation.short_description or "")
            self.zaver_widget.set_conclusion(investigation.conclusion or "")
            self.zaver_widget.load_json(getattr(investigation, "zaver_json", "") or "")
            self._refresh_zaver_sources()
            self.ohledani_mista_widget.load_json(getattr(investigation, "ohledani_mista_json", "") or "")
            self.zajisteni_dukazu_widget.load_json(getattr(investigation, "zajisteni_dukazu_json", "") or "")
            self.svedci_widget.load_json(self._svedci_json_for_load(investigation))
            self.casova_osa_widget.load_json(getattr(investigation, "casova_osa_json", "") or "")
            self.dodrzovani_predpisu_widget.load_json(
                getattr(investigation, "dodrzovani_predpisu_json", "") or ""
            )
            self.kontrola_souladu_widget.load_json(getattr(investigation, "kontrola_souladu_json", "") or "")
            self.ishikawa_widget.load_json(getattr(investigation, "ishikawa_json", "") or "")
            self.oznameni_widget.load_from_investigation(investigation)
        elif accident_id is not None:
            self._preset_from_accident(accident_id)
        else:
            self._on_source_type_changed()

        self._refresh_zaver_sources()
        self._refresh_source_dependent_widgets()
        self._update_source_panel()
        self._sync_kontrola_souladu_event_character()
        self._previous_event_character = self.event_character_combo.currentText()
        self.zaver_widget.close_button.clicked.connect(self._close_investigation)
        self.zaver_widget.reopen_button.clicked.connect(self._reopen_investigation)
        stored_status = (
            investigation.status if investigation is not None else DEFAULT_MU_STATUS
        )
        self._set_status_choices(stored_status)
        self._capture_baseline()

    @property
    def was_saved(self) -> bool:
        return self._was_saved

    def _build_footer(self) -> QHBoxLayout:
        """MU-EDITOR-SAVE-1: vpravo Uložit | Uložit a zavřít | Zavřít."""
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(8)

        self.check_spis_btn = QPushButton("Kontrola spisu")
        self.check_spis_btn.clicked.connect(self._open_investigation_check)
        self.report_btn = QPushButton(report_action_label(DEFAULT_MU_STATUS))
        self.report_btn.clicked.connect(self.generate_final_report)
        footer.addWidget(self.check_spis_btn)
        footer.addWidget(self.report_btn)
        footer.addStretch(1)

        self._save_btn = QPushButton()
        configure_editor_save_button(self._save_btn)
        self._save_btn.setText(EDITOR_SAVE_LABEL)

        self._save_close_btn = QPushButton(_SAVE_CLOSE_LABEL)
        configure_editor_save_button(self._save_close_btn)
        self._save_close_btn.setText(_SAVE_CLOSE_LABEL)

        self._close_btn = QPushButton()
        configure_editor_close_button(self._close_btn, is_new=False)
        self._close_btn.setText(EDITOR_CLOSE_LABEL)

        for button in (
            self.check_spis_btn,
            self.report_btn,
            self._save_btn,
            self._save_close_btn,
            self._close_btn,
        ):
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            button.setAutoDefault(False)
            button.setDefault(False)

        self._save_btn.clicked.connect(self._save_keep_open)
        self._save_close_btn.clicked.connect(self._save_and_close)
        self._close_btn.clicked.connect(self._request_close)

        footer.addWidget(self._save_btn)
        footer.addWidget(self._save_close_btn)
        footer.addWidget(self._close_btn)
        return footer

    def _capture_baseline(self) -> None:
        self._baseline = copy.deepcopy(self.get_data())

    def _is_dirty(self) -> bool:
        return self.get_data() != self._baseline

    def _save_keep_open(self) -> None:
        """Uloží změny, potvrdí úspěch a editor nechá otevřený."""
        show_confirmation = self._is_dirty() or self.investigation is None
        if not self._persist():
            return
        if show_confirmation:
            self._show_save_confirmation()

    def _show_save_confirmation(self) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(self.windowTitle())
        box.setText(_SAVE_CONFIRMATION_TEXT)
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        ok_button = box.button(QMessageBox.StandardButton.Ok)
        if ok_button is not None:
            ok_button.setText("OK")
        _exec_message_box(box)

    def _save_and_close(self) -> None:
        if self._persist():
            self._done_accept()

    def _persist(self) -> bool:
        """Společné uložení pro Uložit, Uložit a zavřít i dotaz při zavření."""
        if self._reject_invalid_times():
            return False
        self._warn_unresolved_findings()
        data = self.get_data()
        try:
            if self.investigation is None:
                saved = mu_investigation_service.create_investigation(**data)
            else:
                saved = mu_investigation_service.update_investigation(
                    self.investigation.id,
                    **data,
                )
                if saved is None:
                    QMessageBox.warning(
                        self,
                        self.windowTitle(),
                        "Vyšetřování nebylo nalezeno.",
                    )
                    return False
        except Exception as exc:
            QMessageBox.warning(
                self,
                self.windowTitle(),
                "Vyšetřování se nepodařilo uložit.\n\n" + str(exc),
            )
            return False

        self.investigation = mu_investigation_service.get_by_id(saved.id) or saved
        self._apply_saved_investigation()
        follow_up = self.get_data()
        if follow_up != data and self.investigation is not None:
            try:
                updated = mu_investigation_service.update_investigation(
                    self.investigation.id,
                    **follow_up,
                )
            except Exception as exc:
                QMessageBox.warning(
                    self,
                    self.windowTitle(),
                    "Vyšetřování se nepodařilo uložit.\n\n" + str(exc),
                )
                return False
            if updated is None:
                QMessageBox.warning(
                    self,
                    self.windowTitle(),
                    "Vyšetřování nebylo nalezeno.",
                )
                return False
            self.investigation = mu_investigation_service.get_by_id(updated.id) or updated
        self._was_saved = True
        self._capture_baseline()
        return True

    def _warn_unresolved_findings(self) -> None:
        investigation_id = self.investigation.id if self.investigation is not None else None
        if investigation_id is None or not finding_service.has_unresolved(
            ENTITY_MU_INVESTIGATION,
            investigation_id,
        ):
            return
        QMessageBox.information(
            self,
            "Závěr",
            "Vyšetřování obsahuje otevřená zjištění.",
        )

    def _set_status_choices(self, status: str) -> None:
        status = (status or DEFAULT_MU_STATUS).strip()
        closed = status == MU_STATUS_DOKONCENO
        self.status_combo.blockSignals(True)
        self.status_combo.clear()
        if closed:
            self.status_combo.addItem(MU_STATUS_DOKONCENO)
            self.status_combo.setEnabled(False)
        else:
            self.status_combo.addItems([MU_STATUS_PROBIHA, MU_STATUS_ODLOZENO])
            if status not in (MU_STATUS_PROBIHA, MU_STATUS_ODLOZENO):
                status = MU_STATUS_PROBIHA
            self.status_combo.setCurrentText(status)
            self.status_combo.setEnabled(True)
        self.status_combo.blockSignals(False)
        self._sync_closure_buttons()
        self._sync_report_button()

    def _sync_closure_buttons(self) -> None:
        closed = self.status_combo.currentText() == MU_STATUS_DOKONCENO
        self.zaver_widget.close_button.setVisible(not closed)
        self.zaver_widget.reopen_button.setVisible(closed)

    def _sync_report_button(self) -> None:
        self.report_btn.setText(self._report_window_title())

    def _close_investigation(self) -> None:
        if self._reject_invalid_times():
            return
        data = self.get_data()
        missing = mu_investigation_service.closure_missing(data)
        if missing:
            self._show_notice("\n".join(missing))
            return
        if not self._confirm_action(self._closure_confirmation_text(data)):
            return

        investigation_id = self.investigation.id if self.investigation is not None else None
        try:
            saved = mu_investigation_service.close_investigation(investigation_id, **data)
        except InvestigationStatusError as exc:
            self._show_notice(str(exc))
            return
        except Exception as exc:
                self._show_notice(
                    "Spis je uzavřen, ale odvozené údaje se nepodařilo znovu uložit.\n\n"
                    + str(exc)
                )
                return

        self.investigation = mu_investigation_service.get_by_id(saved.id) or saved
        self._apply_saved_investigation()
        self._set_status_choices(MU_STATUS_DOKONCENO)
        self._was_saved = True
        follow_up = self.get_data()
        if self._without_status(follow_up) != self._without_status(data):
            try:
                updated = mu_investigation_service.update_investigation(
                    self.investigation.id,
                    **follow_up,
                )
            except Exception as exc:
                self._show_notice(
                    "Spis je uzavřen, ale odvozené údaje se nepodařilo znovu uložit.\n\n"
                    + str(exc)
                )
                return
            if updated is not None:
                self.investigation = mu_investigation_service.get_by_id(updated.id) or updated
        self._capture_baseline()

    def _reopen_investigation(self) -> None:
        if self.investigation is None or not self.investigation.id:
            return
        if not self._confirm_action(
            "Opravdu chcete znovu otevřít vyšetřování?\n\n"
            "Stav spisu se změní na Probíhá. Údaje o uzavření a již vytvořené "
            "dokumenty zůstanou zachovány. Při dalším uzavření bude potřeba "
            "údaje znovu potvrdit."
        ):
            return
        dirty_before = self._is_dirty()
        try:
            saved = mu_investigation_service.reopen_investigation(self.investigation.id)
        except InvestigationStatusError as exc:
            self._show_notice(str(exc))
            return
        except Exception as exc:
            self._show_notice("Vyšetřování se nepodařilo znovu otevřít.\n\n" + str(exc))
            return
        self.investigation = mu_investigation_service.get_by_id(saved.id) or saved
        self._set_status_choices(MU_STATUS_PROBIHA)
        self._was_saved = True
        if not dirty_before:
            self._capture_baseline()

    def _closure_warnings(self) -> list[str]:
        warnings: list[str] = []
        investigation_id = self.investigation.id if self.investigation is not None else None
        if investigation_id is not None and finding_service.has_unresolved(
            ENTITY_MU_INVESTIGATION,
            investigation_id,
        ):
            warnings.append("Vyšetřování obsahuje otevřená zjištění.")
        unfinished = self._unfinished_measures(investigation_id)
        if unfinished:
            warnings.append(f"Nesplněná opatření: {len(unfinished)}.")
        try:
            from moduly.vysetrovani_mu.sluzby.mu_investigation_check import (
                CHECK_SEVERITY_ERROR,
                CHECK_SEVERITY_WARNING,
                run_investigation_checks,
            )

            issues = [
                result
                for result in run_investigation_checks(self.build_check_snapshot())
                if result.severity in {CHECK_SEVERITY_ERROR, CHECK_SEVERITY_WARNING}
            ]
        except Exception:
            issues = []
        if issues:
            titles = "; ".join(result.title for result in issues[:6] if result.title)
            warnings.append(f"Metodické nedostatky: {titles}.")
        return warnings

    def _unfinished_measures(self, investigation_id: int | None) -> list:
        if investigation_id is None:
            return []
        from moduly.ukoly.constants import TASK_TYPE_INVESTIGATION_ACTION
        from moduly.ukoly.sluzby.task_service import task_service

        tasks = []
        seen: set[int] = set()

        def add(task) -> None:
            if task is None or getattr(task, "id", None) in seen:
                return
            if (getattr(task, "task_type", "") or "") == TASK_TYPE_INVESTIGATION_ACTION:
                return
            if str(getattr(task, "source_check_code", "") or "").strip():
                return
            if bool(getattr(task, "canceled", False)):
                return
            if str(getattr(task, "status", "") or "").strip() == "Zrušeno":
                return
            if bool(getattr(task, "completed", False)):
                return
            seen.add(int(task.id))
            tasks.append(task)

        for task in task_service.list_by_source(ENTITY_MU_INVESTIGATION, investigation_id):
            add(task)
        for finding in finding_service.get_for_entity(ENTITY_MU_INVESTIGATION, investigation_id):
            task_id = getattr(finding, "task_id", None)
            if task_id:
                add(task_service.get_task_by_id(int(task_id)))
        return tasks

    def _closure_confirmation_text(self, data: dict) -> str:
        payload = mu_investigation_service._closure_payload(data.get("zaver_json"))
        lines = [
            "Opravdu chcete uzavřít vyšetřování?",
            "",
            "Stav spisu se změní na Dokončeno.",
            f"Datum uzavření: {payload.get('uzavreni_datum') or ''}",
            f"Uzavřel: {payload.get('uzavreni_vedouci') or ''}",
            "Závěrečné shrnutí je součástí ukládaného spisu.",
        ]
        warnings = self._closure_warnings()
        if warnings:
            lines.extend(["", "Upozornění:"])
            lines.extend(f"• {item}" for item in warnings)
            lines.extend(["", "Tato upozornění uzavření nebrání."])
        return "\n".join(lines)

    def _confirm_action(self, text: str) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(self.windowTitle())
        box.setText(text)
        box.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        box.setDefaultButton(QMessageBox.StandardButton.No)
        yes_button = box.button(QMessageBox.StandardButton.Yes)
        no_button = box.button(QMessageBox.StandardButton.No)
        if yes_button is not None:
            yes_button.setText("Ano")
        if no_button is not None:
            no_button.setText("Ne")
        return _exec_message_box(box) == QMessageBox.StandardButton.Yes

    def _show_notice(self, text: str) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(self.windowTitle())
        box.setText(text)
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        ok_button = box.button(QMessageBox.StandardButton.Ok)
        if ok_button is not None:
            ok_button.setText("OK")
        _exec_message_box(box)

    @staticmethod
    def _without_status(data: dict) -> dict:
        payload = dict(data)
        payload.pop("status", None)
        return payload

    def _apply_saved_investigation(self) -> None:
        if self.investigation is None:
            return
        number = self.investigation.number or "—"
        self.number_header.setText(f"Číslo: {number}")
        investigation_id = self.investigation.id
        self.ishikawa_widget.set_investigation_id(investigation_id)
        self.findings_widget.set_investigation_id(investigation_id)
        self.zaver_widget.set_investigation_id(investigation_id)
        self._refresh_source_dependent_widgets()

    def _close_outcome(self) -> str:
        """``close`` zavře bez dalšího zápisu, ``saved`` po uložení, ``abort`` zůstane."""
        if self._closing or not self._is_dirty():
            return "close"
        decision = confirm_unsaved_editor_close(
            self,
            title=self.windowTitle(),
            abort_label=_UNSAVED_ABORT_LABEL,
        )
        if decision == "cancel":
            return "abort"
        if decision == "discard":
            return "close"
        if not self._persist():
            return "abort"
        return "saved"

    def _request_close(self) -> None:
        self.reject()

    def _done_accept(self) -> None:
        self._closing = True
        QDialog.accept(self)

    def _done_reject(self) -> None:
        self._closing = True
        QDialog.reject(self)

    def accept(self) -> None:
        if self._closing:
            QDialog.accept(self)
            return
        self._save_and_close()

    def reject(self) -> None:
        if self._closing:
            QDialog.reject(self)
            return
        outcome = self._close_outcome()
        if outcome == "abort":
            return
        if outcome == "saved":
            self._done_accept()
            return
        self._done_reject()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._closing:
            event.accept()
            return
        if not self.isVisible():
            self._closing = True
            event.accept()
            return
        outcome = self._close_outcome()
        if outcome == "abort":
            event.ignore()
            return
        self._closing = True
        if outcome == "saved":
            QDialog.accept(self)
        event.accept()

    def _on_event_character_changed(self, new_character: str) -> None:
        self._sync_kontrola_souladu_event_character()

        if self._suppress_event_character_source_switch:
            return

        previous_character = getattr(self, "_previous_event_character", "")
        if (
            previous_character == EVENT_CHARACTER_URAZ
            and new_character != EVENT_CHARACTER_URAZ
            and self._current_source_type() == SOURCE_TYPE_ACCIDENT
        ):
            self._set_source_type(SOURCE_TYPE_MANUAL)
            self._refresh_source_dependent_widgets()
            self._update_source_panel()

        self._previous_event_character = new_character

    def _refresh_findings_tab(self) -> None:
        self.findings_widget.refresh()

    def _on_tab_changed(self, index: int) -> None:
        if self.tabs.widget(index) is self.zaver_widget:
            self._refresh_zaver_sources()
            self.zaver_widget.refresh_measures_summary()
        elif self.tabs.widget(index) is self.findings_widget:
            self.findings_widget.refresh()
        elif self.tabs.widget(index) is self.prilohy_widget:
            self._refresh_prilohy()

    def generate_final_report(self) -> None:
        if self.investigation is None or self._is_dirty():
            if not self._confirm_save_before_report():
                return
            if not self._persist():
                return
        if self.investigation is None or not self.investigation.id:
            return
        try:
            mu_report_service.open_for_investigation(self.investigation.id)
        except Exception as exc:
            QMessageBox.warning(
                self,
                self._report_window_title(),
                f"Zprávu se nepodařilo sestavit.\n\n{exc}",
            )
            return
        self._refresh_prilohy()

    def _report_window_title(self) -> str:
        return report_action_label(self.status_combo.currentText())

    def _confirm_save_before_report(self) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(self._report_window_title())
        box.setText("Před sestavením zprávy je třeba uložit spis.")
        box.setInformativeText("Uložit změny a zprávu sestavit?")
        box.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        box.setDefaultButton(QMessageBox.StandardButton.No)
        yes_button = box.button(QMessageBox.StandardButton.Yes)
        no_button = box.button(QMessageBox.StandardButton.No)
        if yes_button is not None:
            yes_button.setText("Ano")
        if no_button is not None:
            no_button.setText("Ne")
        return _exec_message_box(box) == QMessageBox.StandardButton.Yes

    def _refresh_prilohy(self) -> None:
        investigation_id = self.investigation.id if self.investigation is not None else None
        self.prilohy_widget.refresh(
            investigation_id,
            zajisteni_dukazu_json=self.zajisteni_dukazu_widget.get_json(),
            casova_osa_json=self.casova_osa_widget.get_json(),
            ohledani_mista_json=self.ohledani_mista_widget.get_json(),
        )

    def _refresh_zaver_sources(self) -> None:
        worker = self.lead_thp_worker_selector.current_person()
        oznameni_data = self.oznameni_widget.get_data()
        self.zaver_widget.apply_investigation_sources(
            short_description=self.short_description_edit.toPlainText(),
            oznameni_popis=oznameni_data.get("oznameni_popis", ""),
            lead_thp_worker_id=self.lead_thp_worker_selector.current_person_id(),
            lead_thp_worker_name=(
                worker.display_name
                if worker is not None
                else self.lead_thp_worker_selector.currentText().strip()
            ),
        )

    def _sync_kontrola_souladu_event_character(self) -> None:
        self.kontrola_souladu_widget.set_event_character(self.event_character_combo.currentText())

    def _basic_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(10)

        self.source_panel = MuInvestigationSourcePanel()
        self.source_panel.open_requested.connect(self._open_source_record)
        layout.addWidget(self.source_panel)

        self.number_header = QLabel("Číslo: —")
        self.number_header.setObjectName("SectionTitle")
        layout.addWidget(self.number_header)

        card = QFrame()
        card.setObjectName("ModulePanel")
        form = QFormLayout(card)
        form.setContentsMargins(12, 12, 12, 12)

        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Stručný název události")

        self.event_character_combo = QComboBox()
        self.event_character_combo.addItems(EVENT_CHARACTERS)
        self.event_character_combo.currentTextChanged.connect(self._on_event_character_changed)

        self.source_type_combo = QComboBox()
        for source_type in SOURCE_TYPES:
            self.source_type_combo.addItem(SOURCE_TYPE_LABELS[source_type], source_type)
        self.source_type_combo.currentIndexChanged.connect(self._on_source_type_changed)

        self.source_selector = MuSourceSelectorWidget()
        self.source_selector.accident_combo.currentIndexChanged.connect(self._update_source_panel)
        self.source_selector.audit_combo.currentIndexChanged.connect(self._update_source_panel)
        self.source_selector.control_combo.currentIndexChanged.connect(self._update_source_panel)
        self.source_selector.text_edit.textChanged.connect(self._update_source_panel)
        self.source_selector.accident_combo.currentIndexChanged.connect(self._refresh_source_dependent_widgets)
        self.source_selector.audit_combo.currentIndexChanged.connect(self._refresh_source_dependent_widgets)
        self.source_selector.control_combo.currentIndexChanged.connect(self._refresh_source_dependent_widgets)
        self.source_selector.text_edit.textChanged.connect(self._refresh_source_dependent_widgets)

        self.started_at_edit = NullableDateEdit()
        self.started_at_edit.set_date_value(date.today())

        self.event_date_edit = NullableDateEdit()
        self.event_time_edit = MuTimeLineEdit()
        event_origin_row = QWidget()
        event_origin_layout = QHBoxLayout(event_origin_row)
        event_origin_layout.setContentsMargins(0, 0, 0, 0)
        event_origin_layout.setSpacing(8)
        event_origin_layout.addWidget(QLabel("Datum"))
        event_origin_layout.addWidget(self.event_date_edit, 1)
        event_origin_layout.addWidget(QLabel("Čas"))
        event_origin_layout.addWidget(self.event_time_edit, 1)

        self.status_combo = QComboBox()
        self.status_combo.addItems([
            MU_STATUS_PROBIHA,
            MU_STATUS_ODLOZENO,
        ])
        self.status_combo.setCurrentText(DEFAULT_MU_STATUS)

        self.lead_thp_worker_selector = ThpWorkerSelector()

        self.short_description_edit = QTextEdit()
        self.short_description_edit.setPlaceholderText("Stručný popis události a rozsahu šetření")
        self.short_description_edit.setFixedHeight(110)

        form.addRow("Název události:", self.title_edit)
        form.addRow("Charakter události:", self.event_character_combo)
        form.addRow("Zdroj podnětu:", self.source_type_combo)
        form.addRow("Zdroj:", self.source_selector)
        form.addRow("Vznik události:", event_origin_row)
        form.addRow("Šetření zahájeno:", self.started_at_edit)
        form.addRow("Stav:", self.status_combo)
        form.addRow("Vedoucí šetření:", self.lead_thp_worker_selector)
        form.addRow("Stručný popis:", self.short_description_edit)

        layout.addWidget(card, 1)
        return tab

    def _set_event_character(self, value: str) -> None:
        self._suppress_event_character_source_switch = True
        index = self.event_character_combo.findText(value)
        if index >= 0:
            self.event_character_combo.setCurrentIndex(index)
        self._previous_event_character = self.event_character_combo.currentText()
        self._suppress_event_character_source_switch = False

    def _set_source_type(self, source_type: str) -> None:
        index = self.source_type_combo.findData(source_type)
        if index >= 0:
            self.source_type_combo.blockSignals(True)
            self.source_type_combo.setCurrentIndex(index)
            self.source_type_combo.blockSignals(False)
            self.source_selector.set_source_type(source_type)

    def _on_source_type_changed(self) -> None:
        source_type = self.source_type_combo.currentData() or DEFAULT_SOURCE_TYPE
        self.source_selector.set_source_type(source_type)
        self._update_source_panel()
        self._refresh_source_dependent_widgets()

    def _current_source_id(self) -> int | None:
        source_id = self.source_selector.current_source_id()
        if source_id is not None:
            return source_id
        if self.investigation is not None:
            return self.investigation.source_id
        return None

    def _current_source_label(self) -> str:
        label = self.source_selector.current_source_label()
        if label:
            return label
        if self.investigation is not None:
            return (self.investigation.source_label or "").strip()
        return ""

    def _preset_from_accident(self, accident_id: int) -> None:
        from moduly.kniha_urazu.sluzby.accident_service import accident_service

        accident = accident_service.get_by_id(accident_id)
        if accident is None:
            self._on_source_type_changed()
            return

        self._set_event_origin_widgets(
            *resolve_mu_event_origin(None, SOURCE_TYPE_ACCIDENT, accident_id)
        )
        self._set_event_character(EVENT_CHARACTER_URAZ)
        self._set_source_type(SOURCE_TYPE_ACCIDENT)

        label = accident.number or f"ID {accident.id}"
        name = (accident.employee_name or "").strip()
        if name:
            label = f"{label} — {name}"
        self.source_selector.set_source(SOURCE_TYPE_ACCIDENT, accident_id, label)

        if accident.accident_date is not None and self.started_at_edit.get_date() is None:
            self.started_at_edit.set_date_value(accident.accident_date)

        if not self.title_edit.text().strip():
            popis = (accident.popis_urazoveho_deje or "").strip()
            if popis:
                self.title_edit.setText(popis.splitlines()[0][:250])

    def _refresh_source_dependent_widgets(self) -> None:
        investigation_id = self.investigation.id if self.investigation is not None else None
        investigation_number = self.investigation.number if self.investigation is not None else ""
        source_type = self._current_source_type()
        source_id = self._current_source_id()
        source_label = self.source_selector.current_source_label() or (
            (self.investigation.source_label or "") if self.investigation is not None else ""
        )

        context = resolve_mu_source_context(
            source_type,
            source_id,
            source_label,
            investigation_number,
        )
        if not context.event_number and investigation_number:
            context.event_number = investigation_number

        self.oznameni_widget.set_context(
            source_type,
            source_id,
            source_label,
            investigation_number,
        )
        self.zajisteni_dukazu_widget.set_context(
            investigation_id,
            event_number=context.event_number,
            context=context,
        )
        self.ohledani_mista_widget.set_context(
            investigation_id,
            event_number=context.event_number,
            investigation_number=investigation_number,
        )
        self.svedci_widget.set_context(
            investigation_id,
            event_number=context.event_number,
        )
        event_datum, event_cas = self._form_event_origin()
        self.casova_osa_widget.set_context(
            investigation_id,
            event_number=context.event_number,
            started_at=self.started_at_edit.get_date(),
            source_type=source_type,
            source_id=source_id,
            event_datum=event_datum,
            event_cas=event_cas,
            **self._casova_osa_oznameni_context(),
        )
        self.casova_osa_widget.set_zajisteni_context(**self._casova_osa_zajisteni_context())
        self.dodrzovani_predpisu_widget.set_context(
            investigation_id,
            event_number=context.event_number,
        )

    def _casova_osa_oznameni_context(self) -> dict:
        oznameni = self.oznameni_widget.get_data()
        return {
            "oznameni_datum": oznameni.get("oznameni_datum"),
            "oznameni_cas": oznameni.get("oznameni_cas") or "",
        }

    def _form_event_origin(self) -> tuple[date | None, str]:
        return self.event_date_edit.get_date(), self.event_time_edit.value_for_save()

    def _set_event_origin_widgets(self, event_date: date | None, event_time: str) -> None:
        self.event_date_edit.set_date_value(event_date)
        self.event_time_edit.set_stored_text(event_time or "")

    def _reject_invalid_times(self) -> bool:
        blocking = [editor for editor in self.findChildren(MuTimeLineEdit) if editor.blocks_save()]
        if not blocking:
            return False
        target = blocking[0]
        page = target
        while page is not None and self.tabs.indexOf(page) < 0:
            page = page.parentWidget()
        if page is not None:
            self.tabs.setCurrentWidget(page)
        target.setFocus()
        QMessageBox.warning(
            self,
            self.windowTitle(),
            "Čas není ve správném tvaru.\n\n"
            "Červeně označené pole opravte na HH:MM, "
            "u synchronizace zařízení na HH:MM:SS, nebo ho vymažte.\n"
            "Oranžově označený původní zápis zůstane uložený, dokud ho nezměníte.",
        )
        return True

    def _sync_casova_osa_started_at(self) -> None:
        self.casova_osa_widget.set_started_at(self.started_at_edit.get_date())

    def _sync_casova_osa_event_origin(self) -> None:
        self.casova_osa_widget.set_event_origin(*self._form_event_origin())

    def _sync_casova_osa_oznameni(self) -> None:
        self.casova_osa_widget.set_oznameni_context(**self._casova_osa_oznameni_context())

    def _casova_osa_zajisteni_context(self) -> dict:
        widget = self.zajisteni_dukazu_widget
        return {
            "datum": widget.dukazy_datum.get_date(),
            "cas": widget.dukazy_cas.value_for_save(),
            "datum_fotek": widget.dukazy_datum_fotek.get_date(),
            "cas_fotek": widget.dukazy_cas_fotek.value_for_save(),
        }

    def _sync_casova_osa_zajisteni(self) -> None:
        self.casova_osa_widget.set_zajisteni_context(**self._casova_osa_zajisteni_context())

    def _svedci_json_for_load(self, investigation) -> str:
        raw = getattr(investigation, "svedci_json", "") or ""
        if raw.strip():
            return raw

        witness_keys = (
            "pocet_svedku",
            "svedci",
            "svedci_oddeleni",
            "vyjadreni_obsahuje_udaje",
            "vyjadreni_vracena",
            "rozhovor_po_vyjadreni",
        )
        try:
            zajisteni_data = json.loads(getattr(investigation, "zajisteni_dukazu_json", "") or "{}")
        except Exception:
            zajisteni_data = {}

        migrated = {key: zajisteni_data[key] for key in witness_keys if key in zajisteni_data}
        if not migrated:
            return raw
        return json.dumps(migrated, ensure_ascii=False)

    def _current_source_type(self) -> str:
        return self.source_type_combo.currentData() or DEFAULT_SOURCE_TYPE

    def _source_type_label(self) -> str:
        return SOURCE_TYPE_LABELS.get(self._current_source_type(), self._current_source_type())

    def _source_record_label(self) -> str:
        label = self.source_selector.current_source_label()
        if label:
            return label
        if self.investigation is not None:
            return (self.investigation.source_label or "").strip()
        return ""

    def _has_source_binding(self) -> bool:
        if self._current_source_type() == SOURCE_TYPE_MANUAL:
            return False

        if self.source_selector.has_binding():
            return True
        if self.investigation is None:
            return False
        source_type = self._current_source_type()
        if source_type in (SOURCE_TYPE_ACCIDENT, SOURCE_TYPE_AUDIT, SOURCE_TYPE_CONTROL):
            return isinstance(self.investigation.source_id, int) and self.investigation.source_id > 0
        return bool((self.investigation.source_label or "").strip())

    def _can_open_source_record(self) -> bool:
        source_type = self._current_source_type()
        entity_type = self._SOURCE_ENTITY_TYPES.get(source_type)
        source_id = self._current_source_id()
        if entity_type is None or source_id is None:
            return False
        return source_navigator.can_open(entity_type, source_id)

    def _update_source_panel(self) -> None:
        if not self._has_source_binding():
            self.source_panel.setVisible(False)
            return

        source_type = self._current_source_type()
        self.source_panel.set_content(
            self._source_type_label(),
            self._source_record_label(),
            can_open=self._can_open_source_record(),
            open_button_text=self._OPEN_BUTTON_LABELS.get(source_type, "Otevřít"),
        )

    def _open_source_record(self) -> None:
        source_type = self._current_source_type()
        entity_type = self._SOURCE_ENTITY_TYPES.get(source_type)
        source_id = self._current_source_id()
        if entity_type is None or source_id is None:
            return

        if entity_type == ENTITY_ACCIDENT:
            opened = source_navigator.open(
                entity_type,
                source_id,
                accident_target=ACCIDENT_OPEN_RECORD,
            )
        else:
            opened = source_navigator.open(entity_type, source_id)

        if not opened:
            QMessageBox.warning(
                self,
                "Navigace",
                "Zdrojový záznam se nepodařilo otevřít.",
            )

    def _open_investigation_check(self) -> None:
        from moduly.vysetrovani_mu.ui.mu_investigation_check_dialog import MuInvestigationCheckDialog

        dialog = MuInvestigationCheckDialog(
            self,
            snapshot=self.build_check_snapshot(),
            investigation_id=self.investigation.id if self.investigation is not None else None,
        )
        if dialog.exec() and dialog.navigation_result() is not None:
            self.navigate_to_check_result(dialog.navigation_result())

    def navigate_to_check_result(self, result: InvestigationCheckResult) -> None:
        tab_name = result.navigate_tab or result.tab_name
        field_name = result.navigate_field or None
        self.navigate_to(tab_name, field_name)

    def navigate_to(self, tab_name: str, field_name: str | None = None) -> None:
        if not tab_name:
            return

        tab_index = self._tab_index(tab_name)
        if tab_index >= 0:
            self.tabs.setCurrentIndex(tab_index)

        # MU-UX-7 – vnitřní podzáložky Dodržování předpisů.
        if tab_name == "Dodržování předpisů" and field_name:
            focused = self.dodrzovani_predpisu_widget.focus_field(field_name)
            if focused is not None:
                return

        widget = self._field_widget(field_name)
        self._focus_widget(widget)

    def _tab_index(self, tab_name: str) -> int:
        for index in range(self.tabs.count()):
            if self.tabs.tabText(index) == tab_name:
                return index
        return -1

    def _field_widget(self, field_name: str | None):
        if not field_name:
            return None

        getters = {
            "vedouci_setreni": lambda: self.lead_thp_worker_selector,
            "stav_setreni": lambda: self.status_combo,
            "charakter": lambda: self.event_character_combo,
            "zdroj": self._source_focus_widget,
            "datum_oznameni": lambda: self.oznameni_widget.oznameni_datum,
            "cas_oznameni": lambda: self.oznameni_widget.oznameni_cas,
            "okamzita_opatreni": lambda: self.oznameni_widget.op_prvni_pomoc,
            "zajisteni_mista": lambda: self.zajisteni_dukazu_widget.dukazy_datum,
            "fotodokumentace": lambda: self.zajisteni_dukazu_widget.dukazy_datum_fotek,
            "cas_fotodokumentace": lambda: self.zajisteni_dukazu_widget.dukazy_cas_fotek,
            "svedci": lambda: self.svedci_widget.pocet_svedku,
            "svedci_vyjadreni": lambda: self.svedci_widget.svedci_obsah,
            "casova_osa": lambda: self.casova_osa_widget.chronologie_table,
            "ishikawa": lambda: self.ishikawa_widget.table,
            "zjištění": lambda: self.findings_widget.table,
            "odpovedna_osoba": lambda: self.findings_widget.table,
            "termin": lambda: self.findings_widget.table,
            "zaver_shrnuti": lambda: self.zaver_widget.zaverecne_shrnuti_edit,
            "shrnuti_pricin": lambda: self.zaver_widget.vysledek_hlavni_priciny_edit,
        }
        if field_name.startswith("dodrz_"):
            return self.dodrzovani_predpisu_widget.resolve_field_widget(field_name)
        getter = getters.get(field_name)
        if getter is None:
            return None
        try:
            return getter()
        except Exception:
            return None

    def _source_focus_widget(self):
        source_type = self._current_source_type()
        selector = self.source_selector
        if source_type == SOURCE_TYPE_MANUAL:
            return selector.manual_page
        if source_type == SOURCE_TYPE_ACCIDENT:
            return selector.accident_combo
        if source_type == SOURCE_TYPE_AUDIT:
            return selector.audit_combo
        if source_type == SOURCE_TYPE_CONTROL:
            return selector.control_combo
        return selector.text_edit

    def _focus_widget(self, widget) -> None:
        if widget is None:
            return
        try:
            widget.setFocus(Qt.FocusReason.OtherFocusReason)
        except Exception:
            pass

    def build_check_snapshot(self) -> dict:
        data = self.get_data()

        investigation_id = self.investigation.id if self.investigation is not None else None
        findings = []
        if investigation_id is not None:
            findings = finding_service.get_for_entity(ENTITY_MU_INVESTIGATION, investigation_id)

        try:
            raw_causes = json.loads(self.ishikawa_widget.get_json() or "{}")
            if isinstance(raw_causes, dict):
                causes = raw_causes.get("causes") or []
            elif isinstance(raw_causes, list):
                causes = raw_causes
            else:
                causes = []
        except Exception:
            causes = []

        def _load_json(raw: str) -> dict:
            try:
                return json.loads(raw or "{}")
            except Exception:
                return {}

        oznameni_keys = (
            "oznameni_kdo",
            "oznameni_komu",
            "oznameni_datum",
            "oznameni_cas",
            "oznameni_bezodkladne",
            "oznameni_duvod_pozde",
            "oznameni_popis",
            "opatreni_prvni_pomoc",
            "opatreni_zzs",
            "opatreni_policie",
            "opatreni_hzs",
            "opatreni_zastavena_cinnost",
            "opatreni_zajisteno_misto",
            "opatreni_zabraneno_manipulaci",
            "opatreni_informovan_nadrizeny",
            "opatreni_informovan_bozp",
            "oznameni_bozp_datum",
            "oznameni_bozp_cas",
            "opatreni_informovany_dalsi",
            "dalsi_postup",
            "dalsi_postup_jiny",
        )

        return {
            "investigation_id": investigation_id,
            "investigation_number": self.investigation.number if self.investigation is not None else "",
            "status": data.get("status"),
            "event_character": data.get("event_character"),
            "source_type": data.get("source_type"),
            "source_id": data.get("source_id"),
            "source_label": data.get("source_label"),
            "started_at": data.get("started_at"),
            "lead_thp_worker_id": data.get("lead_thp_worker_id"),
            "lead_thp_worker_name": data.get("lead_thp_worker_name"),
            "conclusion": data.get("conclusion"),
            "event_datum": data.get("event_date"),
            "event_cas": data.get("event_time") or "",
            "oznameni": {key: data.get(key) for key in oznameni_keys},
            "zajisteni": _load_json(data.get("zajisteni_dukazu_json", "")),
            "svedci": _load_json(data.get("svedci_json", "")),
            "casova_osa": _load_json(data.get("casova_osa_json", "")),
            "zaver": _load_json(data.get("zaver_json", "")),
            "causes": causes if isinstance(causes, list) else [],
            "findings": findings,
        }

    def get_data(self) -> dict:
        worker = self.lead_thp_worker_selector.current_person()

        return {
            "title": self.title_edit.text().strip(),
            "event_character": self.event_character_combo.currentText(),
            "source_type": self._current_source_type(),
            "source_id": self._current_source_id(),
            "source_label": self._current_source_label(),
            "started_at": self.started_at_edit.get_date(),
            "event_date": self.event_date_edit.get_date(),
            "event_time": self.event_time_edit.value_for_save(),
            "status": self.status_combo.currentText(),
            "lead_thp_worker_id": self.lead_thp_worker_selector.current_person_id(),
            "lead_thp_worker_name": worker.display_name if worker is not None else self.lead_thp_worker_selector.currentText().strip(),
            "short_description": self.short_description_edit.toPlainText().strip(),
            "conclusion": self.zaver_widget.get_conclusion(),
            "ohledani_mista_json": self.ohledani_mista_widget.get_json(),
            "zajisteni_dukazu_json": self.zajisteni_dukazu_widget.get_json(),
            "svedci_json": self.svedci_widget.get_json(),
            "casova_osa_json": self.casova_osa_widget.get_json(),
            "dodrzovani_predpisu_json": self.dodrzovani_predpisu_widget.get_json(),
            "kontrola_souladu_json": self.kontrola_souladu_widget.get_json(),
            "zaver_json": self.zaver_widget.get_json(),
            "ishikawa_json": self.ishikawa_widget.get_json(),
            **self.oznameni_widget.get_data(),
        }
