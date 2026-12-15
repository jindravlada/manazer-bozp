import json
from datetime import date, datetime

from sqlalchemy import select

from core.database.session import transaction
from core.shared.constants import ENTITY_MU_INVESTIGATION
from core.shared.sluzby.finding_service import finding_service
from moduly.nastaveni.sluzby.settings_service import settings_service
from moduly.vysetrovani_mu.constants import (
    DEFAULT_EVENT_CHARACTER,
    DEFAULT_MU_STATUS,
    DEFAULT_SOURCE_TYPE,
    MU_STATUS_DOKONCENO,
    MU_STATUS_PROBIHA,
    VALID_MU_STATUSES,
)
from moduly.vysetrovani_mu.modely.mu_investigation import MuInvestigation
from moduly.vysetrovani_mu.repository.mu_investigation_repository import MuInvestigationRepository
from moduly.vysetrovani_mu.sluzby.mu_number_utils import mu_number_sort_key

_OZNAMENI_FIELDS = (
    "oznameni_kdo",
    "oznameni_komu",
    "oznameni_datum",
    "oznameni_cas",
    "oznameni_bezodkladne",
    "oznameni_duvod_pozde",
    "oznameni_popis",
    "opatreni_prvni_pomoc",
    "opatreni_zzs",
    "opatreni_policie",
    "opatreni_hzs",
    "opatreni_zastavena_cinnost",
    "opatreni_zajisteno_misto",
    "opatreni_zabraneno_manipulaci",
    "opatreni_informovan_nadrizeny",
    "opatreni_informovan_bozp",
    "oznameni_bozp_datum",
    "oznameni_bozp_cas",
    "opatreni_informovany_dalsi",
    "dalsi_postup",
    "dalsi_postup_jiny",
)

MISSING_CLOSURE_DATE = "Chybí datum uzavření."
MISSING_CLOSURE_PERSON = "Chybí osoba, která vyšetřování uzavřela."
MISSING_CLOSURE_SUMMARY = "Chybí závěrečné shrnutí."
STATUS_CLOSE_FORBIDDEN = (
    "Stav Dokončeno lze nastavit pouze uzavřením vyšetřování."
)
STATUS_REOPEN_FORBIDDEN = (
    "Dokončené vyšetřování lze znovu otevřít pouze tlačítkem "
    "Znovu otevřít vyšetřování."
)
REOPEN_REQUIRES_CLOSED = "Znovu otevřít lze pouze dokončené vyšetřování."
INVESTIGATION_NOT_FOUND = "Vyšetřování nebylo nalezeno."


class InvestigationStatusError(ValueError):
    def __init__(self, message: str, missing: list[str] | None = None):
        super().__init__(message)
        self.missing = list(missing or [])


class MuInvestigationService:
    def __init__(self):
        self.repository = MuInvestigationRepository()

    def get_all(self) -> list[MuInvestigation]:
        investigations = self.repository.get_all()
        return sorted(
            investigations,
            key=lambda investigation: mu_number_sort_key(investigation.number or ""),
            reverse=True,
        )

    def get_by_id(self, investigation_id: int) -> MuInvestigation | None:
        return self.repository.get_by_id(investigation_id)

    def find_by_source(self, source_type: str, source_id: int | None) -> MuInvestigation | None:
        if not source_type or isinstance(source_id, bool) or not isinstance(source_id, int) or source_id <= 0:
            return None
        return self.repository.find_by_source(source_type.strip(), source_id)

    def list_by_source(self, source_type: str, source_id: int | None) -> list[MuInvestigation]:
        if not source_type or isinstance(source_id, bool) or not isinstance(source_id, int) or source_id <= 0:
            return []
        return self.repository.list_by_source(source_type.strip(), source_id)

    def create_investigation(
        self,
        title: str = "",
        event_character: str = "",
        source_type: str = "",
        source_id: int | None = None,
        source_label: str = "",
        started_at: date | None = None,
        status: str = DEFAULT_MU_STATUS,
        lead_thp_worker_id: int | None = None,
        lead_thp_worker_name: str = "",
        short_description: str = "",
        conclusion: str = "",
        ohledani_mista_json: str = "",
        zajisteni_dukazu_json: str = "",
        svedci_json: str = "",
        casova_osa_json: str = "",
        dodrzovani_predpisu_json: str = "",
        kontrola_souladu_json: str = "",
        zaver_json: str = "",
        ishikawa_json: str = "",
        **kwargs,
    ) -> MuInvestigation:
        if status not in VALID_MU_STATUSES:
            raise ValueError(f"Neplatný stav vyšetřování: {status}")
        if status == MU_STATUS_DOKONCENO:
            raise InvestigationStatusError(STATUS_CLOSE_FORBIDDEN)

        investigation = MuInvestigation(
            title=title.strip(),
            event_character=event_character.strip(),
            source_type=source_type.strip(),
            source_id=source_id,
            source_label=source_label.strip(),
            started_at=started_at,
            status=status,
            lead_thp_worker_id=lead_thp_worker_id,
            lead_thp_worker_name=lead_thp_worker_name.strip() or self.resolve_lead_thp_worker_name(lead_thp_worker_id),
            short_description=short_description.strip(),
            conclusion=conclusion.strip(),
            ohledani_mista_json=ohledani_mista_json or "",
            zajisteni_dukazu_json=zajisteni_dukazu_json or "",
            svedci_json=svedci_json or "",
            casova_osa_json=casova_osa_json or "",
            dodrzovani_predpisu_json=dodrzovani_predpisu_json or "",
            kontrola_souladu_json=kontrola_souladu_json or "",
            zaver_json=zaver_json or "",
            ishikawa_json=ishikawa_json or "",
        )
        self._apply_oznameni_fields(investigation, kwargs)
        self._apply_event_origin_fields(investigation, kwargs, default_empty_time=True)
        saved = self.repository.add(investigation)
        saved.number = self._make_number(saved)
        return self.repository.update(saved)

    def update_investigation(
        self,
        investigation_id: int,
        title: str = "",
        event_character: str = "",
        source_type: str = "",
        source_id: int | None = None,
        source_label: str = "",
        started_at: date | None = None,
        status: str = DEFAULT_MU_STATUS,
        lead_thp_worker_id: int | None = None,
        lead_thp_worker_name: str = "",
        short_description: str = "",
        conclusion: str = "",
        ohledani_mista_json: str = "",
        zajisteni_dukazu_json: str = "",
        svedci_json: str = "",
        casova_osa_json: str = "",
        dodrzovani_predpisu_json: str = "",
        kontrola_souladu_json: str = "",
        zaver_json: str = "",
        ishikawa_json: str = "",
        **kwargs,
    ) -> MuInvestigation | None:
        investigation = self.repository.get_by_id(investigation_id)
        if investigation is None:
            return None

        if status not in VALID_MU_STATUSES:
            raise ValueError(f"Neplatný stav vyšetřování: {status}")
        self._reject_unapproved_status_change(investigation.status, status)

        investigation.title = title.strip()
        investigation.event_character = event_character.strip()
        investigation.source_type = source_type.strip()
        investigation.source_id = source_id
        investigation.source_label = source_label.strip()
        investigation.started_at = started_at
        investigation.status = status
        investigation.lead_thp_worker_id = lead_thp_worker_id
        investigation.lead_thp_worker_name = lead_thp_worker_name.strip() or self.resolve_lead_thp_worker_name(lead_thp_worker_id)
        investigation.short_description = short_description.strip()
        investigation.conclusion = conclusion.strip()
        investigation.ohledani_mista_json = ohledani_mista_json or ""
        investigation.zajisteni_dukazu_json = zajisteni_dukazu_json or ""
        investigation.svedci_json = svedci_json or ""
        investigation.casova_osa_json = casova_osa_json or ""
        investigation.dodrzovani_predpisu_json = dodrzovani_predpisu_json or ""
        investigation.kontrola_souladu_json = kontrola_souladu_json or ""
        investigation.zaver_json = zaver_json or ""
        investigation.ishikawa_json = ishikawa_json or ""
        self._apply_oznameni_fields(investigation, kwargs)
        self._apply_event_origin_fields(investigation, kwargs, default_empty_time=False)
        investigation.updated_at = datetime.now()

        return self.repository.update(investigation)

    def closure_missing(self, data: dict) -> list[str]:
        missing = []
        if not self._closure_date_present(data.get("zaver_json")):
            missing.append(MISSING_CLOSURE_DATE)
        if not self._closure_person(data.get("zaver_json")):
            missing.append(MISSING_CLOSURE_PERSON)
        if not str(data.get("conclusion") or "").strip():
            missing.append(MISSING_CLOSURE_SUMMARY)
        return missing

    def close_investigation(
        self,
        investigation_id: int | None,
        **data,
    ) -> MuInvestigation:
        """Uloží předaná data a stav Dokončeno v jedné transakci."""
        missing = self.closure_missing(data)
        if missing:
            raise InvestigationStatusError("\n".join(missing), missing)

        payload = dict(data)
        payload.pop("status", None)
        with transaction() as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            if not investigation_id:
                investigation = MuInvestigation()
                self._overlay(investigation, payload)
                investigation.status = MU_STATUS_DOKONCENO
                session.add(investigation)
                session.flush()
                investigation.number = self._make_number_in_session(session, investigation)
            else:
                investigation = session.get(MuInvestigation, investigation_id)
                if investigation is None:
                    raise InvestigationStatusError(INVESTIGATION_NOT_FOUND)
                self._overlay(investigation, payload)
                investigation.status = MU_STATUS_DOKONCENO
                investigation.updated_at = datetime.now()
            session.flush()
            session.refresh(investigation)
            session.expunge(investigation)
            return investigation

    def reopen_investigation(self, investigation_id: int) -> MuInvestigation:
        """Vrátí stav na Probíhá. Údaje o uzavření ani dokumenty nemění."""
        with transaction() as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            investigation = session.get(MuInvestigation, investigation_id)
            if investigation is None:
                raise InvestigationStatusError(INVESTIGATION_NOT_FOUND)
            if (investigation.status or "") != MU_STATUS_DOKONCENO:
                raise InvestigationStatusError(REOPEN_REQUIRES_CLOSED)
            investigation.status = MU_STATUS_PROBIHA
            investigation.updated_at = datetime.now()
            session.flush()
            session.refresh(investigation)
            session.expunge(investigation)
            return investigation

    def _apply_event_origin_fields(
        self,
        investigation: MuInvestigation,
        data: dict,
        *,
        default_empty_time: bool,
    ) -> None:
        if "event_date" in data:
            investigation.event_date = data["event_date"]
        if "event_time" in data:
            value = data["event_time"]
            investigation.event_time = value.strip() if isinstance(value, str) else ""
        elif default_empty_time:
            investigation.event_time = ""

    def _apply_oznameni_fields(self, investigation: MuInvestigation, data: dict) -> None:
        for key in _OZNAMENI_FIELDS:
            if key not in data:
                continue
            value = data[key]
            if key in ("oznameni_datum", "oznameni_bozp_datum"):
                setattr(investigation, key, value)
                continue
            if isinstance(value, str):
                setattr(investigation, key, value.strip())
            else:
                setattr(investigation, key, value or "")

    def delete_investigation(self, investigation_id: int) -> bool:
        finding_service.delete_for_entity(ENTITY_MU_INVESTIGATION, investigation_id)
        return self.repository.delete(investigation_id)

    def resolve_lead_thp_worker_name(self, worker_id: int | None) -> str:
        if not worker_id:
            return ""

        worker = settings_service.get_worker_by_id(worker_id)
        return worker.display_name if worker is not None else ""

    def _number_year(self, investigation: MuInvestigation) -> int:
        if investigation.started_at is not None:
            return investigation.started_at.year
        return date.today().year

    def _reject_unapproved_status_change(self, current: str, requested: str) -> None:
        current = (current or "").strip()
        requested = (requested or "").strip()
        if current == requested:
            return
        if requested == MU_STATUS_DOKONCENO:
            raise InvestigationStatusError(STATUS_CLOSE_FORBIDDEN)
        if current == MU_STATUS_DOKONCENO:
            raise InvestigationStatusError(STATUS_REOPEN_FORBIDDEN)

    def _overlay(self, investigation: MuInvestigation, data: dict) -> None:
        text_fields = (
            "title",
            "event_character",
            "source_type",
            "source_label",
            "short_description",
            "conclusion",
            "ohledani_mista_json",
            "zajisteni_dukazu_json",
            "svedci_json",
            "casova_osa_json",
            "dodrzovani_predpisu_json",
            "kontrola_souladu_json",
            "zaver_json",
            "ishikawa_json",
        )
        for key in text_fields:
            if key not in data:
                continue
            value = data.get(key)
            if key == "zaver_json" and isinstance(value, dict):
                value = json.dumps(value, ensure_ascii=False, default=_json_default)
            setattr(investigation, key, str(value or "").strip())
        for key in ("source_id", "lead_thp_worker_id", "started_at"):
            if key in data:
                setattr(investigation, key, data.get(key))
        if "lead_thp_worker_name" in data or "lead_thp_worker_id" in data:
            name = str(data.get("lead_thp_worker_name") or "").strip()
            if not name and data.get("lead_thp_worker_id"):
                name = self.resolve_lead_thp_worker_name(data.get("lead_thp_worker_id"))
            investigation.lead_thp_worker_name = name
        if "event_character" not in data and not investigation.event_character:
            investigation.event_character = DEFAULT_EVENT_CHARACTER
        if "source_type" not in data and not investigation.source_type:
            investigation.source_type = DEFAULT_SOURCE_TYPE
        self._apply_oznameni_fields(investigation, data)
        self._apply_event_origin_fields(investigation, data, default_empty_time=False)

    def _closure_payload(self, zaver_json) -> dict:
        if isinstance(zaver_json, dict):
            return zaver_json
        try:
            payload = json.loads(zaver_json or "{}")
        except (TypeError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def _closure_date_present(self, zaver_json: str | None) -> bool:
        value = self._closure_payload(zaver_json).get("uzavreni_datum")
        if value is None:
            return False
        if hasattr(value, "isoformat") and not isinstance(value, str):
            return True
        return bool(str(value).strip())

    def _closure_person(self, zaver_json: str | None) -> str:
        value = self._closure_payload(zaver_json).get("uzavreni_vedouci")
        return str(value or "").strip()

    def _make_number_in_session(self, session, investigation: MuInvestigation) -> str:
        year = self._number_year(investigation)
        max_sequence = 0
        numbers = session.scalars(select(MuInvestigation.number)).all()
        for number in numbers:
            max_sequence = max(max_sequence, self._parse_sequence(number or "", year))
        return f"MU-{max_sequence + 1}/{year}"

    def _make_number(self, investigation: MuInvestigation) -> str:
        year = self._number_year(investigation)
        sequence = self._next_sequence(year)
        return f"MU-{sequence}/{year}"

    def _next_sequence(self, year: int) -> int:
        max_sequence = 0
        for investigation in self.repository.get_all():
            if self._number_year(investigation) != year:
                continue
            max_sequence = max(max_sequence, self._parse_sequence(investigation.number, year))
        return max_sequence + 1

    def _parse_sequence(self, number: str, year: int) -> int:
        if not number:
            return 0

        prefix = "MU-"
        suffix = f"/{year}"
        if not number.startswith(prefix) or not number.endswith(suffix):
            return 0

        middle = number[len(prefix) : -len(suffix)]
        try:
            return int(middle)
        except ValueError:
            return 0


def _json_default(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    raise TypeError(f"Nelze uložit hodnotu typu {type(value).__name__}.")


mu_investigation_service = MuInvestigationService()
