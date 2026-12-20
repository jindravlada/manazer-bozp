"""Hlášení průběhu a zrušení statistického výpočtu.

Výpočetní služby sem jen hlásí krok. Dialog a vlákno sem nepatří.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from core.widgets.long_operation_runner import LongOperationCancelled, LongOperationContext

_KONTEXT: ContextVar[LongOperationContext | None] = ContextVar(
    "statisticky_prubeh_vypoctu",
    default=None,
)
_KROK: ContextVar[int] = ContextVar("statisticky_krok_vypoctu", default=0)
_CELKEM: ContextVar[int] = ContextVar("statisticky_celkem_vypoctu", default=0)


@contextmanager
def otevrit_prubeh_vypoctu(
    kontext: LongOperationContext,
    *,
    celkem: int = 0,
) -> Iterator[None]:
    token_ctx = _KONTEXT.set(kontext)
    token_krok = _KROK.set(0)
    token_celkem = _CELKEM.set(max(0, int(celkem)))
    try:
        yield
    finally:
        _CELKEM.reset(token_celkem)
        _KROK.reset(token_krok)
        _KONTEXT.reset(token_ctx)


def nastavit_celkem_kroku(celkem: int) -> None:
    _CELKEM.set(max(0, int(celkem)))
    kontext = _KONTEXT.get()
    if kontext is not None and celkem > 0:
        kontext.set_progress(_KROK.get(), celkem)


def hlasit_krok_vypoctu() -> None:
    """Započte jedno vyhodnocení a ověří zrušení."""
    kontext = _KONTEXT.get()
    if kontext is None:
        return
    kontext.check_cancel()
    krok = _KROK.get() + 1
    _KROK.set(krok)
    celkem = _CELKEM.get()
    if celkem > 0:
        if krok > celkem:
            celkem = krok
            _CELKEM.set(celkem)
        kontext.set_progress(krok, celkem)


def zkontrolovat_zruseni() -> None:
    kontext = _KONTEXT.get()
    if kontext is not None:
        kontext.check_cancel()


def aktualni_kontext_vypoctu() -> LongOperationContext | None:
    return _KONTEXT.get()


__all__ = (
    "LongOperationCancelled",
    "aktualni_kontext_vypoctu",
    "hlasit_krok_vypoctu",
    "nastavit_celkem_kroku",
    "otevrit_prubeh_vypoctu",
    "zkontrolovat_zruseni",
)
