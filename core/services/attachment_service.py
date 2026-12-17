from __future__ import annotations

import logging
import os
import stat
from dataclasses import dataclass
from pathlib import Path

import shutil

from sqlalchemy.orm import Session

from core.database.session import get_session
from core.models.attachment import Attachment
from core.models.attachment_staging import (
    AttachmentStagingError,
    AttachmentStagingState,
    PreparedAttachmentChanges,
)
from core.repositories.attachment_repository import AttachmentRepository
from core.services.photo_optimization import (
    PhotoOptimizationError,
    optimize_image_bytes,
    write_internal_photo_bytes,
)
from core.services import storage_service as storage_module
from core.utils.confined_path import resolve_confined_path

logger = logging.getLogger(__name__)


def _storage():
    """Aktuální úložiště. Po obnově modulu v testu nesmí zůstat původní instance."""
    return storage_module.storage_service

_IMAGE_SUFFIXES = {
    ".bmp",
    ".gif",
    ".heic",
    ".heif",
    ".jpeg",
    ".jpg",
    ".png",
    ".tif",
    ".tiff",
    ".webp",
}

ATTACHMENT_FILE_DELETE_WARNING = (
    "Příloha byla odebrána ze záznamu, soubor se nepodařilo smazat."
)

_FILENAME_DB_LIMIT = 255
_FILENAME_BYTE_LIMIT = 255
_ORIGINAL_PATH_LIMIT = 500
_STORED_PATH_LIMIT = 500


@dataclass(frozen=True)
class AttachmentRemovalResult:
    """Výsledek odebrání řádku. ``file_warning`` je text pro uživatele."""

    removed: bool
    file_warning: str = ""


class AttachmentService:
    def __init__(self):
        self.repository = AttachmentRepository()

    def get_for_entity(
        self,
        entity_type: str,
        entity_id: int,
        *,
        session: Session | None = None,
    ):
        if not entity_id:
            return []
        return self.repository.get_for_entity(
            entity_type, entity_id, session=session
        )

    def add_file(self, entity_type: str, entity_id: int, source_path: str):
        source = Path(source_path)
        return self.add_file_as(entity_type, entity_id, source_path, source.name)

    def add_file_as(self, entity_type: str, entity_id: int, source_path: str, target_filename: str):
        source = Path(source_path)

        if not source.exists() or not entity_id:
            return None

        try:
            type_value = _require_entity_type(entity_type)
            ident = _require_entity_id(entity_id)
        except AttachmentStagingError:
            return None

        safe_name = _safe_filename(target_filename)
        target_dir = _storage().attachment_dir(type_value, ident)
        try:
            _assert_under_attachments_root(target_dir)
        except AttachmentStagingError:
            return None

        target = self._unique_target(target_dir / safe_name)
        try:
            _assert_under_attachments_root(target)
        except AttachmentStagingError:
            return None

        target, stored_name = self._store_source_file(source, target)
        try:
            _assert_under_attachments_root(target)
            relative_path = target.resolve().relative_to(_attachments_root()).as_posix()
        except (AttachmentStagingError, ValueError):
            return None

        attachment = Attachment(
            entity_type=type_value,
            entity_id=ident,
            original_path=str(source),
            stored_path=relative_path,
            filename=stored_name,
        )

        return self.repository.add(attachment)

    def resolve_path(self, attachment) -> Path:
        return _storage().attachment_absolute(attachment.stored_path)

    def delete(self, attachment_id: int) -> AttachmentRemovalResult:
        """Smaže řádek a až po úspěšném commitu nepoužívanou interní kopii.

        Původní soubor v ``original_path`` se nikdy nemaže. Neplatná cesta
        ani soubor mimo ``prilohy`` se nemaže. Když mazání kopie selže,
        řádek už v evidenci není a ``file_warning`` nese text upozornění.
        """
        record = self.repository.get_by_id(int(attachment_id))
        if record is None:
            return AttachmentRemovalResult(
                removed=bool(self.repository.delete(attachment_id))
            )
        stored_path = str(record.stored_path or "")
        if not self.repository.delete(attachment_id):
            return AttachmentRemovalResult(removed=False)
        warning = self._release_unreferenced_internal_copy(stored_path) or ""
        return AttachmentRemovalResult(removed=True, file_warning=warning)

    def _release_unreferenced_internal_copy(self, stored_path: str) -> str | None:
        """Po commitu smaže interní kopii, pokud na ni už nevede žádný řádek.

        Čte všechny přílohy pod zámkem zápisu, aby souběžná nová vazba
        stihla mazání zastavit. Původní soubor ani cestu mimo ``prilohy`` nesahá.
        """
        entry = _internal_entry(stored_path)
        if entry is None:
            logger.info(
                "Interní kopie přílohy se nemaže, cesta není ve složce prilohy: %s",
                stored_path,
            )
            return None

        from core.database.session import get_session

        session = get_session()
        try:
            engine = session.get_bind()
        finally:
            session.close()

        dbapi = engine.raw_connection()
        previous_isolation = dbapi.isolation_level
        dbapi.isolation_level = None
        cursor = dbapi.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            try:
                cursor.execute("SELECT stored_path FROM attachments")
                paths = [str(row[0] or "") for row in cursor.fetchall()]
                if _stored_path_is_referenced(stored_path, paths):
                    cursor.execute("COMMIT")
                    return None
                try:
                    _unlink_internal_entry(entry)
                except FileNotFoundError:
                    cursor.execute("COMMIT")
                    return None
                except OSError as exc:
                    logger.warning(
                        "Nepodařilo se odstranit soubor přílohy %s: %s",
                        entry,
                        exc,
                    )
                    cursor.execute("COMMIT")
                    return ATTACHMENT_FILE_DELETE_WARNING
                cursor.execute("COMMIT")
                return None
            except Exception:
                try:
                    cursor.execute("ROLLBACK")
                except Exception:
                    logger.exception(
                        "Uvolnění zámku po kontrole přílohy selhalo: %s",
                        stored_path,
                    )
                raise
        finally:
            dbapi.isolation_level = previous_isolation
            dbapi.close()

    def rebind_entity(
        self,
        old_entity_type: str,
        old_entity_id: int,
        new_entity_type: str,
        new_entity_id: int,
    ) -> int:
        """Přesune přílohy na jinou entitu (DB + soubory). Vrací počet přesunů."""
        if not old_entity_id or not new_entity_id:
            return 0
        if (
            old_entity_type == new_entity_type
            and int(old_entity_id) == int(new_entity_id)
        ):
            return 0

        try:
            new_type = _require_entity_type(new_entity_type)
            new_ident = _require_entity_id(new_entity_id)
        except AttachmentStagingError:
            return 0

        moved = 0
        for attachment in list(
            self.repository.get_for_entity(old_entity_type, old_entity_id)
        ):
            old_path = resolve_confined_path(
                _attachments_root(), attachment.stored_path
            )
            if old_path is None:
                logger.warning(
                    "Příloha %s má cestu mimo prilohy, přesun se přeskočil: %s",
                    attachment.id,
                    attachment.stored_path,
                )
                continue
            target_dir = _storage().attachment_dir(new_type, new_ident)
            try:
                _assert_under_attachments_root(target_dir)
            except AttachmentStagingError:
                continue
            filename = _safe_filename(
                attachment.filename or old_path.name or f"attachment-{attachment.id}"
            )
            target = self._unique_target(target_dir / filename)
            try:
                _assert_under_attachments_root(target)
            except AttachmentStagingError:
                continue
            if old_path.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(old_path), str(target))
            try:
                relative_path = target.resolve().relative_to(_attachments_root()).as_posix()
            except ValueError:
                continue
            attachment.entity_type = new_type
            attachment.entity_id = new_ident
            attachment.stored_path = relative_path
            attachment.filename = target.name
            self.repository.update(attachment)
            moved += 1
        return moved

    def prepare_attachment_staging(
        self,
        entity_type: str,
        entity_id: int,
        staging: AttachmentStagingState,
        session: Session,
    ) -> PreparedAttachmentChanges:
        """Zkopíruje nové soubory a zapíše DB změny do caller-owned session.

        Fyzické soubory odebíraných příloh se ještě nemažou. Session se
        necommituje. Při chybě uklidí už zkopírované soubory této dávky
        a původní výjimku znovu vyhodí.
        """
        type_value = _require_entity_type(entity_type)
        ident = _require_entity_id(entity_id)
        if session is None:
            raise AttachmentStagingError("prepare_attachment_staging vyžaduje session.")

        pending_unlink: list[Path] = []
        pending_stored: list[str] = []
        for attachment_id in list(staging.pending_remove_ids):
            record = self.repository.get_by_id(int(attachment_id), session=session)
            if record is None:
                raise AttachmentStagingError(
                    f"Příloha {attachment_id} neexistuje."
                )
            if (
                str(record.entity_type) != type_value
                or int(record.entity_id) != ident
            ):
                raise AttachmentStagingError(
                    "Příloha nepatří k ukládanému záznamu."
                )
            confined = resolve_confined_path(_attachments_root(), record.stored_path)
            if confined is None:
                logger.warning(
                    "Příloha %s má cestu mimo prilohy, soubor se nesmaže: %s",
                    record.id,
                    record.stored_path,
                )
            else:
                pending_unlink.append(confined)
                pending_stored.append(str(record.stored_path or ""))

        sources = [_validate_source_file(path) for path in staging.pending_add_paths]

        copied_paths: list[Path] = []
        created: list[Attachment] = []
        try:
            if sources:
                target_dir = _storage().attachment_dir(type_value, ident)
                _assert_under_attachments_root(target_dir)
                for source in sources:
                    safe_name = _safe_filename(source.name)
                    target = self._unique_safe_target(target_dir / safe_name)
                    _assert_under_attachments_root(target)
                    if target.exists():
                        raise AttachmentStagingError(
                            f"Cílový soubor přílohy už existuje: {target.name}"
                        )
                    try:
                        stored, _stored_name = self._store_source_file(
                            source,
                            target,
                            verbatim=staging.is_verbatim(source),
                        )
                    except PhotoOptimizationError as exc:
                        raise AttachmentStagingError(str(exc)) from exc
                    copied_paths.append(stored)

            for source, target in zip(sources, copied_paths, strict=True):
                relative = target.resolve().relative_to(_attachments_root()).as_posix()
                if len(relative) > _STORED_PATH_LIMIT:
                    relative = relative[:_STORED_PATH_LIMIT]
                original = str(source)
                if len(original) > _ORIGINAL_PATH_LIMIT:
                    original = original[-_ORIGINAL_PATH_LIMIT:]
                attachment = Attachment(
                    entity_type=type_value,
                    entity_id=ident,
                    original_path=original,
                    stored_path=relative,
                    filename=target.name,
                )
                self.repository.add(attachment, session=session)
                created.append(attachment)

            for attachment_id in list(staging.pending_remove_ids):
                self.repository.delete(
                    int(attachment_id),
                    session=session,
                    entity_type=type_value,
                    entity_id=ident,
                )
        except Exception:
            _unlink_copied_quietly(copied_paths)
            raise

        return PreparedAttachmentChanges(
            entity_type=type_value,
            entity_id=ident,
            created_attachments=created,
            copied_paths=copied_paths,
            pending_unlink_paths=pending_unlink,
            pending_unlink_stored_paths=pending_stored,
        )

    def finalize_attachment_changes(
        self,
        prepared: PreparedAttachmentChanges,
    ) -> list[str]:
        """Po úspěšném DB commitu smaže fyzické soubory odebraných příloh.

        Nové kopie ponechá. DB nemění. Selhání unlink se zaloguje jako
        varování a nevrací commit.
        """
        if prepared.rolled_back:
            raise AttachmentStagingError(
                "Nelze dokončit změny příloh po rollback_cleanup."
            )
        if prepared.finalized:
            return list(prepared.unlink_warnings)

        warnings: list[str] = []
        stored_paths = list(prepared.pending_unlink_stored_paths)
        if stored_paths:
            for stored_path in stored_paths:
                warning = self._release_unreferenced_internal_copy(stored_path)
                if warning:
                    warnings.append(warning)
        else:
            for path in list(prepared.pending_unlink_paths):
                relative = _relative_stored_path(path)
                if relative is None:
                    message = (
                        f"Cesta k odebrání přílohy je mimo adresář prilohy: {path}"
                    )
                    logger.warning(message)
                    warnings.append(message)
                    continue
                warning = self._release_unreferenced_internal_copy(relative)
                if warning:
                    warnings.append(warning)
        prepared.unlink_warnings.extend(warnings)
        prepared.finalized = True
        return warnings

    def rollback_attachment_changes(
        self,
        prepared: PreparedAttachmentChanges,
    ) -> None:
        """Uklidí jen nové kopie této přípravy. Původní odebírané soubory nechá.

        Idempotentní: chybějící už uklizený soubor není chyba.
        """
        if prepared.finalized:
            return
        _unlink_copied_quietly(prepared.copied_paths)
        prepared.rolled_back = True

    def commit_attachment_staging(
        self,
        entity_type: str,
        entity_id: int,
        staging: AttachmentStagingState,
        *,
        session: Session | None = None,
    ) -> PreparedAttachmentChanges:
        """Vlastní session: prepare → commit → finalize. Při chybě rollback + cleanup.

        Caller-owned session sem nepatří — použijte ``prepare_attachment_staging``
        a po commitu ``finalize_attachment_changes``.
        """
        if session is not None:
            raise AttachmentStagingError(
                "commit_attachment_staging používá vlastní session; "
                "pro caller-owned použijte prepare/finalize."
            )
        sess = get_session()
        sess.expire_on_commit = False
        prepared: PreparedAttachmentChanges | None = None
        try:
            prepared = self.prepare_attachment_staging(
                entity_type, entity_id, staging, sess
            )
            sess.commit()
            for attachment in prepared.created_attachments:
                sess.expunge(attachment)
        except Exception:
            sess.rollback()
            if prepared is not None:
                try:
                    self.rollback_attachment_changes(prepared)
                except Exception:
                    logger.exception("Úklid připravených příloh selhal.")
            sess.close()
            raise
        try:
            self.finalize_attachment_changes(prepared)
        except Exception:
            logger.exception("Dokončení odstranění starých příloh selhalo.")
        sess.close()
        return prepared

    def _store_source_file(
        self,
        source: Path,
        target: Path,
        *,
        verbatim: bool = False,
    ) -> tuple[Path, str]:
        if not verbatim and source.suffix.lower() in _IMAGE_SUFFIXES:
            try:
                optimized = optimize_image_bytes(source)
            except PhotoOptimizationError:
                raise
            except Exception as exc:
                raise PhotoOptimizationError(
                    f"Fotografii se nepodařilo zpracovat pro uložení.\n\n{exc}"
                ) from exc
            target = self._unique_target(target.with_suffix(".jpg"))
            write_internal_photo_bytes(target, optimized)
            return target, target.name

        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        return target, target.name

    def _unique_target(self, target: Path) -> Path:
        if not target.exists():
            return target

        counter = 2

        while True:
            candidate = target.with_name(f"{target.stem}_{counter}{target.suffix}")
            if not candidate.exists():
                return candidate
            counter += 1

    def _unique_safe_target(self, target: Path) -> Path:
        safe = target.with_name(_safe_filename(target.name))
        if not safe.exists():
            return safe
        counter = 2
        suffix = safe.suffix
        base_stem = Path(safe.name).stem
        while True:
            extra = f"_{counter}"
            reserved = len((extra + suffix).encode("utf-8"))
            stem = _utf8_prefix(base_stem, max(1, _FILENAME_BYTE_LIMIT - reserved))
            candidate = safe.with_name(_safe_filename(f"{stem}{extra}{suffix}"))
            if not candidate.exists():
                return candidate
            counter += 1


def _attachments_root() -> Path:
    return _storage().attachments_dir.resolve()


def _normalized_relative(stored_path: str) -> str | None:
    """Jednotný relativní zápis. Neplatná nebo ven vedoucí cesta vrací None."""
    raw = str(stored_path or "").strip().replace("\\", "/")
    if not raw or "\x00" in raw:
        return None
    normalized = os.path.normpath(raw).replace("\\", "/")
    if (
        not normalized
        or normalized in {".", ".."}
        or normalized.startswith("../")
        or normalized.startswith("/")
        or normalized.startswith("//")
    ):
        return None
    if len(normalized) >= 2 and normalized[0].isalpha() and normalized[1] == ":":
        return None
    if any(part in {"..", ""} for part in normalized.split("/")):
        return None
    return normalized


def _same_internal_file(left: str, right: str) -> bool:
    """Stejný soubor i při různém zápisu cesty nebo symbolickém odkazu uvnitř."""
    root = _attachments_root()
    left_resolved = resolve_confined_path(root, left)
    right_resolved = resolve_confined_path(root, right)
    if left_resolved is not None and left_resolved == right_resolved:
        return True
    left_text = _normalized_relative(left)
    right_text = _normalized_relative(right)
    return bool(left_text) and left_text == right_text


def _stored_path_is_referenced(stored_path: str, others: list[str]) -> bool:
    return any(_same_internal_file(stored_path, other) for other in others)


def _internal_entry(stored_path: str) -> Path | None:
    """Adresářová položka interní kopie. Symbolický odkaz ven odmítne."""
    if resolve_confined_path(_attachments_root(), stored_path) is None:
        return None
    relative = _normalized_relative(stored_path)
    if relative is None:
        return None
    root = _attachments_root()
    entry = root.joinpath(*relative.split("/"))
    try:
        entry.relative_to(root)
        parent = entry.parent.resolve()
        parent.relative_to(root)
    except (OSError, ValueError):
        return None
    if parent == root and entry == root:
        return None
    try:
        entry.lstat()
    except FileNotFoundError:
        return None
    except OSError:
        return None
    return entry


def _unlink_internal_entry(entry: Path) -> None:
    """Smaže položku ve ``prilohy``. U odkazu smaže odkaz, ne jeho cíl."""
    root = _attachments_root()
    try:
        info = entry.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode):
        try:
            entry.relative_to(root)
            entry.resolve().relative_to(root)
        except (OSError, ValueError):
            return
        entry.unlink()
        return
    if not stat.S_ISREG(info.st_mode):
        return
    resolved = entry.resolve()
    resolved.relative_to(root)
    if resolved == root:
        raise OSError("Kořen složky prilohy se nemaže.")
    entry.unlink()


def _relative_stored_path(path: Path) -> str | None:
    """Relativní cesta jen pro soubor, který po vyřešení zůstane ve ``prilohy``."""
    if not _is_under_attachments_root(path):
        return None
    try:
        relative = path.resolve().relative_to(_attachments_root()).as_posix()
    except (OSError, ValueError):
        return None
    return _normalized_relative(relative)


def _require_entity_type(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise AttachmentStagingError("Typ entity přílohy je povinný.")
    if "/" in text or "\\" in text or (os.sep not in {"/", "\\"} and os.sep in text):
        raise AttachmentStagingError("Typ entity přílohy obsahuje oddělovač cesty.")
    if ".." in text or text in {".", "~"}:
        raise AttachmentStagingError("Typ entity přílohy obsahuje nepovolenou cestu.")
    return text


def _require_entity_id(value: int) -> int:
    try:
        ident = int(value)
    except (TypeError, ValueError) as exc:
        raise AttachmentStagingError("ID entity přílohy musí být kladné celé číslo.") from exc
    if ident <= 0:
        raise AttachmentStagingError("ID entity přílohy musí být kladné celé číslo.")
    return ident


def _assert_under_attachments_root(path: Path) -> None:
    if not _is_under_attachments_root(path):
        raise AttachmentStagingError(
            "Cílová cesta přílohy musí zůstat v adresáři prilohy."
        )


def _is_under_attachments_root(path: Path) -> bool:
    root = _attachments_root()
    try:
        resolved = path.resolve()
        resolved.relative_to(root)
    except (OSError, ValueError):
        return False
    return resolved != root


def _utf8_prefix(text: str, max_bytes: int) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    clipped = encoded[:max_bytes]
    while clipped:
        try:
            return clipped.decode("utf-8")
        except UnicodeDecodeError:
            clipped = clipped[:-1]
    return ""


def _safe_filename(name: str) -> str:
    base = Path(str(name or "")).name.replace("\x00", "").strip()
    if not base or base in {".", ".."}:
        base = "priloha"
    suffix = Path(base).suffix
    stem = Path(base).stem or "priloha"
    suffix_bytes = suffix.encode("utf-8")
    max_stem_bytes = max(1, _FILENAME_BYTE_LIMIT - len(suffix_bytes))
    stem = _utf8_prefix(stem, max_stem_bytes) or "priloha"
    candidate = f"{stem}{suffix}"
    if len(candidate) > _FILENAME_DB_LIMIT:
        overflow = len(candidate) - _FILENAME_DB_LIMIT
        stem = stem[:-overflow] if overflow < len(stem) else "p"
        candidate = f"{stem}{suffix}"[:_FILENAME_DB_LIMIT]
    if not candidate or candidate in {".", ".."}:
        return "priloha"
    return candidate


def _validate_source_file(path: str | Path) -> Path:
    source = Path(str(path or "").strip())
    try:
        info = source.lstat()
    except FileNotFoundError as exc:
        raise AttachmentStagingError(f"Soubor přílohy neexistuje: {source}") from exc
    except OSError as exc:
        raise AttachmentStagingError(f"Soubor přílohy nelze číst: {source}") from exc
    if stat.S_ISLNK(info.st_mode):
        raise AttachmentStagingError(f"Symbolický odkaz jako příloha není povolen: {source}")
    if stat.S_ISDIR(info.st_mode):
        raise AttachmentStagingError(f"Adresář nelze uložit jako přílohu: {source}")
    if not stat.S_ISREG(info.st_mode):
        raise AttachmentStagingError(f"Příloha musí být běžný soubor: {source}")
    try:
        with source.open("rb") as handle:
            handle.read(1)
    except OSError as exc:
        raise AttachmentStagingError(f"Soubor přílohy nelze číst: {source}") from exc
    return source


def _unlink_copied_quietly(paths: list[Path]) -> None:
    for path in paths:
        if not _is_under_attachments_root(path):
            logger.warning(
                "Úklid přílohy mimo prilohy se přeskočil: %s", path
            )
            continue
        try:
            if path.is_symlink() or path.is_file():
                path.unlink()
        except FileNotFoundError:
            continue
        except OSError:
            logger.exception("Nepodařilo se uklidit připravenou přílohu %s.", path)


attachment_service = AttachmentService()
