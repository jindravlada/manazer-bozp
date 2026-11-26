from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.database.session import get_session, open_session
from moduly.proverky.modely.bozp_inspection_methodology_snapshot import (
    BozpInspectionMethodologySnapshot,
)


class BozpInspectionMethodologySnapshotRepository:
    def get_for_inspection(
        self,
        inspection_id: int,
        *,
        session: Session | None = None,
    ) -> BozpInspectionMethodologySnapshot | None:
        with open_session(session) as (current, owns):
            row = current.scalar(
                select(BozpInspectionMethodologySnapshot).where(
                    BozpInspectionMethodologySnapshot.inspection_id == inspection_id
                )
            )
            if row is not None and owns:
                current.expunge(row)
            return row

    def inspection_ids(self) -> set[int]:
        with get_session() as session:
            rows = session.scalars(select(BozpInspectionMethodologySnapshot.inspection_id))
            return {int(value) for value in rows}

    def insert_if_absent(
        self,
        *,
        inspection_id: int,
        payload_json: str,
        content_hash: str,
    ) -> bool:
        """Vrátí True, když řádek vznikl. Existující snímek se nepřepisuje."""
        with get_session() as session:
            existing = session.scalar(
                select(BozpInspectionMethodologySnapshot.id).where(
                    BozpInspectionMethodologySnapshot.inspection_id == inspection_id
                )
            )
            if existing is not None:
                return False
            session.add(
                BozpInspectionMethodologySnapshot(
                    inspection_id=inspection_id,
                    payload_json=payload_json,
                    content_hash=content_hash,
                    created_at=datetime.now(),
                )
            )
            session.commit()
            return True

    def delete_for_inspection(self, inspection_id: int) -> None:
        with get_session() as session:
            row = session.scalar(
                select(BozpInspectionMethodologySnapshot).where(
                    BozpInspectionMethodologySnapshot.inspection_id == inspection_id
                )
            )
            if row is None:
                return
            session.delete(row)
            session.commit()
