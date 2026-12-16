"""Známé celé texty druhu pracovního úrazu.

Čtyři texty se shodují s nabídkou Knihy úrazů. Text bez pracovní
neschopnosti v nabídce není; je to jen celé explicitní znění. Shoda je
vždy na celý text, ne na část slova.

Druh nepřesahující 3 kalendářní dny Kniha používá i pro úraz bez DPN.
Sám vznik DPN nepotvrzuje.
"""

from __future__ import annotations


DRUH_BEZ_PRACOVNI_NESCHOPNOSTI = "Bez pracovní neschopnosti"
DRUH_S_DPN_NEPRESAHUJICI_3 = (
    "pracovní úraz s pracovní neschopností nepřesahující 3 kalendářní dny"
)
DRUH_S_DPN_DELSI_NEZ_3 = (
    "pracovní úraz s pracovní neschopností delší než 3 kalendářní dny"
)
DRUH_ZAVAZNY = (
    "závažný pracovní úraz (hospitalizace více než 5 po sobě jdoucích dnů)"
)
DRUH_SMRTELNY = "smrtelný"

_BEZ_DPN = "bez"
_S_DPN_DO_3 = "do_3"
_S_DPN_NAD_3 = "nad_3"
_ZAVAZNY = "zavazny"
_SMRTELNY = "smrtelny"

_KATALOG = {
    DRUH_BEZ_PRACOVNI_NESCHOPNOSTI: _BEZ_DPN,
    DRUH_S_DPN_NEPRESAHUJICI_3: _S_DPN_DO_3,
    DRUH_S_DPN_DELSI_NEZ_3: _S_DPN_NAD_3,
    DRUH_ZAVAZNY: _ZAVAZNY,
    DRUH_SMRTELNY: _SMRTELNY,
}


def normalizovat_druh(druh_urazu: str) -> str:
    return " ".join(druh_urazu.split()).casefold()


_KATALOG_NORMALIZOVANY = {
    normalizovat_druh(text): kategorie for text, kategorie in _KATALOG.items()
}


def kategorie_druhu(druh_urazu: str) -> str | None:
    """Vrátí známou kategorii, jen když celý text druhu přesně odpovídá."""
    return _KATALOG_NORMALIZOVANY.get(normalizovat_druh(druh_urazu))


def druh_rika_bez_dpn(druh_urazu: str) -> bool:
    """Celý text výslovně říká, že pracovní neschopnost není.

    Neplatí pro druh nepřesahující 3 dny. Ten sám neexistenci DPN nepotvrzuje.
    """
    return kategorie_druhu(druh_urazu) == _BEZ_DPN


def druh_rika_dpn_nepresahujici_3(druh_urazu: str) -> bool:
    """Druh Knihy pro úraz s DPN do 3 dnů i pro úraz bez DPN."""
    return kategorie_druhu(druh_urazu) == _S_DPN_DO_3


def druh_rika_s_dpn(druh_urazu: str) -> bool:
    """Text sám tvrdí, že DPN vznikla.

    Druh nepřesahující 3 dny se vrací jako nepravda. Druh delší než 3 dny
    vznik tvrdí, ale bez začátku DPN se do ukazatele s DPN nepočítá.
    """
    return druh_rika_dpn_delsi_nez_3(druh_urazu)


def druh_rika_dpn_delsi_nez_3(druh_urazu: str) -> bool:
    return kategorie_druhu(druh_urazu) == _S_DPN_NAD_3


def druh_rika_dpn_ne_delsi_nez_3(druh_urazu: str) -> bool:
    """Druh výslovně říká, že nejde o DPN delší než 3 dny.

    Nevyplňuje tím počet kalendářních dnů ani vznik DPN.
    """
    return kategorie_druhu(druh_urazu) in (_BEZ_DPN, _S_DPN_DO_3)


def druh_je_zavazny(druh_urazu: str) -> bool:
    return kategorie_druhu(druh_urazu) == _ZAVAZNY


def druh_je_smrtelny(druh_urazu: str) -> bool:
    return kategorie_druhu(druh_urazu) == _SMRTELNY
