"""Sonda nepodporovaného spuštění. Při správné zábraně se tento modul nenačte."""

from __future__ import annotations

import os
from pathlib import Path

marker = os.environ.get("MANAZER_BOZP_REJECT_MARKER")
if marker:
    Path(marker).write_text("loaded\n", encoding="utf-8")
raise SystemExit("sonda se neměla spustit")
