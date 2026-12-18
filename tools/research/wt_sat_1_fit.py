#!/usr/bin/env python3
"""WT-SAT-1 offset and tau fit (research only). Implements the "Training (before freezing)" section of
docs/brains/WATER_TEMP_SAT_1_PREREGISTRATION_DRAFT.md as merged in Sector_Engine #292, with every rule marked
"(choice, for Michael's sign-off at freeze)" in that draft, and the Arms (S) and Truth sections it refers to. S's 0 C floor was added 2026-12-17.

Training lakes only. Every step takes the frozen lake list (lakes.canonical.tsv, verified against the sha256 given on the
command line) and uses only the lakes whose split is "training"; any input that names another lake is refused, so no
scored lake's data is read. Nights are 2018-01-01 .. 2025-12-31 (local dates) only.

Steps (separate subcommands, so each can be reviewed and run on its own; every output is write-once):

  1. Satellite backfill (NOT this tool): the Sector Pulse job `wt-sat-1-viirs-backfill` on the Mac mini (Michael, chat
     2026-12-15), hourly, downloading only in :00-:35 UTC, with his Earthdata login from the Keychain:
         skin_temp.py --out {out} --archive {data}/archive --cache {data}/cache --start 2018-01-01 --end 2025-12-31 \\
             --lakes "<the 5 training lake ids, comma-separated, in list order>" --min-pixels 1 --stop-at-minute 35
     (it redoes only nights not yet complete, so it resumes every hour; every option that shapes a reading at its default;
     --stop-at-minute is operational and changes no reading or archive rule.)
  1b. snapshot-archive  a read-only copy of the job's archive into the research folder, file by file with sha256 checks,
                    refusing a reading of any non-training lake and a source that changed during the copy. The fit reads the
                    snapshot, never the live job folder, so an hourly run cannot change the fit's input while it runs (which
                    would end the one fit as FIT_CRASHED). Take it outside :00-:35 UTC.
  2. fetch-truth    training lakes' sensor values (USGS OGC continuous / USACE CWMS) for 2018-2025; keeps only the values
                    timestamped inside a local night [00:00, 04:00).
  3. fetch-forcing  Open-Meteo archive daily forcing at each training lake's LakeDirectory point, 2017-11-16 .. 2025-12-31
                    (46 days of model spin-up before the first night, as the protected-truth protocols use).
  4. fit            offset (median of satellite - truth on pass nights), then tau on the grid 0.5 .. 60 d by pair-weighted
                    MAE of S (never below 0 C) with the 10-night publication delay; minimums; status; hashes of every input; how complete the
                    satellite backfill was (backfillComplete, per-product and per-lake coverage). Exit code 3 unless OK.

One fit, final (Michael, chat 2026-12-15, Sector_Ops #51 comment 7722633909; a failed fit is final too, 7723525726): `fit`
runs once, on the backfill as it stands on 2026-12-22, and computes values whatever its completeness (which it records).
It refuses unless the draft's frozen list sha256 is filled in and equals --list-sha256, the freeze folder's
lakes.canonical.tsv is --list byte for byte, the freeze folder (symlinks resolved) sits in .../water-temperature/wt-sat-1,
--out is outside the fit folder, and the fixed fit folder next to the freeze folder (water-temperature/wt-sat-1/fit) is
absent or empty. It hashes the truth, forcing and archive folders before reading them. Right before computing it creates
FIT_STARTED.json there exclusively. Then, in this order: fit.json (the result) in the fit folder, FIT_FINAL.json, and the
--out copy last, each created exclusively. FIT_FINAL.json's status is terminal:
  FITTED       values frozen;
  FIT_FAILED   a minimum is not met (final, "fit failed", 7723525726);
  FIT_CRASHED  anything raised after the claim (an error, a refusal, KeyboardInterrupt), or an input folder's hash changed
               during the fit. Final like FIT_FAILED; the exception is re-raised.
A kill or power loss after the claim leaves FIT_STARTED.json with no FIT_FINAL.json; that is treated as FIT_CRASHED and is
terminal too (the fit folder is not empty, so a second fit is refused).
A second fit, for any --out, is refused while the fit folder holds anything.

What the tool does not enforce (a convention backed by the Sector_Ops #51 record): deleting the fit folder, or copying the
freeze folder elsewhere, would let the tool run again. The procedure is that FIT_STARTED.json's sha256 is posted on #51 before
any result is read, so a deleted or replaced start is visible against that post.

usage:
    wt_sat_1_fit.py snapshot-archive --list L --list-sha256 H --from <job data>/archive --out <dir>/skin-archive
    wt_sat_1_fit.py fetch-truth   --list L --list-sha256 H --freeze-dir F --out <dir>/truth
    wt_sat_1_fit.py fetch-forcing --list L --list-sha256 H --out <dir>/forcing
    wt_sat_1_fit.py fit           --list L --list-sha256 H --freeze-dir F --truth <dir>/truth --forcing <dir>/forcing \\
                                  --archive <dir>/skin-archive --out <dir>/fit.json
"""
from __future__ import annotations

import argparse
import ast
import bisect
import datetime as dt
import gzip
import hashlib
import http.client
import inspect
import json
import math
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import discovery  # noqa: E402  (the research re-implementation of production M0)
import protocol_run_ledger as LEDGER  # noqa: E402  (sha256-tree-v1)
import wt_sat_1_alternatives as A  # noqa: E402
import wt_sat_1_eligibility as E  # noqa: E402

SCHEMA = "wt-sat-1-fit-v1"
DRAFT = E.DRAFT
FIT_FIRST, FIT_LAST = dt.date(2018, 1, 1), dt.date(2025, 12, 31)
READ_FROM_UTC, READ_TO_UTC = "2018-01-01T00:00:00Z", "2025-12-31T23:59:59Z"
READ_LIMIT_UTC = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
# The USGS continuous API answers at most 3 years per request: one request per UTC calendar year, together exactly 2018-2025.
# One request (plus its pages) per calendar year, for USGS and CWMS alike: CWMS answers one 8-year request with HTTP 408
# (Sector_Ops #51 7783993704), and the USGS API allows at most 3 years per request.
YEAR_WINDOWS = [(f"{y}-01-01T00:00:00Z", f"{y}-12-31T23:59:59Z") for y in range(FIT_FIRST.year, FIT_LAST.year + 1)]
USGS_WINDOWS = YEAR_WINDOWS
SPIN_UP_DAYS = 46
FORCING_START, FORCING_END = FIT_FIRST - dt.timedelta(days=SPIN_UP_DAYS), FIT_LAST
FORCING_DAILY = "temperature_2m_mean,shortwave_radiation_sum,wind_speed_10m_mean,relative_humidity_2m_mean"
NIGHT_START_H, NIGHT_END_H = 0, 4
MIN_VALUES_PER_SERIES_NIGHT = 3
PUBLICATION_DELAY_NIGHTS = 10
S_FLOOR_C = 0.0                                                 # S never below 0 C (the draft, Arms, S)
TAU_GRID = [round(0.5 * k, 1) for k in range(1, 121)]          # 0.5, 1.0, ..., 60.0 days
MIN_PASS_PAIRS, MIN_PASS_LAKES, MIN_PASS_PER_LAKE, MIN_TAU_PAIRS = 200, 3, 20, 1000
REQUIRED_MIN_PIXELS = 1
REQUIRED_CLOUD_BUFFER_PX = 2                                    # skin_temp.py's default ("every other option at its default")
REQUIRED_PRODUCTS = {"VNP21A1N", "VJ121A1N", "VJ221A1N"}         # skin_temp.py's DEFAULT_PRODUCTS
USGS_ACCEPTED_APPROVAL = {"provisional", "approved"}
CWMS_BAD_QUALITY_BITS = 4 | 16                                  # MISSING, REJECTED

OPEN_METEO = "https://archive-api.open-meteo.com/v1/archive"
USGS_CONTINUOUS = "https://api.waterdata.usgs.gov/ogcapi/v0/collections/continuous/items"
CWMS_TIMESERIES = "https://cwms-data.usace.army.mil/cwms-data/timeseries"
ALLOWED = {"api.waterdata.usgs.gov": ("/ogcapi/v0/collections/continuous/", "/ogcapi/v1/collections/continuous/"),
           "cwms-data.usace.army.mil": ("/cwms-data/timeseries",), "archive-api.open-meteo.com": ("/v1/archive",)}
SKIN_TEMP = os.path.join(E.SKIN_DIR, "skin_temp.py")
FIT_DIR_NAME, FIT_STARTED, FIT_FINAL, FIT_COPY = "fit", "FIT_STARTED.json", "FIT_FINAL.json", "fit.json"
DRAFT_LIST_SHA = re.compile(r"`sha256: ([0-9a-f]{64})` \(of `lakes\.canonical\.tsv`\)")
USER_AGENT = "sector-research-readonly/1.0"


class Refusal(SystemExit):
    pass


def refuse(msg: str) -> None:
    raise Refusal(f"REFUSED: {msg}")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: str) -> str:
    with open(path, "rb") as fh:
        return sha256_bytes(fh.read())


def key_file(key: str) -> str:
    return sha256_bytes(key.encode("utf-8"))[:24] + ".json"


def in_fit_window(d: dt.date) -> bool:
    return FIT_FIRST <= d <= FIT_LAST


# ------------------------------------------------------------------------------------------------ frozen list
def load_list(path: str, expected_sha256: str) -> list[dict]:
    """The frozen list, verified byte-for-byte. Rows: position, lakeId, split, sensors."""
    body = open(path, "rb").read()
    if sha256_bytes(body) != expected_sha256:
        refuse(f"{path} sha256 {sha256_bytes(body)} is not the frozen {expected_sha256}")
    rows = []
    for line in body.decode("utf-8").splitlines():
        pos, lake, split, sensors = line.split("\t")
        if split not in ("training", "scored"):
            refuse(f"bad split {split!r} in {path}")
        rows.append({"position": int(pos), "lakeId": lake, "split": split, "sensors": sensors.split(",") if sensors else []})
    return rows


def draft_list_sha256(draft: str | None = None) -> str:
    """The frozen list sha256 committed in the draft's Frozen values. Refuses while it is still a placeholder."""
    found = DRAFT_LIST_SHA.findall(open(draft or DRAFT, encoding="utf-8").read())
    if len(found) != 1:
        refuse("the draft has no frozen list sha256 (`sha256: <hex>` (of `lakes.canonical.tsv`)) yet; the fit waits for it")
    return found[0]


def require_draft_list_sha(list_sha: str, draft: str | None = None) -> None:
    frozen = draft_list_sha256(draft)
    if list_sha != frozen:
        refuse(f"--list-sha256 {list_sha} is not the draft's frozen list sha256 {frozen}")


def require_freeze_list(freeze_dir: str, list_path: str) -> None:
    """The freeze folder's lakes.canonical.tsv must be the --list file, byte for byte."""
    frozen = os.path.join(freeze_dir, "lakes.canonical.tsv")
    if not os.path.isfile(frozen) or open(frozen, "rb").read() != open(list_path, "rb").read():
        refuse(f"{frozen} is not byte-for-byte the --list file {list_path}")


def training_lakes(rows: list[dict]) -> list[str]:
    return [r["lakeId"] for r in rows if r["split"] == "training"]


def require_training(lake_id: str, training: set, what: str) -> None:
    if lake_id not in training:
        refuse(f"{what} names {lake_id!r}, which is not a training lake of the frozen list (scored lakes are never read)")


def manifest_sha(freeze_dir: str, rel: str) -> str:
    """The sha256 the freeze folder's MANIFEST.sha256 records for one file, checked against the file on disk."""
    mf = os.path.join(freeze_dir, "MANIFEST.sha256")
    entries = {}
    for line in open(mf, encoding="utf-8"):
        sha, name = line.rstrip("\n").split("  ", 1)
        entries[name] = sha
    if rel not in entries:
        refuse(f"{rel} is not in {mf}")
    if sha256_file(os.path.join(freeze_dir, rel)) != entries[rel]:
        refuse(f"{freeze_dir}/{rel} does not match its MANIFEST.sha256 entry")
    return entries[rel]


def training_series(freeze_dir: str, rows: list[dict], list_sha: str) -> dict[str, list[dict]]:
    """Training lake -> the sensor series that passed the frozen rule, re-derived from the freeze folder's alternatives.json
    with the same select() and checked against the list's sensor ids (the list names sites; truth needs series)."""
    if manifest_sha(freeze_dir, "lakes.canonical.tsv") != list_sha:
        refuse(f"the list in {freeze_dir} is not the frozen list {list_sha}")
    manifest_sha(freeze_dir, "alternatives.json")
    doc = json.load(open(os.path.join(freeze_dir, "alternatives.json"), encoding="utf-8"))
    lakes, _ = A.select(doc["seriesNearOrInsideLakes"], A.SCENARIOS[A.FROZEN_RULE], len(E.window_nights()))
    out = {}
    for r in rows:
        if r["split"] != "training":
            continue
        ss = lakes.get(r["lakeId"]) or []
        if sorted({s["sensor"] for s in ss}) != sorted(r["sensors"]):
            refuse(f"{r['lakeId']}: series in alternatives.json do not match the list's sensors")
        out[r["lakeId"]] = [{k: s.get(k) for k in ("source", "sensor", "seriesId", "office", "name", "tz")} for s in ss]
    return out


# ------------------------------------------------------------------------------------------------ time
def parse_utc(s: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError(f"timestamp without zone: {s}")
    return t.astimezone(dt.timezone.utc)


def local_night(t_utc: dt.datetime, tz: str) -> dt.date | None:
    """The night D a UTC instant belongs to: local clock [00:00, 04:00) on date D, else None."""
    local = t_utc.astimezone(ZoneInfo(tz))
    return local.date() if NIGHT_START_H <= local.hour < NIGHT_END_H else None


def reading_civil_time(archive_date: dt.date, view_h: float, lon: float, tz: str) -> dt.datetime:
    """Draft, Arms S, "Night of a reading" (choice): archive date D is the local solar date of the pass; civil time = D +
    view hours of local solar time, minus longitude/15 h to UTC, then the lake's zone (DST via zoneinfo)."""
    solar = dt.datetime.combine(archive_date, dt.time(0), tzinfo=dt.timezone.utc) + dt.timedelta(hours=view_h)
    return (solar - dt.timedelta(hours=lon / 15.0)).astimezone(ZoneInfo(tz))


def reading_night(archive_date: dt.date, view_h: float | None, lon: float, tz: str) -> dt.date:
    if view_h is None:
        return archive_date                          # draft: a reading with no view time is filed under night D
    return reading_civil_time(archive_date, view_h, lon, tz).date()


# ------------------------------------------------------------------------------------------------ truth
def is_revised(series: dict) -> bool:
    """Draft, Truth: a CWMS series is revised if its version (text after the last '.') ends in -rev; USGS counts as revised."""
    if series["source"] == "usgs":
        return True
    return (series.get("name") or series["seriesId"]).rsplit(".", 1)[-1].endswith("-rev")


def series_night_values(values: list[tuple[dt.datetime, float]], tz: str) -> dict[dt.date, float]:
    """One series: night D -> median of its values in local [00:00, 04:00) on D, needing at least 3 values."""
    by_night: dict[dt.date, list[float]] = {}
    for t, v in values:
        d = local_night(t, tz)
        if d is not None and in_fit_window(d):
            by_night.setdefault(d, []).append(v)
    return {d: statistics.median(vs) for d, vs in by_night.items() if len(vs) >= MIN_VALUES_PER_SERIES_NIGHT}


def lake_truth(series: list[dict]) -> dict[dt.date, float]:
    """series: [{source, seriesId, name, tz, values: [(utc, C)]}] of one lake. Revised series when present, else raw;
    the lake's night = median across the series that have a value that night (even count: mean of the middle two)."""
    use = [s for s in series if is_revised(s)] or list(series)
    nightly = [series_night_values(s["values"], s["tz"]) for s in use]
    nights = sorted({d for n in nightly for d in n})
    return {d: statistics.median([n[d] for n in nightly if d in n]) for d in nights}


# ------------------------------------------------------------------------------------------------ satellite
def skin_temp_defaults(path: str = SKIN_TEMP) -> dict:
    """The archive `rules` skin_temp.py writes when run with --min-pixels 1 and every other option at its default, and its
    default products, read from its source (skin_temp imports numpy, which CI does not have)."""
    tree = ast.parse(open(path, encoding="utf-8").read())
    consts, defaults, rules = {}, {}, None
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            t, v = node.targets[0], node.value
            pairs = ([(t, v)] if isinstance(t, ast.Name) else
                     list(zip(t.elts, v.elts)) if isinstance(t, ast.Tuple) and isinstance(v, ast.Tuple) else [])
            for name, val in pairs:
                try:
                    if isinstance(name, ast.Name):
                        consts[name.id] = ast.literal_eval(val)
                except ValueError:
                    pass
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_argument"
                and node.args and isinstance(node.args[0], ast.Constant)):
            for kw in node.keywords:
                if kw.arg == "default":
                    try:
                        defaults[node.args[0].value] = ast.literal_eval(kw.value)
                    except ValueError:
                        pass
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value == "rules" and isinstance(v, ast.Dict):
                    rules = v
    if rules is None or "LST_VALID_MIN" not in consts or "DEFAULT_PRODUCTS" not in consts:
        refuse(f"{path}: cannot read its archive rules")
    expected = {}
    args = {"cloud_buffer_px": "--cloud-buffer-px", "min_pixels": "--min-pixels"}
    for k, v in zip(rules.keys, rules.values):
        if isinstance(v, ast.Constant):
            expected[k.value] = v.value
        elif isinstance(v, ast.Name):
            expected[k.value] = consts[v.id]
        elif isinstance(v, ast.Attribute) and v.attr in args and args[v.attr] in defaults:
            expected[k.value] = defaults[args[v.attr]]
        else:
            refuse(f"{path}: archive rule {k.value!r} is not a constant or a default option")
    expected["minPixels"] = REQUIRED_MIN_PIXELS
    return {"rules": expected, "products": list(consts["DEFAULT_PRODUCTS"])}


def load_archive(archive: str, training: set, lon: dict, tz: dict) -> tuple[dict, dict]:
    """skin_temp archive -> {lake: {night: (civil datetime or None, skin C)}} after the product choice, plus coverage.
    Refuses: a file dated outside 2018-2025, rules.minPixels != 1, rules.cloudBufferPx != 2, any other archive rule that is
    not skin_temp.py's default, two files for one date, any reading of a lake that is not a training lake.
    Coverage: per product the dates archived complete / archived not complete / missing; per lake the dates with any record
    and the nights with a chosen reading; backfillComplete = every 2018-2025 date archived with every product complete."""
    want = skin_temp_defaults()
    raw: dict[str, dict[dt.date, list]] = {}
    complete_dates: dict[str, set] = {p: set() for p in sorted(REQUIRED_PRODUCTS)}
    lake_dates: dict[str, set] = {lake: set() for lake in training}
    present: set[dt.date] = set()
    recorded: set[str] = set()                       # lakes with a record of any status (a cloudy night has one too)
    cov = {"files": 0, "productsComplete": {}, "productsIncomplete": {}, "productsSearchFailed": {},
           "productsWithFailedTiles": {}, "readingsOk": 0, "readingsNightOutsideWindow": 0,
           "readingsNoViewTime": 0}
    for dirpath, dirnames, filenames in os.walk(archive):
        dirnames.sort()
        for f in sorted(filenames):
            if not f.endswith(".json") or f.startswith("."):
                continue
            path = os.path.join(dirpath, f)
            try:
                day = dt.date.fromisoformat(f[:-5])
            except ValueError:
                refuse(f"{path}: not a skin_temp archive file name")
            if not in_fit_window(day):
                refuse(f"{path}: archive date {day} is outside 2018-01-01..2025-12-31")
            doc = json.load(open(path, encoding="utf-8"))
            mp = (doc.get("rules") or {}).get("minPixels")
            if mp != REQUIRED_MIN_PIXELS:
                refuse(f"{path}: rules.minPixels is {mp!r}, WT-SAT-1 needs {REQUIRED_MIN_PIXELS}")
            cb = (doc.get("rules") or {}).get("cloudBufferPx")
            if cb != REQUIRED_CLOUD_BUFFER_PX:
                refuse(f"{path}: rules.cloudBufferPx is {cb!r}, WT-SAT-1 needs the default {REQUIRED_CLOUD_BUFFER_PX}")
            rules = doc.get("rules") or {}
            if rules != want["rules"]:
                bad = sorted(k for k in set(rules) | set(want["rules"]) if rules.get(k) != want["rules"].get(k))
                refuse(f"{path}: archive rules {bad} are not skin_temp.py's defaults (WT-SAT-1: every option at its default "
                       f"except --min-pixels 1)")
            if set(doc.get("products") or {}) != REQUIRED_PRODUCTS:
                refuse(f"{path}: products are {sorted(doc.get('products') or {})}, WT-SAT-1 needs {sorted(REQUIRED_PRODUCTS)}")
            if doc.get("date") != day.isoformat():
                refuse(f"{path}: its date field {doc.get('date')!r} does not match the file name")
            if day in present:
                refuse(f"{path}: a second archive file for {day}")
            present.add(day)
            cov["files"] += 1
            for p, info in (doc.get("products") or {}).items():
                k = "productsComplete" if info.get("complete") else "productsIncomplete"
                cov[k][p] = cov[k].get(p, 0) + 1
                if info.get("complete"):
                    complete_dates[p].add(day)
                if info.get("searchFailed"):
                    cov["productsSearchFailed"][p] = cov["productsSearchFailed"].get(p, 0) + 1
                if info.get("failedTiles"):
                    cov["productsWithFailedTiles"][p] = cov["productsWithFailedTiles"].get(p, 0) + 1
            for r in doc.get("readings") or []:
                require_training(r.get("lakeId"), training, f"{path}")
                recorded.add(r["lakeId"])
                lake_dates[r["lakeId"]].add(day)
                if r.get("status") != "OK":
                    continue
                lake = r["lakeId"]
                vh = r.get("viewTimeLocalSolarH")
                if vh is None:
                    cov["readingsNoViewTime"] += 1
                night = reading_night(day, vh, lon[lake], tz[lake]) if lake in tz else day
                if not in_fit_window(night):
                    cov["readingsNightOutsideWindow"] += 1
                    continue
                if not math.isfinite(float(r["skinTempK"])):     # s_value's max() would turn a NaN into the floor
                    refuse(f"{day.isoformat()}: {lake} has an OK reading whose skinTempK is not finite")
                civil = reading_civil_time(day, vh, lon[lake], tz[lake]) if (vh is not None and lake in tz) else None
                raw.setdefault(lake, {}).setdefault(night, []).append((civil, float(r["skinTempK"]) - 273.15))
                cov["readingsOk"] += 1
    # skin_temp writes no file for a night on which no tile loaded, so a missing night is either not attempted or had no data.
    expected = [FIT_FIRST + dt.timedelta(days=k) for k in range((FIT_LAST - FIT_FIRST).days + 1)]
    missing = [n.isoformat() for n in expected if n not in present]
    sat = {lake: {n: choose_reading(rs) for n, rs in nights.items()} for lake, nights in raw.items()}
    cov.update({"nightsExpected": len(expected), "nightsPresent": len(present), "nightsMissing": len(missing),
                "missingNights": missing, "lakesWithoutRecords": sorted(training - recorded),
                "perProduct": {p: {"datesComplete": len(ds), "datesArchivedNotComplete": len(present - ds),
                                   "datesMissing": len(missing)} for p, ds in complete_dates.items()},
                "perLake": {lake: {"datesWithAnyRecord": len(lake_dates[lake]),
                                   "nightsWithChosenReading": len(sat.get(lake, {}))} for lake in sorted(training)},
                "backfillComplete": not missing and all(len(ds) == len(expected) for ds in complete_dates.values())})
    return sat, cov


def choose_reading(readings: list[tuple]) -> float:
    """Several OK products on one night: the newest (latest view time); equal view times averaged. Readings without a view
    time are used only when none of that night's readings has one (then averaged)."""
    timed = [r for r in readings if r[0] is not None]
    if not timed:
        return statistics.fmean(v for _, v in readings)
    latest = max(t for t, _ in timed)
    return statistics.fmean(v for t, v in timed if t == latest)


# ------------------------------------------------------------------------------------------------ M0
def m0_source_sha() -> str:
    return sha256_bytes((inspect.getsource(discovery.m0_daily) + inspect.getsource(discovery.m0_for_date)).encode())


def lake_m0(forcing_doc: dict) -> dict[dt.date, float]:
    forc = discovery.m0_daily(forcing_doc["daily"])
    out = {}
    d = FIT_FIRST
    while d <= FIT_LAST:
        m = discovery.m0_for_date(forc, d.isoformat())
        if m is not None:
            out[d] = m
        d += dt.timedelta(days=1)
    return out


# ------------------------------------------------------------------------------------------------ fit (pure)
def mae(errors: list[float]) -> float:
    return sum(abs(e) for e in errors) / len(errors)


def s_value(m: float, sat: float, offset: float, age: int, tau: float) -> float:
    """The nudge, never below S_FLOOR_C: over ice the satellite sees the ice surface, which can be far below freezing."""
    return max(S_FLOOR_C, m + 2.0 ** (-age / tau) * (sat - offset - m))


def newest_published(sat_nights: list[dt.date], d: dt.date) -> dt.date | None:
    """The latest reading night P with P <= D - 10 (published by D), within the fit period. sat_nights must be sorted."""
    i = bisect.bisect_right(sat_nights, d - dt.timedelta(days=PUBLICATION_DELAY_NIGHTS))
    while i > 0:
        p = sat_nights[i - 1]
        if in_fit_window(p):
            return p
        i -= 1
    return None


def fit(truth: dict, m: dict, sat: dict, lakes=()) -> dict:
    """truth, m: {lake: {night: C}}; sat: {lake: {night: skin C}} (training lakes only). Returns the fit record. Every lake in
    `lakes` is listed, also with zero counts."""
    pass_err, per_lake = [], {}
    for lake in sorted(set(truth) | set(sat) | set(m) | set(lakes)):
        t, s = truth.get(lake, {}), sat.get(lake, {})
        pairs = [(n, s[n] - t[n]) for n in sorted(set(t) & set(s))]
        per_lake[lake] = {"truthNights": len(t), "mNights": len(m.get(lake, {})), "satelliteNights": len(s),
                          "passPairs": len(pairs), "tauPairs": 0}
        pass_err.extend(x for _, x in pairs)
    tau_pairs = []                                   # (lake, D, truth, M, sat, age)
    for lake in sorted(per_lake):
        t, mm, s = truth.get(lake, {}), m.get(lake, {}), sat.get(lake, {})
        nights = sorted(s)
        for d in sorted(set(t) & set(mm)):
            p = newest_published(nights, d)
            if p is not None:
                tau_pairs.append((lake, d, t[d], mm[d], s[p], (d - p).days))
                per_lake[lake]["tauPairs"] += 1
    failed = []
    if len(pass_err) < MIN_PASS_PAIRS:
        failed.append(f"PASS_PAIRS_BELOW_{MIN_PASS_PAIRS}")
    if sum(v["passPairs"] >= MIN_PASS_PER_LAKE for v in per_lake.values()) < MIN_PASS_LAKES:
        failed.append(f"FEWER_THAN_{MIN_PASS_LAKES}_LAKES_WITH_{MIN_PASS_PER_LAKE}_PASS_PAIRS")
    if len(tau_pairs) < MIN_TAU_PAIRS:
        failed.append(f"TAU_PAIRS_BELOW_{MIN_TAU_PAIRS}")
    rec = {"status": "MINIMUM_NOT_MET" if failed else "OK",
           "failedMinimums": failed,
           "counts": {"passPairs": len(pass_err), "tauPairs": len(tau_pairs), "perLake": per_lake},
           "offsetC": None, "tau": None, "tauAtGridEdge": None, "maeByTauC": None}
    if rec["status"] != "OK":
        return rec                                   # draft: final, "fit failed"; nothing is frozen
    offset = round(statistics.median(pass_err), 2)
    curve = {}
    for tau in TAU_GRID:
        curve[tau] = mae([s_value(mv, sv, offset, age, tau) - tv for _, _, tv, mv, sv, age in tau_pairs])
    best = min(TAU_GRID, key=lambda x: (curve[x], x))  # tie: the smaller tau
    rec.update({"offsetC": offset, "tau": best, "tauAtGridEdge": best in (TAU_GRID[0], TAU_GRID[-1]),
                "maeByTauC": {f"{k:.1f}": round(v, 6) for k, v in curve.items()},
                "maeOfMOnTauPairsC": round(mae([mv - tv for _, _, tv, mv, _, _ in tau_pairs]), 6)})
    return rec


# ------------------------------------------------------------------------------------------------ network (fetch steps)
def check_url(url: str) -> None:
    u = urllib.parse.urlparse(url)
    prefixes = ALLOWED.get(u.hostname or "")
    if u.scheme != "https" or not prefixes or not u.path.startswith(prefixes):
        refuse(f"{u.scheme}://{u.hostname}{u.path} is not allowlisted")
    q = urllib.parse.parse_qs(u.query)
    if u.hostname == "api.waterdata.usgs.gov" and q.get("datetime") not in [[f"{a}/{b}"] for a, b in USGS_WINDOWS]:
        refuse(f"USGS request is not one calendar year of 2018-2025: {q.get('datetime')}")
    if u.hostname == "cwms-data.usace.army.mil" and (q.get("begin"), q.get("end")) not in [([a], [b]) for a, b in YEAR_WINDOWS]:
        refuse(f"CWMS request is not one calendar year of 2018-2025: {q.get('begin')} {q.get('end')}")
    if u.hostname == "archive-api.open-meteo.com" and (q.get("start_date") != [FORCING_START.isoformat()]
                                                       or q.get("end_date") != [FORCING_END.isoformat()]):
        refuse(f"forcing request outside {FORCING_START}..{FORCING_END}")


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect target is checked before it is requested (USGS is moving v0 to v1)."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_CheckedRedirect)


def http_get(url: str, headers: dict | None = None, tries: int = 6) -> bytes:   # pragma: no cover (network)
    check_url(url)
    for attempt in range(tries):
        time.sleep(0.5)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip", **(headers or {})})
        try:
            with _OPENER.open(req, timeout=300) as r:
                check_url(r.geturl())
                body = r.read()
            return gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body
        except urllib.error.HTTPError as e:
            if e.code not in (408, 429, 500, 502, 503, 504) or attempt == tries - 1:
                raise
            ra = ((e.headers.get("Retry-After") if e.headers else None) or "").strip()
            time.sleep(min(int(ra), 900) if ra.isdigit() else min(300, 15 * 2 ** attempt))
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException):
            if attempt == tries - 1:
                raise
            time.sleep(min(300, 15 * 2 ** attempt))
    raise AssertionError("unreachable")


def usgs_values(series_id: str, fetch, prov: list, windows: list | None = None) -> list[tuple[dt.datetime, float]]:
    """One request (plus its pages) per calendar year. windows gets one record per year: values served, used, first, last."""
    out = []
    for start, end in USGS_WINDOWS:
        lo, hi, urls = parse_utc(start), parse_utc(end), set()
        params = {"f": "json", "limit": 10000, "time_series_id": series_id, "datetime": f"{start}/{end}",
                  "properties": "time,value,approval_status", "skipGeometry": "true"}
        url, seen, used = USGS_CONTINUOUS + "?" + urllib.parse.urlencode(params), [], 0
        while url:
            if url in urls:
                refuse(f"USGS paging for {series_id} {start[:4]} repeats a page")
            urls.add(url)
            body = fetch(url)
            prov.append({"url": url, "sha256": sha256_bytes(body), "bytes": len(body)})
            d = json.loads(body)
            if not isinstance(d, dict) or not isinstance(d.get("features"), list):
                refuse(f"USGS response for {series_id} {start[:4]} has no features list")
            for f in d["features"]:
                p = f.get("properties") or {}
                t = parse_utc(p["time"])
                if not lo <= t <= hi:
                    refuse(f"USGS returned {p['time']} for {series_id}, outside the requested {start}/{end}")
                if "approval_status" not in p:
                    refuse(f"USGS response for {series_id} has no approval_status field")
                seen.append(t)
                v = p.get("value")
                if v is None or str(v).strip() == "" or str(p["approval_status"]).lower() not in USGS_ACCEPTED_APPROVAL:
                    continue
                if math.isfinite(float(v)):
                    out.append((t, float(v)))
                    used += 1
            nxt = [l["href"] for l in d.get("links") or [] if l.get("rel") == "next"]
            url = nxt[0] if nxt and d["features"] else None          # USGS: paging ends at no next link or an empty page
        if windows is not None:
            windows.append({"seriesId": series_id, "window": f"{start}/{end}", "valuesServed": len(seen), "valuesUsed": used,
                            "first": min(seen).isoformat() if seen else None, "last": max(seen).isoformat() if seen else None})
    return out


def cwms_values(office: str, name: str, fetch, prov: list) -> list[tuple[dt.datetime, float]]:
    """One request (plus its pages) per calendar year, as usgs_values. A value outside the requested year is refused, so the
    year windows can neither drop nor double a value."""
    out = []
    for start, end in YEAR_WINDOWS:
        lo, hi, page, pages = parse_utc(start), parse_utc(end), None, set()
        while True:
            q = {"name": name, "office": office, "begin": start, "end": end, "unit": "SI", "page-size": 50000}
            if page:
                q["page"] = page
            url = CWMS_TIMESERIES + "?" + urllib.parse.urlencode(q)
            body = fetch(url)
            prov.append({"url": url, "sha256": sha256_bytes(body), "bytes": len(body)})
            d = json.loads(body)
            if str(d.get("units", "")).replace("deg", "") != "C":
                refuse(f"CWMS {office} {name} answered in units {d.get('units')!r}, not °C")
            if not isinstance(d.get("values"), list):
                refuse(f"CWMS response for {office} {name} has no values list")
            for row in d["values"]:
                t = dt.datetime.fromtimestamp(row[0] / 1000, tz=dt.timezone.utc)
                if t >= READ_LIMIT_UTC:
                    refuse(f"CWMS returned a value after 2025 for {office} {name}")
                if not lo <= t <= hi:
                    refuse(f"CWMS returned {t.isoformat()} for {office} {name}, outside the requested {start}/{end}")
                qc = int(row[2]) if len(row) > 2 and row[2] is not None else 0
                if row[1] is not None and math.isfinite(float(row[1])) and not (qc & CWMS_BAD_QUALITY_BITS):
                    out.append((t, float(row[1])))
            page = d.get("next-page")
            if not page:
                break                                # an empty page that names a next page is followed, not taken as the end
            if page in pages:
                refuse(f"CWMS {office} {name} {start[:4]} repeats page {page!r}")
            pages.add(page)
    return out


def fresh_dir(path: str) -> None:
    if os.path.exists(path) and (not os.path.isdir(path) or os.listdir(path)):
        refuse(f"{path} must be a new or empty directory (outputs are write-once)")
    os.makedirs(path, exist_ok=True)


def write_json(path: str, doc) -> str:
    """Write once (created exclusively: a concurrent writer cannot create it too); returns the sha256 of the file."""
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        refuse(f"{path} exists (outputs are write-once)")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False, sort_keys=True)
        fh.write("\n")
    return sha256_file(path)


def cmd_fetch_truth(rows: list[dict], list_sha: str, freeze_dir: str, out: str, fetch=None, list_path: str | None = None) -> dict:
    fetch = fetch or (lambda u: http_get(u, {"Accept": "application/json;version=2"} if "cwms" in u else None))
    if list_path is not None:
        require_freeze_list(freeze_dir, list_path)
    series = training_series(freeze_dir, rows, list_sha)
    fresh_dir(out)
    prov, files, windows = [], [], []
    try:
        for lake, ss in sorted(series.items()):
            for s in ss:
                if s["source"] == "usgs":
                    vals = usgs_values(s["seriesId"], fetch, prov, windows)
                else:
                    vals = cwms_values(s["office"], s["name"], fetch, prov)
                kept = [(t, v) for t, v in vals if (n := local_night(t, s["tz"])) is not None and in_fit_window(n)]
                name = key_file(f"{lake}|{s['seriesId']}")
                sha = write_json(os.path.join(out, name),
                                 {"lakeId": lake, **s, "unit": "C", "valuesFetched": len(vals),
                                  "values": [[t.isoformat().replace("+00:00", "Z"), v] for t, v in kept]})
                files.append({"file": name, "lakeId": lake, "seriesId": s["seriesId"], "sha256": sha,
                              "nightValues": len(kept)})
    except BaseException:
        print(f"fetch-truth FAILED after writing {len(files)} series file(s) into {out}. That folder is now non-empty and has no "
              f"truth.provenance.json, so fit refuses it: run fetch-truth again with a NEW --out. Nothing was deleted.",
              file=sys.stderr)
        raise
    # Written last: a folder without it is an interrupted fetch, and fit refuses it.
    write_json(os.path.join(out, "truth.provenance.json"),
               {"schema": SCHEMA, "step": "fetch-truth", "listSha256": list_sha, "files": files, "usgsWindows": windows,
                "requests": prov})
    return {"series": len(files), "requests": len(prov),
            "seriesWithoutValues": [f"{f['lakeId']}: {f['seriesId']}" for f in files if not f["nightValues"]],
            "usgsYearsWithoutValues": [f"{w['seriesId']}: {w['window'][:4]}" for w in windows if not w["valuesUsed"]]}


def cmd_fetch_forcing(rows: list[dict], list_sha: str, out: str, fetch=None) -> dict:
    fetch = fetch or http_get
    directory = E.parse_directory(open(E.DIRECTORY, encoding="utf-8").read())
    fresh_dir(out)
    prov, files = [], []
    for lake in training_lakes(rows):
        e = directory[lake]
        params = {"latitude": e["lat"], "longitude": e["lon"], "start_date": FORCING_START.isoformat(),
                  "end_date": FORCING_END.isoformat(), "timezone": "auto", "daily": FORCING_DAILY}
        url = OPEN_METEO + "?" + urllib.parse.urlencode(params)
        body = fetch(url)
        name = key_file(f"forcing|{lake}")
        if os.path.exists(os.path.join(out, name)):
            refuse(f"{name} exists")
        with open(os.path.join(out, name), "wb") as fh:
            fh.write(body)
        prov.append({"lakeId": lake, "file": name, "url": url, "sha256": sha256_bytes(body), "bytes": len(body)})
        files.append(name)
    write_json(os.path.join(out, "forcing.provenance.json"),
               {"schema": SCHEMA, "step": "fetch-forcing", "listSha256": list_sha, "items": prov})
    return {"lakes": len(files)}


# ------------------------------------------------------------------------------------------------ fit command
def load_provenance(folder: str, name: str, step: str, list_sha: str) -> dict:
    path = os.path.join(folder, name)
    if not os.path.exists(path):
        refuse(f"{path} is missing: the {step} step did not finish")
    prov = json.load(open(path, encoding="utf-8"))
    if prov.get("schema") != SCHEMA or prov.get("step") != step:
        refuse(f"{path} is not a {SCHEMA} {step} provenance")
    if prov.get("listSha256") != list_sha:
        refuse(f"{path} was fetched for list {prov.get('listSha256')!r}, not the frozen {list_sha}")
    return prov


def require_every_lake(found, training: set, what: str) -> None:
    missing = sorted(training - set(found))
    if missing:
        refuse(f"{what} has no data file for training lakes {missing}")


def load_truth_dir(truth_dir: str, training: set, list_sha: str) -> tuple[dict, dict, list]:
    """Only a finished, unaltered fetch-truth folder: its provenance, exactly the files it names, each with its sha256, and
    every training lake. Returns (truth, time zones, series without any night value)."""
    prov = load_provenance(truth_dir, "truth.provenance.json", "fetch-truth", list_sha)
    items = {i["file"]: i for i in prov["files"]}
    on_disk = {f for f in os.listdir(truth_dir) if f.endswith(".json") and not f.startswith(".")} - {"truth.provenance.json"}
    if len(items) != len(prov["files"]) or on_disk != set(items):
        refuse(f"{truth_dir} does not hold exactly the files in its provenance: {sorted(on_disk ^ set(items))}")
    by_lake: dict[str, list] = {}
    tz: dict[str, str] = {}
    empty = []
    for f in sorted(items):
        body = open(os.path.join(truth_dir, f), "rb").read()
        if sha256_bytes(body) != items[f]["sha256"]:
            refuse(f"truth file {f} does not match its provenance")
        d = json.loads(body)
        require_training(d.get("lakeId"), training, f"truth file {f}")
        if d.get("unit") != "C":
            refuse(f"truth file {f} is not in °C")
        vals = []
        for t, v in d["values"]:
            u = parse_utc(t)
            n = local_night(u, d["tz"])
            if not math.isfinite(float(v)):
                refuse(f"truth file {f} holds a value that is not a number")
            if n is None or not in_fit_window(n):
                refuse(f"truth file {f} holds a value outside the 2018-2025 nights")
            vals.append((u, float(v)))
        if not vals:
            empty.append(f"{d['lakeId']}: {d['seriesId']}")
        by_lake.setdefault(d["lakeId"], []).append({**d, "values": vals})
        if tz.setdefault(d["lakeId"], d["tz"]) != d["tz"] and not A.same_zone(tz[d["lakeId"]], d["tz"]):
            refuse(f"{d['lakeId']}: truth series in different time zones")
    require_every_lake(by_lake, training, "the truth folder")
    return {lake: lake_truth(ss) for lake, ss in by_lake.items()}, tz, empty


def load_forcing_dir(forcing_dir: str, training: set, list_sha: str) -> dict:
    prov = load_provenance(forcing_dir, "forcing.provenance.json", "fetch-forcing", list_sha)
    out = {}
    for item in prov["items"]:
        require_training(item["lakeId"], training, "forcing provenance")
        body = open(os.path.join(forcing_dir, item["file"]), "rb").read()
        if sha256_bytes(body) != item["sha256"]:
            refuse(f"forcing file {item['file']} does not match its provenance")
        if item["lakeId"] in out:
            refuse(f"forcing provenance names {item['lakeId']} twice")
        doc = json.loads(body)
        days = [(FORCING_START + dt.timedelta(days=k)).isoformat() for k in range((FORCING_END - FORCING_START).days + 1)]
        if (doc.get("daily") or {}).get("time") != days:
            refuse(f"forcing file {item['file']} does not hold every day of {FORCING_START}..{FORCING_END}")
        out[item["lakeId"]] = lake_m0(doc)
    require_every_lake(out, training, "the forcing folder")
    return out


FIT_PARENT = ("water-temperature", "wt-sat-1")


def fit_dir(freeze_dir: str) -> str:
    """The one fixed fit folder: <the folder holding the freeze folder>/fit (water-temperature/wt-sat-1/fit), symlinks
    resolved. Refuses a freeze folder that does not resolve into .../water-temperature/wt-sat-1."""
    real = os.path.realpath(freeze_dir.rstrip(os.sep) or os.sep)
    parent = os.path.dirname(real)
    if (os.path.basename(os.path.dirname(parent)), os.path.basename(parent)) != FIT_PARENT:
        refuse(f"the freeze folder must sit in .../{'/'.join(FIT_PARENT)} (it resolves to {real})")
    return os.path.join(parent, FIT_DIR_NAME)


def require_out_outside(out: str, registry: str) -> None:
    real_out, real_reg = os.path.realpath(out), os.path.realpath(registry)
    if real_out == real_reg or real_out.startswith(real_reg + os.sep):
        refuse(f"--out {out} is inside the fit folder {registry}")


def input_trees(truth_dir: str, forcing_dir: str, archive: str) -> dict:
    return {"truthTree": LEDGER.sha256_tree(truth_dir), "forcingTree": LEDGER.sha256_tree(forcing_dir),
            "archiveTree": LEDGER.sha256_tree(archive)}


class InputsChanged(RuntimeError):
    """An input folder's sha256-tree-v1 changed between the start and the end of the fit."""


def write_crashed(registry: str, started: str, exc: BaseException) -> None:
    """FIT_CRASHED: terminal, like FIT_FAILED. Never masks the original exception."""
    import traceback
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    try:
        write_exclusive(os.path.join(registry, FIT_FINAL),
                        {"status": "FIT_CRASHED", "exceptionType": type(exc).__name__, "message": str(exc)[:2000],
                         "tracebackSha256": sha256_bytes(tb.encode("utf-8")), "startedAt": started,
                         "crashedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                         "fitJsonWritten": os.path.exists(os.path.join(registry, FIT_COPY))})
    except BaseException as e2:  # noqa: BLE001  (report, then let the original exception propagate)
        print(f"wt_sat_1_fit: could not write FIT_CRASHED ({type(e2).__name__}: {e2})", file=sys.stderr)


def require_no_prior_fit(registry: str) -> None:
    if os.path.exists(registry) and (not os.path.isdir(registry) or os.listdir(registry)):
        refuse(f"one fit, final: {registry} already holds a fit (or a started one); a second fit is refused")


def write_exclusive(path: str, doc: dict) -> None:
    """Created exclusively and read-only: a concurrent or later writer cannot create it again."""
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
    except FileExistsError:
        refuse(f"one fit, final: {path} exists; a second fit is refused")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
        fh.write("\n")


def claim_fit(registry: str, doc: dict) -> str:
    require_no_prior_fit(registry)
    os.makedirs(registry, exist_ok=True)
    marker = os.path.join(registry, FIT_STARTED)
    write_exclusive(marker, doc)
    return marker


def cmd_fit(rows: list[dict], list_sha: str, list_path: str, freeze_dir: str, truth_dir: str, forcing_dir: str, archive: str,
            out: str, draft: str | None = None) -> dict:
    if os.path.exists(out):
        refuse(f"{out} exists (outputs are write-once)")
    require_draft_list_sha(list_sha, draft)
    require_freeze_list(freeze_dir, list_path)
    if manifest_sha(freeze_dir, "lakes.canonical.tsv") != list_sha:
        refuse(f"the list in {freeze_dir} is not the frozen list {list_sha}")
    registry = fit_dir(freeze_dir)
    require_out_outside(out, registry)
    if not os.path.isdir(os.path.dirname(os.path.abspath(out))):
        refuse(f"the folder of --out {out} does not exist")
    require_no_prior_fit(registry)
    trees = input_trees(truth_dir, forcing_dir, archive)              # before anything is read, and before the claim
    freeze_hashes = {"freezeDir": os.path.realpath(freeze_dir),
                     "alternativesJson": manifest_sha(freeze_dir, "alternatives.json"),
                     "manifest": sha256_file(os.path.join(freeze_dir, "MANIFEST.sha256"))}
    training = set(training_lakes(rows))
    directory = E.parse_directory(open(E.DIRECTORY, encoding="utf-8").read())
    lon = {lake: directory[lake]["lon"] for lake in training}
    truth, tz, empty = load_truth_dir(truth_dir, training, list_sha)
    m = load_forcing_dir(forcing_dir, training, list_sha)
    sat, coverage = load_archive(archive, training, lon, tz)
    if coverage["lakesWithoutRecords"]:
        refuse(f"the satellite archive has no record at all for training lakes {coverage['lakesWithoutRecords']}: check the "
               "backfill's --lakes (skin_temp.py ignores an unknown --lakes id without a warning); nothing was fitted")
    started = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    marker = claim_fit(registry, {"schema": SCHEMA, "startedAt": started, "out": os.path.abspath(out), "listSha256": list_sha,
                                  "fitCode": sha256_file(os.path.abspath(__file__)),
                                  "rule": "one fit, final (Sector_Ops #51 7722633909, 7723525726)"})
    final_written = False
    try:
        rec = fit(truth, m, sat, lakes=training)
        final_status = "FITTED" if rec["status"] == "OK" else "FIT_FAILED"
        doc = {"schema": SCHEMA, "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
               "oneFitFinal": {"fitDir": registry, "startedMarker": marker, "startedAt": started, "finalStatus": final_status},
               "backfillComplete": coverage["backfillComplete"],
               "trainingLakes": sorted(training), "nights": [FIT_FIRST.isoformat(), FIT_LAST.isoformat()],
               "rules": {"publicationDelayNights": PUBLICATION_DELAY_NIGHTS, "tauGrid": [TAU_GRID[0], TAU_GRID[-1], 0.5],
                         "sFloorC": S_FLOOR_C,
                         "minValuesPerSeriesNight": MIN_VALUES_PER_SERIES_NIGHT, "mae": "pair-weighted",
                         "minimums": {"passPairs": MIN_PASS_PAIRS, "lakes": MIN_PASS_LAKES, "perLake": MIN_PASS_PER_LAKE,
                                      "tauPairs": MIN_TAU_PAIRS}, "requiredMinPixels": REQUIRED_MIN_PIXELS,
                         "requiredCloudBufferPx": REQUIRED_CLOUD_BUFFER_PX},
               "truthSeriesWithoutValues": empty,
               **rec, "satelliteCoverage": coverage,
               "hashes": {"list": {"path": os.path.abspath(list_path), "sha256": list_sha},
                          "draft": sha256_file(draft or DRAFT), "fitCode": sha256_file(os.path.abspath(__file__)),
                          "freeze": freeze_hashes, "alternativesCode": sha256_file(os.path.abspath(A.__file__)),
                          "eligibilityCode": sha256_file(os.path.abspath(E.__file__)), "skinTempCode": sha256_file(SKIN_TEMP),
                          "m0Source": m0_source_sha(), "discoveryCode": sha256_file(os.path.join(HERE, "discovery.py")),
                          "lakeDirectory": sha256_file(E.DIRECTORY),
                          **trees, "treeRecipe": LEDGER.TREE_HASH}}
        after = input_trees(truth_dir, forcing_dir, archive)
        if after != trees:
            raise InputsChanged(f"input folders changed during the fit: {sorted(k for k in trees if trees[k] != after[k])}")
        fit_sha = write_json(os.path.join(registry, FIT_COPY), doc)
        write_exclusive(os.path.join(registry, FIT_FINAL),
                        {"status": final_status, "failedMinimums": rec["failedMinimums"], "out": os.path.abspath(out),
                         "fitSha256": fit_sha, "outSha256": fit_sha, "backfillComplete": coverage["backfillComplete"],
                         "startedAt": started, "finishedAt": doc["generatedAt"]})
        final_written = True
        if write_json(out, doc) != fit_sha:
            refuse(f"{out} does not match the fit folder's fit.json")
    except BaseException as exc:
        if not final_written:
            write_crashed(registry, started, exc)
        raise
    return doc


ARCHIVE_FILE = re.compile(r"^(\d{4})/(\d{4})-\d{2}-\d{2}\.json$")
SNAPSHOT_MANIFEST, SNAPSHOT_PROVENANCE = "MANIFEST.sha256", "PROVENANCE"


def archive_files(src: str) -> tuple[dict, list]:
    """{relpath: sha256} of the night files (YYYY/YYYY-MM-DD.json) under src, and the other files (skipped: .part leftovers,
    run summaries)."""
    files, skipped = {}, []
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames.sort()
        for f in sorted(filenames):
            rel = os.path.relpath(os.path.join(dirpath, f), src).replace(os.sep, "/")
            m = ARCHIVE_FILE.match(rel)
            if m and m.group(1) == m.group(2):
                files[rel] = sha256_file(os.path.join(src, rel))
            else:
                skipped.append(rel)
    return files, skipped


def full_fsync(fd: int) -> None:
    """fsync; on macOS F_FULLFSYNC (plain fsync there does not flush the drive's cache), falling back to fsync."""
    import fcntl
    if hasattr(fcntl, "F_FULLFSYNC"):
        try:
            fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
            return
        except OSError:
            pass
    os.fsync(fd)


def cmd_snapshot_archive(rows: list[dict], list_sha: str, src: str, out: str) -> dict:
    """Copy the backfill job's archive into a new folder, read-only, with a MANIFEST.sha256 and a PROVENANCE record. Refuses a
    reading of a non-training lake, a night outside 2018-2025, a file that changed between hashing and copying, and a source
    that changed during the copy (take the snapshot again, into a new folder, outside :00-:35 UTC)."""
    training = set(training_lakes(rows))
    rs, ro = os.path.realpath(src), os.path.realpath(out)
    if ro == rs or ro.startswith(rs + os.sep) or rs.startswith(ro + os.sep):
        refuse("--out and --from must not contain each other")
    before, skipped = archive_files(src)
    if not before:
        refuse(f"{src} holds no night files (YYYY/YYYY-MM-DD.json)")
    fresh_dir(out)
    for rel, sha in sorted(before.items()):
        body = open(os.path.join(src, rel), "rb").read()
        if sha256_bytes(body) != sha:
            refuse(f"{rel} changed during the snapshot; take it again into a new folder, outside :00-:35 UTC")
        day = dt.date.fromisoformat(rel[5:15])
        if not in_fit_window(day):
            refuse(f"{rel}: a night outside 2018-01-01..2025-12-31")
        doc = json.loads(body)
        for r in doc.get("readings") or []:
            require_training(r.get("lakeId"), training, f"archive file {rel}")
        dest = os.path.join(out, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
        with os.fdopen(fd, "wb") as fh:
            fh.write(body)
            fh.flush()
            full_fsync(fh.fileno())
        if sha256_file(dest) != sha:
            refuse(f"{rel}: the copy does not match the source")
    after, _ = archive_files(src)
    if after != before:
        changed = sorted(set(after) ^ set(before) | {k for k in before if after.get(k) != before[k]})
        refuse(f"the source archive changed during the snapshot ({len(changed)} files, first {changed[0]}); take it again into "
               "a new folder, outside :00-:35 UTC")
    manifest = "".join(f"{sha}  {rel}\n" for rel, sha in sorted(before.items()))
    with open(os.path.join(out, SNAPSHOT_MANIFEST), "x", encoding="utf-8") as fh:
        fh.write(manifest)
    prov = {"schema": SCHEMA, "step": "snapshot-archive", "takenAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "source": rs, "listSha256": list_sha, "files": len(before), "manifestSha256": sha256_bytes(manifest.encode()),
            "skippedSourceFiles": skipped, "snapshotCode": sha256_file(os.path.abspath(__file__))}
    with open(os.path.join(out, SNAPSHOT_PROVENANCE), "x", encoding="utf-8") as fh:
        json.dump(prov, fh, indent=1, sort_keys=True)
        fh.write("\n")
    for name in (SNAPSHOT_MANIFEST, SNAPSHOT_PROVENANCE):
        os.chmod(os.path.join(out, name), 0o444)
    for dirpath, dirnames, _files in sorted(os.walk(out), reverse=True):     # read-only folders, deepest first
        fd = os.open(dirpath, os.O_RDONLY)
        try:
            full_fsync(fd)
        finally:
            os.close(fd)
        os.chmod(dirpath, 0o555)
    return {k: prov[k] for k in ("files", "manifestSha256")} | {"skippedSourceFiles": len(skipped),
                                                                 "archiveTree": LEDGER.sha256_tree(out)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("snapshot-archive", "fetch-truth", "fetch-forcing", "fit"):
        p = sub.add_parser(name)
        p.add_argument("--list", required=True, help="the frozen lakes.canonical.tsv")
        p.add_argument("--list-sha256", required=True, help="its frozen sha256 (from the draft)")
        p.add_argument("--out", required=True)
        if name in ("fetch-truth", "fit"):
            p.add_argument("--freeze-dir", required=True, help="the lake-list freeze folder (alternatives.json, MANIFEST.sha256)")
        if name == "snapshot-archive":
            p.add_argument("--from", dest="src", required=True, help="the backfill job's archive ({data}/archive)")
        if name == "fit":
            p.add_argument("--truth", required=True)
            p.add_argument("--forcing", required=True)
            p.add_argument("--archive", required=True, help="the WT-SAT-1-only skin_temp archive (--min-pixels 1)")
    a = ap.parse_args(argv)
    rows = load_list(a.list, a.list_sha256)
    if a.cmd == "snapshot-archive":
        print(json.dumps(cmd_snapshot_archive(rows, a.list_sha256, a.src, a.out)))
    elif a.cmd == "fetch-truth":
        print(json.dumps(cmd_fetch_truth(rows, a.list_sha256, a.freeze_dir, a.out, list_path=a.list)))
    elif a.cmd == "fetch-forcing":
        print(json.dumps(cmd_fetch_forcing(rows, a.list_sha256, a.out)))
    else:
        doc = cmd_fit(rows, a.list_sha256, a.list, a.freeze_dir, a.truth, a.forcing, a.archive, a.out)
        cov = {k: v for k, v in doc["satelliteCoverage"].items() if k != "missingNights"}
        keys = ("status", "failedMinimums", "offsetC", "tau", "tauAtGridEdge", "backfillComplete", "counts",
                "truthSeriesWithoutValues")
        print(json.dumps({**{k: doc[k] for k in keys}, "finalStatus": doc["oneFitFinal"]["finalStatus"],
                          "satelliteCoverage": cov}))
        return 0 if doc["status"] == "OK" else 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
