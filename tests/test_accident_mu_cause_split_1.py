"""Úrazová závěrečná zpráva nepřebírá nepotvrzené hypotézy z vyšetřování MU jako příčiny."""

from __future__ import annotations

import importlib
import json
import os
import re
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

_TMP = Path(tempfile.mkdtemp(prefix="accident-mu-cause-1-"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from core.services.attachment_service import attachment_service
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.sluzby.zaverecna_zprava_service import zaverecna_zprava_service
    from moduly.vysetrovani_mu.constants import (
        ISHIKAWA_LEVEL_BEZPROSTREDNI,
        ISHIKAWA_LEVEL_SYSTEMOVA,
        ISHIKAWA_LEVEL_ZAKLADNI,
        ISHIKAWA_STATUS_HYPOTEZA,
        ISHIKAWA_STATUS_POTVRZENO,
        ISHIKAWA_STATUS_VYVRACENO,
        MU_STATUS_PROBIHA,
        SOURCE_TYPE_ACCIDENT,
    )
    from moduly.vysetrovani_mu.sluzby.mu_investigation_service import (
        mu_investigation_service,
    )

_CAUSES = {
    "causes": [
        {
            "description": "Uvolněný kryt",
            "category": "Stroj",
            "status": ISHIKAWA_STATUS_POTVRZENO,
            "cause_level": ISHIKAWA_LEVEL_BEZPROSTREDNI,
        },
        {
            "description": "Chybějící kontrola",
            "status": ISHIKAWA_STATUS_POTVRZENO,
            "cause_level": ISHIKAWA_LEVEL_ZAKLADNI,
        },
        {
            "description": "Chybí postup údržby",
            "status": ISHIKAWA_STATUS_POTVRZENO,
            "cause_level": ISHIKAWA_LEVEL_SYSTEMOVA,
        },
        {
            "description": "Potvrzená příčina bez úrovně",
            "status": ISHIKAWA_STATUS_POTVRZENO,
            "cause_level": "neurceno",
        },
        {
            "description": "Možný únik oleje",
            "status": ISHIKAWA_STATUS_HYPOTEZA,
            "cause_level": ISHIKAWA_LEVEL_BEZPROSTREDNI,
        },
        {
            "description": "Neznámý podnět",
            "status": "neznamy",
            "cause_level": ISHIKAWA_LEVEL_ZAKLADNI,
        },
        {
            "description": "Únava obsluhy",
            "status": ISHIKAWA_STATUS_VYVRACENO,
            "cause_level": ISHIKAWA_LEVEL_BEZPROSTREDNI,
        },
    ]
}


def _write_template() -> None:
    target = storage_module.storage_service.templates_dir / "setreni" / "ZaverecnaZprava.odt"
    target.parent.mkdir(parents=True, exist_ok=True)
    content = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content>
 <office:body><office:text>
  <text:p>Bezprostřední příčiny ${bezprostredni_pricina}</text:p>
  <text:p>Základní příčiny ${zakladni_pricina}</text:p>
  <text:p>Organizační příčiny ${organizacni_pricina}</text:p>
  <text:p>Další zjištění ${dalsi_zjisteni}</text:p>
  <text:p>Závěr ${zaver}</text:p>
 </office:text></office:body>
</office:document-content>
"""
    with zipfile.ZipFile(target, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        archive.writestr("content.xml", content)


def _visible(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        content = archive.read("content.xml").decode("utf-8")
    text = content.replace("<text:line-break/>", "\n")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _between(text: str, start: str, end: str) -> str:
    begin = text.index(start) + len(start)
    finish = text.index(end, begin)
    return text[begin:finish]


class AccidentMuCauseSplit1TestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _write_template()

    def _accident(self, **data):
        payload = {
            "jmeno_prijmeni": "Jana Malá",
            "popis_urazoveho_deje": "Původní popis úrazu",
            "pricina_urazu": "",
            "accident_date": date(2026, 11, 2),
        }
        payload.update(data)
        return accident_service.create_accident(**payload)

    def _link(self, accident, **kwargs):
        payload = {
            "title": "Navázané šetření",
            "source_type": SOURCE_TYPE_ACCIDENT,
            "source_id": accident.id,
            "source_label": "Úraz",
            "status": MU_STATUS_PROBIHA,
            "started_at": date(2026, 11, 3),
            "ishikawa_json": json.dumps(_CAUSES, ensure_ascii=False),
            "conclusion": "Uložený závěr šetření.",
        }
        payload.update(kwargs)
        return mu_investigation_service.create_investigation(**payload)

    def test_linked_investigation_keeps_hypotheses_out_of_causes(self) -> None:
        accident = self._accident()
        investigation_service.save_zajisteni_dukazu(
            accident.id,
            json.dumps({"analyza_bezprostredni_pricina": "Původní text analýzy z administrace"}),
        )
        investigation = self._link(accident)
        before_accident = accident_service.get_by_id(accident.id)
        before_mu = mu_investigation_service.get_by_id(investigation.id)

        first = zaverecna_zprava_service.generate_for_accident(before_accident)
        first_bytes = first.read_bytes()
        text = _visible(first)
        immediate = _between(text, "Bezprostřední příčiny", "Základní příčiny")
        basic = _between(text, "Základní příčiny", "Organizační příčiny")
        system = _between(text, "Organizační příčiny", "Další zjištění")
        aside = text.split("Další zjištění", 1)[1]
        hypotheses = _between(aside, "Dosud nepotvrzené hypotézy", "Prověřené a vyvrácené hypotézy")
        refuted = aside.split("Prověřené a vyvrácené hypotézy", 1)[1]

        self.assertIn("Uvolněný kryt (Stroj)", immediate)
        self.assertIn("Chybějící kontrola", basic)
        self.assertIn("Chybí postup údržby", system)
        for rejected in ("Možný únik oleje", "Neznámý podnět", "Únava obsluhy", "Potvrzená příčina bez úrovně"):
            self.assertNotIn(rejected, immediate)
            self.assertNotIn(rejected, basic)
            self.assertNotIn(rejected, system)
        self.assertNotIn("Původní text analýzy z administrace", text)
        self.assertIn("Potvrzená příčina bez úrovně", _between(aside, "Potvrzené příčiny", "Dosud nepotvrzené hypotézy"))
        self.assertIn("Možný únik oleje", hypotheses)
        self.assertIn("Neznámý podnět", hypotheses)
        self.assertNotIn("Uvolněný kryt", hypotheses)
        self.assertIn("Únava obsluhy", refuted)
        self.assertIn("Uložený závěr šetření.", text)

        second = zaverecna_zprava_service.generate_for_accident(before_accident)
        after_accident = accident_service.get_by_id(accident.id)
        after_mu = mu_investigation_service.get_by_id(investigation.id)
        attachments = attachment_service.get_for_entity("accident", accident.id)

        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), first_bytes)
        self.assertEqual(len(attachments), 2)
        self.assertEqual(after_accident.popis_urazoveho_deje, before_accident.popis_urazoveho_deje)
        self.assertEqual(after_accident.closed, before_accident.closed)
        self.assertEqual(after_mu.ishikawa_json, before_mu.ishikawa_json)
        self.assertEqual(after_mu.conclusion, before_mu.conclusion)
        self.assertEqual(after_mu.status, before_mu.status)

    def test_manual_cause_summary_stays_and_hypothesis_does_not_replace_it(self) -> None:
        accident = self._accident()
        self._link(
            accident,
            zaver_json=json.dumps({"vysledek_hlavni_priciny": "Ruční souhrn příčin."}),
        )
        text = _visible(zaverecna_zprava_service.generate_for_accident(accident))
        basic = _between(text, "Základní příčiny", "Organizační příčiny")
        self.assertIn("Ruční souhrn příčin.", basic)
        self.assertNotIn("Chybějící kontrola", basic)
        self.assertNotIn("Možný únik oleje", basic)
        self.assertIn("Možný únik oleje", text.split("Dosud nepotvrzené hypotézy", 1)[1])

    def test_without_linked_investigation_keeps_stored_analysis(self) -> None:
        accident = self._accident(pricina_urazu="Příčina z karty úrazu")
        investigation_service.save_zajisteni_dukazu(
            accident.id,
            json.dumps({
                "analyza_bezprostredni_pricina": "Ručně zapsaná bezprostřední příčina",
                "analyza_korenova_pricina": "Ručně zapsaná základní příčina",
                "analyza_prvotni_pricina": "Prvotní text zůstává",
            }),
        )
        before = investigation_service.get_or_create(accident.id).zajisteni_dukazu_json
        text = _visible(zaverecna_zprava_service.generate_for_accident(accident))
        self.assertIn("Ručně zapsaná bezprostřední příčina", _between(text, "Bezprostřední příčiny", "Základní příčiny"))
        self.assertIn("Ručně zapsaná základní příčina", _between(text, "Základní příčiny", "Organizační příčiny"))
        self.assertIn("Prvotní text zůstává", text)
        self.assertNotIn("Dosud nepotvrzené hypotézy", text)
        self.assertNotIn("Prověřené a vyvrácené hypotézy", text)
        self.assertNotIn("Příčina z karty úrazu", text)
        self.assertEqual(investigation_service.get_or_create(accident.id).zajisteni_dukazu_json, before)
