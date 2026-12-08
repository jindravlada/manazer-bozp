"""Vstup `python -m tests`. Aplikaci nenačítá."""

from __future__ import annotations

import sys

from tests.sandbox_runner import main

raise SystemExit(main(sys.argv[1:]))
