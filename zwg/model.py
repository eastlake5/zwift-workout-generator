"""Core data model and numeric helpers (zones, quantization)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

# Zone upper bounds used for *generation* (Zwift 6 zones + analysis-only Z7 sprint band).
# Values are picked on a 1% grid strictly inside a band, so ZWS's ±0.005 boundary
# tolerance never moves a step into a different zone.
ZONE_BANDS = {
    1: (0.40, 0.59),
    2: (0.60, 0.75),
    3: (0.76, 0.89),
    4: (0.90, 1.04),
    5: (1.05, 1.18),
    6: (1.19, 1.59),
    7: (1.60, 3.00),
}
ZONE_LABEL = {1: "Recovery", 2: "Endurance", 3: "Tempo", 4: "Threshold", 5: "VO2max", 6: "Anaerobic", 7: "Sprint"}
TYPE_LABEL = {
    "recovery": "Recovery", "endurance": "Endurance", "tempo": "Tempo", "threshold": "Threshold",
    "vo2": "VO2max", "anaerobic": "Anaerobic", "mixed": "Mixed",
}


def zone_of(p: float) -> int:
    for z in range(1, 7):
        if p < ZONE_BANDS[z][1] + 0.005:
            return z
    return 7


def qdur(sec: float) -> int:
    """Snap a duration to the grid (H7): 5s; >=2min 30s; >=10min 60s."""
    if sec >= 600:
        return max(600, int(round(sec / 60.0)) * 60)
    if sec >= 120:
        return max(120, int(round(sec / 30.0)) * 30)
    return max(5, int(round(sec / 5.0)) * 5)


def on_grid(sec: int) -> bool:
    if sec >= 600:
        return sec % 60 == 0
    if sec >= 120:
        return sec % 30 == 0
    return sec % 5 == 0


def pick_power(rng, lo: float, hi: float, coarse_prob: float = 0.7) -> float:
    """Pick a %FTP target in [lo, hi]; prefer 5% steps, else 1% steps."""
    lo_i, hi_i = int(math.ceil(lo * 100 - 1e-9)), int(math.floor(hi * 100 + 1e-9))
    grid5 = [v for v in range(lo_i, hi_i + 1) if v % 5 == 0]
    if grid5 and rng.random() < coarse_prob:
        return rng.choice(grid5) / 100.0
    return rng.randint(lo_i, hi_i) / 100.0


def zone_power(rng, z: int, lo: Optional[float] = None, hi: Optional[float] = None, coarse_prob: float = 0.7) -> float:
    a, b = ZONE_BANDS[z]
    return pick_power(rng, max(a, lo if lo is not None else a), min(b, hi if hi is not None else b), coarse_prob)


def pick_dur(rng, lo: int, hi: int) -> int:
    """Uniform pick in [lo, hi], snapped to the grid and kept inside the range."""
    for _ in range(20):
        d = qdur(rng.uniform(lo, hi))
        if 60 <= d < 120:
            d = int(round(d / 15.0)) * 15   # 1–2 min efforts: 15 s steps read naturally
        if lo <= d <= hi:
            return d
    return qdur(lo)


def fmt_dur(sec: int) -> str:
    if sec < 60:
        return f"{sec}s"
    if sec % 60 == 0:
        return f"{sec // 60}min"
    return f"{sec // 60}m{sec % 60:02d}s"


def fmt_pair(on: int, off: int) -> str:
    """Work/rest pair inside names: 30/15 when both are under a minute, else 1min/30s."""
    if on < 60 and off < 60:
        return f"{on}/{off}"
    return f"{fmt_dur(on)}/{fmt_dur(off)}"


NAME_MAX = 40


def ramp_dose(dur: int, lo: float, hi: float) -> Dict[int, int]:
    """Seconds a ramp spends in each zone."""
    d: Dict[int, int] = {}
    for t in range(dur):
        z = zone_of(lo + (hi - lo) * (t + 0.5) / dur)
        d[z] = d.get(z, 0) + 1
    return d


def fit_name(name: str, limit: int = NAME_MAX) -> str:
    """Shorten a workout name to the limit at a " + " part or, failing that, at a word."""
    if len(name) <= limit:
        return name
    head = name[:limit + 1]
    cut = head.rfind(" + ")
    if cut <= 0:
        cut = head.rfind(" ")
    return name[:cut if cut > 0 else limit].rstrip(" +")


def pct(p: float) -> int:
    return int(round(p * 100))


@dataclass
class Seg:
    """One .zwo element. kind: warmup|cooldown|steady|ramp|intervals|freeride."""
    kind: str
    role: str                      # warmup|activation|work|rest|filler|cooldown|freeride
    dur: int = 0                   # non-interval duration (s)
    p: Optional[float] = None      # steady power
    lo: Optional[float] = None     # warmup/cooldown/ramp start power
    hi: Optional[float] = None     # warmup/cooldown/ramp end power
    reps: int = 0
    on: int = 0
    off: int = 0
    on_p: float = 0.0
    off_p: float = 0.0
    cad: Optional[int] = None
    cad_rest: Optional[int] = None
    label: str = ""                # human label of the effort ("Threshold", "Over-under", ...)
    block: int = -1                # index of the main-set block this belongs to
    rep_i: int = 0                 # 1-based rep index for steady work reps
    rep_n: int = 0
    note: str = ""                 # extra coaching hint
    group_dur: int = 0             # first segment of a multi-segment effort: the whole effort (s)
    events: List[Tuple[int, str]] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.reps * (self.on + self.off) if self.kind == "intervals" else self.dur

    def powers(self) -> List[float]:
        if self.kind == "intervals":
            return [self.on_p, self.off_p]
        if self.kind in ("warmup", "cooldown", "ramp"):
            return [self.lo, self.hi]
        if self.p is not None:
            return [self.p]
        return []

    def max_power(self) -> float:
        ps = self.powers()
        return max(ps) if ps else 0.0


@dataclass
class Block:
    """A main-set block produced by an archetype builder."""
    segs: List[Seg]
    archetype: str
    name: str            # short structural name, e.g. "5x4' VO2max"
    summary: str         # one-line English description
    zones: Set[int]
    sprint: bool = False  # allows max power up to 3.0 (H8)

    @property
    def total(self) -> int:
        return sum(s.total for s in self.segs)


@dataclass
class Workout:
    segs: List[Seg]
    track: str                     # standard | variation
    axis: Optional[str]            # variation axis (None for standard)
    target_type: str               # intended primary_type
    accept_types: Set[str]
    archetype: str
    blocks: List[Block]
    name: str = ""
    summary: str = ""
    require_sub: Set[str] = field(default_factory=set)
    require_any_sub: Set[str] = field(default_factory=set)
    if_range: Optional[Tuple[float, float]] = None
    sprint_ok: bool = False
    description: str = ""
    primer: str = ""               # human description of the pre-main-set primer ("" = none)

    @property
    def total(self) -> int:
        return sum(s.total for s in self.segs)
