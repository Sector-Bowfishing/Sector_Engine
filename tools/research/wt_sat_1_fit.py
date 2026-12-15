#!/usr/bin/env python3
"""WT-SAT-1 offset and tau fit (research only). Implements the "Training (before freezing)" section of
docs/brains/WATER_TEMP_SAT_1_PREREGISTRATION_DRAFT.md as merged in Sector_Engine #292, with every rule marked
"(choice, for Michael's sign-off at freeze)" in that draft, and the Arms (S) and Truth sections it refers to.

Training lakes only. Every step takes the frozen lake list (lakes.canonical.tsv, verified against the sha256 given on the
command line) and uses only the lakes whose split is "training"; any input that names another lake is refused, so no
scored lake's data is read. Nights are 2018-01-01 .. 2025-12-31 (local dates) only.

Steps (separate subcommands, so each can be reviewed and run on its own; every output is write-once):

  1. Satellite backfill (NOT this tool; run by Michael with his Earthdata login on the Mac mini, into a folder used only
     for WT-SAT-1):
         python3 jobs/lake-skin-temp/skin_temp.py --start 2018-01-01 --end 2025-12-31 \\
             --lakes "<the 5 training lake ids, comma-separated>" --min-pixels 1 \\
             --out <dir>/skin-run --archive <dir>/skin-archive --cache <dir>/skin-cache
     (it skips nights already complete, so it can run in pieces; every other option at its default.)
  2. fetch-truth    training lakes' sensor values (USGS OGC continuous / USACE CWMS) for 2018-2025; keeps only the values
                    timestamped inside a local night [00:00, 04:00).
  3. fetch-forcing  Open-Meteo archive daily forcing at each training lake's LakeDirectory point, 2017-11-16 .. 2025-12-31
                    (46 days of model spin-up before the first night, as the protected-truth protocols use).
  4. fit            offset (median of satellite - truth on pass nights), then tau on the grid 0.5 .. 60 d by pair-weighted
                    MAE with the 10-night publication delay; minimums; status; hashes of every input.

usage:
    wt_sat_1_fit.py fetch-truth   --list L --list-sha256 H --freeze-dir F --out <dir>/truth
    wt_sat_1_fit.py fetch-forcing --list L --list-sha256 H --out <dir>/forcing
    wt_sat_1_fit.py fit           --list L --list-sha256 H --truth <dir>/truth --forcing <dir>/forcing \\
                                  --archive <dir>/skin-archive --out <dir>/fit.json
"""
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import gzip
import hashlib
import inspect
import json
import os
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
SPIN_UP_DAYS = 46
FORCING_START, FORCING_END = FIT_FIRST - dt.timedelta(days=SPIN_UP_DAYS), FIT_LAST
FORCING_DAILY = "temperature_2m_mean,shortwave_radiation_sum,wind_speed_10m_mean,relative_humidity_2m_mean"
NIGHT_START_H, NIGHT_END_H = 0, 4
MIN_VALUES_PER_SERIES_NIGHT = 3
PUBLICATION_DELAY_NIGHTS = 10
TAU_GRID = [round(0.5 * k, 1) for k in range(1, 121)]          # 0.5, 1.0, ..., 60.0 days
MIN_PASS_PAIRS, MIN_PASS_LAKES, MIN_PASS_PER_LAKE, MIN_TAU_PAIRS = 200, 3, 20, 1000
REQUIRED_MIN_PIXELS = 1
USGS_ACCEPTED_APPROVAL = {"provisional", "approved"}
CWMS_BAD_QUALITY_BITS = 4 | 16                                  # MISSING, REJECTED

OPEN_METEO = "https://archive-api.open-meteo.com/v1/archive"
USGS_CONTINUOUS = "https://api.waterdata.usgs.gov/ogcapi/v0/collections/continuous/items"
CWMS_TIMESERIES = "https://cwms-data.usace.army.mil/cwms-data/timeseries"
ALLOWED = {"api.waterdata.usgs.gov": "/ogcapi/v0/collections/continuous/", "cwms-data.usace.army.mil": "/cwms-data/timeseries",
           "archive-api.open-meteo.com": "/v1/archive"}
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


def training_series(freeze_dir: str, rows: list[dict]) -> dict[str, list[dict]]:
    """Training lake -> the sensor series that passed the frozen rule, re-derived from the freeze folder's alternatives.json
    with the same select() and checked against the list's sensor ids (the list names sites; truth needs series)."""
    manifest_sha(freeze_dir, "lakes.canonical.tsv")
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
def load_archive(archive: str, training: set, lon: dict, tz: dict) -> tuple[dict, dict]:
    """skin_temp archive -> {lake: {night: (civil datetime or None, skin C)}} after the product choice, plus coverage.
    Refuses: a file dated outside 2018-2025, rules.minPixels != 1, any reading of a lake that is not a training lake."""
    raw: dict[str, dict[dt.date, list]] = {}
    cov = {"files": 0, "productsComplete": {}, "productsIncomplete": {}, "readingsOk": 0, "readingsNightOutsideWindow": 0,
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
            if doc.get("date") != day.isoformat():
                refuse(f"{path}: its date field {doc.get('date')!r} does not match the file name")
            cov["files"] += 1
            for p, info in (doc.get("products") or {}).items():
                k = "productsComplete" if info.get("complete") else "productsIncomplete"
                cov[k][p] = cov[k].get(p, 0) + 1
            for r in doc.get("readings") or []:
                require_training(r.get("lakeId"), training, f"{path}")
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
                civil = reading_civil_time(day, vh, lon[lake], tz[lake]) if (vh is not None and lake in tz) else None
                raw.setdefault(lake, {}).setdefault(night, []).append((civil, float(r["skinTempK"]) - 273.15))
                cov["readingsOk"] += 1
    return {lake: {n: choose_reading(rs) for n, rs in nights.items()} for lake, nights in raw.items()}, cov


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
    return m + 2.0 ** (-age / tau) * (sat - offset - m)


def newest_published(sat_nights: list[dt.date], d: dt.date) -> dt.date | None:
    """The latest reading night P with P <= D - 10 (published by D), within the fit period. sat_nights must be sorted."""
    i = bisect.bisect_right(sat_nights, d - dt.timedelta(days=PUBLICATION_DELAY_NIGHTS))
    while i > 0:
        p = sat_nights[i - 1]
        if in_fit_window(p):
            return p
        i -= 1
    return None


def fit(truth: dict, m: dict, sat: dict) -> dict:
    """truth, m: {lake: {night: C}}; sat: {lake: {night: skin C}} (training lakes only). Returns the fit record."""
    pass_err, per_lake = [], {}
    for lake in sorted(set(truth) | set(sat) | set(m)):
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
    rec = {"status": "OK" if not failed else "MINIMUM_NOT_MET", "failedMinimums": failed,
           "counts": {"passPairs": len(pass_err), "tauPairs": len(tau_pairs), "perLake": per_lake},
           "offsetC": None, "tau": None, "tauAtGridEdge": None, "maeByTauC": None}
    if failed:
        return rec                                   # draft: nothing is frozen when a minimum is not met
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
    prefix = ALLOWED.get(u.hostname or "")
    if u.scheme != "https" or not prefix or not u.path.startswith(prefix):
        refuse(f"{u.scheme}://{u.hostname}{u.path} is not allowlisted")
    q = urllib.parse.parse_qs(u.query)
    if u.hostname == "api.waterdata.usgs.gov" and q.get("datetime") != [f"{READ_FROM_UTC}/{READ_TO_UTC}"]:
        refuse(f"USGS request outside 2018-2025: {q.get('datetime')}")
    if u.hostname == "cwms-data.usace.army.mil" and (q.get("begin") != [READ_FROM_UTC] or q.get("end") != [READ_TO_UTC]):
        refuse(f"CWMS request outside 2018-2025: {q.get('begin')} {q.get('end')}")
    if u.hostname == "archive-api.open-meteo.com" and (q.get("start_date") != [FORCING_START.isoformat()]
                                                       or q.get("end_date") != [FORCING_END.isoformat()]):
        refuse(f"forcing request outside {FORCING_START}..{FORCING_END}")


def http_get(url: str, headers: dict | None = None, tries: int = 6) -> bytes:   # pragma: no cover (network)
    check_url(url)
    for attempt in range(tries):
        time.sleep(0.5)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                check_url(r.geturl())
                body = r.read()
            return gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                raise
            time.sleep(min(300, 15 * 2 ** attempt))
        except (urllib.error.URLError, TimeoutError):
            if attempt == tries - 1:
                raise
            time.sleep(min(300, 15 * 2 ** attempt))
    raise AssertionError("unreachable")


def usgs_values(series_id: str, fetch, prov: list) -> list[tuple[dt.datetime, float]]:
    params = {"f": "json", "limit": 10000, "time_series_id": series_id, "datetime": f"{READ_FROM_UTC}/{READ_TO_UTC}",
              "properties": "time,value,approval_status", "skipGeometry": "true"}
    url, out = USGS_CONTINUOUS + "?" + urllib.parse.urlencode(params), []
    while url:
        body = fetch(url)
        prov.append({"url": url, "sha256": sha256_bytes(body), "bytes": len(body)})
        d = json.loads(body)
        for f in d.get("features") or []:
            p = f.get("properties") or {}
            t = parse_utc(p["time"])
            if t >= READ_LIMIT_UTC:
                refuse(f"USGS returned a value after 2025 for {series_id}")
            if "approval_status" not in p:
                refuse(f"USGS response for {series_id} has no approval_status field")
            v = p.get("value")
            if v is None or str(v).strip() == "" or str(p["approval_status"]).lower() not in USGS_ACCEPTED_APPROVAL:
                continue
            out.append((t, float(v)))
        nxt = [l["href"] for l in d.get("links", []) if l.get("rel") == "next"]
        url = nxt[0] if nxt else None
    return out


def cwms_values(office: str, name: str, fetch, prov: list) -> list[tuple[dt.datetime, float]]:
    out, page = [], None
    while True:
        q = {"name": name, "office": office, "begin": READ_FROM_UTC, "end": READ_TO_UTC, "unit": "SI", "page-size": 50000}
        if page:
            q["page"] = page
        url = CWMS_TIMESERIES + "?" + urllib.parse.urlencode(q)
        body = fetch(url)
        prov.append({"url": url, "sha256": sha256_bytes(body), "bytes": len(body)})
        d = json.loads(body)
        if str(d.get("units", "")).replace("deg", "") != "C":
            refuse(f"CWMS {office} {name} answered in units {d.get('units')!r}, not °C")
        for row in d.get("values") or []:
            t = dt.datetime.fromtimestamp(row[0] / 1000, tz=dt.timezone.utc)
            if t >= READ_LIMIT_UTC:
                refuse(f"CWMS returned a value after 2025 for {office} {name}")
            qc = int(row[2]) if len(row) > 2 and row[2] is not None else 0
            if row[1] is not None and not (qc & CWMS_BAD_QUALITY_BITS):
                out.append((t, float(row[1])))
        page = d.get("next-page")
        if not page or not d.get("values"):
            return out


def fresh_dir(path: str) -> None:
    if os.path.exists(path) and (not os.path.isdir(path) or os.listdir(path)):
        refuse(f"{path} must be a new or empty directory (outputs are write-once)")
    os.makedirs(path, exist_ok=True)


def write_json(path: str, doc) -> None:
    if os.path.exists(path):
        refuse(f"{path} exists (outputs are write-once)")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False, sort_keys=True)
        fh.write("\n")


def cmd_fetch_truth(rows: list[dict], list_sha: str, freeze_dir: str, out: str, fetch=None) -> dict:
    fetch = fetch or (lambda u: http_get(u, {"Accept": "application/json;version=2"} if "cwms" in u else None))
    series = training_series(freeze_dir, rows)
    fresh_dir(out)
    prov, files = [], []
    for lake, ss in sorted(series.items()):
        for s in ss:
            if s["source"] == "usgs":
                vals = usgs_values(s["seriesId"], fetch, prov)
            else:
                vals = cwms_values(s["office"], s["name"], fetch, prov)
            kept = [(t, v) for t, v in vals if (n := local_night(t, s["tz"])) is not None and in_fit_window(n)]
            name = key_file(f"{lake}|{s['seriesId']}")
            write_json(os.path.join(out, name), {"lakeId": lake, **s, "unit": "C", "valuesFetched": len(vals),
                                                 "values": [[t.isoformat().replace("+00:00", "Z"), v] for t, v in kept]})
            files.append(name)
    write_json(os.path.join(out, "truth.provenance.json"),
               {"schema": SCHEMA, "step": "fetch-truth", "listSha256": list_sha, "files": files, "requests": prov})
    return {"series": len(files), "requests": len(prov)}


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
def load_truth_dir(truth_dir: str, training: set) -> tuple[dict, dict]:
    by_lake: dict[str, list] = {}
    tz: dict[str, str] = {}
    for f in sorted(os.listdir(truth_dir)):
        if not f.endswith(".json") or f == "truth.provenance.json":
            continue
        d = json.load(open(os.path.join(truth_dir, f), encoding="utf-8"))
        require_training(d.get("lakeId"), training, f"truth file {f}")
        if d.get("unit") != "C":
            refuse(f"truth file {f} is not in °C")
        vals = []
        for t, v in d["values"]:
            u = parse_utc(t)
            n = local_night(u, d["tz"])
            if n is None or not in_fit_window(n):
                refuse(f"truth file {f} holds a value outside the 2018-2025 nights")
            vals.append((u, float(v)))
        by_lake.setdefault(d["lakeId"], []).append({**d, "values": vals})
        if tz.setdefault(d["lakeId"], d["tz"]) != d["tz"] and not A.same_zone(tz[d["lakeId"]], d["tz"]):
            refuse(f"{d['lakeId']}: truth series in different time zones")
    return {lake: lake_truth(ss) for lake, ss in by_lake.items()}, tz


def load_forcing_dir(forcing_dir: str, training: set) -> dict:
    prov = json.load(open(os.path.join(forcing_dir, "forcing.provenance.json"), encoding="utf-8"))
    out = {}
    for item in prov["items"]:
        require_training(item["lakeId"], training, "forcing provenance")
        body = open(os.path.join(forcing_dir, item["file"]), "rb").read()
        if sha256_bytes(body) != item["sha256"]:
            refuse(f"forcing file {item['file']} does not match its provenance")
        out[item["lakeId"]] = lake_m0(json.loads(body))
    return out


def cmd_fit(rows: list[dict], list_sha: str, list_path: str, truth_dir: str, forcing_dir: str, archive: str, out: str) -> dict:
    if os.path.exists(out):
        refuse(f"{out} exists (outputs are write-once)")
    training = set(training_lakes(rows))
    directory = E.parse_directory(open(E.DIRECTORY, encoding="utf-8").read())
    lon = {lake: directory[lake]["lon"] for lake in training}
    truth, tz = load_truth_dir(truth_dir, training)
    m = load_forcing_dir(forcing_dir, training)
    sat, coverage = load_archive(archive, training, lon, tz)
    rec = fit(truth, m, sat)
    doc = {"schema": SCHEMA, "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "trainingLakes": sorted(training), "nights": [FIT_FIRST.isoformat(), FIT_LAST.isoformat()],
           "rules": {"publicationDelayNights": PUBLICATION_DELAY_NIGHTS, "tauGrid": [TAU_GRID[0], TAU_GRID[-1], 0.5],
                     "minValuesPerSeriesNight": MIN_VALUES_PER_SERIES_NIGHT, "mae": "pair-weighted",
                     "minimums": {"passPairs": MIN_PASS_PAIRS, "lakes": MIN_PASS_LAKES, "perLake": MIN_PASS_PER_LAKE,
                                  "tauPairs": MIN_TAU_PAIRS}, "requiredMinPixels": REQUIRED_MIN_PIXELS},
           **rec, "satelliteCoverage": coverage,
           "hashes": {"list": {"path": os.path.abspath(list_path), "sha256": list_sha},
                      "draft": sha256_file(DRAFT), "fitCode": sha256_file(os.path.abspath(__file__)),
                      "m0Source": m0_source_sha(), "discoveryCode": sha256_file(os.path.join(HERE, "discovery.py")),
                      "lakeDirectory": sha256_file(E.DIRECTORY),
                      "truthTree": LEDGER.sha256_tree(truth_dir), "forcingTree": LEDGER.sha256_tree(forcing_dir),
                      "archiveTree": LEDGER.sha256_tree(archive), "treeRecipe": LEDGER.TREE_HASH}}
    write_json(out, doc)
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("fetch-truth", "fetch-forcing", "fit"):
        p = sub.add_parser(name)
        p.add_argument("--list", required=True, help="the frozen lakes.canonical.tsv")
        p.add_argument("--list-sha256", required=True, help="its frozen sha256 (from the draft)")
        p.add_argument("--out", required=True)
        if name == "fetch-truth":
            p.add_argument("--freeze-dir", required=True, help="the lake-list freeze folder (alternatives.json, MANIFEST.sha256)")
        if name == "fit":
            p.add_argument("--truth", required=True)
            p.add_argument("--forcing", required=True)
            p.add_argument("--archive", required=True, help="the WT-SAT-1-only skin_temp archive (--min-pixels 1)")
    a = ap.parse_args(argv)
    rows = load_list(a.list, a.list_sha256)
    if a.cmd == "fetch-truth":
        print(json.dumps(cmd_fetch_truth(rows, a.list_sha256, a.freeze_dir, a.out)))
    elif a.cmd == "fetch-forcing":
        print(json.dumps(cmd_fetch_forcing(rows, a.list_sha256, a.out)))
    else:
        doc = cmd_fit(rows, a.list_sha256, a.list, a.truth, a.forcing, a.archive, a.out)
        print(json.dumps({k: doc[k] for k in ("status", "failedMinimums", "offsetC", "tau", "tauAtGridEdge")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
