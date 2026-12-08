from datetime import date, datetime
from dataclasses import dataclass
import re

from core.shared.section_summary import (
    NOTES_MODE_SECTION_SUMMARY_V1,
    normalize_notes_mode,
)
from core.shared.constants import (
    ENTITY_PROVERKY,
    FINDING_STATUS_OTEVRENE,
    FINDING_STATUS_V_PROCESU,
    FINDING_STATUS_VYPORADANO,
)
from core.shared.modely.finding import Finding
from core.shared.sluzby.finding_service import finding_service
from core.shared.sluzby.control_result_service import control_result_service
from moduly.proverky.constants import (
    DEFAULT_INSPECTION_TYPE,
    INSPECTION_EXPECTED_END_BEFORE_START_MESSAGE,
    INSPECTION_INVALID_DATE_ORDER_MESSAGE,
    INSPECTION_SPIS_STATUSES,
    INSPECTION_STATUS_DOKONCENO,
    INSPECTION_STATUS_PLANOVANO,
    INSPECTION_STATUS_PROBIHA,
    INSPECTION_TYPES,
)
from moduly.proverky.modely.bozp_inspection import BozpInspection
from moduly.proverky.repository.bozp_inspection_repository import BozpInspectionRepository
from moduly.proverky.sluzby.bozp_inspection_commission_service import (
    bozp_inspection_commission_service,
)
from moduly.nastaveni.sluzby.settings_service import settings_service
from moduly.ukoly.modely.task import Task
from moduly.ukoly.sluzby.task_service import task_service

_OPEN_FINDING_STATUSES = frozenset(
    {
        FINDING_STATUS_OTEVRENE,
        FINDING_STATUS_V_PROCESU,
    }
)
_INSPECTION_NUMBER_RE = re.compile(r"^(\d+)/(\d+)$")


@dataclass(frozen=True)
class CompletionBlockers:
    open_findings: list[Finding]
    active_tasks: list[Task]

    def has_blockers(self) -> bool:
        return bool(self.open_findings or self.active_tasks)


class BozpInspectionService:
    def __init__(self):
        self.repository = BozpInspectionRepository()

    def get_all(self) -> list[BozpInspection]:
        return self.repository.get_all()

    def get_for_year(self, year: int) -> list[BozpInspection]:
        inspections = [
            inspection
            for inspection in self.get_all()
            if (
                inspection.inspection_date is not None
                and inspection.inspection_date.year == year
            )
            or (
                inspection.inspection_date is None
                and inspection.year == year
            )
        ]
        return sorted(
            inspections,
            key=lambda item: (
                item.planned_month if item.planned_month is not None else 99,
                item.inspection_date or date.max,
                item.id,
            ),
        )

    def get_by_id(self, inspection_id: int) -> BozpInspection | None:
        return self.repository.get_by_id(inspection_id)

    def create_inspection(self, **fields) -> BozpInspection:
        data = self._validated_fields(fields)
        if "notes_mode" not in data:
            data["notes_mode"] = NOTES_MODE_SECTION_SUMMARY_V1
        year = int(data["year"])
        number = self.allocate_number_for_year(year)
        if self._number_exists(number):
            raise ValueError(f"Číslo prověrky {number} už v roce {year} existuje.")
        data["number"] = number
        inspection = BozpInspection(**data)
        return self.repository.add(inspection)

    def update_inspection(self, inspection_id: int, **fields) -> BozpInspection | None:
        inspection = self.repository.get_by_id(inspection_id)
        if inspection is None:
            return None

        merged = {
            "year": inspection.year,
            "planned_month": inspection.planned_month,
            "inspection_date": inspection.inspection_date,
            "started_at": inspection.started_at,
            "finished_at": inspection.finished_at,
            "expected_end_date": inspection.expected_end_date,
            "inspection_type": inspection.inspection_type,
            "workplace_id": inspection.workplace_id,
            "workplace_name": inspection.workplace_name,
            "title": inspection.title,
            "silne_stranky": inspection.silne_stranky,
            "doporuceni_vedouciho": inspection.doporuceni_vedouciho,
            "notes_mode": getattr(inspection, "notes_mode", None),
        }
        merged.update(fields)
        data = self._validated_fields(merged)
        for key, value in data.items():
            setattr(inspection, key, value)
        inspection.updated_at = datetime.now()
        return self.repository.update(inspection)

    def delete_inspection(self, inspection_id: int) -> bool:
        finding_service.delete_for_entity(ENTITY_PROVERKY, inspection_id)
        control_result_service.delete_for_entity(ENTITY_PROVERKY, inspection_id)
        bozp_inspection_commission_service.delete_for_inspection(inspection_id)
        from moduly.proverky.sluzby.inspection_verification_service import (
            inspection_verification_service,
        )

        inspection_verification_service.repository.delete_for_inspection(inspection_id)
        from moduly.proverky.sluzby.inspection_section_summary_service import (
            inspection_section_summary_service,
        )

        inspection_section_summary_service.delete_for_inspection(inspection_id)
        from moduly.proverky.repository.bozp_inspection_methodology_snapshot_repository import (
            BozpInspectionMethodologySnapshotRepository,
        )

        BozpInspectionMethodologySnapshotRepository().delete_for_inspection(inspection_id)
        from moduly.proverky.repository.bozp_inspection_scope_selection_repository import (
            BozpInspectionScopeSelectionRepository,
        )

        BozpInspectionScopeSelectionRepository().delete_for_inspection(inspection_id)
        return self.repository.delete(inspection_id)

    def resolve_workplace_name(self, workplace_id: int | None) -> str:
        if not workplace_id:
            return ""

        workplace = settings_service.get_workplace_by_id(workplace_id)
        return workplace.name if workplace else ""

    def resolve_workplace_id_by_name(self, workplace_name: str) -> int | None:
        name = str(workplace_name or "").strip()
        if not name:
            return None

        for workplace in settings_service.get_workplaces(include_inactive=True):
            if workplace.name == name:
                return workplace.id
        return None

    def findings_count(self, inspection_id: int) -> int:
        return len(finding_service.get_for_entity(ENTITY_PROVERKY, inspection_id))

    def get_tasks_for_inspection(self, inspection_id: int) -> list[Task]:
        tasks: list[Task] = []
        seen_task_ids: set[int] = set()

        for finding in finding_service.get_for_entity(ENTITY_PROVERKY, inspection_id):
            task_id = finding.task_id
            if task_id is None or task_id in seen_task_ids:
                continue

            task = task_service.get_task_by_id(task_id)
            if task is None:
                continue

            tasks.append(task)
            seen_task_ids.add(task_id)

        return sorted(tasks, key=lambda item: (item.due_date or date.max, item.id))

    def get_completion_blockers(self, inspection_id: int) -> CompletionBlockers:
        open_findings = [
            finding
            for finding in finding_service.get_for_entity(ENTITY_PROVERKY, inspection_id)
            if finding.status != FINDING_STATUS_VYPORADANO
        ]
        active_tasks = [
            task
            for task in self.get_tasks_for_inspection(inspection_id)
            if task.computed_status not in {"Ukončeno", "Zrušeno"}
        ]
        return CompletionBlockers(open_findings=open_findings, active_tasks=active_tasks)

    def get_conclusion_summary(self, inspection_id: int) -> dict[str, int]:
        findings = finding_service.get_for_entity(ENTITY_PROVERKY, inspection_id)
        blockers = self.get_completion_blockers(inspection_id)
        tasks = self.get_tasks_for_inspection(inspection_id)
        return {
            "findings_total": len(findings),
            "findings_open": len(blockers.open_findings),
            "tasks_total": len(tasks),
            "tasks_active": len(blockers.active_tasks),
        }

    def finding_for_control_point(
        self,
        inspection_id: int,
        *,
        area_label: str,
        section_label: str,
        control_point_id: str,
    ) -> Finding | None:
        if not control_point_id:
            return None

        for finding in finding_service.get_for_entity(ENTITY_PROVERKY, inspection_id):
            if self._matches_control_point(
                finding,
                area_label=area_label,
                section_label=section_label,
                control_point_id=control_point_id,
            ):
                return finding
        return None

    def open_finding_for_control_point(
        self,
        inspection_id: int,
        *,
        area_label: str,
        section_label: str,
        control_point_id: str,
    ) -> Finding | None:
        finding = self.finding_for_control_point(
            inspection_id,
            area_label=area_label,
            section_label=section_label,
            control_point_id=control_point_id,
        )
        if finding is None or finding.status not in _OPEN_FINDING_STATUSES:
            return None
        return finding

    @staticmethod
    def _matches_control_point(
        finding: Finding,
        *,
        area_label: str,
        section_label: str,
        control_point_id: str,
    ) -> bool:
        return (
            str(finding.source_control_point_id or "").strip() == control_point_id
            and str(finding.source_area_label or "").strip() == area_label.strip()
            and str(finding.source_section_label or "").strip() == section_label.strip()
        )

    @staticmethod
    def derive_status(
        started_at: date | None,
        finished_at: date | None,
    ) -> str:
        if finished_at is not None:
            return INSPECTION_STATUS_DOKONCENO
        if started_at is not None:
            return INSPECTION_STATUS_PROBIHA
        return INSPECTION_STATUS_PLANOVANO

    def _validated_fields(self, fields: dict) -> dict:
        data = dict(fields)

        inspection_type = data.get("inspection_type", DEFAULT_INSPECTION_TYPE)
        if inspection_type not in INSPECTION_TYPES:
            raise ValueError(f"Neplatný typ prověrky: {inspection_type}")

        if data.get("year") is None:
            data["year"] = date.today().year

        workplace_id = data.get("workplace_id")
        if workplace_id is not None:
            data["workplace_id"] = int(workplace_id)
        else:
            data["workplace_id"] = None

        data["workplace_name"] = str(data.get("workplace_name") or "").strip()
        data["title"] = str(data.get("title") or "").strip()
        data["silne_stranky"] = str(data.get("silne_stranky") or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        data["doporuceni_vedouciho"] = str(data.get("doporuceni_vedouciho") or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        if "notes_mode" in data:
            data["notes_mode"] = normalize_notes_mode(data.get("notes_mode"))

        started_at = data.get("started_at")
        finished_at = data.get("finished_at")
        expected_end_date = data.get("expected_end_date")
        self.validate_date_order(started_at, finished_at)
        self.validate_expected_end(started_at, expected_end_date)
        status = self.derive_status(started_at, finished_at)
        if status not in INSPECTION_SPIS_STATUSES:
            raise ValueError(f"Neplatný stav prověrky: {status}")

        payload = {
            "year": data.get("year"),
            "planned_month": data.get("planned_month"),
            "inspection_date": data.get("inspection_date"),
            "started_at": started_at,
            "finished_at": finished_at,
            "expected_end_date": expected_end_date,
            "status": status,
            "inspection_type": inspection_type,
            "workplace_id": data.get("workplace_id"),
            "workplace_name": data["workplace_name"],
            "title": data["title"],
            "silne_stranky": data["silne_stranky"],
            "doporuceni_vedouciho": data["doporuceni_vedouciho"],
        }
        if "notes_mode" in data:
            payload["notes_mode"] = data["notes_mode"]
        return payload

    @staticmethod
    def validate_date_order(
        started_at: date | None,
        finished_at: date | None,
    ) -> None:
        if started_at is None or finished_at is None:
            return
        if finished_at < started_at:
            raise ValueError(INSPECTION_INVALID_DATE_ORDER_MESSAGE)

    @staticmethod
    def validate_expected_end(
        started_at: date | None,
        expected_end_date: date | None,
    ) -> None:
        if started_at is None or expected_end_date is None:
            return
        if expected_end_date < started_at:
            raise ValueError(INSPECTION_EXPECTED_END_BEFORE_START_MESSAGE)

    def allocate_number_for_year(self, year: int) -> str:
        """Další volné číslo `{pořadí}/{rok}` podle maxima v daném roce."""
        number_year = int(year)
        inspections = self.get_all()
        existing_numbers = {
            str(item.number or "").strip()
            for item in inspections
        }
        used_sequences: set[int] = set()
        for item in inspections:
            sequence = self._sequence_from_number(item.number, number_year)
            if sequence is not None:
                used_sequences.add(sequence)
        sequence = (max(used_sequences) + 1) if used_sequences else 1
        while True:
            number = f"{sequence}/{number_year}"
            if number not in existing_numbers:
                return number
            sequence += 1

    def _number_exists(self, number: str) -> bool:
        wanted = str(number or "").strip()
        return any(str(item.number or "").strip() == wanted for item in self.get_all())

    @staticmethod
    def _sequence_from_number(number: str | None, year: int) -> int | None:
        match = _INSPECTION_NUMBER_RE.fullmatch(str(number or "").strip())
        if match is None:
            return None
        if int(match.group(2)) != int(year):
            return None
        return int(match.group(1))


bozp_inspection_service = BozpInspectionService()
