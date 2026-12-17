"""Přílohy jedné aktualizace záznamu o pracovním úrazu.

Vazba je trvalé databázové ID aktualizace. Přílohy úrazu se nemění.
Připojení dokumentu je dobrovolné a stav splnění povinností nemění.
Funkce přesunu je připravená pro etapu F.9 a žádné ukládání ji nevolá.
"""

from __future__ import annotations

from core.models.attachment_staging import AttachmentStagingState
from core.services.attachment_service import attachment_service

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


def presunout_prilohy_aktualizace(puvodni_verze_id: int, cilova_verze_id: int) -> int:
    """Přesune přílohy na cílovou aktualizaci. Etapa F.9 ji teprve zapojí.

    Přílohy samotného pracovního úrazu tato funkce nečte ani nepřesouvá.
    """
    typ, zdroj = vazba_priloh_aktualizace(puvodni_verze_id)
    _, cil = vazba_priloh_aktualizace(cilova_verze_id)
    return int(attachment_service.rebind_entity(typ, zdroj, typ, cil))
