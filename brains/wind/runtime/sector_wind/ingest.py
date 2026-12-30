"""Ingest NBM (forecast), RTMA-RU (analysis) and METAR (observed) into the wind archive.

Archive layout (schema sector-wind-cycle-v1), all under the store root:
  grids/<product>/<lake>.json                  cut-out cells: full-grid index, lat, lon, nx, spacing
  nbm/<lake>/<YYYYMMDDHH>.json.gz               one NBM cycle: init, per-lead steps, qmd percentiles
  rtma/<lake>/<YYYYMMDD>/<HHMM>.json.gz          one RTMA-RU analysis
  metar/<YYYYMMDD>.json.gz                       station observations for the day
  ledger/ingest.jsonl                            every attempt, success or failure

Every forecast step keeps initTime, validTime, leadHours and retrievedAt, so true lead-time
skill can be computed later from forecasts that actually existed at the time."""
from __future__ import annotations

import io
import csv
import json
import os
from datetime import datetime, timedelta, timezone

import numpy as np

from . import DECODER_VERSION, SCHEMA
from .grib import FetchError, DecodeError, cells_in_bbox, decode, fetch, find, grid, read_idx, row_scramble_ratio
from .sample import iso

NBM_CORE = "https://noaa-nbm-grib2-pds.s3.amazonaws.com/blend.{d}/{h:02d}/core/blend.t{h:02d}z.core.f{f:03d}.co.grib2"
NBM_QMD = "https://noaa-nbm-grib2-pds.s3.amazonaws.com/blend.{d}/{h:02d}/qmd/blend.t{h:02d}z.qmd.f{f:03d}.co.grib2"
RTMA_RU = "https://noaa-rtma-pds.s3.amazonaws.com/rtma2p5_ru.{d}/rtma2p5_ru.t{hm}z.2dvaranl_ndfd.grb2"
# Version by cycle init (NOAA/MDL): v4.3 operational 2025-05-27 12Z; v5.0 operational 2026-05-05 (SCN 26-24: from the
# 13Z run), wind speed and gust re-calibrated in v5.0; v5.0 bug fix 2026-06-18; v5.0.14 2026-07-28 (temperature only).
NBM_V50_START = datetime(2026, 5, 5, 13, tzinfo=timezone.utc)


def nbm_version(init: datetime) -> str:
    if init >= NBM_V50_START:
        return "NBM v5.0"
    if init >= datetime(2026, 5, 5, tzinfo=timezone.utc):
        return "NBM v4.3 (transition day 2026-05-05, before the 13Z v5.0 start)"
    if init >= datetime(2025, 5, 27, 12, tzinfo=timezone.utc):
        return "NBM v4.3"
    return "NBM pre-v4.3"


NBM_VERSION = "NBM v5.0"   # current operational generation (kept for callers that need the live label)
LEVEL = "10 m above ground"
DEFAULT_LEADS = list(range(1, 25)) + list(range(27, 49, 3))


RUNTIME_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # brains/wind/runtime in the repo; the image root in the job


def verified_release() -> dict:
    """Approved memory (Cortex BR-11): the packaged knowledge release (knowledge-release.json: lakes.json + brain/validation_evidence.json with
    digests). Raises KnowledgeReleaseError when it is missing, unreadable or tampered: the run stops, nothing falls back."""
    from sector_brain_platform.knowledge_release import load_release
    return load_release(RUNTIME_ROOT, "wind")


def load_config(path: str | None = None) -> dict:
    """The packaged lake configuration, verified as part of the knowledge release. An explicit `path` (research tools, tests) is read as given."""
    if path is None:
        verified_release()
        path = os.path.join(RUNTIME_ROOT, "lakes.json")
    return json.load(open(path))


def _now():
    return datetime.now(timezone.utc)


def _round(a, nd):
    return [None if (v is None or np.isnan(v)) else round(float(v), nd) for v in a]


def _ensure_grid_manifest(store, product: str, lake: str, bbox, grid_key: str, spacing_km: float):
    key = f"grids/{product}/{lake}.json"
    existing = store.get_json(key)
    if existing and existing["gridKey"] == grid_key:
        return np.asarray(existing["cells"])
    cells = cells_in_bbox(grid_key, tuple(bbox))
    lat, lon = grid(grid_key)
    nx = int(grid_key.split(":")[1].split("x")[0])
    store.put_json(key, {"schema": SCHEMA, "product": product, "lake": lake, "gridKey": grid_key, "nx": nx,
                         "spacingKm": spacing_km, "cells": cells.tolist(),
                         "lat": _round(lat[cells], 5), "lon": _round(lon[cells], 5)})
    return cells


def _field(url, entries, var, tail="", step=None):
    e = find(entries, var, LEVEL, tail, step)
    if e is None:
        raise DecodeError(f"{var} {tail or 'deterministic'} not in {url}.idx")
    return decode(fetch(url, (e.start, e.end)))


def _nbm_step(cells, f: int, init: datetime, spd, dr, gs, q: dict) -> dict:
    """One lead of one lake's cut-out, from the decoded full-grid fields."""
    d = dr.values[cells].copy(); s = spd.values[cells]
    d[s < 0.5] = np.nan  # calm: no direction
    stepobj = {"leadHours": f, "validTime": iso(init + timedelta(hours=f)),
               "speedMS": _round(np.where(spd.missing[cells], np.nan, s), 2),
               "dirFromDeg": _round(np.where(dr.missing[cells], np.nan, d), 0),
               "gustMS": _round(np.where(gs.missing[cells], np.nan, gs.values[cells]), 2)}
    for name, fld in q.items():
        stepobj[name] = _round(np.where(fld.missing[cells], np.nan, fld.values[cells]), 2)
    return stepobj


def _nbm_object(lake: str, init: datetime, retrieved: datetime, steps: list, missing: list) -> dict:
    status = "complete" if steps and not any("error" in m for m in missing) else ("partial" if steps else "failed")
    return {"schema": SCHEMA, "kind": "forecast", "model": "NBM", "modelVersion": nbm_version(init),
            "hasPercentiles": bool(steps) and "speedP10" in steps[0],
            "lake": lake, "initTime": iso(init), "retrievedAt": iso(retrieved), "decoderVersion": DECODER_VERSION,
            "source": {"bucket": "noaa-nbm-grib2-pds", "core": NBM_CORE.format(d=f"{init:%Y%m%d}", h=init.hour, f=0).rsplit("/", 1)[0]},
            "grid": f"grids/nbm/{lake}.json", "status": status, "missing": missing, "steps": steps}


def _rtma_object(lake: str, cells, when: datetime, retrieved: datetime, url: str, spd, dr, gs) -> dict:
    d = dr.values[cells].copy(); s = spd.values[cells]; d[s < 0.5] = np.nan
    return {"schema": SCHEMA, "kind": "analysis", "product": "RTMA-RU", "lake": lake, "analysisTime": iso(when),
            "retrievedAt": iso(retrieved), "decoderVersion": DECODER_VERSION, "source": {"bucket": "noaa-rtma-pds", "key": url.split(".com/")[1]},
            "grid": f"grids/rtma/{lake}.json", "status": "complete",
            "speedMS": _round(np.where(spd.missing[cells], np.nan, s), 2), "dirFromDeg": _round(np.where(dr.missing[cells], np.nan, d), 0),
            "gustMS": _round(np.where(gs.missing[cells], np.nan, gs.values[cells]), 2)}


class PointCutouts:
    """The point lakes of enabled batches (brain/lake_batches.py) for one NBM cycle or one RTMA analysis. They only LISTEN to the fields the live
    lakes' ingest decodes: every error is caught per lake and appended to `errors`, nothing here raises, the live lakes' objects are always written
    first, and the cells of a lake are read once per cycle. Their ledger rows carry their own product names, so the live lakes' source health and
    failure counts never see them."""

    def __init__(self, store, product: str, lakes: dict, errors: list, budget=None):
        if budget is None:
            from .brain.lake_batches import PointBudget           # here, not at the top: lake_batches reads this module's knowledge release
            budget = PointBudget(None)
        self.budget = budget
        self.store, self.product, self.lakes, self.errors = store, product, dict(lakes), errors
        self.cells, self.steps, self.status = {}, {k: [] for k in self.lakes}, {}

    def _each(self, what: str, fn) -> None:
        with self.budget:
            for lake in list(self.lakes):
                if lake in self.status:                           # already failed in this cycle: not retried until the next run
                    continue
                if self.budget.exhausted():                       # no more time for point lakes this run (brain/lake_batches.py PointBudget)
                    left = [k for k in self.lakes if k not in self.status]
                    self.status.update({k: "failed" for k in left})
                    self.errors.append(f"point {self.product} {what}: time budget used up, {len(left)} lakes left out")
                    return
                try:
                    fn(lake)
                except Exception as e:
                    self.status[lake] = "failed"
                    self.errors.append(f"point {self.product} {what} {lake}: {e!r}"[:300])

    def _cells(self, lake: str, grid_key: str):
        if lake not in self.cells:
            c = _ensure_grid_manifest(self.store, self.product, lake, self.lakes[lake]["bbox"], grid_key, 2.5)
            if not len(c):
                raise DecodeError("no grid cells around this point")
            self.cells[lake] = c
        return self.cells[lake]

    def nbm_lead(self, f: int, init: datetime, spd, dr, gs, q: dict) -> None:
        self._each(f"f{f:03d}", lambda k: self.steps[k].append(_nbm_step(self._cells(k, spd.grid_key), f, init, spd, dr, gs, q)))

    def nbm_write(self, init: datetime, retrieved: datetime, missing: list) -> None:
        def one(lake):
            obj = _nbm_object(lake, init, retrieved, self.steps[lake], missing)
            if obj["steps"]:
                self.store.put_json(f"nbm/{lake}/{init:%Y%m%d%H}.json.gz", obj)
            self.status[lake] = obj["status"]
        self._each("write", one); self._ledger("NBM-POINT", iso(init))

    def rtma_write(self, when: datetime, retrieved: datetime, url: str, spd, dr, gs) -> None:
        def one(lake):
            self.store.put_json(f"rtma/{lake}/{when:%Y%m%d}/{when:%H%M}.json.gz",
                                _rtma_object(lake, self._cells(lake, spd.grid_key), when, retrieved, url, spd, dr, gs))
            self.status[lake] = "complete"
        self._each("write", one); self._ledger("RTMA-RU-POINT", iso(when))

    def _ledger(self, product: str, cycle: str) -> None:
        n = {s: sum(1 for v in self.status.values() if v == s) for s in ("complete", "partial", "failed")}
        try:
            self.store.append_ledger({"product": product, "cycle": cycle, "lake": "*", "status": "complete" if n["complete"] == len(self.lakes) else "partial",
                                      "lakes": n})
        except Exception as e:
            self.errors.append(f"point {self.product} ledger: {e!r}"[:300])


def ingest_nbm_cycle(store, cfg: dict, init: datetime, leads=DEFAULT_LEADS, with_qmd: bool = True, points: PointCutouts | None = None,
                     points_only: bool = False) -> dict:
    """Pull one NBM cycle, write one archive object per lake. Returns a summary.

    points: the point lakes of enabled lake batches, cut from the same fields after the live lakes (PointCutouts). points_only: the live lakes
    already hold this cycle, so nothing of theirs is extracted, rewritten or logged."""
    retrieved = _now()
    lakes = {} if points_only else cfg["lakes"]
    per_lake = {k: [] for k in lakes}
    missing = []
    for f in leads:
        if points_only and points.budget.exhausted():             # this read serves the point lakes alone: stop downloading once their time is up
            break
        url = NBM_CORE.format(d=f"{init:%Y%m%d}", h=init.hour, f=f)
        try:
            ent = read_idx(url)
            step = f"{f} hour fcst"
            spd = _field(url, ent, "WIND", "", step); dr = _field(url, ent, "WDIR", "", step); gs = _field(url, ent, "GUST", "", step)
        except (FetchError, DecodeError) as e:
            missing.append({"lead": f, "error": str(e)[:200]}); continue
        nx = int(spd.grid_key.split(":")[1].split("x")[0])
        any_cells = cells_in_bbox(spd.grid_key, tuple(next(iter(cfg["lakes"].values()))["bbox"]))
        ratio = row_scramble_ratio(spd.values, any_cells, nx)
        if not (ratio < 3.0):   # decoder failure: never publish a cycle that may be mislocated
            missing.append({"lead": f, "error": f"decoder self-check failed (row/col ratio {ratio:.2f})"}); continue
        q = {}
        # NBM publishes qmd (percentiles) only for the 00/06/12/18Z cycles. Other cycles carry no
        # percentiles; consumers take them from the newest synoptic cycle (labelled) or fall back
        # to the pre-registered +/-1.0 m/s.
        if with_qmd and init.hour % 6 == 0:
            qurl = NBM_QMD.format(d=f"{init:%Y%m%d}", h=init.hour, f=f)
            try:
                qe = read_idx(qurl)
                for name, var, tail in [("speedP10", "WIND", "10% level"), ("speedP50", "WIND", "50% level"),
                                        ("speedP90", "WIND", "90% level"), ("gustP90", "GUST", "90% level")]:
                    q[name] = _field(qurl, qe, var, tail, step)
            except (FetchError, DecodeError) as e:
                q = {}; missing.append({"lead": f, "qmd": str(e)[:200]})
        for lake, lc in lakes.items():
            cells = _ensure_grid_manifest(store, "nbm", lake, lc["bbox"], spd.grid_key, 2.5)
            per_lake[lake].append(_nbm_step(cells, f, init, spd, dr, gs, q))
        if points:
            points.nbm_lead(f, init, spd, dr, gs, q)
    out = {}
    for lake, steps in per_lake.items():
        obj = _nbm_object(lake, init, retrieved, steps, missing); status = obj["status"]
        if steps:
            store.put_json(f"nbm/{lake}/{init:%Y%m%d%H}.json.gz", obj)
        store.append_ledger({"product": "NBM", "cycle": iso(init), "lake": lake, "status": status,
                             "leads": len(steps), "missing": len(missing)})
        out[lake] = status
    if points:
        points.nbm_write(init, retrieved, missing)
    return out


def ingest_rtma(store, cfg: dict, when: datetime, points: PointCutouts | None = None, points_only: bool = False) -> dict:
    """One RTMA-RU analysis (15-minute cadence). Typed `analysis`, never `observed`. points / points_only: as in ingest_nbm_cycle."""
    retrieved = _now()
    url = RTMA_RU.format(d=f"{when:%Y%m%d}", hm=f"{when:%H%M}")
    out = {}
    try:
        ent = read_idx(url)
        spd = _field(url, ent, "WIND"); dr = _field(url, ent, "WDIR"); gs = _field(url, ent, "GUST")
        nx = int(spd.grid_key.split(":")[1].split("x")[0])
        ratio = row_scramble_ratio(spd.values, cells_in_bbox(spd.grid_key, tuple(next(iter(cfg["lakes"].values()))["bbox"])), nx)
        if not (ratio < 3.0):
            raise DecodeError(f"decoder self-check failed (row/col ratio {ratio:.2f})")
    except (FetchError, DecodeError) as e:
        if points_only:
            points.errors.append(f"point rtma {iso(when)}: {e!r}"[:300])
            return {}
        for lake in cfg["lakes"]:
            store.append_ledger({"product": "RTMA-RU", "cycle": iso(when), "lake": lake, "status": "failed", "error": str(e)[:200]})
        return {lake: "failed" for lake in cfg["lakes"]}
    for lake, lc in ({} if points_only else cfg["lakes"]).items():
        cells = _ensure_grid_manifest(store, "rtma", lake, lc["bbox"], spd.grid_key, 2.5)
        store.put_json(f"rtma/{lake}/{when:%Y%m%d}/{when:%H%M}.json.gz", _rtma_object(lake, cells, when, retrieved, url, spd, dr, gs))
        store.append_ledger({"product": "RTMA-RU", "cycle": iso(when), "lake": lake, "status": "complete"})
        out[lake] = "complete"
    if points:
        points.rtma_write(when, retrieved, url, spd, dr, gs)
    return out


IEM = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
# One UTC day of stations normally answers in about 1 s, but about 1 request in 5 meets a dead connection (229 requests, 2026-12-20..30). Give up on
# one early and try again: a server that never answers costs at most about 3.5 min per day asked for (6 x 30 s plus the waits between tries). The old
# 4 x 300 s allowed 20 min per day; an hourly run asks for up to two days, and Pulse stops wind-central at 25 min, which would lose the whole run.
METAR_TIMEOUT_S = 30
METAR_TRIES = 6


def ingest_metar_day(store, cfg: dict, day: datetime) -> int:
    """All configured stations for one UTC day. sknt/gust knots -> m/s; calm -> no direction;
    no gust group -> gust None (censored, not zero)."""
    import urllib.parse
    d2 = day + timedelta(days=1)
    q = [("data", "sknt"), ("data", "drct"), ("data", "gust"), ("tz", "Etc/UTC"), ("format", "onlycomma"),
         ("latlon", "no"), ("missing", "M"), ("trace", "T"), ("direct", "no"), ("report_type", "3"), ("report_type", "4"),
         ("year1", day.year), ("month1", day.month), ("day1", day.day), ("year2", d2.year), ("month2", d2.month), ("day2", d2.day)]
    q += [("station", s) for s in cfg["stations"]]
    txt = fetch(IEM + "?" + urllib.parse.urlencode(q), timeout=METAR_TIMEOUT_S, tries=METAR_TRIES).decode()
    KT = 0.514444
    rows = []
    for r in csv.DictReader(io.StringIO(txt)):
        if r["sknt"] in ("M", ""):
            continue
        st = cfg["stations"][r["station"]]
        sk = float(r["sknt"])
        rows.append({"station": r["station"], "network": st["network"], "sensorHeightM": st["sensorHeightM"], "averaging": "2-min",
                     "validTime": r["valid"].replace(" ", "T") + ":00Z", "speedMS": round(sk * KT, 2),
                     "dirFromDeg": None if sk == 0 or r["drct"] in ("M", "") else float(r["drct"]) % 360,
                     "gustMS": None if r["gust"] in ("M", "") else round(float(r["gust"]) * KT, 2)})
    store.put_json(f"metar/{day:%Y%m%d}.json.gz", {"schema": SCHEMA, "kind": "observed", "day": f"{day:%Y-%m-%d}",
                                                   "retrievedAt": iso(_now()), "source": IEM, "observations": rows})
    store.append_ledger({"product": "METAR", "cycle": f"{day:%Y-%m-%d}", "lake": "*", "status": "complete", "n": len(rows)})
    return len(rows)


def latest_nbm_cycle(now: datetime | None = None, max_back_h: int = 4) -> datetime | None:
    """Newest cycle whose f001 .co file and index exist."""
    now = now or _now()
    t = now.replace(minute=0, second=0, microsecond=0)
    for back in range(0, max_back_h + 1):
        c = t - timedelta(hours=back)
        try:
            fetch(NBM_CORE.format(d=f"{c:%Y%m%d}", h=c.hour, f=1) + ".idx")
            return c
        except FetchError:
            continue
    return None
