"""Přílohy aktualizace záznamu. Rozhraní, migrace ani automatika se nezapínají."""

from __future__ import annotations

import importlib
import inspect
import json
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from core.models.attachment_staging import AttachmentStagingState
from core.services.attachment_service import attachment_service
from moduly.kniha_urazu.modely.accident import Accident
from moduly.kniha_urazu.modely.accident_record_version import STAV_ZRUSENA
from moduly.kniha_urazu.sluzby.accident_record_attachments import (
    ENTITY_AKTUALIZACE_ZAZNAMU,
    prilohy_aktualizace,
    presunout_prilohy_aktualizace,
    ulozit_frontu_priloh,
    vazba_priloh_aktualizace,
)
from moduly.kniha_urazu.sluzby.accident_record_version_service import (
    accident_record_version_service,
    zaznamenat_zmenu,
    zrusit_aktualizaci,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_OIP_OBU_ZASLANI,
    OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU,
)
from moduly.kniha_urazu.sluzby.accident_service import accident_service
from moduly.kniha_urazu.sluzby.investigation_service import investigation_service

_DRUH = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"


class AccidentRecordAttachmentTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-record-attachments-"))
        self._home_patch = patch.object(Path, "home", return_value=self.home)
        self._home_patch.start()
        import core.services.storage_service as storage_module
        import core.database.session as session_module

        importlib.reload(storage_module)
        storage_module.storage_service.ensure_structure()
        importlib.reload(session_module)
        session_module.dispose_database_engine()
        session_module.reconfigure_database_engine(force=True)
        self.session = session_module
        from core.database.database_initializer import initialize_database

        initialize_database()
        self._union = patch(
            "moduly.kniha_urazu.sluzby.accident_record_version_service.employer_union_organization_active",
            return_value=False,
        )
        self._representative = patch(
            "moduly.kniha_urazu.sluzby.accident_record_version_service.employer_bozp_representative_active",
            return_value=False,
        )
        self._union.start()
        self._representative.start()

    def tearDown(self) -> None:
        self._representative.stop()
        self._union.stop()
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_priloha_patri_jen_sve_aktualizaci(self) -> None:
        accident = self._accident()
        prvni = self._aktualizace(accident.id, "prvni")
        self._uloz(prvni.id, "prvni.txt")
        zrusit_aktualizaci(prvni.id, "Vráceno k původním údajům.")
        druha = self._aktualizace(accident.id, "druha")
        self._uloz(druha.id, "druha.txt")
        uraz = self._soubor("uraz.txt")
        attachment_service.add_file("accident", int(accident.id), str(uraz))

        self.assertEqual(
            [row.filename for row in prilohy_aktualizace(prvni.id)],
            ["prvni.txt"],
        )
        self.assertEqual(
            [row.filename for row in prilohy_aktualizace(druha.id)],
            ["druha.txt"],
        )
        self.assertEqual(
            [row.filename for row in attachment_service.get_for_entity("accident", accident.id)],
            ["uraz.txt"],
        )
        self.assertEqual(vazba_priloh_aktualizace(prvni.id)[0], ENTITY_AKTUALIZACE_ZAZNAMU)
        self.assertNotEqual(
            [row.entity_type for row in prilohy_aktualizace(prvni.id)],
            ["accident"],
        )

    def test_priloha_nemeni_splneni_a_zruseni_ji_ponecha(self) -> None:
        accident = self._accident()
        verze = self._aktualizace(accident.id, "doklad")
        pred = self._otisk(verze.id)
        self._uloz(verze.id, "doklad.txt")
        self.assertEqual(self._otisk(verze.id), pred)
        self.assertEqual(
            accident_record_version_service.nacti_verze(accident.id)[-1].stav,
            "neodeslana",
        )
        zrusit_aktualizaci(verze.id, "Zrušeno po uložení přílohy.")
        self.assertEqual(
            [row.filename for row in prilohy_aktualizace(verze.id)],
            ["doklad.txt"],
        )
        ulozena = next(
            row
            for row in accident_record_version_service.nacti_verze(accident.id)
            if row.id == verze.id
        )
        self.assertEqual(ulozena.stav, STAV_ZRUSENA)

    def test_presun_pripravi_vazbu_a_nesahne_na_prilohy_urazu(self) -> None:
        accident = self._accident()
        zdroj = self._aktualizace(accident.id, "zdroj")
        self._uloz(zdroj.id, "presun.txt")
        zrusit_aktualizaci(zdroj.id, "Uvolnění pořadí.")
        cil = self._aktualizace(accident.id, "cil")
        uraz = self._soubor("zustava.txt")
        attachment_service.add_file("accident", int(accident.id), str(uraz))

        self.assertEqual(presunout_prilohy_aktualizace(zdroj.id, cil.id), 1)
        self.assertEqual(prilohy_aktualizace(zdroj.id), [])
        self.assertEqual([row.filename for row in prilohy_aktualizace(cil.id)], ["presun.txt"])
        self.assertEqual(
            [row.filename for row in attachment_service.get_for_entity("accident", accident.id)],
            ["zustava.txt"],
        )
        import moduly.kniha_urazu.sluzby.accident_record_version_service as verze
        import moduly.kniha_urazu.sluzby.accident_service as sluzba

        self.assertNotIn("presunout_prilohy_aktualizace", inspect.getsource(verze))
        self.assertNotIn("accident_record_attachments", inspect.getsource(sluzba))

    def _accident(self) -> Accident:
        accident = accident_service.create_accident(
            jmeno_prijmeni="Jan Novák",
            pohlavi="Muž",
            datum_narozeni=date(1990, 1, 1),
            druh_urazu=_DRUH,
            accident_date=date(2026, 3, 1),
            accident_time="10:00",
            popis_urazoveho_deje="Pád",
            dpn_od=date(2026, 3, 2),
            dpn_do=date(2026, 4, 20),
            vrchni_dozor="OIP",
        )
        saved = {"admin_zaslani": []}
        investigation = investigation_service.get_or_create(accident.id)
        raw = getattr(investigation, "zajisteni_dukazu_json", "") or ""
        if str(raw).strip():
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                saved = loaded
        rows = list(saved.get("admin_zaslani") or [])
        found = False
        for row in rows:
            if row.get("key") in (
                OBLIGATION_OIP_OBU_ZASLANI,
                OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU,
            ):
                row["datum"] = "2026-03-10"
                found = True
        if not found:
            rows.append(
                {"key": OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU, "datum": "2026-03-10"}
            )
        saved["admin_zaslani"] = rows
        investigation_service.save_zajisteni_dukazu(
            accident.id,
            json.dumps(saved, ensure_ascii=False),
        )
        return accident_service.get_by_id(accident.id)

    def _aktualizace(self, accident_id: int, klic: str):
        return zaznamenat_zmenu(
            accident_id,
            puvod="rucni",
            duvod=f"Doplnění {klic}.",
            klic_zmeny=f"rucni:{klic}",
            datum_zjisteni=date(2026, 6, 1),
        ).verze

    def _soubor(self, nazev: str) -> Path:
        cesta = self.home / nazev
        cesta.write_text(nazev, encoding="utf-8")
        return cesta

    def _uloz(self, verze_id: int, nazev: str) -> None:
        fronta = AttachmentStagingState()
        fronta.add_pending_path(self._soubor(nazev))
        ulozit_frontu_priloh(verze_id, fronta)
        self.assertFalse(fronta.has_changes())

    def _otisk(self, version_id: int) -> list[tuple]:
        return [
            (row.klic, row.ovlivnuje_splneni, row.splneno, row.lhuta, row.datum)
            for row in accident_record_version_service.nacti_povinnosti(version_id)
        ]
