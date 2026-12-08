"""Společný přehled příčin z uloženého Ishikawy.

Potvrzená položka je jen záznam se stavem „potvrzeno“. Hypotéza, prázdný
nebo neznámý stav a vyvrácená položka se do zjištěných příčin nepočítají.
"""

from __future__ import annotations

from dataclasses import dataclass

from moduly.vysetrovani_mu.constants import (
    ISHIKAWA_LEVEL_LABELS,
    ISHIKAWA_LEVELS,
    ISHIKAWA_STATUS_POTVRZENO,
    ISHIKAWA_STATUS_VYVRACENO,
)

HEADING_CONFIRMED = "Potvrzené příčiny"
HEADING_UNCONFIRMED = "Dosud nepotvrzené hypotézy"
HEADING_REFUTED = "Prověřené a vyvrácené hypotézy"


@dataclass(frozen=True)
class CauseOverview:
    confirmed_by_level: dict[str, tuple[str, ...]]
    confirmed_other: tuple[str, ...]
    unconfirmed: tuple[str, ...]
    refuted: tuple[str, ...]

    def confirmed_text(self, level: str) -> str:
        return "\n".join(self.confirmed_by_level.get(level, ()))

    def status_aside_lines(self) -> list[str]:
        """Řádky, které nepatří do polí označených jako zjištěné příčiny."""
        lines: list[str] = []
        if self.confirmed_other:
            lines.append(HEADING_CONFIRMED)
            lines.extend(self.confirmed_other)
        if self.unconfirmed:
            lines.append(HEADING_UNCONFIRMED)
            lines.extend(self.unconfirmed)
        if self.refuted:
            lines.append(HEADING_REFUTED)
            lines.extend(self.refuted)
        return lines

    def section_lines(self) -> list[str]:
        """Celý oddíl analýzy příčin. Prázdná skupina se vynechá."""
        lines: list[str] = []
        confirmed: list[str] = []
        for level in ISHIKAWA_LEVELS:
            items = self.confirmed_by_level.get(level, ())
            if not items:
                continue
            confirmed.append(ISHIKAWA_LEVEL_LABELS.get(level, level))
            confirmed.extend(items)
        if self.confirmed_other:
            confirmed.extend(self.confirmed_other)
        if confirmed:
            lines.append(HEADING_CONFIRMED)
            lines.extend(confirmed)
        if self.unconfirmed:
            lines.append(HEADING_UNCONFIRMED)
            lines.extend(self.unconfirmed)
        if self.refuted:
            lines.append(HEADING_REFUTED)
            lines.extend(self.refuted)
        return lines


def cause_overview(causes) -> CauseOverview:
    confirmed_by_level: dict[str, list[str]] = {}
    confirmed_other: dict[str, list[str]] = {}
    unconfirmed: list[str] = []
    refuted: list[str] = []

    for cause in causes or []:
        if not isinstance(cause, dict):
            continue
        line = cause_line(cause)
        if not line:
            continue
        status = str(cause.get("status") or "").strip()
        if status == ISHIKAWA_STATUS_POTVRZENO:
            level = str(cause.get("cause_level") or "").strip()
            if level in ISHIKAWA_LEVELS:
                confirmed_by_level.setdefault(level, []).append(line)
            else:
                confirmed_other.setdefault(level, []).append(line)
        elif status == ISHIKAWA_STATUS_VYVRACENO:
            refuted.append(line)
        else:
            unconfirmed.append(line)

    return CauseOverview(
        confirmed_by_level={key: tuple(value) for key, value in confirmed_by_level.items()},
        confirmed_other=tuple(line for group in confirmed_other.values() for line in group),
        unconfirmed=tuple(unconfirmed),
        refuted=tuple(refuted),
    )


def cause_line(cause: dict) -> str:
    description = str(cause.get("description") or "").strip()
    if not description:
        return ""
    category = str(cause.get("category") or "").strip()
    if category:
        return f"{description} ({category})"
    return description
