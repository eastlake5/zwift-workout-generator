"""ZWG web UI (prototype) — generate candidates in the browser, pick, download.

    .venv/bin/python -m zwg serve [--host 0.0.0.0] [--port 8100]

Nothing is written to disk: candidates live in memory (the last MAX_BATCHES batches)
until they are downloaded as .zwo (one) or .zip (several). The look follows ZWS: its
style sheet, favicon and fonts are bundled in zwg/webui/zws (copies of ZWS's web/static), so
the UI needs no ZWS checkout (the generator runs on the vendored parser/metrics, zwg/zws_vendor).

Demo mode (ZWG_DEMO_MODE=1, read once at startup; for a public demo)
caps the cost of each request and the request rate: at most DEMO_MAX_COUNT workouts and
DEMO_DEADLINE_SEC of building per request (the rest is skipped, with a note), a busy reply
(429) instead of an open-ended queue, per-IP and per-day request limits, no dedup against
the server's output folder, and no /docs. Request-size and field limits apply in every mode.
"""
from __future__ import annotations

import argparse
import io
import os
import threading
import time
import uuid
import zipfile
from collections import Counter, OrderedDict, deque
from typing import Annotated, Deque, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import cli, recipes, xmlio, zws

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "webui")
ZWS_STATIC = os.path.join(STATIC, "zws")     # bundled ZWS look
DEMO = os.environ.get("ZWG_DEMO_MODE") == "1"
MAX_COUNT = 500
DEMO_MAX_COUNT = 30
DEMO_DEADLINE_SEC = 20.0          # building time per request; the slots not reached are skipped
DEMO_BUSY_WAIT_SEC = 5.0          # wait this long for the running generation, then 429
DEMO_IP_LIMIT = (10, 600)         # generate requests per client IP per window (s)
DEMO_DAILY_LIMIT = 500            # generate requests per day (UTC), all clients together
MAX_BATCHES = 50 if DEMO else 10  # kept for download; demo batches are small, but users are many
MAX_BODY = 64 * 1024              # request body bytes (any mode)
MAX_TAG = 40
SEED_MAX = 2 ** 31 - 1


class BodyLimit:
    """ASGI middleware: 413 once a request body passes MAX_BODY bytes (Content-Length or not)."""

    def __init__(self, app, limit: int = MAX_BODY):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        cl = dict(scope.get("headers") or []).get(b"content-length")
        if cl is not None and (not cl.isdigit() or int(cl) > self.limit):
            return await _send_413(send)
        seen = 0

        async def limited():
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > self.limit:
                    raise _TooLarge()
            return msg

        try:
            await self.app(scope, limited, send)
        except _TooLarge:
            await _send_413(send)


class _TooLarge(Exception):
    pass


async def _send_413(send):
    await send({"type": "http.response.start", "status": 413,
                "headers": [(b"content-type", b"application/json")]})
    await send({"type": "http.response.body", "body": b'{"detail":"request body too large"}'})


class RateLimit:
    """Per-key sliding window plus one daily total (demo mode; one instance, so memory is enough)."""

    def __init__(self, per_key: int, window: float, daily: int):
        self.per_key, self.window, self.daily = per_key, window, daily
        self.hits: Dict[str, Deque[float]] = {}
        self.day, self.day_count = "", 0
        self.lock = threading.Lock()

    def check(self, key: str, now: Optional[float] = None) -> Optional[str]:
        """Count one request; returns None if allowed, else the reason ("ip" or "daily")."""
        now = time.time() if now is None else now
        with self.lock:
            day = time.strftime("%Y-%m-%d", time.gmtime(now))
            if day != self.day:
                self.day, self.day_count = day, 0
            if self.day_count >= self.daily:
                return "daily"
            q = self.hits.setdefault(key, deque())
            while q and q[0] <= now - self.window:
                q.popleft()
            if len(q) >= self.per_key:
                return "ip"
            q.append(now)
            self.day_count += 1
            if len(self.hits) > 10000:      # drop idle keys
                for k in [k for k, v in self.hits.items() if not v or v[-1] <= now - self.window]:
                    del self.hits[k]
            return None


def client_ip(request: Request) -> str:
    """Cloud Run appends the real client address to X-Forwarded-For, so the last entry is the one
    a client cannot forge (earlier entries are whatever the client sent)."""
    xff = request.headers.get("x-forwarded-for", "")
    parts = [p.strip() for p in xff.split(",") if p.strip()]
    if parts:
        return parts[-1]
    return request.client.host if request.client else "?"


_rate = RateLimit(DEMO_IP_LIMIT[0], DEMO_IP_LIMIT[1], DEMO_DAILY_LIMIT)

app = FastAPI(title="ZWG web UI", docs_url=None if DEMO else "/docs",
              redoc_url=None if DEMO else "/redoc", openapi_url=None if DEMO else "/openapi.json")
app.add_middleware(BodyLimit)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
app.mount("/zws", StaticFiles(directory=ZWS_STATIC), name="zws")

_batches: "OrderedDict[str, dict]" = OrderedDict()
_lock = threading.Lock()           # one generation at a time (CPU bound, shared dedup state)


class GenerateReq(BaseModel):
    count: int = Field(20, ge=1, le=MAX_COUNT)
    variation_ratio: float = Field(0.4, ge=0, le=1)
    type_pct: Dict[str, Optional[float]] = {}
    axis_pct: Dict[str, Optional[float]] = {}   # % of the variation slots; unspecified axes share the rest
    warmup_weights: Dict[str, Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]] = {}
    primer: str = "auto"                      # auto / on / off
    seed: Optional[int] = Field(None, ge=0, le=SEED_MAX)
    duration_min: Optional[float] = None     # soft targets (medians)
    tss: Optional[float] = None
    if_target: Optional[float] = None
    tag: str = Field(xmlio.TAG, max_length=MAX_TAG)
    textevents: bool = True
    dedup_test_dir: bool = False             # UI control hidden; off by default


class DownloadReq(BaseModel):
    batch_id: str = Field(max_length=32)
    ids: List[int] = Field(max_length=MAX_COUNT)


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC, "index.html"))


@app.get("/api/options")
def options():
    return {
        "types": [{"key": t, "default_pct": recipes.DEFAULT_TYPE_PCT[t]} for t in recipes.STANDARD_TYPES],
        "axes": [{"key": a, "label": recipes.AXIS_LABEL[a],
                  "default_pct": round(100 * recipes.DEFAULT_AXIS_WEIGHT[a] / sum(recipes.DEFAULT_AXIS_WEIGHT.values()), 1),
                  "types": [t for t in recipes.STANDARD_TYPES if t in recipes.AXIS_TYPES[a]]}
                 for a in recipes.AXES],
        "warmup_levels": recipes.WARMUP_KEYS,
        "primer_modes": recipes.PRIMER_MODES,
        "defaults": {"count": 20, "variation_ratio": 0.4, "tag": xmlio.TAG, "textevents": True, "primer": "auto",
                     "dedup_test_dir": False, "max_count": DEMO_MAX_COUNT if DEMO else MAX_COUNT},
        "test_dir": "" if DEMO else cli.DEFAULT_OUT,
        "demo": {"max_count": DEMO_MAX_COUNT, "deadline_sec": DEMO_DEADLINE_SEC} if DEMO else None,
        "zone_bounds": zws.DEFAULT_ZONE_BOUNDS,     # ZWS display defaults (copied in zwg/zws.py)
        "zone_colors": zws.DEFAULT_ZONE_COLORS,
    }


def _steps(doc) -> list:
    return [{"kind": s.kind, "duration_sec": s.duration_sec, "power_low": s.power_low,
             "power_high": s.power_high, "cadence_low": s.cadence_low, "cadence_high": s.cadence_high}
            for s in doc.steps]


@app.post("/api/generate")
def generate(req: GenerateReq, request: Request):
    if not req.tag.strip():
        raise HTTPException(400, "tag must not be empty")
    if DEMO:
        if req.count > DEMO_MAX_COUNT:
            raise HTTPException(400, f"count must be within 1..{DEMO_MAX_COUNT} in this demo")
        req.dedup_test_dir = False
    unknown = set(req.type_pct) - set(recipes.STANDARD_TYPES) | set(req.axis_pct) - set(recipes.AXES) \
        | set(req.warmup_weights) - set(recipes.WARMUP_KEYS)
    if unknown:
        raise HTTPException(400, f"unknown keys: {', '.join(sorted(unknown))}")
    aw_str = ",".join(f"{a}={v:g}" for a, v in req.axis_pct.items() if v is not None) or None
    ww = {k: v for k, v in req.warmup_weights.items() if v and v > 0}
    ww_str = ",".join(f"{k}={v:g}" for k, v in ww.items()) or None
    args = argparse.Namespace(count=req.count, variation_ratio=req.variation_ratio, axis_weights=aw_str,
                              seed=req.seed, tag=req.tag.strip(), no_textevents=not req.textevents,
                              duration=req.duration_min, tss=req.tss, if_target=req.if_target,
                              warmup_weights=ww_str, primer=req.primer,
                              **{t: req.type_pct.get(t) for t in recipes.STANDARD_TYPES})
    if DEMO:
        why = _rate.check(client_ip(request))
        if why == "ip":
            raise HTTPException(429, f"too many requests: at most {DEMO_IP_LIMIT[0]} generations per "
                                     f"{DEMO_IP_LIMIT[1] // 60} minutes — please wait a little")
        if why == "daily":
            raise HTTPException(503, "the demo's daily generation limit is reached — please try again tomorrow")
        if not _lock.acquire(timeout=DEMO_BUSY_WAIT_SEC):
            raise HTTPException(429, "the demo is busy with another request — please try again in a moment")
    else:
        _lock.acquire()
    try:
        t0 = time.time()
        deadline = time.monotonic() + DEMO_DEADLINE_SEC if DEMO else None
        try:
            known = cli.load_index(cli.DEFAULT_INDEX)
            taken: set = set()
            if req.dedup_test_dir:
                h, taken = cli.scan_out_dir(cli.DEFAULT_OUT)
                known |= h
            seed, plan, results, failures, rejects = cli.run_batch(args, known, taken, deadline=deadline)
        except SystemExit as e:
            raise HTTPException(400, str(e.code if e.code is not None else e))
        elapsed = time.time() - t0
    finally:
        _lock.release()
    skipped = rejects.pop("deadline:skipped", 0)
    if skipped:
        args.plan_notes.append({"kind": "deadline", "got": len(results), "want": len(plan),
                                "sec": round(DEMO_DEADLINE_SEC)})
    bid = uuid.uuid4().hex[:12]
    items = []
    for i, r in enumerate(results):
        m, w = r["metrics"], r["workout"]
        items.append({
            "id": i, "filename": r["file"], "name": r["name"], "description": w.description,
            "primary_type": m.primary_type, "structure_type": m.structure_type,
            "track": r["track"], "axis": r["axis"], "axis_label": recipes.AXIS_LABEL.get(r["axis"] or "", ""),
            "archetype": r["arch"], "sub_types": list(m.sub_types), "tags": [req.tag.strip()],
            "duration_min": round(m.duration_sec / 60), "duration_sec": m.duration_sec,
            "tss": m.tss, "if_frac": m.if_frac,
            "zone_pcts": m.zone_pcts, "powered_duration_sec": m.powered_duration_sec,
            "primer": w.primer, "steps": _steps(r["doc"]),
        })
    _batches[bid] = {"seed": seed, "files": [(r["file"], r["xml"]) for r in results]}
    while len(_batches) > MAX_BATCHES:
        _batches.popitem(last=False)
    def med(xs):
        return sorted(xs)[len(xs) // 2] if xs else None
    return {
        "batch_id": bid, "seed": seed,
        "targets": {"duration_min": req.duration_min, "tss": req.tss, "if": req.if_target},
        "achieved_median": {"duration_min": med([r["dur"] / 60 for r in results]),
                            "tss": med([r["TSS"] for r in results]), "if": med([r["IF"] for r in results])},
        "fallbacks": rejects.get("fallback:recipe-duration", 0), "elapsed_sec": round(elapsed, 1),
        "requested": len(plan), "generated": len(results), "failed": len(failures), "skipped": skipped,
        "planned_types": dict(Counter(p[0] for p in plan)),
        "plan_notes": getattr(args, "plan_notes", []),
        "rejects": dict(rejects.most_common()),
        "items": items,
    }


@app.post("/api/download")
def download(req: DownloadReq):
    b = _batches.get(req.batch_id)
    if b is None:
        raise HTTPException(404, "batch expired — generate again")
    try:
        files = [b["files"][i] for i in sorted(set(req.ids))]
    except IndexError:
        raise HTTPException(400, "bad id")
    if not files:
        raise HTTPException(400, "nothing selected")
    if len(files) == 1:
        name, xml = files[0]
        return Response(xml.encode("utf-8"), media_type="application/xml",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, xml in files:
            z.writestr(name, xml)
    zname = f"zwg_{b['seed']}_{len(files)}.zip"
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{zname}"'})


def serve(args) -> int:
    import uvicorn
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0
