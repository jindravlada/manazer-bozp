from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json

from core.shared.constants import ENTITY_ACCIDENT
from core.shared.working_days import add_czech_workdays
from moduly.kniha_urazu.modely.accident import Accident
from moduly.kniha_urazu.repository.accident_repository import AccidentRepository
from moduly.kniha_urazu.sluzby.accident_dpn_care import (
    apply_dpn_care_return_to_saved_data,
)
from moduly.kniha_urazu.sluzby.accident_dpn_responsibility import (
    apply_dpn_employer_responsibility_to_saved_data,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    DuvodyOvereniDruhu,
    apply_dpn_record_update_to_saved_data,
    dpn_calendar_days,
    duvody_overeni_druhu,
    has_pn,
    is_dpn_end_before_start,
    is_dpn_end_in_future,
    is_dpn_kind_mismatch,
    is_dpn_over_3_kind,
    is_dpn_start_before_accident,
    is_dpn_up_to_3_kind,
    is_fatal_accident,
    is_serious_accident,
)
from moduly.nastaveni.sluzby.settings_service import settings_service


VERIFY_ACCIDENT_KIND_TASK_TITLE_PREFIX = "Ověřit druh pracovního úrazu"
TEXT_UKOLU_OVERENI_DRUHU = (
    "Ověřit správnost druhu pracovního úrazu a v případě potřeby jej upravit."
)
ZNACKA_DUVODU_OVERENI = "Důvody ověření:"
PRIORITA_NESOULADU_DRUHU = "Vysoká"
# Preventivní úkol jen při zápisu do 3 kalendářních dnů od data úrazu (zpoždění 0–3).
VERIFY_KIND_TASK_MAX_RECORDING_DELAY_DAYS = 3
_BEZ_NAVRHU_OBDOBI = object()
_BEZ_HOSPITALIZACE = object()


def aktualni_den() -> date:
    """Rozhodný den pro úkoly. Výpočet délek ho dostává jako údaj, nevolá hodiny."""
    return date.today()


def verify_accident_kind_task_title(number: str) -> str:
    return f"{VERIFY_ACCIDENT_KIND_TASK_TITLE_PREFIX} č. {number}"


def is_verify_accident_kind_task_title(title: str) -> bool:
    text = (title or "").strip()
    return text == VERIFY_ACCIDENT_KIND_TASK_TITLE_PREFIX or text.startswith(
        f"{VERIFY_ACCIDENT_KIND_TASK_TITLE_PREFIX} č."
    )


@dataclass(frozen=True)
class AccidentDashboardSummary:
    has_accidents: bool
    total_this_year: int = 0
    last_30_days: int = 0
    days_without_accident: int = 0


class AccidentService:
    def __init__(self):
        self.repository = AccidentRepository()

    def get_all(self):
        return self.repository.get_all()

    def get_by_id(self, accident_id: int):
        return self.repository.get_by_id(accident_id)

    def get_last_accident_date(self) -> date | None:
        dates = [
            accident.accident_date
            for accident in self.get_all()
            if accident.accident_date is not None
        ]
        return max(dates) if dates else None

    def get_dashboard_summary(self) -> AccidentDashboardSummary:
        today = date.today()
        year_start = date(today.year, 1, 1)
        threshold_30_days = today - timedelta(days=30)

        accident_dates = [
            accident.accident_date
            for accident in self.get_all()
            if accident.accident_date is not None
        ]

        if not accident_dates:
            return AccidentDashboardSummary(has_accidents=False)

        last_date = max(accident_dates)
        return AccidentDashboardSummary(
            has_accidents=True,
            total_this_year=sum(1 for accident_date in accident_dates if accident_date >= year_start),
            last_30_days=sum(1 for accident_date in accident_dates if accident_date >= threshold_30_days),
            days_without_accident=(today - last_date).days,
        )

    def create_accident(self, **data):
        data.pop("opakovane_dpn_rozpracovano", None)
        data.pop("hospitalizace_rozpracovano", None)
        navrh_obdobi = data.pop("opakovane_dpn", _BEZ_NAVRHU_OBDOBI)
        navrh_hospitalizace = data.pop("hospitalizace", _BEZ_HOSPITALIZACE)
        dpn_record_update = data.pop("dpn_record_update", None)
        dpn_care_return = data.pop("dpn_care_return", None)
        dpn_employer_responsibility = data.pop("dpn_employer_responsibility", None)
        pece_evidence = data.pop("pece_evidence", None)
        self._enrich_workplace(data)
        self._sync_legacy_fields(data)
        self._dopln_umrti_do_dat(data, None)
        self._normalizovat_dobu_smeny(data)
        self._dopln_cz_isco_z_druhu_prace(data)

        accident = Accident(**data)
        from moduly.kniha_urazu.sluzby.accident_umrti_vazba import (
            sjednotit_umrti_s_druhem,
        )

        sjednotit_umrti_s_druhem(accident)

        if accident.datum_zapisu is None:
            accident.datum_zapisu = accident.accident_date

        if accident.investigation_started_at is None:
            accident.investigation_started_at = datetime.now()

        if (
            navrh_obdobi is _BEZ_NAVRHU_OBDOBI
            and navrh_hospitalizace is _BEZ_HOSPITALIZACE
        ):
            saved = self._zapis_novy_uraz_bez_obdobi(accident, pece_evidence)
        else:
            saved = self._zapis_novy_uraz_s_obdobimi(
                accident,
                navrh_obdobi,
                navrh_hospitalizace,
                pece_evidence,
            )
        self._dokonci_novy_uraz(
            saved,
            dpn_record_update,
            dpn_care_return,
            dpn_employer_responsibility,
        )
        return saved

    def update_accident(self, accident_id: int, **data):
        accident = self.repository.get_by_id(accident_id)
        if accident is None:
            return None

        data.pop("opakovane_dpn_rozpracovano", None)
        data.pop("hospitalizace_rozpracovano", None)
        navrh_obdobi = data.pop("opakovane_dpn", _BEZ_NAVRHU_OBDOBI)
        navrh_hospitalizace = data.pop("hospitalizace", _BEZ_HOSPITALIZACE)
        dpn_record_update = data.pop("dpn_record_update", None)
        dpn_care_return = data.pop("dpn_care_return", None)
        dpn_employer_responsibility = data.pop("dpn_employer_responsibility", None)
        pece_evidence = data.pop("pece_evidence", None)
        self._enrich_workplace(data)
        self._sync_legacy_fields(data)
        self._dopln_umrti_do_dat(data, accident)
        self._normalizovat_dobu_smeny(data)
        self._dopln_cz_isco_z_druhu_prace(data)

        if (
            navrh_obdobi is _BEZ_NAVRHU_OBDOBI
            and navrh_hospitalizace is _BEZ_HOSPITALIZACE
        ):
            self._overit_zmenu_obdobi(accident, data)
            self._overit_stav_hospitalizace(accident_id, data)
            saved, previous_dpn_do = self._zapsat_ulozeni_urazu(
                accident_id,
                data,
                None,
                pece_evidence,
            )
        else:
            saved, previous_dpn_do = self._zapis_zmenu_urazu_s_obdobimi(
                accident_id,
                data,
                navrh_obdobi,
                navrh_hospitalizace,
                pece_evidence,
            )
        if saved is None:
            return None
        self._dokonci_zmenu_urazu(
            saved,
            previous_dpn_do=previous_dpn_do,
            dpn_record_update=dpn_record_update,
            dpn_care_return=dpn_care_return,
            dpn_employer_responsibility=dpn_employer_responsibility,
        )
        return saved

    def _dokonci_novy_uraz(
        self,
        saved: Accident,
        dpn_record_update,
        dpn_care_return,
        dpn_employer_responsibility,
    ) -> None:
        self._create_verify_kind_task(saved)
        self._sync_verify_kind_task(saved)
        self._stamp_combined_record_duty_generation(saved)
        self._sync_dpn_investigation_json(
            saved,
            dpn_record_update,
            dpn_care_return,
            dpn_employer_responsibility,
        )
        self._sync_reporting_tasks(saved)

    def _dokonci_zmenu_urazu(
        self,
        saved: Accident,
        *,
        previous_dpn_do,
        dpn_record_update,
        dpn_care_return,
        dpn_employer_responsibility,
    ) -> None:
        self._sync_verify_kind_task(
            saved,
            dpn_end_changed=saved.dpn_do != previous_dpn_do,
        )
        self._sync_dpn_investigation_json(
            saved,
            dpn_record_update,
            dpn_care_return,
            dpn_employer_responsibility,
        )
        self._sync_reporting_tasks(saved)

    def _dopln_umrti_do_dat(self, data: dict, stavajici) -> None:
        """Smrtelný druh vynutí stav Ano. Neplatné datum zastaví celé uložení.

        U jiného druhu se stav a datum nemění, pokud je volající neposlal.
        """
        from moduly.kniha_urazu.modely.accident import (
            STAV_NASLEDKU_ANO,
            STAV_NASLEDKU_NEZJISTENO,
        )
        from moduly.kniha_urazu.sluzby.accident_nasledky_statistiky import overit_nasledky
        from moduly.kniha_urazu.sluzby.accident_umrti_vazba import je_smrtelny_druh

        klice = (
            "umrti_dusledek_stav",
            "umrti_dusledek_datum",
            "zsu_stav",
            "zsu_datum",
        )
        druh = data.get("druh_urazu", getattr(stavajici, "druh_urazu", "") if stavajici else "")
        smrtelny = je_smrtelny_druh(druh)
        if not smrtelny and not any(klic in data for klic in klice):
            return
        stav = data.get(
            "umrti_dusledek_stav",
            getattr(stavajici, "umrti_dusledek_stav", STAV_NASLEDKU_NEZJISTENO) if stavajici else "",
        )
        datum = data.get(
            "umrti_dusledek_datum",
            getattr(stavajici, "umrti_dusledek_datum", None) if stavajici else None,
        )
        if smrtelny:
            stav = STAV_NASLEDKU_ANO
        zsu_stav = data.get(
            "zsu_stav",
            getattr(stavajici, "zsu_stav", STAV_NASLEDKU_NEZJISTENO) if stavajici else "",
        )
        zsu_datum = data.get(
            "zsu_datum",
            getattr(stavajici, "zsu_datum", None) if stavajici else None,
        )
        accident_date = data.get(
            "accident_date",
            getattr(stavajici, "accident_date", None) if stavajici else None,
        )
        zsu, zsu_den, umrti, umrti_den = overit_nasledky(
            accident_date=accident_date,
            zsu_stav=zsu_stav,
            zsu_datum=zsu_datum,
            umrti_stav=stav,
            umrti_datum=datum,
            rozhodny_den=aktualni_den(),
        )
        if smrtelny or "umrti_dusledek_stav" in data or "umrti_dusledek_datum" in data:
            data["umrti_dusledek_stav"] = umrti
            data["umrti_dusledek_datum"] = umrti_den
        if "zsu_stav" in data or "zsu_datum" in data:
            data["zsu_stav"] = zsu
            data["zsu_datum"] = zsu_den

    def _zapis_novy_uraz_bez_obdobi(self, accident: Accident, pece_evidence) -> Accident:
        from core.database.session import transaction

        with transaction() as session:
            session.add(accident)
            session.flush()
            accident.number = self._make_number(accident.id, accident.year)
            self._zapsat_peci(session, accident.id, pece_evidence)
            accident_id = accident.id
        saved = self.repository.get_by_id(accident_id)
        if saved is None:
            raise RuntimeError("Uložený pracovní úraz se nepodařilo znovu načíst.")
        return saved

    def _zapis_novy_uraz_s_obdobimi(
        self,
        accident: Accident,
        navrh_obdobi,
        navrh_hospitalizace,
        pece_evidence=None,
    ) -> Accident:
        from core.database.session import transaction
        from moduly.kniha_urazu.sluzby.accident_episode_service import (
            aplikovat_zmeny_obdobi,
        )

        zmeny = self._zmeny_obdobi(navrh_obdobi, navrh_hospitalizace)
        with transaction() as session:
            session.add(accident)
            session.flush()
            accident.number = self._make_number(accident.id, accident.year)
            aplikovat_zmeny_obdobi(session, accident, zmeny)
            session.flush()
            self._zapsat_peci(session, accident.id, pece_evidence)
            accident_id = accident.id
        saved = self.repository.get_by_id(accident_id)
        if saved is None:
            raise RuntimeError("Uložený pracovní úraz se nepodařilo znovu načíst.")
        return saved

    def _zapis_zmenu_urazu_s_obdobimi(
        self,
        accident_id: int,
        data: dict,
        navrh_obdobi,
        navrh_hospitalizace,
        pece_evidence=None,
    ):
        zmeny = self._zmeny_obdobi(navrh_obdobi, navrh_hospitalizace)
        return self._zapsat_ulozeni_urazu(accident_id, data, zmeny, pece_evidence)

    def _zapsat_peci(self, session, accident_id: int, pece_evidence) -> None:
        if not pece_evidence:
            return
        from moduly.kniha_urazu.sluzby.accident_dpn_care_periods import (
            ulozit_evidenci_pece,
        )

        ulozit_evidenci_pece(session, accident_id, pece_evidence)

    def _zapsat_ulozeni_urazu(
        self,
        accident_id: int,
        data: dict,
        zmeny_obdobi,
        pece_evidence=None,
    ):
        """Jedna transakce pro údaje úrazu a případné automatické důvody."""
        from core.database.session import transaction
        from moduly.kniha_urazu.sluzby.accident_record_auto_change import (
            sejmout_stav_pred_ulozenim,
        )
        from moduly.kniha_urazu.sluzby.accident_record_version_migration import (
            evidence_aktualizaci_je_aktivni,
        )
        from moduly.kniha_urazu.sluzby.accident_record_version_service import (
            accident_record_version_service,
        )

        with transaction() as session:
            accident = session.get(Accident, accident_id)
            if accident is None:
                return None, None
            pred = (
                sejmout_stav_pred_ulozenim(session, accident)
                if evidence_aktualizaci_je_aktivni()
                else None
            )
            previous_dpn_do = accident.dpn_do
            for key, value in data.items():
                if hasattr(accident, key):
                    setattr(accident, key, value)
            from moduly.kniha_urazu.sluzby.accident_umrti_vazba import (
                sjednotit_umrti_s_druhem,
            )

            sjednotit_umrti_s_druhem(accident)
            if zmeny_obdobi is not None:
                from moduly.kniha_urazu.sluzby.accident_episode_service import (
                    aplikovat_zmeny_obdobi,
                )

                aplikovat_zmeny_obdobi(session, accident, zmeny_obdobi)
            accident_record_version_service.zpracovat_automaticke_zmeny(
                session,
                int(accident.id),
                self._automaticke_zmeny_pri_ulozeni(session, accident, pred),
            )
            session.flush()
            self._zapsat_peci(session, accident.id, pece_evidence)
        saved = self.repository.get_by_id(accident_id)
        return saved, previous_dpn_do

    def _automaticke_zmeny_pri_ulozeni(self, session, accident, pred=None) -> tuple:
        """Po úspěšné migraci předá rozdíly schválenému zpracování.

        Bez příznaku migrace nevrátí žádnou změnu. Druh úrazu nepřepočítává,
        zapíše jen druh zvolený uživatelem.
        """
        if pred is None:
            return ()
        from moduly.kniha_urazu.sluzby.accident_record_auto_change import (
            zmeny_po_ulozeni_urazu,
        )

        return zmeny_po_ulozeni_urazu(session, accident, pred)

    def _zmeny_obdobi(self, navrh_obdobi, navrh_hospitalizace):
        from moduly.kniha_urazu.sluzby.accident_episode_service import (
            ZmenyObdobi,
            _polozka_hospitalizace,
            _polozka_navrhu,
        )

        opakovane = None
        if navrh_obdobi is not _BEZ_NAVRHU_OBDOBI:
            opakovane = tuple(_polozka_navrhu(polozka) for polozka in navrh_obdobi)
        hospitalizace = None
        if navrh_hospitalizace is not _BEZ_HOSPITALIZACE:
            hospitalizace = tuple(
                _polozka_hospitalizace(polozka) for polozka in navrh_hospitalizace
            )
        return ZmenyObdobi(opakovane_dpn=opakovane, hospitalizace=hospitalizace)

    def _overit_stav_hospitalizace(self, accident_id: int, data: dict) -> None:
        from moduly.kniha_urazu.sluzby.accident_episode_service import (
            _overit_stav_hospitalizace,
        )
        from moduly.kniha_urazu.modely.accident_hospitalization import (
            AccidentHospitalization,
        )
        from sqlalchemy import func, select

        from core.database.session import get_session

        if "stav_hospitalizace" not in data:
            return
        with get_session() as session:
            pocet = session.scalar(
                select(func.count())
                .select_from(AccidentHospitalization)
                .where(AccidentHospitalization.accident_id == accident_id)
            )
        _overit_stav_hospitalizace(data.get("stav_hospitalizace"), int(pocet or 0))

    def _overit_zmenu_obdobi(self, accident: Accident, data: dict) -> None:
        """Odmítne výsledný stav, který by rozbil uložená období. Nic nezapisuje."""
        from moduly.kniha_urazu.sluzby.accident_episode_service import (
            SLOUPCE_VAZBY_OBDOBI,
            accident_episode_service,
        )

        if not any(
            name in data and data[name] != getattr(accident, name)
            for name in SLOUPCE_VAZBY_OBDOBI
        ):
            return
        navrh = {
            name: data[name] if name in data else getattr(accident, name)
            for name in SLOUPCE_VAZBY_OBDOBI
        }
        accident_episode_service.overit_navrzene_udaje_urazu(
            Accident(
                id=accident.id,
                year=accident.year,
                number=accident.number or "",
                accident_date=navrh["accident_date"],
                dpn_od=navrh["dpn_od"],
                dpn_do=navrh["dpn_do"],
            )
        )

    def _sync_reporting_tasks(self, accident: Accident) -> None:
        from moduly.kniha_urazu.sluzby.accident_reporting_task_service import (
            accident_reporting_task_service,
        )

        accident_reporting_task_service.sync_for_accident(accident)

    def _load_investigation_saved_data(self, accident_id: int) -> dict:
        from moduly.kniha_urazu.sluzby.investigation_service import investigation_service

        investigation = investigation_service.get_or_create(accident_id)
        raw = getattr(investigation, "zajisteni_dukazu_json", "") or ""
        if not str(raw).strip():
            return {}
        try:
            data = json.loads(raw)
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    def _sync_dpn_investigation_json(
        self,
        accident: Accident,
        dpn_record_update=None,
        dpn_care_return=None,
        dpn_employer_responsibility=None,
    ) -> None:
        from moduly.kniha_urazu.sluzby.investigation_service import investigation_service

        if accident is None or getattr(accident, "id", None) is None:
            return
        current = self._load_investigation_saved_data(accident.id)
        updated = apply_dpn_record_update_to_saved_data(
            current,
            accident=accident,
            ui_state=dpn_record_update,
        )
        updated = apply_dpn_care_return_to_saved_data(
            updated,
            accident=accident,
            ui_state=dpn_care_return,
        )
        updated = apply_dpn_employer_responsibility_to_saved_data(
            updated,
            accident=accident,
            ui_state=dpn_employer_responsibility,
        )
        if updated == current:
            return
        investigation_service.save_zajisteni_dukazu(
            accident.id,
            json.dumps(updated, ensure_ascii=False),
        )

    def _stamp_combined_record_duty_generation(self, accident: Accident) -> None:
        """Označí nový úraz společnou povinností záznamu. Existující JSON nemění."""
        import json

        from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
            LEGACY_RECORD_DUTY_KEYS,
            RECORD_DUTY_GENERATION_COMBINED,
            RECORD_DUTY_GENERATION_KEY,
            collect_obligation_rows_from_saved_data,
            obligation_key_from_row,
        )
        from moduly.kniha_urazu.sluzby.investigation_service import investigation_service

        if accident is None or getattr(accident, "id", None) is None:
            return

        investigation = investigation_service.get_or_create(accident.id)
        raw = getattr(investigation, "zajisteni_dukazu_json", "") or ""
        try:
            data = json.loads(raw) if raw.strip() else {}
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        if str(data.get(RECORD_DUTY_GENERATION_KEY) or "").strip():
            return
        keys = {
            obligation_key_from_row(row)
            for row in collect_obligation_rows_from_saved_data(data)
        }
        if keys & LEGACY_RECORD_DUTY_KEYS:
            return
        data[RECORD_DUTY_GENERATION_KEY] = RECORD_DUTY_GENERATION_COMBINED
        investigation_service.save_zajisteni_dukazu(
            accident.id,
            json.dumps(data, ensure_ascii=False),
        )

    def should_create_verify_kind_task(
        self,
        accident: Accident,
        *,
        today: date | None = None,
    ) -> bool:
        """Úkol jen pro úraz s DPN do 3 dnů, bez závažného/smrtelného a bez zpoždění 4+ dní."""
        if is_serious_accident(accident) or is_fatal_accident(accident):
            return False
        if not is_dpn_up_to_3_kind(getattr(accident, "druh_urazu", "") or ""):
            return False
        if not has_pn(accident):
            return False
        if accident.accident_date is None:
            return True
        reference = today or aktualni_den()
        delay_days = (reference - accident.accident_date).days
        return delay_days <= VERIFY_KIND_TASK_MAX_RECORDING_DELAY_DAYS

    def should_resolve_verify_kind_task(self, accident: Accident) -> bool:
        """Dokončit úkol při změně druhu na >3 dny / závažný / smrtelný (bez čekání na DPN do)."""
        druh = getattr(accident, "druh_urazu", "") or ""
        if is_dpn_over_3_kind(druh):
            return True
        if is_serious_accident(accident) or is_fatal_accident(accident):
            return True
        return False

    def confirmed_short_closed_dpn(
        self,
        accident: Accident,
        *,
        today: date | None = None,
    ) -> bool:
        """Ukončená DPN trvá 1–3 kalendářní dny a druh úrazu tomu odpovídá.

        Neplatný interval, budoucí konec, chybějící datum nebo jiný druh
        úkol nedokončí. Druh úrazu se tu nemění.
        """
        if accident is None:
            return False
        if self.should_resolve_verify_kind_task(accident):
            return False
        druh = getattr(accident, "druh_urazu", "") or ""
        if not is_dpn_up_to_3_kind(druh):
            return False
        dpn_od = getattr(accident, "dpn_od", None)
        dpn_do = getattr(accident, "dpn_do", None)
        if dpn_od is None or dpn_do is None:
            return False
        if is_dpn_end_before_start(dpn_od, dpn_do):
            return False
        if is_dpn_end_in_future(dpn_do, today=today):
            return False
        if is_dpn_start_before_accident(dpn_od, getattr(accident, "accident_date", None)):
            return False
        rozhodny = today or aktualni_den()
        duvody, delka, probiha = self._duvody_overeni(accident, rozhodny)
        if duvody.nesoulad or duvody.neuplne_udaje or probiha:
            return False
        if delka is None or delka < 1 or delka > 3:
            return False
        if is_dpn_kind_mismatch(druh, delka):
            return False
        return True

    def complete_active_verify_tasks_for_confirmed_short_dpn(self) -> int:
        """Dokončí aktivní úkoly ověření druhu, kde krátká DPN už prokazatelně skončila.

        Dokončené a zrušené úkoly nechá být. Druh úrazu, data DPN ani
        uzavření případu nemění. Opakované spuštění už nic nezapíše.
        """
        from moduly.ukoly.sluzby.task_service import task_service

        updated = 0
        for task in task_service.get_all_tasks():
            if task.completed or task.canceled:
                continue
            if (task.source_module or "") != ENTITY_ACCIDENT:
                continue
            if not is_verify_accident_kind_task_title(task.title or ""):
                continue
            if task.source_record_id is None:
                continue
            accident = self.get_by_id(task.source_record_id)
            if accident is None or not self.confirmed_short_closed_dpn(accident):
                continue
            task_service.mark_completed(task.id)
            updated += 1
        return updated

    def _create_verify_kind_task(self, accident: Accident) -> None:
        if not self.should_create_verify_kind_task(accident):
            return

        from moduly.ukoly.sluzby.task_service import task_service

        number = (accident.number or "").strip() or self._make_number(accident.id, accident.year)
        task_service.create_task(
            title=verify_accident_kind_task_title(number),
            description=TEXT_UKOLU_OVERENI_DRUHU,
            due_date=self._preventivni_termin(accident),
            workplace_id=accident.workplace_id,
            source_module=ENTITY_ACCIDENT,
            source_record_id=accident.id,
            requires_verification=False,
        )

    def synchronizovat_ukoly_overeni_druhu(self, *, rozhodny_den: date | None = None) -> int:
        """Doplní úkoly podle uložených období k rozhodnému dni.

        Volá se při startu, aby probíhající DPN nebo hospitalizace
        překročily hranici i bez otevření editoru. Druh úrazu ani
        administrativní uzavření úrazu nemění.
        """
        rozhodny = rozhodny_den or aktualni_den()
        zmeneno = 0
        for accident in self.repository.get_all():
            pred = self._stav_ukolu_overeni(accident.id)
            self._sync_verify_kind_task(
                accident,
                dpn_end_changed=False,
                rozhodny_den=rozhodny,
            )
            if self._stav_ukolu_overeni(accident.id) != pred:
                zmeneno += 1
        return zmeneno

    def _sync_verify_kind_task(
        self,
        accident: Accident,
        *,
        dpn_end_changed: bool = False,
        rozhodny_den: date | None = None,
    ) -> None:
        """Dokončí nebo znovu otevře stejný úkol podle druhu a délky DPN.

        Skutečný nesoulad platí i pro úraz pouze s prvotní DPN.
        Preventivní úkol bez nesouladu se dál zakládá jen v okně zápisu.
        """
        if accident is None or getattr(accident, "id", None) is None:
            return
        rozhodny = rozhodny_den or aktualni_den()
        if is_serious_accident(accident) or is_fatal_accident(accident):
            self._complete_open_verify_kind_task(accident.id)
            return
        duvody, _, _ = self._duvody_overeni(accident, rozhodny)
        if duvody.nesoulad:
            self._zajistit_aktivni_ukol(accident, duvody, rozhodny)
            return
        if duvody.neuplne_udaje:
            return
        if self.should_resolve_verify_kind_task(accident) or self.confirmed_short_closed_dpn(
            accident,
            today=rozhodny,
        ):
            self._complete_open_verify_kind_task(accident.id)
            return
        if self.should_create_verify_kind_task(accident, today=rozhodny):
            self._vratit_do_preventivniho_rezimu(
                accident,
                dpn_end_changed=dpn_end_changed,
            )
            return
        self._dokoncit_bez_duvodu_k_overeni(accident.id)

    def _duvody_overeni(
        self,
        accident: Accident,
        rozhodny: date,
    ) -> tuple[DuvodyOvereniDruhu, int | None, bool]:
        dpn, hospitalizace = self._prehledy_obdobi(accident, rozhodny)
        ma_dpn = bool(dpn.obdobi or dpn.neplatna_obdobi)
        duvody = duvody_overeni_druhu(
            druh_urazu=getattr(accident, "druh_urazu", "") or "",
            accident_date=getattr(accident, "accident_date", None),
            celkova_delka_dpn=dpn.celkova_delka_k_rozhodnemu_dni,
            ma_dpn=ma_dpn,
            nejdelsi_hospitalizace=hospitalizace.nejdelsi_souvisla_delka_k_rozhodnemu_dni,
            hospitalizace_ma_obdobi=bool(hospitalizace.obdobi),
            stav_hospitalizace=getattr(accident, "stav_hospitalizace", None),
            hospitalizace_neplatna=bool(
                hospitalizace.neplatna_obdobi or hospitalizace.prekryv
            ),
        )
        return duvody, dpn.celkova_delka_k_rozhodnemu_dni, bool(dpn.probihajici)

    def _prehledy_obdobi(self, accident: Accident, rozhodny: date):
        from moduly.kniha_urazu.sluzby.accident_episode_service import (
            accident_episode_service,
        )

        return (
            accident_episode_service.nacist_dpn(accident.id, rozhodny_den=rozhodny),
            accident_episode_service.nacist_hospitalizaci(
                accident.id,
                rozhodny_den=rozhodny,
            ),
        )

    def _popis_overeni(self, accident: Accident, duvody: DuvodyOvereniDruhu) -> str:
        if not duvody.texty:
            return TEXT_UKOLU_OVERENI_DRUHU
        duvody_text = "\n".join(f"- {text}" for text in duvody.texty)
        return f"{TEXT_UKOLU_OVERENI_DRUHU}\n\n{ZNACKA_DUVODU_OVERENI}\n{duvody_text}"

    def _zajistit_aktivni_ukol(
        self,
        accident: Accident,
        duvody: DuvodyOvereniDruhu,
        rozhodny: date,
    ) -> None:
        """Jeden úkol. Nový nesoulad dostane termín a vysokou prioritu, trvající ne."""
        from moduly.ukoly.sluzby.task_service import task_service

        task = self._find_open_verify_kind_task(accident.id)
        if task is None:
            task = self._find_completed_verify_kind_task(accident.id)
        if task is None:
            task = self._find_canceled_verify_kind_task(accident.id)
        if task is None:
            self._zalozit_ukol_nesouladu(accident, duvody, rozhodny)
            return
        novy_nesoulad = ZNACKA_DUVODU_OVERENI not in (task.description or "")
        if task.completed or task.canceled:
            task_service.reopen_task(task.id)
            task = self._find_open_verify_kind_task(accident.id)
            if task is None:
                return
        popis = self._popis_overeni(accident, duvody)
        zmena = False
        if novy_nesoulad:
            termin = add_czech_workdays(rozhodny, 1)
            if task.due_date != termin:
                task.due_date = termin
                zmena = True
            if task.priority != PRIORITA_NESOULADU_DRUHU:
                task.priority = PRIORITA_NESOULADU_DRUHU
                zmena = True
        if (task.description or "") != popis:
            task.description = popis
            zmena = True
        if zmena:
            task_service.repository.update(task)

    def _zalozit_ukol_nesouladu(
        self,
        accident: Accident,
        duvody: DuvodyOvereniDruhu,
        rozhodny: date,
    ) -> None:
        from moduly.ukoly.sluzby.task_service import task_service

        number = (accident.number or "").strip() or self._make_number(accident.id, accident.year)
        task_service.create_task(
            title=verify_accident_kind_task_title(number),
            description=self._popis_overeni(accident, duvody),
            priority=PRIORITA_NESOULADU_DRUHU,
            due_date=add_czech_workdays(rozhodny, 1),
            workplace_id=accident.workplace_id,
            source_module=ENTITY_ACCIDENT,
            source_record_id=accident.id,
            requires_verification=False,
        )

    def _stav_ukolu_overeni(self, accident_id: int) -> tuple:
        task = self._find_open_verify_kind_task(accident_id)
        if task is None:
            dokonceny = self._find_completed_verify_kind_task(accident_id)
            if dokonceny is None:
                return (0, False, "")
            return (dokonceny.id or 0, True, dokonceny.description or "")
        return (task.id or 0, False, task.description or "")

    def _find_canceled_verify_kind_task(self, accident_id: int):
        for task in self._verify_kind_tasks(accident_id):
            if task.canceled and not task.completed:
                return task
        return None

    def _complete_open_verify_kind_task(self, accident_id: int) -> None:
        from moduly.ukoly.sluzby.task_service import task_service

        open_task = self._find_open_verify_kind_task(accident_id)
        if open_task is None:
            return
        task_service.mark_completed(open_task.id)
        self._smazat_duvody_z_dokonceneho_ukolu(accident_id)

    def _smazat_duvody_z_dokonceneho_ukolu(self, accident_id: int) -> None:
        """Po odstranění nesouladu už popis není důkazem trvajícího nesouladu."""
        from moduly.ukoly.sluzby.task_service import task_service

        task = self._find_completed_verify_kind_task(accident_id)
        if task is None or ZNACKA_DUVODU_OVERENI not in (task.description or ""):
            return
        task.description = TEXT_UKOLU_OVERENI_DRUHU
        task_service.repository.update(task)

    def _preventivni_termin(self, accident: Accident) -> date:
        base = accident.accident_date or aktualni_den()
        return base + timedelta(days=5)

    def _vratit_do_preventivniho_rezimu(
        self,
        accident: Accident,
        *,
        dpn_end_changed: bool,
    ) -> None:
        """Po nesouladu vrátí původní termín a prioritu. Ruční prioritu preventivy nechá."""
        from moduly.ukoly.sluzby.task_service import task_service

        task = self._find_open_verify_kind_task(accident.id)
        if task is None:
            task = self._find_completed_verify_kind_task(accident.id)
        if task is None:
            task = self._find_canceled_verify_kind_task(accident.id)
        if task is None:
            return
        opousti_nesoulad = ZNACKA_DUVODU_OVERENI in (task.description or "")
        if task.completed or task.canceled:
            if task.canceled and not opousti_nesoulad:
                return
            if not opousti_nesoulad and not dpn_end_changed:
                return
            task_service.reopen_task(task.id)
            task = self._find_open_verify_kind_task(accident.id)
            if task is None:
                return
        if opousti_nesoulad:
            self._nastavit_preventivni_rezim(task, accident)

    def _nastavit_preventivni_rezim(self, task, accident: Accident) -> None:
        from moduly.ukoly.sluzby.task_service import task_service

        termin = self._preventivni_termin(accident)
        zmena = False
        if task.priority != "Normální":
            task.priority = "Normální"
            zmena = True
        if task.due_date != termin:
            task.due_date = termin
            zmena = True
        if (task.description or "") != TEXT_UKOLU_OVERENI_DRUHU:
            task.description = TEXT_UKOLU_OVERENI_DRUHU
            zmena = True
        if zmena:
            task_service.repository.update(task)

    def _dokoncit_bez_duvodu_k_overeni(self, accident_id: int) -> None:
        """Bez nesouladu a bez preventivního důvodu probíhající DPN úkol nenechá."""
        if self._find_open_verify_kind_task(accident_id) is not None:
            self._complete_open_verify_kind_task(accident_id)
            return
        self._smazat_duvody_z_dokonceneho_ukolu(accident_id)

    def _find_completed_verify_kind_task(self, accident_id: int):
        completed = [
            task
            for task in self._verify_kind_tasks(accident_id)
            if task.completed and not task.canceled
        ]
        if not completed:
            return None
        return min(completed, key=lambda task: task.id or 0)

    def _verify_kind_tasks(self, accident_id: int):
        from moduly.ukoly.sluzby.task_service import task_service

        return [
            task
            for task in task_service.repository.list_by_source(
                source_module=ENTITY_ACCIDENT,
                source_record_id=accident_id,
            )
            if is_verify_accident_kind_task_title(task.title)
        ]

    def _find_open_verify_kind_task(self, accident_id: int):
        for task in self._verify_kind_tasks(accident_id):
            if task.completed or task.canceled:
                continue
            return task
        return None

    def _dopln_cz_isco_z_druhu_prace(self, data: dict) -> None:
        from moduly.kniha_urazu.sluzby.cz_isco_urazu import doplnit_cz_isco_do_dat_urazu

        doplnit_cz_isco_do_dat_urazu(data)

    def _normalizovat_dobu_smeny(self, data: dict) -> None:
        if "doba_od_zacatku_smeny" not in data:
            return
        from moduly.kniha_urazu.sluzby.doba_od_zacatku_smeny import (
            doba_od_zacatku_smeny_nebo_prazdna,
        )

        data["doba_od_zacatku_smeny"] = doba_od_zacatku_smeny_nebo_prazdna(
            data.get("doba_od_zacatku_smeny")
        )

    def _sync_legacy_fields(self, data: dict) -> None:
        """
        Vyplní starší sloupce, které v testovací DB vznikly jako NOT NULL.
        """
        full_name = (data.get("jmeno_prijmeni") or "").strip()
        parts = full_name.split()

        if len(parts) >= 2:
            first_name = " ".join(parts[:-1])
            last_name = parts[-1]
        else:
            first_name = ""
            last_name = full_name

        data.setdefault("employee_first_name", first_name)
        data.setdefault("employee_last_name", last_name)
        data.setdefault("employee_personal_number", data.get("osobni_cislo") or "")
        data.setdefault("injury_type", data.get("druh_zraneni") or "")
        data.setdefault("injured_body_part", data.get("zranena_cast_tela") or "")
        data.setdefault("description", data.get("popis_urazoveho_deje") or "")
        data.setdefault("measures_summary", data.get("opatreni") or "")

    def _enrich_workplace(self, data: dict):
        workplace_id = data.get("workplace_id")
        incoming_name = (
            str(data.get("workplace_name") or data.get("pracoviste") or "").strip()
        )

        if workplace_id:
            workplace = settings_service.get_workplace_by_id(workplace_id)
            workplace_name = workplace.name if workplace else incoming_name
            data["workplace_id"] = workplace_id
            data["workplace_name"] = workplace_name
            if workplace_name and not str(data.get("pracoviste") or "").strip():
                data["pracoviste"] = workplace_name
            return

        # Vlastní text mimo číselník – uložit jen na úraz, nepřidávat do nastavení.
        data["workplace_id"] = None
        data["workplace_name"] = incoming_name
        if incoming_name and not str(data.get("pracoviste") or "").strip():
            data["pracoviste"] = incoming_name

    def _make_number(self, accident_id: int, year: int) -> str:
        return f"{accident_id}/{year}"


accident_service = AccidentService()
