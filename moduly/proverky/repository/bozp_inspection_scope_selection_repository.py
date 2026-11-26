import json
from datetime import datetime

from sqlalchemy import select

from core.database.session import get_session
from moduly.proverky.modely.bozp_inspection_scope_selection import (
    BozpInspectionScopeSelection,
)


class BozpInspectionScopeSelectionRepository:
    def get_payload(self, inspection_id: int) -> dict | None:
        with get_session() as session:
            row = session.scalar(
                select(BozpInspectionScopeSelection).where(
                    BozpInspectionScopeSelection.inspection_id == int(inspection_id)
                )
            )
            if row is None or not str(row.payload_json or "").strip():
                return None
            payload = json.loads(row.payload_json)
            return payload if isinstance(payload, dict) else None

    def upsert(self, inspection_id: int, payload: dict) -> None:
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        with get_session() as session:
            row = session.scalar(
                select(BozpInspectionScopeSelection).where(
                    BozpInspectionScopeSelection.inspection_id == int(inspection_id)
                )
            )
            if row is None:
                session.add(
                    BozpInspectionScopeSelection(
                        inspection_id=int(inspection_id),
                        payload_json=encoded,
                        updated_at=datetime.now(),
                    )
                )
            else:
                row.payload_json = encoded
                row.updated_at = datetime.now()
            session.commit()

    def delete_for_inspection(self, inspection_id: int) -> None:
        with get_session() as session:
            row = session.scalar(
                select(BozpInspectionScopeSelection).where(
                    BozpInspectionScopeSelection.inspection_id == int(inspection_id)
                )
            )
            if row is None:
                return
            session.delete(row)
            session.commit()
