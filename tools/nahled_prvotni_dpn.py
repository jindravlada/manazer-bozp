"""Náhled změny prvotní DPN mimo ostrou databázi.

Ještě před importem aplikace přesměruje domovský adresář do dočasné složky.
Produkční automatika ani migrace historie se nespouštějí.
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
    docasny_domov = Path(tempfile.mkdtemp(prefix="manazer-bozp-nahled-prvotni-dpn-"))
    patch.object(Path, "home", return_value=docasny_domov).start()

    from PySide6.QtWidgets import QApplication

    from core.theme.app_style import apply_app_style
    from moduly.kniha_urazu.nahled_prvotni_dpn import sestavit_nahled, zobraz_nahled

    for modul in (
        "moduly.kniha_urazu.sluzby.accident_reporting_obligations",
        "moduly.kniha_urazu.sluzby.accident_record_version_service",
    ):
        patch.multiple(
            modul,
            employer_union_organization_active=lambda: True,
            employer_bozp_representative_active=lambda: True,
        ).start()

    aplikace = QApplication([])
    apply_app_style(aplikace)
    panel, dialog = sestavit_nahled()
    zobraz_nahled(panel, dialog)
    raise SystemExit(aplikace.exec())


if __name__ == "__main__":
    main()
