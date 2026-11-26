"""Aktualizace aplikace nesmí sloučit distribuční metodiku do uživatelských prověrek.

Chybějící soubor se smí jednou zkopírovat ze vzoru. Existující oblasti, otázky,
popisy, závažnosti a typy ověření zůstávají. Auditní katalog se touto cestou nemění.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.services.editable_catalog_service import editable_catalog_service
from moduly.audity.sluzby.audit_knowledge_service import audit_knowledge_service
from moduly.proverky.sluzby.proverky_knowledge_service import (
    ProverkyKnowledgeService,
    proverky_knowledge_service,
)

_USER_OBLASTI = {
    "verze": 1,
    "oblasti": [
        {
            "id": "bozp",
            "nazev": "Vlastní BOZP",
            "popis": "",
            "poradi": 10,
            "aktivni": True,
            "soubor_znalosti": "bozp_obecne.json",
        },
        {
            "id": "vlastni_oblast",
            "nazev": "Oblast jen u uživatele",
            "popis": "Nemá protějšek v distribučním vzoru.",
            "poradi": 15,
            "aktivni": True,
            "soubor_znalosti": "vlastni_oblast.json",
        },
    ],
}

_USER_KNOWLEDGE = {
    "verze": 1,
    "id": "bozp",
    "nazev": "Vlastní BOZP",
    "popis": "Uživatelský popis oblasti.",
    "sekce": [
        {
            "id": "organizace_bozp",
            "nazev": "Vlastní organizace",
            "popis": "",
            "poradi": 10,
            "aktivni": True,
            "sekce": [],
            "postup_kontroly": [],
            "kontrolni_body": [
                {
                    "id": "odpovednosti",
                    "nazev": "Uživatelský název otázky",
                    "popis": "Uživatelský popis otázky",
                    "poradi": 10,
                    "aktivni": True,
                    "zavaznost": "nizka",
                    "verification_type": "teren",
                },
                {
                    "id": "vlastni_otazka",
                    "nazev": "Otázka jen u uživatele",
                    "popis": "Nemá protějšek ve vzoru",
                    "poradi": 20,
                    "aktivni": True,
                    "zavaznost": "kriticka",
                    "verification_type": "dokumentace",
                },
                {
                    "id": "bez_vlastnosti",
                    "nazev": "Otázka bez závažnosti a typu",
                    "popis": "Prázdné vlastnosti se nemají doplnit ze vzoru.",
                    "poradi": 30,
                    "aktivni": True,
                },
            ],
            "typicke_zavady": [],
            "doporucene_postupy": [],
            "legislativa": [],
            "historie": [],
        }
    ],
}

_USER_CUSTOM_AREA = {
    "verze": 1,
    "id": "vlastni_oblast",
    "nazev": "Oblast jen u uživatele",
    "popis": "Vlastní oblast.",
    "sekce": [],
}


def _dump(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


class ProverkyMethodologySeedFreezeTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.ciselniky = Path(self._tmp.name) / "ciselniky"
        self.ciselniky.mkdir()
        self._patch = patch.object(
            ProverkyKnowledgeService,
            "ciselniky_dir",
            new=property(lambda _self, root=self.ciselniky: root),
        )
        self._patch.start()
        self.addCleanup(self._patch.stop)

    def test_existing_user_methodology_is_not_merged_from_seed(self) -> None:
        oblasti_path, knowledge_path, custom_area_path = self._write_user_catalog()
        before = {
            oblasti_path: oblasti_path.read_bytes(),
            knowledge_path: knowledge_path.read_bytes(),
            custom_area_path: custom_area_path.read_bytes(),
        }

        proverky_knowledge_service.ensure_catalogs()
        proverky_knowledge_service.ensure_catalogs()

        for path, payload in before.items():
            self.assertEqual(path.read_bytes(), payload)

        areas = proverky_knowledge_service.get_areas(include_inactive=True, ensure=False)
        self.assertEqual([area.id for area in areas], ["bozp", "vlastni_oblast"])

        section = proverky_knowledge_service.get_section("bozp", "organizace_bozp")
        self.assertIsNotNone(section)
        assert section is not None
        self.assertEqual(section.get("popis"), "")
        self.assertEqual(section.get("postup_kontroly"), [])

        by_id = {item["id"]: item for item in section["kontrolni_body"]}
        kept = by_id["odpovednosti"]
        self.assertEqual(kept["nazev"], "Uživatelský název otázky")
        self.assertEqual(kept["popis"], "Uživatelský popis otázky")
        self.assertEqual(kept["zavaznost"], "nizka")
        self.assertEqual(kept["verification_type"], "teren")
        self.assertEqual(by_id["vlastni_otazka"]["nazev"], "Otázka jen u uživatele")
        self.assertNotIn("zavaznost", by_id["bez_vlastnosti"])
        self.assertNotIn("verification_type", by_id["bez_vlastnosti"])
        self.assertNotIn("po", {area.id for area in areas})

    def test_missing_catalog_is_copied_once_and_then_left_unchanged(self) -> None:
        proverky_knowledge_service.ensure_catalogs()

        oblasti_path = self.ciselniky / "proverky" / "oblasti.json"
        knowledge_path = self.ciselniky / "proverky" / "bozp_obecne.json"
        self.assertTrue(oblasti_path.is_file())
        self.assertTrue(knowledge_path.is_file())
        self.assertNotIn("zavaznost_seed_sync", knowledge_path.read_text(encoding="utf-8"))
        self.assertNotIn(
            "verification_type_seed_sync",
            knowledge_path.read_text(encoding="utf-8"),
        )

        areas = proverky_knowledge_service.get_areas(ensure=False)
        self.assertIn("bozp", {area.id for area in areas})
        section = proverky_knowledge_service.get_section("bozp", "organizace_bozp")
        self.assertIsNotNone(section)
        assert section is not None
        question_ids = {item["id"] for item in section.get("kontrolni_body") or []}
        self.assertIn("odpovednosti", question_ids)

        before_oblasti = oblasti_path.read_bytes()
        before_knowledge = knowledge_path.read_bytes()
        proverky_knowledge_service.ensure_catalogs()
        self.assertEqual(oblasti_path.read_bytes(), before_oblasti)
        self.assertEqual(knowledge_path.read_bytes(), before_knowledge)

    def test_missing_knowledge_file_is_copied_without_rewriting_areas(self) -> None:
        oblasti_path, _knowledge_path, _custom_area_path = self._write_user_catalog()
        knowledge_path = self.ciselniky / "proverky" / "bozp_obecne.json"
        knowledge_path.unlink()
        before_areas = oblasti_path.read_bytes()

        proverky_knowledge_service.ensure_catalogs()

        self.assertEqual(oblasti_path.read_bytes(), before_areas)
        self.assertEqual(
            knowledge_path.read_bytes(),
            editable_catalog_service.bundled_path("proverky/bozp_obecne.json").read_bytes(),
        )

    def test_proverky_ensure_does_not_change_audit_catalog(self) -> None:
        audit_dir = self.ciselniky / "audity"
        audit_dir.mkdir()
        audit_path = audit_dir / "procesy.json"
        audit_path.write_text(
            '{"procesy":[{"id":"vlastni","nazev":"Neměnit audit"}]}\n',
            encoding="utf-8",
        )
        before = audit_path.read_bytes()
        self._write_user_catalog()

        proverky_knowledge_service.ensure_catalogs()

        self.assertEqual(audit_path.read_bytes(), before)

    def test_audit_seed_merge_still_adds_missing_sections(self) -> None:
        bundled_path = editable_catalog_service.bundled_path(
            "audity/urazy_mimo_udalosti.json"
        )
        seed_data = audit_knowledge_service._load_json(bundled_path)
        user_data = audit_knowledge_service._load_json(bundled_path)
        user_data["verze"] = 4
        user_data["sekce"] = [
            section
            for section in user_data.get("sekce") or []
            if section.get("id") == "evidence_hlaseni_urazu"
        ]

        self.assertTrue(
            audit_knowledge_service._merge_knowledge_from_seed(user_data, seed_data)
        )

        section_ids = {section.get("id") for section in user_data.get("sekce") or []}
        self.assertIn("evidence_hlaseni_urazu", section_ids)
        self.assertIn("vysetrovani_urazu", section_ids)
        self.assertGreater(len(user_data["sekce"]), 1)

    def _write_user_catalog(self) -> tuple[Path, Path, Path]:
        directory = self.ciselniky / "proverky"
        directory.mkdir(parents=True, exist_ok=True)
        oblasti_path = directory / "oblasti.json"
        knowledge_path = directory / "bozp_obecne.json"
        custom_area_path = directory / "vlastni_oblast.json"
        oblasti_path.write_text(_dump(_USER_OBLASTI), encoding="utf-8")
        knowledge_path.write_text(_dump(_USER_KNOWLEDGE), encoding="utf-8")
        custom_area_path.write_text(_dump(_USER_CUSTOM_AREA), encoding="utf-8")
        return oblasti_path, knowledge_path, custom_area_path


if __name__ == "__main__":
    unittest.main()
