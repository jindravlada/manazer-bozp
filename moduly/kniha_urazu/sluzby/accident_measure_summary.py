"""Počet neukončených nápravných opatření pracovních úrazů.

Počítají se jednotlivé úkoly, ne úrazy. Stejný úkol se započte jednou,
i když na něj vede víc vazeb. Existující úkoly se tu nemění.
"""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select

from core.database.session import get_session
from core.shared.constants import ENTITY_FINDING, ENTITY_MU_INVESTIGATION
from core.shared.modely.finding import Finding
from moduly.ukoly.constants import (
    TASK_STATUS_ACTIVE,
    TASK_STATUS_WAITING_CHECK,
    TASK_TYPE_CORRECTIVE,
)
from moduly.ukoly.modely.task import Task
from moduly.vysetrovani_mu.constants import SOURCE_TYPE_ACCIDENT
from moduly.vysetrovani_mu.modely.mu_investigation import MuInvestigation

# Starší evidence opatření v Knize úrazů. Automatické úkoly úrazu mají jiný zdroj.
LEGACY_ACCIDENT_MEASURE_SOURCE = "kniha_urazu_opatreni"

_UNFINISHED_STATUSES = (TASK_STATUS_ACTIVE, TASK_STATUS_WAITING_CHECK)


def count_unfinished_accident_measures(accident_ids: Iterable[int]) -> int:
    """Neukončená nápravná opatření úrazů z předaného seznamu."""
    ids = _positive_ids(accident_ids)
    if not ids:
        return 0

    with get_session() as session:
        task_ids = _legacy_measure_ids(session, ids)
        task_ids.update(_investigation_finding_measure_ids(session, ids))
        if not task_ids:
            return 0
        tasks = session.scalars(select(Task).where(Task.id.in_(task_ids))).all()
        return sum(1 for task in tasks if _is_unfinished_corrective_measure(task))


def _positive_ids(values: Iterable[int]) -> set[int]:
    found: set[int] = set()
    for value in values:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            continue
        found.add(value)
    return found


def _is_corrective_measure(task: Task) -> bool:
    task_type = str(getattr(task, "task_type", "") or "").strip()
    return task_type in ("", TASK_TYPE_CORRECTIVE)


def _is_unfinished_corrective_measure(task: Task) -> bool:
    if not _is_corrective_measure(task):
        return False
    return task.computed_status in _UNFINISHED_STATUSES


def _legacy_measure_ids(session, accident_ids: set[int]) -> set[int]:
    stmt = select(Task.id).where(
        Task.source_module == LEGACY_ACCIDENT_MEASURE_SOURCE,
        Task.source_record_id.in_(accident_ids),
    )
    return _positive_ids(session.scalars(stmt).all())


def _investigation_finding_measure_ids(session, accident_ids: set[int]) -> set[int]:
    investigation_ids = _positive_ids(
        session.scalars(
            select(MuInvestigation.id).where(
                MuInvestigation.source_type == SOURCE_TYPE_ACCIDENT,
                MuInvestigation.source_id.in_(accident_ids),
            )
        ).all()
    )
    if not investigation_ids:
        return set()

    findings = session.scalars(
        select(Finding).where(
            Finding.entity_type == ENTITY_MU_INVESTIGATION,
            Finding.entity_id.in_(investigation_ids),
        )
    ).all()
    finding_ids = _positive_ids(finding.id for finding in findings)
    task_ids = _positive_ids(
        finding.task_id for finding in findings if finding.task_id is not None
    )
    if finding_ids:
        linked = session.scalars(
            select(Task.id).where(
                Task.source_module == ENTITY_FINDING,
                Task.source_record_id.in_(finding_ids),
            )
        ).all()
        task_ids.update(_positive_ids(linked))
    return task_ids
