"""Náhled hromadného importu otázek prověrek."""

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QTextEdit,
    QVBoxLayout,
)

from moduly.proverky.sluzby.proverky_question_import_service import QuestionImportPreview


class ProverkyQuestionImportDialog(QDialog):
    """Ukáže počty, duplicity a chybějící oblasti před zápisem do katalogu."""

    def __init__(self, preview: QuestionImportPreview, parent=None):
        super().__init__(parent)
        self.preview = preview
        self.setWindowTitle("Import otázek")
        self.setMinimumSize(560, 420)
        layout = QVBoxLayout(self)

        hint = QLabel(
            "Soubor CSV (čárka nebo středník) nebo JSON. "
            "Sloupce: oblast, podoblast, název, popis, závažnost, typ ověření "
            "a požadovaný objektivní důkaz. Existující otázky se nepřepisují."
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)

        summary = QTextEdit()
        summary.setReadOnly(True)
        summary.setPlainText(_preview_text(preview))
        layout.addWidget(summary, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        if preview.can_import:
            confirm = buttons.addButton(
                _confirm_label(preview),
                QDialogButtonBox.ButtonRole.AcceptRole,
            )
            confirm.clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


def _confirm_label(preview: QuestionImportPreview) -> str:
    if preview.areas_to_create or preview.sections_to_create:
        return "Vytvořit chybějící a importovat"
    return "Importovat"


def _preview_text(preview: QuestionImportPreview) -> str:
    lines = [
        f"Nové otázky: {preview.new_count}",
        f"Duplicity, které se nepřepíšou: {preview.duplicate_count}",
        f"Chyby: {preview.error_count}",
    ]
    if preview.areas_to_create:
        lines.append("")
        lines.append("Vytvoří se oblasti:")
        lines.extend(f"• {name}" for name in preview.areas_to_create)
    if preview.sections_to_create:
        lines.append("")
        lines.append("Vytvoří se podoblasti:")
        lines.extend(f"• {area} / {section}" for area, section in preview.sections_to_create)
    duplicates = [row for row in preview.rows if row.action == "duplicate"]
    if duplicates:
        lines.append("")
        lines.append("Duplicity:")
        for row in duplicates[:30]:
            lines.append(f"• řádek {row.line}: {row.oblast} / {row.podoblast} / {row.nazev}")
        if len(duplicates) > 30:
            lines.append(f"• a dalších {len(duplicates) - 30}")
    errors = list(preview.file_errors)
    errors.extend(
        f"řádek {row.line}: {row.message}"
        for row in preview.rows
        if row.action == "error"
    )
    if errors:
        lines.append("")
        lines.append("Import je zastavený:")
        lines.extend(f"• {error}" for error in errors[:30])
    return "\n".join(lines)
