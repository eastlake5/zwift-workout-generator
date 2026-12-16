"""Main-set archetype builders.

Every builder returns a Block whose segments start with work and end with
work or with an IntervalsT (whose final off-phase is its own recovery). The
composer (recipes.py) inserts recoveries between blocks, warmup, cooldown and
filler. Builders raise BuildFail when the budget cannot hold the minimum shape.
"""
from __future__ import annotations

from typing import List, Optional

from .model import (Block, Seg, ZONE_LABEL, fmt_dur, fmt_pair, pct, pick_dur, pick_power, qdur,
                    ramp_dose, zone_of, zone_power)


class BuildFail(Exception):
    pass


# standard and extended ranges of single-effort length (s)
WORK_RANGE = {
    3: {"std": (180, 1200), "ext": (60, 2400)},
    4: {"std": (180, 900), "ext": (30, 1500)},
    5: {"std": (120, 300), "ext": (30, 480)},
}
POWER_RANGE = {3: (0.80, 0.89), 4: (0.90, 1.02), 5: (1.05, 1.18), 6: (1.20, 1.50), 7: (1.60, 2.00)}
SHORT_WORK = {  # zone -> candidate lengths (s) for short efforts
    3: [30, 60, 60], 4: [30, 60, 60], 5: [30, 30, 40, 60], 6: [15, 20, 30, 30, 30, 45, 60], 7: [5, 10, 10, 10, 15, 15, 20],
}
REPS_LONG = {3: (2, 5), 4: (2, 5), 5: (3, 6)}
REPS_SHORT = {3: (6, 12), 4: (6, 12), 5: (6, 12), 6: (5, 12), 7: (4, 8)}
# Upper bound of effort seconds one block may hold, so filling the budget never
# pushes a workout past the H3 dose caps (Z3 60', Z4 48', Z5+ 30'/20', Z7 10').
ON_CAP = {3: 3600, 4: 2880, 5: 1800, 6: 1080, 7: 480}


def _pick_fill(rng, cands):
    """cands: [(used_seconds, *params)]. Pick randomly among those using >=95% of the best fill."""
    best = max(c[0] for c in cands)
    good = [c for c in cands if c[0] >= 0.95 * best]
    return rng.choice(good)


def _grow_work(w: int, r: int, n: int, budget: int, wmax: int, on_cap: int):
    """Lengthen each effort (keeping the rest ratio) until n reps fill the budget."""
    ratio = r / w
    while True:
        w2 = qdur(w + (30 if w < 600 else 60))
        r2 = max(30, qdur(w2 * ratio))
        if w2 > wmax or n * (w2 + r2) > budget or n * w2 > on_cap:
            return w, r
        w, r = w2, r2


def rest_power(rng, float_ok: bool = False) -> float:
    if float_ok and rng.random() < 0.22:
        return rng.choice([0.65, 0.70, 0.75])
    return rng.choice([0.45, 0.50, 0.50, 0.55, 0.55, 0.60])


def rest_dur(rng, z: int, w: int, ext: bool) -> int:
    """Recovery length after one effort (lower bounds H6)."""
    if z >= 7:
        if w <= 12:
            off = rng.choice([50, 50, 110, 170, 350] if ext else [50, 50, 110, 170])
        else:
            off = qdur(w * rng.choice([3, 4, 5, 6]))
        return off
    if z == 6:
        ratio = rng.choice([1, 1, 1, 1.5, 2, 3] + ([4, 6, 9] if ext else []))
    elif z == 5:
        if w <= 30:
            ratio = rng.choice([1, 1, 2, 3, 5])
        else:
            ratio = rng.uniform(0.5, 2.0) if ext else rng.choice([0.75, 1.0, 1.0, 1.0, 1.25, 1.5])
    else:
        if w <= 60:
            ratio = rng.choice([0.5, 1, 1, 2, 3]) if ext else 1.0
        elif w <= 180:
            ratio = rng.uniform(0.5, 1.0)
        elif w <= 480:
            ratio = rng.uniform(0.33, 0.6)
        elif w <= 1200:
            ratio = rng.uniform(0.2, 0.4)
        else:
            ratio = rng.uniform(0.15, 0.3)
    r = qdur(w * ratio)
    return max(r, 10 if w <= 30 else 30)


def rest_bounds(z: int, w: int) -> tuple:
    """Range (lo, hi) of the recovery after one w-second effort in zone z.
    Z3/Z4 rests stay short even after long steps;
    Z5 rests about match the effort, Z6 up to twice, Z7 sprints several times."""
    if z >= 7:
        lo, hi, cap = (50, 170, 360) if w <= 12 else (3 * w, 6 * w, 360)
    elif z == 6:
        lo, hi, cap = w, 2 * w, 300
    elif z == 5:
        lo, hi, cap = 0.75 * w, 1.25 * w, 300
    elif w <= 180:
        lo, hi, cap = 0.5 * w, 1.0 * w, 300
    elif w <= 420:
        lo, hi, cap = 0.4 * w, 0.6 * w, 300
    else:
        lo, hi, cap = 0.25 * w, 0.4 * w, 300
    floor = 30 if (z >= 5 or w <= 60) else 60
    lo = min(max(lo, floor), cap)
    hi = min(max(hi, lo), cap)
    return qdur(lo), qdur(hi)


def label_for(z: int, p: float) -> str:
    if 0.88 <= p <= 0.94:
        return "Sweet Spot"
    return ZONE_LABEL[z]


# Z3/Z4 efforts of up to 5 min may carry a high cadence too.
# Share of the cadence-carrying Z3/Z4 efforts (<= 300 s) that get 100–110 rpm instead of 85–95.
HI_CAD_Z34 = 0.35
HI_CAD_Z34_MAX = 300


def _cad_for(rng, z: int, w: int, mode: Optional[str]) -> Optional[int]:
    """Cadence target for an effort. mode: None (random ~30%), 'low', 'high', 'off'."""
    if mode == "off":
        return None
    if mode == "low":
        return rng.choice([55, 60, 60, 65, 65, 70]) if z <= 4 else rng.choice([70, 75])
    if mode == "high":
        return rng.choice([100, 105, 110, 110, 115, 120]) if z >= 5 else rng.choice([100, 100, 105, 110])
    if rng.random() < 0.3:
        if z >= 5 and w <= 60:
            return rng.choice([100, 105, 110])
        if z <= 4:
            u = rng.random()
            if u < 0.4:
                return rng.choice([60, 65, 70])
            if z >= 3 and w <= HI_CAD_Z34_MAX and u < 0.4 + HI_CAD_Z34:
                return rng.choice([100, 100, 105, 110])
        return rng.choice([85, 90, 95])
    return None


# --------------------------------------------------------------------------- classic repeats
def classic_repeats(rng, z: int, budget: int, ext: bool, cad_mode: Optional[str] = None,
                    short: Optional[bool] = None, block_i: int = 0, work_max: Optional[int] = None) -> Block:
    """N x work / rest. Short efforts (<=60s) are grouped into sets. work_max caps the
    effort length of the long form (e.g. 300 s for high-cadence Z3/Z4 efforts)."""
    if short is None:
        short = z >= 6 or rng.random() < ({3: 0.1, 4: 0.15, 5: 0.4}[z] if not ext else {3: 0.25, 4: 0.3, 5: 0.45}[z])
    wr_lo, wr_hi = WORK_RANGE[z]["ext" if ext else "std"] if z in WORK_RANGE else (0, 0)
    if work_max is not None:
        wr_lo, wr_hi = min(wr_lo, work_max), min(wr_hi, work_max)
    if short:
        w = rng.choice(SHORT_WORK[z])
    else:
        w = pick_dur(rng, wr_lo, wr_hi)
    p = zone_power(rng, z, *POWER_RANGE[z]) if z < 7 else pick_power(rng, *POWER_RANGE[7])
    zz = zone_of(p)
    cad = _cad_for(rng, zz, w, cad_mode)
    lab = label_for(zz, p)

    if short:
        r = rest_dur(rng, zz, w, ext)
        rp = rest_power(rng)
        lo, hi = REPS_SHORT[z]
        if ext:
            hi = hi + 8 if z >= 6 else hi + 4
        set_rest = pick_dur(rng, 120, 300)
        cands = []
        for sets in range(1, (5 if ext else 4) + 1):
            n = min(hi, (budget - (sets - 1) * set_rest) // (sets * (w + r)))
            n = min(n, ON_CAP[z] // (sets * w))
            if n < lo:
                continue
            cands.append((sets * n * (w + r) + (sets - 1) * set_rest, sets, n))
        if not cands:
            raise BuildFail("classic short: budget")
        _, sets, n = _pick_fill(rng, cands)
        segs: List[Seg] = []
        for si in range(sets):
            if si:
                segs.append(Seg("steady", "rest", dur=set_rest, p=rest_power(rng), block=block_i))
            segs.append(Seg("intervals", "work", reps=n, on=w, off=r, on_p=p, off_p=rp,
                            cad=cad, cad_rest=(rng.choice([85, 90]) if cad else None),
                            label=lab, block=block_i, rep_i=si + 1, rep_n=sets))
        name = (f"{sets}x({n}x{fmt_pair(w, r)}) {lab}" if sets > 1
                else f"{n}x{fmt_pair(w, r)} {lab}")
        summary = (f"{sets} sets of {n} x {fmt_dur(w)} at {pct(p)}% FTP / {fmt_dur(r)} easy"
                   if sets > 1 else f"{n} x {fmt_dur(w)} at {pct(p)}% FTP / {fmt_dur(r)} easy")
        return Block(segs, "classic_repeats", name, summary, {zz}, sprint=p > 2.0)

    lo, hi = REPS_LONG[z]
    for _ in range(6):
        r = rest_dur(rng, zz, w, ext)
        n_fit = budget // (w + r)
        if n_fit >= lo:
            break
        w = qdur(w * 0.75)
        if w < 60:
            raise BuildFail("classic: budget")
    else:
        raise BuildFail("classic: budget")
    if work_max is not None:
        hi += 4                       # short efforts: more of them fill the block
    n = rng.randint(lo, min(hi, n_fit))
    w, r = _grow_work(w, r, n, budget, wr_hi, ON_CAP[z])
    rp = rest_power(rng, float_ok=zz in (3, 4))
    segs = []
    if rng.random() < 0.5 or zz >= 5:
        segs.append(Seg("intervals", "work", reps=n, on=w, off=r, on_p=p, off_p=rp, cad=cad,
                        cad_rest=(90 if cad else None), label=lab, block=block_i, rep_n=n))
    else:
        for i in range(n):
            if i:
                segs.append(Seg("steady", "rest", dur=r, p=rp, block=block_i))
            segs.append(Seg("steady", "work", dur=w, p=p, cad=cad, label=lab, block=block_i, rep_i=i + 1, rep_n=n))
    name = f"{n}x{fmt_dur(w)} {lab}"
    summary = f"{n} x {fmt_dur(w)} at {pct(p)}% FTP with {fmt_dur(r)} recovery"
    return Block(segs, "classic_repeats", name, summary, {zz})


# --------------------------------------------------------------------------- cadence changes
# cad axis on tempo / threshold: sustained
# Z3/Z4 efforts of 4–20 min at one power whose cadence switches between 100–110 rpm and either
# 85–95 rpm (mid) or 60–70 rpm (low, big gear). High-cadence parts are 15–50% of the effort.
CAD_CHANGE_PARTNER = [("mid", 0.70), ("low", 0.30)]


def cadence_changes(rng, z: int, budget: int, partner: str, block_i: int = 0) -> Block:
    p = zone_power(rng, z, *POWER_RANGE[z])
    if z == 4:
        p = min(p, 0.97)
    lab = label_for(zone_of(p), p)
    for _ in range(12):
        h = rng.choice([60, 60, 90, 120, 120, 180])
        share = rng.uniform(0.2, 0.5)
        o = min(600, max(60, qdur(h * (1 - share) / share)))
        k = rng.randint(2, 5)
        tail = rng.random() < 0.5                      # end on the partner cadence
        w = k * (o + h) + (o if tail else 0)
        if not 240 <= w <= 1200:
            continue
        r = qdur(w * rng.uniform(0.2, 0.4))
        n_max = min(4, (budget + r) // (w + r), ON_CAP[z] // w)
        if n_max >= 2:
            break
    else:
        raise BuildFail("cadence changes: budget")
    n = rng.randint(2, n_max)
    hc = rng.choice([100, 105, 105, 110])
    oc = rng.choice([85, 90, 90, 95]) if partner == "mid" else rng.choice([60, 65, 65, 70])
    rp = rest_power(rng, float_ok=True)
    segs: List[Seg] = []
    for i in range(n):
        if i:
            segs.append(Seg("steady", "rest", dur=r, p=rp, block=block_i))
        parts = [(o, oc), (h, hc)] * k + ([(o, oc)] if tail else [])
        for j, (d, c) in enumerate(parts):
            segs.append(Seg("steady", "work", dur=d, p=p, cad=c, label=lab, block=block_i, rep_i=i + 1, rep_n=n,
                            note="cad-first" if j == 0 else ("cad-up" if c == hc else "cad-down"),
                            group_dur=w if j == 0 else 0))
    name = f"{n}x{fmt_dur(w)} {lab}"
    other = f"{oc} rpm" + (" big gear" if partner == "low" else "")
    summary = (f"{n} x {fmt_dur(w)} at {pct(p)}% FTP with {fmt_dur(r)} recovery; in each, alternate "
               f"{fmt_dur(o)} at {other} and {fmt_dur(h)} at {hc} rpm ({k}x)")
    return Block(segs, "cadence_changes", name, summary, {zone_of(p)})


# --------------------------------------------------------------------------- long steady blocks
def long_steady_blocks(rng, z: int, budget: int, ext: bool, cad_mode: Optional[str] = None, block_i: int = 0) -> Block:
    """1–4 sustained efforts of 8–20 min (Z3 up to 40 min extended), rest 0.2–0.4x."""
    p = zone_power(rng, z, *POWER_RANGE[z])
    if z == 4:
        p = min(p, 0.97) if rng.random() < 0.7 else p   # long Z4 blocks sit near the bottom of the band
    lab = label_for(zone_of(p), p)
    wmax = (2400 if ext else 1200) if z == 3 else (1500 if ext else 1200)
    for _ in range(8):
        w = pick_dur(rng, 480, wmax)
        r = qdur(w * rng.uniform(0.2, 0.4))
        n_max = (budget + r) // (w + r)
        if n_max >= (2 if not ext else 1):
            break
        wmax = max(480, int(wmax * 0.75))
    else:
        raise BuildFail("long steady: budget")
    n = rng.randint(1 if ext else 2, max(1 if ext else 2, min(n_max, 4 if z == 3 else 3)))
    w, r = _grow_work(w, r, n, budget, wmax, ON_CAP[z])
    cad = _cad_for(rng, zone_of(p), w, cad_mode)
    rp = rest_power(rng, float_ok=True)
    segs = []
    for i in range(n):
        if i:
            segs.append(Seg("steady", "rest", dur=r, p=rp, block=block_i))
        segs.append(Seg("steady", "work", dur=w, p=p, cad=cad, label=lab, block=block_i, rep_i=i + 1, rep_n=n))
    name = f"{n}x{w // 60}min {lab}" if n > 1 else f"{w // 60}min {lab}"
    summary = (f"{n} x {fmt_dur(w)} at {pct(p)}% FTP with {fmt_dur(r)} recovery" if n > 1
               else f"{fmt_dur(w)} sustained at {pct(p)}% FTP")
    return Block(segs, "long_steady_blocks", name, summary, {zone_of(p)})


# --------------------------------------------------------------------------- over-under
def over_under(rng, budget: int, ext: bool, nb: Optional[int] = None, block_i: int = 0) -> Block:
    """Alternating under (85–95%) / over (105–120%) segments, 6–12 per block, 2–4 blocks."""
    under = pick_power(rng, 0.85, 0.95)
    over = pick_power(rng, 1.05, 1.25 if ext else 1.20)
    ud = rng.choice([60, 90, 120, 120, 150, 180])
    od = rng.choice([20, 30, 30, 30, 45, 60])
    k = rng.randint(3, 6)
    nb = nb or rng.randint(2, 4)
    for _ in range(12):
        blen = ud + k * (od + ud)
        brest = max(120, qdur(blen * rng.uniform(0.3, 0.5)))
        total = nb * blen + (nb - 1) * brest
        if total <= budget:
            break
        if nb > 2 or (nb > 1 and ext):
            nb -= 1
        elif k > 3:
            k -= 1
        elif ud > 60:
            ud = 60
        else:
            raise BuildFail("over-under: budget")
    else:
        raise BuildFail("over-under: budget")

    def ou_len(nb_, k_):
        bl = ud + k_ * (od + ud)
        return nb_ * bl + (nb_ - 1) * max(120, qdur(bl * 0.4))
    while True:   # B: add blocks / overs while they fit
        opts = [o for o, (a, b) in (("nb", (nb + 1, k)), ("k", (nb, k + 1)))
                if (a <= (4 if nb > 1 or ext else 2) and b <= 6 and ou_len(a, b) <= budget)]
        if not opts:
            break
        if rng.choice(opts) == "nb":
            nb += 1
        else:
            k += 1
    while ud < 180 and ou_len(nb, k) < budget:   # B: then lengthen the unders (not the rests)
        ud += 30
        if ou_len(nb, k) > budget:
            ud -= 30
            break
    blen = ud + k * (od + ud)
    brest = max(120, qdur(blen * 0.4))
    segs = []
    for bi in range(nb):
        if bi:
            segs.append(Seg("steady", "rest", dur=brest, p=rest_power(rng), block=block_i))
        segs.append(Seg("steady", "work", dur=ud, p=under, label="Over-under", note="under",
                        block=block_i, rep_i=bi + 1, rep_n=nb))
        segs.append(Seg("intervals", "work", reps=k, on=od, off=ud, on_p=over, off_p=under,
                        label="Over-under", note="ou", block=block_i, rep_i=bi + 1, rep_n=nb))
    name = (f"Over-Unders {nb}x({k}x{fmt_pair(od, ud)})" if nb > 1
            else f"Over-Unders {k}x{fmt_pair(od, ud)}")
    summary = (f"{nb} block{'s' if nb != 1 else ''} of {k} overs ({fmt_dur(od)} at {pct(over)}%) "
               f"between unders ({fmt_dur(ud)} at {pct(under)}%)")
    return Block(segs, "over_under", name, summary, {zone_of(under), zone_of(over)})


# --------------------------------------------------------------------------- sweet spot over-unders
# Two powers at or below FTP alternating without a rest (over_under crosses FTP, this does not).
#   long : 3-5 min at 93-97% / 3-5 min at 82-89%
#   short: 30 s - 2 min at 93-102% / 1-3 min at 80-90%
SST_FORM = {  # form -> upper lengths, lower lengths (None = same as the upper), powers, round trips per block
    "long": dict(up=[180, 240, 300, 300, 300], down=[None, None, None, 180, 240, 300], up_p=(0.93, 0.97),
                 down_p=(0.82, 0.89), trips=(2, 4), block=(720, 2400)),
    "short": dict(up=[30, 60, 60, 60, 90, 120], down=[60, 90, 120, 120, 180], up_p=(0.93, 1.02),
                  down_p=(0.80, 0.90), trips=(3, 10), block=(480, 2400)),
}
SST_UP_FIRST = 0.57


def sst_over_under(rng, budget: int, form: str, block_i: int = 0) -> Block:
    """1-4 blocks of alternating powers below FTP; easy riding only between the blocks."""
    f = SST_FORM[form]
    ud = rng.choice(f["up"])
    dd = rng.choice(f["down"]) or ud
    up, down = pick_power(rng, *f["up_p"]), pick_power(rng, *f["down_p"])
    if not 0.05 - 1e-9 <= up - down <= 0.20 + 1e-9:
        raise BuildFail("sst: contrast")
    t = rng.uniform(0.15, 0.45)                        # recovery as a share of the block
    cands = []
    for k in range(f["trips"][0], f["trips"][1] + 1):
        blen = k * (ud + dd)
        if not f["block"][0] <= blen <= f["block"][1]:
            continue
        r = min(360, max(120, qdur(blen * t)))
        for nb in range(1, 5):
            total = nb * blen + (nb - 1) * r
            dose = {3: 0, 4: 0}
            dose[zone_of(up)] += nb * k * ud
            dose[zone_of(down)] += nb * k * dd
            if total <= budget and all(v <= ON_CAP[z] for z, v in dose.items()):
                cands.append((total, k, nb, r))
    if not cands:
        raise BuildFail("sst: budget")
    _, k, nb, r = _pick_fill(rng, cands)
    rp = rest_power(rng)
    steps = [(ud, up), (dd, down)]
    if rng.random() >= SST_UP_FIRST:
        steps.reverse()
    segs: List[Seg] = []
    for bi in range(nb):
        if bi:
            segs.append(Seg("steady", "rest", dur=r, p=rp, block=block_i))
        for j in range(2 * k):
            d, p = steps[j % 2]
            segs.append(Seg("steady", "work", dur=d, p=p, label=label_for(zone_of(p), p), block=block_i,
                            rep_i=bi + 1, rep_n=nb, group_dur=k * (ud + dd) if j == 0 else 0,
                            note="sst-first" if j == 0 else ("sst-up" if p == up else "sst-down")))
    lead = "SST" if form == "long" else "Sweet Spot Waves"
    pair = f"{k}x{fmt_pair(ud, dd)}"
    name = f"{lead} {nb}x({pair})" if nb > 1 else f"{lead} {pair}"
    summary = (f"{f'{nb} x ' if nb > 1 else ''}{fmt_dur(k * (ud + dd))} without a break, alternating {fmt_dur(ud)} at "
               f"{pct(up)}% and {fmt_dur(dd)} at {pct(down)}% FTP")
    return Block(segs, "sst_over_under", name, summary, {zone_of(up), zone_of(down)})


# --------------------------------------------------------------------------- micro intervals
MICRO_PAIRS = [  # (on, off, (power band))
    (40, 20, (1.05, 1.15)), (30, 30, (0.95, 1.30)), (20, 40, (1.20, 1.50)), (15, 15, (1.15, 1.40)),
    (10, 20, (1.20, 1.50)), (20, 10, (1.05, 1.18)), (10, 50, (1.60, 2.00)), (30, 15, (1.05, 1.15)),
]


def micro_intervals(rng, budget: int, ext: bool, hi: bool = False, block_i: int = 0) -> Block:
    """<=40s efforts x 12–60 in 1–4 sets."""
    on, off, (plo, phi) = rng.choice(MICRO_PAIRS)
    if hi:
        plo = (plo + phi) / 2
    p = pick_power(rng, plo, phi)
    rp = rng.choice([0.45, 0.50, 0.50, 0.55]) if on <= off else rng.choice([0.50, 0.55, 0.60])
    set_rest = pick_dur(rng, 180, 300)
    zz = zone_of(p)
    cands = []
    for sets in range(1, (4 if ext else 3) + 1):
        n = min(20, (budget - (sets - 1) * set_rest) // (sets * (on + off)), 60 // sets,
                ON_CAP[min(zz, 7)] // (sets * on))
        if n < 6 or sets * n < 12:
            continue
        cands.append((sets * n * (on + off) + (sets - 1) * set_rest, sets, n))
    if not cands:
        raise BuildFail("micro: budget")
    _, sets, n = _pick_fill(rng, cands)
    cad = rng.choice([100, 105, 110]) if (zz >= 5 and rng.random() < 0.35) else None
    segs = []
    for si in range(sets):
        if si:
            segs.append(Seg("steady", "rest", dur=set_rest, p=rest_power(rng), block=block_i))
        segs.append(Seg("intervals", "work", reps=n, on=on, off=off, on_p=p, off_p=rp, cad=cad,
                        cad_rest=(90 if cad else None), label="Micro", block=block_i, rep_i=si + 1, rep_n=sets))
    name = f"Microbursts {sets}x({n}x{on}/{off})" if sets > 1 else f"Microbursts {n}x{on}/{off}"
    summary = f"{sets} x {n} x {on}s at {pct(p)}% FTP / {off}s at {pct(rp)}%"
    return Block(segs, "micro_intervals", name, summary, {zz})


# --------------------------------------------------------------------------- pyramid / ladder
PYR_UNITS = {3: [120, 150, 180, 240, 300], 4: [60, 90, 120, 150, 180, 240], 5: [30, 45, 60, 90, 120]}
PYR_MAX_STEP = {3: 1200, 4: 900, 5: 360}


def pyramid(rng, budget: int, ext: bool, ladder: bool = False, block_i: int = 0,
            z: Optional[int] = None, inverse: Optional[bool] = None) -> Block:
    """Steps rising and falling in length (ladder: one direction). Rests follow the zone and
    length of the step before them (rest_bounds); the budget is filled by choosing the step
    unit and the number of steps, never by stretching the rests."""
    z = z or rng.choice([3, 4, 4, 5, 5])
    inverse = (rng.random() < 0.5) if inverse is None else inverse
    p_base = zone_power(rng, z, *POWER_RANGE[z])
    t = rng.random()                                   # where in the rest range this pyramid sits
    const_rest = z <= 4 and rng.random() < 0.4         # some Z3/Z4 pyramids keep one rest
    rising = rng.random() < 0.6
    rp = rest_power(rng, float_ok=z <= 4)

    def shape(peak):
        if ladder:
            return list(range(1, peak + 1)) if rising else list(range(peak, 0, -1))
        return list(range(1, peak + 1)) + list(range(peak - 1, 0, -1))

    def build(unit, peak, off):
        units = shape(peak)
        top = max(units)
        durs = [qdur(off + u * unit) for u in units]     # off > 0: e.g. 3-4-5-4-3 min
        if max(durs) > PYR_MAX_STEP[z] or sum(durs) > ON_CAP[z]:
            return None
        if inverse:   # shorter steps go harder: +3..4% per unit below the peak, capped one zone up
            step = 0.03 if z < 5 else 0.04
            pws = [round(min(p_base + (top - u) * step, POWER_RANGE[min(z + 1, 6)][1]), 2) for u in units]
        else:
            pws = [p_base] * len(units)
        rests = []
        for d, pw in zip(durs[:-1], pws[:-1]):
            lo, hi = rest_bounds(zone_of(pw), d)
            rests.append(qdur(lo + t * (hi - lo)))
        if const_rest and rests:
            rests = [qdur(sum(rests) / len(rests))] * len(rests)
        total = sum(durs) + sum(rests)
        return (total, units, durs, pws, rests) if total <= budget else None

    peaks = range(3, 6) if ladder else range(2, 6)
    cands = [c for c in (build(u, pk, o) for u in PYR_UNITS[z] for pk in peaks
                         for o in ((0, u // 2, u) if u >= 60 else (0,))) if c]
    if not cands:
        raise BuildFail("pyramid: budget")
    _, units, durs, pws, rests = _pick_fill(rng, cands)
    segs = []
    zones = set()
    for i, (d, pw) in enumerate(zip(durs, pws)):
        zones.add(zone_of(pw))
        if i:
            segs.append(Seg("steady", "rest", dur=rests[i - 1], p=rp, block=block_i))
        segs.append(Seg("steady", "work", dur=d, p=pw, label=label_for(zone_of(pw), pw), block=block_i,
                        rep_i=i + 1, rep_n=len(units)))
    minutes = all(d % 60 == 0 for d in durs)
    seq = "-".join(f"{d // 60}" if minutes else f"{d}" for d in durs) + ("min" if minutes else "s")
    kind = "Ladder" if ladder else "Pyramid"
    lab = ZONE_LABEL[z]
    name = f"{kind} {seq} {lab}"
    if len(name) > 40:
        name = f"{kind} {len(durs)} steps {lab}"
    summary = (f"{kind.lower()} of {len(durs)} steps ({seq}) at {pct(p_base)}% FTP"
               + (", shorter steps harder" if inverse else ""))
    return Block(segs, "ladder" if ladder else "pyramid", name, summary, zones)


# --------------------------------------------------------------------------- power ladder
# Equal-length steps whose power rises or falls step by step.
#   staircase: steps back to back
#   rested   : an easy gap after each step
STAIR_STEP = [40, 60, 60, 90, 120, 120, 120, 150, 180]
STAIR_INC = [0.03, 0.04, 0.05, 0.05, 0.08, 0.10, 0.10]
RESTED_STEP = {4: [120, 180, 240, 300, 360, 420, 480, 540], 5: [60, 90, 90, 120, 180, 180, 240, 300],
               6: [60, 60, 90, 120]}
RESTED_INC = [0.02, 0.02, 0.03, 0.04, 0.05, 0.05, 0.05, 0.10]
RESTED_START = {4: (0.86, 0.96), 5: (1.00, 1.10), 6: (1.10, 1.20)}


def power_ladder(rng, budget: int, kind: str, z: int = 4, down: Optional[bool] = None,
                 block_i: int = 0) -> Block:
    """kind 'staircase' (no rest between steps) or 'rested'. z: zone the ladder centres on
    (rested) / tops out in (staircase). The budget is filled through steps per ladder, step
    length and the number of ladders; rests follow rest_bounds."""
    down = (rng.random() < 0.2) if down is None else down
    rp = rest_power(rng)
    t = rng.random()
    if kind == "staircase":
        inc = rng.choice(STAIR_INC)
        top_hi = {3: 0.89, 4: 1.04, 5: 1.18}.get(z, 1.20)
        start_lo = 0.76
        set_rest = pick_dur(rng, 120, 300)
        # leftover time goes to an extra block
        max_sets = rng.choice([1, 1, 2, 2, 2, 3, 4])
        cands = []
        for n in range(3, 6):
            start = round(top_hi - (n - 1) * inc, 2)
            start = max(start_lo, start - rng.choice([0, 0, 0.03, 0.05]))
            if start + (n - 1) * inc > 1.20 + 1e-9 or start + inc * (n - 1) < 0.84:
                continue
            for d in STAIR_STEP:
                for sets in range(1, max_sets + 1):
                    tot = sets * n * d + (sets - 1) * set_rest
                    hard = sum(d for i in range(n) if start + i * inc >= 1.05) * sets
                    if tot <= budget and hard <= ON_CAP[5] and sets * n * d <= ON_CAP[4]:
                        cands.append((tot, n, d, sets, round(start, 2)))
        if not cands:
            raise BuildFail("power ladder: budget")
        _, n, d, sets, start = _pick_fill(rng, cands)
        pws = [round(start + i * inc, 2) for i in range(n)]
        rests = [0] * (n - 1)
    else:
        z = min(max(z, 4), 6)
        inc = rng.choice(RESTED_INC)
        set_rest = pick_dur(rng, 180, 300)
        lo_s, hi_s = RESTED_START[z]
        cands = []
        for n in range(3, 6):
            start = pick_power(rng, lo_s, hi_s)
            pws = [round(start + i * inc, 2) for i in range(n)]
            if pws[-1] > 1.35:
                continue
            for d in RESTED_STEP[z]:
                rs = []
                for pw in (pws[::-1] if down else pws)[:-1]:
                    lo, hi = rest_bounds(zone_of(pw), d)
                    rs.append(qdur(lo + t * (hi - lo)))
                one = n * d + sum(rs)
                for sets in range(1, 3):
                    tot = sets * one + (sets - 1) * set_rest
                    if tot <= budget and sets * n * d <= ON_CAP[min(zone_of(max(pws)), 7)]:
                        cands.append((tot, n, d, sets, tuple(pws), tuple(rs)))
        if not cands:
            raise BuildFail("power ladder: budget")
        _, n, d, sets, pws, rests = _pick_fill(rng, cands)
        pws = list(pws)
    if down:
        pws = pws[::-1]
    segs: List[Seg] = []
    zones = set()
    for si in range(sets):
        if si:
            segs.append(Seg("steady", "rest", dur=set_rest, p=rest_power(rng), block=block_i))
        for i, pw in enumerate(pws):
            zones.add(zone_of(pw))
            if i and rests[i - 1]:
                segs.append(Seg("steady", "rest", dur=rests[i - 1], p=rp, block=block_i))
            segs.append(Seg("steady", "work", dur=d, p=pw, label=label_for(zone_of(pw), pw), block=block_i,
                            note="step", rep_i=i + 1, rep_n=n))
    a, b = pct(pws[0]), pct(pws[-1])
    lead = "Staircase" if kind == "staircase" else "Power Ladder"
    shape = f"{n}x{fmt_dur(d)}"
    name = f"{lead} {sets}x({shape}) {a}-{b}%" if sets > 1 else f"{lead} {shape} {a}-{b}%"
    how = "back to back" if kind == "staircase" else "with easy spinning between steps"
    summary = (f"{'' if sets == 1 else f'{sets} x '}{n} steps of {fmt_dur(d)} {'down' if down else 'up'} "
               f"from {a}% to {b}% FTP, {how}")
    return Block(segs, "power_ladder", name, summary, zones)


# --------------------------------------------------------------------------- ramps
# Efforts whose power changes smoothly from start to end.
#   single  : one rising ramp per effort
#   sawtooth: 2-4 tempo ramps back to back, dropping to the start power each time
#   updown  : up and straight back down, once or twice
RAMP = {  # target type -> lengths (s), start power, end power
    "tempo": ([180, 240, 300, 300, 360, 480, 600], (0.70, 0.80), (0.85, 0.92)),
    "threshold": ([180, 240, 300, 300, 360, 480, 600], (0.82, 0.92), (0.95, 1.05)),
    "vo2": ([60, 90, 120, 120, 180, 240, 300], (0.95, 1.08), (1.10, 1.20)),
    "anaerobic": ([30, 45, 60, 60, 90, 120], (1.05, 1.20), (1.30, 1.50)),
    "mixed": ([180, 240, 300, 300, 360, 480, 600], (0.70, 0.80), (1.00, 1.10)),
}
RAMP_SAWTOOTH = ([180, 240, 300, 300, 360], (0.75, 0.80), (0.86, 0.92))
RAMP_REPS = {"single": (3, 8), "sawtooth": (1, 5), "updown": (2, 6)}


def ramps(rng, budget: int, form: str, target: str, block_i: int = 0) -> Block:
    """Repeated ramp efforts; rests follow rest_bounds for the mean power and length of the effort."""
    lens, start, end = RAMP_SAWTOOTH if form == "sawtooth" else RAMP[target]
    a, b = pick_power(rng, *start), pick_power(rng, *end)
    if b - a < 0.05 - 1e-9:
        raise BuildFail("ramps: rise")
    if form == "single":
        parts = [(a, b)]
    elif form == "sawtooth":
        parts = [(a, b)] * rng.choice([2, 3, 3, 4])
    else:
        parts = [(a, b), (b, a)] * rng.choice([1, 1, 2])
    lo_n, hi_n = RAMP_REPS[form]
    if target == "anaerobic":
        hi_n += 4                                      # short efforts: more of them fill the block
    t = rng.random()                                   # where in the rest range this block sits
    hard_cap = ON_CAP[6] if target == "anaerobic" else ON_CAP[5]
    cands = []
    for d in sorted(set(lens)):
        w = d * len(parts)
        lo, hi = rest_bounds(zone_of((a + b) / 2), w)
        r = qdur(lo + t * (hi - lo))
        dose = ramp_dose(d, a, b)                      # the same for the way up and the way down
        for n in range(lo_n, hi_n + 1):
            k = n * len(parts)
            hard = k * sum(v for z, v in dose.items() if z >= 5)
            total = n * w + (n - 1) * r
            if (total <= budget and k * dose.get(3, 0) <= ON_CAP[3] and k * dose.get(4, 0) <= ON_CAP[4]
                    and hard <= hard_cap):
                cands.append((total, d, n, r))
    if not cands:
        raise BuildFail("ramps: budget")
    _, d, n, r = _pick_fill(rng, cands)
    rp = rest_power(rng)
    segs: List[Seg] = []
    for i in range(n):
        if i:
            segs.append(Seg("steady", "rest", dur=r, p=rp, block=block_i))
        for j, (p0, p1) in enumerate(parts):
            segs.append(Seg("ramp", "work", dur=d, lo=p0, hi=p1, label="Ramp", block=block_i, rep_i=i + 1, rep_n=n,
                            group_dur=d * len(parts) if j == 0 else 0,
                            note="ramp-first" if j == 0 else ("ramp-again" if p1 > p0 else "ramp-down")))
    rng_txt = f"{pct(a)}-{pct(b)}%"
    sets = f"{n}x" if n > 1 else ""
    m = len(parts)
    rec = f", {fmt_dur(r)} recovery" if n > 1 else ""
    if form == "single":
        name = f"Ramps {n}x{fmt_dur(d)} {rng_txt}"
        summary = f"{n} x {fmt_dur(d)} rising smoothly from {pct(a)}% to {pct(b)}% FTP{rec}"
    elif form == "sawtooth":
        name = f"Sawtooth Ramps {sets}{f'({m}x{fmt_dur(d)})' if n > 1 else f'{m}x{fmt_dur(d)}'} {rng_txt}"
        summary = (f"{f'{n} x ' if n > 1 else ''}{m} ramps of {fmt_dur(d)} back to back, each from {pct(a)}% to "
                   f"{pct(b)}% FTP{rec}")
    else:
        pair = f"{fmt_dur(d)} up/down"
        name = f"Up-Down Ramps {n}x{fmt_dur(d * m)} {rng_txt}"
        summary = f"{n} x {fmt_dur(d * m)}: {pair}{' twice' if m == 4 else ''}, {pct(a)}% to {pct(b)}% FTP and back{rec}"
    return Block(segs, "ramps", name, summary, set(ramp_dose(d, a, b)))


# --------------------------------------------------------------------------- surges in tempo
def surge_in_tempo(rng, budget: int, ext: bool, block_i: int = 0) -> Block:
    base = pick_power(rng, 0.80, 0.95)
    surge = pick_power(rng, 1.30, 2.00 if not ext else 2.20)
    sd = rng.choice([10, 15, 15, 20, 30])
    gap = rng.choice([90, 120, 120, 150, 180])
    nb = rng.randint(2, 3)
    for _ in range(12):
        k = rng.randint(3, 6)
        lead = rng.choice([60, 90, 120])
        blen = lead + k * (sd + gap)
        brest = pick_dur(rng, 180, 300)
        if nb * blen + (nb - 1) * brest <= budget:
            break
        if nb > 1 and rng.random() < 0.5:
            nb -= 1
    else:
        raise BuildFail("surge: budget")
    while True:   # B: more surges per block, or another block, while they fit
        opts = [o for o, (a, b) in (("nb", (nb + 1, k)), ("k", (nb, k + 1)))
                if a <= 3 and b <= 8 and a * (lead + b * (sd + gap)) + (a - 1) * brest <= budget]
        if not opts:
            break
        if rng.choice(opts) == "nb":
            nb += 1
        else:
            k += 1
    lab = "Tempo" if base < 0.90 else "Threshold"
    segs = []
    for bi in range(nb):
        if bi:
            segs.append(Seg("steady", "rest", dur=brest, p=rest_power(rng), block=block_i))
        segs.append(Seg("steady", "work", dur=lead, p=base, label=lab, note="surge-base", block=block_i,
                        rep_i=bi + 1, rep_n=nb))
        segs.append(Seg("intervals", "work", reps=k, on=sd, off=gap, on_p=surge, off_p=base,
                        cad=(rng.choice([100, 110]) if rng.random() < 0.3 else None),
                        label="Surge", note="surge", block=block_i, rep_i=bi + 1, rep_n=nb))
    blen_min = (lead + k * (sd + gap)) / 60
    name = f"{lab} Surges {nb}x{blen_min:.0f}min"
    summary = f"{nb} x {blen_min:.0f}min at {pct(base)}% with {k} surges of {sd}s at {pct(surge)}%"
    return Block(segs, "surge_in_tempo", name, summary, {zone_of(base), zone_of(surge)}, sprint=surge > 2.0)


# --------------------------------------------------------------------------- aerobic
# Cadence styles for recovery/endurance riding
#   high    short spin-up drills
#   kicks   many short spin-ups in sets
#   hblocks longer high-cadence blocks
#   whole   (almost) the whole main set at 95–105 rpm, mainly long rides
#   low     big-gear drills at 60–70 rpm
#   mid     a plain 85–95 rpm target over the whole ride (constant or a slow progression)
CAD_STYLES = ("high", "kicks", "hblocks", "whole", "low", "mid")


def steady_aerobic(rng, z: int, budget: int, cad_drills: Optional[str] = None, block_i: int = 0,
                   lift: Optional[bool] = None) -> Block:
    """Recovery/endurance riding; optionally rolling power and cadence work.
    lift: recovery spin-ups at 60–68% FTP instead of the base power (low-power spin);
    None picks either at random."""
    lo, hi = (0.45, 0.55) if z == 1 else (0.62, 0.72)
    base = pick_power(rng, lo, hi)
    lbl = ZONE_LABEL[z]
    segs: List[Seg] = []
    remaining = budget

    def easy(dur, p=base, cad=None):
        segs.append(Seg("steady", "work", dur=qdur(dur), p=p, cad=cad, label=lbl, block=block_i))

    if lift is None:
        lift = rng.random() < 0.5
    hp = base if (z != 1 or not lift) else pick_power(rng, 0.60, 0.68)   # spin-up power
    if cad_drills in ("high", "low"):
        # spin-ups (100–115 rpm) or big-gear low cadence (60–70 rpm) drills sprinkled in the ride
        hi_ = cad_drills == "high"
        dd = rng.choice([45, 60, 60, 60, 90, 120]) if hi_ else rng.choice([60, 120, 180])
        kmax = max(4, min(10, int(0.25 * remaining // dd))) if hi_ else 6
        k = rng.randint(4 if hi_ else 3, kmax)
        cad = rng.choice([100, 105, 110, 115]) if hi_ else rng.choice([60, 65, 70])
        dp = hp if hi_ else min(0.75, round(base + 0.05, 2))
        gap = (remaining - k * dd) // (k + 1)
        if gap < 120:
            raise BuildFail("aerobic drills: budget")
        for i in range(k):
            easy(gap)
            segs.append(Seg("steady", "work", dur=dd, p=dp, cad=cad, label="Spin-up" if hi_ else "Big gear",
                            block=block_i, rep_i=i + 1, rep_n=k))
        drill = "spin-ups" if hi_ else "big-gear efforts"
        summary = f"{lbl.lower()} riding at {pct(base)}% FTP with {k} x {fmt_dur(dd)} {drill} at {cad} rpm"
        if dp != base and hi_:
            summary += f" ({pct(dp)}% FTP)"
    elif cad_drills == "kicks":
        on = rng.choice([15, 20, 20, 30])
        off = rng.choice([20, 30, 40, 40, 45, 60])
        reps = rng.randint(6, 10)
        sets = min(4, max(1, int(rng.uniform(0.35, 0.65) * remaining // (reps * (on + off)))))
        if sets * reps < 10:
            reps = -(-10 // sets)          # at least 10 kicks per ride
        work = sets * reps * (on + off)
        gap = (remaining - work) // (sets + 1)
        if gap < 180:
            raise BuildFail("aerobic kicks: budget")
        cad = rng.choice([105, 110, 110, 115])
        for si in range(sets):
            easy(gap)
            segs.append(Seg("intervals", "work", reps=reps, on=on, off=off, on_p=hp, off_p=base, cad=cad,
                            label="Spin-up", block=block_i, rep_i=si + 1, rep_n=sets))
        summary = (f"{lbl.lower()} riding at {pct(base)}% FTP with {sets} x {reps} spin-up kicks "
                   f"({on}s at {cad} rpm, {off}s easy)")
    elif cad_drills == "hblocks":
        on = rng.choice([120, 180, 180, 240, 300, 360])
        k = None
        for kk in sorted(range(4, 10), key=lambda _: rng.random()):
            gap = (remaining - kk * on) / (kk + 1)
            if 0.6 * on <= gap <= 2.0 * on and gap >= 120:
                k = kk
                break
        if k is None:
            raise BuildFail("aerobic cadence blocks: budget")
        cad = rng.choice([100, 100, 105, 110])
        for i in range(k):
            easy(gap)
            segs.append(Seg("steady", "work", dur=on, p=hp, cad=cad, label="High cadence", block=block_i,
                            rep_i=i + 1, rep_n=k))
        summary = f"{lbl.lower()} riding at {pct(base)}% FTP with {k} x {fmt_dur(on)} at {cad} rpm"
    elif cad_drills == "whole":
        lead = qdur(rng.choice([0, 0, 300, 600])) if remaining >= 2400 else 0
        if lead:
            easy(lead)
        rest_ = remaining - lead
        parts = 1 if rng.random() < 0.4 else max(2, min(10, int(rest_ // rng.choice([600, 900, 1200]))))
        chunk = rest_ / parts
        cads = [rng.choice([100, 100, 105])] * parts
        for i in range(parts):
            pw = base if parts == 1 else pick_power(rng, max(lo, base - 0.03), min(hi, base + 0.03))
            if parts > 1 and rng.random() < 0.3:
                cads[i] = rng.choice([100, 105])
            easy(chunk, p=pw, cad=cads[i])
        summary = f"{lbl.lower()} at {pct(base)}% FTP, spinning {min(cads)}-{max(cads)} rpm throughout" \
            if len(set(cads)) > 1 else f"{lbl.lower()} at {pct(base)}% FTP, spinning {cads[0]} rpm throughout"
    elif cad_drills == "mid":
        if rng.random() < 0.6:
            cad = rng.choice([85, 90, 90, 95])
            parts = 1 if rng.random() < 0.6 else rng.randint(2, 3)
            for i in range(parts):
                easy(remaining / parts, cad=cad)
            summary = f"steady {lbl.lower()} at {pct(base)}% FTP, {cad} rpm"
        else:   # slow cadence progression (75–95 rpm)
            n = rng.randint(3, 5)
            start = rng.choice([75, 80, 80, 85])
            cads = [min(95, start + 5 * i) for i in range(n)]
            for c in cads:
                easy(remaining / n, cad=c)
            summary = f"{lbl.lower()} at {pct(base)}% FTP, cadence building from {cads[0]} to {cads[-1]} rpm"
    else:
        parts = 1 if rng.random() < 0.5 else rng.randint(2, 4)
        chunk = remaining / parts
        for i in range(parts):
            pw = base if parts == 1 else pick_power(rng, max(lo, base - 0.04), min(hi, base + 0.04))
            easy(chunk, p=pw)
        summary = (f"steady {lbl.lower()} at {pct(base)}% FTP" if parts == 1
                   else f"rolling {lbl.lower()} around {pct(base)}% FTP")
    rest = budget - sum(s.total for s in segs)
    if rest >= 60:
        last = segs[-1]
        cont = last.kind == "steady" and last.label == lbl      # easy chunk: carry its power/cadence on
        easy(rest, p=last.p if cont else base, cad=last.cad if cont else None)
    elif rest < -60:
        raise BuildFail("aerobic: overfilled")
    return Block(segs, "steady_aerobic", lbl, summary, {z} | ({zone_of(hp)} if hp != base else set()))


def aerobic_with_breaks(rng, budget: int, long_ride: bool = False, block_i: int = 0) -> Block:
    """Endurance riding split by short Z1 breaks.
    Blocks: Z2 blocks 4–15 min (10–20 for long rides) with 1–5 min breaks at ~50% FTP,
    Pulses: 1–2 min Z2 / 1 min Z1 as IntervalsT.
    Z2 stays <=75% FTP: above that ZWS reads Z3 and calls the ride tempo."""
    brk_p = rng.choice([0.50, 0.50, 0.50, 0.45, 0.55])
    if not long_ride and rng.random() < 0.2:
        on = rng.choice([60, 60, 90, 120])
        on_p = pick_power(rng, 0.68, 0.75)
        reps = budget // (on + 60)
        if reps < 8:
            raise BuildFail("aerobic pulses: budget")
        reps = min(reps, 90)
        segs = [Seg("intervals", "work", reps=reps, on=on, off=60, on_p=on_p, off_p=brk_p,
                    label="Endurance", block=block_i)]
        rest = budget - reps * (on + 60)
        if rest >= 60:
            segs.append(Seg("steady", "work", dur=qdur(rest), p=on_p, label="Endurance", block=block_i))
        name = f"Endurance Pulses {reps}x{fmt_pair(on, 60)}"
        summary = f"{reps} x {fmt_dur(on)} at {pct(on_p)}% FTP / 1min at {pct(brk_p)}%"
        return Block(segs, "aerobic_with_breaks", name, summary, {2})
    base = pick_power(rng, 0.65, 0.75)
    for _ in range(20):
        blen = pick_dur(rng, 600, 1200) if long_ride else rng.choice([240, 300, 360, 420, 480, 600, 600, 720, 900])
        brk = rng.choice([60, 120, 120, 120, 180, 180, 240, 300])
        n = max(2, int(round((budget + brk) / (blen + brk))))
        blen = (budget - (n - 1) * brk) / n
        share = (n - 1) * brk / budget
        if blen >= 180 and 0.08 <= share <= 0.25:
            break
    else:
        raise BuildFail("aerobic breaks: budget")
    segs = []
    used = 0
    for i in range(n):
        d = qdur(blen) if i < n - 1 else max(180, qdur(budget - used))   # last block takes the rounding
        pw = base if rng.random() < 0.6 else pick_power(rng, max(0.62, base - 0.03), min(0.75, base + 0.03))
        segs.append(Seg("steady", "work", dur=d, p=pw, label="Endurance", block=block_i, rep_i=i + 1, rep_n=n))
        used += d
        if i < n - 1:
            segs.append(Seg("steady", "rest", dur=brk, p=brk_p, label="Easy", block=block_i))
            used += brk
    name = f"Endurance Blocks {n}x{fmt_dur(qdur(blen))}"
    summary = f"{n} x {fmt_dur(qdur(blen))} endurance at {pct(base)}% FTP with {fmt_dur(brk)} easy at {pct(brk_p)}%"
    return Block(segs, "aerobic_with_breaks", name, summary, {2})


def endurance_with_bursts(rng, budget: int, block_i: int = 0) -> Block:
    """Long endurance ride with 2–3 tempo efforts of 10–20 min; >=3 min base around each.
    (No sprints: 150%+ in Z2 riding reads as anaerobic in ZWS.)"""
    base = pick_power(rng, 0.62, 0.72)
    k = rng.randint(2, 3)
    bd = pick_dur(rng, 600, 1200)
    bp = pick_power(rng, 0.76, 0.85)
    gap = (budget - k * bd) // (k + 1)
    if gap < 180:
        raise BuildFail("bursts: budget")
    gap = qdur(gap)
    segs = []
    for i in range(k):
        segs.append(Seg("steady", "filler", dur=gap, p=base, label="Endurance", block=block_i))
        segs.append(Seg("steady", "work", dur=bd, p=bp, label="Tempo", block=block_i, rep_i=i + 1, rep_n=k))
    segs.append(Seg("steady", "filler", dur=gap, p=base, label="Endurance", block=block_i))
    summary = f"endurance at {pct(base)}% FTP with {k} x {bd // 60}min tempo at {pct(bp)}%"
    return Block(segs, "endurance_with_bursts", "Endurance + Tempo", summary, {zone_of(base), zone_of(bp)})


# --------------------------------------------------------------------------- short stimuli in aerobic riding
# Short (10–30 s) stimuli inside the steady riding, one at a time at a near-regular spacing.
# No sprints: ZWS reads them as anaerobic.
AERO_SURGE = {  # style -> (lengths s, power lo/hi, start-to-start period lo/hi s, label, rpm odds)
    "pickup": ([20, 30, 30, 30], 0.85, 0.95, 210, 300, "Pickup", 0.30),
    "surge": ([10, 10, 15, 15, 20], 1.05, 1.35, 240, 360, "Surge", 0.10),
}


def _floor_grid(sec: float) -> int:
    d = qdur(sec)
    while d > sec and d > 5:
        d -= 60 if d > 600 else 30 if d > 120 else 5
    return d


def endurance_surges(rng, budget: int, style: str, block_i: int = 0) -> Block:
    """Z2 riding with a pickup / surge every 3.5–6 min, one at a time, or in
    sets of 3–4 split by a 2–3 min Z1 break. Leftover time is Z2 riding at the start and end."""
    lens, plo, phi, per_lo, per_hi, lab, cad_p = AERO_SURGE[style]
    base = pick_power(rng, 0.62, 0.72)
    sd = rng.choice(lens)
    sp = pick_power(rng, plo, phi)
    off = qdur(rng.uniform(per_lo, per_hi) - sd)
    per = sd + off
    cad = rng.choice([100, 100, 105, 110]) if rng.random() < cad_p else None
    lead = rng.choice([180, 300, 300, 600])
    k = min(16, int((budget - lead) // per))
    if k < 4:
        raise BuildFail("endurance surges: budget")
    sets, brk = 1, 0
    if rng.random() < 0.35 and k >= 6:
        m = rng.choice([3, 3, 4])
        brk = rng.choice([120, 180, 180])
        sets = min(4, int((budget - lead + brk) // (m * per + brk)))
        if sets >= 2:
            k = sets * m
        else:
            sets, brk = 1, 0
    left = budget - lead - k * per - (sets - 1) * brk
    head = _floor_grid(lead + left / 2)
    tail = budget - head - k * per - (sets - 1) * brk
    segs: List[Seg] = [Seg("steady", "filler", dur=head, p=base, label="Endurance", block=block_i)]
    for si in range(sets):
        if si:
            segs.append(Seg("steady", "rest", dur=brk, p=rest_power(rng), block=block_i))
        segs.append(Seg("intervals", "work", reps=k // sets, on=sd, off=off, on_p=sp, off_p=base, cad=cad,
                        label=lab, note="pickup" if style == "pickup" else "surge", block=block_i,
                        rep_i=si + 1, rep_n=sets))
    tail = _floor_grid(tail)
    if tail >= 60:
        segs.append(Seg("steady", "filler", dur=tail, p=base, label="Endurance", block=block_i))
    word = "pickups" if style == "pickup" else "surges"
    how = f"{sets} sets of {k // sets}" if sets > 1 else f"{k}"
    summary = (f"endurance at {pct(base)}% FTP with {how} {word} of {sd}s at {pct(sp)}% FTP"
               f"{_cad_txt(cad)}, one every {fmt_dur(per)}")
    return Block(segs, "endurance_with_bursts", f"Endurance + {word.title()}", summary,
                 {zone_of(base), zone_of(sp)})


def _cad_txt(c: Optional[int]) -> str:
    return f" at {c} rpm" if c else ""


def tempo_surges(rng, budget: int, style: str, block_i: int = 0) -> Block:
    """Tempo riding with short surges. style "regular": a 10–30 s surge every 2.5–4.5 min
    through 1–3 tempo blocks; "kick": 3–5 tempo blocks of 5–20 min, each ending (or starting)
    with a 10–20 s kick. Leftover time lengthens the tempo riding, never the rests."""
    base = pick_power(rng, 0.78, 0.88)
    rest_d = rng.choice([120, 180, 180, 240, 300])
    rp = rest_power(rng)
    segs: List[Seg] = []
    if style == "regular":
        sd = rng.choice([10, 10, 20, 20, 30, 30])
        sp = pick_power(rng, 1.10, 1.50) if sd <= 10 else pick_power(rng, 1.05, 1.25)
        off = qdur(rng.uniform(max(150, 8 * sd), 270) - sd)
        per = sd + off
        cad = rng.choice([100, 100, 105, 110]) if rng.random() < 0.3 else None
        cands = []
        for nb in (1, 2, 3):
            avail = (budget - (nb - 1) * rest_d) / nb
            m = min(10, int((avail - 60) // per))
            lead = avail - m * per
            if m >= 3 and lead <= 360:
                cands.append((nb, m))
        if not cands:
            raise BuildFail("tempo surges: budget")
        nb, m = rng.choice(cands)
        avail = (budget - (nb - 1) * rest_d) / nb
        lead = _floor_grid(avail - m * per)
        for bi in range(nb):
            if bi:
                segs.append(Seg("steady", "rest", dur=rest_d, p=rp, block=block_i))
            segs.append(Seg("steady", "work", dur=lead, p=base, label="Tempo", note="surge-base", block=block_i,
                            rep_i=bi + 1, rep_n=nb))
            segs.append(Seg("intervals", "work", reps=m, on=sd, off=off, on_p=sp, off_p=base, cad=cad,
                            label="Surge", note="surge", block=block_i, rep_i=bi + 1, rep_n=nb))
        blen = (lead + m * per) / 60
        name = f"Tempo Surges {nb}x{blen:.0f}min" if nb > 1 else f"Tempo Surges {blen:.0f}min"
        summary = (f"{'' if nb == 1 else f'{nb} x '}{blen:.0f}min tempo at {pct(base)}% FTP with a {sd}s surge "
                   f"at {pct(sp)}%{_cad_txt(cad)} every {fmt_dur(per)}")
        return Block(segs, "surge_in_tempo", name, summary, {zone_of(base), zone_of(sp)})
    kd = rng.choice([10, 10, 15, 20])
    kp = pick_power(rng, 1.20, 1.50)
    cad = rng.choice([100, 110]) if rng.random() < 0.1 else None
    start = rng.random() < 0.3
    cands = []
    for nb in (3, 4, 5):
        L = (budget - (nb - 1) * rest_d) / nb - kd
        if 300 <= L <= 1200:
            cands.append(nb)
    if not cands:
        raise BuildFail("tempo kicks: budget")
    nb = rng.choice(cands)
    L = _floor_grid((budget - (nb - 1) * rest_d) / nb - kd)
    for bi in range(nb):
        if bi:
            segs.append(Seg("steady", "rest", dur=rest_d, p=rp, block=block_i))
        tempo = Seg("steady", "work", dur=L, p=base, label="Tempo", block=block_i, rep_i=bi + 1, rep_n=nb)
        kick = Seg("steady", "work", dur=kd, p=kp, cad=cad, label="Kick", block=block_i)
        segs += [kick, tempo] if start else [tempo, kick]
    where = "starting" if start else "finishing"
    name = f"Tempo {nb}x{L // 60}min + Kicks"
    summary = (f"{nb} x {fmt_dur(L)} tempo at {pct(base)}% FTP, each {where} with a {kd}s kick at "
               f"{pct(kp)}%{_cad_txt(cad)}")
    return Block(segs, "surge_in_tempo", name, summary, {zone_of(base), zone_of(kp)})


# --------------------------------------------------------------------------- attacks
# One hard effort joined to a steady hold without a rest, repeated in sets with easy riding between.
#   open: attack first, then hold (get away, then stay away)
#   late: hold first, then attack (a move at the end of a hard stretch)
ATTACK_LEN = {"open": [15, 20, 30, 30, 30, 45, 60, 60], "late": [20, 30, 30, 45, 60, 60]}
ATTACK_P = {  # form -> (longest attack in s, power lo, hi): the longer the attack, the lower its ceiling
    "open": [(20, 1.20, 1.50), (30, 1.10, 1.50), (45, 1.10, 1.40), (60, 1.10, 1.25)],
    "late": [(30, 1.05, 1.30), (45, 1.05, 1.25), (60, 1.05, 1.20)],
}
ATTACK_HOLD = {"open": [180, 240, 300, 360, 420, 480, 600, 720, 900], "late": [180, 240, 300, 360, 420, 480, 600]}
ATTACK_HOLD_P = {"open": (0.88, 1.00), "late": (0.80, 1.00)}
ATTACK_FTP_HOLD = (0.97, 360)     # holds at or above this power stay within this length (s)


def attack_hold(rng, budget: int, form: str, hold_p: Optional[tuple] = None, block_i: int = 0) -> Block:
    """2-6 sets of attack + hold ("open") or hold + attack ("late"). hold_p narrows the hold power."""
    ad = rng.choice(ATTACK_LEN[form])
    ap = pick_power(rng, *next((lo, hi) for lim, lo, hi in ATTACK_P[form] if ad <= lim))
    hp = pick_power(rng, *(hold_p or ATTACK_HOLD_P[form]))
    if ap - hp < 0.10:
        raise BuildFail("attacks: contrast")
    hold_max = ATTACK_FTP_HOLD[1] if hp >= ATTACK_FTP_HOLD[0] else 900
    t = rng.uniform(0.30, 0.65)                        # recovery as a share of the whole set
    cands = []
    for h in ATTACK_HOLD[form]:
        r = min(300, max(60, qdur((h + ad) * t)))
        for n in range(2, 7):
            total = n * (h + ad) + (n - 1) * r
            if h <= hold_max and total <= budget and n * h <= ON_CAP[zone_of(hp)]:
                cands.append((total, h, n, r))
    if not cands:
        raise BuildFail("attacks: budget")
    _, h, n, r = _pick_fill(rng, cands)
    rp = rest_power(rng)
    segs: List[Seg] = []
    for i in range(n):
        if i:
            segs.append(Seg("steady", "rest", dur=r, p=rp, block=block_i))
        attack = Seg("steady", "work", dur=ad, p=ap, label="Attack", block=block_i, rep_i=i + 1, rep_n=n,
                     note=f"attack-{form}")
        hold = Seg("steady", "work", dur=h, p=hp, label=label_for(zone_of(hp), hp), block=block_i,
                   rep_i=i + 1, rep_n=n, note=f"hold-{form}")
        segs += [attack, hold] if form == "open" else [hold, attack]
    if form == "open":
        name = f"Attacks {n}x({fmt_dur(ad)}+{fmt_dur(h)})"
        summary = (f"{n} x {fmt_dur(ad)} attack at {pct(ap)}% FTP straight into {fmt_dur(h)} at {pct(hp)}%, "
                   f"{fmt_dur(r)} recovery")
    else:
        name = f"Late Attacks {n}x({fmt_dur(h)}+{fmt_dur(ad)})"
        summary = (f"{n} x {fmt_dur(h)} at {pct(hp)}% FTP ending with a {fmt_dur(ad)} attack at {pct(ap)}%, "
                   f"{fmt_dur(r)} recovery")
    return Block(segs, "attack_hold", name, summary, {zone_of(ap), zone_of(hp)})


# --------------------------------------------------------------------------- mixed rounds
# A set of short hard repeats and a long hold make one round, done 2-4 times.
#   open: repeats first, hold after their last short recovery
#   late: hold first, a 1-2 min break, then the repeats
# No sprints: the recoveries between the repeats are too short for them.
ROUND_ON = {"open": [15, 20, 30, 30, 40, 40], "late": [20, 30, 30, 45, 60]}
ROUND_P = {"open": [(20, 1.50), (40, 1.30)], "late": [(30, 1.50), (60, 1.35)]}   # (longest repeat, power cap)
ROUND_HOLD = [240, 300, 360, 420, 480, 600, 720, 900]


def mixed_rounds(rng, budget: int, form: str, block_i: int = 0) -> Block:
    on = rng.choice(ROUND_ON[form])
    ap = pick_power(rng, 1.20, next(hi for lim, hi in ROUND_P[form] if on <= lim))
    if form == "open":
        off, gap = rng.choice([o for o in (15, 20, 30, 30) if o >= 0.5 * on]), 0
    else:
        off, gap = max(30, on), rng.choice([60, 90, 120])
    k = rng.randint(3, 5)
    hp = pick_power(rng, 0.85, 0.97)
    cands = []
    for h in ROUND_HOLD:
        w = k * (on + off) + gap + h
        r = min(360, max(180, qdur(w * 0.4)))
        for n in range(2, 5):
            total = n * w + (n - 1) * r
            if total <= budget and n * h <= ON_CAP[zone_of(hp)] and n * k * on <= ON_CAP[6]:
                cands.append((total, h, n, r))
    if not cands:
        raise BuildFail("rounds: budget")
    _, h, n, r = _pick_fill(rng, cands)
    rp = rest_power(rng)
    segs: List[Seg] = []
    for i in range(n):
        if i:
            segs.append(Seg("steady", "rest", dur=r, p=rp, block=block_i))
        reps = Seg("intervals", "work", reps=k, on=on, off=off, on_p=ap, off_p=0.50, label=label_for(zone_of(ap), ap),
                   block=block_i, rep_i=i + 1, rep_n=n, note=f"round-reps-{form}")
        hold = Seg("steady", "work", dur=h, p=hp, label=label_for(zone_of(hp), hp), block=block_i,
                   rep_i=i + 1, rep_n=n, note="round-hold")
        if form == "open":
            segs += [reps, hold]
        else:
            segs += [hold, Seg("steady", "rest", dur=gap, p=0.50, block=block_i, rep_i=i + 1, note="round-gap"), reps]
    a, b = f"{k}x{fmt_pair(on, off)}", fmt_dur(h)
    name = f"Rounds {n}x({a} + {b})" if form == "open" else f"Rounds {n}x({b} + {a})"
    a = f"{k} x {fmt_dur(on)} at {pct(ap)}%"
    b = f"{b} at {pct(hp)}%"
    summary = f"{n} rounds of {a if form == 'open' else b}, then {b if form == 'open' else a} FTP, {fmt_dur(r)} recovery"
    return Block(segs, "mixed_rounds", name, summary, {zone_of(ap), zone_of(hp)})


def freeride_seg(rng, max_dur: int) -> Seg:
    d = pick_dur(rng, 30, max(30, min(600, max_dur)))
    return Seg("freeride", "freeride", dur=d, label="Free ride",
               note=rng.choice(["ride by feel", "pick your own pace", "treat it like a climb",
                                "follow the terrain"]))
