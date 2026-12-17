"""Bezpečný náhled rozložení aktualizací záznamu.

Spouští se mimo testy a mimo ostrou databázi. Ještě před importem aplikace
přesměruje domovský adresář do dočasné složky, takže ani případný pozdější
import služeb nesáhne na uživatelská data.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

_KOREN = Path(__file__).resolve().parents[1]
if str(_KOREN) not in sys.path:
    sys.path.insert(0, str(_KOREN))


def main() -> None:
    docasny_domov = Path(tempfile.mkdtemp(prefix="manazer-bozp-nahled-aktualizaci-"))
    patch.object(Path, "home", return_value=docasny_domov).start()

    from PySide6.QtWidgets import QApplication

    from core.theme.app_style import apply_app_style
    from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import vytvor_nahled

    for modul in (
        "moduly.kniha_urazu.sluzby.accident_reporting_obligations",
        "moduly.kniha_urazu.sluzby.accident_record_version_service",
    ):
        patch.multiple(
            modul,
            employer_union_organization_active=lambda: True,
            employer_bozp_representative_active=lambda: False,
        ).start()

    aplikace = QApplication([])
    apply_app_style(aplikace)
    okno = vytvor_nahled()
    okno.show()
    raise SystemExit(aplikace.exec())


if __name__ == "__main__":
    main()
