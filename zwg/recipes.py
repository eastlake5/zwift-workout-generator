"""Workout composition: frame (warmup/activation/cooldown) + main-set blocks + filler.

Standard templates and variation axes. Every recipe returns a
Workout describing its intent (accepted primary_types, required sub_types, IF
range) so the validator can round-trip it through ZWS.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from . import blocks as B
from .blocks import BuildFail
from .model import (NAME_MAX, Block, Seg, TYPE_LABEL, Workout, ZONE_LABEL, fit_name, pick_dur,
                    pick_power, qdur)

# primary_type in intensity order (mixed is the exception and always comes last)
STANDARD_TYPES = ["recovery", "endurance", "tempo", "threshold", "vo2", "anaerobic", "mixed"]
# standard batch mix by ZWS primary_type, in % (overridable per type)
DEFAULT_TYPE_PCT = {"recovery": 5, "endurance": 20, "tempo": 20, "threshold": 15, "vo2": 15,
                    "anaerobic": 10, "mixed": 15}
AXES = ["mix", "ou", "sst", "surge", "atk", "pyr", "ladder", "ramp", "micro", "hi", "short", "long", "cad", "fr"]
# default axis mix, as relative weights: equal, i.e. 100/14 = 7.1% of the variation slots
# each (axes are given in % like the types; unspecified axes share the rest)
DEFAULT_AXIS_WEIGHT = {a: 1.0 for a in AXES}
# primary_types each variation axis can land on (pairs whose candidates rarely pass the checks are
# left out). recovery has no variation axis: always standard.
AXIS_TYPES = {
    "mix": {"threshold", "anaerobic", "mixed"},
    "ou": {"tempo", "threshold", "anaerobic", "mixed"},
    "sst": {"tempo", "threshold"},    # "mixed" would hinge on a primer: the power hardly varies
    "surge": {"endurance", "tempo", "threshold", "anaerobic"},
    "atk": {"tempo", "threshold", "mixed"},
    "pyr": {"threshold", "vo2", "anaerobic"},
    "ladder": {"tempo", "threshold", "vo2", "anaerobic", "mixed"},
    "ramp": {"tempo", "threshold", "vo2", "anaerobic", "mixed"},
    "micro": {"vo2", "anaerobic"},
    "hi": {"anaerobic"},
    "short": {"threshold", "vo2", "anaerobic"},
    "long": {"endurance", "tempo"},
    "cad": {"endurance", "tempo", "threshold", "vo2", "anaerobic"},
    "fr": {"endurance", "tempo", "threshold", "vo2", "anaerobic", "mixed"},
}
# Most of an axis's slots may go to one type at most this share (cli.assign_axes). surge on the
# aerobic types: endurance
# has few other axes and would otherwise take most surge slots; tempo already gets surge-like
# over-unders from the ou axis. atk on tempo: late attacks only, so most slots stay with threshold / mixed.
# sst on tempo: short form only.
AXIS_TYPE_CAP = {"surge": {"endurance": 0.30, "tempo": 0.20}, "atk": {"tempo": 0.20}, "sst": {"tempo": 0.30},
                 "ramp": {"tempo": 0.30}}
AXIS_LABEL = {"mix": "mixed-zone", "ou": "over-under", "sst": "sweet spot over-under", "surge": "surges", "atk": "attacks", "pyr": "pyramid", "ladder": "ladder", "ramp": "ramps",
              "micro": "micro intervals", "hi": "very high intensity", "short": "short",
              "long": "long ride", "cad": "cadence drills", "fr": "free ride"}
# duration (min) used by standard templates
STD_DURATION_MIN = {"recovery": (30, 60), "endurance": (60, 120), "tempo": (55, 75), "threshold": (50, 75),
                    "vo2": (40, 65), "anaerobic": (45, 60), "mixed": (50, 75)}
# IF range per primary_type, enforced for standard workouts (H2)
STD_IF_RANGE = {"recovery": (0.465, 0.576), "endurance": (0.55, 0.738), "tempo": (0.665, 0.845),
                "threshold": (0.736, 0.909), "vo2": (0.754, 0.961), "anaerobic": (0.763, 1.12),
                "mixed": (0.691, 0.915)}
INTENSE = {"tempo", "threshold", "vo2", "anaerobic", "mixed"}


# --------------------------------------------------------------------------- frame
# --warmup-weights: Warmup element length levels per total duration (min, inclusive
# upper bound) -> {level: (lo, hi) s}. short
# keeps H4 (>=5 min before Z5+ work, 3 min up to 30 min). recovery keeps its own 3–5 min.
WARMUP_LEVELS = [
    (30, {"short": (180, 180), "middle": (240, 300), "long": (360, 420)}),
    (45, {"short": (300, 300), "middle": (360, 480), "long": (540, 600)}),
    (60, {"short": (300, 300), "middle": (360, 480), "long": (600, 720)}),
    (90, {"short": (300, 360), "middle": (480, 600), "long": (720, 900)}),
    (1e9, {"short": (480, 600), "middle": (720, 900), "long": (900, 1200)}),
]
WARMUP_KEYS = ["short", "middle", "long"]
WARMUP_WEIGHTS: Optional[Dict[str, float]] = None     # None = the duration-band ranges below
PRIMER_MODES = ["auto", "on", "off"]
PRIMER_MODE = "auto"


def set_frame_options(warmup_weights: Optional[Dict[str, float]], primer_mode: str = "auto") -> None:
    """Per-batch options (cli.run_batch): Warmup length levels and primer auto/on/off."""
    global WARMUP_WEIGHTS, PRIMER_MODE
    WARMUP_WEIGHTS = dict(warmup_weights) if warmup_weights else None
    PRIMER_MODE = primer_mode


def _wpick(rng, pairs):
    r, acc = rng.random() * sum(w for _, w in pairs), 0.0
    for v, w in pairs:
        acc += w
        if r < acc:
            return v
    return pairs[-1][0]


def _frame(rng, D: int, easy: bool = False) -> Tuple[Seg, Seg]:
    """Warmup / cooldown sized by total duration (H4, H5)."""
    m = D / 60
    if easy:
        wu, cd = pick_dur(rng, 180, 300), pick_dur(rng, 180, 300)
        return (Seg("warmup", "warmup", dur=wu, lo=0.40, hi=pick_power(rng, 0.50, 0.55)),
                Seg("cooldown", "cooldown", dur=cd, lo=pick_power(rng, 0.50, 0.55), hi=0.40))
    if m <= 30:
        wr, cr = (180, 300), (180, 240)
    elif m <= 45:
        wr, cr = (300, 480), (180, 360)
    elif m <= 60:
        wr, cr = (300, 600), (180, 360)
    elif m <= 90:
        wr, cr = (480, 720), (300, 600)
    else:
        wr, cr = (600, 900), (300, 600)
    if WARMUP_WEIGHTS:     # --warmup-weights: pick a level, then a length in that level's range
        lv = _wpick(rng, [(k, w) for k, w in WARMUP_WEIGHTS.items() if w > 0])
        wr = next(r for lim, r in WARMUP_LEVELS if m <= lim)[lv]
    wu = Seg("warmup", "warmup", dur=pick_dur(rng, *wr), lo=pick_power(rng, 0.40, 0.55),
             hi=pick_power(rng, 0.70, 0.80))
    cd = Seg("cooldown", "cooldown", dur=pick_dur(rng, *cr), lo=pick_power(rng, 0.65, 0.75),
             hi=pick_power(rng, 0.40, 0.50))
    return wu, cd


# primers: spike(s) right after the Warmup element, then 120–350 s easy before the main set.
# Odds by the planned ZWS primary_type (tempo drops the primer when the main set has nothing
# >=90% FTP, see apply_primer_rule). endurance / recovery: never.
PRIMER_TYPE_RATE = {"tempo": 0.36, "threshold": 0.22, "vo2": 0.32, "anaerobic": 0.19, "mixed": 0.23}
ZONE_TYPE = {3: "tempo", 4: "threshold", 5: "vo2", 6: "anaerobic", 7: "anaerobic"}
TEMPO_PRIMER_MIN = 0.90   # tempo keeps a primer only with an effort >= this in the main set
PRIMER_PEAK = {3: (1.05, 1.15), 4: (1.09, 1.20), 5: (1.09, 1.25), 6: (1.15, 1.30), 7: (1.15, 1.30)}
PRIMER_SPRINT_P = {3: 0.15, 4: 0.40, 5: 0.35, 6: 0.50, 7: 0.50}   # share of 10 s / 50 s sprint openers
BUILDUP_PROB = 0.08   # sustained 1–3 min @90–100% "build-up" (distinct from spike primers)


def _primer(rng, mz: int) -> Tuple[List[Seg], str]:
    """One spike primer: single, repeated or progressive."""
    mz = min(max(mz, 3), 7)
    r = rng.random()
    segs: List[Seg] = []
    last_off = 0
    if r < 0.37:
        d = rng.choice([30, 30, 30, 45, 60])
        p = pick_power(rng, *PRIMER_PEAK[mz])
        segs.append(Seg("steady", "primer", dur=d, p=p, label="Primer"))
        desc = f"{d}s at {round(p * 100)}% FTP"
    elif r < 0.84:
        if rng.random() < PRIMER_SPRINT_P[mz]:
            n, on, off, p = rng.choice([3, 4, 4]), 10, 50, pick_power(rng, 1.70, 1.80)
        else:
            n, on, off, p = rng.choice([3, 3, 4]), 30, 30, pick_power(rng, 1.05, 1.15)
        segs.append(Seg("intervals", "primer", reps=n, on=on, off=off, on_p=p, off_p=0.50, label="Primer"))
        last_off = off
        desc = f"{n} x {on}s at {round(p * 100)}% FTP"
    else:
        a = rng.choice([0.90, 0.95])
        steps = [round(a + 0.10 * i, 2) for i in range(3)]
        for i, p in enumerate(steps):
            if i:
                segs.append(Seg("steady", "primer", dur=30, p=0.50, label="Primer"))
            segs.append(Seg("steady", "primer", dur=30, p=p, label="Primer"))
        desc = "3 x 30s building " + "-".join(str(round(p * 100)) for p in steps) + "% FTP"
    # easy gap after a primer
    gap = max(60, qdur(rng.choice([120, 150, 150, 180, 180, 180, 210, 240, 300, 330]) - last_off))
    segs.append(Seg("steady", "filler", dur=gap, p=pick_power(rng, 0.50, 0.60), label="Easy"))
    return segs, desc


def _primer_prob(target: Optional[str], main_zone: Optional[int]) -> float:
    if main_zone is None or PRIMER_MODE == "off":
        return 0.0
    t = target if target in PRIMER_TYPE_RATE else ZONE_TYPE.get(min(main_zone, 7)) if target is None else None
    if t is None:
        return 0.0
    return 1.0 if PRIMER_MODE == "on" else PRIMER_TYPE_RATE[t]


def _pre(rng, D: int, target: Optional[str], main_zone: Optional[int], settle_prob: float = 0.5
         ) -> Tuple[List[Seg], str]:
    """Everything between the Warmup element and the main set: spike primer,
    or a sustained build-up, or an easy settle. target: the planned ZWS primary_type."""
    if rng.random() < _primer_prob(target, main_zone):
        return _primer(rng, main_zone)
    pre: List[Seg] = []
    if main_zone is not None and D >= 45 * 60 and rng.random() < BUILDUP_PROB:
        d = rng.choice([60, 120, 180])
        pre = [Seg("steady", "activation", dur=d, p=pick_power(rng, 0.90, 1.00), label="Build-up"),
               Seg("steady", "rest", dur=120, p=0.55)]
    if rng.random() < settle_prob:
        pre += _settle(rng)
    return pre, ""


def apply_primer_rule(w: Workout, target: str) -> None:
    """Tempo keeps a primer only when its main set holds an effort >= TEMPO_PRIMER_MIN:
    the primer and its easy gap become one easy stretch of the same length."""
    if target != "tempo" or not w.primer:
        return
    if max((s.max_power() for b in w.blocks for s in b.segs if s.role == "work"), default=0) >= TEMPO_PRIMER_MIN:
        return
    idx = [i for i, s in enumerate(w.segs) if s.role == "primer"]
    if not idx:
        return
    i0, i1 = idx[0], idx[-1] + 1
    gap = w.segs[i1] if i1 < len(w.segs) and w.segs[i1].role == "filler" else None
    if gap is not None:
        i1 += 1
    dur = sum(s.total for s in w.segs[i0:i1])
    easy = Seg("steady", "filler", dur=dur, p=gap.p if gap else 0.55, label="Easy")
    w.segs[i0:i1] = [easy]
    w.primer = ""


# C: odds of an intentional aerobic finish
FINISH_PROB = 0.07
REST_CAP = 480       # A: longest between-set / between-block rest


def tail_cap(D: int) -> int:
    """H11: easy riding allowed after the last effort (excluding cooldown / intentional finish)."""
    return max(300, int(0.1 * D))


def _grow(seg: Seg, cap: int, step: int = 30) -> int:
    """Lengthen a steady/warmup/cooldown segment by about one grid step (<= cap); returns seconds added."""
    new = qdur(seg.dur + step)
    if new > cap or new <= seg.dur:
        return 0
    added = new - seg.dur
    seg.dur = new
    return added


def _absorb(rng, D: int, segs: List[Seg], wu: Seg, cd: Seg, left: int) -> int:
    """A: spend slack inside the session before anything is left over for the end.
    Order: between-block / between-set rests (<=8 min) -> recoveries after single
    efforts (<=2x, <=8 min) -> easy spin before the main set (<=5 min) -> warmup /
    cooldown up to a cap for this length."""
    first_main = next((i for i, s in enumerate(segs) if s.role in ("work", "rest", "activation")), len(segs))
    # Only rests *between* blocks soak up slack. A rest inside a block keeps its designed length:
    # builders fill their budget with longer or more efforts instead.
    rests = [s for s in segs if s.role == "rest" and s.kind == "steady" and s.note == "between-blocks"]
    caps = {id(s): REST_CAP for s in rests}
    while left >= 30:   # round-robin so the slack is spread evenly
        grown = 0
        for s in rests:
            if left < 30:
                break
            a = _grow(s, caps[id(s)])
            left -= a
            grown += a
        if not grown:
            break
    primed = any(s.role == "primer" for s in segs[:first_main])   # primer gap stays at its sampled 120–350 s
    if left >= 60 and not primed:
        settle = next((s for s in segs[1:first_main] if s.role == "filler"), None)
        if settle is None:
            settle = Seg("steady", "filler", dur=60, p=pick_power(rng, 0.55, 0.65), label="Endurance")
            segs.insert(1, settle)
            left -= 60
        while left >= 30 and _grow(settle, 300):
            left = D - sum(s.total for s in segs) - cd.total
    m = D / 60
    wu_cap = 600 if m <= 45 else (900 if m <= 90 else 1200)
    cd_cap = 360 if m <= 45 else (600 if m <= 90 else 900)
    while left >= 30:
        a = _grow(wu, wu_cap) if wu.dur <= cd.dur * 1.5 else 0
        b = _grow(cd, cd_cap) if left - a >= 30 else 0
        if not a and not b:
            break
        left -= a + b
    return left


def _assemble(rng, D: int, blocks: List[Block], wu: Seg, cd: Seg, pre: List[Seg],
              between: Tuple[int, int] = (180, 300), finish: Optional[Seg] = None) -> List[Seg]:
    segs = [wu] + pre
    for i, b in enumerate(blocks):
        if i:
            segs.append(Seg("steady", "rest", dur=pick_dur(rng, *between), p=B.rest_power(rng), note="between-blocks"))
        for s in b.segs:
            s.block = i
        segs.extend(b.segs)
    if finish is not None:
        segs.append(finish)
    left = D - sum(s.total for s in segs) - cd.total
    if left < -60:
        raise BuildFail("assemble: over budget")
    left = _absorb(rng, D, segs, wu, cd, left)
    if left > tail_cap(D):
        raise BuildFail("assemble: slack")   # main set too small for D: re-draw instead of padding
    if left >= 180:
        segs.append(Seg("steady", "filler", dur=qdur(left), p=pick_power(rng, 0.60, 0.70), label="Endurance"))
    elif left > 0:
        cd.dur = qdur(cd.dur + left)
    if sum(x.total for x in segs) + cd.total > 3600 and cd.dur < 300:   # H5
        cd.dur = 300
    segs.append(cd)
    return segs


def _finish(rng, D: int, allowed: bool) -> Optional[Seg]:
    """C: an intentional aerobic finish (10–20 min, <=25% of D), chosen up front."""
    if not allowed or D < 45 * 60 or rng.random() >= FINISH_PROB:
        return None
    d = pick_dur(rng, 600, min(1200, int(D * 0.25)))
    return Seg("steady", "finish", dur=d, p=pick_power(rng, 0.62, 0.72), label="Aerobic finish")


def _extra_block(rng, blocks: List[Block], budget: int, zones, ext: bool) -> List[Block]:
    """A: if >=10 min of the main-set budget is unused, add a short second block."""
    left = budget - sum(b.total for b in blocks) - (len(blocks) - 1) * 240 - 240
    if left >= 600 and len(blocks) < 3:
        try:
            blocks = blocks + [B.classic_repeats(rng, rng.choice(list(zones)), left, ext=ext)]
        except BuildFail:
            pass
    return blocks


def _with_finish(summary: str, fin: Optional[Seg]) -> str:
    return summary if fin is None else f"{summary}; then a {fin.dur // 60}-min aerobic finish"


def _main_budget(D: int, wu: Seg, cd: Seg, pre: List[Seg], fill: float = 1.0, fin: Optional[Seg] = None) -> int:
    return int((D - wu.total - cd.total - sum(s.total for s in pre) - (fin.total if fin else 0)) * fill)


def _settle(rng) -> List[Seg]:
    return [Seg("steady", "filler", dur=rng.choice([60, 120, 180]), p=pick_power(rng, 0.55, 0.65), label="Endurance")]


# ----------------------------------------------------------------------- soft targets
# Target duration / TSS / IF are medians, not limits: the duration is drawn around the target,
# TSS / IF steer the choice among several valid candidates (cli.run_batch). Spread:
# ~1 sigma = duration x/÷1.2, TSS x/÷1.25, IF ±0.05.
DUR_SIGMA = math.log(1.20)
TSS_SIGMA = math.log(1.25)
IF_SIGMA = 0.05
TYPICAL_IF = {t: (lo + hi) / 2 for t, (lo, hi) in STD_IF_RANGE.items()}
# Duration (min) each recipe may be pushed to when a target is set: where enough candidates
# still pass every constraint.
# recovery stops at 75 because ZWS calls a >90 min recovery ride "endurance".
DUR_ENV = {"recovery": (15, 75), "endurance": (15, 180), "tempo": (20, 150), "threshold": (20, 120),
           "vo2": (20, 120), "anaerobic": (15, 120), "mixed": (30, 150),
           "mix": (30, 150), "ou": (15, 120), "sst": (30, 120), "surge": (20, 120), "atk": (30, 120), "pyr": (15, 120), "ladder": (20, 120), "ramp": (30, 120), "micro": (20, 90),
           "hi": (20, 60), "cad": (20, 120)}
# axes whose duration band is part of their definition: never stretched; dropped from the plan
# when the band misses the target's ±20% window entirely
FIXED_DUR = {"short": (15, 30), "long": (120, 180)}


@dataclass
class Targets:
    duration_min: Optional[float] = None
    tss: Optional[float] = None
    if_: Optional[float] = None

    def any(self) -> bool:
        return any(v is not None for v in (self.duration_min, self.tss, self.if_))

    def duration_for(self, ptype: str) -> Optional[float]:
        """Duration target (min) for a workout of this type: the explicit one, else derived from
        TSS with the IF target (or the type's typical IF): TSS = 100 x IF^2 x hours."""
        if self.duration_min is not None:
            return self.duration_min
        if self.tss is not None:
            i = self.if_ if self.if_ is not None else TYPICAL_IF[ptype]
            return min(180.0, max(15.0, self.tss / (100 * i * i) * 60))
        return None

    def weight(self, tss: float, if_: float) -> float:
        z = 0.0
        if self.tss is not None:
            z += (math.log(max(tss, 1) / self.tss) / TSS_SIGMA) ** 2
        if self.if_ is not None:
            z += ((if_ - self.if_) / IF_SIGMA) ** 2
        return math.exp(-0.5 * z)


_DUR_TARGET: Optional[float] = None     # duration target (min) for the build in progress


def set_duration_target(minutes: Optional[float]) -> None:
    global _DUR_TARGET
    _DUR_TARGET = minutes


def fixed_axis_fits(axis: str, minutes: Optional[float]) -> bool:
    if minutes is None or axis not in FIXED_DUR:
        return True
    lo, hi = FIXED_DUR[axis]
    return hi >= minutes / 1.2 and lo <= minutes * 1.2


def _minutes(rng, lo: int, hi: int, step: int = 5, env: Optional[Tuple[int, int]] = None) -> int:
    """Total duration in seconds. Without a target: uniform in the recipe's own range [lo, hi].
    With a target: log-normal around it, kept inside env (the recipe's feasible envelope;
    defaults to [lo, hi] for fixed-band recipes)."""
    if _DUR_TARGET is None:
        return rng.randrange(lo // step, hi // step + 1) * step * 60
    a, b = env or (lo, hi)
    m = _DUR_TARGET
    for _ in range(20):
        m = _DUR_TARGET * math.exp(rng.gauss(0, DUR_SIGMA))
        if a <= m <= b:
            break
    m = min(max(m, a), b)
    q = int(round(m / step)) * step
    q = min(max(q, -(-a // step) * step), b // step * step)
    return q * 60


def _wk(segs, blocks, track, axis, target, accept, arch, name, summary, **kw) -> Workout:
    return Workout(segs=segs, track=track, axis=axis, target_type=target, accept_types=set(accept),
                   archetype=arch, blocks=blocks, name=name, summary=summary,
                   sprint_ok=any(b.sprint for b in blocks), **kw)


# --------------------------------------------------------------------------- standard
# odds of the cadence styles for plain recovery/endurance riding
AEROBIC_CAD = {
    "recovery": [(None, 0.71), ("high", 0.17), ("hblocks", 0.03), ("mid", 0.09)],
    "endurance": [(None, 0.685), ("high", 0.03), ("kicks", 0.0225), ("hblocks", 0.03), ("whole", 0.075),
                  ("low", 0.0375), ("mid", 0.12)],
}


def aerobic_cadence(rng, ptype: str, D: int):
    styles, w = zip(*AEROBIC_CAD[ptype])
    c = rng.choices(styles, weights=w)[0]
    if c == "whole" and D < 75 * 60:          # whole-ride spinning belongs to longer rides
        c = None if rng.random() < 0.6 else rng.choice(["high", "hblocks"])
    return c


# share of the Z3/Z4 main blocks that
# are built as a high-cadence form (①/②, hi_cad_block) — standard tempo / threshold, and the
# sustained block of standard mixed.
# cad axis on tempo / threshold: draw cut points for torque | ① reps | ② changes
CAD_Z34_SPLIT = (0.48, 0.80)
STD_HI_CAD = {"tempo": 0.35, "threshold": 0.30, "mixed": 0.25}


def hi_cad_block(rng, z: int, budget: int, form: Optional[str] = None) -> Block:
    """High cadence on Z3/Z4: 'reps' = ① 100–110 rpm efforts of 30 s – 5 min,
    'changes' = ② cadence changes inside sustained efforts. Default: half each."""
    form = form or ("reps" if rng.random() < 0.5 else "changes")
    if form == "reps":
        blk = B.classic_repeats(rng, z, budget, ext=True, cad_mode="high", short=rng.random() < 0.5,
                                work_max=B.HI_CAD_Z34_MAX)
        blk.name = fit_name(f"Fast Spin {blk.name}")
    else:
        partner = _wpick(rng, B.CAD_CHANGE_PARTNER)
        blk = B.cadence_changes(rng, z, budget, partner)
        blk.name = fit_name(f"Gear Changes {blk.name}" if partner == "low" else f"Cadence Changes {blk.name}")
    return blk


def build_standard(rng, ptype: str) -> Workout:
    r = rng.random() if ptype == "endurance" else 1.0
    cad = None
    breaks = r < 0.40                    # endurance rides with Z1 breaks
    # rides with breaks run 45–90 min, shorter than endurance overall
    D = _minutes(rng, *((45, 90) if breaks else STD_DURATION_MIN[ptype]), env=DUR_ENV[ptype])
    if ptype in ("recovery", "endurance"):
        z = 1 if ptype == "recovery" else 2
        wu, cd = _frame(rng, D, easy=(ptype == "recovery"))
        budget = _main_budget(D, wu, cd, [], 1.0)
        if breaks:
            blk = B.aerobic_with_breaks(rng, budget)
        else:
            cad = aerobic_cadence(rng, ptype, D)
            blk = B.steady_aerobic(rng, z, budget, cad_drills=cad)
        segs = _assemble(rng, D, [blk], wu, cd, [])
        name = f"{'Recovery Spin' if z == 1 else 'Endurance'} {D // 60}min"
        if blk.archetype == "aerobic_with_breaks":
            name = blk.name
        elif cad:
            name += {"high": " Spin-ups", "kicks": " Spin Kicks", "hblocks": " High Cadence",
                     "whole": " Fast Spin", "low": " Big Gear", "mid": " Cadence"}[cad]
        return _wk(segs, [blk], "standard", None, ptype, {ptype}, blk.archetype, name, blk.summary,
                   if_range=STD_IF_RANGE[ptype])

    wu, cd = _frame(rng, D)
    pre, prim = _pre(rng, D, ptype, {"tempo": 3, "threshold": 4, "vo2": 5, "anaerobic": 6, "mixed": 5}[ptype])
    fin = _finish(rng, D, True)
    budget = _main_budget(D, wu, cd, pre, fin=fin)
    if ptype in ("tempo", "threshold") and rng.random() < STD_HI_CAD[ptype]:
        blocks = [hi_cad_block(rng, 3 if ptype == "tempo" else 4, budget)]
    elif ptype == "tempo":
        blk = B.long_steady_blocks(rng, 3, budget, ext=False) if rng.random() < 0.6 else \
            B.classic_repeats(rng, 3, budget, ext=False, short=False)
        blocks = [blk]
    elif ptype == "threshold":
        blk = B.classic_repeats(rng, 4, budget, ext=False, short=False) if rng.random() < 0.6 else \
            B.long_steady_blocks(rng, 4, budget, ext=False)
        blocks = [blk]
    elif ptype == "vo2":
        blocks = [B.classic_repeats(rng, 5, budget, ext=False, short=rng.random() < 0.4)]
    elif ptype == "anaerobic":
        blocks = [B.classic_repeats(rng, 6 if rng.random() < 0.7 else 7, budget, ext=False)]
    else:  # mixed: a sustained block + a harder interval block
        b1_budget = int(budget * rng.uniform(0.45, 0.6))
        z1 = rng.choice([3, 4, 4])
        if rng.random() < STD_HI_CAD["mixed"]:
            b1 = hi_cad_block(rng, z1, b1_budget)
        else:
            b1 = B.long_steady_blocks(rng, z1, b1_budget, ext=True) if rng.random() < 0.5 else \
                B.classic_repeats(rng, z1, b1_budget, ext=False, short=False)
        b2 = B.classic_repeats(rng, rng.choice([5, 5, 6]), budget - b1.total - 300, ext=False)
        blocks = [b1, b2] if rng.random() < 0.6 else [b2, b1]
    if ptype != "mixed":   # A: unused main-set time -> a second block in the same zone family
        fam = {"tempo": (3, 3, 4), "threshold": (4, 4, 3), "vo2": (5, 5, 4), "anaerobic": (6, 6, 7)}[ptype]
        blocks = _extra_block(rng, blocks, budget, fam, ext=False)
    segs = _assemble(rng, D, blocks, wu, cd, pre, finish=fin)
    if ptype == "mixed" or len(blocks) > 1:
        name = " + ".join(b.name for b in blocks)
        if len(name) > 40:
            name = (blocks[0].name + " + " + ZONE_LABEL[max(blocks[1].zones)])
        if len(name) > 40:
            name = "Mixed: " + " + ".join(sorted({ZONE_LABEL[max(b.zones)] for b in blocks}))
        summary = "; then ".join(b.summary for b in blocks)
    else:
        name, summary = blocks[0].name, blocks[0].summary
    summary = _with_finish(summary, fin)
    return _wk(segs, blocks, "standard", None, ptype, {ptype}, blocks[0].archetype if ptype != "mixed" else "multi_zone_combo",
               name, summary, if_range=STD_IF_RANGE[ptype], primer=prim)


# --------------------------------------------------------------------------- variations
# surge-axis styles for the aerobic types
END_SURGE_STYLES = [("pickup", 0.60), ("surge", 0.40)]   # no sprints
RAMP_FORMS = {"tempo": [("single", 0.60), ("sawtooth", 0.20), ("updown", 0.20)], "anaerobic": [("single", 1.0)]}
RAMP_FORMS_OTHER = [("single", 0.75), ("updown", 0.25)]   # sawtooth ramps are tempo work
TEMPO_SURGE_STYLES = [("regular", 0.70), ("kick", 0.30)]


def _aerobic_surges(rng, target: str) -> Workout:
    """surge axis on endurance / tempo: short stimuli inside steady riding."""
    if target == "endurance":
        D = _minutes(rng, 50, 110, env=DUR_ENV["surge"])
        wu, cd = _frame(rng, D)
        budget = _main_budget(D, wu, cd, [], 1.0)
        style = _wpick(rng, END_SURGE_STYLES)
        blk = B.endurance_surges(rng, budget, style)
        segs = _assemble(rng, D, [blk], wu, cd, [])
        return _wk(segs, [blk], "variation", "surge", "endurance", {"endurance"}, blk.archetype,
                   f"Endurance {D // 60}min + {blk.name.split(' + ')[1]}", blk.summary)
    D = _minutes(rng, 45, 90, env=DUR_ENV["surge"])
    wu, cd = _frame(rng, D)
    pre, prim = _pre(rng, D, target, 3, settle_prob=0.4)
    fin = _finish(rng, D, True)
    budget = _main_budget(D, wu, cd, pre, fin=fin)
    blk = B.tempo_surges(rng, budget, _wpick(rng, TEMPO_SURGE_STYLES))
    segs = _assemble(rng, D, [blk], wu, cd, pre, finish=fin)
    return _wk(segs, [blk], "variation", "surge", "tempo", {"tempo"}, blk.archetype, blk.name,
               _with_finish(blk.summary, fin), primer=prim)


def _combo_blocks(rng, budget: int, nblocks: int, zones_pool=(3, 4, 5, 6, 7)) -> List[Block]:
    zones = rng.sample(list(zones_pool), nblocks)
    if not any(z >= 4 for z in zones):
        zones[0] = rng.choice([4, 5])
    shares = [rng.uniform(0.6, 1.4) for _ in zones]
    usable = budget - (nblocks - 1) * 240
    out = []
    for z, sh in zip(zones, shares):
        b = int(usable * sh / sum(shares))
        if z in (3, 4) and b >= 1300 and rng.random() < 0.5:
            out.append(B.long_steady_blocks(rng, z, b, ext=True))
        elif z == 7:
            out.append(B.classic_repeats(rng, 7, b, ext=True))
        else:
            out.append(B.classic_repeats(rng, z, b, ext=True))
    if rng.random() < 0.5:
        out.sort(key=lambda b: -max(s.total for s in b.segs if s.role == "work"))
    return out


def _combo_name(blocks: List[Block]) -> str:
    labels = []
    for b in blocks:
        lab = ZONE_LABEL[max(b.zones)]
        if lab not in labels:
            labels.append(lab)
    name = "Mix: " + " + ".join(labels)
    return name if len(name) <= 40 else "Mixed Zones x" + str(len(blocks))


# odds of the mix axis drawing rounds (blocks.mixed_rounds) instead of one block per zone; they pass the
# checks more often, so this gives about a third of the output
MIX_ROUNDS = 0.23
MIX_ZONE_POOL = {"mixed": (3, 4, 5), "threshold": (3, 4, 5)}


def build_variation(rng, axis: str, target: Optional[str] = None) -> Workout:
    """target: the ZWS primary_type the caller wants; used to steer axes that have
    a type-specific branch. The caller still checks the ZWS result."""
    acc_int = INTENSE
    if axis == "mix":
        D = _minutes(rng, 40, 90, env=DUR_ENV["mix"])
        wu, cd = _frame(rng, D)
        pre, prim = _pre(rng, D, target, 5, settle_prob=0.0)
        fin = _finish(rng, D, True)
        budget = _main_budget(D, wu, cd, pre, fin=fin)
        # target steering: ZWS needs >=2 zones at >=25% of the power^4-weighted main set for
        # "mixed", so neighbouring zones work; a high zone in the pool tends to win "anaerobic"
        if rng.random() < MIX_ROUNDS:
            blk = B.mixed_rounds(rng, budget, rng.choice(["open", "late"]))
            segs = _assemble(rng, D, [blk], wu, cd, pre, finish=fin)
            return _wk(segs, [blk], "variation", axis, "mixed", acc_int, blk.archetype, blk.name,
                       _with_finish(blk.summary, fin), primer=prim)
        pool = MIX_ZONE_POOL.get(target, (3, 4, 5, 6, 7))
        nb = rng.randint(2, min(len(pool), 4 if D >= 3000 else 3))
        blocks = _combo_blocks(rng, budget, nb, zones_pool=pool)
        segs = _assemble(rng, D, blocks, wu, cd, pre, finish=fin)
        return _wk(segs, blocks, "variation", axis, "mixed", acc_int, "multi_zone_combo",
                   _combo_name(blocks), _with_finish("; then ".join(b.summary for b in blocks), fin), primer=prim)

    if axis == "surge" and target in ("endurance", "tempo"):
        return _aerobic_surges(rng, target)

    if axis in ("ou", "surge", "pyr", "micro"):
        D = _minutes(rng, 40, 90, env=DUR_ENV[axis]) if axis != "micro" else _minutes(rng, 30, 75, env=DUR_ENV[axis])
        wu, cd = _frame(rng, D)
        pre, prim = _pre(rng, D, target, {"ou": 5, "surge": 6, "pyr": 4, "micro": 6}[axis], settle_prob=0.4)
        fin = _finish(rng, D, True)
        budget = _main_budget(D, wu, cd, pre, fin=fin)
        if axis == "ou":
            blk = B.over_under(rng, budget, ext=True)
        elif axis == "surge":
            blk = B.surge_in_tempo(rng, budget, ext=True)
        elif axis == "pyr":
            # steer the step zone by the target type so fewer candidates miss it at the ZWS check
            pz, inv = {"threshold": (rng.choice([3, 4, 4]), None), "vo2": (5, None),
                       "anaerobic": (5, True)}.get(target, (None, None))
            blk = B.pyramid(rng, budget, ext=True, z=pz, inverse=inv)
        else:
            blk = B.micro_intervals(rng, budget, ext=True)
        # A: unused main-set time -> a short second block of another flavour
        blocks = _extra_block(rng, [blk], budget, (4, 5, 6, 7), ext=True)
        segs = _assemble(rng, D, blocks, wu, cd, pre, finish=fin)
        name = blocks[0].name if len(blocks) == 1 else fit_name(blocks[0].name, NAME_MAX - 2) + " +"
        if len(blocks) > 1 and len(blocks[0].name) <= 30:
            name = fit_name(f"{blocks[0].name} + {ZONE_LABEL[max(blocks[1].zones)]}")
        return _wk(segs, blocks, "variation", axis, "mixed", acc_int, blk.archetype, name,
                   _with_finish("; then ".join(b.summary for b in blocks), fin), primer=prim)

    if axis == "ramp":
        tt = target if target in AXIS_TYPES["ramp"] else rng.choice(sorted(AXIS_TYPES["ramp"]))
        D = _minutes(rng, 40, 90, env=DUR_ENV[axis])
        wu, cd = _frame(rng, D)
        pre, prim = _pre(rng, D, target, {"tempo": 3, "threshold": 4, "vo2": 5, "anaerobic": 6, "mixed": 5}[tt],
                         settle_prob=0.4)
        fin = _finish(rng, D, True)
        budget = _main_budget(D, wu, cd, pre, fin=fin)
        blk = B.ramps(rng, budget, _wpick(rng, RAMP_FORMS.get(tt, RAMP_FORMS_OTHER)), tt)
        segs = _assemble(rng, D, [blk], wu, cd, pre, finish=fin)
        return _wk(segs, [blk], "variation", axis, tt, acc_int, blk.archetype, blk.name,
                   _with_finish(blk.summary, fin), primer=prim)

    if axis == "sst":
        # the long form almost never classifies as tempo
        form = "short" if target == "tempo" else rng.choice(["long", "short"])
        D = _minutes(rng, 40, 90, env=DUR_ENV[axis])
        wu, cd = _frame(rng, D)
        pre, prim = _pre(rng, D, target, 4, settle_prob=0.4)
        fin = _finish(rng, D, True)
        budget = _main_budget(D, wu, cd, pre, fin=fin)
        blk = B.sst_over_under(rng, budget, form)
        segs = _assemble(rng, D, [blk], wu, cd, pre, finish=fin)
        return _wk(segs, [blk], "variation", axis, "mixed", acc_int, blk.archetype, blk.name,
                   _with_finish(blk.summary, fin), primer=prim)

    if axis == "atk":
        # tempo takes only late attacks on a Z3 hold: an opening attack needs a hold near FTP
        form = "late" if target == "tempo" else rng.choice(["open", "late"])
        D = _minutes(rng, 40, 90, env=DUR_ENV[axis])
        wu, cd = _frame(rng, D)
        pre, prim = _pre(rng, D, target, 5, settle_prob=0.4)
        fin = _finish(rng, D, True)
        budget = _main_budget(D, wu, cd, pre, fin=fin)
        blk = B.attack_hold(rng, budget, form, hold_p={"tempo": (0.80, 0.89), "threshold": (0.88, 1.00)}.get(target))
        segs = _assemble(rng, D, [blk], wu, cd, pre, finish=fin)
        return _wk(segs, [blk], "variation", axis, "mixed", acc_int, blk.archetype, blk.name,
                   _with_finish(blk.summary, fin), primer=prim)

    if axis == "ladder":
        # duration ladder at one power (steps grow or shrink) or power ladder (equal steps,
        # power up or down; back to back = staircase, or rested). Kind steered by the target type.
        D = _minutes(rng, 40, 90, env=DUR_ENV[axis])
        wu, cd = _frame(rng, D)
        kinds = {"tempo": ["staircase"], "mixed": ["staircase", "staircase", "rested", "duration"],
                 "threshold": ["duration", "staircase", "rested"], "vo2": ["duration", "rested", "rested"],
                 "anaerobic": ["rested", "rested", "duration"]}.get(target, ["duration", "staircase", "rested"])
        kind = rng.choice(kinds)
        lz = {"tempo": 3, "threshold": 4, "vo2": 5, "anaerobic": 6, "mixed": rng.choice([4, 5])}.get(target, 4)
        pre, prim = _pre(rng, D, target, min(lz, 5) if kind != "staircase" else 4, settle_prob=0.4)
        fin = _finish(rng, D, True)
        budget = _main_budget(D, wu, cd, pre, fin=fin)
        if kind == "duration":
            pz, inv = {"threshold": (rng.choice([3, 4, 4]), None), "vo2": (5, None),
                       "anaerobic": (5, True)}.get(target, (None, None))
            blk = B.pyramid(rng, budget, ext=True, ladder=True, z=pz, inverse=inv)
        else:
            blk = B.power_ladder(rng, budget, kind, z=lz)
        blocks = _extra_block(rng, [blk], budget, (4, 5, 6, 7), ext=True)
        segs = _assemble(rng, D, blocks, wu, cd, pre, finish=fin)
        name = blocks[0].name if len(blocks) == 1 else fit_name(blocks[0].name, NAME_MAX - 2) + " +"
        return _wk(segs, blocks, "variation", axis, "mixed", acc_int, blk.archetype, fit_name(name),
                   _with_finish("; then ".join(b.summary for b in blocks), fin), primer=prim)

    if axis == "hi":
        D = _minutes(rng, 25, 60, env=DUR_ENV["hi"])
        wu, cd = _frame(rng, D)
        pre, prim = _pre(rng, D, target, 6, settle_prob=0.0)
        budget = _main_budget(D, wu, cd, pre)
        r = rng.random()
        if r < 0.45:
            blocks = [B.micro_intervals(rng, budget, ext=True, hi=True)]
        elif r < 0.75:
            blocks = [B.classic_repeats(rng, 6, budget, ext=True)]
        else:
            blocks = _combo_blocks(rng, budget, rng.randint(2, 3), zones_pool=(5, 6, 7))
        blocks = _extra_block(rng, blocks, budget, (5, 6, 7), ext=True)
        segs = _assemble(rng, D, blocks, wu, cd, pre, between=(120, 240))
        lim = 1.30 if D <= 1800 else 1.15
        name = fit_name("Redline " + (blocks[0].name if len(blocks) == 1 else _combo_name(blocks)[5:]))
        return _wk(segs, blocks, "variation", axis, "anaerobic", {"anaerobic", "vo2", "mixed"},
                   blocks[0].archetype if len(blocks) == 1 else "multi_zone_combo", name,
                   "; then ".join(b.summary for b in blocks), if_range=(0.95, lim), primer=prim)

    if axis == "short":
        D = _minutes(rng, 15, 30)
        wu, cd = _frame(rng, D)
        pre, prim = _pre(rng, D, target, 5, settle_prob=0.0)
        budget = _main_budget(D, wu, cd, pre)
        r = rng.random()
        if r < 0.35:
            blocks = [B.classic_repeats(rng, rng.choice([4, 5, 5, 6]), budget, ext=True)]
        elif r < 0.6:
            blocks = [B.micro_intervals(rng, budget, ext=False)]
        elif r < 0.8:
            blocks = [B.over_under(rng, budget, ext=False, nb=rng.randint(1, 2))]
        else:
            blocks = _combo_blocks(rng, budget, 2, zones_pool=(4, 5, 6, 7))
        segs = _assemble(rng, D, blocks, wu, cd, pre, between=(120, 180))
        base = blocks[0].name if len(blocks) == 1 else _combo_name(blocks)
        return _wk(segs, blocks, "variation", axis, "mixed", acc_int,
                   blocks[0].archetype if len(blocks) == 1 else "multi_zone_combo",
                   fit_name(f"Quick {base}"), "; then ".join(b.summary for b in blocks), primer=prim)

    if axis == "long":
        D = _minutes(rng, 120, 180, step=15)
        wu, cd = _frame(rng, D)
        budget = _main_budget(D, wu, cd, [], 1.0)
        r = rng.random()
        # no sprints: 150%+ sprints in Z2 riding read as anaerobic in ZWS
        if r < 0.4:
            blk = B.endurance_with_bursts(rng, budget)
        else:
            blk = B.aerobic_with_breaks(rng, budget, long_ride=True) if rng.random() < 0.4 else \
                B.steady_aerobic(rng, 2, budget, cad_drills=rng.choice([None, "high", "whole", "whole", "hblocks"]))
        segs = _assemble(rng, D, [blk], wu, cd, [])
        extra = " + Tempo" if blk.archetype == "endurance_with_bursts" else ""
        return _wk(segs, [blk], "variation", axis, "endurance", {"endurance", "tempo"}, blk.archetype,
                   f"Long Ride {D // 3600}h{(D % 3600) // 60:02d}{extra}" if D % 3600 else f"Long Ride {D // 3600}h{extra}",
                   blk.summary)

    if axis == "cad":
        D = _minutes(rng, 45, 90, env=DUR_ENV["cad"])
        wu, cd = _frame(rng, D)
        r = rng.random()
        if target == "endurance":
            r = 0.8 + 0.2 * r          # only the cadence-drill endurance branch gives endurance
        elif target in INTENSE and r >= 0.8:
            r *= 0.8 / 1.0001          # intense targets never take the endurance branch
        zt = {"tempo": 3, "threshold": 4}.get(target)
        if zt is not None:             # torque / ① / ② drawn so the *output* lands near 50/25/25
            u = r / 0.8                # (① and ② fail to build a little more often, and a retry redraws)
            r = 0.25 if u < CAD_Z34_SPLIT[0] else (0.6 if u < CAD_Z34_SPLIT[1] else 0.7)
        fin = _finish(rng, D, r < 0.8)
        pre, prim = _pre(rng, D, target, (4 if r < 0.5 else 5) if r < 0.8 else None, settle_prob=0.0)
        budget = _main_budget(D, wu, cd, pre, fin=fin)
        # tempo / threshold: half of the non-torque draws are high-cadence Z3/Z4
        # repeats, half cadence changes inside sustained efforts; Fast Legs (Z5/Z6) would never
        # classify as these types, so they are not built for them.
        if zt is not None and 0.5 <= r < 0.8:
            pre, prim = _pre(rng, D, target, zt, settle_prob=0.0)
            budget = _main_budget(D, wu, cd, pre, fin=fin)
            blk = hi_cad_block(rng, zt, budget, "reps" if r < 0.65 else "changes")   # ① / ②
            name = blk.name
            req = {"has_high_cadence"} | ({"has_low_cadence"} if blk.name.startswith("Gear") else set())
            segs = _assemble(rng, D, [blk], wu, cd, pre, finish=fin)
            return _wk(segs, [blk], "variation", axis, "mixed", acc_int, blk.archetype, name,
                       _with_finish(blk.summary, fin), require_sub={"has_cadence"} | req, primer=prim)
        if r < 0.5:   # torque work: low cadence on sustained Z3/Z4 efforts
            z = zt or rng.choice([3, 4])   # tempo / threshold: their own zone (no wasted builds)
            blk = B.classic_repeats(rng, z, budget, ext=True, cad_mode="low", short=False) if rng.random() < 0.6 \
                else B.long_steady_blocks(rng, z, budget, ext=True, cad_mode="low")
            name = fit_name(f"Torque {blk.name}")
            req = {"has_low_cadence"}
        elif r < 0.8:  # high-cadence efforts in Z5/Z6
            blk = B.classic_repeats(rng, rng.choice([5, 6]), budget, ext=True, cad_mode="high", short=True)
            name = fit_name(f"Fast Legs {blk.name}")
            req = {"has_high_cadence"}
        else:          # endurance with cadence drills
            mode = rng.choice(["high", "kicks", "hblocks", "low"])
            blk = B.steady_aerobic(rng, 2, budget, cad_drills=mode)
            name = {"high": "Spin-ups", "kicks": "Spin Kicks", "hblocks": "High Cadence",
                    "low": "Big Gear"}[mode] + f" Endurance {D // 60}min"
            req = {"has_low_cadence" if mode == "low" else "has_high_cadence"}
        segs = _assemble(rng, D, [blk], wu, cd, pre, finish=fin)
        return _wk(segs, [blk], "variation", axis, "mixed", acc_int | {"endurance"}, blk.archetype, name,
                   _with_finish(blk.summary, fin), require_sub={"has_cadence"} | req, primer=prim)

    if axis == "fr":
        base_type = target if target in AXIS_TYPES["fr"] else rng.choice(["endurance", "tempo", "threshold", "vo2"])
        w = build_standard(rng, base_type)
        D = w.total
        cap = int(D * 0.2)
        # 1–3 free-ride sections (each followed by a short easy spin) go after the main
        # set, taking the place of the tail endurance filler when there is one (<=20% of D)
        frs = []
        for _ in range(rng.randint(1, 3)):
            room = cap - sum(s.total for s in frs)
            if room < 30:
                break
            frs.append(B.freeride_seg(rng, room))
        body, cd = w.segs[:-1], w.segs[-1]
        tail = body[-1] if body and body[-1].role == "filler" else None
        if tail is not None:
            body = body[:-1]
        fin = body[-1] if body and body[-1].role == "finish" else None   # keep an aerobic finish last
        if fin is not None:
            body = body[:-1]
        out = list(body)
        for fr in frs:
            out += [fr, Seg("steady", "rest", dur=rng.choice([60, 120]), p=0.55)]
        left = (tail.total if tail else 0) - sum(s.total for s in out[len(body):])
        if left >= 180 and fin is None:
            out.append(Seg("steady", "filler", dur=qdur(left), p=tail.p, label="Endurance"))
        if fin is not None:
            out.append(fin)
        out.append(cd)
        fr_total = sum(s.total for s in frs)
        acc = {"endurance", "tempo", "threshold", "vo2", "mixed", "anaerobic"}
        return _wk(out, w.blocks, "variation", axis, w.target_type, acc, w.archetype,
                   f"{fit_name(w.name, NAME_MAX - 12)} + Free Ride",
                   f"{w.summary}; then {len(frs)} free-ride section(s), {fr_total // 60} min in total",
                   require_sub={"has_freeride"}, primer=w.primer)

    raise ValueError(f"unknown axis {axis}")
