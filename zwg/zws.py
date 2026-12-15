"""ZWS parser/metrics for ZWG — the single source of truth for classification.

The parser and metrics are vendored in zwg/zws_vendor and the web UI's look in zwg/webui/zws
(verbatim copies of ZWS's files), so ZWG runs without a ZWS checkout.
"""
from __future__ import annotations

import os
import tempfile

from .zws_vendor.metrics import ZONE_BOUNDS, compute_metrics  # noqa: F401
from .zws_vendor.zwo_parser import ZwoParseError, parse_zwo  # noqa: F401

# ZWS's display defaults (workout_selector/settings.py DEFAULT_ZONE_BOUNDS / DEFAULT_ZONE_COLORS),
# used by the web UI. Bounds come from the vendored metrics; the colours are copied here.
DEFAULT_ZONE_BOUNDS = [[z, u] for z, u in ZONE_BOUNDS]
DEFAULT_ZONE_COLORS = {
    "1": "#9aa0a6", "2": "#4c8bf5", "3": "#34a853",
    "4": "#fbbc04", "5": "#ff9800", "6": "#ea4335",
}


def analyze_file(path: str):
    doc = parse_zwo(path)
    return doc, compute_metrics(doc)


def analyze_xml(xml: str, tmpdir: str):
    fd, path = tempfile.mkstemp(suffix=".zwo", dir=tmpdir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(xml)
        return analyze_file(path)
    finally:
        os.unlink(path)
