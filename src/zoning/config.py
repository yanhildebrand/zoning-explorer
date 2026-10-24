"""Paths and configuration loading."""

from __future__ import annotations

import os
from functools import cache
from pathlib import Path

import yaml

ROOT = Path(os.environ.get("ZX_ROOT", Path(__file__).resolve().parents[2]))
CONFIG_DIR = ROOT / "config"
DATA = ROOT / "data"
RAW = DATA / "raw"
INTERIM = DATA / "interim"
PROCESSED = DATA / "processed"
RESULTS = ROOT / "results"
APP_DATA = ROOT / "app" / "data"
FIGURES = ROOT / "docs" / "figures"


@cache
def load(name: str) -> dict:
    """Load ``config/<name>.yaml``."""
    with open(CONFIG_DIR / f"{name}.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def ensure_dirs() -> None:
    for d in (RAW, INTERIM, PROCESSED, RESULTS, APP_DATA, FIGURES):
        d.mkdir(parents=True, exist_ok=True)
