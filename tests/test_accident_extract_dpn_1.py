"""Výpis o pracovním úrazu – oddíl pracovní neschopnosti a hospitalizace."""

from __future__ import annotations

import html
import importlib
import os
import re
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_TMP = Path(tempfile.mkdtemp(prefix="accident-extract-dpn-1-"))
_PREDCHOZI_SABLONA = "15368013d02102ab0b1d3eb9e0a65f640b305955c169791ae0f435e3253f9cc5"
_SENTINEL_SABLONY = b"previous-vypis-default-before-dpn-section"
_ROZHODNY = date(2026, 3, 20)
_DEN = "20.03.2026"

with patch.object(Path, "home", return_value=_TMP):
    import core.services.storage_service as storage_module

    importlib.reload(storage_module)
    storage_module.storage_service.ensure_structure()

    import core.database.session as session_module

    importlib.reload(session_module)

    from core.database.database_initializer import initialize_database

    initialize_database()

    from moduly.kniha_urazu.modely.accident import (
        STAV_HOSPITALIZACE_ANO,
        STAV_HOSPITALIZACE_NE,
        Accident,
    )
    from moduly.kniha_urazu.modely.accident_dpn_period import AccidentDpnPeriod
    from moduly.kniha_urazu.modely.accident_hospitalization import AccidentHospitalization
    from moduly.kniha_urazu.sluzby.accident_episode_service import (
        NavrhHospitalizace,
        NavrhOpakovaneDpn,
        accident_episode_service,
    )
    from moduly.kniha_urazu.sluzby.accident_service import accident_service
    from moduly.kniha_urazu.sluzby.union_notice_service import union_notice_service
    from moduly.kniha_urazu.sluzby.vypis_urazu_service import (
        ODDIL_PRACOVNI_NESCHOPNOST,
        _KNOWN_OLD_DEFAULT_SHA256,
        vypis_urazu_service,
    )
    from moduly.kniha_urazu.sluzby.zaverecna_zprava_service import zaverecna_zprava_service
    from moduly.kniha_urazu.ui.setreni.setreni_dialog import SetreniDialog
    from moduly.ukoly.modely.task import Task

KIND_OVER_3 = "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
KIND_UP_TO_3 = "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"
KIND_NO_PN = "Bez pracovní neschopnosti"
_AUDIT_BOLD = "AuditBold"


def _odt_content(path: Path) -> str:
    with zipfile.ZipFile(path, "r") as zin:
        return zin.read("content.xml").decode("utf-8")


def _odt_plain_text(content: str) -> str:
    text = re.sub(r"<text:line-break\s*/>", "\n", content)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text)


def _oddil(text: str) -> str:
    return text.split(ODDIL_PRACOVNI_NESCHOPNOST, 1)[1].split(
        "Pracoviště / zdroj / příčina", 1
    )[0]


def _minimal_odt(path: Path, body: str) -> None:
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
        "<office:body><office:text>"
        f'<text:p text:style-name="Standard">{body}</text:p>'
        "</office:text></office:body></office:document-content>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "mimetype",
            "application/vnd.oasis.opendocument.text",
            compress_type=zipfile.ZIP_STORED,
        )
        archive.writestr("content.xml", content)


class AccidentExtractDpn1TestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        from sqlalchemy import delete

        from core.database.session import get_session
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation

        with get_session() as session:
            session.execute(delete(Task))
            session.execute(delete(AccidentInvestigation))
            session.execute(delete(AccidentDpnPeriod))
            session.execute(delete(AccidentHospitalization))
            session.execute(delete(Accident))
            session.commit()
        user = storage_module.storage_service.template_file("exporty", "VypisPracovniUraz.odt")
        marker = storage_module.storage_service._template_bundle_hash_path(user)
        if user.exists():
            user.unlink()
        if marker.exists():
            marker.unlink()

    def _den(self, day: date):
        return patch(
            "moduly.kniha_urazu.sluzby.accident_service.aktualni_den",
            return_value=day,
        )

    def _create(self, **kwargs):
        data = {
            "jmeno_prijmeni": "Jan Novák",
            "accident_date": date(2026, 1, 1),
            "druh_urazu": KIND_OVER_3,
        }
        data.update(kwargs)
        with self._den(_ROZHODNY):
            return accident_service.create_accident(**data)

    def _dokument(self, accident, day: date = _ROZHODNY) -> tuple[str, str]:
        with self._den(day):
            path = vypis_urazu_service.generate_for_accident(accident)
        content = _odt_content(path)
        return content, _odt_plain_text(content)

    def _vypis(self, accident, day: date = _ROZHODNY) -> str:
        _content, text = self._dokument(accident, day)
        return text

    def _dpn(self, zahajeni, ukonceni):
        return NavrhOpakovaneDpn(None, zahajeni, ukonceni)

    def _hospitalizace(self, zahajeni, ukonceni):
        return NavrhHospitalizace(None, zahajeni, ukonceni)

    def test_jen_prvotni_dpn_a_nezjistena_hospitalizace(self) -> None:
        accident = self._create(
            dpn_od=date(2026, 3, 1),
            dpn_do=date(2026, 3, 3),
        )
        text = self._vypis(accident)
        oddil = _oddil(text)
        self.assertIn("Rozhodné datum výpočtu: 20.03.2026", oddil)
        self.assertIn(
            "Prvotní DPN: zahájení 01.03.2026, ukončení 03.03.2026, "
            "délka 3 kalendářní dny, stav Ukončeno",
            oddil,
        )
        self.assertNotIn("Další DPN", oddil)
        self.assertIn("Celkem kalendářních dnů DPN k 20.03.2026: 3", oddil)
        self.assertIn("Hospitalizace: nezjištěno.", oddil)
        self.assertNotIn("Stav hospitalizace", oddil)
        self.assertNotIn("Nejdelší souvislá hospitalizace", oddil)
        self.assertNotIn("Celkem kalendářních dnů hospitalizace", oddil)
        self.assertIn(KIND_OVER_3, text.split(ODDIL_PRACOVNI_NESCHOPNOST, 1)[0])
        self.assertNotIn("${pracovni_neschopnost_sekce}", text)

    def test_opakovana_dpn_a_souvisla_hospitalizace_se_k_dpn_nepricitaji(self) -> None:
        accident = self._create(
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 15),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            opakovane_dpn=[self._dpn(date(2026, 2, 1), date(2026, 2, 5))],
            hospitalizace=[
                self._hospitalizace(date(2026, 1, 2), date(2026, 1, 4)),
                self._hospitalizace(date(2026, 1, 5), date(2026, 1, 6)),
                self._hospitalizace(date(2026, 1, 10), date(2026, 1, 11)),
            ],
        )
        dpn = accident_episode_service.nacist_dpn(accident.id, rozhodny_den=_ROZHODNY)
        hospitalizace = accident_episode_service.nacist_hospitalizaci(
            accident.id,
            rozhodny_den=_ROZHODNY,
        )
        self.assertEqual(dpn.celkova_delka_k_rozhodnemu_dni, 20)
        self.assertEqual(hospitalizace.celkova_delka_k_rozhodnemu_dni, 7)
        self.assertEqual(hospitalizace.nejdelsi_souvisla_delka_k_rozhodnemu_dni, 5)

        content, text = self._dokument(accident)
        oddil = _oddil(text)
        self.assertIn(
            "Prvotní DPN: zahájení 01.01.2026, ukončení 15.01.2026, "
            "délka 15 kalendářních dnů, stav Ukončeno",
            oddil,
        )
        self.assertIn(
            "Další DPN: zahájení 01.02.2026, ukončení 05.02.2026, "
            "délka 5 kalendářních dnů, stav Ukončeno",
            oddil,
        )
        self.assertIn(
            "Hospitalizace: zahájení 02.01.2026, ukončení 04.01.2026, "
            "délka 3 kalendářní dny, stav Ukončeno",
            oddil,
        )
        self.assertIn(
            "Hospitalizace: zahájení 05.01.2026, ukončení 06.01.2026, "
            "délka 2 kalendářní dny, stav Ukončeno",
            oddil,
        )
        self.assertIn(f"Celkem kalendářních dnů DPN k {_DEN}: 20", oddil)
        self.assertIn(f"Celkem kalendářních dnů hospitalizace k {_DEN}: 7", oddil)
        self.assertIn(
            f"Nejdelší souvislá hospitalizace k {_DEN}: 5 kalendářních dnů",
            oddil,
        )
        self.assertNotIn(f"Celkem kalendářních dnů DPN k {_DEN}: 27", oddil)
        self.assertIn(KIND_OVER_3, text.split(ODDIL_PRACOVNI_NESCHOPNOST, 1)[0])
        self.assertIn(f'<text:span text:style-name="{_AUDIT_BOLD}">20</text:span>', content)
        self.assertIn(f'<text:span text:style-name="{_AUDIT_BOLD}">7</text:span>', content)
        self.assertIn(
            f'<text:span text:style-name="{_AUDIT_BOLD}">20</text:span></text:p>'
            '<text:p text:style-name="Standard"/>',
            content,
        )

    def test_probihajici_obdobi_ukazuje_delku_k_rozhodnemu_datu(self) -> None:
        rozhodny = date(2026, 3, 10)
        accident = self._create(
            accident_date=date(2026, 3, 1),
            dpn_od=date(2026, 3, 1),
            dpn_do=None,
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            opakovane_dpn=[],
            hospitalizace=[
                self._hospitalizace(date(2026, 3, 1), date(2026, 3, 4)),
                self._hospitalizace(date(2026, 3, 8), None),
            ],
        )
        oddil = _oddil(self._vypis(accident, rozhodny))
        self.assertIn("Rozhodné datum výpočtu: 10.03.2026", oddil)
        self.assertIn(
            "Prvotní DPN: zahájení 01.03.2026, ukončení neukončeno, "
            "délka k rozhodnému datu 10 kalendářních dnů, stav Probíhá",
            oddil,
        )
        self.assertIn(
            "Hospitalizace: zahájení 08.03.2026, ukončení neukončeno, "
            "délka k rozhodnému datu 3 kalendářní dny, stav Probíhá",
            oddil,
        )
        self.assertIn("Celkem kalendářních dnů DPN k 10.03.2026: 10", oddil)
        self.assertIn("Celkem kalendářních dnů hospitalizace k 10.03.2026: 7", oddil)
        self.assertNotIn("Celkem kalendářních dnů DPN k 10.03.2026: 17", oddil)

    def test_nezjistene_udaje_nejsou_nula(self) -> None:
        accident = self._create()
        oddil = _oddil(self._vypis(accident))
        self.assertIn("Pracovní neschopnost: nezjištěno.", oddil)
        self.assertIn(f"Celkem kalendářních dnů DPN k {_DEN}: nezjištěno", oddil)
        self.assertEqual(oddil.count("Hospitalizace: nezjištěno."), 1)
        self.assertNotIn("Stav hospitalizace", oddil)
        self.assertNotIn("Nejdelší souvislá hospitalizace", oddil)
        self.assertNotIn("Celkem kalendářních dnů hospitalizace", oddil)
        self.assertNotIn("nevznikla", oddil)
        self.assertNotIn(f"Celkem kalendářních dnů DPN k {_DEN}: 0", oddil)

    def test_potvrzena_nepritomnost_dpn_a_hospitalizace(self) -> None:
        accident = self._create(
            druh_urazu=KIND_NO_PN,
            stav_hospitalizace=STAV_HOSPITALIZACE_NE,
        )
        text = self._vypis(accident)
        oddil = _oddil(text)
        self.assertIn("Pracovní neschopnost nevznikla.", oddil)
        self.assertIn(f"Celkem kalendářních dnů DPN k {_DEN}: 0", oddil)
        self.assertIn("Hospitalizace: ne.", oddil)
        self.assertNotIn("Stav hospitalizace", oddil)
        self.assertNotIn("Hospitalizace nevznikla.", oddil)
        self.assertNotIn("Celkem kalendářních dnů hospitalizace", oddil)
        self.assertNotIn("Nejdelší souvislá hospitalizace", oddil)
        self.assertNotIn("nezjištěno", oddil)
        self.assertIn(KIND_NO_PN, text.split(ODDIL_PRACOVNI_NESCHOPNOST, 1)[0])

    def test_druh_do_3_dnu_bez_obdobi_je_uraz_bez_dpn(self) -> None:
        accident = self._create(druh_urazu=KIND_UP_TO_3)
        content, text = self._dokument(accident)
        udaje = text.split("Údaje o úrazu", 1)[1].split(ODDIL_PRACOVNI_NESCHOPNOST, 1)[0]
        oddil = _oddil(text)
        self.assertIn(KIND_UP_TO_3, udaje)
        self.assertIn("Pracovní neschopnost nevznikla.", oddil)
        self.assertIn(f"Celkem kalendářních dnů DPN k {_DEN}: 0", oddil)
        self.assertIn(f'<text:span text:style-name="{_AUDIT_BOLD}">0</text:span>', content)
        self.assertNotIn("Pracovní neschopnost: nezjištěno.", oddil)
        self.assertNotIn("Prvotní DPN", oddil)

    def test_druh_do_3_dnu_s_obdobim_vypise_evidovanou_delku(self) -> None:
        accident = self._create(
            druh_urazu=KIND_UP_TO_3,
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 2),
            opakovane_dpn=[],
            hospitalizace=[],
        )
        text = self._vypis(accident)
        udaje = text.split("Údaje o úrazu", 1)[1].split(ODDIL_PRACOVNI_NESCHOPNOST, 1)[0]
        oddil = _oddil(text)
        self.assertIn(KIND_UP_TO_3, udaje)
        self.assertIn(
            "Prvotní DPN: zahájení 01.01.2026, ukončení 02.01.2026, "
            "délka 2 kalendářní dny, stav Ukončeno",
            oddil,
        )
        self.assertIn(f"Celkem kalendářních dnů DPN k {_DEN}: 2", oddil)
        self.assertNotIn("Pracovní neschopnost nevznikla.", oddil)

    def test_druh_urazu_zustava_ulozena_hodnota_i_pri_evidovane_dpn(self) -> None:
        accident = self._create(
            druh_urazu=KIND_NO_PN,
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 10),
            opakovane_dpn=[],
            hospitalizace=[],
        )
        text = self._vypis(accident)
        udaje = text.split("Údaje o úrazu", 1)[1].split(ODDIL_PRACOVNI_NESCHOPNOST, 1)[0]
        oddil = _oddil(text)
        self.assertIn(KIND_NO_PN, udaje)
        self.assertIn("Prvotní DPN: zahájení 01.01.2026", oddil)
        self.assertNotIn("Pracovní neschopnost nevznikla.", oddil)

    def test_vlastni_sablona_se_neprepisuje_a_odcil_neprida(self) -> None:
        user = storage_module.storage_service.template_file(
            "exporty", "VypisPracovniUraz.odt"
        )
        user.parent.mkdir(parents=True, exist_ok=True)
        _minimal_odt(user, "Výpis ${cislo_urazu}")
        original = user.read_bytes()
        accident = self._create(
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 2),
        )
        with self._den(_ROZHODNY):
            path = vypis_urazu_service.generate_for_accident(accident)
        resolution = vypis_urazu_service.last_template_resolution
        self.assertIsNotNone(resolution)
        assert resolution is not None
        self.assertEqual(resolution.action, "kept_custom")
        self.assertEqual(user.read_bytes(), original)
        text = _odt_plain_text(_odt_content(path))
        self.assertIn(accident.number, text)
        self.assertNotIn(ODDIL_PRACOVNI_NESCHOPNOST, text)

    def test_neupravena_predchozi_vychozi_sablona_se_obnovi(self) -> None:
        self.assertIn(_PREDCHOZI_SABLONA, _KNOWN_OLD_DEFAULT_SHA256)
        user = storage_module.storage_service.template_file(
            "exporty", "VypisPracovniUraz.odt"
        )
        user.parent.mkdir(parents=True, exist_ok=True)
        user.write_bytes(_SENTINEL_SABLONY)
        real_hash = storage_module.storage_service._file_sha256

        def fake_hash(path):
            candidate = Path(path)
            if candidate.is_file() and candidate.read_bytes() == _SENTINEL_SABLONY:
                return _PREDCHOZI_SABLONA
            return real_hash(path)

        with patch.object(storage_module.storage_service, "_file_sha256", side_effect=fake_hash):
            resolution = vypis_urazu_service.prepare_template()
        self.assertEqual(resolution.action, "updated_known_default")
        bundled = storage_module.storage_service.bundled_template_file(
            "exporty", "VypisPracovniUraz.odt"
        )
        assert bundled is not None
        self.assertEqual(user.read_bytes(), bundled.read_bytes())
        self.assertIn("${pracovni_neschopnost_sekce}", _odt_content(user))
        self.assertIsNotNone(resolution.backup_path)
        assert resolution.backup_path is not None
        self.assertEqual(resolution.backup_path.read_bytes(), _SENTINEL_SABLONY)

    def test_ohlaseni_zprava_a_formular_setreni_odcil_nemaji(self) -> None:
        accident = self._create(
            dpn_od=date(2026, 1, 1),
            dpn_do=date(2026, 1, 15),
            stav_hospitalizace=STAV_HOSPITALIZACE_ANO,
            opakovane_dpn=[self._dpn(date(2026, 2, 1), date(2026, 2, 5))],
            hospitalizace=[
                self._hospitalizace(date(2026, 1, 2), date(2026, 1, 4)),
            ],
        )
        notice = union_notice_service.build_html(
            union_notice_service.build_from_accident(accident),
            draft=True,
        )
        self.assertNotIn(ODDIL_PRACOVNI_NESCHOPNOST, notice)
        self.assertNotIn("01.02.2026", notice)
        self.assertNotIn("Další DPN", notice)

        report = zaverecna_zprava_service.generate_for_accident(accident)
        report_text = _odt_plain_text(_odt_content(report))
        self.assertNotIn(ODDIL_PRACOVNI_NESCHOPNOST, report_text)
        self.assertNotIn("01.02.2026", report_text)
        self.assertIn("Závěr", report_text)

        template = (
            storage_module.storage_service.bundled_templates_dir()
            / "setreni"
            / "Prot-Ohledani-Mista.odt"
        )
        output = _TMP / "formular-ohledani.odt"

        class _Host:
            pass

        host = _Host()
        host.accident = accident
        SetreniDialog._prepare_odt_form_copy(host, template, output)
        form_text = _odt_plain_text(_odt_content(output))
        self.assertIn(str(accident.number), form_text)
        self.assertNotIn(ODDIL_PRACOVNI_NESCHOPNOST, form_text)
        self.assertNotIn("01.02.2026", form_text)
