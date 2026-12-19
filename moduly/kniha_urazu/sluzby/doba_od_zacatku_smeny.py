"""Odpracovaná doba od začátku směny do vzniku úrazu.

Prázdný údaj je nezjištěný. Hodnota 00:00 je známá nula.
"""

from __future__ import annotations

CHYBA_FORMAT = (
    "Odpracovaná doba od začátku směny musí být ve formátu HH:MM, "
    "nebo zůstat prázdná."
)


def normalizovat_dobu_od_zacatku_smeny(hodnota: object) -> str | None:
    """Vrátí HH:MM, nebo None pro nezjištěný údaj. Neplatný zápis odmítne."""
    if hodnota is None:
        return None
    if type(hodnota) is not str:
        raise ValueError(CHYBA_FORMAT)
    text = hodnota.strip()
    if not text:
        return None
    casti = text.split(":")
    if len(casti) != 2 or not casti[0].isdigit() or not casti[1].isdigit():
        raise ValueError(CHYBA_FORMAT)
    if len(casti[1]) != 2:
        raise ValueError(CHYBA_FORMAT)
    hodiny = int(casti[0])
    minuty = int(casti[1])
    if hodiny < 0 or minuty > 59:
        raise ValueError(CHYBA_FORMAT)
    return f"{hodiny:02d}:{minuty:02d}"


def doba_od_zacatku_smeny_nebo_prazdna(hodnota: object) -> str:
    """Uloží prázdný řetězec pro nezjištěný údaj a 00:00 pro známou nulu."""
    normalizovana = normalizovat_dobu_od_zacatku_smeny(
        "" if hodnota is None else hodnota
    )
    return "" if normalizovana is None else normalizovana
