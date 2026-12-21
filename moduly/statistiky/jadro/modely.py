"""Datové objekty výpočetního jádra.

Objekty nenesou jméno, osobní číslo ani jiný údaj, podle kterého by šlo
osobu identifikovat. Měsíční vstup je vždy za celou organizaci.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


def _datum(value: date, nazev: str) -> date:
    if type(value) is not date:
        raise TypeError(f"{nazev} musí být datum.")
    return value


def _volitelne_datum(value: date | None, nazev: str) -> date | None:
    if value is None:
        return None
    return _datum(value, nazev)


ZDROJ_KNIHA_URAZU = "kniha_urazu"
ZDROJ_HISTORICKY = "historicky"
_ZNAMA_ZDROJE = frozenset({ZDROJ_KNIHA_URAZU, ZDROJ_HISTORICKY})

STAV_HOSPITALIZACE_ANO = "ano"
STAV_HOSPITALIZACE_NE = "ne"
_STAVY_HOSPITALIZACE = frozenset({STAV_HOSPITALIZACE_ANO, STAV_HOSPITALIZACE_NE})


def _zdroj(value: str | None) -> str | None:
    if value is None:
        return None
    if type(value) is not str or value not in _ZNAMA_ZDROJE:
        raise ValueError(
            "Zdroj statistických údajů musí být současná Kniha úrazů, "
            "historická evidence, nebo None pro neznámý zdroj."
        )
    return value


def _cele_nezaporne(value: int, nazev: str) -> int:
    if type(value) is not int:
        raise TypeError(f"{nazev} musí být celé číslo.")
    if value < 0:
        raise ValueError(f"{nazev} nesmí být záporný.")
    return value


@dataclass(frozen=True, slots=True)
class SledovaneObdobi:
    """Uzavřený interval kalendářních dnů, včetně obou krajů."""

    zacatek: date
    konec: date

    def __post_init__(self) -> None:
        _datum(self.zacatek, "Začátek období")
        _datum(self.konec, "Konec období")
        if self.zacatek > self.konec:
            raise ValueError("Začátek sledovaného období nesmí být po jeho konci.")

    def obsahuje(self, den: date) -> bool:
        den = _datum(den, "Den")
        return self.zacatek <= den <= self.konec


@dataclass(frozen=True, slots=True)
class MesicniStatistickyVstup:
    """Měsíční vstup pro relativní ukazatele za celou organizaci.

    Počet zaměstnanců a odpracované hodiny jsou na sobě nezávislé a oba
    mohou chybět. None je chybějící údaj, nula je známá nula. Záporná
    hodnota není přípustná. Průměr zaměstnanců má nejvýše dvě desetinná místa.
    """

    rok: int
    mesic: int
    prumerny_pocet_zamestnancu: Decimal | None = None
    odpracovane_hodiny: int | None = None

    def __post_init__(self) -> None:
        if type(self.rok) is not int:
            raise TypeError("Rok musí být celé číslo.")
        if self.rok < 1 or self.rok > 9999:
            raise ValueError("Rok musí být v rozsahu 1 až 9999.")
        if type(self.mesic) is not int:
            raise TypeError("Měsíc musí být celé číslo.")
        if self.mesic < 1 or self.mesic > 12:
            raise ValueError("Měsíc musí být v rozsahu 1 až 12.")
        object.__setattr__(
            self,
            "prumerny_pocet_zamestnancu",
            _volitelny_pocet_zamestnancu(self.prumerny_pocet_zamestnancu),
        )
        object.__setattr__(
            self,
            "odpracovane_hodiny",
            _volitelne_hodiny(self.odpracovane_hodiny),
        )


@dataclass(frozen=True, slots=True)
class RocniStatistickyVstup:
    """Roční vstup za celou organizaci. Do měsíců se nerozděluje."""

    rok: int
    prumerny_pocet_zamestnancu: Decimal | None = None
    odpracovane_hodiny: int | None = None

    def __post_init__(self) -> None:
        if type(self.rok) is not int or self.rok < 1 or self.rok > 9999:
            raise ValueError("Rok musí být v rozsahu 1 až 9999.")
        object.__setattr__(
            self,
            "prumerny_pocet_zamestnancu",
            _volitelny_pocet_zamestnancu(self.prumerny_pocet_zamestnancu),
        )
        object.__setattr__(
            self,
            "odpracovane_hodiny",
            _volitelne_hodiny(self.odpracovane_hodiny),
        )


@dataclass(frozen=True, slots=True)
class SouhrnnyStatistickyUdaj:
    """Měsíční nebo roční agregace. Nevytváří jednotlivé úrazy."""

    rok: int
    mesic: int | None = None
    pocet_celkem: int | None = None
    pocet_bez_dpn: int | None = None
    pocet_s_dpn: int | None = None
    pocet_dpn_delsi_nez_3: int | None = None
    pocet_zavaznych: int | None = None
    pocet_smrtelnych: int | None = None
    dny_dpn: int | None = None
    pocet_zsu: int | None = None
    pocet_umrti: int | None = None
    dny_hospitalizace: int | None = None
    prumerna_delka_ukoncene_dpn: Decimal | None = None
    klasifikace_zdroju: str | None = None
    klasifikace_pricin: str | None = None

    def __post_init__(self) -> None:
        if type(self.rok) is not int or self.rok < 1 or self.rok > 9999:
            raise ValueError("Rok musí být v rozsahu 1 až 9999.")
        if self.mesic is not None and (
            type(self.mesic) is not int or self.mesic < 1 or self.mesic > 12
        ):
            raise ValueError("Měsíc musí být v rozsahu 1 až 12, nebo chybět.")
        for nazev in (
            "pocet_celkem",
            "pocet_bez_dpn",
            "pocet_s_dpn",
            "pocet_dpn_delsi_nez_3",
            "pocet_zavaznych",
            "pocet_smrtelnych",
            "dny_dpn",
            "pocet_zsu",
            "pocet_umrti",
            "dny_hospitalizace",
        ):
            hodnota = getattr(self, nazev)
            if hodnota is not None and (type(hodnota) is not int or hodnota < 0):
                raise ValueError(f"{nazev} musí být nezáporné celé číslo, nebo chybět.")
        if self.prumerna_delka_ukoncene_dpn is not None:
            if type(self.prumerna_delka_ukoncene_dpn) is not Decimal:
                raise TypeError("Průměrná délka ukončené DPN musí být Decimal, nebo chybět.")
            if (
                not self.prumerna_delka_ukoncene_dpn.is_finite()
                or self.prumerna_delka_ukoncene_dpn < 0
            ):
                raise ValueError("Průměrná délka ukončené DPN nesmí být záporná.")


def _volitelny_pocet_zamestnancu(value: Decimal | int | str | None) -> Decimal | None:
    if value is None:
        return None
    return _prumerny_pocet_zamestnancu(value)


def _volitelne_hodiny(value: int | None) -> int | None:
    if value is None:
        return None
    return _cele_nezaporne(value, "Počet odpracovaných hodin")


def _prumerny_pocet_zamestnancu(value: Decimal | int | str) -> Decimal:
    if type(value) is bool or type(value) is float:
        raise TypeError(
            "Průměrný počet zaměstnanců se předává jako Decimal, celé číslo nebo text."
        )
    if type(value) is int:
        number = Decimal(value)
    elif type(value) is str:
        text = value.strip().replace(",", ".")
        if not text:
            raise ValueError("Průměrný počet zaměstnanců chybí.")
        try:
            number = Decimal(text)
        except Exception as exc:
            raise ValueError("Průměrný počet zaměstnanců není číslo.") from exc
    elif type(value) is Decimal:
        number = value
    else:
        raise TypeError(
            "Průměrný počet zaměstnanců se předává jako Decimal, celé číslo nebo text."
        )
    if not number.is_finite() or number < 0:
        raise ValueError("Průměrný počet zaměstnanců nesmí být záporný.")
    dvoumistne = number.quantize(Decimal("0.01"))
    if dvoumistne != number:
        raise ValueError(
            "Průměrný počet zaměstnanců má nejvýše dvě desetinná místa."
        )
    return dvoumistne


@dataclass(frozen=True, slots=True)
class ObdobiDpn:
    """Jedno období pracovní neschopnosti jednoho úrazu.

    Obě data mohou chybět. Chybějící údaj se nedoplňuje.
    """

    zahajeni: date | None = None
    ukonceni: date | None = None

    def __post_init__(self) -> None:
        _volitelne_datum(self.zahajeni, "Začátek DPN")
        _volitelne_datum(self.ukonceni, "Konec DPN")


@dataclass(frozen=True, slots=True)
class Hospitalizace:
    """Jedna hospitalizace v důsledku jednoho pracovního úrazu.

    Obě data mohou chybět. ``znama_delka`` je pak délka bez intervalu a sama
    neříká, že platí k rozhodnému dni. Druh úrazu se do těchto polí nepřenáší.
    """

    zahajeni: date | None = None
    ukonceni: date | None = None
    znama_delka: int | None = None
    znama_delka_plati_k_rozhodnemu_dni: bool | None = None

    def __post_init__(self) -> None:
        _volitelne_datum(self.zahajeni, "Začátek hospitalizace")
        _volitelne_datum(self.ukonceni, "Konec hospitalizace")
        if self.znama_delka is not None:
            _cele_nezaporne(self.znama_delka, "Známá délka hospitalizace")
        if self.znama_delka_plati_k_rozhodnemu_dni not in (None, True):
            raise ValueError(
                "Použitelnost známé délky hospitalizace k rozhodnému dni "
                "lze označit jen kladně. Chybějící údaj se předává jako None."
            )
        if (
            self.znama_delka_plati_k_rozhodnemu_dni is True
            and self.znama_delka is None
        ):
            raise ValueError(
                "Použitelnost známé délky hospitalizace vyžaduje samotnou délku."
            )


@dataclass(frozen=True, slots=True)
class AnonymizovanyPracovniUraz:
    """Jeden evidovaný případ úrazu jedné osoby.

    ``celkovy_pocet_zranenych`` se do výpočtu počtu úrazů nepřenáší jako
    násobitel. ``bez_pracovni_neschopnosti`` je jen kladné zjištění, že
    pracovní neschopnost nevznikla. ``s_pracovni_neschopnosti`` je jen
    kladné zjištění, že pracovní neschopnost vznikla. None znamená, že
    tento údaj chybí. Samotné chybějící datum zahájení DPN tyto příznaky
    nenahrazuje.

    ``zdroj`` rozlišuje současnou Knihu úrazů a historickou evidenci.
    None znamená neznámý zdroj a nepokládá se za Knihu úrazů.

    Datum vzniku a data DPN zůstávají v původní podobě pro pozdější
    výpočty. ``dpn_od`` a ``dpn_do`` jsou prvotní interval. Další období
    téhož úrazu jsou v ``dalsi_obdobi_dpn``. Základní klasifikace z nich
    nečte uživatelské nastavení.

    ``znama_delka_dpn`` je délka bez časového intervalu. Sama o sobě
    neříká, že platí k rozhodnému dni. To se označuje jen kladně.

    ``dpn_delsi_nez_3`` je jen u historického úrazu. True znamená
    potvrzené Ano, False potvrzené Ne a None údaj nezjištěný. Sama
    o sobě neurčuje počet dnů DPN.

    ``stav_hospitalizace`` je None, dokud není potvrzena hospitalizace
    nebo její absence. Samotný druh závažného úrazu ani chybějící seznam
    hospitalizací tuto absenci nepotvrzují.
    """

    datum_vzniku: date | None
    dpn_od: date | None = None
    dpn_do: date | None = None
    druh_urazu: str = ""
    bez_pracovni_neschopnosti: bool | None = None
    s_pracovni_neschopnosti: bool | None = None
    celkovy_pocet_zranenych: int | None = None
    zdroj: str | None = None
    znama_delka_dpn: int | None = None
    znama_delka_dpn_plati_k_rozhodnemu_dni: bool | None = None
    dpn_delsi_nez_3: bool | None = None
    stav_hospitalizace: str | None = None
    hospitalizace: tuple[Hospitalizace, ...] = ()
    dalsi_obdobi_dpn: tuple[ObdobiDpn, ...] = ()
    rok_vzniku: int | None = None
    mesic_vzniku: int | None = None

    def __post_init__(self) -> None:
        _volitelne_datum(self.datum_vzniku, "Datum vzniku")
        _volitelne_datum(self.dpn_od, "Začátek DPN")
        _volitelne_datum(self.dpn_do, "Konec DPN")
        if self.rok_vzniku is not None:
            if type(self.rok_vzniku) is not int or self.rok_vzniku < 1 or self.rok_vzniku > 9999:
                raise ValueError("Rok vzniku musí být v rozsahu 1 až 9999, nebo chybět.")
        if self.mesic_vzniku is not None:
            if type(self.mesic_vzniku) is not int or self.mesic_vzniku < 1 or self.mesic_vzniku > 12:
                raise ValueError("Měsíc vzniku musí být v rozsahu 1 až 12, nebo chybět.")
        if self.datum_vzniku is not None and self.rok_vzniku is not None:
            if self.datum_vzniku.year != self.rok_vzniku:
                raise ValueError("Datum vzniku musí patřit do uvedeného roku.")
        if self.datum_vzniku is not None and self.mesic_vzniku is not None:
            if self.datum_vzniku.month != self.mesic_vzniku:
                raise ValueError("Datum vzniku musí patřit do uvedeného měsíce.")
        object.__setattr__(self, "zdroj", _zdroj(self.zdroj))
        if type(self.druh_urazu) is not str:
            raise TypeError("Druh úrazu musí být text.")
        if self.bez_pracovni_neschopnosti not in (None, True):
            raise ValueError(
                "Úraz bez pracovní neschopnosti lze označit jen kladně. "
                "Chybějící údaj se předává jako None."
            )
        if self.s_pracovni_neschopnosti not in (None, True):
            raise ValueError(
                "Úraz s pracovní neschopností lze označit jen kladně. "
                "Chybějící údaj se předává jako None."
            )
        if self.celkovy_pocet_zranenych is not None:
            _cele_nezaporne(self.celkovy_pocet_zranenych, "Celkový počet zraněných")
        if self.znama_delka_dpn is not None:
            _cele_nezaporne(self.znama_delka_dpn, "Známá délka DPN")
        if self.znama_delka_dpn_plati_k_rozhodnemu_dni not in (None, True):
            raise ValueError(
                "Použitelnost známé délky DPN k rozhodnému dni lze označit jen kladně. "
                "Chybějící údaj se předává jako None."
            )
        if (
            self.znama_delka_dpn_plati_k_rozhodnemu_dni is True
            and self.znama_delka_dpn is None
        ):
            raise ValueError("Použitelnost známé délky DPN vyžaduje samotnou délku.")
        if self.dpn_delsi_nez_3 not in (None, True, False):
            raise ValueError(
                "Údaj DPN delší než 3 dny musí být Ano, Ne, nebo chybět."
            )
        object.__setattr__(self, "stav_hospitalizace", _stav_hospitalizace(self.stav_hospitalizace))
        object.__setattr__(self, "hospitalizace", _seznam_hospitalizaci(self.hospitalizace))
        object.__setattr__(self, "dalsi_obdobi_dpn", _seznam_obdobi_dpn(self.dalsi_obdobi_dpn))


def _stav_hospitalizace(value: str | None) -> str | None:
    if value is None:
        return None
    if type(value) is not str or value not in _STAVY_HOSPITALIZACE:
        raise ValueError(
            "Stav hospitalizace musí být potvrzená hospitalizace, "
            "potvrzená absence, nebo None pro neznámý stav."
        )
    return value


def _seznam_obdobi_dpn(
    value: tuple[ObdobiDpn, ...] | list[ObdobiDpn],
) -> tuple[ObdobiDpn, ...]:
    if type(value) not in (tuple, list):
        raise TypeError("Další období DPN musí být seznam záznamů.")
    for polozka in value:
        if type(polozka) is not ObdobiDpn:
            raise TypeError("Položka dalšího období DPN musí být ObdobiDpn.")
    return tuple(value)


def _seznam_hospitalizaci(
    value: tuple[Hospitalizace, ...] | list[Hospitalizace],
) -> tuple[Hospitalizace, ...]:
    if type(value) not in (tuple, list):
        raise TypeError("Hospitalizace úrazu musí být seznam záznamů.")
    for polozka in value:
        if type(polozka) is not Hospitalizace:
            raise TypeError("Položka hospitalizace musí být Hospitalizace.")
    return tuple(value)
