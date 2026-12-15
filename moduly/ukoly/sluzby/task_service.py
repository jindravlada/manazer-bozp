from datetime import date, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from moduly.nastaveni.sluzby.settings_service import settings_service
from moduly.ukoly.constants import DEFAULT_TASK_TYPE, TASK_TYPE_INVESTIGATION_ACTION
from moduly.ukoly.modely.task import Task
from moduly.ukoly.repository.task_repository import TaskRepository

TASK_NOT_FOUND_MESSAGE = "Úkol nebyl nalezen."
TASK_COMPLETED_MESSAGE = "Dokončený úkol nelze smazat."
TASK_FINDING_MESSAGE = "Úkol je navázán na zjištění."
TASK_MU_MESSAGE = "Úkol je navázán na vyšetřování mimořádné události."
TASK_MEETING_MESSAGE = "Úkol je navázán na schůzku."
TASK_LEGAL_MESSAGE = "Úkol je navázán na právní požadavek."
TASK_ACCIDENT_MESSAGE = "Úkol je navázán na úraz."
TASK_RISK_REVIEW_MESSAGE = "Úkol je navázán na přezkum opatření rizika."
TASK_COORDINATION_MESSAGE = "Úkol je navázán na předání rizik v koordinaci BOZP."
TASK_YEARLY_PLAN_MESSAGE = "Úkol je uveden v ročním plánu."
TASK_PERIODIC_MESSAGE = "Úkol je uveden v periodické činnosti."
TASK_EXTERNAL_AUDIT_MESSAGE = "Úkol je navázán na zjištění externího auditu."
TASK_SETTLEMENT_MESSAGE = "Úkol je uveden v uloženém přehledu vypořádání."
TASK_ATTACHMENT_MESSAGE = "Úkol má přílohy."
TASK_ENTITY_LINK_MESSAGE = "Úkol má uloženou vazbu na jiný záznam."
TASK_OTHER_LINK_MESSAGE = "Úkol je navázán na jiný záznam."


class TaskDeleteBlocked(Exception):
    """Smazání úkolu není přípustné. ``reasons`` jsou konkrétní důvody."""

    def __init__(self, reasons: list[str]):
        self.reasons = list(reasons)
        super().__init__("\n".join(self.reasons))


class TaskReportingStateLocked(Exception):
    """Ruční změna stavu automatického úkolu z ohlašovacích povinností."""


class TaskService:
    def __init__(self):
        self.repository = TaskRepository()

    def get_all_tasks(self):
        return self.repository.get_all()

    def get_task_by_id(self, task_id: int, session: Session | None = None):
        return self.repository.get_by_id(task_id, session=session)

    def get_tasks_by_ids(self, task_ids: list[int] | tuple[int, ...]):
        return self.repository.get_by_ids(task_ids)

    def list_by_source(self, source_module: str, source_record_id: int):
        return self.repository.list_by_source(
            source_module=source_module,
            source_record_id=source_record_id,
        )

    def list_by_sources(
        self,
        source_module: str,
        source_record_ids: list[int] | tuple[int, ...],
    ):
        return self.repository.list_by_sources(
            source_module=source_module,
            source_record_ids=source_record_ids,
        )

    def find_open_investigation_action(
        self,
        investigation_id: int,
        title: str,
    ):
        from core.shared.constants import ENTITY_MU_INVESTIGATION

        return self.repository.find_open_by_source(
            source_module=ENTITY_MU_INVESTIGATION,
            source_record_id=investigation_id,
            task_type=TASK_TYPE_INVESTIGATION_ACTION,
            title=title.strip(),
        )

    def create_task(
        self,
        title: str,
        description: str = "",
        priority: str = "Normální",
        due_date: date | None = None,
        remind_from: date | None = None,
        responsible_person_id: int | None = None,
        workplace_id: int | None = None,
        completed: bool = False,
        completed_date: date | None = None,
        check_due_date: date | None = None,
        checked_date: date | None = None,
        checked_by_id: int | None = None,
        canceled: bool = False,
        note: str = "",
        source_module: str = "manual",
        source_record_id: int | None = None,
        task_type: str = DEFAULT_TASK_TYPE,
        source_check_code: str = "",
        requires_verification: bool | None = None,
        *,
        session: Session | None = None,
    ) -> Task:
        if requires_verification is None:
            if task_type == TASK_TYPE_INVESTIGATION_ACTION:
                requires_verification = False
            else:
                requires_verification = source_module != "manual"

        if completed and completed_date is None:
            completed_date = date.today()

        if completed and requires_verification and check_due_date is None:
            check_due_date = completed_date + timedelta(days=15)

        remind_from = self._normalized_remind_from(remind_from, due_date)

        task = Task(
            title=title,
            description=description,
            status="Aktivní",
            priority=priority,
            due_date=due_date,
            remind_from=remind_from,
            responsible_person_id=responsible_person_id,
            responsible_person=self._person_name(responsible_person_id, session=session),
            workplace_id=workplace_id,
            workplace_name=self._workplace_name(workplace_id, session=session),
            completed=completed,
            completed_date=completed_date,
            requires_verification=requires_verification,
            check_due_date=check_due_date if requires_verification else None,
            checked_date=checked_date if requires_verification else None,
            checked_by_id=checked_by_id if requires_verification else None,
            checked_by_name=(
                self._person_name(checked_by_id, session=session) if requires_verification else ""
            ),
            canceled=canceled,
            note=note,
            source_module=source_module,
            source_record_id=source_record_id,
            task_type=task_type,
            source_check_code=source_check_code,
        )
        self._sync_legacy_status(task)
        saved = self.repository.add(task, session=session)
        return saved

    def update_task(
        self,
        task_id: int,
        title: str,
        description: str = "",
        priority: str = "Normální",
        due_date: date | None = None,
        remind_from: date | None = None,
        responsible_person_id: int | None = None,
        workplace_id: int | None = None,
        completed: bool = False,
        completed_date: date | None = None,
        requires_verification: bool = False,
        check_due_date: date | None = None,
        checked_date: date | None = None,
        checked_by_id: int | None = None,
        canceled: bool = False,
        note: str = "",
        session: Session | None = None,
    ) -> Task | None:
        task = self.repository.get_by_id(task_id, session=session)
        if task is None:
            return None

        if self._is_reporting_obligation_task(task):
            self._reject_manual_reporting_state_change(
                task,
                title=title,
                due_date=due_date,
                completed=completed,
                completed_date=completed_date,
                requires_verification=requires_verification,
                check_due_date=check_due_date,
                checked_date=checked_date,
                checked_by_id=checked_by_id,
                canceled=canceled,
            )
            title = task.title
            description = task.description or ""
            due_date = task.due_date
            completed = bool(task.completed)
            completed_date = task.completed_date
            requires_verification = bool(task.requires_verification)
            check_due_date = task.check_due_date
            checked_date = task.checked_date
            checked_by_id = task.checked_by_id
            canceled = bool(task.canceled)

        if completed and completed_date is None:
            completed_date = date.today()

        if completed and requires_verification and check_due_date is None:
            check_due_date = completed_date + timedelta(days=15)

        remind_from = self._normalized_remind_from(remind_from, due_date)

        task.title = title
        task.description = description
        task.priority = priority
        task.due_date = due_date
        task.remind_from = remind_from
        task.responsible_person_id = responsible_person_id
        task.responsible_person = self._person_name(responsible_person_id, session=session)
        task.workplace_id = workplace_id
        task.workplace_name = self._workplace_name(workplace_id, session=session)
        task.completed = completed
        task.completed_date = completed_date if completed else None
        task.requires_verification = requires_verification
        task.check_due_date = check_due_date if requires_verification else None
        task.checked_date = checked_date if requires_verification else None
        task.checked_by_id = checked_by_id if requires_verification else None
        task.checked_by_name = (
            self._person_name(checked_by_id, session=session) if requires_verification else ""
        )
        task.canceled = canceled
        task.note = note
        self._sync_legacy_status(task)

        saved = self.repository.update(task, session=session)
        self._resolve_linked_finding(saved, session=session)
        return saved

    def apply_reporting_obligation_sync(
        self,
        task_id: int,
        *,
        title: str,
        description: str,
        due_date: date | None,
        completed: bool,
    ) -> Task | None:
        """Zapíše stav z Knihy úrazů. Poznámku a ostatní uživatelská pole nemění."""
        task = self.repository.get_by_id(task_id)
        if task is None:
            return None

        task.title = title
        task.description = description
        task.due_date = due_date
        task.completed = completed
        task.canceled = False
        task.requires_verification = False
        task.check_due_date = None
        task.checked_date = None
        task.checked_by_id = None
        task.checked_by_name = ""
        if completed:
            if task.completed_date is None:
                task.completed_date = date.today()
        else:
            task.completed_date = None
        self._sync_legacy_status(task)
        saved = self.repository.update(task)
        self._resolve_linked_finding(saved)
        return saved

    def _is_reporting_obligation_task(self, task: Task | None) -> bool:
        if task is None:
            return False
        from moduly.kniha_urazu.sluzby.accident_reporting_task_service import (
            is_accident_reporting_task_title,
        )

        return is_accident_reporting_task_title(task.title or "")

    def _reporting_lock_message(self) -> str:
        from moduly.kniha_urazu.sluzby.accident_reporting_task_service import (
            REPORTING_TASK_EDITOR_INFO,
        )

        return REPORTING_TASK_EDITOR_INFO

    def _reject_manual_reporting_state_change(
        self,
        task: Task,
        *,
        title: str,
        due_date: date | None,
        completed: bool,
        completed_date: date | None,
        requires_verification: bool,
        check_due_date: date | None,
        checked_date: date | None,
        checked_by_id: int | None,
        canceled: bool,
    ) -> None:
        incoming_completed_date = completed_date if completed else None
        stored_completed_date = task.completed_date if task.completed else None
        verification_changed = bool(requires_verification) != bool(task.requires_verification)
        if requires_verification and task.requires_verification:
            verification_changed = verification_changed or (
                check_due_date != task.check_due_date
                or checked_date != task.checked_date
                or checked_by_id != task.checked_by_id
            )
        changed = (
            (title or "").strip() != (task.title or "").strip()
            or due_date != task.due_date
            or bool(completed) != bool(task.completed)
            or incoming_completed_date != stored_completed_date
            or bool(canceled) != bool(task.canceled)
            or verification_changed
        )
        if changed:
            raise TaskReportingStateLocked(self._reporting_lock_message())

    @staticmethod
    def validate_remind_from(
        remind_from: date | None,
        due_date: date | None,
    ) -> str | None:
        """Vrátí chybovou hlášku, pokud je remind_from neplatné."""
        if remind_from is None or due_date is None:
            return None
        if remind_from > due_date:
            return "Připomenout od nemůže být později než termín splnění."
        return None

    @classmethod
    def _normalized_remind_from(
        cls,
        remind_from: date | None,
        due_date: date | None,
    ) -> date | None:
        error = cls.validate_remind_from(remind_from, due_date)
        if error:
            raise ValueError(error)
        return remind_from

    def mark_completed(self, task_id: int) -> bool:
        task = self.repository.get_by_id(task_id)
        if task is None:
            return False
        if self._is_reporting_obligation_task(task):
            raise TaskReportingStateLocked(self._reporting_lock_message())

        task.completed = True
        if task.completed_date is None:
            task.completed_date = date.today()

        if task.requires_verification and task.check_due_date is None:
            task.check_due_date = task.completed_date + timedelta(days=15)

        self._sync_legacy_status(task)
        saved = self.repository.update(task)
        self._resolve_linked_finding(saved)
        return True

    def reopen_task(self, task_id: int) -> bool:
        task = self.repository.get_by_id(task_id)
        if task is None:
            return False
        if self._is_reporting_obligation_task(task):
            raise TaskReportingStateLocked(self._reporting_lock_message())

        task.completed = False
        task.completed_date = None
        task.check_due_date = None
        task.checked_date = None
        task.checked_by_id = None
        task.checked_by_name = ""
        task.canceled = False
        self._sync_legacy_status(task)

        saved = self.repository.update(task)
        self._reopen_linked_finding(saved)
        return True

    def cancel_task(self, task_id: int) -> bool:
        task = self.repository.get_by_id(task_id)
        if task is None:
            return False
        if self._is_reporting_obligation_task(task):
            raise TaskReportingStateLocked(self._reporting_lock_message())

        task.canceled = True
        self._sync_legacy_status(task)
        self.repository.update(task)
        return True

    def deletion_reasons(self, task_id: int) -> list[str]:
        """Důvody, proč úkol smazat nelze. Prázdný seznam znamená, že smazat lze."""
        from core.database.session import transaction

        with transaction() as session:
            task = session.get(Task, int(task_id))
            return self._deletion_reasons(session, task)

    def delete_task(self, task_id: int) -> None:
        """Smaže jen nedokončený úkol bez vazeb. Kontrola i smazání jsou jedna transakce."""
        from core.database.session import transaction

        with transaction() as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            task = session.get(Task, int(task_id))
            reasons = self._deletion_reasons(session, task)
            if reasons:
                raise TaskDeleteBlocked(reasons)
            session.delete(task)
            session.flush()

    def _sync_legacy_status(self, task: Task) -> None:
        task.status = task.computed_status

    def _deletion_reasons(self, session: Session, task: Task | None) -> list[str]:
        if task is None or task.id is None:
            return [TASK_NOT_FOUND_MESSAGE]

        reasons: list[str] = []
        if self._is_reporting_obligation_task(task):
            reasons.append(self._reporting_lock_message())
        if task.completed:
            reasons.append(TASK_COMPLETED_MESSAGE)

        source_reason = self._source_link_reason(task)
        if source_reason is not None:
            reasons.append(source_reason)

        task_id = int(task.id)
        for message, present in (
            (TASK_FINDING_MESSAGE, self._finding_points_at(session, task_id)),
            (TASK_YEARLY_PLAN_MESSAGE, self._yearly_plan_points_at(session, task_id)),
            (TASK_PERIODIC_MESSAGE, self._periodic_points_at(session, task_id)),
            (TASK_COORDINATION_MESSAGE, self._coordination_points_at(session, task_id)),
            (TASK_EXTERNAL_AUDIT_MESSAGE, self._external_audit_points_at(session, task_id)),
            (TASK_SETTLEMENT_MESSAGE, self._settlement_points_at(session, task_id)),
            (TASK_ATTACHMENT_MESSAGE, self._attachment_points_at(session, task_id)),
            (TASK_ENTITY_LINK_MESSAGE, self._entity_link_points_at(session, task_id)),
        ):
            if present and message not in reasons:
                reasons.append(message)
        return reasons

    def _source_link_reason(self, task: Task) -> str | None:
        from core.shared.constants import (
            ENTITY_ACCIDENT,
            ENTITY_FINDING,
            ENTITY_LEGAL_REQUIREMENT,
            ENTITY_MEETING,
            ENTITY_MU_INVESTIGATION,
        )
        from moduly.koordinace_bozp.constants import ENTITY_COORDINATION_RISK_SUBMISSION
        from moduly.rizeni_rizik.constants import ENTITY_RISK_MEASURE_REVIEW

        module = (task.source_module or "").strip()
        check_code = (task.source_check_code or "").strip()
        if module in {"", "manual"} and task.source_record_id is None and not check_code:
            return None

        mapping = {
            ENTITY_FINDING: TASK_FINDING_MESSAGE,
            ENTITY_MU_INVESTIGATION: TASK_MU_MESSAGE,
            ENTITY_MEETING: TASK_MEETING_MESSAGE,
            ENTITY_LEGAL_REQUIREMENT: TASK_LEGAL_MESSAGE,
            ENTITY_ACCIDENT: TASK_ACCIDENT_MESSAGE,
            "uraz": TASK_ACCIDENT_MESSAGE,
            "kniha_urazu": TASK_ACCIDENT_MESSAGE,
            "kniha_urazu_opatreni": TASK_ACCIDENT_MESSAGE,
            ENTITY_RISK_MEASURE_REVIEW: TASK_RISK_REVIEW_MESSAGE,
            ENTITY_COORDINATION_RISK_SUBMISSION: TASK_COORDINATION_MESSAGE,
            "yearly_plan": TASK_YEARLY_PLAN_MESSAGE,
        }
        return mapping.get(module, TASK_OTHER_LINK_MESSAGE)

    def _row_exists(self, session: Session, statement) -> bool:
        return session.scalar(statement.limit(1)) is not None

    def _finding_points_at(self, session: Session, task_id: int) -> bool:
        from core.shared.modely.finding import Finding

        return self._row_exists(
            session,
            select(Finding.id).where(Finding.task_id == task_id),
        )

    def _yearly_plan_points_at(self, session: Session, task_id: int) -> bool:
        from moduly.rocni_plan.modely.yearly_plan_item import YearlyPlanItem
        from moduly.rocni_plan.modely.yearly_plan_occurrence import YearlyPlanOccurrence

        return self._row_exists(
            session,
            select(YearlyPlanItem.id).where(YearlyPlanItem.task_id == task_id),
        ) or self._row_exists(
            session,
            select(YearlyPlanOccurrence.id).where(YearlyPlanOccurrence.task_id == task_id),
        )

    def _periodic_points_at(self, session: Session, task_id: int) -> bool:
        from moduly.periodicke_cinnosti.modely.periodic_calendar_occurrence import (
            PeriodicCalendarOccurrence,
        )

        return self._row_exists(
            session,
            select(PeriodicCalendarOccurrence.id).where(
                PeriodicCalendarOccurrence.task_id == task_id
            ),
        )

    def _coordination_points_at(self, session: Session, task_id: int) -> bool:
        from moduly.koordinace_bozp.modely.coordination_employer_risk_submission import (
            CoordinationEmployerRiskSubmission,
        )

        return self._row_exists(
            session,
            select(CoordinationEmployerRiskSubmission.id).where(
                CoordinationEmployerRiskSubmission.task_id == task_id
            ),
        )

    def _external_audit_points_at(self, session: Session, task_id: int) -> bool:
        from moduly.externi_audity.modely import ExternalAuditFindingTaskLink

        return self._row_exists(
            session,
            select(ExternalAuditFindingTaskLink.id).where(
                ExternalAuditFindingTaskLink.task_id == task_id
            ),
        )

    def _settlement_points_at(self, session: Session, task_id: int) -> bool:
        from core.shared.modely.finding_settlement_overview import (
            FindingSettlementOverviewItem,
        )

        return self._row_exists(
            session,
            select(FindingSettlementOverviewItem.id).where(
                FindingSettlementOverviewItem.task_id == task_id
            ),
        )

    def _attachment_points_at(self, session: Session, task_id: int) -> bool:
        from core.models.attachment import Attachment
        from core.shared.constants import ENTITY_TASK

        return self._row_exists(
            session,
            select(Attachment.id).where(
                Attachment.entity_type == ENTITY_TASK,
                Attachment.entity_id == task_id,
            ),
        )

    def _entity_link_points_at(self, session: Session, task_id: int) -> bool:
        from core.shared.constants import ENTITY_TASK
        from core.shared.modely.entity_link import EntityLink

        return self._row_exists(
            session,
            select(EntityLink.id).where(
                or_(
                    and_(
                        EntityLink.source_type == ENTITY_TASK,
                        EntityLink.source_id == task_id,
                    ),
                    and_(
                        EntityLink.target_type == ENTITY_TASK,
                        EntityLink.target_id == task_id,
                    ),
                )
            ),
        )

    def _resolve_linked_finding(self, task: Task | None, session: Session | None = None) -> None:
        if task is None:
            return

        from core.shared.sluzby.finding_task_service import finding_task_service

        finding_task_service.resolve_finding_for_verified_task(task, session=session)

    def _reopen_linked_finding(self, task: Task | None) -> None:
        if task is None:
            return

        from core.shared.sluzby.finding_task_service import finding_task_service

        finding_task_service.reopen_finding_for_task(task)

    def _person_name(self, person_id: int | None, session: Session | None = None) -> str:
        if not person_id:
            return ""

        person = settings_service.get_worker_by_id(person_id, session=session)
        return person.display_name if person else ""

    def _workplace_name(self, workplace_id: int | None, session: Session | None = None) -> str:
        if not workplace_id:
            return ""

        workplace = settings_service.get_workplace_by_id(workplace_id, session=session)
        return workplace.name if workplace else ""


task_service = TaskService()
