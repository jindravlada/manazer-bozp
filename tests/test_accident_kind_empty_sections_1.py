"""Druh bez pracovní neschopnosti a prázdné oddíly administrace."""

from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QPushButton

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-kind-empty-sections-1-"))

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import (
        _mark_data_migration_applied,
        initialize_database,
    )

    initialize_database()

    from moduly.kniha_urazu.sluzby.accident_dpn_nemocenske_evidence import (
        MIGRACE_NEMOCENSKEHO,
    )
    from moduly.kniha_urazu.sluzby.accident_record_version_migration import (
        MIGRACE_VERZI_ZAZNAMU,
    )

    _mark_data_migration_applied(MIGRACE_NEMOCENSKEHO)
    _mark_data_migration_applied(MIGRACE_VERZI_ZAZNAMU)

    from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
        OBLIGATION_OIP_OBU_OHLASENI,
        OBLIGATION_OIP_OBU_ZASLANI,
        OBLIGATION_RODINA_PREDANI,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog


KIND_BEZ = "Bez pracovní neschopnosti"
_SPLNENO = {
    "predano": True,
    "datum": "2026-03-04",
    "cas": "09:10",
    "zpusob": "Portál SÚIP",
    "upresneni": "podání 4590",
}


class EmptySectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def _zaloz(self):
        with patch.multiple(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations",
            employer_union_organization_active=lambda: False,
            employer_bozp_representative_active=lambda: False,
        ):
            return accident_service.create_accident(
                jmeno_prijmeni="Jan Novák",
                pohlavi="Muž",
                datum_narozeni=date(1990, 1, 1),
                accident_date=date(2026, 3, 2),
                druh_urazu="smrtelný",
                opatreni="Kontrola",
                zranena_cast_tela="Hlava",
            )

    def _uloz(self, accident_id: int, *, splneno: bool) -> None:
        ohlaseni = []
        zaslani = []
        if splneno:
            ohlaseni.append({"key": OBLIGATION_OIP_OBU_OHLASENI, **_SPLNENO})
            zaslani.append({"key": OBLIGATION_OIP_OBU_ZASLANI, **_SPLNENO})
            zaslani.append(
                {"key": OBLIGATION_RODINA_PREDANI, **_SPLNENO, "zpusob": "Osobně"}
            )
        investigation_service.save_zajisteni_dukazu(
            accident_id,
            json.dumps(
                {"admin_ohlaseni": ohlaseni, "admin_zaslani": zaslani},
                ensure_ascii=False,
            ),
        )

    def _json(self, accident_id: int) -> str:
        investigation = investigation_service.get_or_create(accident_id)
        return investigation.zajisteni_dukazu_json or ""

    def _dialog(self, accident):
        with patch.multiple(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations",
            employer_union_organization_active=lambda: False,
            employer_bozp_representative_active=lambda: False,
        ):
            dialog = SetreniDialog(accident=accident)
        dialog.show()
        dialog.resize(1100, 720)
        self._app.processEvents()
        self._app.processEvents()
        return dialog

    def _prepnout_druh(self, accident_id: int) -> None:
        accident_service.update_accident(accident_id, druh_urazu=KIND_BEZ)

    def test_prazdny_zaznam_a_cssz_se_nezobrazuji(self) -> None:
        accident = self._zaloz()
        self._uloz(accident.id, splneno=False)
        pred = self._json(accident.id)
        self._prepnout_druh(accident.id)
        self.assertEqual(self._json(accident.id), pred)
        dialog = self._dialog(accident_service.get_by_id(accident.id))
        self.addCleanup(dialog.close)
        oznaceni = [blok.oznaceni() for blok in dialog.nahled_bloky]
        self.assertNotIn("Prvotní záznam", oznaceni)
        cssz = next(blok for blok in dialog.nahled_bloky if blok.oznaceni().startswith("ČSSZ"))
        self.assertTrue(cssz.nerelevantni_prazdny)
        self.assertFalse(cssz.isVisible())
        self.assertEqual(dialog.sekce_nemocenskeho.bloky(), ())
        self.assertNotEqual(cssz.odznak.text(), "Nevyřízeno")
        self.assertEqual(self._json(accident.id), pred)
        tlacitko = dialog.findChild(QPushButton, "ToggleFulfilledObligations")
        tlacitko.click()
        tlacitko.click()
        self.assertFalse(cssz.isVisible())
        self.assertNotIn("Prvotní záznam", [blok.oznaceni() for blok in dialog.nahled_bloky])

    def test_historie_zustava_a_odeslany_zaznam_ma_aktualizaci(self) -> None:
        accident = self._zaloz()
        self._uloz(accident.id, splneno=True)
        pred = self._json(accident.id)
        self._prepnout_druh(accident.id)
        nacteny = accident_service.get_by_id(accident.id)
        dialog = self._dialog(nacteny)
        self.addCleanup(dialog.close)
        prvotni = next(blok for blok in dialog.nahled_bloky if blok.oznaceni() == "Prvotní záznam")
        self.assertNotIn("0/0", prvotni.text_zahlavi())
        self.assertNotEqual(prvotni.odznak.text(), "Neodesláno")
        self.assertTrue(prvotni.obsah.findChildren(type(prvotni)) or prvotni.obsah.layout().count())
        self.assertGreater(prvotni.obsah.layout().count(), 0)
        self.assertTrue(
            any(blok.oznaceni().startswith("Aktualizace č.") for blok in dialog.nahled_bloky)
        )
        cssz = next(blok for blok in dialog.nahled_bloky if blok.oznaceni().startswith("ČSSZ"))
        self.assertFalse(cssz.isVisible())
        tlacitko = dialog.findChild(QPushButton, "ToggleFulfilledObligations")
        tlacitko.click()
        self.assertFalse(cssz.isVisible())
        self.assertEqual(self._json(accident.id), pred)
        self.assertIn(OBLIGATION_OIP_OBU_ZASLANI, pred)
        self.assertIn(OBLIGATION_RODINA_PREDANI, pred)


if __name__ == "__main__":
    unittest.main()
