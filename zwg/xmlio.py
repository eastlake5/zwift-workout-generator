"""Render a Workout as Zwift .zwo XML."""
from __future__ import annotations

import xml.etree.ElementTree as ET

from .model import Workout

AUTHOR = "ZWG v2"
TAG = "zwg-generated"


def _p(v: float) -> str:
    return f"{v:.2f}"


def render(w: Workout, description: str = "", tag: str = TAG) -> str:
    root = ET.Element("workout_file")
    ET.SubElement(root, "author").text = AUTHOR
    ET.SubElement(root, "name").text = w.name
    ET.SubElement(root, "description").text = description
    ET.SubElement(root, "sportType").text = "bike"
    tags = ET.SubElement(root, "tags")
    ET.SubElement(tags, "tag", name=tag)
    wo = ET.SubElement(root, "workout")
    for s in w.segs:
        if s.kind in ("warmup", "cooldown", "ramp"):
            tag = {"warmup": "Warmup", "cooldown": "Cooldown", "ramp": "Ramp"}[s.kind]
            el = ET.SubElement(wo, tag, Duration=str(s.dur), PowerLow=_p(s.lo), PowerHigh=_p(s.hi))
        elif s.kind == "steady":
            el = ET.SubElement(wo, "SteadyState", Duration=str(s.dur), Power=_p(s.p))
        elif s.kind == "intervals":
            el = ET.SubElement(wo, "IntervalsT", Repeat=str(s.reps), OnDuration=str(s.on),
                               OffDuration=str(s.off), OnPower=_p(s.on_p), OffPower=_p(s.off_p))
        elif s.kind == "freeride":
            el = ET.SubElement(wo, "FreeRide", Duration=str(s.dur))
        else:
            raise ValueError(s.kind)
        if s.cad:
            el.set("Cadence", str(s.cad))
        if s.kind == "intervals" and s.cad_rest:
            el.set("CadenceResting", str(s.cad_rest))
        for off, msg in s.events:
            ET.SubElement(el, "textevent", timeoffset=str(off), message=msg)
    ET.indent(root, space="    ")
    return ET.tostring(root, encoding="unicode") + "\n"
