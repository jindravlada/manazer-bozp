"""Čtecí zdroj povinností aktualizací.

Produkční seznam ho zařadí až po úspěšné migraci.
"""

from __future__ import annotations

import importlib
import json
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import func, select

from core.dashboard.attention_item import (
    ITEM_TYPE_ACCIDENT_DPN_RECORD_UPDATE,
    ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM,
    ITEM_TYPE_ACCIDENT_SIGNED_RECORD,
    ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION,
)
from core.dashboard.attention_service import (
    accident_record_obligation_attention_items,
    get_attention_items,
)
from moduly.kniha_urazu.modely.accident import Accident
from moduly.kniha_urazu.modely.accident_record_version import (
    STAV_PRESUNUTA,
    STAV_SPLNENA,
    AccidentRecordObligation,
    AccidentRecordVersion,
)
from moduly.kniha_urazu.sluzby.accident_dpn_care import (
    CARE_RETURN_DATE,
    CARE_RETURN_MODE,
    CARE_SEVERE_CONSEQUENCES,
    EXAM_REQUIRED_YES,
    RETURN_MODE_SAME,
)
from moduly.kniha_urazu.sluzby.accident_record_version_service import (
    accident_record_version_service,
    zaznamenat_zmenu,
    zrusit_aktualizaci,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL,
    OBLIGATION_AKTUALIZACE_OO,
    OBLIGATION_AKTUALIZACE_ZAMESTNANEC,
    OBLIGATION_AKTUALIZACE_ZP,
    OBLIGATION_OIP_OBU_ZASLANI,
    OBLIGATION_VYHOTOVENI_ZASLANI_ZAZNAMU,
)
from moduly.kniha_urazu.sluzby.accident_reporting_task_service import (
    OHLASENI_TASK_TITLE_PREFIX,
    ZAZNAM_TASK_TITLE_PREFIX,
    accident_reporting_task_service,
)
from moduly.kniha_urazu.sluzby.accident_service import accident_service
from moduly.kniha_urazu.sluzby.investigation_service import investigation_service
from moduly.ukoly.modely.task import Task

_DRUH = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
_STARA = {
    ITEM_TYPE_ACCIDENT_DPN_RECORD_UPDATE,
    ITEM_TYPE_ACCIDENT_SIGNED_RECORD,
    ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION,
}


class AccidentRecordObligationAttentionTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="accident-obligation-attention-"))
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
            return_value=True,
        )
        self._representative = patch(
            "moduly.kniha_urazu.sluzby.accident_record_version_service.employer_bozp_representative_active",
            return_value=True,
        )
        self._union_json = patch(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations.employer_union_organization_active",
            return_value=True,
        )
        self._representative_json = patch(
            "moduly.kniha_urazu.sluzby.accident_reporting_obligations.employer_bozp_representative_active",
            return_value=True,
        )
        self._union.start()
        self._representative.start()
        self._union_json.start()
        self._representative_json.start()

    def tearDown(self) -> None:
        self._representative_json.stop()
        self._union_json.stop()
        self._representative.stop()
        self._union.stop()
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def test_nesplnena_povinnost_ma_identitu_nazev_a_ulozenou_lhutu(self) -> None:
        accident = self._accident()
        verze = self._aktualizace(accident.id, date(2026, 6, 1))
        portal = self._povinnost(verze.id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)
        self.assertTrue(portal.lhuta)

        items = accident_record_obligation_attention_items()
        portal_items = [item for item in items if item.open_metadata["obligation_key"] == portal.klic]
        self.assertEqual(len(portal_items), 1)
        item = portal_items[0]
        self.assertEqual(
            item.identity_key,
            f"accident-record-obligation:{accident.id}:1:{portal.klic}",
        )
        self.assertEqual(
            item.title,
            "PÚ 3/2026 – Aktualizace č. 1 – Zaslat aktualizaci záznamu přes Portál SÚIP",
        )
        self.assertEqual(item.date.isoformat(), portal.lhuta)
        self.assertEqual(item.source_id, accident.id)
        podpisy = [
            item
            for item in items
            if item.open_metadata["obligation_key"] == "podepsany_aktualizovany_zaznam"
        ]
        self.assertEqual(podpisy, [])
        self.assertFalse(self._identity_v_produkci(item.identity_key))

    def test_splnena_nerelevantni_a_rodina_se_nezobrazi(self) -> None:
        accident = self._accident()
        verze = self._aktualizace(accident.id, date(2026, 6, 1))
        portal = self._povinnost(verze.id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)
        accident_record_version_service.zaznamenat_splneni(portal.id, datum=date(2026, 6, 2))
        podpis = self._povinnost(verze.id, "podepsany_aktualizovany_zaznam")
        accident_record_version_service.zaznamenat_splneni(podpis.id, datum=date(2026, 6, 4))
        zamestnanec = self._povinnost(verze.id, OBLIGATION_AKTUALIZACE_ZAMESTNANEC)
        self._vypnout_relevanci(zamestnanec.id)

        klice = {
            item.open_metadata["obligation_key"]
            for item in accident_record_obligation_attention_items()
            if item.source_id == accident.id
        }
        self.assertNotIn(OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL, klice)
        self.assertNotIn("podepsany_aktualizovany_zaznam", klice)
        self.assertNotIn(OBLIGATION_AKTUALIZACE_ZAMESTNANEC, klice)
        self.assertNotIn("aktualizace_rodina", klice)
        self.assertNotIn("zakonna_pojistovna_aktualizace_zou", klice)
        self.assertIn(OBLIGATION_AKTUALIZACE_ZP, klice)
        zp = next(
            item
            for item in accident_record_obligation_attention_items()
            if item.open_metadata["obligation_key"] == OBLIGATION_AKTUALIZACE_ZP
        )
        self.assertEqual(
            zp.title,
            "PÚ 3/2026 – Aktualizace č. 1 – Zaslat záznam zdravotní pojišťovně",
        )
        self.assertEqual(zp.date.isoformat(), self._povinnost(verze.id, OBLIGATION_AKTUALIZACE_ZP).lhuta)

    def test_spolecna_povinnost_vytvori_jedno_upozorneni(self) -> None:
        accident = self._accident()
        verze = self._aktualizace(accident.id, date(2026, 6, 1))
        portal = self._povinnost(verze.id, OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL)
        accident_record_version_service.zaznamenat_splneni(portal.id, datum=date(2026, 6, 2))
        podpis = self._povinnost(verze.id, "podepsany_aktualizovany_zaznam")
        accident_record_version_service.zaznamenat_splneni(podpis.id, datum=date(2026, 6, 4))

        oo = [
            item
            for item in accident_record_obligation_attention_items()
            if item.open_metadata["obligation_key"] == OBLIGATION_AKTUALIZACE_OO
        ]
        self.assertEqual(len(oo), 1)
        self.assertEqual(
            oo[0].identity_key,
            f"accident-record-obligation:{accident.id}:1:{OBLIGATION_AKTUALIZACE_OO}",
        )
        self.assertIn("odborové organizaci", oo[0].title)
        self.assertIn("zástupci zaměstnanců pro BOZP", oo[0].title)
        self.assertEqual(oo[0].date.isoformat(), self._povinnost(verze.id, OBLIGATION_AKTUALIZACE_OO).lhuta)

    def test_prevzeti_potlaci_stara_upozorneni_i_po_ukonceni_aktualizace(self) -> None:
        bez_evidence = self._accident(number="1/2026")
        self.assertIn(ITEM_TYPE_ACCIDENT_DPN_RECORD_UPDATE, self._stare(bez_evidence.id))

        zruseny = self._accident(number="2/2026")
        self.assertIn(ITEM_TYPE_ACCIDENT_DPN_RECORD_UPDATE, self._stare(zruseny.id))
        verze = self._aktualizace(zruseny.id, date(2026, 6, 1))
        self.assertNotIn(ITEM_TYPE_ACCIDENT_DPN_RECORD_UPDATE, self._stare(zruseny.id))
        zrusit_aktualizaci(verze.id, "Vráceno k původním údajům.")
        self.assertEqual(self._stare(zruseny.id), set())
        self.assertEqual(self._nove(zruseny.id), [])

        podepsany = self._accident(number="4/2026")
        self._json_portalu(podepsany.id)
        self.assertIn(ITEM_TYPE_ACCIDENT_SIGNED_RECORD, self._stare(podepsany.id))
        verze = self._aktualizace(podepsany.id, date(2026, 6, 1))
        self._stav(verze.id, STAV_SPLNENA)
        self.assertNotIn(ITEM_TYPE_ACCIDENT_SIGNED_RECORD, self._stare(podepsany.id))
        self.assertEqual(self._nove(podepsany.id), [])

        distribuce = self._accident(number="5/2026")
        self._json_distribuce(distribuce.id)
        self.assertIn(
            ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION,
            self._stare(distribuce.id),
        )
        verze = self._aktualizace(distribuce.id, date(2026, 6, 1))
        self._stav(
            verze.id,
            STAV_PRESUNUTA,
            cilovy_accident_id=bez_evidence.id,
            cilove_poradi=1,
        )
        self.assertNotIn(
            ITEM_TYPE_ACCIDENT_UPDATED_RECORD_DISTRIBUTION,
            self._stare(distribuce.id),
        )
        self.assertEqual(self._nove(distribuce.id), [])

    def test_prvotni_povinnosti_a_prohlidka_zustavaji(self) -> None:
        accident = self._accident()
        accident_reporting_task_service.sync_for_accident(accident.id)
        nazvy = self._nazvy_ukolu()
        self.assertTrue(any(text.startswith(OHLASENI_TASK_TITLE_PREFIX) for text in nazvy))
        self.assertTrue(any(text.startswith(ZAZNAM_TASK_TITLE_PREFIX) for text in nazvy))
        pocet = self._pocet_ukolu()

        accident_service.update_accident(
            accident.id,
            dpn_care_return={
                CARE_SEVERE_CONSEQUENCES: EXAM_REQUIRED_YES,
                CARE_RETURN_DATE: date(2026, 6, 20),
                CARE_RETURN_MODE: RETURN_MODE_SAME,
            },
        )
        self.assertTrue(self._prohlidka(accident.id))
        verze = self._aktualizace(accident.id, date(2026, 6, 1))
        zrusit_aktualizaci(verze.id, "Vráceno k původním údajům.")

        self.assertTrue(self._prohlidka(accident.id))
        self.assertEqual(self._pocet_ukolu(), pocet)
        accident_record_obligation_attention_items()
        self.assertEqual(self._pocet_ukolu(), pocet)
        self.assertFalse(
            any(
                (item.identity_key or "").startswith("accident-record-obligation:")
                for item in get_attention_items()
            )
        )

    def _accident(self, *, number: str = "3/2026") -> Accident:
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
        with self.session.transaction() as session:
            row = session.get(Accident, int(accident.id))
            row.number = number
        self._odeslat_prvotni_zaznam(accident.id)
        return accident_service.get_by_id(accident.id)

    def _odeslat_prvotni_zaznam(self, accident_id: int) -> None:
        saved = self._saved(accident_id)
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
            accident_id,
            json.dumps(saved, ensure_ascii=False),
        )

    def _json_portalu(self, accident_id: int) -> None:
        saved = self._saved(accident_id)
        rows = list(saved.get("admin_zaslani") or [])
        rows.append(
            {"key": OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL, "datum": "2026-04-16"}
        )
        saved["admin_zaslani"] = rows
        investigation_service.save_zajisteni_dukazu(
            accident_id,
            json.dumps(saved, ensure_ascii=False),
        )

    def _json_distribuce(self, accident_id: int) -> None:
        saved = self._saved(accident_id)
        rows = list(saved.get("admin_zaslani") or [])
        rows.append(
            {"key": OBLIGATION_AKTUALIZACE_OIP_OBU_PORTAL, "datum": "2026-04-16"}
        )
        saved["admin_zaslani"] = rows
        saved["dpn_record_update"] = {
            "signed_record_done": True,
            "signed_record_date": "2026-04-18",
        }
        investigation_service.save_zajisteni_dukazu(
            accident_id,
            json.dumps(saved, ensure_ascii=False),
        )

    def _saved(self, accident_id: int) -> dict:
        investigation = investigation_service.get_or_create(accident_id)
        raw = getattr(investigation, "zajisteni_dukazu_json", "") or ""
        if not str(raw).strip():
            return {}
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}

    def _aktualizace(self, accident_id: int, zjisteni: date):
        return zaznamenat_zmenu(
            accident_id,
            puvod="rucni",
            duvod="Doplnění údajů po ukončení pracovní neschopnosti.",
            klic_zmeny=f"rucni:{accident_id}:{zjisteni.isoformat()}",
            datum_zjisteni=zjisteni,
        ).verze

    def _povinnost(self, version_id: int, klic: str):
        for povinnost in accident_record_version_service.nacti_povinnosti(version_id):
            if povinnost.klic == klic:
                return povinnost
        self.fail(klic)

    def _vypnout_relevanci(self, obligation_id: int) -> None:
        with self.session.transaction() as session:
            row = session.get(AccidentRecordObligation, int(obligation_id))
            row.ovlivnuje_splneni = False

    def _stav(self, version_id: int, stav: str, **fields) -> None:
        with self.session.transaction() as session:
            row = session.get(AccidentRecordVersion, int(version_id))
            row.stav = stav
            for name, value in fields.items():
                setattr(row, name, value)

    def _stare(self, accident_id: int) -> set[str]:
        return {
            item.item_type
            for item in get_attention_items()
            if int(item.source_id) == int(accident_id) and item.item_type in _STARA
        }

    def _nove(self, accident_id: int) -> list:
        return [
            item
            for item in accident_record_obligation_attention_items()
            if item.source_id == int(accident_id)
        ]

    def _prohlidka(self, accident_id: int) -> bool:
        return any(
            item.item_type == ITEM_TYPE_ACCIDENT_EXTRAORDINARY_EXAM
            and int(item.source_id) == int(accident_id)
            for item in get_attention_items()
        )

    def _identity_v_produkci(self, identity: str) -> bool:
        return any(item.identity_key == identity for item in get_attention_items())

    def _nazvy_ukolu(self) -> list[str]:
        with self.session.transaction() as session:
            return list(session.scalars(select(Task.title)).all())

    def _pocet_ukolu(self) -> int:
        with self.session.transaction() as session:
            return int(session.scalar(select(func.count()).select_from(Task)) or 0)
