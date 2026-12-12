#!/usr/bin/env python3
"""Wind strong-wind nights with a stability signal: read-only fetcher and scorer for protocol WSW-2026-12-12-R8.

The protocol (docs/brains/wind-strong-wind/WSW-2026-12-12-R8.protocol.json) is pinned by sha256 below; the runner refuses any
other file. One method is decided, once, on the never-read PW3 window (NBM v4.3 hourly inits, night valid hours 01..08 UTC on the
valid dates 2025-10-07..2026-02-28, at 8 fresh stations chosen from metadata with a presence rule):
  B0   deterministic NBM 10 m speed >= 15 mph (reference)
  C-S  ridge logistic classifier on S10 and the shear ln((S80+0.5)/(S10+0.5)), fitted with its threshold on CAL+H1 (primary)
       (the draft's T2m - TMP:surface term was dropped: NBM's TMP:surface is the sea surface temperature, not a land skin temperature)
  C-W  the same classifier on S10 only (descriptive: what re-thresholding alone gives)
SUPPORTED iff the Bonferroni (1 method x 5 leads) block-bootstrap lower bound of CSI(C-S) - CSI(B0) > 0 at every lead.
It reads public NOAA NBM grib2, IEM ASOS/AWOS observations, IEM station metadata and the NCEI GHCNh record-count inventory, and
writes local files only. Nothing is admitted: every output is labelled INTERNAL_EXPERIMENTAL / NOT_FOR_CUSTOMERS. No H2 step.

R6's runner (tools/research/wind_strong_wind.py) is reused by import and never modified: the station exclusions and ranking,
budget and host checks, contingency tables, truth-gap rule, dimension 1 gate and WI4 credit are R6's code.

    verify                              protocol sha256 == the pinned registration
    anchor                              write the 'Run anchor:' text to post on #51 (before any step)
    plan    --window cal_h1|pw          (init, lead) pairs, rows and the byte estimate; no network
    select  --window pw --out O         key select:pw (result step): IEM listings + GHCNh inventory (metadata only)
            --r6-pw-stations F --r7-pw2-stations F --w-now-3-stations CSV
    fetch   --window W --month M|smoke  key fetch:<W>:<M>; resumable inside a key; pw needs --fit-sha
    fit     --out O                     key fit:cal_h1 (result step): C-S and C-W on CAL+H1
    rows    --window pw --fit-sha S     key rows:pw (result step)
    score   --window pw --fit-sha S     key score:pw (result step)
    confirm-result --step S --window W  retry confirming a posted 'Run result:' comment
    audit                               the ledger summary, checked against #51

Selection, fitting and scoring are standard library; fetch/rows import the Wind runtime (numpy, eccodes) lazily.
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import json
import math
import os
import random
import signal
import sys
from pathlib import Path
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import protocol_run_ledger as PRL  # noqa: E402
import wind_strong_wind as WSW  # noqa: E402  (R6 runner, reused by import; never modified)

Refused, BudgetExceeded = WSW.Refused, WSW.BudgetExceeded
sha256_bytes, sha256_file = WSW.sha256_bytes, WSW.sha256_file

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = WSW.REPO
PROTOCOL = os.path.join(REPO, "docs", "brains", "wind-strong-wind", "WSW-2026-12-12-R8.protocol.json")
REGISTERED_SHA256 = "9e5ba9c5a4ec4c8ae839a7d44b8652b868addd6a7948dbda1817e253c42e5a11"
PROTOCOL_ID = "WSW-2026-12-12-R8"
RESULT_STEPS = frozenset({"select", "fit", "rows", "score"})
WINDOWS = ("cal_h1", "pw")                          # no H2 step in R8
FETCH_MONTHS = {"cal_h1": ("2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10"),
                "pw": ("smoke", "2025-10", "2025-11", "2025-12", "2026-01", "2026-02")}
UTC = dt.timezone.utc
CAL_INITS = (dt.datetime(2026, 5, 6, 0, tzinfo=UTC), dt.datetime(2026, 10, 6, 23, tzinfo=UTC))
PW_VALID_DATES = (dt.date(2025, 10, 7), dt.date(2026, 2, 28))
SMOKE_DATE = dt.date(2025, 10, 7)
H2_START = WSW.H2_START                             # 2026-10-07T00Z: no init or valid time on or after it is planned
LEADS = WSW.LEADS                                   # 1, 3, 6, 12, 18
NIGHT_HOURS = range(1, 9)                           # sector_wind.validate._night: valid hour 01..08 UTC
LABELS = ["INTERNAL_EXPERIMENTAL", "NOT_FOR_CUSTOMERS"]
WINDOW_LABEL = "NBM v4.3 cool-season nights at PW3 stations (version, season and site-transfer caveats)"
T15 = WSW.T15                                       # 6.7056 m/s
METHODS = ("B0", "C-S", "C-W")
FEATURES = {"C-S": ("x1", "x2"), "C-W": ("x1",)}
SHEAR_OFFSET = 0.5
RIDGE_LAMBDA = 1.0
IRLS_MAX_ITER, IRLS_TOL = 100, 1e-9
MIN_FIT_ROWS, MIN_FIT_EVENTS = 5000, 30
P_GRID = tuple(round(k / 100, 2) for k in range(1, 100))
MAX_FAR = 0.5
MIN_EVENTS_PER_LEAD = 8
MAX_MISSING_PAIRS = 0.01
BOOT_N, BOOT_SEED = 2000, 20261212
LOWER_PCT = 2.5 / 5                                 # Bonferroni: 1 method x 5 leads
BUSY_FROM_MINUTE = 36
SMOKE_STOP_BYTES = 55_000_000_000
FIT_FILE = "wsw-r8-fit.json"
STATIONS_FILE = "pw3-stations.json"
STATIONS_SCHEMA = "sector-wind-wsw-r8-pw3-stations-v1"
SMOKE_FILE = "smoke.json"
FETCH_RETRIES = 2   # re-runs allowed for a month with failed pairs before it completes with its failures recorded
OUT_NAME = "wsw-2026-12-12-r8"
PW3_SALT = "WSW-2026-12-12-R8|"
WAIT_SECONDS, WAIT_LIMIT_SECONDS = WSW.WAIT_SECONDS, WSW.WAIT_LIMIT_SECONDS

# NBM core fields (variable, level, row key in the store); deterministic = empty idx tail
NBM_FIELDS = (("WIND", "10 m above ground", "speedMS"), ("WDIR", "10 m above ground", "dirFromDeg"),
              ("WIND", "80 m above ground", "wind80MS"))

# presence rule (pw3Stations.presenceRule)
GHCNH_INVENTORY = "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh-inventory.txt"
NCEI_HOST = "www.ncei.noaa.gov"
PRESENCE_MONTHS = ((2025, 10), (2025, 11), (2025, 12), (2026, 1), (2026, 2))
LAG_SHARE = 0.90
SELECT_BUDGET_BYTES = 200_000_000

R6_PW_STATIONS_SHA256 = "e313964e97962623c4daaa04dfd274fa8359e867e60b58b4e90952986fdb509f"
R6_PW_IDS = ("HDL", "IIY", "HSA", "M08", "CWV", "4A7", "SEM", "SXS")
R7_PW2_STATIONS_SHA256 = "3c5361cd348ed2e89fce5a9cba67715a2dd93c8b9943df16570729976e24c3bf"
R7_PW2_IDS = ("RNC", "BHC", "0A9", "PVE", "48A", "DBN", "AUB", "NJW")


def _utcnow() -> dt.datetime:
    return dt.datetime.now(UTC)


# ----------------------------------------------------------------------------------------------------------------- protocol
def load_protocol(path: str = PROTOCOL) -> tuple[dict, str]:
    """The registered protocol only: its bytes must hash to the pinned sha256 (and agree with the sidecar)."""
    raw = open(path, "rb").read()
    got = sha256_bytes(raw)
    if got != REGISTERED_SHA256:
        raise Refused(f"REFUSED: protocol sha256 {got} is not the registered {REGISTERED_SHA256}")
    side = path + ".sha256"
    if os.path.exists(side) and open(side).read().split()[0].strip() != got:
        raise Refused("REFUSED: protocol sidecar disagrees with the registered sha256")
    return json.loads(raw), got


# ------------------------------------------------------------------------------------------------------------------ windows
def night_pairs(window: str) -> list[tuple[dt.datetime, int]]:
    """Every HOURLY (init, lead) whose valid hour is 01..08 UTC. pw: valid dates 2025-10-07..2026-02-28. cal_h1: inits
    2026-05-06T00Z..2026-10-06T23Z with valid time before 2026-10-07T00Z. Sorted by init, then lead."""
    if window not in WINDOWS:
        raise Refused(f"REFUSED: window {window!r} is not part of R8 (cal_h1, pw only; R8 has no H2 step)")
    out = []
    if window == "pw":
        d = PW_VALID_DATES[0]
        while d <= PW_VALID_DATES[1]:
            for h in NIGHT_HOURS:
                v = dt.datetime(d.year, d.month, d.day, h, tzinfo=UTC)
                out += [(v - dt.timedelta(hours=lead), lead) for lead in LEADS]
            d += dt.timedelta(days=1)
    else:
        t = CAL_INITS[0]
        while t <= CAL_INITS[1]:
            for lead in LEADS:
                v = t + dt.timedelta(hours=lead)
                if v.hour in NIGHT_HOURS and v < H2_START:
                    out.append((t, lead))
            t += dt.timedelta(hours=1)
    return sorted(out)


def valid_of(pair) -> dt.datetime:
    return pair[0] + dt.timedelta(hours=pair[1])


def month_pairs(window: str, month: str | None) -> list[tuple[dt.datetime, int]]:
    """Pairs of one fetch key, grouped by VALID month; 'smoke' = the 40 pairs of the valid date 2025-10-07 (pw only)."""
    pairs = night_pairs(window)
    if month is None:
        return pairs
    if month == "smoke":
        if window != "pw":
            raise Refused("REFUSED: smoke is the past-window projection check (--window pw)")
        return [p for p in pairs if valid_of(p).date() == SMOKE_DATE]
    if month not in FETCH_MONTHS[window]:
        raise Refused(f"REFUSED: month {month} is not a fetch key of the {window} window")
    return [p for p in pairs if f"{valid_of(p):%Y-%m}" == month]


def obs_days(window: str, pairs=None) -> list[dt.date]:
    """The valid dates of the pairs (every valid time is 01..08 UTC, so the report within 10 minutes is on that date)."""
    pairs = night_pairs(window) if pairs is None else pairs
    days = sorted({valid_of(p).date() for p in pairs})
    if any(d >= H2_START.date() for d in days):
        raise Refused("REFUSED: an observation day on or after 2026-10-07 was planned")
    return days


def ledger_keys() -> dict:
    return {"select": ["select:pw"], "fit": ["fit:cal_h1"],
            "fetch": [f"fetch:{w}:{m}" for w in WINDOWS for m in FETCH_MONTHS[w]],
            "rows": ["rows:pw"], "score": ["score:pw"]}


def key_for(step: str, window: str, month: str | None = None) -> str:
    key = f"{step}:{window}" + (f":{month}" if step == "fetch" else "")
    if key not in ledger_keys().get(step, []):
        raise Refused(f"REFUSED: {step} key {key} is not one of the protocol's fixed keys")
    return key


# --------------------------------------------------------------------------------------------------------- presence rule
def parse_presence(raw: bytes, network: str) -> dict:
    """IEM network GeoJSON -> {id: {online, archiveEnd, metarResetMinute, ghcnhId}} (metadata only; fails closed)."""
    try:
        doc = json.loads(raw)
    except ValueError as e:
        raise Refused(f"REFUSED: {network} listing is not JSON ({e})")
    out = {}
    for f in doc.get("features") or []:
        p = f.get("properties") if isinstance(f.get("properties"), dict) else {}
        sid = f.get("id") or p.get("sid")
        if not sid:
            raise Refused(f"REFUSED: {network} listing has a feature without a station id")
        if "online" not in p or "archive_end" not in p:
            raise Refused(f"REFUSED: {network} listing has no online/archive_end for {sid}; the presence rule cannot be applied")
        at = p.get("attributes") if isinstance(p.get("attributes"), dict) else {}
        out[str(sid)] = {"online": p["online"] is True, "archiveEnd": p["archive_end"],
                         "metarResetMinute": at.get("METAR_RESET_MINUTE"), "ghcnhId": at.get("GHCNH_ID")}
    if not out:
        raise Refused(f"REFUSED: {network} listing has no features")
    return out


def parse_ghcnh_inventory(text: str, years=(2025, 2026)) -> dict:
    """ghcnh-inventory.txt -> {(GHCNh id, year): [12 monthly record counts]} for the given years (counts, never values)."""
    lines = text.splitlines()
    if not lines or not lines[0].split()[:2] == ["GHCNh_ID", "YEAR"]:
        raise Refused("REFUSED: GHCNh inventory header is not 'GHCNh_ID YEAR JAN..DEC'")
    out = {}
    for ln in lines[1:]:
        p = ln.split()
        if len(p) != 14 or not p[1].isdigit() or int(p[1]) not in years:
            continue
        out[(p[0], int(p[1]))] = [int(x) for x in p[2:]]
    return out


def inventory_lag_ok(inv: dict) -> tuple[bool, float]:
    """At least 90% of US stations with a 2026 row have a non-zero 2026-02 count (the inventory covers the window)."""
    us = [v for (sid, y), v in inv.items() if y == 2026 and sid.startswith("US") and v[0] > 0]
    share = (sum(1 for v in us if v[1] > 0) / len(us)) if us else 0.0
    return share >= LAG_SHARE, round(share, 4)


def presence_ok(meta: dict | None, inv: dict) -> tuple[bool, str]:
    """pw3Stations.presenceRule.conditions; returns (pass, reason)."""
    if meta is None:
        return False, "not in the presence listing"
    if not meta["online"]:
        return False, "IEM online false"
    if meta["archiveEnd"] is not None:
        return False, f"IEM archive_end {meta['archiveEnd']}"
    if meta["metarResetMinute"] is None or meta["metarResetMinute"] == "":
        return False, "no METAR_RESET_MINUTE"
    g = meta["ghcnhId"]
    if not g:
        return False, "no GHCNH_ID"
    for y, m in PRESENCE_MONTHS:
        row = inv.get((g, y))
        need = 24 * calendar.monthrange(y, m)[1]
        if row is None:
            return False, f"GHCNh {g} has no {y} row"
        if row[m - 1] < need:
            return False, f"GHCNh {g} {y}-{m:02d} count {row[m - 1]} < {need}"
    return True, "pass"


def read_pinned_stations(path: str, want_sha: str, want_ids: tuple, why: str) -> list[dict]:
    """R6's pw-stations.json or R7's pw2-stations.json: ids and coordinates only (sha256 pinned)."""
    got = sha256_file(path)
    if got != want_sha:
        raise Refused(f"REFUSED: {why} station file sha256 {got} is not the registered {want_sha}")
    sts = json.load(open(path)).get("stations") or []
    if tuple(sorted(s["id"] for s in sts)) != tuple(sorted(want_ids)):
        raise Refused(f"REFUSED: {why} station file does not hold the registered stations {want_ids}")
    return [{"id": s["id"], "lat": float(s["lat"]), "lon": float(s["lon"]), "why": why} for s in sts]


def select_pw3(listings: dict, presence: dict, inv: dict, w_now_3: list[dict], extra: list[dict]) -> dict:
    """R6's rule (exclusions on the FULL listings, then R6's ranking code with R8's salt) on the presence-filtered candidates."""
    excluded = WSW.exclusions(listings, w_now_3) + list(extra)
    failed, filtered = [], {}
    for net, lst in listings.items():
        if net not in WSW.PW_NETWORKS:
            filtered[net] = lst
            continue
        keep = {}
        for sid, m in lst.items():
            ok, why = presence_ok(presence.get(net, {}).get(sid), inv)
            if ok:
                keep[sid] = m
            else:
                failed.append({"id": sid, "network": net, "why": why})
        filtered[net] = keep
    saved = WSW.PW_SALT
    try:
        WSW.PW_SALT = PW3_SALT
        sel = WSW.select_pw_stations(filtered, excluded)
    finally:
        WSW.PW_SALT = saved
    for st in sel["stations"]:
        if st["rankKey"] != sha256_bytes((PW3_SALT + st["id"]).encode()) or st["id"] in R6_PW_IDS + R7_PW2_IDS:
            raise Refused(f"REFUSED: station {st['id']} was not ranked with the R8 salt; selection not made")
    sel["presenceFailed"] = sorted(failed, key=lambda x: (x["network"], x["id"]))
    return sel


def pw3_config(doc: dict) -> dict:
    cfg = WSW.pw_config(doc)
    cfg["version"] = f"{PROTOCOL_ID} PW3 stations"
    for lake in cfg["lakes"].values():
        lake["role"] = "R8 PW3 carrier for point extraction"
    return cfg


# ---------------------------------------------------------------------------------------------------------- the classifier
def features(r: dict) -> dict | None:
    """x1 = S10, x2 = ln((S80 + 0.5) / (S10 + 0.5)); None when either input is missing."""
    s10, s80 = r.get("s10"), r.get("s80")
    if any(v is None or (isinstance(v, float) and math.isnan(v)) for v in (s10, s80)):
        return None
    return {"x1": s10, "x2": math.log((max(s80, 0.0) + SHEAR_OFFSET) / (max(s10, 0.0) + SHEAR_OFFSET))}


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def _solve(A: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting (small symmetric positive-definite systems)."""
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda i: abs(M[i][c]))
        if abs(M[p][c]) < 1e-300:
            raise ArithmeticError("singular system")
        M[c], M[p] = M[p], M[c]
        for i in range(c + 1, n):
            f = M[i][c] / M[c][c]
            for j in range(c, n + 1):
                M[i][j] -= f * M[c][j]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (M[i][n] - sum(M[i][j] * x[j] for j in range(i + 1, n))) / M[i][i]
    return x


def fit_logistic(X: list[list[float]], y: list[int], lam: float = RIDGE_LAMBDA) -> dict:
    """Ridge logistic regression by Newton-Raphson. X rows are standardized features WITHOUT the intercept column."""
    n, k = len(X), len(X[0]) if X else 0
    ybar = sum(y) / n
    b = [math.log(ybar / (1 - ybar))] + [0.0] * k
    for it in range(1, IRLS_MAX_ITER + 1):
        g = [0.0] * (k + 1)
        H = [[0.0] * (k + 1) for _ in range(k + 1)]
        for xi, yi in zip(X, y):
            z = [1.0] + xi
            p = _sigmoid(sum(bj * zj for bj, zj in zip(b, z)))
            w = p * (1 - p)
            for a in range(k + 1):
                g[a] += (yi - p) * z[a]
                za = w * z[a]
                for c in range(a, k + 1):
                    H[a][c] += za * z[c]
        for a in range(k + 1):
            for c in range(a):
                H[a][c] = H[c][a]
        for j in range(1, k + 1):
            g[j] -= lam * b[j]
            H[j][j] += lam
        step = _solve(H, g)
        b = [bj + sj for bj, sj in zip(b, step)]
        if max(abs(s) for s in step) < IRLS_TOL:
            return {"coef": b, "iterations": it, "converged": True}
    return {"coef": b, "iterations": IRLS_MAX_ITER, "converged": False}


def prob(model: dict, f: dict | None) -> float | None:
    """The fitted probability for one row's features (None when the features are missing)."""
    if f is None:
        return None
    z = model["coef"][0]
    for j, name in enumerate(model["features"]):
        z += model["coef"][j + 1] * (f[name] - model["mean"][j]) / model["sd"][j]
    return _sigmoid(z)


def by_lead_tables(rows: list[dict], fc: list[bool]) -> dict:
    return {str(l): WSW.table((fc[i], rows[i]["obsEvent"]) for i in range(len(rows)) if rows[i]["lead"] == l) for l in LEADS}


def choose_threshold(rows: list[dict], probs: list) -> dict:
    """methods.C-S.threshold: the largest pooled CSI with FAR <= 0.5 at every lead that has a forecast event (ties to the larger
    p*); else the largest pooled CSI with pooled FAR <= 0.5; else none. A missing probability is 'no event'."""
    cands = []
    for p in P_GRID:
        fc = [q is not None and q >= p for q in probs]
        pooled = WSW.table(zip(fc, (r["obsEvent"] for r in rows)))
        lead_ok = all(t["far"] is None or t["far"] <= MAX_FAR for t in by_lead_tables(rows, fc).values())
        cands.append((p, pooled, lead_ok))
    for rule, ok in (("everyLead", lambda c: c[2]), ("pooled", lambda c: c[1]["far"] is not None and c[1]["far"] <= MAX_FAR)):
        feas = [c for c in cands if ok(c) and (c[1]["csi"] or 0) > 0]
        if feas:
            best = max(feas, key=lambda c: (c[1]["csi"], c[0]))
            return {"pStar": best[0], "thresholdRule": rule, "calCsi": round(best[1]["csi"], 4), "calPod": round(best[1]["pod"], 4),
                    "calFar": round(best[1]["far"], 4)}
    return {"pStar": None, "thresholdRule": "NO_FEASIBLE_THRESHOLD"}


def fit_model(rows: list[dict], names: tuple) -> dict:
    """One classifier (C-S or C-W) on CAL+H1 rows that have an observation. Returns a fit record (status FITTED or NOT_FITTED)."""
    use = [(r, features(r)) for r in rows if r.get("obsSpeed") is not None]
    fit_rows = [(r, f) for r, f in use if f is not None]
    ev = sum(1 for r, _ in fit_rows if r["obsEvent"])
    rec = {"features": list(names), "lambda": RIDGE_LAMBDA, "fitRows": len(fit_rows), "fitEventRows": ev,
           "rowsWithObsMissingPredictor": len(use) - len(fit_rows)}
    if len(fit_rows) < MIN_FIT_ROWS or ev < MIN_FIT_EVENTS:
        return dict(rec, status="NOT_FITTED", reason=f"{len(fit_rows)} rows / {ev} event rows (< {MIN_FIT_ROWS} / {MIN_FIT_EVENTS})")
    cols = [[f[n] for _, f in fit_rows] for n in names]
    mean = [sum(c) / len(c) for c in cols]
    sd = [math.sqrt(sum((x - m) ** 2 for x in c) / len(c)) for c, m in zip(cols, mean)]
    if any(s <= 0 for s in sd):
        return dict(rec, status="NOT_FITTED", reason="a feature has zero spread")
    X = [[(f[n] - m) / s for n, m, s in zip(names, mean, sd)] for _, f in fit_rows]
    try:
        lr = fit_logistic(X, [int(r["obsEvent"]) for r, _ in fit_rows])
    except (ArithmeticError, OverflowError, ValueError) as e:
        return dict(rec, status="NOT_FITTED", reason=f"Newton-Raphson failed ({e})")
    if not lr["converged"]:
        return dict(rec, status="NOT_FITTED", reason=f"no convergence in {IRLS_MAX_ITER} iterations")
    model = {"features": list(names), "mean": mean, "sd": sd, "coef": lr["coef"]}
    scored = [r for r, _ in use]
    th = choose_threshold(scored, [prob(model, f) for _, f in use])
    rec.update({"mean": [round(x, 8) for x in mean], "sd": [round(x, 8) for x in sd], "coef": [round(x, 8) for x in lr["coef"]],
                "iterations": lr["iterations"], **th})
    rec["status"] = "FITTED" if th["pStar"] is not None else "NOT_FITTED"
    if th["pStar"] is None:
        rec["reason"] = "NO_FEASIBLE_THRESHOLD"
    if names == ("x1",) and th["pStar"] is not None:
        b0, b1 = lr["coef"]
        lg = math.log(th["pStar"] / (1 - th["pStar"]))
        rec["impliedS10CutMS"] = round(mean[0] + sd[0] * (lg - b0) / b1, 4) if b1 else None
    return rec


def guard_fit_rows(rows: list[dict]) -> None:
    for r in rows:
        t = dt.datetime.strptime(r["init"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        v = dt.datetime.strptime(r["valid"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        if not (CAL_INITS[0] <= t <= CAL_INITS[1]) or v >= H2_START or v.hour not in NIGHT_HOURS:
            raise Refused(f"REFUSED: fit row init {r['init']} valid {r['valid']} is outside CAL+H1 night rows")


def fit_from_rows(rows: list[dict], acc: dict) -> dict:
    """fit:cal_h1. Refuses on CAL+H1 gaps (the operator re-fetches); otherwise always returns a record."""
    gap = completeness_gap(acc)
    if gap:
        raise Refused(f"REFUSED: CAL+H1 gap: {gap}; nothing is fitted on a gappy CAL+H1 (re-run the fetch for transient errors)")
    guard_fit_rows(rows)
    out = {m: fit_model(rows, FEATURES[m]) for m in ("C-S", "C-W")}
    out["status"] = out["C-S"]["status"]
    return out


def completeness_gap(acc: dict) -> str | None:
    """accounting.incomplete: R6's truth gap (missing day, > 5% / 15% station) or more than 1% of planned pairs missing."""
    why = WSW.truth_gap(acc)
    if why:
        return why
    if acc.get("plannedPairs") and acc.get("missingPairs", 0) / acc["plannedPairs"] > MAX_MISSING_PAIRS:
        return f"{acc['missingPairs']} of {acc['plannedPairs']} planned (init, lead) pairs missing (> {MAX_MISSING_PAIRS:.0%})"
    return None


# ---------------------------------------------------------------------------------------------------------------- scoring
def forecasts(r: dict, fit: dict) -> dict:
    """Yes/no per method; a missing input is 'no event forecast'."""
    f = features(r)
    out = {"B0": r.get("s10") is not None and r["s10"] >= T15}
    for m in ("C-S", "C-W"):
        mf = fit[m]
        if mf.get("status") != "FITTED":
            out[m] = False
            continue
        model = {"features": mf["features"], "mean": mf["mean"], "sd": mf["sd"], "coef": mf["coef"]}
        if m == "C-W":
            ff = {"x1": r["s10"]} if r.get("s10") is not None else None
        else:
            ff = f
        p = prob(model, ff)
        out[m] = p is not None and p >= mf["pStar"]
    return out


COLS = [f"{l}|{m}|{k}" for l in LEADS for m in METHODS for k in ("h", "m", "fa")]


def contributions(scored: list[dict], fc: list[dict]) -> list[tuple[tuple, list]]:
    ix = {c: i for i, c in enumerate(COLS)}
    out = []
    for r, f in zip(scored, fc):
        v = [0] * len(COLS)
        ob = r["obsEvent"]
        for m in METHODS:
            k = "h" if f[m] and ob else "m" if ob else "fa" if f[m] else None
            if k:
                v[ix[f"{r['lead']}|{m}|{k}"]] += 1
        out.append(((r["station"], r["valid"][:10]), v))
    return out


def resample_totals(contribs: list[tuple[tuple, list]], n: int = BOOT_N, seed: int = BOOT_SEED):
    """Block bootstrap (blocks = station x UTC valid date, sorted), n resamples with random.Random(seed) (R7's draw scheme)."""
    from collections import Counter
    blocks: dict[tuple, list] = {}
    for b, v in contribs:
        acc = blocks.setdefault(b, [0] * len(COLS))
        for i, x in enumerate(v):
            acc[i] += x
    keys = sorted(blocks)
    M = [blocks[k] for k in keys]
    B = len(keys)
    rng = random.Random(seed)
    tot = []
    for _ in range(n):
        picks = Counter(rng.randrange(B) for _ in range(B))
        row = [0] * len(COLS)
        for j, c in picks.items():
            mj = M[j]
            for i in range(len(COLS)):
                row[i] += c * mj[i]
        tot.append(row)
    return tot, B


def _pct(xs, p):
    xs = sorted(xs)
    return round(WSW.quantile(xs, p / 100.0), 4) if xs else None


def bootstrap(scored: list[dict], fc: list[dict], n: int = BOOT_N, seed: int = BOOT_SEED) -> dict:
    tot, nblocks = resample_totals(contributions(scored, fc), n, seed)
    ix = {c: i for i, c in enumerate(COLS)}

    def csi(row, l, m):
        h, mi, fa = (row[ix[f"{l}|{m}|{k}"]] for k in ("h", "m", "fa"))
        return h / (h + mi + fa) if h + mi + fa else 0.0
    out = {"resamples": n, "seed": seed, "blocks": "station x UTC valid date", "nBlocks": nblocks, "lowerPercentile": LOWER_PCT,
           "csiCsMinusB0": {}, "csiCsMinusCw": {}}
    for l in LEADS:
        d = [csi(r, l, "C-S") - csi(r, l, "B0") for r in tot]
        e = [csi(r, l, "C-S") - csi(r, l, "C-W") for r in tot]
        out["csiCsMinusB0"][str(l)] = {"lowerBound": _pct(d, LOWER_PCT), "median": _pct(d, 50), "p97_5": _pct(d, 97.5)}
        out["csiCsMinusCw"][str(l)] = {"p2_5": _pct(e, 2.5), "median": _pct(e, 50), "p97_5": _pct(e, 97.5)}
    return out


def _r(x):
    return None if x is None else round(x, 4)


def score(rows: list[dict], fit: dict, acc: dict, boot_n: int = BOOT_N) -> dict:
    """score:pw: metrics, dimension 1 gate, bootstrap and the decision (protocol decision.precedence)."""
    res = {"labels": LABELS, "windowLabel": WINDOW_LABEL, "accounting": {k: v for k, v in acc.items() if not k.endswith("Keys")}}
    if fit.get("C-S", {}).get("status") != "FITTED":
        res.update({"outcome": "NOT_FITTED", "why": fit.get("C-S", {}).get("reason")})
        return res
    scored = [r for r in rows if r.get("obsSpeed") is not None]
    for r in scored:
        r["obsEvent"] = r["obsSpeed"] >= T15
    fc = [forecasts(r, fit) for r in scored]
    metrics = {}
    for m in METHODS:
        bl = by_lead_tables(scored, [f[m] for f in fc])
        metrics[m] = {"byLead": {l: {k: (_r(v) if isinstance(v, float) else v) for k, v in t.items()} for l, t in bl.items()},
                      "pooled": WSW.table((f[m], r["obsEvent"]) for f, r in zip(fc, scored)),
                      "rubricDim1Gate": {l: bool(t["pod"] is not None and t["pod"] >= 0.5 and (t["far"] is None or t["far"] <= 0.5))
                                         for l, t in bl.items()},
                      "rubricDim1GatePass": WSW.scoreboard_gate(bl), "wi4Credit": WSW.wi4_credit(bl)}
    res["metrics"] = metrics
    gap = completeness_gap(acc)
    events = {str(l): metrics["B0"]["byLead"][str(l)]["obsEvents"] for l in LEADS}
    res["observedEventsByLead"] = events
    if gap:
        res.update({"outcome": "INCOMPLETE", "why": gap})
        return res
    if min(events.values()) < MIN_EVENTS_PER_LEAD:
        res.update({"outcome": "INSUFFICIENT_EVENTS", "why": f"observed events by lead {events} (< {MIN_EVENTS_PER_LEAD} at a lead)"})
        return res
    bs = bootstrap(scored, fc, boot_n)
    res["bootstrap"] = bs
    ok = all(bs["csiCsMinusB0"][str(l)]["lowerBound"] is not None and bs["csiCsMinusB0"][str(l)]["lowerBound"] > 0 for l in LEADS)
    res["outcome"] = "SUPPORTED" if ok else "NOT_SUPPORTED"
    res["why"] = "Bonferroni lower bound of CSI(C-S) - CSI(B0) > 0 at every lead" if ok else \
        "the Bonferroni lower bound of CSI(C-S) - CSI(B0) is <= 0 at one or more leads"
    res["dim1Gate"] = {m: metrics[m]["rubricDim1GatePass"] for m in ("B0", "C-S")}
    return res


# ----------------------------------------------------------------------------------------------------- run-ledger plumbing
def _open_ledger(forbid_under=()) -> "PRL.Ledger":
    return PRL.Ledger.for_brain("wind", PROTOCOL_ID, REGISTERED_SHA256, repo=REPO, forbid_under=forbid_under, result_steps=RESULT_STEPS)


def guard_clock(led) -> None:
    es = led.entries()
    now = _utcnow()
    if es and now < WSW._utc_of(es[-1]):
        raise Refused(f"REFUSED: the system clock {now:%Y-%m-%dT%H:%M:%SZ} is earlier than the newest ledger entry {es[-1]['utc']}")


def guard_busy_minute() -> None:
    m = _utcnow().minute
    if m >= BUSY_FROM_MINUTE:
        raise Refused(f"REFUSED: minute :{m:02d} UTC; a fetch starts only between :00 and :35 (Pulse busy minutes :40-:59)")


def guard_r8_out(out: str) -> str:
    real = os.path.realpath(out)
    parts = set(Path(real).parts[:-1])
    if os.path.basename(real) != OUT_NAME or parts & {"wsw-2026-11-25-r6", "wsw-2026-12-11-r7"}:
        raise Refused(f"REFUSED: --out must be the research folder's {OUT_NAME} (got {out})")
    return out


def began(led, step: str, key: str) -> bool:
    return any(e["step"] == step and e["key"] == key and e["status"] == PRL.STARTED for e in led.entries())


def code_identity() -> dict:
    import subprocess
    out = {"runnerSha256": sha256_file(os.path.abspath(__file__)), "r6RunnerSha256": sha256_file(os.path.abspath(WSW.__file__)),
           "ledgerModuleSha256": sha256_file(PRL.__file__), "windRuntime": PRL.sha256_tree(os.path.join(WSW.WIND_RUNTIME, "sector_wind"))}
    try:
        out["gitCommit"] = subprocess.run(["git", "-C", REPO, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        out["gitDirty"] = bool(subprocess.run(["git", "-C", REPO, "status", "--porcelain", "--", "tools/research", "brains/wind/runtime",
                                               "docs/brains/wind-strong-wind"], capture_output=True, text=True, check=True).stdout.strip())
    except Exception:
        out["gitCommit"], out["gitDirty"] = "UNKNOWN (not a git checkout)", None
    return out


def input_files(store_root: str, out: str) -> dict:
    from pathlib import Path
    return {"nbm": Path(store_root, "nbm"), "metar": Path(store_root, "metar"), "grids": Path(store_root, "grids"),
            "stations": Path(out, "pw", STATIONS_FILE), "lakes.json": Path(WSW.LAKES_JSON), "runner": Path(os.path.abspath(__file__)),
            "r6Runner": Path(os.path.abspath(WSW.__file__)), "ledgerModule": Path(PRL.__file__),
            "windRuntime": Path(WSW.WIND_RUNTIME, "sector_wind")}


_sleep = time.sleep


def pending_path(led, key: str, kind: str) -> str:
    d = os.path.join(str(led.dir), f"{PROTOCOL_ID}.pending")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{key.replace(':', '_')}.{kind}.md")


def publish(led, key: str, kind: str, text: str) -> str:
    p = pending_path(led, key, kind)
    if os.path.exists(p) and open(p).read() != text:
        raise Refused(f"REFUSED: a different pending {kind} text for {key} already exists ({p})")
    with open(p, "w") as fh:
        fh.write(text)
    print(f"POST ONCE on {PRL.ANCHOR_REPO}#{PRL.ANCHOR_ISSUE} (research record; never edit or repost): {p}", flush=True)
    return p


def await_listed(confirm, limit: float = WAIT_LIMIT_SECONDS) -> dict:
    waited = 0.0
    while True:
        try:
            return confirm()
        except PRL.RepeatDetected:
            raise
        except PRL.LedgerRefusal as e:
            if "not listed yet" not in str(e) or waited >= limit:
                raise
        _sleep(WAIT_SECONDS)
        waited += WAIT_SECONDS


def result_step(led, step: str, key: str, args: dict, inputs: dict, compute):
    """R6/R7 sequence: begin -> start posted and confirmed -> compute -> complete -> result posted and confirmed."""
    run = led.begin(step, key, args, inputs)
    try:
        publish(led, key, "start", led.start_text(step, key))
        await_listed(lambda: led.confirm_started(step, key))
        outputs, result = compute(run)
    except BaseException as e:
        try:
            led.abort_before_result(step, key, f"{type(e).__name__}: {e}"[:300])
        except PRL.LedgerRefusal:
            pass
        raise
    entry = led.complete(step, key, outputs, result)
    publish(led, key, "result", led.result_text(step, key))
    try:
        await_listed(lambda: led.confirm_result(step, key))
    except PRL.LedgerRefusal as e:
        print(f"Run result for {key} not confirmed yet ({e}); post it once, then run confirm-result", file=sys.stderr)
    return entry, run


def guard_select(led) -> dict:
    try:
        return led.require("select", "select:pw")
    except PRL.LedgerRefusal as e:
        raise Refused(f"REFUSED: no counted PW3 station selection in the run ledger ({e}); run `select` first")


def guard_pw_stations(led, out: str) -> tuple[dict, dict]:
    recorded = guard_select(led)["outputs"]["stations"]
    path = os.path.join(out, "pw", STATIONS_FILE)
    if not os.path.exists(path) or sha256_file(path) != recorded:
        raise Refused(f"REFUSED: {STATIONS_FILE} in --out/pw is missing or differs from the counted selection ({recorded})")
    doc = json.load(open(path))
    if doc.get("protocolSha256") != REGISTERED_SHA256 or doc.get("schema") != STATIONS_SCHEMA:
        raise Refused("REFUSED: the PW3 station document was made under a different protocol")
    return doc, pw3_config(doc)


def guard_fit_sha(led, out: str, given: str | None) -> tuple[dict, str]:
    try:
        recorded = led.require("fit", "fit:cal_h1")["outputs"]["fit"]
    except PRL.LedgerRefusal as e:
        raise Refused(f"REFUSED: no counted fit in the run ledger ({e})")
    if not given or given.strip().lower() != recorded:
        raise Refused(f"REFUSED: --fit-sha {given} is not the counted fit in the run ledger ({recorded})")
    fit, fsha = WSW.load_fit(os.path.join(out, FIT_FILE), REGISTERED_SHA256)
    if fsha != recorded:
        raise Refused(f"REFUSED: the fit file in --out ({fsha}) is not the counted fit ({recorded})")
    return fit, fsha


def guard_fitted(fit: dict) -> None:
    if fit.get("C-S", {}).get("status") != "FITTED":
        raise Refused(f"REFUSED: C-S is NOT_FITTED ({fit.get('C-S', {}).get('reason')}); the outcome is NOT_FITTED and no PW3 data is fetched")


def guard_smoke(led, out: str) -> dict:
    done = [e for e in led.entries() if e["step"] == "fetch" and e["key"] == "fetch:pw:smoke" and e["status"] == PRL.COMPLETED]
    if not done:
        raise Refused("REFUSED: fetch:pw:smoke has not completed; run the smoke step first")
    path = os.path.join(out, "pw", SMOKE_FILE)
    if not os.path.exists(path) or sha256_file(path) != done[0]["outputs"].get("smoke"):
        raise Refused(f"REFUSED: {SMOKE_FILE} in --out differs from the completed smoke step")
    sm = json.load(open(path))
    proj = sm.get("projectedWindowBytes")
    if proj is None or proj > SMOKE_STOP_BYTES:
        raise Refused(f"REFUSED: the smoke projection {proj} bytes is missing or above {SMOKE_STOP_BYTES}; stop and report")
    return sm


# --------------------------------------------------------------------------------------------------- runtime (lazy imports)
def _runtime():
    if WSW.WIND_RUNTIME not in sys.path:
        sys.path.insert(0, WSW.WIND_RUNTIME)
    from sector_wind import grib, ingest, interp, store, validate   # numpy + eccodes
    return grib, ingest, interp, store, validate


def pair_key(lake: str, init: dt.datetime, lead: int) -> str:
    return f"nbm/{lake}/{init:%Y%m%d%H}f{lead:02d}.json.gz"


def ingest_pair(st, cfg: dict, init: dt.datetime, lead: int) -> str:
    """One (init, lead): the three core fields, one object per lake/carrier. Returns 'complete' or the error."""
    import numpy as np
    grib, ingest, _, _, _ = _runtime()
    from sector_wind import DECODER_VERSION, SCHEMA
    url = ingest.NBM_CORE.format(d=f"{init:%Y%m%d}", h=init.hour, f=lead)
    step = f"{lead} hour fcst"
    try:
        ent = grib.read_idx(url)
        fl = {}
        for var, level, name in NBM_FIELDS:
            e = grib.find(ent, var, level, "", step)
            if e is None or e.end == "":
                raise grib.DecodeError(f"{var} {level} deterministic not in {url}.idx")
            fl[name] = grib.decode(grib.fetch(url, (e.start, e.end)))
        keys = {f.grid_key for f in fl.values()}
        if len(keys) != 1:
            raise grib.DecodeError(f"fields on different grids {sorted(keys)}")
        spd = fl["speedMS"]
        nx = int(spd.grid_key.split(":")[1].split("x")[0])
        ratio = grib.row_scramble_ratio(spd.values, grib.cells_in_bbox(spd.grid_key, tuple(next(iter(cfg["lakes"].values()))["bbox"])), nx)
        if not (ratio < 3.0):
            raise grib.DecodeError(f"decoder self-check failed (row/col ratio {ratio:.2f})")
    except (grib.FetchError, grib.DecodeError) as e:
        st.append_ledger({"product": "NBM", "cycle": f"{init:%Y-%m-%dT%H:%M:%SZ}", "lead": lead, "status": "failed", "error": str(e)[:200]})
        return str(e)[:200]
    retrieved = ingest._now()
    for lake, lc in cfg["lakes"].items():
        cells = ingest._ensure_grid_manifest(st, "nbm", lake, lc["bbox"], spd.grid_key, 2.5)
        so = {}
        for _, _, name in NBM_FIELDS:
            f = fl[name]
            v = f.values[cells].copy()
            if name == "dirFromDeg":
                v[fl["speedMS"].values[cells] < 0.5] = np.nan
            so[name] = ingest._round(np.where(f.missing[cells], np.nan, v), 0 if name == "dirFromDeg" else 2)
        obj = {"schema": SCHEMA, "kind": "forecast", "model": "NBM", "modelVersion": ingest.nbm_version(init), "producer": PROTOCOL_ID,
               "fields": "core WIND/WDIR 10 m, WIND 80 m (deterministic)", "lake": lake,
               "initTime": f"{init:%Y-%m-%dT%H:%M:%SZ}", "leadHours": lead,
               "validTime": f"{init + dt.timedelta(hours=lead):%Y-%m-%dT%H:%M:%SZ}", "retrievedAt": f"{retrieved:%Y-%m-%dT%H:%M:%SZ}",
               "decoderVersion": DECODER_VERSION, "grid": f"grids/nbm/{lake}.json", "status": "complete", "step": so}
        st.put_json(pair_key(lake, init, lead), obj)
    st.append_ledger({"product": "NBM", "cycle": f"{init:%Y-%m-%dT%H:%M:%SZ}", "lead": lead, "status": "complete"})
    return "complete"


def do_fetch(window: str, out: str, pairs, budget, min_free_gb: float = WSW.DEFAULT_MIN_FREE_GB, opener=None,
             cfg: dict | None = None) -> dict:
    """Fetch the pairs and their observation days into <out>/<window>/store through R6's budgeted, host-checked fetch."""
    grib, ingest, _, store, _ = _runtime()
    for u in (ingest.NBM_CORE, ingest.IEM):
        WSW.check_host(u)
    real = (grib.fetch, ingest.fetch)
    guarded = WSW.budgeted_fetch(budget, grib.FetchError, opener)
    grib.fetch = ingest.fetch = guarded

    def _on_signal(signum, frame):
        budget.save()
        raise SystemExit(128 + signum)
    old = {s: signal.signal(s, _on_signal) for s in (signal.SIGTERM, signal.SIGINT)}
    done = failed = days = 0
    nbm_bytes = metar_bytes = 0
    errors = []
    try:
        cfg = cfg if cfg is not None else ingest.load_config(WSW.LAKES_JSON)
        st = store.LocalStore(os.path.join(out, window, "store"))
        for t, lead in pairs:
            if all((st.get_json(pair_key(lk, t, lead)) or {}).get("status") == "complete" for lk in cfg["lakes"]):
                continue
            WSW.guard_free_space(out, min_free_gb)
            b0 = budget.bytes
            r = ingest_pair(st, cfg, t, lead)
            nbm_bytes += budget.bytes - b0
            done += 1
            if r != "complete":
                failed += 1
                errors.append({"init": f"{t:%Y-%m-%dT%H:%M:%SZ}", "lead": lead, "error": r})
            budget.save()
        for d in obs_days(window, pairs):
            if not st.exists(f"metar/{d:%Y%m%d}.json.gz"):
                WSW.guard_free_space(out, min_free_gb)
                b0 = budget.bytes
                ingest.ingest_metar_day(st, cfg, dt.datetime(d.year, d.month, d.day, tzinfo=UTC))
                metar_bytes += budget.bytes - b0
                days += 1
                budget.save()
        st.flush_ledger()
    finally:
        grib.fetch, ingest.fetch = real
        for s, h in old.items():
            signal.signal(s, h)
        budget.save()
    return {"window": window, "pairsFetched": done, "pairsFailed": failed, "errors": errors[:50], "metarDaysFetched": days,
            "nbmBytes": nbm_bytes, "metarBytes": metar_bytes,
            "budget": {"bytes": budget.bytes, "attempts": budget.attempts, "hours": round(budget.seconds() / 3600, 2)}}


def smoke_document(pairs, res: dict, psha: str) -> dict:
    n_all, d_all = len(night_pairs("pw")), len(obs_days("pw"))
    proj = round(res["nbmBytes"] / max(res["pairsFetched"], 1) * n_all + res["metarBytes"] / max(res["metarDaysFetched"], 1) * d_all) \
        if res["nbmBytes"] else None
    return {"schema": "sector-wind-wsw-r8-smoke-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS,
            "validDate": f"{SMOKE_DATE}", "pairs": len(pairs), "pairsFailed": res["pairsFailed"], "nbmBytes": res["nbmBytes"],
            "metarBytes": res["metarBytes"], "projectedWindowBytes": proj, "stopIfProjectedAbove": SMOKE_STOP_BYTES}


def build_rows(window: str, store_root: str, cfg: dict | None = None) -> tuple[list[dict], dict]:
    """Rows for every planned (init, lead) x station from the store (read only), with the accounting."""
    _, ingest, interp, store, validate = _runtime()
    cfg = cfg if cfg is not None else ingest.load_config(WSW.LAKES_JSON)
    if not os.path.isdir(store_root):
        raise Refused(f"REFUSED: store folder {store_root} not found")
    st = store.LocalStore(store_root)
    pairs = night_pairs(window)
    days = obs_days(window, pairs)
    lo, hi = dt.datetime.combine(days[0], dt.time(), UTC), dt.datetime.combine(days[-1], dt.time(23, 59), UTC)
    obs = {k: v for k, v in validate.load_obs(st, lo, hi).items() if k[1] < H2_START}
    by_lake: dict[str, list[str]] = {}
    for sid, s in cfg["stations"].items():
        by_lake.setdefault(s["lake"], []).append(sid)
    acc = {"plannedPairs": len(pairs), "plannedRows": len(pairs) * sum(len(v) for v in by_lake.values()),
           "plannedRowsPerStation": len(pairs), "plannedObsDays": len(days),
           "missingObsDays": [f"{d:%Y-%m-%d}" for d in days if not st.exists(f"metar/{d:%Y%m%d}.json.gz")],
           "missingPairs": 0, "missingPairKeys": [], "rowsBuilt": 0, "rowsNotBuilt": 0, "obsMissing": 0,
           "obsMissingByStation": {s: 0 for s in cfg["stations"]}, "s10Missing": 0, "s80Missing": 0,
           "weightsNotBilinear": 0}
    wts, rows = {}, []
    for t, lead in pairs:
        objs = {lake: st.get_json(pair_key(lake, t, lead)) for lake in cfg["lakes"]}
        if any(not o or o.get("status") != "complete" for o in objs.values()):
            acc["missingPairs"] += 1
            acc["missingPairKeys"].append(f"{t:%Y%m%d%H}f{lead:02d}")
        vt = t + dt.timedelta(hours=lead)
        for lake, c in objs.items():
            if not c or c.get("status") != "complete":
                for sid in by_lake.get(lake, []):        # a missing pair is scored as 'no event forecast' (counted)
                    o = obs.get((sid, vt))
                    acc["rowsNotBuilt"] += 1
                    acc["obsMissing"] += o is None
                    acc["obsMissingByStation"][sid] += o is None
                    for k in ("s10Missing", "s80Missing"):
                        acc[k] += 1
                    rows.append({"station": sid, "lake": lake, "init": f"{t:%Y-%m-%dT%H:%M:%SZ}", "lead": lead,
                                 "valid": f"{vt:%Y-%m-%dT%H:%M:%SZ}", "nbmVersion": None, "obsSpeed": None if not o else o["speedMS"],
                                 "s10": None, "s80": None, "weights": None, "pairMissing": True})
                continue
            if lake not in wts:
                g = st.get_json(c["grid"])
                ci = interp.CutoutIndex(g["cells"], g["lat"], g["lon"], g["nx"])
                wts[lake] = {s: ci.weights(cfg["stations"][s]["lat"], cfg["stations"][s]["lon"]) for s in by_lake.get(lake, [])}
            so = c["step"]
            for sid, w in wts[lake].items():
                o = obs.get((sid, vt))
                s10, _ = interp.blend_wind(so["speedMS"], so["dirFromDeg"], w)
                s80 = interp.blend(so["wind80MS"], w)
                if w.method != "bilinear":
                    acc["weightsNotBilinear"] += 1
                    if window == "pw":
                        s10 = s80 = None                   # R6 carrier rule: not a point value, counted as missing
                acc["obsMissing"] += o is None
                acc["obsMissingByStation"][sid] += o is None
                acc["s10Missing"] += s10 is None
                acc["s80Missing"] += s80 is None
                rows.append({"station": sid, "lake": lake, "init": f"{t:%Y-%m-%dT%H:%M:%SZ}", "lead": lead, "valid": f"{vt:%Y-%m-%dT%H:%M:%SZ}",
                             "nbmVersion": c.get("modelVersion"), "obsSpeed": None if not o else o["speedMS"],
                             "s10": s10, "s80": s80, "weights": w.method})
    acc["rowsBuilt"] = sum(1 for r in rows if not r.get("pairMissing"))
    return rows, acc


# ---------------------------------------------------------------------------------------------------------------------- CLI
def _budget(led, window: str, max_bytes: int = WSW.BUDGET_BYTES):
    return WSW.Budget(os.path.join(str(led.dir), f"{PROTOCOL_ID}.budget-{window}.json"), max_bytes=max_bytes)


def fetch_metadata(budget, opener=None) -> dict:
    """select: the IEM listings and the GHCNh inventory, through the budgeted fetch with the NCEI host added for this step only."""
    saved = WSW.ALLOWED_HOSTS
    WSW.ALLOWED_HOSTS = set(saved) | {NCEI_HOST}
    try:
        fetch = WSW.budgeted_fetch(budget, Refused, opener)
        raw = {net: fetch(WSW.IEM_NETWORK.format(network=net), timeout=120) for net in WSW.PW_NETWORKS + WSW.COORD_NETWORKS}
        raw["ghcnh-inventory.txt"] = fetch(GHCNH_INVENTORY, timeout=600)
        budget.save()
    finally:
        WSW.ALLOWED_HOSTS = saved
    return raw


def _cmd_select(a, psha, led) -> int:
    from pathlib import Path
    key = key_for("select", "pw")
    if not (a.w_now_3_stations and a.r6_pw_stations and a.r7_pw2_stations):
        raise Refused("REFUSED: select needs --w-now-3-stations, --r6-pw-stations and --r7-pw2-stations (all sha256 pinned)")
    csv_path, r6_path, r7_path = (os.path.realpath(x) for x in (a.w_now_3_stations, a.r6_pw_stations, a.r7_pw2_stations))
    w_now_3 = WSW.read_w_now_3(csv_path)
    extra = read_pinned_stations(r6_path, R6_PW_STATIONS_SHA256, R6_PW_IDS, "R6 PW") + \
        read_pinned_stations(r7_path, R7_PW2_STATIONS_SHA256, R7_PW2_IDS, "R7 PW2")
    WSW.check_points()
    stations_path = os.path.join(a.out, "pw", STATIONS_FILE)
    meta_dir = os.path.join(a.out, "pw", "metadata")
    files = {"r6PwStations": Path(r6_path), "r7Pw2Stations": Path(r7_path), "wNow3Stations": Path(csv_path), "points.json": Path(WSW.POINTS_JSON),
             "lakes.json": Path(WSW.LAKES_JSON), "runner": Path(os.path.abspath(__file__)), "r6Runner": Path(os.path.abspath(WSW.__file__)),
             "ledgerModule": Path(PRL.__file__)}
    led.bind_inputs("select", key, files)

    def compute(run):
        if os.path.exists(stations_path):
            raise Refused(f"REFUSED: {STATIONS_FILE} already exists in --out/pw; it is never overwritten")
        raw = fetch_metadata(_budget(led, "select", SELECT_BUDGET_BYTES))
        os.makedirs(meta_dir, exist_ok=True)
        shas = {}
        for name, b in raw.items():
            fn = name if name.endswith(".txt") else f"{name}.geojson"
            with open(os.path.join(meta_dir, fn), "xb") as fh:
                fh.write(b)
            shas[name] = sha256_bytes(b)
        inv = parse_ghcnh_inventory(raw["ghcnh-inventory.txt"].decode("latin-1"))
        lag_ok, lag_share = inventory_lag_ok(inv)
        if not lag_ok:
            raise Refused(f"REFUSED: the GHCNh inventory covers 2026-02 for only {lag_share:.1%} of US stations (< {LAG_SHARE:.0%})")
        listings = {net: WSW.parse_network_listing(raw[net], net) for net in WSW.PW_NETWORKS + WSW.COORD_NETWORKS}
        presence = {net: parse_presence(raw[net], net) for net in WSW.PW_NETWORKS}
        sel = select_pw3(listings, presence, inv, w_now_3, extra)
        doc = {"schema": STATIONS_SCHEMA, "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS, "runNumber": run,
               "selectedAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}",
               "rule": {"candidates": list(WSW.PW_NETWORKS), "archiveBeginOnOrBefore": WSW.PW_ARCHIVE_BEGIN_MAX, "bufferKm": WSW.PW_BUFFER_KM,
                        "salt": PW3_SALT, "count": WSW.PW_COUNT, "maxPerState": WSW.PW_MAX_PER_STATE, "carrierBoxDeg": WSW.PW_BOX_DEG,
                        "presence": ["online", "archive_end null", "METAR_RESET_MINUTE", "GHCNH_ID",
                                     "GHCNh count >= 24 x days in each of " + ", ".join(f"{y}-{m:02d}" for y, m in PRESENCE_MONTHS)],
                        "excluded": ["frozen 8", "W-NOW-3", "points.json", "iem-wind", "R6 PW", "R7 PW2", "25 km buffer around all of them"]},
               "metadata": {name: {"path": os.path.join(meta_dir, name if name.endswith('.txt') else f'{name}.geojson'), "sha256": s}
                            for name, s in shas.items()},
               "inventoryFeb2026Share": lag_share,
               "exclusionSources": {"lakesJsonSha256": WSW.LAKES_JSON_SHA256, "pointsJsonSha256": WSW.POINTS_JSON_SHA256,
                                    "wNow3Stations": {"path": csv_path, "sha256": WSW.W_NOW_3_STATIONS_SHA256},
                                    "r6PwStations": {"path": r6_path, "sha256": R6_PW_STATIONS_SHA256},
                                    "r7Pw2Stations": {"path": r7_path, "sha256": R7_PW2_STATIONS_SHA256}},
               "counts": dict(sel["counts"], presenceFailed=len(sel["presenceFailed"])), "presenceFailed": sel["presenceFailed"],
               "perState": sel["perState"], "dropped": sel["dropped"], "eligibleRanking": sel["eligibleRanking"], "stations": sel["stations"],
               "transferCaveat": "PW3 stations are not the home-lake stations (NBM v4.3 cool-season nights at inland AL/TN/MS/GA stations)."}
        doc["config"] = pw3_config(doc)
        WSW._write_once(stations_path, doc)
        return {"stations": Path(stations_path)}, {"stations": [s["id"] for s in sel["stations"]], "perState": sel["perState"],
                                                  "counts": doc["counts"], "runNumber": run}
    entry, run = result_step(led, "select", key, {"window": "pw", "r6": r6_path, "r7": r7_path, "wNow3": csv_path}, files, compute)
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], "result": entry["result"]}, indent=1))
    return 0


def _cmd_fetch(a, psha, led) -> int:
    from pathlib import Path
    if not a.month:
        raise Refused("REFUSED: fetch needs --month (a fixed key, or 'smoke' for the past window)")
    key = key_for("fetch", a.window, a.month)
    guard_busy_minute()
    guard_select(led)
    cfg = guard_pw_stations(led, a.out)[1] if a.window == "pw" else None
    smoke = a.month == "smoke"
    if a.window == "pw":
        guard_fitted(guard_fit_sha(led, a.out, a.fit_sha)[0])
        if smoke and os.path.exists(os.path.join(a.out, "pw", SMOKE_FILE)):
            raise Refused(f"REFUSED: {SMOKE_FILE} already exists; the smoke result is never overwritten")
        if not smoke:
            guard_smoke(led, a.out)
    if began(led, "rows", "rows:pw") if a.window == "pw" else began(led, "fit", "fit:cal_h1"):
        raise Refused("REFUSED: the inputs of this window are fixed (rows or fit has begun); no further fetch")
    pairs = month_pairs(a.window, a.month)
    free = WSW.guard_free_space(a.out, a.min_free_gb)
    led.begin("fetch", key, {"window": a.window, "month": a.month, "pairs": len(pairs)})
    try:
        res = do_fetch(a.window, a.out, pairs, _budget(led, a.window), a.min_free_gb, cfg=cfg)
        outputs = None
        if smoke:
            p = os.path.join(a.out, "pw", SMOKE_FILE)
            WSW._write_once(p, smoke_document(pairs, res, psha))
            outputs = {"smoke": Path(p)}
    except BaseException as e:
        led.abort_before_result("fetch", key, f"{type(e).__name__}: {e}"[:300])
        raise
    if res.get("pairsFailed") and not smoke:
        # review of #286: failed pairs get FETCH_RETRIES re-runs (stored pairs are kept and skipped). After that the month completes
        # with its failures recorded in a write-once file, and the protocol's completeness rule (<= 1% of pairs missing) decides.
        prior = sum(1 for e in led.entries() if e["step"] == "fetch" and e["key"] == key and e["status"] == PRL.ABORTED
                    and "pairs failed" in str(e.get("reason") or ""))
        if prior < FETCH_RETRIES:
            led.abort_before_result("fetch", key, f"{res['pairsFailed']} pairs failed; re-run this month")
            print(json.dumps(res, indent=1))
            raise Refused(f"REFUSED: {res['pairsFailed']} pairs failed in {key}; re-run the same fetch command "
                          f"(stored pairs are kept; retry {prior + 1} of {FETCH_RETRIES})")
        p = os.path.join(a.out, a.window, f"fetch-failures-{a.month}.json")
        WSW._write_once(p, {"key": key, "pairsFailed": res["pairsFailed"], "errors": res.get("errors", []),
                            "afterRetries": FETCH_RETRIES, "rule": "the completeness rule (<= 1% of pairs missing) decides at fit/rows"})
        outputs = dict(outputs or {}, failures=Path(p))
    led.complete("fetch", key, outputs)
    res.update({"freeGbBefore": round(free, 1), "key": key})
    print(json.dumps(res, indent=1))
    return 0


def _cmd_fit(a, psha, led) -> int:
    from pathlib import Path
    guard_select(led)
    done = {e["key"] for e in led.entries() if e["step"] == "fetch" and e["status"] == PRL.COMPLETED}
    todo = [m for m in FETCH_MONTHS["cal_h1"] if f"fetch:cal_h1:{m}" not in done]
    if todo:
        raise Refused(f"REFUSED: CAL+H1 months not completed: {', '.join(todo)}; fetch them before fit")
    fit_path = os.path.join(a.out, FIT_FILE)
    src = os.path.join(a.out, "cal_h1", "store")
    files = {"nbm": Path(src, "nbm"), "metar": Path(src, "metar")}
    led.bind_inputs("fit", "fit:cal_h1", files)

    def compute(run):
        if os.path.exists(fit_path):
            raise Refused("REFUSED: a fit file already exists in --out")
        rows, acc = build_rows("cal_h1", src)
        for r in rows:
            r["obsEvent"] = r.get("obsSpeed") is not None and r["obsSpeed"] >= T15
        fit = fit_from_rows(rows, acc)
        fit.update({"schema": "sector-wind-wsw-r8-fit-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS,
                    "window": "CAL+H1 hourly inits 2026-05-06T00Z..2026-10-06T23Z, night valid hours 01..08 UTC before 2026-10-07, 8 frozen stations",
                    "accounting": {k: v for k, v in acc.items() if not k.endswith("Keys")}, "runNumber": run,
                    "frozenAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}"})
        WSW._write_once(fit_path, fit)
        summ = {m: {k: fit[m].get(k) for k in ("status", "reason", "pStar", "thresholdRule", "calCsi", "fitRows", "fitEventRows", "coef")}
                for m in ("C-S", "C-W")}
        return {"fit": Path(fit_path)}, dict(summ, runNumber=run)
    entry, run = result_step(led, "fit", "fit:cal_h1", {"source": "fetched", "storePath": src}, files, compute)
    print(f"fit sha256 {entry['outputs']['fit']} (run {run}, counted {entry['counted']}). Post it on Sector_Ops #51 before any PW3 fetch.")
    return 0


def _cmd_rows(a, psha, led) -> int:
    from pathlib import Path
    cfg = guard_pw_stations(led, a.out)[1]
    fit, fsha = guard_fit_sha(led, a.out, a.fit_sha)
    guard_fitted(fit)
    guard_smoke(led, a.out)
    key = key_for("rows", "pw")
    store_root = os.path.join(a.out, "pw", "store")
    rows_path, acc_path = os.path.join(a.out, "pw", "rows.jsonl"), os.path.join(a.out, "pw", "accounting.json")
    files = input_files(store_root, a.out)
    led.bind_inputs("rows", key, files)

    def compute(run):
        if os.path.exists(rows_path) or os.path.exists(acc_path):
            raise Refused("REFUSED: rows are already recorded in --out; they are never overwritten")
        rows, acc = build_rows("pw", store_root, cfg)
        with open(rows_path, "x") as fh:
            fh.writelines(json.dumps(r, sort_keys=True) + "\n" for r in rows)
        WSW._write_once(acc_path, acc)
        summary = {k: v for k, v in acc.items() if not k.endswith("Keys") and k not in ("obsMissingByStation", "missingObsDays")}
        summary.update({"missingObsDays": len(acc["missingObsDays"]), "runNumber": run})
        return {"rows": Path(rows_path), "accounting": Path(acc_path)}, summary
    entry, run = result_step(led, "rows", key, {"fitSha256": fsha, "window": "pw"}, files, compute)
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], **entry["outputs"]}, indent=1))
    return 0


def _cmd_score(a, psha, led) -> int:
    from pathlib import Path
    guard_pw_stations(led, a.out)
    fit, fsha = guard_fit_sha(led, a.out, a.fit_sha)
    rkey, key = key_for("rows", "pw"), key_for("score", "pw")
    try:
        rows_entry = led.require("rows", rkey)
    except PRL.LedgerRefusal as e:
        raise Refused(f"REFUSED: no counted rows for this window ({e})")
    ihash = led.check_inputs("rows", rkey, input_files(os.path.join(a.out, "pw", "store"), a.out))
    rows_path, acc_path = os.path.join(a.out, "pw", "rows.jsonl"), os.path.join(a.out, "pw", "accounting.json")
    for path, name in ((rows_path, "rows"), (acc_path, "accounting")):
        if not os.path.exists(path) or sha256_file(path) != rows_entry["outputs"][name]:
            raise Refused(f"REFUSED: {os.path.basename(path)} differs from the counted rows entry")
    res_path = os.path.join(a.out, "pw", "wsw-r8-result.json")
    inputs = {"fit": fsha, "rows": rows_entry["outputs"]["rows"], "accounting": rows_entry["outputs"]["accounting"]}

    def compute(run):
        if os.path.exists(res_path):
            raise Refused("REFUSED: a result is already recorded in --out")
        rows = [json.loads(l) for l in open(rows_path) if l.strip()]
        res = score(rows, fit, json.load(open(acc_path)))
        res.update({"schema": "sector-wind-wsw-r8-result-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "fitSha256": fsha,
                    "rowsSha256": inputs["rows"], "accountingSha256": inputs["accounting"], "inputHashes": ihash, "ledgerAnchor": led.anchor(),
                    "code": code_identity(), "runNumber": run, "window": "pw", "scoredAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}",
                    "h2": "R8 has no H2 step; H2 stays sealed until 2027-01-01",
                    "admission": "none: evidence only; any score or evidence change goes through refresh_wind_score.py (HELD) and Michael"})
        WSW._write_once(res_path, res)
        return {"result": Path(res_path)}, {"outcome": res["outcome"], "dim1Gate": res.get("dim1Gate"), "runNumber": run}
    entry, run = result_step(led, "score", key, {"fitSha256": fsha, "window": "pw"}, inputs, compute)
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], "result": entry["result"]}, indent=1))
    return 0


def plan(window: str) -> dict:
    p = night_pairs(window)
    per_pair = {"pw": 4_000_000 + 22_000, "cal_h1": 4_900_000 + 12_000}[window]
    return {"window": window, "initLeadPairs": len(p), "plannedRows": len(p) * WSW.PW_COUNT, "nbmMessages": len(p) * len(NBM_FIELDS),
            "byLead": {l: sum(1 for _, x in p if x == l) for l in LEADS}, "obsDays": len(obs_days(window, p)),
            "estimatedBytes": len(p) * per_pair, "budgetBytes": WSW.BUDGET_BYTES}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    ap.add_argument("cmd", choices=("verify", "anchor", "plan", "select", "fit", "fetch", "rows", "score", "confirm-result", "audit"))
    ap.add_argument("--window", choices=WINDOWS)
    ap.add_argument("--step", choices=("select", "fit", "rows", "score"))
    ap.add_argument("--out", help="output folder <research root>/wsw-2026-12-12-r8")
    ap.add_argument("--fit-sha", help="pw: the counted fit's sha256")
    ap.add_argument("--month", help="fetch: YYYY-MM (valid month) of the window, or 'smoke' (pw only)")
    ap.add_argument("--min-free-gb", type=float, default=WSW.DEFAULT_MIN_FREE_GB)
    ap.add_argument("--r6-pw-stations", help="select: R6's counted pw/pw-stations.json (sha256 pinned)")
    ap.add_argument("--r7-pw2-stations", help="select: R7's counted pw/pw2-stations.json (sha256 pinned)")
    ap.add_argument("--w-now-3-stations", help="select: the W-NOW-3 out/stations.csv (sha256 pinned)")
    a = ap.parse_args(argv)
    try:
        proto, psha = load_protocol()
        if a.cmd == "verify":
            WSW.check_lakes()
            WSW.check_points()
            print(f"OK {proto['protocolId']} sha256 {psha}")
            return 0
        if a.cmd == "plan":
            print(json.dumps(plan(a.window or "pw"), indent=1))
            return 0
        WSW.check_lakes()
        if a.cmd in ("anchor", "audit", "confirm-result"):
            led = _open_ledger()
            if a.cmd == "anchor":
                publish(led, "anchor", "anchor", led.post_anchor_text())
                return 0
            if a.cmd == "audit":
                print(json.dumps(led.audit(check_external=True), indent=1, default=str))
                return 0
            if not (a.step and a.window):
                raise Refused("REFUSED: confirm-result needs --step and --window")
            print(json.dumps(await_listed(lambda: led.confirm_result(a.step, key_for(a.step, a.window))), indent=1, default=str))
            return 0
        if not a.out:
            raise Refused("REFUSED: --out is required")
        led = _open_ledger(forbid_under=[a.out])
        a.out = guard_r8_out(WSW.guard_out(a.out, led))
        guard_clock(led)
        if a.cmd == "fit":
            return _cmd_fit(a, psha, led)
        if not a.window:
            raise Refused(f"REFUSED: {a.cmd} needs --window")
        if a.cmd == "select":
            if a.window != "pw":
                raise Refused("REFUSED: select is the past-window station selection (--window pw)")
            return _cmd_select(a, psha, led)
        if a.cmd == "fetch":
            return _cmd_fetch(a, psha, led)
        if a.window == "cal_h1":
            raise Refused("REFUSED: CAL+H1 is used only by fit")
        if a.cmd == "rows":
            return _cmd_rows(a, psha, led)
        return _cmd_score(a, psha, led)
    except PRL.LedgerRefusal as e:
        print(f"REFUSED by the run ledger: {e}", file=sys.stderr)
        return 3
    except Refused as e:
        print(e.msg, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
