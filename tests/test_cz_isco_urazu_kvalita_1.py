"""CZ-ISCO úrazu a formulace nezjištěných následků.

Pracuje jen v dočasném domovském adresáři. Provozní databázi neotevírá.
"""

from __future__ import annotations

import importlib
import os
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox

from core.backup import inspect_backup_integrity
from core.database.upgrade_guard import (
    RELEASE_440_TRANSITION_ID,
    prepare_database_for_startup,
)
from core.version import APP_VERSION
from moduly.kniha_urazu.sluzby.cz_isco_urazu import (
    DUVOD_ROZPOR_CZ_ISCO,
    doplnit_prazdne_cz_isco_z_druhu_prace,
    potrebuje_doplnit_cz_isco_urazu,
)
from moduly.statistiky.jadro.druhy import DRUH_S_DPN_DELSI_NEZ_3, DRUH_SMRTELNY
from moduly.statistiky.jadro.export_model import (
    PREHLED_ANALYZY,
    PREHLED_KVALITA,
    ROZSAH_VSECHNA,
    MistniVolbyExportu,
    VyberPrehleduExportu,
    texty_snimku,
)
from moduly.statistiky.jadro.kvalita_dat import (
    OBLAST_NEJEDNOZNACNE,
    OBLAST_NEMOCI,
    OBLAST_URAZY,
    STAV_NEUPLNY,
    STAV_ROZPORNY,
)
from moduly.statistiky.jadro.modely import SledovaneObdobi
from moduly.statistiky.jadro.nasledky_urazu import (
    DUVOD_NEZJISTENE_UMRTI_URAZU,
    DUVOD_NEZJISTENE_ZSU_URAZU,
    DUVOD_ROZPOR_UMRTI_SMRTELNY,
    DUVOD_ZAZNAM_UMRTI_URAZU_NEZJISTENO,
    DUVOD_ZAZNAM_ZSU_NEZJISTENO,
    NasledkyPracovnihoUrazu,
    spocitat_nasledky_urazu,
)
from moduly.statistiky.jadro.nemoci import (
    DUVOD_NEZJISTENE_UMRTI,
    DUVOD_NEZJISTENE_ZSU,
    DUVOD_ZAZNAM_UMRTI_NEMOCI_NEZJISTENO,
    DUVOD_ZAZNAM_ZSU_NEMOCI_NEZJISTENO,
    STAV_NE,
    STAV_NEZJISTENO,
)
from moduly.statistiky.jadro.profil import STANDARDNI_STATISTIKA
from moduly.statistiky.sluzby.analyzy_urazovosti import (
    CLENENI_POHLAVI,
    CLENENI_PROFESE,
    NEZJISTENO,
    UKAZATEL_CELKEM,
    ZOBRAZENI_KOMBINACE,
    ZOBRAZENI_SLOUPCE,
    sestavit_analyzu_urazovosti,
)
from moduly.statistiky.sluzby.kvalita_dat import sestavit_prehled_kvality_dat
from moduly.statistiky.sluzby.nemoci_souvisejici import nacti_nemoci, spocitat_evidenci
from moduly.statistiky.sluzby.spolecne_vyhodnoceni import REZIM_SPOLECNA

CZ_ISCO_KOD = "818"
CZ_ISCO_NAZEV = "Ostatní obsluha stacionárních strojů a zařízení"
CZ_ISCO_DISPLAY = f"{CZ_ISCO_KOD} – {CZ_ISCO_NAZEV}"
CZ_ISCO_JINY_KOD = "7223"
CZ_ISCO_JINY_NAZEV = "Seřizovači a obsluha obráběcích strojů (kromě dřevoobráběcích)"
CZ_ISCO_JINY_DISPLAY = f"{CZ_ISCO_JINY_KOD} – {CZ_ISCO_JINY_NAZEV}"


class CzIscoUrazuKvalitaTest(unittest.TestCase):
    bozp_skip_schema_guard = True

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="cz-isco-urazu-kvalita-"))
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
        self.storage = storage_module.storage_service
        self.database = self.storage.database_path
        self.workspace = self.storage.base
        from core.database.database_initializer import initialize_database

        initialize_database()
        import moduly.kniha_urazu.sluzby.accident_service as accident_module
        import moduly.nastaveni.sluzby.settings_service as settings_module
        import moduly.statistiky.sluzby.export_statistik as export_module
        import moduly.statistiky.sluzby.nemoci_souvisejici as nemoci_module

        importlib.reload(accident_module)
        importlib.reload(settings_module)
        importlib.reload(nemoci_module)
        importlib.reload(export_module)
        self.accident_service = accident_module.accident_service
        self.settings = settings_module.settings_service
        self.nemoci = nemoci_module
        self.export = export_module
        self.dnes = date(2026, 12, 19)
        self.obdobi = SledovaneObdobi(date(2026, 1, 1), self.dnes)

    def tearDown(self) -> None:
        self.session.dispose_database_engine()
        self._home_patch.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def _create(self, **kwargs):
        data = {
            "jmeno_prijmeni": "Jan Novák",
            "osobni_cislo": "12345",
            "accident_date": date(2026, 6, 15),
            "accident_time": "08:30",
            "druh_urazu": DRUH_S_DPN_DELSI_NEZ_3,
            "dpn_od": date(2026, 6, 16),
            "dpn_do": date(2026, 6, 20),
            "workplace_name": "Hala A",
            "pohlavi": "Muž",
            "datum_narozeni": date(1990, 1, 1),
            "den_vzniku_pravniho_vztahu": date(2020, 1, 1),
            "zsu_stav": STAV_NE,
            "umrti_dusledek_stav": STAV_NE,
        }
        data.update(kwargs)
        with patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=self.dnes,
        ):
            return self.accident_service.create_accident(**data)

    def _kvalita(self):
        return sestavit_prehled_kvality_dat(
            self.obdobi,
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            dnes=self.dnes,
        )

    def _analyza(self, **kwargs):
        parametry = dict(
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
            cleneni=CLENENI_PROFESE,
            ukazatel=UKAZATEL_CELKEM,
            zobrazeni=ZOBRAZENI_SLOUPCE,
        )
        parametry.update(kwargs)
        return sestavit_analyzu_urazovosti(self.obdobi, **parametry)

    def _fill_dialog(self, dialog) -> None:
        podatel = dialog.tab_podatel_widget
        podatel.zapisovatel.setEditText("Eva Malá")
        podatel.vrchni_dozor_oip.setChecked(True)
        podatel.datum_zapisu.set_date_value(self.dnes)
        employee = dialog.tab_zamestnanec_widget
        employee.jmeno_prijmeni.setText("Jan Novák")
        employee.pohlavi_muz.setChecked(True)
        employee.datum_narozeni.set_date_value(date(1990, 1, 1))
        employee.osobni_cislo.setText("12345")
        employee.adresa_pobytu.setPlainText("Ulice 1, Praha")
        employee.zdravotni_pojistovna.set_value("VZP")
        employee.statni_obcanstvi.set_value("Česko")
        employee.vztah_k_zamestnavateli.set_value("pracovní poměr")
        employee.den_vzniku_pravniho_vztahu.set_date_value(date(2020, 1, 1))
        employee.druh_vykonavane_prace.set_value(CZ_ISCO_DISPLAY)
        uraz = dialog.tab_uraz_widget
        uraz.druh_urazu.set_value(DRUH_S_DPN_DELSI_NEZ_3)
        uraz.accident_date.set_date_iso("2026-06-15")
        uraz.accident_time.setText("08:30")
        uraz.dpn_od.set_date_value(date(2026, 6, 16))
        uraz.dpn_do.set_date_value(date(2026, 6, 20))
        uraz.druh_zraneni.set_value("odřenina")
        uraz.zranena_cast_tela.set_value("Levé zápěstí")
        uraz.hromadny_uraz_ne.setChecked(True)
        uraz.celkovy_pocet_zranenych.setValue(1)
        uraz.cinnost_pri_urazu.set_value("údržba")
        uraz.misto_urazu.setPlainText("dílna")
        uraz.popis_urazoveho_deje.setPlainText("Pád z žebříku")
        workplace = dialog.tab_pracoviste_widget
        workplace.workplace.set_workplace(None, "Hala A")
        workplace.charakteristika_pracoviste.set_value("výroba")
        workplace.zdroj_urazu.set_value("žebřík")
        workplace.pricina_urazu.set_value("pád")
        workplace.uraz_pracoviste_zamestnavatele_ano.setChecked(True)
        dalsi = dialog.tab_dalsi_widget
        dalsi.kontrola_alkohol_ne.setChecked(True)
        dalsi.porusene_predpisy.setPlainText("nebyl porušen")
        dalsi.opatreni.setPlainText("Kontrola žebříků")
        svedci = dialog.tab_svedci_widget
        svedci.svedci_ne.setChecked(True)
        svedci.vyjadreni_svedku.setPlainText("bez výhrad")
        svedci.vyjadreni_oo.setPlainText("seznámen")
        svedci.zapsal_jmeno.setEditText("Vedoucí směny")
        svedci.zapsal_pracovni_zarazeni.setText("mistr")

    def _ulozit_dialog(self, dialog) -> None:
        with (
            patch(
                "moduly.kniha_urazu.ui.accident_dialog._exec_message_box",
                return_value=int(QMessageBox.StandardButton.Ok),
            ),
            patch.object(QMessageBox, "exec", return_value=int(QMessageBox.StandardButton.Ok)),
            patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok),
        ):
            dialog._save_keep_open()
        self._app.processEvents()
        self.assertEqual(len(self.accident_service.get_all()), 1)

    def test_verze_zustava(self) -> None:
        self.assertEqual(APP_VERSION, "4.3.1")

    def test_dialog_ulozi_cz_isco_z_druhu_prace(self) -> None:
        from moduly.kniha_urazu.ui.accident_dialog import AccidentDialog

        dialog = AccidentDialog(
            on_persist=lambda data: self.accident_service.create_accident(**data)
        )
        dialog.show()
        self._app.processEvents()
        self._fill_dialog(dialog)
        data = dialog.get_data()
        self.assertEqual(data["druh_vykonavane_prace"], CZ_ISCO_DISPLAY)
        self.assertEqual(data["cz_isco_kod"], CZ_ISCO_KOD)
        self.assertEqual(data["cz_isco_nazev"], CZ_ISCO_NAZEV)
        self._ulozit_dialog(dialog)
        ulozeny = self.accident_service.get_all()[0]
        self.assertEqual(ulozeny.druh_vykonavane_prace, CZ_ISCO_DISPLAY)
        self.assertEqual(ulozeny.cz_isco_kod, CZ_ISCO_KOD)
        self.assertEqual(ulozeny.cz_isco_nazev, CZ_ISCO_NAZEV)
        dialog._closing = True
        dialog.close()

        worker = self.settings.save_worker(
            first_name="Jan",
            last_name="Novák",
            personal_number="12345",
            cz_isco=CZ_ISCO_JINY_DISPLAY,
        )
        self.settings.save_worker(id=worker.id, cz_isco=CZ_ISCO_JINY_DISPLAY)
        po_zmene = self.accident_service.get_by_id(ulozeny.id)
        self.assertEqual(po_zmene.cz_isco_kod, CZ_ISCO_KOD)
        self.assertEqual(po_zmene.druh_vykonavane_prace, CZ_ISCO_DISPLAY)

        analyza = self._analyza()
        self.assertEqual(
            {radek[0]: radek[1] for radek in analyza.radky},
            {CZ_ISCO_NAZEV: "1"},
        )
        kombinace = self._analyza(
            zobrazeni=ZOBRAZENI_KOMBINACE,
            druhe_cleneni=CLENENI_POHLAVI,
        )
        self.assertTrue(
            any(CZ_ISCO_NAZEV in radek[0] or radek[0] == CZ_ISCO_NAZEV for radek in kombinace.radky)
        )
        self.assertFalse(any(NEZJISTENO == radek[0] for radek in kombinace.radky))

        kvalita = self._kvalita().oblast(OBLAST_URAZY)
        duvody = " ".join(duvod for nalez in kvalita.nalezy for duvod in nalez.duvody)
        self.assertNotIn("Chybí CZ-ISCO.", duvody)

        snimek = self.export.sestavit_snimek_exportu(
            zacatek=self.obdobi.zacatek,
            konec=self.obdobi.konec,
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
            den_struktury=self.dnes,
            vyber=(
                VyberPrehleduExportu(
                    PREHLED_ANALYZY,
                    ROZSAH_VSECHNA,
                    MistniVolbyExportu(cleneni=CLENENI_PROFESE),
                ),
                VyberPrehleduExportu(
                    PREHLED_KVALITA,
                    ROZSAH_VSECHNA,
                    MistniVolbyExportu(oblast=OBLAST_URAZY),
                ),
            ),
        )
        texty = " ".join(texty_snimku(snimek))
        self.assertIn(CZ_ISCO_NAZEV, texty)
        self.assertNotIn("Chybí CZ-ISCO.", texty)

    def test_migrace_doplni_jen_prazdny_snimek_z_ulozeneho_druhu(self) -> None:
        worker = self.settings.save_worker(
            first_name="Eva",
            last_name="Malá",
            cz_isco=CZ_ISCO_JINY_DISPLAY,
        )
        prazdny = self._create(
            druh_vykonavane_prace=CZ_ISCO_DISPLAY,
            cz_isco_kod="",
            cz_isco_nazev="",
            jmeno_prijmeni="Původní jméno",
        )
        vyplneny = self._create(
            osobni_cislo="2",
            druh_vykonavane_prace=CZ_ISCO_DISPLAY,
            cz_isco_kod=CZ_ISCO_JINY_KOD,
            cz_isco_nazev=CZ_ISCO_JINY_NAZEV,
        )
        neurceny = self._create(
            osobni_cislo="3",
            druh_vykonavane_prace="zámečník",
            cz_isco_kod="",
            cz_isco_nazev="",
        )
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "UPDATE accidents SET cz_isco_kod = '', cz_isco_nazev = '' WHERE id = ?",
                (prazdny.id,),
            )
            connection.execute(
                """
                UPDATE accidents
                SET cz_isco_kod = ?, cz_isco_nazev = ?, druh_vykonavane_prace = ?
                WHERE id = ?
                """,
                (CZ_ISCO_JINY_KOD, CZ_ISCO_JINY_NAZEV, CZ_ISCO_DISPLAY, vyplneny.id),
            )
            connection.commit()
        finally:
            connection.close()

        self.assertTrue(potrebuje_doplnit_cz_isco_urazu(self.database))
        pred = self._radek_urazu(prazdny.id)
        self.session.dispose_database_engine()
        prepare_database_for_startup(
            workspace_root=self.workspace,
            database_path=self.database,
        )
        self.session.reconfigure_database_engine(force=True)
        zalohy = sorted(
            (self.workspace / "zalohy").glob(
                f"pre-migration-{RELEASE_440_TRANSITION_ID}-*.mbbackup"
            )
        )
        self.assertGreaterEqual(len(zalohy), 1)
        self.assertTrue(inspect_backup_integrity(zalohy[-1]).ok)
        snimek = self.home / "snapshot.db"
        with zipfile.ZipFile(zalohy[-1]) as archive:
            snimek.write_bytes(archive.read("database/manager_bozp.db"))
        zaloha_radek = self._radek_urazu(prazdny.id, snimek)
        self.assertEqual(zaloha_radek["cz_isco_kod"], "")
        self.assertEqual(zaloha_radek["jmeno_prijmeni"], "Původní jméno")

        po = self._radek_urazu(prazdny.id)
        self.assertEqual(po["cz_isco_kod"], CZ_ISCO_KOD)
        self.assertEqual(po["cz_isco_nazev"], CZ_ISCO_NAZEV)
        self.assertEqual(po["druh_vykonavane_prace"], CZ_ISCO_DISPLAY)
        self.assertEqual(po["jmeno_prijmeni"], pred["jmeno_prijmeni"])
        self.assertEqual(po["popis_urazoveho_deje"], pred["popis_urazoveho_deje"])
        vyplneny_po = self._radek_urazu(vyplneny.id)
        self.assertEqual(vyplneny_po["cz_isco_kod"], CZ_ISCO_JINY_KOD)
        self.assertEqual(vyplneny_po["cz_isco_nazev"], CZ_ISCO_JINY_NAZEV)
        neurceny_po = self._radek_urazu(neurceny.id)
        self.assertEqual(neurceny_po["cz_isco_kod"], "")
        import moduly.nastaveni.sluzby.settings_service as settings_module

        importlib.reload(settings_module)
        self.settings = settings_module.settings_service
        worker_po = self.settings.get_worker_by_id(worker.id)
        self.assertEqual(worker_po.cz_isco_kod, CZ_ISCO_JINY_KOD)
        self.assertFalse(potrebuje_doplnit_cz_isco_urazu(self.database))
        self.assertEqual(doplnit_prazdne_cz_isco_z_druhu_prace(self.database), 0)

        rozpory = self._kvalita().oblast(OBLAST_NEJEDNOZNACNE)
        nalez = next(item for item in rozpory.nalezy if vyplneny.number in item.identifikace)
        self.assertEqual(nalez.stav, STAV_ROZPORNY)
        self.assertIn(DUVOD_ROZPOR_CZ_ISCO, nalez.duvody)

    def test_nezjistene_nasledky_nejsou_nalez_kvality(self) -> None:
        uraz = self._create(zsu_stav=STAV_NEZJISTENO, umrti_dusledek_stav=STAV_NEZJISTENO)
        oblast = self._kvalita().oblast(OBLAST_URAZY)
        nalez = next(item for item in oblast.nalezy if uraz.number in item.identifikace)
        self.assertEqual(nalez.stav, STAV_NEUPLNY)
        self.assertNotIn(DUVOD_ZAZNAM_ZSU_NEZJISTENO, nalez.duvody)
        self.assertNotIn(DUVOD_ZAZNAM_UMRTI_URAZU_NEZJISTENO, nalez.duvody)
        self.assertNotIn(DUVOD_NEZJISTENE_ZSU_URAZU, nalez.duvody)
        self.assertNotIn(DUVOD_NEZJISTENE_UMRTI_URAZU, nalez.duvody)
        self.assertNotIn("U části úrazů", " ".join(nalez.duvody))

        souhrn = spocitat_nasledky_urazu(
            (NasledkyPracovnihoUrazu(),),
            self.obdobi,
            rozhodny_den=self.dnes,
        )
        self.assertEqual(souhrn.pocet_zsu.duvod, DUVOD_NEZJISTENE_ZSU_URAZU)
        self.assertEqual(souhrn.pocet_umrti.duvod, DUVOD_NEZJISTENE_UMRTI_URAZU)

        self.nemoci.ulozit_nemoc(
            datum_uznani=date(2026, 6, 15),
            rozhodny_den=self.dnes,
            dpn_stav=STAV_NE,
            zsu_stav=STAV_NEZJISTENO,
            umrti_stav=STAV_NEZJISTENO,
        )
        nemoci = self._kvalita().oblast(OBLAST_NEMOCI)
        self.assertEqual(nemoci.celkem, 1)
        self.assertEqual(nemoci.uplne, 1)
        self.assertEqual(nemoci.nalezy, ())
        vypocet = spocitat_evidenci(self.obdobi, rozhodny_den=self.dnes)
        self.assertIn(DUVOD_NEZJISTENE_ZSU, vypocet.pocet_zsu.duvod or "")
        self.assertIn(DUVOD_NEZJISTENE_UMRTI, vypocet.pocet_umrti.duvod or "")
        self.assertEqual(len(nacti_nemoci()), 1)

        snimek = self.export.sestavit_snimek_exportu(
            zacatek=self.obdobi.zacatek,
            konec=self.obdobi.konec,
            rozhodny_den=self.dnes,
            rezim=REZIM_SPOLECNA,
            profil=STANDARDNI_STATISTIKA,
            den_struktury=self.dnes,
            vyber=(
                VyberPrehleduExportu(
                    PREHLED_KVALITA,
                    ROZSAH_VSECHNA,
                    MistniVolbyExportu(oblast=OBLAST_URAZY),
                ),
            ),
        )
        duvody_exportu = " ".join(texty_snimku(snimek))
        self.assertNotIn(DUVOD_ZAZNAM_ZSU_NEZJISTENO, duvody_exportu)
        self.assertNotIn(DUVOD_ZAZNAM_UMRTI_URAZU_NEZJISTENO, duvody_exportu)
        self.assertNotIn("U části úrazů", duvody_exportu)

    def test_smrtelny_druh_s_jinym_stavem_umrti_je_rozpor(self) -> None:
        uraz = self._create(
            druh_urazu=DRUH_SMRTELNY,
            dpn_od=None,
            dpn_do=None,
            umrti_dusledek_stav=STAV_NE,
        )
        connection = sqlite3.connect(str(self.database))
        try:
            connection.execute(
                "UPDATE accidents SET umrti_dusledek_stav = ? WHERE id = ?",
                (STAV_NE, uraz.id),
            )
            connection.commit()
        finally:
            connection.close()
        oblast = self._kvalita().oblast(OBLAST_NEJEDNOZNACNE)
        nalez = next(item for item in oblast.nalezy if uraz.number in item.identifikace)
        self.assertEqual(nalez.stav, STAV_ROZPORNY)
        self.assertIn(DUVOD_ROZPOR_UMRTI_SMRTELNY, nalez.duvody)

    def _radek_urazu(self, accident_id: int, path: Path | None = None) -> dict:
        connection = sqlite3.connect(str(path or self.database))
        try:
            connection.row_factory = sqlite3.Row
            row = connection.execute(
                """
                SELECT jmeno_prijmeni, popis_urazoveho_deje, druh_vykonavane_prace,
                       cz_isco_kod, cz_isco_nazev
                FROM accidents WHERE id = ?
                """,
                (accident_id,),
            ).fetchone()
        finally:
            connection.close()
        self.assertIsNotNone(row)
        return dict(row)
