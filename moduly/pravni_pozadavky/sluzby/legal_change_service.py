import hashlib
from datetime import date, datetime

from moduly.pravni_pozadavky.constants import VALID_CHANGE_TYPES
from moduly.pravni_pozadavky.modely.legal_change import LegalChange
from moduly.pravni_pozadavky.repository.legal_change_repository import LegalChangeRepository
from moduly.pravni_pozadavky.sluzby.legal_document_service import legal_document_service
from moduly.pravni_pozadavky.sluzby.legal_document_version_service import (
    legal_document_version_service,
)
from moduly.pravni_pozadavky.sluzby.legal_section_service import legal_section_service
from moduly.pravni_pozadavky.sluzby.legal_check_run_service import legal_check_run_service

_KEEP = object()


class LegalChangeService:
    def __init__(self):
        self.repository = LegalChangeRepository()

    def list_all(self, *, include_inactive: bool = False) -> list[LegalChange]:
        return self.repository.list_all(include_inactive=include_inactive)

    def list_by_document(
        self,
        document_id: int,
        *,
        include_inactive: bool = False,
    ) -> list[LegalChange]:
        return self.repository.list_by_document(
            document_id,
            include_inactive=include_inactive,
        )

    def list_by_version(
        self,
        version_id: int,
        *,
        include_inactive: bool = False,
    ) -> list[LegalChange]:
        return self.repository.list_by_version(
            version_id,
            include_inactive=include_inactive,
        )

    def list_by_section(
        self,
        section_id: int,
        *,
        include_inactive: bool = False,
    ) -> list[LegalChange]:
        return self.repository.list_by_section(
            section_id,
            include_inactive=include_inactive,
        )

    def list_by_check_run(
        self,
        check_run_id: int,
        *,
        include_inactive: bool = False,
    ) -> list[LegalChange]:
        return self.repository.list_by_check_run(
            check_run_id,
            include_inactive=include_inactive,
        )

    def find_unevaluated_novelization(
        self,
        document_id: int,
        *,
        remote_checksum: str,
        note_prefix: str,
    ) -> LegalChange | None:
        return self.repository.find_unevaluated_novelization(
            document_id,
            remote_checksum=remote_checksum,
            note_prefix=note_prefix,
        )

    def find_novelization_by_remote_checksum(
        self,
        document_id: int,
        *,
        remote_checksum: str,
        note_prefix: str,
        evaluated: bool | None = None,
    ) -> LegalChange | None:
        return self.repository.find_novelization_by_remote_checksum(
            document_id,
            remote_checksum=remote_checksum,
            note_prefix=note_prefix,
            evaluated=evaluated,
        )

    def get_by_id(self, change_id: int) -> LegalChange | None:
        return self.repository.get_by_id(change_id)

    def create(
        self,
        *,
        legal_document_id: int,
        change_type: str,
        title: str,
        legal_document_version_id: int | None = None,
        new_legal_document_version_id: int | None = None,
        legal_section_id: int | None = None,
        legal_check_run_id: int | None = None,
        description: str = "",
        published_at: date | None = None,
        effective_from: date | None = None,
        evaluated: bool = False,
        evaluated_at: datetime | None = None,
        evaluated_by: str = "",
        note: str = "",
        evaluation_note: str = "",
        active: bool = True,
    ) -> LegalChange:
        self._validate_document_id(legal_document_id)
        self._validate_version_id(legal_document_version_id)
        self._validate_version_id(new_legal_document_version_id)
        self._validate_section_id(legal_section_id)
        self._validate_check_run_id(legal_check_run_id)
        normalized_type = change_type.strip()
        self._validate_change_type(normalized_type)
        normalized_title = title.strip()
        if not normalized_title:
            raise ValueError("Název změny je povinný.")

        if evaluated and evaluated_at is None:
            evaluated_at = datetime.now()

        change = LegalChange(
            legal_document_id=legal_document_id,
            legal_document_version_id=legal_document_version_id,
            new_legal_document_version_id=new_legal_document_version_id,
            legal_section_id=legal_section_id,
            legal_check_run_id=legal_check_run_id,
            change_type=normalized_type,
            title=normalized_title,
            description=description.strip(),
            published_at=published_at,
            effective_from=effective_from,
            evaluated=evaluated,
            evaluated_at=evaluated_at,
            evaluated_by=evaluated_by.strip(),
            note=note.strip(),
            evaluation_note=evaluation_note.strip(),
            active=active,
        )
        return self.repository.create(change)

    def update(
        self,
        change_id: int,
        *,
        legal_document_id: int,
        change_type: str,
        title: str,
        legal_document_version_id: int | None = None,
        new_legal_document_version_id: int | None | object = _KEEP,
        legal_section_id: int | None = None,
        legal_check_run_id: int | None = None,
        description: str = "",
        published_at: date | None = None,
        effective_from: date | None = None,
        evaluated: bool = False,
        evaluated_at: datetime | None = None,
        evaluated_by: str = "",
        note: str = "",
        active: bool = True,
    ) -> LegalChange | None:
        change = self.repository.get_by_id(change_id)
        if change is None:
            return None

        resolved_new_version_id = (
            change.new_legal_document_version_id
            if new_legal_document_version_id is _KEEP
            else new_legal_document_version_id
        )
        self._validate_document_id(legal_document_id)
        self._validate_version_id(legal_document_version_id)
        self._validate_version_id(resolved_new_version_id)
        self._validate_section_id(legal_section_id)
        self._validate_check_run_id(legal_check_run_id)
        normalized_type = change_type.strip()
        self._validate_change_type(normalized_type)
        normalized_title = title.strip()
        if not normalized_title:
            raise ValueError("Název změny je povinný.")

        if evaluated:
            if evaluated_at is None and change.evaluated_at is None:
                evaluated_at = datetime.now()
        else:
            evaluated_at = None
            evaluated_by = ""

        change.legal_document_id = legal_document_id
        change.legal_document_version_id = legal_document_version_id
        change.new_legal_document_version_id = resolved_new_version_id
        change.legal_section_id = legal_section_id
        change.legal_check_run_id = legal_check_run_id
        change.change_type = normalized_type
        change.title = normalized_title
        change.description = description.strip()
        change.published_at = published_at
        change.effective_from = effective_from
        change.evaluated = evaluated
        change.evaluated_at = evaluated_at
        change.evaluated_by = evaluated_by.strip() if evaluated else ""
        change.note = note.strip()
        change.active = active
        return self.repository.update(change)

    def attach_to_check_run(
        self,
        change_id: int,
        legal_check_run_id: int,
    ) -> LegalChange | None:
        change = self.repository.get_by_id(change_id)
        if change is None:
            return None
        self._validate_check_run_id(legal_check_run_id)
        if change.legal_check_run_id == legal_check_run_id:
            return change
        change.legal_check_run_id = legal_check_run_id
        return self.repository.update(change)

    def attach_detected_version(
        self,
        change_id: int,
        new_legal_document_version_id: int,
        *,
        description: str | None = None,
    ) -> LegalChange | None:
        change = self.repository.get_by_id(change_id)
        if change is None:
            return None
        self._validate_version_id(new_legal_document_version_id)
        change.new_legal_document_version_id = new_legal_document_version_id
        if description is not None:
            change.description = description.strip()
        return self.repository.update(change)

    def remap_legal_section_id(
        self,
        change_id: int,
        legal_section_id: int,
    ) -> LegalChange | None:
        change = self.repository.get_by_id(change_id)
        if change is None:
            return None
        self._validate_section_id(legal_section_id)
        change.legal_section_id = legal_section_id
        return self.repository.update(change)

    def deactivate(self, change_id: int) -> LegalChange | None:
        return self.repository.deactivate(change_id)

    def restore(self, change_id: int) -> LegalChange | None:
        return self.repository.restore(change_id)

    def mark_evaluated(
        self,
        change_id: int,
        *,
        evaluated_by: str | None = None,
        note: str | None = None,
        evaluation_note: str | None = None,
    ) -> LegalChange | None:
        change = self.repository.get_by_id(change_id)
        if change is None:
            return None
        change.evaluated = True
        if change.evaluated_at is None:
            change.evaluated_at = datetime.now()
        if evaluated_by is not None:
            change.evaluated_by = evaluated_by.strip()
        if note is not None:
            change.note = note.strip()
        if evaluation_note is not None:
            change.evaluation_note = evaluation_note.strip()
        return self.repository.update(change)

    def offered_wording_fingerprint(self, change) -> str:
        """Otisk nabízeného nového znění. Prázdný otisk znamená, že znění není k prohlédnutí."""
        version_id = getattr(change, "new_legal_document_version_id", None)
        if not isinstance(version_id, int) or version_id <= 0:
            return ""
        version = legal_document_version_service.get_by_id(version_id)
        if version is None:
            return ""
        sections = legal_section_service.list_by_version(version_id, include_inactive=False)
        lines = [
            "\t".join(
                (
                    str(section.sort_order),
                    section.section_type or "",
                    section.section_number or "",
                    section.paragraph or "",
                    section.item_letter or "",
                    section.title or "",
                    section.text or "",
                )
            )
            for section in sections
        ]
        payload = "\n".join((str(version.id), version.checksum or "", *lines))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def wording_was_reviewed(self, change) -> bool:
        stored = str(getattr(change, "wording_reviewed_fingerprint", "") or "").strip()
        if not stored:
            return False
        return stored == self.offered_wording_fingerprint(change)

    def mark_wording_reviewed(
        self,
        change_id: int,
        *,
        fingerprint: str | None = None,
    ) -> LegalChange | None:
        """Zapíše prohlédnutí aktuálního znění. Nemění vyhodnocení ani převzetí."""
        change = self.repository.get_by_id(change_id)
        if change is None:
            return None
        current = self.offered_wording_fingerprint(change)
        seen = current if fingerprint is None else str(fingerprint or "").strip()
        if not seen or seen != current:
            return change
        if (change.wording_reviewed_fingerprint or "") == seen:
            return change
        change.wording_reviewed_fingerprint = seen
        return self.repository.update(change)

    def mark_unevaluated(self, change_id: int) -> LegalChange | None:
        change = self.repository.get_by_id(change_id)
        if change is None:
            return None
        change.evaluated = False
        change.evaluated_at = None
        change.evaluated_by = ""
        return self.repository.update(change)

    def _validate_document_id(self, legal_document_id: int) -> None:
        if not isinstance(legal_document_id, int) or legal_document_id <= 0:
            raise ValueError("Právní předpis je povinný.")
        if legal_document_service.get_by_id(legal_document_id) is None:
            raise ValueError("Právní předpis nebyl nalezen.")

    def _validate_version_id(self, legal_document_version_id: int | None) -> None:
        if legal_document_version_id is None:
            return
        if not isinstance(legal_document_version_id, int) or legal_document_version_id <= 0:
            raise ValueError("Neplatná verze předpisu.")
        if legal_document_version_service.get_by_id(legal_document_version_id) is None:
            raise ValueError("Verze předpisu nebyla nalezena.")

    def _validate_section_id(self, legal_section_id: int | None) -> None:
        if legal_section_id is None:
            return
        if not isinstance(legal_section_id, int) or legal_section_id <= 0:
            raise ValueError("Neplatné ustanovení předpisu.")
        if legal_section_service.get_by_id(legal_section_id) is None:
            raise ValueError("Ustanovení předpisu nebylo nalezeno.")

    def _validate_change_type(self, change_type: str) -> None:
        if not change_type:
            raise ValueError("Typ změny je povinný.")
        if change_type not in VALID_CHANGE_TYPES:
            raise ValueError("Neplatný typ změny.")

    def _validate_check_run_id(self, legal_check_run_id: int | None) -> None:
        if legal_check_run_id is None:
            return
        if not isinstance(legal_check_run_id, int) or legal_check_run_id <= 0:
            raise ValueError("Neplatný kontrolní běh.")
        if legal_check_run_service.get_by_id(legal_check_run_id) is None:
            raise ValueError("Kontrolní běh nebyl nalezen.")


legal_change_service = LegalChangeService()
