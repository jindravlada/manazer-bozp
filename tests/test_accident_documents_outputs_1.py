"""Výpis a závěrečná zpráva: text zprávy, příloha výpisu a ochrana šablony."""

from __future__ import annotations

import importlib
import os
import re
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

_TMP = Path(tempfile.mkdtemp(prefix="accident-documents-1-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.backup.workspace_roots import BACKUP_WORKSPACE_ROOTS
    from core.services.attachment_service import attachment_service
    from core.services.storage_service import storage_service
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.sluzby.vypis_urazu_service import vypis_urazu_service
    from moduly.kniha_urazu.sluzby.zaverecna_zprava_service import zaverecna_zprava_service

_MEASURES = "OPATRENI-NEMI-BYT-VE-ZPRAVE"
_RELATION_DAY = date(2020, 3, 1)
_RELATION_TEXT = "01.03.2020"


def _plain(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        content = archive.read("content.xml").decode("utf-8")
    text = content.replace("<text:line-break/>", "\n")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _content_xml(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        return archive.read("content.xml").decode("utf-8")


def _write_minimal_odt(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<office:document-content><office:body><office:text>"
        f"<text:p>{body}</text:p>"
        "</office:text></office:body></office:document-content>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        archive.writestr("content.xml", content)


def _stamp_odt(path: Path, marker: str) -> None:
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        payload = {info.filename: archive.read(info.filename) for info in infos}
    xml = payload["content.xml"].decode("utf-8")
    payload["content.xml"] = xml.replace(
        "</office:text>",
        f"<text:p>{marker}</text:p></office:text>",
        1,
    ).encode("utf-8")
    temporary = path.with_suffix(".odt.tmp")
    with zipfile.ZipFile(temporary, "w") as archive:
        for info in infos:
            archive.writestr(info, payload[info.filename])
    temporary.replace(path)


class AccidentDocumentsOutputs1TestCase(unittest.TestCase):
    def _accident(self):
        return accident_service.create_accident(
            jmeno_prijmeni="Jana Malá",
            popis_urazoveho_deje="Pád z lávky.",
            accident_date=date(2026, 4, 2),
            den_vzniku_pravniho_vztahu=_RELATION_DAY,
            opatreni=_MEASURES,
        )

    def _reset_report_template(self) -> Path:
        user = storage_service.template_file("setreni", "ZaverecnaZprava.odt")
        marker = user.with_name(user.name + ".bundle_sha256")
        user.unlink(missing_ok=True)
        marker.unlink(missing_ok=True)
        return zaverecna_zprava_service.template_path()

    def _reset_vypis_template(self) -> Path:
        user = storage_service.template_file("exporty", "VypisPracovniUraz.odt")
        marker = user.with_name(user.name + ".bundle_sha256")
        user.unlink(missing_ok=True)
        marker.unlink(missing_ok=True)
        return vypis_urazu_service.prepare_template().path

    def test_final_report_renames_relationship_day_and_drops_removed_sections(self) -> None:
        self._reset_report_template()
        accident = self._accident()
        first = zaverecna_zprava_service.generate_for_accident(accident)
        first_bytes = first.read_bytes()
        text = _plain(first)
        content = _content_xml(first)

        self.assertIn("Den vzniku pracovněprávního vztahu", text)
        self.assertIn(_RELATION_TEXT, text)
        self.assertNotIn("Délka zaměstnání", text)
        self.assertNotIn("Přijatá nápravná opatření", text)
        self.assertNotIn("Vyhodnocení přijatých opatření", text)
        self.assertNotIn(_MEASURES, text)
        self.assertNotIn("Termín ohlášení pracovního úrazu", text)
        self.assertNotIn("Přílohy", text)
        self.assertNotIn("Fotodokumentace", text)
        self.assertIn("8. Závěr", text)
        self.assertIn("9. Závěrečnou zprávu zpracoval", text)
        self.assertIn('table:name="Tabulka1"', content)
        self.assertNotIn('table:name="Tabulka4"', content)

        second = zaverecna_zprava_service.generate_for_accident(accident)
        rows = attachment_service.get_for_entity("accident", accident.id)
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), first_bytes)
        self.assertEqual(len(rows), 2)
        self.assertTrue(first.is_file())
        self.assertTrue(second.is_file())

    def test_unmodified_report_template_is_refreshed_and_custom_is_kept(self) -> None:
        user = self._reset_report_template()
        bundled = user.read_bytes()
        _write_minimal_odt(user, "STARA-SABLONA")
        marker = user.with_name(user.name + ".bundle_sha256")
        marker.write_text(storage_service._file_sha256(user) + "\n", encoding="utf-8")

        refreshed = zaverecna_zprava_service.template_path()
        self.assertEqual(refreshed, user)
        self.assertEqual(user.read_bytes(), bundled)
        self.assertNotIn(b"STARA-SABLONA", user.read_bytes())

        _write_minimal_odt(user, "UZIVATELSKA-UPRAVA ${delka_zamestnani}")
        marker.write_text("uzivatelska-uprava\n", encoding="utf-8")
        kept = zaverecna_zprava_service.template_path()
        self.assertEqual(kept, user)
        self.assertIn("UZIVATELSKA-UPRAVA", _plain(user))

        accident = self._accident()
        generated = zaverecna_zprava_service.generate_for_accident(accident)
        text = _plain(generated)
        self.assertIn("UZIVATELSKA-UPRAVA", text)
        self.assertIn(_RELATION_TEXT, text)
        self.assertIn("UZIVATELSKA-UPRAVA", _plain(user))

    def test_extract_is_stored_as_attachment_and_previous_files_remain(self) -> None:
        self._reset_vypis_template()
        accident = self._accident()
        existing_exports = set((storage_service.exports_dir / "vypisy").glob("*.odt"))
        occupied = vypis_urazu_service._export_output_path(accident)
        occupied.write_bytes(b"predchozi-export")
        spared = vypis_urazu_service._export_output_path(accident)
        self.assertNotEqual(occupied, spared)
        self.assertEqual(occupied.read_bytes(), b"predchozi-export")

        with patch(
            "moduly.kniha_urazu.sluzby.vypis_urazu_service.open_export_file",
            return_value=True,
        ) as opened:
            first = vypis_urazu_service.open_for_accident(accident)
        self.assertEqual(opened.call_args.args[0], first)
        self.assertEqual(opened.call_args.kwargs["title"], "Výpis pracovního úrazu")
        first_bytes = first.read_bytes()
        self.assertTrue(first.is_relative_to(storage_service.attachments_dir))
        self.assertIn(accident.number, _plain(first))
        self.assertEqual(occupied.read_bytes(), b"predchozi-export")

        second = vypis_urazu_service.generate_for_accident(accident)
        rows = attachment_service.get_for_entity("accident", accident.id)
        real_exports = [
            path
            for path in (storage_service.exports_dir / "vypisy").glob("*.odt")
            if path not in existing_exports and path != occupied
        ]

        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), first_bytes)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(real_exports), 2)
        for row in rows:
            self.assertFalse(Path(row.stored_path).is_absolute())
            stored = attachment_service.resolve_path(row)
            self.assertTrue(stored.is_file())
            self.assertTrue(stored.is_relative_to(storage_service.attachments_dir))
        self.assertIn("prilohy", BACKUP_WORKSPACE_ROOTS)

    def test_custom_extract_template_is_kept_and_still_attached(self) -> None:
        user = self._reset_vypis_template()
        _stamp_odt(user, "VLASTNI-VYPIS")
        accident = self._accident()
        generated = vypis_urazu_service.generate_for_accident(
            accident,
            confirm_replace_custom=False,
        )
        self.assertEqual(vypis_urazu_service.last_template_resolution.action, "kept_custom")
        self.assertIn("VLASTNI-VYPIS", _plain(generated))
        self.assertIn("VLASTNI-VYPIS", _plain(user))
        rows = attachment_service.get_for_entity("accident", accident.id)
        self.assertEqual(len(rows), 1)
        self.assertEqual(attachment_service.resolve_path(rows[0]).resolve(), generated)
