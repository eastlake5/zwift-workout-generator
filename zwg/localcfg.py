"""Site-specific settings, kept out of the published code.

The default output folder is read from `zwg.local.json` at the project root (git-ignored),
{"out": "/path/to/output"}, or from the ZWG_OUT environment variable, which wins. With
neither, output goes to /tmp.
"""
from __future__ import annotations

import json
import os
from typing import Optional

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.environ.get("ZWG_LOCAL_CONFIG", os.path.join(PROJECT, "zwg.local.json"))


def _load() -> dict:
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


_cfg = _load()

OUT: Optional[str] = os.environ.get("ZWG_OUT") or _cfg.get("out") or None
