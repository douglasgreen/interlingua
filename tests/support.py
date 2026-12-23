"""Shared test helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CONFORMANCE_DIR = Path(__file__).resolve().parent / "conformance"
DATA_DIR = ROOT / "data"


def load_fixture(name: str) -> Any:
    with (CONFORMANCE_DIR / name).open("r", encoding="utf-8") as handle:
        return json.load(handle)
