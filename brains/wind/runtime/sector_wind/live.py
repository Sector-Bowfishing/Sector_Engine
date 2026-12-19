"""The live hourly run (Stage 3 shadow): newest NBM cycle plus catch-up of any missed cycle in the
last few hours, RTMA-RU quarter-hours with catch-up, METAR refresh, a per-lake `latest` bundle for
the master inspector, and a run summary. Nothing here is read by production."""
from __future__ import annotations

import time
import traceback
from datetime import datetime, timedelta, timezone

from . import DECODER_VERSION, SCHEMA
from .ingest import (DEFAULT_LEADS, PointCutouts, ingest_metar_day, ingest_nbm_cycle, ingest_rtma, latest_nbm_cycle)
from . import points, pw15
from .brain import lake_batches
from .sample import iso

NBM_CATCHUP_H = 4
RTMA_CATCHUP_H = 3
BUNDLE_NBM_CYCLES = 3
BUNDLE_RTMA_HOURS = 13
# Point forecasts: tonight and tomorrow night only (W1 graded about a 24 h lead).
POINT_LEADS = list(range(1, 37))


def _nbm_key(lake, t):
    return f"nbm/{lake}/{t:%Y%m%d%H}.json.gz"


def _rtma_key(lake, t):
    return f"rtma/{lake}/{t:%Y%m%d}/{t:%H%M}.json.gz"


def _complete(store, key) -> bool:
    """Archived AND complete. Long leads post later than f001, so a cycle first archived at :05 can
    be partial; catch-up finishes it on a later run."""
    if not store.exists(key):
        return False
    o = store.get_json(key)
    return bool(o) and o.get("status") == "complete"


def run_hourly(store, cfg: dict, now: datetime | None = None, leads=DEFAULT_LEADS, point_batches: list[str] | None = None) -> dict:
    """point_batches: the enabled lake batches (brain/lake_batches.py); None reads the single setting WIND_POINT_BATCHES (default empty = all off).
    With none enabled nothing below changes. With some, the live lakes decide what is fetched exactly as without them, and the point cut-outs ride on
    those SAME downloads. Only when the live lakes already hold the newest cycle / quarter-hour and a point lake does not (the first run after a batch
    is enabled, or a failed point write) is that ONE cycle / quarter-hour re-read for the point lakes, after the live lakes' ingest (publishing
    comes later, so that run publishes a few minutes later); older cycles are never back-filled for them. Point errors go to summary["pointErrors"], never to summary["errors"]."""
    now = now or datetime.now(timezone.utc)
    t0 = time.time()
    summary = {"schema": SCHEMA, "runAt": iso(now), "decoderVersion": DECODER_VERSION, "nbm": {}, "rtma": {}, "metar": {}, "errors": []}
    plakes: dict = {}                            # point cut-outs of enabled batches: {} (the default) leaves every path below as it was
    perr: list = []
    budget = lake_batches.point_budget()         # capped on Cloud Run only; spent on point lakes alone, never on the live lakes
    try:
        pts = lake_batches.active_lakes(point_batches)
        if pts:
            plakes = lake_batches.ingest_lakes(pts, cfg)
            summary["pointLakes"] = {"batches": sorted({p["batch"] for p in pts.values()}), "lakes": len(pts),
                                     "ingested": len(plakes)}
    except Exception as e:                       # a refused / broken batch never stops the live lakes' ingest; it is reported on its own
        perr.append(f"point batches: {e!r}")

    def cutouts(product, key_of, t):             # the point lakes that do not hold this cycle yet, as ingest keyword arguments ({} when none)
        todo = {}
        with budget:
            for k, v in plakes.items():
                if budget.exhausted():
                    perr.append(f"point {product} {iso(t)}: time budget used up, not every point lake was checked")
                    break
                try:
                    if not (_complete(store, key_of(k, t)) if product == "nbm" else store.exists(key_of(k, t))):
                        todo[k] = v
                except Exception as e:
                    perr.append(f"point {product} {k}: {e!r}"[:300])
        return {"points": PointCutouts(store, product, todo, perr, budget)} if todo else {}
    lakes = list(cfg["lakes"])
    # NBM: newest published cycle, plus any of the previous hours not yet archived for every lake.
    # Early exit (cost work 2026-10-13): a cycle whose archive object is `complete` for every lake — the
    # newest included — is never re-read. One small GET per lake replaces ~3 min of GRIB reads when the
    # scheduler fires before NBM has posted a new cycle. Partial cycles are still finished by catch-up,
    # and RTMA-RU / METAR / the bundles below run regardless.
    newest = latest_nbm_cycle(now)
    summary["newestNbmCycle"] = iso(newest) if newest else None
    summary["nbmSkipped"] = []
    if newest:
        for back in range(0, NBM_CATCHUP_H + 1):
            c = newest - timedelta(hours=back)
            if all(_complete(store, _nbm_key(l, c)) for l in lakes):
                summary["nbmSkipped"].append(iso(c))
                continue
            try:
                summary["nbm"][iso(c)] = ingest_nbm_cycle(store, cfg, c, leads, True, **cutouts("nbm", _nbm_key, c))
            except Exception as e:
                summary["errors"].append(f"NBM {iso(c)}: {e!r}")
        summary["newestNbmAlreadyArchived"] = iso(newest) in summary["nbmSkipped"]
        # Point forecasts beyond the grid lakes (points.py): off unless WIND_NBM_POINTS=1, newest cycle only.
        if points.enabled():
            try:
                if not _complete(store, f"nbm-points/{newest:%Y%m%d%H}.json.gz"):
                    summary["nbmPoints"] = points.ingest_nbm_points(store, points.load_points(), newest, POINT_LEADS)
            except Exception as e:
                summary["errors"].append(f"NBM points {iso(newest)}: {e!r}")
        # Risky-night flag shadow (pw15.py): off unless WIND_PW15_SHADOW=1; newest synoptic (00/06/12/18Z) cycle at or before the newest NBM cycle.
        if pw15.enabled():
            syn = newest - timedelta(hours=newest.hour % 6)
            try:
                if not _complete(store, f"pw15-shadow/{syn:%Y%m%d%H}.json.gz"):
                    summary["pw15Shadow"] = pw15.ingest_pw15_shadow(store, points.load_points(), syn)
            except Exception as e:
                summary["pw15ShadowError"] = f"{iso(syn)}: {e!r}"   # shadow only: never fails the production run
    else:
        summary["errors"].append("no NBM cycle published in the last 4 h")
    # RTMA-RU: every quarter-hour of the last few hours that is published and missing.
    q = (now - timedelta(minutes=20)).replace(second=0, microsecond=0)
    q = q.replace(minute=(q.minute // 15) * 15)
    for k in range(0, RTMA_CATCHUP_H * 4):
        t = q - timedelta(minutes=15 * k)
        if all(store.exists(_rtma_key(l, t)) for l in lakes):
            continue
        try:
            summary["rtma"][iso(t)] = ingest_rtma(store, cfg, t, **cutouts("rtma", _rtma_key, t))
        except Exception as e:
            summary["errors"].append(f"RTMA {iso(t)}: {e!r}")
    # METAR: today and (early in the UTC day) yesterday, refreshed every run.
    for d in sorted({now.date(), (now - timedelta(hours=3)).date()}):
        try:
            summary["metar"][str(d)] = ingest_metar_day(store, cfg, datetime(d.year, d.month, d.day, tzinfo=timezone.utc))
        except Exception as e:
            summary["errors"].append(f"METAR {d}: {e!r}")
    # Latest bundles for the master inspector (the live lakes only; point lakes have no inspector bundle).
    for lake in cfg["lakes"]:
        try:
            summary.setdefault("bundles", {})[lake] = write_latest_bundle(store, lake, now)
        except Exception as e:
            summary["errors"].append(f"bundle {lake}: {e!r}\n{traceback.format_exc()[-400:]}")
    if plakes:                                   # last: point lakes that missed the newest cycle / quarter-hour the live lakes already hold
        try:
            if newest and iso(newest) in summary["nbmSkipped"]:
                kw = cutouts("nbm", _nbm_key, newest)
                if kw:
                    with budget:                 # this re-read is for the point lakes only, so its downloads count too
                        ingest_nbm_cycle(store, cfg, newest, leads, True, points_only=True, **kw)
            if iso(q) not in summary["rtma"]:
                kw = cutouts("rtma", _rtma_key, q)
                if kw and not budget.exhausted():  # the checks above can use up the rest of the cap
                    with budget:
                        ingest_rtma(store, cfg, q, points_only=True, **kw)
        except Exception as e:
            perr.append(f"point catch-up: {e!r}"[:300])
    if perr:
        summary["pointErrors"] = perr[:50]
    summary["seconds"] = round(time.time() - t0, 1)
    store.put_json(f"runs/{now:%Y%m%d}/{now:%H%M%S}.json", summary)
    return summary


def write_latest_bundle(store, lake: str, now: datetime) -> dict:
    """latest/<lake>.json.gz in the iOS WindSnapshot schema: grids, the newest NBM cycles and the last
    13 h of RTMA-RU. The app evaluates it AS OF the real current time, so freshness and publication
    latency rules apply exactly as in replay."""
    cycles = []
    t = now.replace(minute=0, second=0, microsecond=0)
    for back in range(0, 8):
        c = store.get_json(_nbm_key(lake, t - timedelta(hours=back)))
        if c:
            for k in ("source", "missing", "grid", "hasPercentiles"):
                c.pop(k, None)
            cycles.append(c)
        if len(cycles) >= BUNDLE_NBM_CYCLES:
            break
    analyses = []
    a0 = now.replace(second=0, microsecond=0); a0 = a0.replace(minute=(a0.minute // 15) * 15)
    for k in range(0, BUNDLE_RTMA_HOURS * 4):
        ts = a0 - timedelta(minutes=15 * k)
        if k >= 12 and ts.minute != 0:    # quarter-hours for the last 3 h, hourly before that
            continue
        x = store.get_json(_rtma_key(lake, ts))
        if x:
            for key in ("source", "grid", "status"):
                x.pop(key, None)
            analyses.append(x)
    analyses.reverse(); cycles.reverse()
    nbm = store.get_json(f"grids/nbm/{lake}.json"); rtma = store.get_json(f"grids/rtma/{lake}.json")
    if not nbm or not cycles:
        raise RuntimeError("no NBM grid or cycles yet")
    for g in (nbm, rtma):
        if g:
            g.pop("schema", None)
    bundle = {"schema": "sector-wind-snapshot-v1", "lake": lake,
              "replayStart": cycles[0]["initTime"], "replayEnd": iso(now),
              "source": f"wind-hourly live shadow archive, built {iso(now)}",
              "nbmGrid": nbm, "rtmaGrid": rtma, "cycles": cycles, "analyses": analyses}
    n = store.put_json(f"latest/{lake}.json.gz", bundle)
    return {"cycles": len(cycles), "analyses": len(analyses), "bytes": n}
