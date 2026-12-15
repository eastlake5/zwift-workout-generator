"""zwg command line.

    python -m zwg generate --count 50 [--threshold 30 --vo2 20 ...] [--variation-ratio 0.4] [--seed 1] [--out DIR]
"""
from __future__ import annotations

import argparse
import math
import os
import random
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import Counter
from typing import Dict, List, Optional, Tuple

from . import coaching, localcfg, recipes, validate, xmlio, zws
from .blocks import BuildFail
from .model import TYPE_LABEL, Workout, zone_of

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = localcfg.OUT or "/tmp"   # zwg.local.json (git-ignored) or ZWG_OUT
DEFAULT_INDEX = os.path.join(PROJECT, "data", "corpus_hashes.txt")
MAX_RETRIES = 80
ARCH_LABEL = {"classic_repeats": "classic repeats", "long_steady_blocks": "long steady blocks",
              "over_under": "over-unders", "micro_intervals": "micro intervals", "pyramid": "pyramid",
              "ladder": "ladder", "power_ladder": "power ladder", "surge_in_tempo": "surges in tempo", "steady_aerobic": "steady aerobic", "aerobic_with_breaks": "endurance with easy breaks",
              "endurance_with_bursts": "endurance with bursts", "multi_zone_combo": "multi-zone combo",
              "cadence_changes": "cadence changes"}


# --------------------------------------------------------------------------- allocation
def parse_weights(s: Optional[str], allowed: List[str], default: Dict[str, float]) -> Dict[str, float]:
    if not s:
        return dict(default)
    out: Dict[str, float] = {}
    for part in s.split(","):
        k, _, val = part.partition("=")
        k = k.strip()
        if k not in allowed:
            raise SystemExit(f"unknown key '{k}' (allowed: {', '.join(allowed)})")
        try:
            out[k] = float(val)
        except ValueError:
            raise SystemExit(f"bad weight '{part}'")
        if out[k] < 0:
            raise SystemExit(f"negative weight '{part}'")
    if sum(out.values()) <= 0:
        raise SystemExit("weights must sum to > 0")
    return out


def largest_remainder(n: int, weights: Dict[str, float]) -> Dict[str, int]:
    tot = sum(weights.values())
    if n <= 0 or tot <= 0:
        return {k: 0 for k in weights}
    raw = {k: n * w / tot for k, w in weights.items()}
    out = {k: int(math.floor(v)) for k, v in raw.items()}
    rest = n - sum(out.values())
    for k in sorted(raw, key=lambda k: (-(raw[k] - out[k]), list(weights).index(k)))[:rest]:
        out[k] += 1
    return out


def resolve_pct(given: Dict[str, float], keys: List[str], default: Dict[str, float], what: str,
                flag=lambda k: f"--{k}") -> Dict[str, float]:
    """Percentage rule shared by the types and the axes: given keys keep their %, the
    others share what is left of 100 in proportion to `default`. A total above 100 is an
    error; when every key is given and the total is below 100, the values are scaled to 100."""
    for k, v in given.items():
        if not 0 <= v <= 100:
            raise SystemExit(f"error: {flag(k)} must be within 0..100 (got {v:g})")
    total = sum(given.values())
    if total > 100 + 1e-9:
        raise SystemExit(f"error: {what} percentages sum to {total:g} (> 100): "
                         + ", ".join(f"{k}={v:g}" for k, v in given.items()))
    rest = [k for k in keys if k not in given]
    if not rest and total <= 0:
        raise SystemExit(f"error: {what} percentages sum to 0")
    left = 100 - total
    base = sum(default[k] for k in rest)
    out = {k: given[k] if k in given else left * default[k] / base for k in keys}
    if not rest and total < 100:
        out = {k: v * 100 / total for k, v in out.items()}
    return out


def resolve_type_pct(spec: Dict[str, Optional[float]]) -> Dict[str, float]:
    """Per-type % of the whole batch (unspecified types share the rest by DEFAULT_TYPE_PCT)."""
    given = {t: v for t, v in spec.items() if v is not None}
    return resolve_pct(given, recipes.STANDARD_TYPES, recipes.DEFAULT_TYPE_PCT, "primary_type")


def resolve_axis_pct(spec: Optional[str]) -> Dict[str, float]:
    """--axis-weights as % of the variation slots, e.g. "surge=50,hi=20".
    Unlisted axes share the rest equally; 0 = axis not used; total > 100 is an error."""
    given: Dict[str, float] = {}
    for part in (spec or "").split(","):
        if not part.strip():
            continue
        k, _, val = part.partition("=")
        k = k.strip()
        if k not in recipes.AXES:
            raise SystemExit(f"unknown axis '{k}' (allowed: {', '.join(recipes.AXES)})")
        try:
            given[k] = float(val)
        except ValueError:
            raise SystemExit(f"bad axis percentage '{part}'")
    return resolve_pct(given, recipes.AXES, recipes.DEFAULT_AXIS_WEIGHT, "variation axis",
                       flag=lambda k: f"--axis-weights {k}")


PlanItem = Tuple[str, str, Optional[str]]   # (target primary_type, "standard"|"variation", axis)


def axis_compat(targets: Optional["recipes.Targets"] = None) -> Dict[str, set]:
    """axis -> primary_types it may be planned for (AXIS_TYPES, minus fixed-band axes whose
    duration band misses that type's duration target)."""
    return {a: {t for t in ts if targets is None or recipes.fixed_axis_fits(a, targets.duration_for(t))}
            for a, ts in recipes.AXIS_TYPES.items()}


def assign_axes(nv: Dict[str, int], aw: Dict[str, float], compat: Optional[Dict[str, set]] = None
                ) -> Dict[Tuple[str, str], int]:
    """Fill each type's variation slots (nv) with axes so that the batch-wide axis mix follows
    --axis-weights as closely as the axis->type compatibility allows.
    Greedy, one slot at a time: the axis furthest below its target goes first (ties: the one
    with the least room left), into the compatible type that other axes need least."""
    compat = compat or recipes.AXIS_TYPES
    axes = [a for a in recipes.AXES if aw.get(a, 0) > 0 and compat[a]]
    total = sum(nv.values())
    target = largest_remainder(total, {a: aw[a] for a in axes}) if axes else {}
    got = {a: 0 for a in axes}
    cap = dict(nv)
    out: Dict[Tuple[str, str], int] = {}
    # per-type ceiling on an axis's slots (AXIS_TYPE_CAP), so a type with few usable axes
    # cannot soak up an axis meant mainly for other types
    lim = {(a, t): math.ceil(f * target[a]) for a in axes for t, f in recipes.AXIS_TYPE_CAP.get(a, {}).items()}
    # The ceiling is soft: slots no other type can take are dealt again without
    # it, so a batch limited to e.g. endurance + surge still gets its variation share.
    capped = True
    for _ in range(total):
        open_t = {a: [t for t in compat[a] if cap.get(t, 0) > 0
                      and (not capped or out.get((a, t), 0) < lim.get((a, t), total))] for a in axes}
        cand = [a for a in axes if open_t[a]]
        if not cand and capped and lim:
            capped = False
            open_t = {a: [t for t in compat[a] if cap.get(t, 0) > 0] for a in axes}
            cand = [a for a in axes if open_t[a]]
        if not cand:
            break
        room = {a: sum(cap[t] for t in open_t[a]) for a in cand}
        a = max(cand, key=lambda a: (target[a] - got[a], -room[a], -recipes.AXES.index(a)))

        def pressure(t):
            return sum(max(0, target[b] - got[b]) / len(open_t[b]) for b in cand if b != a and t in open_t[b])
        t = max(open_t[a], key=lambda t: (cap[t] - pressure(t), -recipes.STANDARD_TYPES.index(t)))
        out[(a, t)] = out.get((a, t), 0) + 1
        got[a] += 1
        cap[t] -= 1
    return out


def make_plan(count: int, vratio: float, type_pct: Dict[str, float], aw: Dict[str, float], seed,
              targets: Optional["recipes.Targets"] = None, notes: Optional[list] = None) -> List[PlanItem]:
    """Types first (whole batch, by ZWS primary_type), then variation slots spread over the
    types that have a usable axis, then axes assigned to slots batch-wide (assign_axes).
    With a duration target, fixed-band axes (short/long) far from it are left out.
    `notes` (if given) receives plan_notes(): where the plan falls short of the request."""
    nt = largest_remainder(count, type_pct)
    compat = axis_compat(targets)
    aw = {a: w for a, w in aw.items() if compat[a]}
    axes_for = {t: [a for a in recipes.AXES if aw.get(a, 0) > 0 and t in compat[a]]
                for t in recipes.STANDARD_TYPES}
    elig = {t: n for t, n in nt.items() if n > 0 and axes_for[t]}
    want_v = largest_remainder(count, {"standard": 1 - vratio, "variation": vratio})["variation"]
    nv = largest_remainder(min(want_v, sum(elig.values())), elig) if elig else {}
    pairs = assign_axes(nv, aw, compat)
    if notes is not None:
        notes += plan_notes(want_v, nt, aw, compat, pairs)
    plan: List[PlanItem] = []
    for t in recipes.STANDARD_TYPES:
        v = sum(n for (a, tt), n in pairs.items() if tt == t)
        plan += [(t, "standard", None)] * (nt.get(t, 0) - v)
        for a in recipes.AXES:
            plan += [(t, "variation", a)] * pairs.get((a, t), 0)
    random.Random(f"{seed}:plan").shuffle(plan)
    return plan


def plan_notes(want_v: int, nt: Dict[str, int], aw: Dict[str, float], compat: Dict[str, set],
               pairs: Dict[Tuple[str, str], int]) -> List[dict]:
    """Where the plan cannot follow the request (shown in the web UI and the CLI report):
    - variation: fewer variation slots than the variation ratio asks for (types with no usable axis)
    - axis: axes with a share >0 that no planned type can take at all (only those that would
      otherwise have had a slot)
    - short: an axis that fits a planned type but got under 75% of its requested share
      by at least 2 slots (its types have too few variation slots, or AXIS_TYPE_CAP held it while other axes
      could use the slots: `cap` lists those ceilings)."""
    out: List[dict] = []
    got_v = sum(pairs.values())
    if got_v < want_v:
        no_axis = sorted((t for t, n in nt.items() if n > 0 and not any(t in compat[a] for a in aw if aw[a] > 0)),
                         key=recipes.STANDARD_TYPES.index)
        out.append({"kind": "variation", "got": got_v, "want": want_v, "types": no_axis})
    planned = {t for t, n in nt.items() if n > 0}
    axes = [a for a in recipes.AXES if aw.get(a, 0) > 0 and compat[a]]
    tw = sum(aw[a] for a in axes)
    unused = [a for a in axes if not compat[a] & planned and want_v * aw[a] / tw >= 0.5]
    if unused:
        out.append({"kind": "axis", "axes": unused})
    for a in axes:
        ts = [t for t in recipes.STANDARD_TYPES if t in compat[a] & planned]
        share = got_v * aw[a] / tw
        got = sum(n for (b, _), n in pairs.items() if b == a)
        if ts and share - got >= 2 and got < 0.75 * share:
            caps = [(t, round(100 * f)) for t, f in recipes.AXIS_TYPE_CAP.get(a, {}).items() if t in planned]
            out.append({"kind": "short", "axis": a, "pct": round(100 * aw[a] / tw, 1), "got": got,
                        "want": round(share), "types": ts, "cap": caps})
    return out


# --------------------------------------------------------------------------- dedup helpers
def load_index(path: str) -> set:
    if not os.path.exists(path):
        return set()
    with open(path) as f:
        return {l.strip() for l in f if l.strip()}


def signature(doc) -> tuple:
    """Structural shape: total length (5-min bucket), base power of the
    easy riding (2% bucket) and (zone, ~30s length bucket) of every effort step."""
    total = sum(s.duration_sec for s in doc.steps)
    easy = [((s.power_low + (s.power_high or s.power_low)) / 2, s.duration_sec) for s in doc.steps
            if s.kind not in ("warmup", "cooldown") and s.power_low is not None and s.power_low < 0.76]
    base = round(sum(p * d for p, d in easy) / sum(d for _, d in easy) / 0.02) if easy else 0
    sig = [int(total // 300), base]
    main = [s for s in doc.steps if s.kind not in ("warmup", "cooldown") and s.power_low is not None]
    pw = lambda s: (s.power_low + (s.power_high or s.power_low)) / 2
    for s in main:
        p = pw(s)
        if p >= 0.76:
            sig.append((zone_of(p), int(round(s.duration_sec / 30.0))))
    # aerobic rides (efforts <15% of the main set): the easy riding *is* the structure, so its
    # Z1 breaks and Z2 block lengths count too (otherwise every endurance ride of
    # one length/power looked identical and endurance-heavy batches ran out of signatures)
    main_t = sum(s.duration_sec for s in main) or 1
    if sum(s.duration_sec for s in main if pw(s) >= 0.76) < 0.15 * main_t:
        for s in main:
            p = pw(s)
            if p < 0.60:
                sig.append(("z1", int(round(s.duration_sec / 60.0))))
            elif p < 0.76:
                sig.append(("z2", int(round(s.duration_sec / 300.0))))
    return tuple(sig)


def scan_out_dir(out: str):
    hashes, names = set(), set()
    if not os.path.isdir(out):
        return hashes, names
    for f in sorted(os.listdir(out)):
        if not f.endswith(".zwo"):
            continue
        try:
            doc, m = zws.analyze_file(os.path.join(out, f))
        except Exception:
            continue
        hashes.add(m.content_hash)
        if doc.name:
            names.add(doc.name)
    return hashes, names


# --------------------------------------------------------------------------- description
def describe(w: Workout, m) -> str:
    style = ARCH_LABEL.get(w.archetype, w.archetype)
    var = f" Variation: {recipes.AXIS_LABEL[w.axis]}." if w.axis else ""
    var += f" Primer: {w.primer} after the warmup." if w.primer else ""
    return (f"{w.summary[:1].upper()}{w.summary[1:]}. Focus: {TYPE_LABEL.get(m.primary_type, m.primary_type)}. "
            f"Style: {style}.{var} {m.duration_sec // 60} min, TSS {m.tss:.0f}, IF {m.if_frac:.2f}. "
            f"Generated by ZWG v2.")


def unique_name(name: str, taken: set) -> str:
    if name not in taken:
        return name
    for i in range(2, 1000):
        cand = f"{name[:36]} #{i}"
        if cand not in taken:
            return cand
    return name


# --------------------------------------------------------------------------- generate
def validate_args(args) -> Tuple[int, Dict[str, float], Dict[str, float]]:
    """Checks shared by the CLI and the web UI. Raises SystemExit with a message."""
    if not 0.0 <= args.variation_ratio <= 1.0:
        raise SystemExit("--variation-ratio must be within 0..1")
    if args.count <= 0:
        raise SystemExit("--count must be > 0")
    if not args.tag.strip():
        raise SystemExit("--tag must not be empty")
    targets = recipes.Targets(getattr(args, "duration", None), getattr(args, "tss", None),
                              getattr(args, "if_target", None))
    if targets.duration_min is not None and not 15 <= targets.duration_min <= 180:
        raise SystemExit("--duration must be within 15..180 (min)")
    if targets.tss is not None and not 5 <= targets.tss <= 400:
        raise SystemExit("--tss must be within 5..400")
    if targets.if_ is not None and not 0.40 <= targets.if_ <= 1.30:
        raise SystemExit("--if must be within 0.40..1.30")
    args.targets = targets
    seed = args.seed if args.seed is not None else int(time.time())
    type_pct = resolve_type_pct({t: getattr(args, t) for t in recipes.STANDARD_TYPES})
    aw = resolve_axis_pct(args.axis_weights)
    if args.variation_ratio > 0 and sum(aw.values()) <= 0:
        raise SystemExit("error: every variation axis is at 0% (set --variation-ratio 0, or give an axis a share)")
    ww = getattr(args, "warmup_weights", None)
    args.warmup_w = parse_weights(ww, recipes.WARMUP_KEYS, {}) if ww else None
    pm = getattr(args, "primer", None) or "auto"
    if pm not in recipes.PRIMER_MODES:
        raise SystemExit(f"--primer must be one of {', '.join(recipes.PRIMER_MODES)}")
    args.primer = pm
    return seed, type_pct, aw


CANDIDATES_PER_SLOT = 6   # valid candidates per slot when a TSS/IF target picks among them


def _candidate(rng, args, target, track, axis, known, sigs, rejects):
    """One build + ZWS round-trip + constraint and dedup checks; None when rejected."""
    try:
        w = recipes.build_standard(rng, target) if track == "standard" \
            else recipes.build_variation(rng, axis, target)
    except BuildFail as e:
        rejects["build:" + str(e).split(":")[0]] += 1
        return None
    w.accept_types = {target}     # the ZWS primary_type must match the planned type
    recipes.apply_primer_rule(w, target)
    if not args.no_textevents:
        coaching.add_coaching(rng, w)
    doc, m = zws.analyze_xml(xmlio.render(w, tag=args.tag), args._tmp)
    bad = validate.intent_violations(w, doc, m) + validate.hard_violations(w, doc, m)
    if bad:
        for b in set(x.split("=")[0] for x in bad):
            rejects[b] += 1
        return None
    if m.content_hash in known:
        rejects["dup:content_hash"] += 1
        return None
    sg = signature(doc)
    if sg in sigs:
        rejects["dup:signature"] += 1
        return None
    return (w, doc, m, sg)


def run_batch(args, known: set, taken_names: set, on_result=None, deadline: Optional[float] = None):
    """Plan + build + validate + dedup. Nothing is written here: each accepted workout is
    returned (and passed to on_result) as a dict holding the final XML and the ZWS doc/metrics.
    `known` (content hashes) and `taken_names` are updated in place.
    deadline (time.monotonic() value, web demo mode): stop building once it has passed; the
    slots not reached are left out of the results and counted in rejects["deadline:skipped"]."""
    seed, type_pct, aw = validate_args(args)
    recipes.set_frame_options(args.warmup_w, args.primer)
    tg: recipes.Targets = args.targets
    args.plan_notes = []
    plan = make_plan(args.count, args.variation_ratio, type_pct, aw, seed, tg if tg.any() else None,
                     args.plan_notes)
    k_cands = CANDIDATES_PER_SLOT if (tg.tss is not None or tg.if_ is not None) else 1
    sigs = set()
    rejects: Counter = Counter()
    results, failures = [], []
    with tempfile.TemporaryDirectory(prefix="zwg-") as tmp:
        args._tmp = tmp
        for i, (target, track, axis) in enumerate(plan):
            if deadline is not None and time.monotonic() >= deadline:
                rejects["deadline:skipped"] += len(plan) - i
                break
            rng = random.Random(f"{seed}:{i}")
            cands = []
            dur_t = tg.duration_for(target)
            # phase 0: duration steered toward the target; phase 1 (only if phase 0 found nothing):
            # the recipe's own duration range, so a hard-to-reach target never costs a workout
            for phase in ((0, 1) if dur_t is not None else (0,)):
                recipes.set_duration_target(dur_t if phase == 0 else None)
                try:
                    for _ in range(MAX_RETRIES):
                        if deadline is not None and time.monotonic() >= deadline:
                            break
                        c = _candidate(rng, args, target, track, axis, known, sigs, rejects)
                        if c is not None:
                            cands.append(c)
                            if len(cands) >= k_cands:
                                break
                finally:
                    recipes.set_duration_target(None)
                if cands:
                    if phase == 1:
                        rejects["fallback:recipe-duration"] += 1
                    break
            if not cands:
                if deadline is not None and time.monotonic() >= deadline:
                    rejects["deadline:skipped"] += len(plan) - i
                    break
                failures.append((target, track, axis))
                continue
            ok = cands[0] if len(cands) == 1 else \
                rng.choices(cands, weights=[tg.weight(c[2].tss, c[2].if_frac) + 1e-12 for c in cands])[0]
            w, doc, m, sg = ok
            known.add(m.content_hash)
            sigs.add(sg)
            w.name = unique_name(w.name, taken_names)
            taken_names.add(w.name)
            w.description = describe(w, m)
            r = dict(target=target, track=track, axis=axis, workout=w, doc=doc, metrics=m,
                     xml=xmlio.render(w, w.description, tag=args.tag),
                     file=f"zwg_{m.primary_type}_{w.archetype}_{m.content_hash[:10]}.zwo",
                     name=w.name, type=m.primary_type, structure=m.structure_type, arch=w.archetype,
                     dur=m.duration_sec, IF=m.if_frac, TSS=m.tss,
                     events=sum(len(s.events) for s in w.segs), subs=m.sub_types,
                     coach=coaching.stats(w))
            results.append(r)
            if on_result:
                on_result(i, len(plan), r)
    return seed, plan, results, failures, rejects


def generate(args) -> int:
    validate_args(args)
    corpus = load_index(args.corpus_index)
    if not corpus:
        print(f"warning: corpus index {args.corpus_index} missing/empty: no check against the official workouts",
              file=sys.stderr)
    out_hashes, taken_names = scan_out_dir(args.out)
    known = corpus | out_hashes
    if not args.dry_run:
        try:
            os.makedirs(args.out, exist_ok=True)
        except OSError as e:
            raise SystemExit(f"cannot create output directory {args.out}: {e}")
        if not os.access(args.out, os.W_OK):
            raise SystemExit(f"output directory {args.out} is not writable by this user "
                             f"(check owner/permissions, or pass --out)")

    def write(i, n, r):
        if not args.dry_run:
            path = os.path.join(args.out, r["file"])
            tmpf = path + ".tmp"
            with open(tmpf, "w", encoding="utf-8") as f:
                f.write(r["xml"])
            os.replace(tmpf, path)
        if args.verbose:
            print(f"  [{i + 1}/{n}] {r['file']}  {r['name']}  {r['dur'] // 60}min "
                  f"IF {r['IF']:.2f} TSS {r['TSS']:.0f} {r['type']}/{r['structure']}")

    t0 = time.time()
    seed, plan, results, failures, rejects = run_batch(args, known, taken_names, write)
    report(args, seed, plan, results, failures, rejects)
    print(f"-- elapsed: {time.time() - t0:.1f} s")
    return 0 if not failures else 1


def _q(xs, ps=(0.05, 0.25, 0.5, 0.75, 0.95)):
    xs = sorted(xs)
    if not xs:
        return "-"
    return " / ".join(f"{xs[min(len(xs) - 1, int(p * len(xs)))]:.3g}" for p in ps)


def report(args, seed, plan, results, failures, rejects):
    print(f"\n== ZWG v2: seed={seed} out={'(dry-run)' if args.dry_run else args.out}")
    print(f"generated {len(results)} / requested {len(plan)}  (failed {len(failures)})")
    for nt in getattr(args, "plan_notes", []):
        if nt["kind"] == "variation":
            print(f"!! variation ratio not reached: {nt['got']}/{nt['want']} slots "
                  f"(no selected axis fits: {', '.join(nt['types'])})")
        elif nt["kind"] == "axis":
            print(f"!! axes unused (no planned type fits them): {', '.join(nt['axes'])}")
        else:
            why = f"; per-type cap {', '.join(f'{t} {p}%' for t, p in nt['cap'])}" if nt["cap"] else ""
            print(f"!! axis {nt['axis']} {nt['pct']:g}%: {nt['got']} of ~{nt['want']} slots "
                  f"(fits only {', '.join(nt['types'])}{why})")
    n = max(1, len(plan))
    print("\n-- primary_type (planned -> generated)   standard + variation axes")
    for t in recipes.STANDARD_TYPES:
        pl = [p for p in plan if p[0] == t]
        got = [r for r in results if r["type"] == t]
        if not pl and not got:
            continue
        axes = Counter(r["axis"] for r in got if r["track"] == "variation")
        ax = " ".join(f"{a}:{axes[a]}" for a in recipes.AXES if axes[a])
        print(f"  {t:<10} {len(pl):>4} ({100 * len(pl) / n:4.1f}%) -> {len(got):>4}   "
              f"std {sum(1 for r in got if r['track'] == 'standard'):>3}  var {sum(axes.values()):>3}  {ax}")
    nvar = sum(1 for r in results if r["track"] == "variation")
    print(f"  variation share: {nvar}/{len(results)}")
    pa = Counter(p[2] for p in plan if p[1] == "variation")
    ga = Counter(r["axis"] for r in results if r["track"] == "variation")
    print("-- variation axes (planned -> generated):",
          "  ".join(f"{a}:{pa[a]}->{ga[a]}" for a in recipes.AXES if pa[a] or ga[a]))
    print("-- ZWS structure   :", dict(Counter(r["structure"] for r in results).most_common()))
    print("-- archetype       :", dict(Counter(r["arch"] for r in results).most_common()))
    subs = Counter(s for r in results for s in r["subs"])
    print("-- sub_types       :", dict(subs.most_common()))
    durs = [r["dur"] / 60 for r in results]
    bins = [(0, 30), (30, 45), (45, 60), (60, 75), (75, 90), (90, 120), (120, 999)]
    print("-- duration (min)  :", "  ".join(f"{a}-{b if b < 999 else ''}:{sum(1 for d in durs if a < d <= b)}"
                                           for a, b in bins))
    pr = []
    for t in recipes.STANDARD_TYPES:
        rs = [r for r in results if r["type"] == t]
        if rs:
            k = sum(1 for r in rs if r["workout"].primer)
            pr.append(f"{t} {k}/{len(rs)} ({100 * k / len(rs):.0f}%)")
    print(f"-- primer ({getattr(args, 'primer', 'auto')})  :", "  ".join(pr))
    wu = [sum(s.total for s in r["workout"].segs if s.kind == "warmup") / 60 for r in results]
    print(f"-- warmup min p5/25/50/75/95: {_q(wu)}"
          + (f"   weights {getattr(args, 'warmup_w')}" if getattr(args, "warmup_w", None) else ""))
    tg = getattr(args, "targets", None)
    if tg is not None and tg.any():
        med = lambda xs: sorted(xs)[len(xs) // 2] if xs else float("nan")
        print("\n-- targets (median)  :", "  ".join(
            f"{k} {v:g}" for k, v in (("duration", tg.duration_min), ("TSS", tg.tss), ("IF", tg.if_)) if v is not None))
        print(f"   achieved median   : duration {med([r['dur'] / 60 for r in results]):.0f}  "
              f"TSS {med([r['TSS'] for r in results]):.0f}  IF {med([r['IF'] for r in results]):.2f}")
        for t in recipes.STANDARD_TYPES:
            rs = [r for r in results if r["type"] == t]
            if rs:
                print(f"     {t:<10} n={len(rs):<4} duration {med([r['dur'] / 60 for r in rs]):>4.0f}  "
                      f"TSS {med([r['TSS'] for r in rs]):>4.0f}  IF {med([r['IF'] for r in rs]):.2f}")
        dropped = sorted({a for a in recipes.FIXED_DUR for t in recipes.AXIS_TYPES[a]
                          if not recipes.fixed_axis_fits(a, tg.duration_for(t))})
        if dropped:
            print("   fixed-band axes left out for some/all types:", ", ".join(dropped))
    print("-- IF  p5/25/50/75/95:", _q([r["IF"] for r in results]))
    print("-- TSS p5/25/50/75/95:", _q([r["TSS"] for r in results]))
    print("-- textevents/h  p50 :", _q([r["events"] / (r["dur"] / 3600) for r in results], (0.5,)))
    _coach_report(results)
    print("\n-- rejected candidates (round-trip / constraints):", sum(rejects.values()))
    for k, n in rejects.most_common():
        print(f"  {k:<24} {n}")
    if failures:
        print("\n-- gave up after", MAX_RETRIES, "attempts:",
              dict(Counter(f"{t}:{a or 'standard'}" for t, _, a in failures)))


def _coach_report(results) -> None:
    """Coaching-text quality (generic share, repeats, numbers, steady density)."""
    cs = [r["coach"] for r in results if r["coach"]["total"]]
    if not cs:
        return
    tot = sum(c["total"] for c in cs)
    print(f"-- coaching: generic {sum(c['generic'] for c in cs) / tot:.0%} of {tot}  "
          f"(by type: " + "  ".join(
              f"{t} {sum(r['coach']['generic'] for r in rs) / max(1, sum(r['coach']['total'] for r in rs)):.0%}"
              for t in recipes.STANDARD_TYPES
              for rs in [[r for r in results if r["type"] == t]] if rs) + ")")
    same = sorted(c["max_same"] for c in cs)
    print(f"   same message per workout: p50 {same[len(same) // 2]}  max {same[-1]}   "
          f"with a number: {sum(c['digits'] for c in cs) / tot:.0%}")
    dens = sorted(10 * c["steady_mid"] / c["steady_min"] for c in cs if c["steady_min"] >= 5)
    if dens:
        print("   steady >=5 min, messages / 10 min p25/50/75:",
              " / ".join(f"{dens[int(q * (len(dens) - 1))]:.1f}" for q in (0.25, 0.5, 0.75)))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="zwg", description="Zwift workout generator v2")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="generate workouts")
    g.add_argument("--count", type=int, required=True, help="number of workouts")
    g.add_argument("--variation-ratio", type=float, default=0.4, help="share of variation workouts (0..1)")
    for t in recipes.STANDARD_TYPES:
        g.add_argument(f"--{t}", type=float, metavar="PCT",
                       help=f"%% of {t} workouts (default {recipes.DEFAULT_TYPE_PCT[t]}; "
                            "unspecified types share the rest; total > 100 is an error)")
    g.add_argument("--duration", type=float, metavar="MIN",
                   help="target duration in minutes (a median, not a limit; 15..180)")
    g.add_argument("--tss", type=float, metavar="TSS", help="target TSS (a median, not a limit)")
    g.add_argument("--if", dest="if_target", type=float, metavar="IF",
                   help="target IF, e.g. 0.80 (a median, not a limit)")
    g.add_argument("--axis-weights", metavar="PCT",
                   help="variation axis mix in %% of the variation slots, e.g. surge=50,hi=20 (default 9.1 each; "
                        "unlisted axes share the rest equally; 0 = not used; total > 100 is an error); "
                        "met as closely as the axis->type compatibility allows")
    g.add_argument("--warmup-weights", metavar="W",
                   help="Warmup length level weights, e.g. short=1,middle=2,long=1 (levels scale with the "
                        "workout length; unlisted levels get 0; default: the usual length ranges; recovery unaffected)")
    g.add_argument("--primer", choices=recipes.PRIMER_MODES, default="auto",
                   help="primer/opener after the warmup: auto (odds by type), on (every tempo..mixed workout; "
                        "tempo only with a >=90%% FTP effort), off (default auto; never on recovery/endurance)")
    g.add_argument("--seed", type=int, help="random seed (default: current time, printed)")
    g.add_argument("--out", default=DEFAULT_OUT, help=f"output directory (default {DEFAULT_OUT})")
    g.add_argument("--tag", default=xmlio.TAG,
                   help=f"embedded <tag> that marks the files in ZWS (default {xmlio.TAG})")
    g.add_argument("--no-textevents", action="store_true", help="omit coaching text events")
    g.add_argument("--corpus-index", default=DEFAULT_INDEX, help="content-hash index of the official workouts")
    g.add_argument("--dry-run", action="store_true", help="validate and report without writing files")
    g.add_argument("-v", "--verbose", action="store_true")
    sv = sub.add_parser("serve", help="web UI (prototype): generate, preview, pick and download")
    sv.add_argument("--host", default="0.0.0.0", help="bind address (default 0.0.0.0 = LAN)")
    sv.add_argument("--port", type=int, default=8100)
    a = ap.parse_args(argv)
    if a.cmd == "serve":
        from . import web
        return web.serve(a)
    return generate(a)


if __name__ == "__main__":
    sys.exit(main())
