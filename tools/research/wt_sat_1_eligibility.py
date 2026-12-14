#!/usr/bin/env python3
"""WT-SAT-1 eligibility, step 1 of 2: metadata, the BASE rule and the shared logic (research only, read-only).

Step 1 of the lake-list freeze. It implements the rule as FIRST drafted (USGS LK sensors inside the outline, at least 3 pure-water
cells, at least 60% of nights), now kept as scenario "base"; where the draft was silent the most conservative reading is taken,
and every such choice is written into the output (CHOICES C1-C15, which also apply to the frozen rule). It caches the USGS
metadata that step 2 needs. The FROZEN rule is ABCD (owner decision 2026-12-14, Sector_Ops #51 comment 7712213680) and is
applied by step 2, wt_sat_1_alternatives.py, which writes the frozen lakes.canonical.tsv. Run both with the same --out.

    Eligible: every USGS continuous lake surface water-temperature sensor (parameter 00010, site type LK) that reported on at
    least 60% of nights in the past window 2025-12-01 .. 2026-04-30 AND lies in a directory lake (inside its outline) with at
    least 3 pure-water 1 km cells (jobs/lake-skin-temp `_pure_water`: centre and all four corners of the 1 km sinusoidal cell
    inside the outline). The 4 protected lakes are excluded. The unit is the lake.
    Split: sort the eligible lake ids by SHA-256 (hex) of the UTF-8 lake id; positions 0, 3, 6, ... are training, the rest scored.

What it reads (public, no credential): USGS Water Data OGC API metadata (time-series-metadata, monitoring-locations) and the
`continuous` collection for 2025-12-01T00:00Z .. 2026-04-30T23:59:59Z only (refused otherwise; any value timestamped after that
aborts the run), the public Lake Registry index + analysis outlines, and the repo's skin_temp outlines and Lake Directory.
It reads NO satellite value. Of each sensor value it uses only the timestamp and whether the value is non-null (presence): no
temperature is converted, stored, summarised or printed.

usage:
    wt_sat_1_eligibility.py run --out <dir>            # step 1: metadata + base list (lakes.base.canonical.tsv)
    wt_sat_1_alternatives.py --out <dir>               # step 2: scenarios + the frozen ABCD list (lakes.canonical.tsv)
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
SKIN_DIR = os.path.join(REPO, "jobs", "lake-skin-temp")
POLYGONS = os.path.join(REPO, "jobs", "lake-surface", "polygons.geojson.gz")
DIRECTORY = os.path.join(REPO, "Sources", "SectorEngine", "Support", "LakeDirectory.swift")
DRAFT = os.path.join(REPO, "docs", "brains", "WATER_TEMP_SAT_1_PREREGISTRATION_DRAFT.md")

SCHEMA = "wt-sat-1-eligibility-v1"
WINDOW_START = dt.date(2025, 12, 1)
WINDOW_END = dt.date(2026, 4, 30)            # inclusive: the last night is 2026-04-30 00:00-04:00 local
READ_FROM_UTC = "2025-12-01T00:00:00Z"
READ_TO_UTC = "2026-04-30T23:59:59Z"         # nothing after 2026-04-30 is ever requested
HARD_LIMIT_UTC = dt.datetime(2026, 5, 1, tzinfo=dt.timezone.utc)
NIGHT_START_H, NIGHT_END_H = 0, 4            # [00:00, 04:00) local
MIN_FRACTION_NUM, MIN_FRACTION_DEN = 3, 5    # 60 %
MIN_PURE_CELLS = 3
PROTECTED = ("Guntersville|AL", "Wheeler|AL", "Wilson|AL", "Pickwick Lake|TN")
PROTECTED_SOURCE = ("research/campaign-2026-10-22/PREREG_W2_W4.md line 14; research/band-usgs-2026-11-01/PREREGISTRATION_T1_BAND.md "
                    "line 19 and tools/t1.py line 16 (PROTECTED); docs/brains/water-temp-protected-truth/PT-L4-2026-11-23.protocol.json "
                    "lakeIds. WT-NOW-3/WT-NOW-4 preregs (research/wt-now-*/prereg) say 'No protected-lake truth is opened' without "
                    "naming them; the named list above is the one those records refer to.")

USGS = "https://api.waterdata.usgs.gov/ogcapi/v0/collections/{c}/items"
REGISTRY = "https://storage.googleapis.com/sector-lake-registry/"
ALLOWED = {"api.waterdata.usgs.gov": ("/ogcapi/v0/collections/", "/ogcapi/v1/collections/"),
           "storage.googleapis.com": ("/sector-lake-registry/",),
           "cwms-data.usace.army.mil": ("/cwms-data/catalog/", "/cwms-data/timeseries")}
USER_AGENT = "sector-research-readonly/1.0"
POLITE_DELAY_S = 0.5

# USGS site time zone (time_zone_abbreviation, uses_daylight_savings) -> IANA zone.
TZ_MAP = {("EST", "Y"): "America/New_York", ("EST", "N"): "America/Panama",
          ("CST", "Y"): "America/Chicago", ("CST", "N"): "America/Regina",
          ("MST", "Y"): "America/Denver", ("MST", "N"): "America/Phoenix",
          ("PST", "Y"): "America/Los_Angeles", ("PST", "N"): "Etc/GMT+8",
          ("AKST", "Y"): "America/Anchorage", ("HST", "N"): "Pacific/Honolulu", ("HST", "Y"): "Pacific/Honolulu",
          ("AST", "N"): "America/Puerto_Rico"}

RULE_TEXT = (
    "BASE rule, as first drafted (the freeze uses rule ABCD, wt_sat_1_alternatives.py). Eligible: every USGS continuous lake surface water-temperature sensor (parameter 00010, lake/reservoir sites) that reported on "
    "at least 60% of nights in the past window 2025-12-01 to 2026-04-30 and lies in a directory lake with at least 3 pure-water 1 km "
    "cells. Eligibility uses only that past window, never the scored months. Excluded: the 4 lakes protected by earlier tests (as "
    "listed in the WT-NOW records). One split rule (training vs scored): sort the eligible lakes by SHA-256 of their lake id; every "
    "third lake (positions 0, 3, 6, ...) is training, all others are scored. Training lakes fit the offset and tau and are never "
    "scored. (docs/brains/WATER_TEMP_SAT_1_PREREGISTRATION_DRAFT.md, section 'Lakes (frozen before scoring)')")

CHOICES = [
    "C1 Night: the night labelled D is local clock time [00:00, 04:00) on calendar date D (the draft's first scored night is "
    "'2026-12-17 00:00-04:00 local'); 04:00 itself is excluded (the narrower window). Nights in window = every D from 2025-12-01 "
    "to 2026-04-30 inclusive = 151, the same denominator for every sensor, even one that started or stopped inside the window.",
    "C2 Reported on a night = at least one non-null 00010 value of that time series timestamped inside the night. Approval status "
    "and qualifiers are not used (only presence is read).",
    "C3 60% threshold: nights_reported * 5 >= nights_in_window * 3, i.e. at least 91 of 151 (exact fraction, no rounding).",
    "C4 Lake-local time = the IANA zone mapped from the USGS site's time_zone_abbreviation + uses_daylight_savings (TZ_MAP); "
    "conversion from the UTC timestamps uses zoneinfo, so the 2026-03-08 spring-forward night has 3 real hours. A site with an "
    "unmapped zone fails (reason TZ_UNKNOWN). If a lake's eligible sensors disagree on the zone the lake is excluded (TZ_CONFLICT).",
    "C5 Continuous sensor = time-series-metadata parameter_code 00010, computation_identifier Instantaneous, "
    "computation_period_identifier Points (statistic 00011). Daily statistics are not sensors.",
    "C6 Site type: monitoring-locations site_type_code exactly 'LK' (Lake, Reservoir, Impoundment). Any agency code (USGS and "
    "cooperators served by the USGS API) counts, as the draft says 'USGS continuous ... sensor'.",
    "C7 Surface: the engine's WaterLevelService.isSurfaceSeries (bottom/hypolimnion, or a depth > 1.5 m, rejects; elevation phrases "
    "and no text accept) is applied to BOTH sublocation_identifier (the engine's OGC path) and web_description (the legacy "
    "methodDescription); the series is surface only if both pass.",
    "C8 Outline (inside): the sensor point must be strictly inside (0 m tolerance, holes respected) BOTH the skin_temp outline "
    "(jobs/lake-surface/polygons.geojson.gz, the one the satellite job reads) AND the public Lake Registry v1 analysis outline of "
    "the same lake id. A lake with no registry outline fails for its sensors (NO_REGISTRY_OUTLINE).",
    "C9 Pure-water cells: counted with skin_temp.lake_windows (its _pure_water rule) on the skin_temp outline, summed over tiles: the "
    "cells the satellite job itself will read. At least 3 required.",
    "C10 Directory lake: the outline id must equal a LakeDirectory.swift entry id 'name|state'.",
    "C11 A sensor inside two or more directory lakes' outlines is ambiguous and makes no lake eligible (SENSOR_IN_SEVERAL_LAKES); "
    "it is listed.",
    "C12 Protected: a lake whose id is one of the 4 protected ids is excluded before any sensor value is read.",
    "C13 Unit = lake: a lake is eligible once if any of its sensors (series) passes; every passing series is recorded; failing "
    "series inside the lake are listed separately.",
    "C14 Split tie-break: equal SHA-256 hex (impossible in practice) would sort by the lake id.",
    "C15 Read limit: continuous values are requested only for 2025-12-01T00:00Z .. 2026-04-30T23:59:59Z; any returned timestamp at "
    "or after 2026-05-01T00:00Z aborts the run. No VIIRS/satellite file is read.",
]

CANONICAL_DEF = ("canonical list = UTF-8 text, LF line ends, one line per eligible lake in split order (ascending SHA-256 hex of the "
                 "UTF-8 lake id): '<position>\\t<lakeId>\\t<training|scored>\\t<sensor site ids, sorted, comma-joined>\\n'. "
                 "sha256 = SHA-256 hex of exactly those bytes (the file lakes.base.canonical.tsv for this base rule; `shasum -a 256` reproduces it).")


# ------------------------------------------------------------------------------------------------------------ pure logic
_DEPTH_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(m|meters?|metres?|ft|feet|foot)\b")


def is_surface_series(method: str | None) -> bool:
    """Port of WaterLevelService.isSurfaceSeries (Swift), line for line."""
    if not method:
        return True
    m = method.lower()
    if not m:
        return True
    if "bottom" in m or "hypolimnion" in m:
        return False
    if "above ngvd" in m or "above navd" in m or "elevation" in m or "above sea level" in m or " msl" in m:
        return True
    hit = _DEPTH_RE.search(m)
    if not hit:
        return True
    value = float(hit.group(1))
    metres = value * 0.3048 if hit.group(2).startswith("f") else value
    return metres <= 1.5


def tz_for_site(abbr: str | None, dst: str | None) -> str | None:
    return TZ_MAP.get(((abbr or "").upper(), (dst or "").upper()))


def parse_utc(s: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError(f"timestamp without zone: {s}")
    return t.astimezone(dt.timezone.utc)


def night_of(t_utc: dt.datetime, tz: str) -> dt.date | None:
    """The night (date D) a UTC instant falls in, or None when outside [00:00, 04:00) local."""
    local = t_utc.astimezone(ZoneInfo(tz))
    return local.date() if NIGHT_START_H <= local.hour < NIGHT_END_H else None


def window_nights(start: dt.date = WINDOW_START, end: dt.date = WINDOW_END) -> list[dt.date]:
    return [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]


def nights_reported(times_utc, tz: str, start: dt.date = WINDOW_START, end: dt.date = WINDOW_END) -> set[dt.date]:
    out = set()
    for t in times_utc:
        d = night_of(t, tz)
        if d is not None and start <= d <= end:
            out.add(d)
    return out


def passes_fraction(n_reported: int, n_nights: int) -> bool:
    return n_reported * MIN_FRACTION_DEN >= n_nights * MIN_FRACTION_NUM


def sha256_path(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def lake_hash(lake_id: str) -> str:
    return hashlib.sha256(lake_id.encode("utf-8")).hexdigest()


def split(lake_ids) -> list[dict]:
    order = sorted(set(lake_ids), key=lambda i: (lake_hash(i), i))
    return [{"position": k, "lakeId": i, "idSha256": lake_hash(i), "split": "training" if k % 3 == 0 else "scored"}
            for k, i in enumerate(order)]


def canonical_text(rows: list[dict]) -> str:
    """rows: split() output with 'sensors' (site ids) added."""
    return "".join(f"{r['position']}\t{r['lakeId']}\t{r['split']}\t{','.join(sorted(r['sensors']))}\n" for r in rows)


def canonical_sha256(rows: list[dict]) -> str:
    return hashlib.sha256(canonical_text(rows).encode("utf-8")).hexdigest()


def parse_directory(swift_text: str) -> dict[str, dict]:
    out = {}
    for line in swift_text.splitlines():
        line = line.strip().rstrip(",")
        if line.startswith('{"name"'):
            e = json.loads(line)
            out[f"{e['name']}|{e['state']}"] = e
    return out


# ------------------------------------------------------------------------------------------------------------ fetching
def check_url(url: str) -> None:
    u = urllib.parse.urlparse(url)
    prefixes = ALLOWED.get(u.hostname or "")
    if u.scheme != "https" or not prefixes or not any(u.path.startswith(p) for p in prefixes):
        raise SystemExit(f"REFUSED: {u.scheme}://{u.hostname}{u.path} is not allowlisted")
    if "/collections/continuous/" in u.path:
        q = urllib.parse.parse_qs(u.query)
        if q.get("datetime") != [f"{READ_FROM_UTC}/{READ_TO_UTC}"]:
            raise SystemExit(f"REFUSED: continuous request outside the past window: {q.get('datetime')}")
    if u.path.startswith("/cwms-data/timeseries"):
        q = urllib.parse.parse_qs(u.query)
        if q.get("begin") != [READ_FROM_UTC] or q.get("end") != [READ_TO_UTC]:
            raise SystemExit(f"REFUSED: CWMS values request outside the past window: {q.get('begin')} {q.get('end')}")


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_CheckedRedirect)
STATS = {"requests": 0, "retries": 0}


def get_bytes(url: str, params: dict | None = None, tries: int = 8, headers: dict | None = None) -> bytes:
    full = url + ("?" + urllib.parse.urlencode(params) if params else "")
    check_url(full)
    for attempt in range(tries):
        time.sleep(POLITE_DELAY_S)
        STATS["requests"] += 1
        req = urllib.request.Request(full, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip", **(headers or {})})
        try:
            with _OPENER.open(req, timeout=300) as r:
                check_url(r.geturl())
                body = r.read()
            if body[:2] == b"\x1f\x8b":
                body = gzip.decompress(body)
            return body
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                raise
            ra = (e.headers.get("Retry-After") or "").strip() if e.headers else ""
            wait = float(min(int(ra), 900)) if ra.isdigit() else float(min(300, 15 * 2 ** attempt))
            STATS["retries"] += 1
            print(f"  HTTP {e.code}; waiting {wait:.0f}s", file=sys.stderr)
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == tries - 1:
                raise
            STATS["retries"] += 1
            print(f"  network error {e}; retrying", file=sys.stderr)
            time.sleep(min(300, 15 * 2 ** attempt))
    raise AssertionError("unreachable")


_WRITTEN: set[str] = set()   # raw files this process wrote


def cached(out: str, name: str, fetch, prov: list, url: str, trusted: dict | None = None) -> bytes:
    """Fetch once into {out}/raw/{name}. A file that already exists is used only if this process wrote it, or if its sha256
    equals the one step 1 recorded for it (trusted: 'raw/<name>' -> sha256); anything else is refused (no stale cache)."""
    path = os.path.join(out, "raw", name)
    if os.path.exists(path):
        body = open(path, "rb").read()
        rel = f"raw/{name}"
        if os.path.abspath(path) not in _WRITTEN and (trusted or {}).get(rel) != hashlib.sha256(body).hexdigest():
            raise SystemExit(f"REFUSED: {path} exists but was not written by this run or verified against step 1's provenance")
    else:
        body = fetch()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(body)
        _WRITTEN.add(os.path.abspath(path))
    prov.append({"url": url, "path": f"raw/{name}", "sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)})
    return body


def ogc_all(url: str, params: dict) -> list[dict]:
    feats, nxt, first = [], url, True
    while nxt:
        d = json.loads(get_bytes(nxt, params if first else None))
        first = False
        feats.extend(d.get("features") or [])
        links = [l["href"] for l in d.get("links", []) if l.get("rel") == "next"]
        nxt = links[0] if links else None
    return feats


def series_presence_times(series_id: str) -> list[dt.datetime]:
    """UTC timestamps of the series' non-null values in the past window. The value is checked for null only."""
    params = {"f": "json", "limit": 10000, "time_series_id": series_id, "datetime": f"{READ_FROM_UTC}/{READ_TO_UTC}",
              "properties": "time,value", "skipGeometry": "true"}
    times = []
    for f in ogc_all(USGS.format(c="continuous"), params):
        p = f.get("properties") or {}
        t = parse_utc(p["time"])
        if t >= HARD_LIMIT_UTC:
            raise SystemExit(f"ABORT: a value timestamped {t.isoformat()} (after the past window) was returned for {series_id}")
        if p.get("value") is not None and str(p.get("value")).strip() != "":
            times.append(t)
    return times


# ------------------------------------------------------------------------------------------------------------ run
def require_fresh_out(out: str) -> None:
    """A freeze run starts from an empty --out, so no cached file from an earlier run can enter the list."""
    if os.path.exists(out) and (not os.path.isdir(out) or os.listdir(out)):
        raise SystemExit(f"REFUSED: --out {out} must be a new or empty directory")


def run(out: str) -> dict:
    t0 = time.time()
    require_fresh_out(out)
    os.makedirs(out, exist_ok=True)
    sys.path.insert(0, SKIN_DIR)
    import numpy as np
    import skin_temp as ST  # noqa: E402  (geometry only: polygons, lake_windows/_pure_water)

    prov: list[dict] = []
    directory = parse_directory(open(DIRECTORY, encoding="utf-8").read())
    skin_polys = ST.load_polygons(POLYGONS)

    # 1. registry index
    ridx_url = REGISTRY + "registry/lakes.v1.json"
    ridx = json.loads(cached(out, "registry/lakes.v1.json", lambda: get_bytes(ridx_url), prov, ridx_url))
    reg_entries = {e["lakeId"]: e for e in ridx.get("lakes", [])}

    # 2. candidate series: every continuous 00010 series, then LK sites
    tsm_params = {"f": "json", "limit": 10000, "parameter_code": "00010", "computation_identifier": "Instantaneous",
                  "skipGeometry": "true",
                  "properties": "monitoring_location_id,begin_utc,end_utc,sublocation_identifier,web_description,primary,"
                                "computation_period_identifier,statistic_id,computation_identifier,parameter_code"}
    tsm_url = USGS.format(c="time-series-metadata")
    tsm = json.loads(cached(out, "usgs/time-series-metadata.00010.instantaneous.json",
                            lambda: json.dumps({"features": ogc_all(tsm_url, tsm_params)}).encode(), prov,
                            tsm_url + "?" + urllib.parse.urlencode(tsm_params)))["features"]
    ml_params = {"f": "json", "limit": 10000, "site_type_code": "LK",
                 "properties": "id,site_type_code,time_zone_abbreviation,uses_daylight_savings,monitoring_location_name"}
    ml_url = USGS.format(c="monitoring-locations")
    mls = json.loads(cached(out, "usgs/monitoring-locations.LK.json",
                            lambda: json.dumps({"features": ogc_all(ml_url, ml_params)}).encode(), prov,
                            ml_url + "?" + urllib.parse.urlencode(ml_params)))["features"]
    lk = {f["id"]: f for f in mls if (f.get("properties") or {}).get("site_type_code") == "LK" and f.get("geometry")}

    reasons: dict[str, int] = {}
    series_rows: list[dict] = []

    def fail(row: dict, reason: str) -> None:
        row["result"] = reason
        reasons[reason] = reasons.get(reason, 0) + 1

    candidates = []
    n_continuous = 0
    for f in tsm:
        p = f["properties"]
        if p.get("parameter_code") not in (None, "00010") or p.get("computation_period_identifier") != "Points":
            continue
        n_continuous += 1
        site = p["monitoring_location_id"]
        if site in lk:
            candidates.append((f["id"], p))

    # registry outlines are fetched lazily, only for lakes that contain a candidate
    reg_geom_cache: dict[str, dict | None] = {}

    def reg_geom(lake_id: str):
        if lake_id in reg_geom_cache:
            return reg_geom_cache[lake_id]
        e = reg_entries.get(lake_id)
        g = None
        if e and e.get("geometry"):
            key = e.get("lakeKey")
            u = REGISTRY + f"lakes/{key}/geometry.v1.analysis.geojson.gz"
            body = cached(out, f"registry/{key}.analysis.geojson", lambda: get_bytes(u), prov, u)
            gj = json.loads(body)
            if gj.get("type") == "FeatureCollection":
                gj = {"type": "GeometryCollection", "geometries": [x["geometry"] for x in gj["features"]]}
            elif gj.get("type") == "Feature":
                gj = gj["geometry"]
            polys = ST._polygon_coords(gj)
            g = [[np.asarray(r, dtype=float)[:, :2] for r in poly] for poly in polys] if polys else None
        reg_geom_cache[lake_id] = g
        return g

    def inside(polys, lon, lat) -> bool:
        return bool(ST.polygons_contain(polys, np.array([lon]), np.array([lat]))[0])

    # skin outlines: bbox prefilter
    boxes = {lid: ST.bbox(p) for lid, p in skin_polys.items()}
    cells_cache: dict[str, int] = {}

    def pure_cells(lake_id: str) -> int:
        if lake_id not in cells_cache:
            cells_cache[lake_id] = int(sum(int(w["water"].sum()) for w in ST.lake_windows(skin_polys[lake_id])))
        return cells_cache[lake_id]

    lake_series: dict[str, list[dict]] = {}
    for sid, p in candidates:
        site = p["monitoring_location_id"]
        loc = lk[site]
        lon, lat = loc["geometry"]["coordinates"][:2]
        row = {"seriesId": sid, "site": site, "name": loc["properties"].get("monitoring_location_name"), "lat": lat, "lon": lon,
               "sublocation": p.get("sublocation_identifier"), "webDescription": p.get("web_description"),
               "primary": p.get("primary"), "beginUtc": p.get("begin_utc"), "endUtc": p.get("end_utc")}
        series_rows.append(row)
        hits = [lid for lid, (w, s, e, n) in boxes.items() if w <= lon <= e and s <= lat <= n and inside(skin_polys[lid], lon, lat)]
        row["skinOutlineLakes"] = hits
        if not hits:
            fail(row, "NOT_IN_ANY_OUTLINE")
            continue
        if len(hits) > 1:
            fail(row, "SENSOR_IN_SEVERAL_LAKES")
            continue
        lid = hits[0]
        row["lakeId"] = lid
        if lid not in directory:
            fail(row, "OUTLINE_NOT_A_DIRECTORY_LAKE")
            continue
        if lid in PROTECTED:
            fail(row, "PROTECTED_LAKE")
            continue
        g = reg_geom(lid)
        if g is None:
            fail(row, "NO_REGISTRY_OUTLINE")
            continue
        if not inside(g, lon, lat):
            fail(row, "OUTSIDE_REGISTRY_OUTLINE")
            continue
        row["pureWaterCells"] = pure_cells(lid)
        if row["pureWaterCells"] < MIN_PURE_CELLS:
            fail(row, "FEWER_THAN_3_PURE_WATER_CELLS")
            continue
        if not (is_surface_series(p.get("sublocation_identifier")) and is_surface_series(p.get("web_description"))):
            fail(row, "NOT_SURFACE")
            continue
        tz = tz_for_site(loc["properties"].get("time_zone_abbreviation"), loc["properties"].get("uses_daylight_savings"))
        row["tz"] = tz
        row["tzUsgs"] = [loc["properties"].get("time_zone_abbreviation"), loc["properties"].get("uses_daylight_savings")]
        if tz is None:
            fail(row, "TZ_UNKNOWN")
            continue
        b, e = p.get("begin_utc"), p.get("end_utc")
        if (b and parse_utc(b) > dt.datetime(2026, 4, 30, 23, 59, 59, tzinfo=dt.timezone.utc)) or \
           (e and parse_utc(e) < dt.datetime(2025, 12, 1, tzinfo=dt.timezone.utc)):
            row["nightsReported"], row["nightsInWindow"] = 0, len(window_nights())
            fail(row, "UNDER_60PCT_NIGHTS")
            row["note"] = "metadata period does not overlap the window; no values requested"
            continue
        print(f"  values (presence) {site} {sid} [{lid}]", file=sys.stderr)
        times = series_presence_times(sid)
        nights = nights_reported(times, tz)
        row["nightsReported"], row["nightsInWindow"] = len(nights), len(window_nights())
        if not passes_fraction(len(nights), len(window_nights())):
            fail(row, "UNDER_60PCT_NIGHTS")
            continue
        row["result"] = "PASS"
        lake_series.setdefault(lid, []).append(row)

    # lakes
    lakes, tz_conflicts = {}, []
    for lid, rows in lake_series.items():
        zones = sorted({r["tz"] for r in rows})
        if len(zones) > 1:
            tz_conflicts.append({"lakeId": lid, "zones": zones})
            continue
        lakes[lid] = {"lakeId": lid, "timeZone": zones[0], "pureWaterCells": rows[0]["pureWaterCells"],
                      "sensors": [{"site": r["site"], "seriesId": r["seriesId"], "name": r["name"], "primary": r["primary"],
                                   "sublocation": r["sublocation"], "webDescription": r["webDescription"],
                                   "nightsReported": r["nightsReported"], "nightsInWindow": r["nightsInWindow"]}
                                  for r in sorted(rows, key=lambda r: (r["site"], r["seriesId"]))],
                      "otherSeriesInLake": sorted(
                          [{"site": r["site"], "seriesId": r["seriesId"], "result": r["result"]}
                           for r in series_rows if r.get("lakeId") == lid and r.get("result") != "PASS"],
                          key=lambda x: (x["site"], x["seriesId"]))}
    rows = split(lakes)
    for r in rows:
        r["sensors"] = sorted({s["site"] for s in lakes[r["lakeId"]]["sensors"]})
    canon = canonical_text(rows)
    sha = canonical_sha256(rows)
    with open(os.path.join(out, "lakes.base.canonical.tsv"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(canon)

    doc = {
        "schema": SCHEMA,
        "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "draft": {"path": os.path.relpath(DRAFT, REPO), "sha256": hashlib.sha256(open(DRAFT, "rb").read()).hexdigest()},
        "ruleText": RULE_TEXT,
        "choices": CHOICES,
        "protectedLakes": list(PROTECTED), "protectedSource": PROTECTED_SOURCE,
        "window": {"firstNight": WINDOW_START.isoformat(), "lastNight": WINDOW_END.isoformat(),
                   "nights": len(window_nights()), "nightLocal": "[00:00, 04:00)",
                   "minNights": next(n for n in range(len(window_nights()) + 1) if passes_fraction(n, len(window_nights()))),
                   "readUtc": f"{READ_FROM_UTC}/{READ_TO_UTC}"},
        "inputs": {"skinTempOutlines": {"path": os.path.relpath(POLYGONS, REPO),
                                        "sha256": hashlib.sha256(open(POLYGONS, "rb").read()).hexdigest(),
                                        "lakes": len(skin_polys)},
                   "lakeDirectory": {"path": os.path.relpath(DIRECTORY, REPO),
                                     "sha256": hashlib.sha256(open(DIRECTORY, "rb").read()).hexdigest(),
                                     "lakes": len(directory)},
                   "skinTempCode": {"path": "jobs/lake-skin-temp/skin_temp.py",
                                    "sha256": hashlib.sha256(open(os.path.join(SKIN_DIR, "skin_temp.py"), "rb").read()).hexdigest()},
                   "registry": {"generatedAt": ridx.get("generatedAt"), "count": ridx.get("count")}},
        "canonicalisation": CANONICAL_DEF,
        "sha256": sha,
        "counts": {"continuous00010SeriesNational": n_continuous, "candidateSeriesAtLKSites": len(candidates),
                   "candidateSites": len({p["monitoring_location_id"] for _, p in candidates}),
                   "seriesByResult": dict(sorted({**reasons, "PASS": sum(len(v) for v in lake_series.values())}.items())),
                   "eligibleLakes": len(rows), "training": sum(r["split"] == "training" for r in rows),
                   "scored": sum(r["split"] == "scored" for r in rows)},
        "tzConflicts": tz_conflicts,
        "split": rows,
        "lakes": [lakes[r["lakeId"]] for r in rows],
        "seriesConsideredInsideOutlines": [r for r in series_rows if r.get("skinOutlineLakes")],
        "requests": dict(STATS),
        "runSeconds": round(time.time() - t0, 1),
    }
    with open(os.path.join(out, "wt-sat-1-eligibility.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    with open(os.path.join(out, "provenance.json"), "w", encoding="utf-8") as fh:
        json.dump(prov, fh, indent=1)
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    doc = run(a.out)
    print(json.dumps({"sha256": doc["sha256"], "counts": doc["counts"], "runSeconds": doc["runSeconds"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
