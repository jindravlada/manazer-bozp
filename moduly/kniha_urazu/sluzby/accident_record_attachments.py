"""Přílohy jedné aktualizace záznamu o pracovním úrazu.

Vazba je trvalé databázové ID aktualizace. Přílohy úrazu se nemění.
Připojení dokumentu je dobrovolné a stav splnění povinností nemění.
Bezpečný přesun nejdřív kopíruje soubory a původní maže až po commitu.
"""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from pathlib import Path

from core.models.attachment_staging import AttachmentStagingError, AttachmentStagingState
from core.services import storage_service as storage_module
from core.services.attachment_service import attachment_service

logger = logging.getLogger(__name__)


def _uloziste():
    """Aktuální úložiště. Po obnově modulu v testu nesmí zůstat původní instance."""
    return storage_module.storage_service

CHYBA_PRESUN_PRILOHY = (
    "Přílohu aktualizace nelze přesunout, soubor chybí nebo je mimo evidenci příloh."
)
VAROVANI_PUVODNI_PRILOHA = (
    "Přesun aktualizace je uložený. Původní soubor přílohy se nepodařilo smazat."
)

ENTITY_AKTUALIZACE_ZAZNAMU = "accident_record_version"
KLIC_FRONTY_NAVRHU = "navrh"


def vazba_priloh_aktualizace(verze_id: int) -> tuple[str, int]:
    """Typ a trvalé ID, podle kterých se přílohy aktualizace vyhledají."""
    return (ENTITY_AKTUALIZACE_ZAZNAMU, int(verze_id))


def prilohy_aktualizace(verze_id: int):
    typ, ident = vazba_priloh_aktualizace(verze_id)
    return attachment_service.get_for_entity(typ, ident)


def ulozit_frontu_priloh(verze_id: int, fronta: AttachmentStagingState) -> None:
    """Zapíše odložené přílohy. Prázdná fronta nic neukládá."""
    if not fronta.has_changes():
        return
    typ, ident = vazba_priloh_aktualizace(verze_id)
    attachment_service.commit_attachment_staging(typ, ident, fronta)
    fronta.clear()


@dataclass(frozen=True)
class KopiePrilohyAktualizace:
    """Nová kopie připravená před commitem. Původní soubor zůstává."""

    attachment_id: int
    puvodni_cesta: str
    nova_cesta: str
    novy_soubor: Path


def pripravit_kopie_priloh_aktualizace(radky, nova_verze_id: int) -> tuple[KopiePrilohyAktualizace, ...]:
    """Zkopíruje přílohy do složky nové aktualizace. Při chybě nové kopie smaže."""
    hotove: list[KopiePrilohyAktualizace] = []
    try:
        for row in radky:
            zdroj = _zdrojovy_soubor(row)
            nazev = _nazev_kopie(row, zdroj)
            cil = _uloziste().attachment_dir(
                ENTITY_AKTUALIZACE_ZAZNAMU,
                int(nova_verze_id),
            ) / nazev
            if cil.exists():
                raise AttachmentStagingError(CHYBA_PRESUN_PRILOHY)
            shutil.copy2(zdroj, cil)
            hotove.append(
                KopiePrilohyAktualizace(
                    attachment_id=int(row.id),
                    puvodni_cesta=str(row.stored_path or ""),
                    nova_cesta="",
                    novy_soubor=cil,
                )
            )
            relativni = cil.resolve().relative_to(
                _uloziste().attachments_dir.resolve()
            ).as_posix()
            hotove[-1] = KopiePrilohyAktualizace(
                attachment_id=hotove[-1].attachment_id,
                puvodni_cesta=hotove[-1].puvodni_cesta,
                nova_cesta=relativni,
                novy_soubor=cil,
            )
    except Exception:
        zahodit_kopie_priloh_aktualizace(hotove)
        raise
    return tuple(hotove)


def zahodit_kopie_priloh_aktualizace(kopie) -> None:
    """Smaže jen nové kopie. Původní soubory nechává."""
    for polozka in kopie:
        cesta = polozka.novy_soubor if isinstance(polozka, KopiePrilohyAktualizace) else polozka
        try:
            Path(cesta).unlink()
        except FileNotFoundError:
            continue
        except OSError:
            logger.warning("Novou kopii přílohy se nepodařilo uklidit: %s", cesta)


def uvolnit_puvodni_prilohy_aktualizace(kopie) -> tuple[str, ...]:
    """Po commitu uvolní nepoužívané původní kopie. Selhání mazání přesun neruší."""
    varovani: list[str] = []
    for polozka in kopie:
        try:
            text = attachment_service._release_unreferenced_internal_copy(
                polozka.puvodni_cesta
            )
        except Exception:
            logger.warning(
                "Původní přílohu aktualizace se nepodařilo smazat: %s",
                polozka.puvodni_cesta,
            )
            varovani.append(VAROVANI_PUVODNI_PRILOHA)
            continue
        if text:
            varovani.append(text)
    return tuple(varovani)


def _zdrojovy_soubor(row) -> Path:
    try:
        cesta = attachment_service.resolve_path(row)
    except ValueError as exc:
        raise AttachmentStagingError(CHYBA_PRESUN_PRILOHY) from exc
    if cesta.is_symlink() or not cesta.is_file():
        raise AttachmentStagingError(CHYBA_PRESUN_PRILOHY)
    return cesta


def _nazev_kopie(row, zdroj: Path) -> str:
    nazev = str(row.filename or zdroj.name or "").strip()
    if not nazev or nazev in {".", ".."} or "/" in nazev or "\\" in nazev:
        raise AttachmentStagingError(CHYBA_PRESUN_PRILOHY)
    return nazev


def presunout_prilohy_aktualizace(puvodni_verze_id: int, cilova_verze_id: int) -> int:
    """Přesune přílohy na cílovou aktualizaci. Etapa F.9 ji teprve zapojí.

    Přílohy samotného pracovního úrazu tato funkce nečte ani nepřesouvá.
    """
    typ, zdroj = vazba_priloh_aktualizace(puvodni_verze_id)
    _, cil = vazba_priloh_aktualizace(cilova_verze_id)
    return int(attachment_service.rebind_entity(typ, zdroj, typ, cil))
