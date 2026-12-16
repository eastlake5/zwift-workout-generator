"""Hard constraints H1–H10 + ZWS round-trip intent checks."""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, List

from .model import Workout, on_grid, ramp_dose, zone_of


AEROBIC_ARCHETYPES = {"steady_aerobic", "endurance_with_bursts", "aerobic_with_breaks"}   # the easy riding *is* the workout


def work_dose(w: Workout) -> Dict[int, int]:
    """Seconds of effort per zone (Z3+), counting work/activation segments only."""
    d: Dict[int, int] = defaultdict(int)
    for s in w.segs:
        if s.role not in ("work", "activation", "primer"):
            continue
        if s.kind == "intervals":
            d[zone_of(s.on_p)] += s.reps * s.on
            if s.off_p >= 0.76:
                d[zone_of(s.off_p)] += s.reps * s.off
        elif s.kind == "steady" and s.p is not None:
            d[zone_of(s.p)] += s.dur
        elif s.kind == "ramp":
            for z, sec in ramp_dose(s.dur, s.lo, s.hi).items():
                d[z] += sec
    return {z: v for z, v in d.items() if z >= 3}


def first_hard_offset(w: Workout) -> int:
    t = 0
    for s in w.segs:
        if s.kind == "intervals" and s.on_p >= 1.05:
            return t
        if s.kind in ("steady", "ramp") and s.max_power() >= 1.05:
            return t
        t += s.total
    return t


def _on_1pct(p: float) -> bool:
    return abs(p * 100 - round(p * 100)) < 1e-6


def hard_violations(w: Workout, doc, m) -> List[str]:
    v: List[str] = []
    D = m.duration_sec
    short = D <= 1800
    # H1
    if not 900 <= D <= 180 * 60:
        v.append("H1:duration")
    # H2
    if m.if_frac is None:
        v.append("H2:no-if")
        return v
    if m.if_frac > (1.30 if short else 1.15):
        v.append("H2:if-cap")
    if m.tss / (D / 3600.0) > (175 if short else 100):
        v.append("H2:tss-per-hour")
    if w.if_range and not (w.if_range[0] <= m.if_frac <= w.if_range[1]):
        v.append("H2:if-range")
    # H3
    dose = work_dose(w)
    if dose.get(3, 0) > 3600 or dose.get(4, 0) > 48 * 60:
        v.append("H3:dose-z3z4")
    hi = dose.get(5, 0) + dose.get(6, 0) + dose.get(7, 0)
    if hi > (20 * 60 if m.primary_type == "anaerobic" else 30 * 60):
        v.append("H3:dose-z5plus")
    if dose.get(7, 0) > 600:
        v.append("H3:dose-z7")
    # H4
    if dose.get(5, 0) + dose.get(6, 0) + dose.get(7, 0) > 0 and first_hard_offset(w) < (180 if short else 300):
        v.append("H4:warmup")
    # H5
    cd = w.segs[-1]
    if cd.kind != "cooldown" or cd.dur < (300 if D > 3600 else 180):
        v.append("H5:cooldown")
    # H6 recoveries
    segs = w.segs
    for i, s in enumerate(segs):
        pairs = []
        if s.kind == "intervals" and s.off_p <= 0.75 and s.role in ("work", "activation", "primer"):
            pairs.append((s.on, s.on_p, s.off, s.off_p))
        elif s.kind == "steady" and s.role == "work" and i + 1 < len(segs) and segs[i + 1].role == "rest":
            pairs.append((s.dur, s.p, segs[i + 1].dur, segs[i + 1].p))
        elif s.kind == "ramp" and s.role == "work" and i + 1 < len(segs) and segs[i + 1].role == "rest":
            pairs.append((s.dur, round((s.lo + s.hi) / 2, 2), segs[i + 1].dur, segs[i + 1].p))
        for on, onp, off, offp in pairs:
            z = zone_of(onp)
            ratio = off / on
            if (z == 7 and ratio < 3) or (z == 6 and ratio < 0.5) or (z == 5 and on >= 60 and ratio < 0.5):
                v.append(f"H6:rest-ratio-z{z}")
            if not 0.40 <= offp <= 0.75:
                v.append("H6:rest-power")
        if s.role == "rest" and s.p is not None and not 0.40 <= s.p <= 0.75:
            v.append("H6:rest-power")
    # H7 grid
    for s in segs:
        if s.kind == "intervals":
            # an off-phase may be off-grid when the on+off cycle is on it (10/170, 10/350 sprints)
            grid_ok = on_grid(s.on) and (on_grid(s.off) or on_grid(s.on + s.off))
        else:
            grid_ok = on_grid(s.dur)
        if not grid_ok:
            v.append("H7:duration-grid")
            break
        if any(not _on_1pct(p) for p in s.powers()):
            v.append("H7:power-grid")
            break
    # H8
    mx = max(s.max_power() for s in segs)
    if mx > (3.0 if w.sprint_ok else 2.0):
        v.append("H8:max-power")
    # H9
    if len(w.blocks) > 4 or len(doc.steps) > 200:
        v.append("H9:complexity")
    # H11: no aimless easy riding after the main set (intentional aerobic finish exempt)
    if w.archetype not in AEROBIC_ARCHETYPES:
        last = max((i for i, s in enumerate(segs) if s.role in ("work", "activation", "freeride")), default=None)
        if last is not None:
            tail = sum(s.total for s in segs[last + 1:] if s.kind != "cooldown" and s.role != "finish")
            if tail > max(300, 0.1 * D):
                v.append("H11:easy-tail")
    # T1: coaching density 20–60 per hour (only when coaching text is present)
    n_ev = sum(len(s.events) for s in segs)
    if n_ev and not 20 <= n_ev / (D / 3600.0) <= 60:
        v.append("T1:coaching-rate")
    # free ride <=20%
    if sum(s.total for s in segs if s.kind == "freeride") > 0.2 * D:
        v.append("FR:share")
    return v


def intent_violations(w: Workout, doc, m) -> List[str]:
    """ZWS round-trip: parse clean, classification matches the intent (H10)."""
    v = []
    if doc.warnings:
        v.append("ZWS:parse-warnings")
    if m.primary_type not in w.accept_types:
        v.append(f"ZWS:type={m.primary_type}")
    subs = set(m.sub_types)
    if not w.require_sub <= subs:
        v.append("ZWS:missing-sub")
    if w.require_any_sub and not (w.require_any_sub & subs):
        v.append("ZWS:missing-sub")
    return v
