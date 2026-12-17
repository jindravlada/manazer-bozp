"""Přílohy aktualizace. Zápis do evidence odkládá až uložení dialogu."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox

from core.export.open_export import open_local_file
from core.services.attachment_service import attachment_service
from core.widgets.attachment_widget import AttachmentWidget
from moduly.kniha_urazu.sluzby.accident_record_attachments import (
    ENTITY_AKTUALIZACE_ZAZNAMU,
    prilohy_aktualizace,
)
from core.models.attachment_staging import AttachmentStagingState


class AktualizacePrilohyWidget(AttachmentWidget):
    """Stejná komponenta příloh, zápis čeká na uložení rodičovského dialogu."""

    def __init__(
        self,
        fronta: AttachmentStagingState,
        *,
        verze_id: int | None = None,
        jen_cteni: bool = False,
        on_changed: Callable[[], None] | None = None,
        parent=None,
    ):
        self._fronta = fronta
        self._jen_cteni = bool(jen_cteni)
        self._on_changed = on_changed
        self._radky: list[tuple[str, object]] = []
        ident = int(verze_id) if verze_id else None
        super().__init__(
            ENTITY_AKTUALIZACE_ZAZNAMU if ident else "",
            ident,
            parent,
        )
        self.setObjectName("RecordUpdateAttachments")

    def reload(self):
        self.list.clear()
        self._radky = []
        if self.entity_id:
            ulozene = prilohy_aktualizace(int(self.entity_id))
            viditelne = set(
                self._fronta.visible_existing_ids([int(row.id) for row in ulozene])
            )
            for row in ulozene:
                if int(row.id) not in viditelne:
                    continue
                nazev = row.filename or Path(row.stored_path).name
                self.list.addItem(nazev)
                self._radky.append(("ulozena", row))
        for cesta in self._fronta.pending_add_paths:
            self.list.addItem(Path(cesta).name)
            self._radky.append(("nova", cesta))
        self.btn_add.setEnabled(not self._jen_cteni)
        self.btn_open.setEnabled(bool(self._radky))
        self.btn_remove.setEnabled(not self._jen_cteni and bool(self._radky))

    def add_attachment(self):
        if self._jen_cteni:
            return
        soubory, _ = QFileDialog.getOpenFileNames(
            self,
            "Vyberte přílohy",
            "",
            "Všechny soubory (*.*)",
        )
        zmena = False
        for soubor in soubory:
            if self._fronta.add_pending_path(soubor):
                zmena = True
        if not zmena:
            return
        self.reload()
        self._oznamit()

    def remove_selected(self):
        if self._jen_cteni:
            return
        polozka = self._vybrana()
        if polozka is None:
            return
        odpoved = QMessageBox.question(
            self,
            "Odebrat přílohu",
            "Opravdu odebrat vybranou přílohu ze záznamu?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if odpoved != QMessageBox.Yes:
            return
        druh, obsah = polozka
        if druh == "ulozena":
            self._fronta.mark_for_removal(int(obsah.id))
        else:
            self._fronta.remove_pending_path(str(obsah))
        self.reload()
        self._oznamit()

    def open_selected(self):
        polozka = self._vybrana()
        if polozka is None:
            return
        druh, obsah = polozka
        if druh == "nova":
            cesta = Path(str(obsah))
        else:
            try:
                cesta = attachment_service.resolve_path(obsah)
            except ValueError:
                QMessageBox.warning(self, "Přílohy", "Soubor nebyl nalezen.")
                return
        if not cesta.exists():
            QMessageBox.warning(self, "Přílohy", "Soubor nebyl nalezen.")
            return
        open_local_file(cesta, parent=self, title="Přílohy")

    def _vybrana(self):
        radek = self.list.currentRow()
        if radek < 0 or radek >= len(self._radky):
            return None
        return self._radky[radek]

    def _oznamit(self) -> None:
        if self._on_changed is not None:
            self._on_changed()
