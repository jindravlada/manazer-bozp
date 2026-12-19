"""Společné zpracování všech období DPN jednoho pracovního úrazu.

Prvotní interval zůstává v ``dpn_od`` a ``dpn_do``. Další období téhož
úrazu se k němu přiřadí. Kalendářní den se započte jen jednou. Mezera
mezi obdobími se nezapočítá. Rozhodný den ořízne dny, které ještě
nenastaly. Jedno probíhající období ponechá celý případ neukončený.
"""

from __future__ import annotations

from datetime import date, timedelta

from moduly.statistiky.jadro.modely import AnonymizovanyPracovniUraz, ObdobiDpn, SledovaneObdobi


def obdobi_dpn_urazu(uraz: AnonymizovanyPracovniUraz) -> tuple[ObdobiDpn, ...]:
    """Vrátí prvotní interval a další období. Prázdný záznam vynechá."""
    obdobi: list[ObdobiDpn] = []
    if uraz.dpn_od is not None or uraz.dpn_do is not None:
        obdobi.append(ObdobiDpn(uraz.dpn_od, uraz.dpn_do))
    obdobi.extend(uraz.dalsi_obdobi_dpn)
    return tuple(obdobi)


def ma_zaznam_obdobi_dpn(uraz: AnonymizovanyPracovniUraz) -> bool:
    return bool(obdobi_dpn_urazu(uraz))


def chybi_zacatek_dpn(uraz: AnonymizovanyPracovniUraz) -> bool:
    return any(
        obdobi.zahajeni is None and obdobi.ukonceni is not None
        for obdobi in obdobi_dpn_urazu(uraz)
    )


def neplatny_interval_dpn(uraz: AnonymizovanyPracovniUraz) -> bool:
    return any(
        obdobi.zahajeni is not None
        and obdobi.ukonceni is not None
        and obdobi.ukonceni < obdobi.zahajeni
        for obdobi in obdobi_dpn_urazu(uraz)
    )


def dny_dpn_pripadu(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
    *,
    otevrena_do: date | None = None,
) -> tuple[date, ...] | None:
    """Vrátí jedinečné kalendářní dny případu nejvýše k rozhodnému dni.

    None znamená neplatné nebo neúplné období. Otevřené období se počítá
    do rozhodného dne. ``otevrena_do`` slouží jen k posouzení dalšího růstu.
    """
    if chybi_zacatek_dpn(uraz) or neplatny_interval_dpn(uraz):
        return None
    strop = rozhodny_den if otevrena_do is None else otevrena_do
    dny: set[date] = set()
    for obdobi in obdobi_dpn_urazu(uraz):
        usek = _usek_obdobi(obdobi, strop)
        if usek is None:
            continue
        dny.update(_dny_useku(usek[0], usek[1]))
    return tuple(sorted(dny))


def delka_dpn_k_rozhodnemu_dni(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
) -> int | None:
    dny = dny_dpn_pripadu(uraz, rozhodny_den)
    if dny is None:
        return None
    if not dny and not _nejaky_zacatek_do_dne(uraz, rozhodny_den):
        return None
    return len(dny)


def celkova_delka_ukoncenych_obdobi(uraz: AnonymizovanyPracovniUraz) -> int | None:
    """Vrátí jedinečné dny všech období, jen když je každé období uzavřené."""
    obdobi = obdobi_dpn_urazu(uraz)
    if not obdobi or chybi_zacatek_dpn(uraz) or neplatny_interval_dpn(uraz):
        return None
    dny: set[date] = set()
    for polozka in obdobi:
        if polozka.zahajeni is None or polozka.ukonceni is None:
            return None
        dny.update(_dny_useku(polozka.zahajeni, polozka.ukonceni))
    return len(dny)


def dpn_vznikla_k_dni(uraz: AnonymizovanyPracovniUraz, rozhodny_den: date) -> bool:
    return _nejaky_zacatek_do_dne(uraz, rozhodny_den)


def zacatek_dpn_po_rozhodnem_dni(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
) -> bool:
    if dpn_vznikla_k_dni(uraz, rozhodny_den):
        return False
    return any(
        obdobi.zahajeni is not None and obdobi.zahajeni > rozhodny_den
        for obdobi in obdobi_dpn_urazu(uraz)
    )


def dpn_probiha_k_rozhodnemu_dni(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
) -> bool:
    if chybi_zacatek_dpn(uraz) or neplatny_interval_dpn(uraz):
        return False
    for obdobi in obdobi_dpn_urazu(uraz):
        if obdobi.zahajeni is None or obdobi.zahajeni > rozhodny_den:
            continue
        if obdobi.ukonceni is None or obdobi.ukonceni > rozhodny_den:
            return True
    return False


def dpn_ukoncena_k_rozhodnemu_dni(
    uraz: AnonymizovanyPracovniUraz,
    rozhodny_den: date,
) -> bool:
    obdobi = obdobi_dpn_urazu(uraz)
    if not obdobi or chybi_zacatek_dpn(uraz) or neplatny_interval_dpn(uraz):
        return False
    if not dpn_vznikla_k_dni(uraz, rozhodny_den):
        return False
    if dpn_probiha_k_rozhodnemu_dni(uraz, rozhodny_den):
        return False
    for polozka in obdobi:
        if polozka.zahajeni is None or polozka.ukonceni is None:
            return False
        if polozka.ukonceni > rozhodny_den:
            return False
    return True


def dny_dpn_v_obdobi(
    uraz: AnonymizovanyPracovniUraz,
    obdobi: SledovaneObdobi,
    rozhodny_den: date,
) -> tuple[date, ...] | None:
    dny = dny_dpn_pripadu(uraz, rozhodny_den)
    if dny is None:
        return None
    return tuple(den for den in dny if obdobi.obsahuje(den))


def _usek_obdobi(obdobi: ObdobiDpn, strop: date) -> tuple[date, date] | None:
    if obdobi.zahajeni is None or obdobi.zahajeni > strop:
        return None
    if obdobi.ukonceni is None:
        konec = strop
    else:
        konec = obdobi.ukonceni if obdobi.ukonceni < strop else strop
    if obdobi.zahajeni > konec:
        return None
    return obdobi.zahajeni, konec


def _dny_useku(zacatek: date, konec: date) -> tuple[date, ...]:
    dny: list[date] = []
    den = zacatek
    while den <= konec:
        dny.append(den)
        den += timedelta(days=1)
    return tuple(dny)


def _nejaky_zacatek_do_dne(uraz: AnonymizovanyPracovniUraz, rozhodny_den: date) -> bool:
    return any(
        obdobi.zahajeni is not None and obdobi.zahajeni <= rozhodny_den
        for obdobi in obdobi_dpn_urazu(uraz)
    )
