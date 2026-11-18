"""Texty záložky Novinky BOZP."""

TAB_NOVINKY = "Novinky BOZP"
ACTION_CHECK = "Zkontrolovat novinky"
AUTO_CHECK_LABEL = "Automatická kontrola"
SETTINGS_AUTO_LABEL = "Automaticky kontrolovat novinky v pondělí od 9:00"

COL_WEEK = 0
COL_PERIOD = 1
COL_ISSUED = 2
COL_READ = 3
COL_KIND = 4
COLUMN_HEADERS = ["Týden", "Období", "Vydáno", "Čtení", "Povaha"]

READ_LABEL = "Přečteno"
UNREAD_LABEL = "Nepřečteno"
FICTIONAL_LABEL = "Fiktivní zkušební přehled"
ORDINARY_LABEL = "Běžný přehled"
FICTIONAL_WEEKS = frozenset({"2026-W45", "2026-W46"})
FICTIONAL_BANNER = (
    "Toto je fiktivní zkušební přehled. "
    "Neobsahuje skutečné informace a nesmí se použít jako podklad pro praxi."
)

STATUS_EMPTY = "Zatím není uložený žádný přehled."
STATUS_CHECKING = "Kontroluji novinky…"
STATUS_STORED = "Nové přehledy jsou uložené."
STATUS_UNCHANGED = "Žádné nové přehledy."
STATUS_KEPT = "Novinky se nepodařilo načíst. Zůstává poslední platný přehled."
DETAIL_EMPTY = "Vyberte přehled v seznamu."

CATEGORY_LABELS = {
    "pravni_predpis": "Právní předpis",
    "metodicky_pokyn": "Metodický pokyn",
    "kontrolni_cinnost": "Kontrolní činnost",
    "technicka_norma": "Technická norma",
    "evropsky_predpis": "Evropský předpis",
    "ostatni": "Ostatní",
}
STATUS_LABELS = {
    "novinky": "Novinky",
    "bez_podstatnych_novinek": "Bez podstatných novinek",
}
