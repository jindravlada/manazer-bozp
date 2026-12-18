"""Trvalé vstupy a nastavení statistik.

Měsíční údaje jsou za celou organizaci, nejvýše jeden záznam na rok a měsíc.
Profily ukládají parametry výpočetního jádra. Cíle, kategorie a hranice
evidence jsou nastavení, ne vypočtené ukazatele a ne evidence úrazů.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import Boolean, CheckConstraint, Date, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from core.database.base import Base
from moduly.statistiky.jadro.dny_dpn import (
    ROZSAH_POUZE_PROBIHAJICI_DPN,
    ROZSAH_POUZE_UKONCENE_DPN,
    ROZSAH_VSECHNY_DPN,
)
from moduly.statistiky.jadro.hospitalizace import (
    METODA_DNU_HOSPITALIZACE_A,
    METODA_DNU_HOSPITALIZACE_B,
)
from moduly.statistiky.jadro.profil import METODA_DNU_DPN_A, METODA_DNU_DPN_B


def _omezeni_kategorie(
    prefix: str,
    *,
    horni_mimo_pasmo: bool = False,
) -> tuple[CheckConstraint | UniqueConstraint, ...]:
    rozsah = (
        "horni_hranice IS NULL OR horni_hranice > dolni_hranice"
        if horni_mimo_pasmo
        else "horni_hranice IS NULL OR horni_hranice >= dolni_hranice"
    )
    return (
        UniqueConstraint("poradi", name=f"uq_{prefix}_poradi"),
        UniqueConstraint("nazev", name=f"uq_{prefix}_nazev"),
        CheckConstraint("poradi >= 1", name=f"ck_{prefix}_poradi"),
        CheckConstraint("dolni_hranice >= 0", name=f"ck_{prefix}_dolni"),
        CheckConstraint(rozsah, name=f"ck_{prefix}_rozsah"),
    )


class UlozenyMesicniVstup(Base):
    __tablename__ = "statisticke_mesicni_vstupy"
    __table_args__ = (
        UniqueConstraint("rok", "mesic", name="uq_statisticke_mesicni_rok_mesic"),
        CheckConstraint("rok >= 1 AND rok <= 9999", name="ck_statisticke_mesicni_rok"),
        CheckConstraint("mesic >= 1 AND mesic <= 12", name="ck_statisticke_mesicni_mesic"),
        CheckConstraint(
            "odpracovane_hodiny IS NULL OR odpracovane_hodiny >= 0",
            name="ck_statisticke_mesicni_hodiny",
        ),
        CheckConstraint(
            "prumerny_pocet_zamestnancu IS NOT NULL OR odpracovane_hodiny IS NOT NULL",
            name="ck_statisticke_mesicni_udaj",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rok: Mapped[int] = mapped_column(Integer, nullable=False)
    mesic: Mapped[int] = mapped_column(Integer, nullable=False)
    prumerny_pocet_zamestnancu: Mapped[str | None] = mapped_column(String(32), nullable=True)
    odpracovane_hodiny: Mapped[int | None] = mapped_column(Integer, nullable=True)


class UlozenyStatistickyProfil(Base):
    __tablename__ = "statisticke_profily"
    __table_args__ = (
        UniqueConstraint("identifikator", name="uq_statisticke_profily_identifikator"),
        CheckConstraint(
            "minimalni_delka_dpn_ltifr >= 1",
            name="ck_statisticke_profily_delka_ltifr",
        ),
        CheckConstraint(
            "minimalni_delka_dpn_soucet >= 1",
            name="ck_statisticke_profily_delka_soucet",
        ),
        CheckConstraint(
            "minimalni_delka_hospitalizace >= 1",
            name="ck_statisticke_profily_delka_hospitalizace",
        ),
        CheckConstraint(
            "(maximalni_delka_neomezena = 1 AND maximalni_delka_dpn IS NULL) OR "
            "(maximalni_delka_neomezena = 0 AND maximalni_delka_dpn >= 1)",
            name="ck_statisticke_profily_maximalni_delka",
        ),
        CheckConstraint(
            f"metoda_dnu_dpn IN ('{METODA_DNU_DPN_A}', '{METODA_DNU_DPN_B}')",
            name="ck_statisticke_profily_metoda_dpn",
        ),
        CheckConstraint(
            f"metoda_dnu_hospitalizace IN "
            f"('{METODA_DNU_HOSPITALIZACE_A}', '{METODA_DNU_HOSPITALIZACE_B}')",
            name="ck_statisticke_profily_metoda_hospitalizace",
        ),
        CheckConstraint(
            f"rozsah_dpn IN ('{ROZSAH_VSECHNY_DPN}', '{ROZSAH_POUZE_UKONCENE_DPN}', "
            f"'{ROZSAH_POUZE_PROBIHAJICI_DPN}')",
            name="ck_statisticke_profily_rozsah",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    identifikator: Mapped[str] = mapped_column(String(80), nullable=False)
    nazev: Mapped[str] = mapped_column(String(200), nullable=False)
    popis: Mapped[str | None] = mapped_column(Text, nullable=True)
    koeficient_cetnosti: Mapped[str] = mapped_column(String(64), nullable=False)
    koeficient_ltifr: Mapped[str] = mapped_column(String(64), nullable=False)
    koeficient_ltisr: Mapped[str] = mapped_column(String(64), nullable=False)
    minimalni_delka_dpn_ltifr: Mapped[int] = mapped_column(Integer, nullable=False)
    zahrnout_smrtelne_do_ltifr: Mapped[bool] = mapped_column(Boolean, nullable=False)
    minimalni_delka_dpn_soucet: Mapped[int] = mapped_column(Integer, nullable=False)
    zahrnout_den_vzniku_urazu: Mapped[bool] = mapped_column(Boolean, nullable=False)
    maximalni_delka_dpn: Mapped[int | None] = mapped_column(Integer, nullable=True)
    maximalni_delka_neomezena: Mapped[bool] = mapped_column(Boolean, nullable=False)
    metoda_dnu_dpn: Mapped[str] = mapped_column(String(8), nullable=False)
    rozsah_dpn: Mapped[str] = mapped_column(String(40), nullable=False)
    minimalni_delka_hospitalizace: Mapped[int] = mapped_column(Integer, nullable=False)
    zahrnout_den_vzniku_hospitalizace: Mapped[bool] = mapped_column(Boolean, nullable=False)
    metoda_dnu_hospitalizace: Mapped[str] = mapped_column(String(8), nullable=False)
    nemenny: Mapped[bool] = mapped_column(Boolean, nullable=False)


class UlozenyRocniCil(Base):
    __tablename__ = "statisticke_rocni_cile"
    __table_args__ = (
        CheckConstraint("rok >= 1 AND rok <= 9999", name="ck_statisticke_rocni_cile_rok"),
        CheckConstraint(
            "cetnost_vsech IS NOT NULL OR cetnost_s_dpn IS NOT NULL OR "
            "cetnost_dpn_delsi_nez_3 IS NOT NULL OR ltifr IS NOT NULL OR ltisr IS NOT NULL OR "
            "pocet_celkem IS NOT NULL OR pocet_bez_dpn IS NOT NULL OR pocet_s_dpn IS NOT NULL OR "
            "pocet_dpn_delsi_nez_3 IS NOT NULL OR pocet_zavaznych IS NOT NULL OR "
            "pocet_smrtelnych IS NOT NULL OR prumerna_delka_ukoncene_dpn IS NOT NULL",
            name="ck_statisticke_rocni_cile_udaj",
        ),
    )

    rok: Mapped[int] = mapped_column(Integer, primary_key=True)
    cetnost_vsech: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cetnost_s_dpn: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cetnost_dpn_delsi_nez_3: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ltifr: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ltisr: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pocet_celkem: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pocet_bez_dpn: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pocet_s_dpn: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pocet_dpn_delsi_nez_3: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pocet_zavaznych: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pocet_smrtelnych: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prumerna_delka_ukoncene_dpn: Mapped[str | None] = mapped_column(String(64), nullable=True)


class _KategorieEvidence:
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    poradi: Mapped[int] = mapped_column(Integer, nullable=False)
    nazev: Mapped[str] = mapped_column(String(120), nullable=False)
    dolni_hranice: Mapped[int] = mapped_column(Integer, nullable=False)
    horni_hranice: Mapped[int | None] = mapped_column(Integer, nullable=True)


class UlozenaVekovaKategorie(_KategorieEvidence, Base):
    """Věkové pásmo v celých letech. Obě hranice jsou včetně."""

    __tablename__ = "statisticke_vekove_kategorie"
    __table_args__ = _omezeni_kategorie("statisticke_vekove_kategorie")


class UlozenaKategorieDelkyZamestnani(_KategorieEvidence, Base):
    """Délka zaměstnání v celých měsících. Dolní hranice je včetně, horní už mimo pásmo."""

    __tablename__ = "statisticke_kategorie_delky_zamestnani"
    __table_args__ = _omezeni_kategorie(
        "statisticke_kategorie_delky_zamestnani",
        horni_mimo_pasmo=True,
    )


class UlozenaHraniceEvidence(Base):
    """První den živé evidence. Nevyplněná tabulka znamená, že hranice není stanovena."""

    __tablename__ = "statisticke_nastaveni"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_statisticke_nastaveni_jediny"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    hranice_zive_evidence: Mapped[date | None] = mapped_column(Date, nullable=True)
