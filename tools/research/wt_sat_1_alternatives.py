#!/usr/bin/env python3
"""WT-SAT-1 eligibility, step 2 of 2: the scenarios and the FROZEN rule ABCD (research only, read-only; lake lists only).

Rule ABCD (all four relaxations together) is the rule the WT-SAT-1 lake list is frozen under: owner decision, Michael,
2026-12-14, Sector_Ops #51 comment 7712213680 (minimum of 10 scored lakes: Owner approval comment 7711238344, item 3). This
step writes {out}/lakes.canonical.tsv (the frozen list, its SHA-256 is the list hash) and {out}/wt-sat-1-lakes.json (rule,
choices, inputs and their hashes, split). It needs step 1 (wt_sat_1_eligibility.py run) in the same --out first: it reads the
USGS metadata that step cached.

Same reads and limits as wt_sat_1_eligibility.py (metadata, presence of values in 2025-12-01T00Z..2026-04-30T23:59:59Z only,
no satellite data, no value analysis). Scenarios, each alone and combined:
    base  the draft rule exactly as wt_sat_1_eligibility.py (must reproduce its sha256)
    A     at least 1 pure-water 1 km cell instead of 3
    B     a sensor up to 1 km outside the outline counts (same water: inside exactly one outline, else within 1 km of exactly
          one directory lake's outline, in both the skin_temp and the registry outline)
    C     also USACE CWMS Temp-Water series (public CWMS Data API catalog), same lake, cell, surface and night rules
    D     nights threshold 50% instead of 60%
    ABCD  all four
Night presence per series (dates only, never values) is cached in {out}/raw/presence/.

usage: wt_sat_1_eligibility.py run --out <dir> && wt_sat_1_alternatives.py --out <dir>
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import wt_sat_1_eligibility as E  # noqa: E402
import protocol_run_ledger as LEDGER  # noqa: E402  (sha256-tree-v1)

sys.path.insert(0, E.SKIN_DIR)   # skin_temp (and numpy) are imported inside the functions that need them: CI has no numpy

CWMS = "https://cwms-data.usace.army.mil/cwms-data/"
CWMS_ACCEPT = {"Accept": "application/json;version=2"}
NEAR_M = 1000.0
CWMS_NON_SURFACE = re.compile(r"bottom|\bbot\b|tailwater|\btw\b|outflow|outlet|release|below|spillway|hypolimnion|penstock", re.I)

SCENARIOS = {
    "base": dict(cells=3, near=False, cwms=False, frac=(3, 5)),
    "A": dict(cells=1, near=False, cwms=False, frac=(3, 5)),
    "B": dict(cells=3, near=True, cwms=False, frac=(3, 5)),
    "C": dict(cells=3, near=False, cwms=True, frac=(3, 5)),
    "D": dict(cells=3, near=False, cwms=False, frac=(1, 2)),
    "ABCD": dict(cells=1, near=True, cwms=True, frac=(1, 2)),
}
FROZEN_RULE = "ABCD"
FROZEN_DECISION = ("Owner decision, Michael, 2026-12-14 (chat), recorded on Sector_Ops #51 comment 7712213680: all four "
                   "relaxations together; minimum 10 scored lakes: Owner approval 2026-12-14, comment 7711238344, item 3.")
FROZEN_RULE_TEXT = (
    "Eligible (rule ABCD): every continuous surface water-temperature sensor, either a USGS parameter 00010 instantaneous series "
    "at a site of type LK or a USACE CWMS Temp-Water instantaneous series, that reported on at least 50% of nights (local "
    "00:00-04:00) in the past window 2025-12-01 to 2026-04-30 and belongs to exactly one directory lake with at least 1 "
    "pure-water 1 km cell. A sensor belongs to a lake if it is inside exactly one skin_temp outline, or else within 1 km of "
    "exactly one directory lake's skin_temp outline; in both cases it must also be inside, or within 1 km of, that lake's "
    "registry outline. The 4 protected lakes are excluded. Split: sort by SHA-256 of the lake id, positions 0, 3, 6, ... "
    "training, the rest scored.")

CHOICES = [
    "All base choices C1-C15 of wt-sat-1-eligibility.json apply unless a scenario relaxes them.",
    "B: distance = shortest distance from the sensor point to the outline edge (local equirectangular metres). A sensor inside "
    "exactly one skin_temp outline belongs to that lake; otherwise it must be within 1 km of exactly one directory lake's skin_temp "
    "outline (two or more = ambiguous, excluded), and also within 1 km of (or inside) that lake's registry outline. The site must "
    "still be USGS site type LK (lake/reservoir), which keeps river gauges below dams out.",
    "C: CWMS series = catalog TIMESERIES matching .*Temp-Water.* with parameter type Inst whose catalog extents overlap the window. "
    "Coordinates = the location's own catalog lat/lon, else the base location's (text before the first '-'). Time zone = the "
    "location's catalog time zone; missing, UTC or GMT fails (TZ_UNKNOWN). Surface: the engine rule on the location id (',' read as "
    "'.', e.g. D0,5m = 0.5 m) and the series id, plus exclusion of names saying bottom/tailwater/TW/outflow/outlet/release/below/"
    "spillway/penstock. Presence = value not null and quality code without the MISSING (4) or REJECTED (16) bit.",
    "C sensor id in the canonical list: 'cwms:<office>:<timeseries id>'.",
    "Zone conflict: two zones are the same if their UTC offsets agree at every hour of the window (America/Chicago == US/Central).",
    "D: nights_reported * 2 >= 151, i.e. at least 76 nights.",
    "Each scenario's split and sha256 use the same rule and canonicalisation as the base list.",
]


def seg_distance_m(polys, lon: float, lat: float) -> float:
    import numpy as np
    kx, ky = 111320.0 * np.cos(np.radians(lat)), 110540.0
    best = np.inf
    for poly in polys:
        for ring in poly:
            ax, ay = (ring[:-1, 0] - lon) * kx, (ring[:-1, 1] - lat) * ky
            bx, by = (ring[1:, 0] - lon) * kx, (ring[1:, 1] - lat) * ky
            dx, dy = bx - ax, by - ay
            dd = dx * dx + dy * dy
            with np.errstate(divide="ignore", invalid="ignore"):
                t = np.where(dd > 0, np.clip(-(ax * dx + ay * dy) / dd, 0, 1), 0)
            d = np.hypot(ax + t * dx, ay + t * dy)
            if d.size:
                best = min(best, float(d.min()))
    return best


def same_zone(a: str, b: str) -> bool:
    if a == b:
        return True
    za, zb = ZoneInfo(a), ZoneInfo(b)
    t = dt.datetime(2025, 12, 1, tzinfo=dt.timezone.utc)
    while t < E.HARD_LIMIT_UTC:
        if t.astimezone(za).utcoffset() != t.astimezone(zb).utcoffset():
            return False
        t += dt.timedelta(hours=1)
    return True


def cwms_all(path: str, params: dict) -> list[dict]:
    out, page = [], None
    while True:
        q = dict(params, **({"page": page} if page else {}))
        d = json.loads(E.get_bytes(CWMS + path, q, headers=CWMS_ACCEPT))
        out.extend(d.get("entries") or [])
        page = d.get("next-page")
        if not page:
            return out


def cwms_presence_times(office: str, name: str) -> list[dt.datetime]:
    times, page = [], None
    while True:
        q = {"name": name, "office": office, "begin": E.READ_FROM_UTC, "end": E.READ_TO_UTC, "page-size": 50000}
        if page:
            q["page"] = page
        d = json.loads(E.get_bytes(CWMS + "timeseries", q, headers=CWMS_ACCEPT))
        for row in d.get("values") or []:
            t = dt.datetime.fromtimestamp(row[0] / 1000, tz=dt.timezone.utc)
            if t >= E.HARD_LIMIT_UTC:
                raise SystemExit(f"ABORT: CWMS value after the window for {office} {name}")
            qc = row[2] if len(row) > 2 and row[2] is not None else 0
            if row[1] is not None and not (int(qc) & 4) and not (int(qc) & 16):
                times.append(t)
        page = d.get("next-page")
        if not page or not d.get("values"):
            return times


def select(series: list[dict], sc: dict, n_win: int) -> tuple[dict, list]:
    """Pure selection of one scenario over the placed series: (lakeId -> passing series, zone conflicts)."""
    mode = "near" if sc["near"] else "strict"
    passing: dict[str, list] = {}
    for s in series:
        if s["source"] == "cwms" and not sc["cwms"]:
            continue
        lid = s[mode]
        if not lid or s.get(mode + "Cells", 0) < sc["cells"] or not s["surface"] or not s["tz"]:
            continue
        if s["nights"] is None or s["nights"] * sc["frac"][1] < n_win * sc["frac"][0]:
            continue
        passing.setdefault(lid, []).append(s)
    lakes, conflicts = {}, []
    for lid, ss in passing.items():
        zones = sorted({x["tz"] for x in ss})
        if any(not same_zone(zones[0], z) for z in zones[1:]):
            conflicts.append({"lakeId": lid, "zones": zones})
            continue
        lakes[lid] = ss
    return lakes, conflicts


BBOX_PAD_DEG = 0.02   # prefilter only; >= 1 km in latitude everywhere and in longitude south of 63.3 N (cos(lat) * 2226 m)


def place(lon: float, lat: float, *, boxes: dict, outlines: dict, directory: dict, reg_geom, inside, cells,
          dist=None, protected=E.PROTECTED) -> dict:
    """Lake assignment of one sensor point, strict (inside exactly one outline) and near (else within 1 km of exactly one),
    each then checked: directory lake, not protected, registry outline (inside; near: or within 1 km). Geometry is passed
    in (boxes: id -> (w, s, e, n); inside(polys, lon, lat); dist(polys, lon, lat) in metres; reg_geom(id) -> polys | None;
    cells(id) -> pure-water cells) so the rule is testable without numpy."""
    dist = dist or seg_distance_m
    pad = BBOX_PAD_DEG
    near = [lid for lid, (w, s, e, n) in boxes.items() if w - pad <= lon <= e + pad and s - pad <= lat <= n + pad]
    ins = [lid for lid in near if inside(outlines[lid], lon, lat)]
    r = {"strict": None, "strictWhy": None, "near": None, "nearWhy": None, "distM": None}
    if len(ins) == 1:
        r["strict"] = ins[0]
    r["strictWhy"] = "NOT_IN_ANY_OUTLINE" if not ins else ("SENSOR_IN_SEVERAL_LAKES" if len(ins) > 1 else None)
    if len(ins) == 1:
        r["near"], r["distM"] = ins[0], 0.0
    elif len(ins) > 1:
        r["nearWhy"] = "SENSOR_IN_SEVERAL_LAKES"
    else:
        d = {lid: dist(outlines[lid], lon, lat) for lid in near}
        close = [lid for lid, x in d.items() if x <= NEAR_M]
        if len(close) == 1:
            r["near"], r["distM"] = close[0], round(d[close[0]], 1)
        r["nearWhy"] = "NOT_WITHIN_1KM" if not close else ("NEAR_SEVERAL_LAKES" if len(close) > 1 else None)
    for mode, tol in (("strict", 0.0), ("near", NEAR_M)):
        lid = r[mode]
        if lid is None:
            continue
        why = None
        if lid not in directory:
            why = "OUTLINE_NOT_A_DIRECTORY_LAKE"
        elif lid in protected:
            why = "PROTECTED_LAKE"
        else:
            g = reg_geom(lid)
            if g is None:
                why = "NO_REGISTRY_OUTLINE"
            elif not (inside(g, lon, lat) or (tol > 0 and dist(g, lon, lat) <= tol)):
                why = "OUTSIDE_REGISTRY_OUTLINE" if tol == 0 else "NOT_WITHIN_1KM_REGISTRY"
        if why:
            r[mode], r[mode + "Why"] = None, why
    for mode in ("strict", "near"):
        if r[mode]:
            r[mode + "Cells"] = cells(r[mode])
    return r


def presence_key(source_key: str, tz: str) -> str:
    """Presence cache key: the series and the zone its nights were counted in."""
    return f"{source_key}|tz={tz}"


def step1_trusted(out: str) -> dict:
    """'raw/<path>' -> sha256 for every raw file step 1 recorded, after checking each file on disk still has that hash."""
    pf = os.path.join(out, "provenance.json")
    if not os.path.exists(pf) or not os.path.exists(os.path.join(out, "wt-sat-1-eligibility.json")):
        raise SystemExit(f"step 1 first: run wt_sat_1_eligibility.py run --out {out}")
    trusted = {}
    for e in json.load(open(pf, encoding="utf-8")):
        trusted[e["path"]] = e["sha256"]
    for rel, sha in trusted.items():
        fp = os.path.join(out, rel)
        if not os.path.exists(fp) or E.sha256_path(fp) != sha:
            raise SystemExit(f"REFUSED: {fp} does not match step 1's provenance")
    return trusted


def write_manifest(out: str) -> str:
    """{out}/MANIFEST.sha256: '<sha256>  <relpath>' for every file in --out (shasum -c format, sorted), written last; returns
    the SHA-256 of the manifest, which pins the whole freeze folder."""
    lines = []
    for dirpath, dirnames, filenames in os.walk(out):
        dirnames[:] = [d for d in dirnames if d not in LEDGER.TREE_SKIP_DIRS]
        for f in filenames:
            fp = os.path.join(dirpath, f)
            rel = os.path.relpath(fp, out).replace(os.sep, "/")
            if rel != "MANIFEST.sha256" and f not in LEDGER.TREE_SKIP_FILES:
                lines.append(f"{E.sha256_path(fp)}  {rel}\n")
    text = "".join(sorted(lines))
    with open(os.path.join(out, "MANIFEST.sha256"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def run(out: str) -> dict:
    import numpy as np
    import skin_temp as ST
    t0 = time.time()
    for need in ("time-series-metadata.00010.instantaneous.json", "monitoring-locations.LK.json"):
        if not os.path.exists(os.path.join(out, "raw", "usgs", need)):
            raise SystemExit(f"step 1 first: {out}/raw/usgs/{need} is missing (run wt_sat_1_eligibility.py run --out {out})")
    for done in ("raw/presence", "raw/cwms", "alternatives.json", "lakes.canonical.tsv", "wt-sat-1-lakes.json", "MANIFEST.sha256"):
        if os.path.exists(os.path.join(out, done)):
            raise SystemExit(f"REFUSED: {out}/{done} exists; step 2 runs once, on a fresh step-1 folder")
    trusted = step1_trusted(out)
    for need in ("time-series-metadata.00010.instantaneous.json", "monitoring-locations.LK.json"):
        if f"raw/usgs/{need}" not in trusted:
            raise SystemExit(f"REFUSED: raw/usgs/{need} is not in step 1's provenance")
    prov: list[dict] = []
    directory = E.parse_directory(open(E.DIRECTORY, encoding="utf-8").read())
    skin = ST.load_polygons(E.POLYGONS)
    boxes = {lid: ST.bbox(p) for lid, p in skin.items()}
    ridx_url = E.REGISTRY + "registry/lakes.v1.json"
    ridx = json.loads(E.cached(out, "registry/lakes.v1.json", lambda: E.get_bytes(ridx_url), prov, ridx_url, trusted))
    reg_entries = {e["lakeId"]: e for e in ridx.get("lakes", [])}
    reg_cache: dict = {}

    def reg_geom(lid):
        if lid not in reg_cache:
            e, g = reg_entries.get(lid), None
            if e and e.get("geometry"):
                u = E.REGISTRY + f"lakes/{e['lakeKey']}/geometry.v1.analysis.geojson.gz"
                gj = json.loads(E.cached(out, f"registry/{e['lakeKey']}.analysis.geojson", lambda: E.get_bytes(u), prov, u, trusted))
                if gj.get("type") == "Feature":
                    gj = gj["geometry"]
                elif gj.get("type") == "FeatureCollection":
                    gj = {"type": "GeometryCollection", "geometries": [x["geometry"] for x in gj["features"]]}
                ps = ST._polygon_coords(gj)
                g = [[np.asarray(r, dtype=float)[:, :2] for r in poly] for poly in ps] if ps else None
            reg_cache[lid] = g
        return reg_cache[lid]

    def inside(polys, lon, lat):
        return bool(ST.polygons_contain(polys, np.array([lon]), np.array([lat]))[0])

    cells_cache: dict = {}

    def cells(lid):
        if lid not in cells_cache:
            cells_cache[lid] = int(sum(int(w["water"].sum()) for w in ST.lake_windows(skin[lid])))
        return cells_cache[lid]

    def place_here(lon, lat) -> dict:
        return place(lon, lat, boxes=boxes, outlines=skin, directory=directory, reg_geom=reg_geom, inside=inside, cells=cells)

    pres_dir = os.path.join(out, "raw", "presence")
    os.makedirs(pres_dir, exist_ok=True)

    def nights_for(key: str, fetch, tz: str) -> int:
        key = presence_key(key, tz)
        p = os.path.join(pres_dir, hashlib.sha256(key.encode()).hexdigest()[:24] + ".json")
        if os.path.exists(p):
            return len(json.load(open(p))["nights"])
        nights = sorted(d.isoformat() for d in E.nights_reported(fetch(), tz))
        json.dump({"key": key, "tz": tz, "nights": nights}, open(p, "w"))
        return len(nights)

    series = []
    # ---- USGS
    tsm = json.load(open(os.path.join(out, "raw", "usgs", "time-series-metadata.00010.instantaneous.json")))["features"]
    mls = json.load(open(os.path.join(out, "raw", "usgs", "monitoring-locations.LK.json")))["features"]
    lk = {f["id"]: f for f in mls if (f.get("properties") or {}).get("site_type_code") == "LK" and f.get("geometry")}
    win_lo, win_hi = dt.datetime(2025, 12, 1, tzinfo=dt.timezone.utc), dt.datetime(2026, 4, 30, 23, 59, 59, tzinfo=dt.timezone.utc)
    for f in tsm:
        p = f["properties"]
        if p.get("computation_period_identifier") != "Points" or p["monitoring_location_id"] not in lk:
            continue
        loc = lk[p["monitoring_location_id"]]
        lon, lat = loc["geometry"]["coordinates"][:2]
        s = {"source": "usgs", "sensor": p["monitoring_location_id"], "seriesId": f["id"], "lat": lat, "lon": lon,
             "surface": E.is_surface_series(p.get("sublocation_identifier")) and E.is_surface_series(p.get("web_description")),
             "tz": E.tz_for_site(loc["properties"].get("time_zone_abbreviation"), loc["properties"].get("uses_daylight_savings")),
             "overlap": not ((p.get("begin_utc") and E.parse_utc(p["begin_utc"]) > win_hi) or
                             (p.get("end_utc") and E.parse_utc(p["end_utc"]) < win_lo))}
        s.update(place_here(lon, lat))
        series.append(s)

    # ---- CWMS
    cat_params = {"like": ".*Temp-Water.*", "page-size": 5000}
    cat = json.loads(E.cached(out, "cwms/catalog.timeseries.temp-water.json",
                              lambda: json.dumps(cwms_all("catalog/TIMESERIES", cat_params)).encode(), prov,
                              CWMS + "catalog/TIMESERIES?" + urllib.parse.urlencode(cat_params)))
    loc_params = {"page-size": 5000}
    locs = json.loads(E.cached(out, "cwms/catalog.locations.json",
                               lambda: json.dumps([{k: e.get(k) for k in ("office", "name", "latitude", "longitude", "time-zone",
                                                                            "kind", "type", "public-name", "state")}
                                                   for e in cwms_all("catalog/LOCATIONS", loc_params)]).encode(), prov,
                               CWMS + "catalog/LOCATIONS?" + urllib.parse.urlencode(loc_params)))
    lmap = {(e["office"], e["name"]): e for e in locs}
    n_cwms_cat = len(cat)
    for e in cat:
        name, office = e["name"], e["office"]
        parts = name.split(".")
        if len(parts) < 6 or parts[1] != "Temp-Water" or parts[2] != "Inst":
            continue
        ext = (e.get("extents") or [{}])[0]
        try:
            overlap = E.parse_utc(ext["earliest-time"]) <= win_hi and E.parse_utc(ext["latest-time"]) >= win_lo
        except (KeyError, TypeError, ValueError):
            overlap = False
        if not overlap:
            continue
        locid = parts[0]
        L = lmap.get((office, locid)) or {}
        coords_from = "location"
        if L.get("latitude") is None or L.get("longitude") is None or (L.get("latitude") == 0 and L.get("longitude") == 0):
            L = lmap.get((office, locid.split("-")[0])) or {}
            coords_from = "base location"
        if L.get("latitude") is None or L.get("longitude") is None or (L.get("latitude") == 0 and L.get("longitude") == 0):
            continue                      # no coordinates: cannot be placed in any lake
        tzc = L.get("time-zone") or (lmap.get((office, locid)) or {}).get("time-zone")
        tz = tzc if tzc and tzc.upper() not in ("UTC", "GMT", "Z", "ETC/UTC", "ETC/GMT") else None
        try:
            if tz:
                ZoneInfo(tz)
        except Exception:
            tz = None
        surface = (E.is_surface_series(locid.replace(",", ".")) and E.is_surface_series(".".join(parts[3:]).replace(",", "."))
                   and not CWMS_NON_SURFACE.search(name))
        s = {"source": "cwms", "sensor": f"cwms:{office}:{name}", "seriesId": f"{office}:{name}", "office": office, "name": name,
             "lat": float(L["latitude"]), "lon": float(L["longitude"]), "coordsFrom": coords_from, "surface": surface, "tz": tz,
             "overlap": True}
        s.update(place_here(s["lon"], s["lat"]))
        series.append(s)

    # ---- presence for every series that could pass the loosest scenario
    for s in series:
        lid = s.get("near") or s.get("strict")
        s["nights"] = None
        if not lid or s.get("nearCells", s.get("strictCells", 0)) < 1 or not s["surface"] or not s["tz"]:
            continue
        if not s["overlap"]:
            s["nights"] = 0
            continue
        print(f"  presence {s['sensor']} [{lid}]", file=sys.stderr)
        if s["source"] == "usgs":
            s["nights"] = nights_for("usgs:" + s["seriesId"], lambda: E.series_presence_times(s["seriesId"]), s["tz"])
        else:
            s["nights"] = nights_for("cwms:" + s["seriesId"], lambda: cwms_presence_times(s["office"], s["name"]), s["tz"])

    n_win = len(E.window_nights())
    base_rows = None
    results = {}
    for key, sc in SCENARIOS.items():
        lakes, conflicts = select(series, sc, n_win)
        rows = E.split(lakes)
        for r in rows:
            r["sensors"] = sorted({x["sensor"] for x in lakes[r["lakeId"]]})
            r["lat"] = directory[r["lakeId"]]["lat"]
            r["pureWaterCells"] = cells(r["lakeId"])
            r["maxNightsReported"] = max(x["nights"] for x in lakes[r["lakeId"]])
            r["sources"] = sorted({x["source"] for x in lakes[r["lakeId"]]})
            r["maxDistanceOutsideM"] = max((x.get("distM") or 0.0) for x in lakes[r["lakeId"]]) if sc["near"] else 0.0
        if key == "base":
            base_rows = {r["lakeId"] for r in rows}
        scored = [r for r in rows if r["split"] == "scored"]
        results[key] = {
            "rule": sc, "eligibleLakes": len(rows), "training": len(rows) - len(scored), "scored": len(scored),
            "scoredSouthOf37N": sum(r["lat"] < 37 for r in scored), "scoredNorthOf37N": sum(r["lat"] >= 37 for r in scored),
            "sha256": E.canonical_sha256(rows), "addedVsBase": sorted({r["lakeId"] for r in rows} - (base_rows or set())),
            "removedVsBase": sorted((base_rows or set()) - {r["lakeId"] for r in rows}),
            "tzConflicts": conflicts, "lakes": rows}

    doc = {"schema": "wt-sat-1-alternatives-v1", "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "basedOn": "wt-sat-1-eligibility.json (base scenario must reproduce its sha256)", "choices": CHOICES,
           "window": {"nights": n_win, "readUtc": f"{E.READ_FROM_UTC}/{E.READ_TO_UTC}"},
           "counts": {"usgsLkSeries": sum(s["source"] == "usgs" for s in series), "cwmsTempWaterCatalog": n_cwms_cat,
                      "cwmsInstSeriesOverlappingWindowWithCoords": sum(s["source"] == "cwms" for s in series),
                      "seriesWithPresenceRead": sum(s["nights"] is not None for s in series)},
           "scenarios": results,
           "seriesNearOrInsideLakes": [{k: v for k, v in s.items()} for s in series if s.get("near") or s.get("strict")
                                       or s.get("nearWhy") not in (None, "NOT_WITHIN_1KM")],
           "requests": dict(E.STATS), "runSeconds": round(time.time() - t0, 1)}
    base_sha_step1 = json.load(open(os.path.join(out, "wt-sat-1-eligibility.json"), encoding="utf-8")).get("sha256")
    doc["baseReproducesStep1"] = base_sha_step1 == results["base"]["sha256"]
    with open(os.path.join(out, "alternatives.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    with open(os.path.join(out, "alternatives.provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(prov, fh, indent=1)
    if not doc["baseReproducesStep1"]:
        raise SystemExit(f"REFUSED: base rule here ({results['base']['sha256']}) does not reproduce step 1 ({base_sha_step1}); "
                         "the sources changed between the steps. No frozen list written; start again in a new folder.")
    frozen = results[FROZEN_RULE]
    canon = E.canonical_text(frozen["lakes"])
    assert hashlib.sha256(canon.encode("utf-8")).hexdigest() == frozen["sha256"]
    with open(os.path.join(out, "lakes.canonical.tsv"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(canon)
    lakes_doc = {
        "schema": "wt-sat-1-lakes-v1", "generatedAt": doc["generatedAt"], "rule": FROZEN_RULE, "ruleParams": SCENARIOS[FROZEN_RULE],
        "decision": FROZEN_DECISION, "ruleText": FROZEN_RULE_TEXT, "choices": {"base": E.CHOICES, "scenario": CHOICES},
        "draft": {"path": os.path.relpath(E.DRAFT, E.REPO), "sha256": E.sha256_path(E.DRAFT)},
        "inputs": {"skinTempOutlines": E.sha256_path(E.POLYGONS), "lakeDirectory": E.sha256_path(E.DIRECTORY),
                   "skinTempCode": E.sha256_path(os.path.join(E.SKIN_DIR, "skin_temp.py")),
                   "eligibilityCode": E.sha256_path(os.path.join(HERE, "wt_sat_1_eligibility.py")),
                   "alternativesCode": E.sha256_path(os.path.abspath(__file__)),
                   "registry": {"generatedAt": ridx.get("generatedAt"), "count": ridx.get("count")}},
        "window": doc["window"], "canonicalisation": E.CANONICAL_DEF.replace("lakes.base.canonical.tsv for this base rule",
                                                                           "lakes.canonical.tsv for the frozen rule"),
        "sha256": frozen["sha256"],
        "counts": {k: frozen[k] for k in ("eligibleLakes", "training", "scored", "scoredSouthOf37N", "scoredNorthOf37N")},
        "tzConflicts": frozen["tzConflicts"], "split": frozen["lakes"], "baseReproducesStep1": True,
        "rawProvenance": {"step1": E.sha256_path(os.path.join(out, "provenance.json")),
                          "step2": E.sha256_path(os.path.join(out, "alternatives.provenance.json"))},
        "rawTree": {"recipe": LEDGER.TREE_HASH, "sha256": LEDGER.sha256_tree(os.path.join(out, "raw")),
                    "files": sum(len(f) for _, _, f in os.walk(os.path.join(out, "raw")))}}
    with open(os.path.join(out, "wt-sat-1-lakes.json"), "w", encoding="utf-8") as fh:
        json.dump(lakes_doc, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    doc["manifestSha256"] = write_manifest(out)
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    doc = run(a.out)
    print(json.dumps({k: {x: v[x] for x in ("eligibleLakes", "training", "scored", "scoredSouthOf37N", "sha256", "addedVsBase")}
                      for k, v in doc["scenarios"].items()}, indent=1))
    print("frozen rule", FROZEN_RULE, "sha256", doc["scenarios"][FROZEN_RULE]["sha256"],
          "baseReproducesStep1", doc["baseReproducesStep1"], "manifest sha256", doc["manifestSha256"])
    print("runSeconds", doc["runSeconds"], "requests", doc["requests"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
