#!/usr/bin/env python3
"""Wind strong-wind nights from HRRR: read-only fetcher and scorer for protocol WSW-2026-12-12-R9.

The protocol (docs/brains/wind-strong-wind/WSW-2026-12-12-R9.protocol.json) is pinned by sha256 below; the runner refuses any
other file. R9 is a NEW protocol (new source, method, training window and scored stations), not a recovery of R8 (R8's counted
fit was NOT_FITTED). One method is decided, once, on the never-read PW4 window (night valid hours 01..08 UTC on the valid dates
2025-10-07..2026-02-28, at up to 8 fresh stations chosen from metadata with R8's presence rule):
  B0   deterministic NBM v4.3 10 m speed >= 15 mph (reference; R8's B0, NBM fetch, interpolation and carrier rule, imported)
  H-S  ridge logistic classifier on HRRR x1 = S10, x2 = ln((S80+0.5)/(S10+0.5)), x3 = TMP 2 m - TMP surface (primary), fitted
       with its threshold on CAL9 (HRRR, valid dates 2024-10-07..2025-03-31, the 8 frozen stations), damped Newton solver
  H-W  the same classifier on x1 only (descriptive)
SUPPORTED iff the Bonferroni (1 method x 5 leads) block-bootstrap lower bound of CSI(H-S) - CSI(B0) > 0 at every lead.
It reads public NOAA HRRR and NBM grib2 (byte ranges from the .idx), IEM ASOS/AWOS observations, IEM station metadata and the
NCEI GHCNh record-count inventory, and writes local files only. Every output is labelled INTERNAL_EXPERIMENTAL /
NOT_FOR_CUSTOMERS. No H2 step; no init on or after 2026-10-07.

R6's runner (wind_strong_wind.py) and R8's runner (wind_strong_night_r8.py) are reused by import and never modified: the
presence rule, selection, B0 NBM fetch and rows, threshold rule, truth-gap and completeness rules, contingency tables,
bootstrap, dimension 1 gate and WI4 credit are their code.

    verify                              protocol sha256 == the pinned registration
    anchor                              write the 'Run anchor:' text to post on #51 (before any step)
    plan    --window cal9|pw            (init, lead) pairs, rows and the byte estimate; no network
    cal9-check --out O                  no ledger: the CAL9 completeness check (run it before fit; a gap after fit begins cannot be fixed)
    select  --window pw --out O         key select:pw (result step): IEM listings + GHCNh inventory (metadata only)
            --r6-pw-stations F --r7-pw2-stations F --r8-pw3-stations F --w-now-3-stations CSV
    fetch   --window W --month M|smoke  key fetch:<W>:<M>; resumable inside a key; pw needs --fit-sha
    fit     --out O                     key fit:cal9 (result step): H-S and H-W on CAL9
    rows    --window pw --fit-sha S     key rows:pw (result step)
    score   --window pw --fit-sha S     key score:pw (result step)
    confirm-result --step S --window W  retry confirming a posted 'Run result:' comment
    audit                               the ledger summary, checked against #51

Selection, fitting and scoring are standard library; fetch/rows import the Wind runtime (numpy, eccodes) lazily.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import math
import os
import signal
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import protocol_run_ledger as PRL  # noqa: E402
import wind_strong_wind as WSW  # noqa: E402  (R6 runner, reused by import; never modified)
import wind_strong_night_r8 as R8  # noqa: E402  (R8 runner, reused by import; never modified)

Refused, BudgetExceeded = WSW.Refused, WSW.BudgetExceeded
sha256_bytes, sha256_file = WSW.sha256_bytes, WSW.sha256_file

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = WSW.REPO
PROTOCOL = os.path.join(REPO, "docs", "brains", "wind-strong-wind", "WSW-2026-12-12-R9.protocol.json")
REGISTERED_SHA256 = "9dc370d4aa74667b02f6cbe73032a7ae0c77fbb097333b446e8f95a7a1e34a41"
PROTOCOL_ID = "WSW-2026-12-12-R9"
RESULT_STEPS = frozenset({"select", "fit", "rows", "score"})
WINDOWS = ("cal9", "pw")                            # no H2 step in R9
FETCH_MONTHS = {"cal9": ("2024-10", "2024-11", "2024-12", "2025-01", "2025-02", "2025-03"),
                "pw": ("smoke", "2025-10", "2025-11", "2025-12", "2026-01", "2026-02")}
UTC = dt.timezone.utc
CAL9_VALID_DATES = (dt.date(2024, 10, 7), dt.date(2025, 3, 31))
PW_VALID_DATES = R8.PW_VALID_DATES                  # 2025-10-07..2026-02-28 (R8's scored window, at new stations)
SMOKE_DATE = R8.SMOKE_DATE                          # 2025-10-07
H2_START = R8.H2_START                              # 2026-10-07T00Z: no init or valid time on or after it is planned
LEADS = R8.LEADS                                    # 1, 3, 6, 12, 18
NIGHT_HOURS = R8.NIGHT_HOURS                        # valid hour 01..08 UTC
LABELS = ["INTERNAL_EXPERIMENTAL", "NOT_FOR_CUSTOMERS"]
WINDOW_LABEL = "HRRR (fit 2024-25 cool season, frozen 8) vs NBM v4.3, 2025-26 cool-season nights at PW4 stations (season and site-transfer caveats)"
T15 = R8.T15                                        # 6.7056 m/s
METHODS = ("B0", "H-S", "H-W")
FEATURES = {"H-S": ("x1", "x2", "x3"), "H-W": ("x1",)}
SHEAR_OFFSET = R8.SHEAR_OFFSET                      # 0.5
RIDGE_LAMBDA = R8.RIDGE_LAMBDA                      # 1.0
NEWTON_MAX_ITER, NEWTON_TOL, MAX_HALVINGS = 100, 1e-8, 30
MIN_FIT_ROWS, MIN_FIT_EVENTS = R8.MIN_FIT_ROWS, R8.MIN_FIT_EVENTS    # 5000, 30
MAX_FAR = R8.MAX_FAR
MIN_EVENTS_PER_LEAD = R8.MIN_EVENTS_PER_LEAD        # 8
MAX_MISSING_PAIRS = R8.MAX_MISSING_PAIRS            # 0.01
BOOT_N, BOOT_SEED = 2000, 20261213
LOWER_PCT = 2.5 / 5                                 # Bonferroni: 1 method x 5 leads
BUSY_FROM_MINUTE = R8.BUSY_FROM_MINUTE              # 36
BUDGET_BYTES = 100_000_000_000                      # per window (HRRR is ~9.8 MB per pair; R6's 60 GB does not fit)
PROJECTED_STOP_BYTES = 95_000_000_000               # smoke (pw) and measured (cal9) projection stop
PROJECTION_MIN_PAIRS = 40
SMOKE_MIN_STORED = 30                               # smoke projection floor: at least 30 of the 40 smoke pairs stored
FIT_FILE = "wsw-r9-fit.json"
STATIONS_FILE = "pw4-stations.json"
STATIONS_SCHEMA = "sector-wind-wsw-r9-pw4-stations-v1"
SMOKE_FILE = "smoke.json"
FETCH_RETRIES = R8.FETCH_RETRIES                    # 2
OUT_NAME = "wsw-2026-12-12-r9"
FOREIGN_RUN_FOLDERS = frozenset({"wsw-2026-11-25-r6", "wsw-2026-12-11-r7", "wsw-2026-12-12-r7b", "wsw-2026-12-12-r8"})
PW_SALT = "WSW-2026-12-12-R9|"
MIN_PW_STATIONS = 6
WAIT_SECONDS, WAIT_LIMIT_SECONDS = WSW.WAIT_SECONDS, WSW.WAIT_LIMIT_SECONDS

R8_PW3_STATIONS_SHA256 = "707712da9f29d70abc89858fbdfd975da4e3607bee23905ed613f85a15ba311d"
R8_PW3_IDS = ("RMG", "GZH", "HEZ", "WDR", "AYS", "LMS", "MRC", "MMI")

# HRRR wrfsfc CONUS: six INSTANTANEOUS messages per (init, lead) (never the max/ave ones); one file serves every station
HRRR_HOST = "noaa-hrrr-bdp-pds.s3.amazonaws.com"
HRRR_URL = "https://noaa-hrrr-bdp-pds.s3.amazonaws.com/hrrr.{d}/conus/hrrr.t{h:02d}z.wrfsfcf{f:02d}.grib2"
HRRR_FIELDS = (("UGRD", "10 m above ground", "u10"), ("VGRD", "10 m above ground", "v10"),
               ("UGRD", "80 m above ground", "u80"), ("VGRD", "80 m above ground", "v80"),
               ("TMP", "2 m above ground", "t2m"), ("TMP", "surface", "tsfc"))
HRRR_WORKERS = 8                                    # concurrent range requests (at most 8)
HRRR_SHAPE = (1799, 1059)                           # Nx, Ny of the HRRR CONUS 3 km Lambert grid
MAX_NEAREST_KM = 3.0                                # a 3 km grid's nearest point is within ~2.1 km of an interior station
HRRR_PAIR_BYTES = 9_850_000 + 10_600                # six messages + the .idx (2024-10..2026-02 .idx offsets: 9.27-9.84 MB)
NBM_PAIR_BYTES = 4_000_000 + 22_000                 # R8's estimate for v4.3 (B0, pw only)
SPEED_MAX_MS, TEMP_RANGE_K = 120.0, (170.0, 350.0)  # decoder plausibility check


def _utcnow() -> dt.datetime:
    return dt.datetime.now(UTC)


@contextlib.contextmanager
def _patched(module, **attrs):
    """Temporarily set module attributes (R8's own pattern for reusing R6 with another salt); always restored."""
    saved = {k: getattr(module, k) for k in attrs}
    try:
        for k, v in attrs.items():
            setattr(module, k, v)
        yield
    finally:
        for k, v in saved.items():
            setattr(module, k, v)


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
def _valid_date_pairs(first: dt.date, last: dt.date) -> list[tuple[dt.datetime, int]]:
    out = []
    d = first
    while d <= last:
        for h in NIGHT_HOURS:
            v = dt.datetime(d.year, d.month, d.day, h, tzinfo=UTC)
            out += [(v - dt.timedelta(hours=lead), lead) for lead in LEADS]
        d += dt.timedelta(days=1)
    return sorted(out)


def night_pairs(window: str) -> list[tuple[dt.datetime, int]]:
    """Every HOURLY (init, lead) whose valid time is at hour 01..08 UTC on a valid date of the window. cal9: 2024-10-07..2025-03-31;
    pw: 2025-10-07..2026-02-28 (identical to R8's pw pairs). Sorted by init, then lead."""
    if window not in WINDOWS:
        raise Refused(f"REFUSED: window {window!r} is not part of R9 (cal9, pw only; R9 has no H2 step)")
    pairs = _valid_date_pairs(*(CAL9_VALID_DATES if window == "cal9" else PW_VALID_DATES))
    if any(t >= H2_START or valid_of((t, l)) >= H2_START for t, l in pairs):
        raise Refused("REFUSED: a pair on or after 2026-10-07 was planned")
    return pairs


def valid_of(pair) -> dt.datetime:
    return pair[0] + dt.timedelta(hours=pair[1])


def month_pairs(window: str, month: str | None) -> list[tuple[dt.datetime, int]]:
    """Pairs of one fetch key, grouped by VALID month; 'smoke' = the 40 pairs of the valid date 2025-10-07 (pw only)."""
    pairs = night_pairs(window)
    if month is None:
        return pairs
    if month == "smoke":
        if window != "pw":
            raise Refused("REFUSED: smoke is the scored-window projection check (--window pw)")
        return [p for p in pairs if valid_of(p).date() == SMOKE_DATE]
    if month not in FETCH_MONTHS[window]:
        raise Refused(f"REFUSED: month {month} is not a fetch key of the {window} window")
    return [p for p in pairs if f"{valid_of(p):%Y-%m}" == month]


def obs_days(window: str, pairs=None) -> list[dt.date]:
    """The valid dates of the pairs (R8's rule; never a day on or after 2026-10-07, never outside the window's valid dates)."""
    pairs = night_pairs(window) if pairs is None else pairs
    days = R8.obs_days(window, pairs)
    lo, hi = CAL9_VALID_DATES if window == "cal9" else PW_VALID_DATES
    if days and (days[0] < lo or days[-1] > hi):
        raise Refused(f"REFUSED: an observation day outside the {window} valid dates was planned")
    return days


def ledger_keys() -> dict:
    return {"select": ["select:pw"], "fit": ["fit:cal9"],
            "fetch": [f"fetch:{w}:{m}" for w in WINDOWS for m in FETCH_MONTHS[w]],
            "rows": ["rows:pw"], "score": ["score:pw"]}


def key_for(step: str, window: str, month: str | None = None) -> str:
    key = f"{step}:{window}" + (f":{month}" if step == "fetch" else "")
    if key not in ledger_keys().get(step, []):
        raise Refused(f"REFUSED: {step} key {key} is not one of the protocol's fixed keys")
    return key


# ------------------------------------------------------------------------------------------------------- PW4 station selection
def select_pw4(listings: dict, presence: dict, inv: dict, w_now_3: list[dict], extra: list[dict]) -> dict:
    """R8's select logic (R8.select_pw3: R6 exclusions on the full listings, R8's presence rule, R6's ranking walk) with R9's salt and
    R8's PW3 stations among the extra exclusions. Up to 8 stations; when fewer than 8 remain the walk keeps the 7 or 6 it can reach;
    fewer than 6 is NOT_EVALUABLE (no station is chosen and nothing is fetched)."""
    last = None
    for count in range(WSW.PW_COUNT, MIN_PW_STATIONS - 1, -1):
        try:
            with _patched(R8, PW3_SALT=PW_SALT), _patched(WSW, PW_COUNT=count):
                sel = R8.select_pw3(listings, presence, inv, w_now_3, extra)
        except Refused as e:
            if not str(e).startswith("REFUSED: only "):
                raise
            last = str(e)
            continue
        for st in sel["stations"]:
            if st["rankKey"] != sha256_bytes((PW_SALT + st["id"]).encode()) or st["id"] in R8.R6_PW_IDS + R8.R7_PW2_IDS + R8_PW3_IDS:
                raise Refused(f"REFUSED: station {st['id']} was not ranked with the R9 salt or was read before; selection not made")
        sel.update({"status": "SELECTED", "stationCount": len(sel["stations"]), "countUsed": count})
        return sel
    return {"status": "NOT_EVALUABLE", "why": f"fewer than {MIN_PW_STATIONS} stations pass ({last})", "stations": [],
            "stationCount": 0, "countUsed": None, "perState": {}, "counts": {}, "dropped": [], "eligibleRanking": [],
            "presenceFailed": presence_failures(listings, presence, inv)}


def presence_failures(listings: dict, presence: dict, inv: dict) -> list[dict]:
    """The presence-rule failures among the candidate networks, exactly as R8.select_pw3 lists them (kept on NOT_EVALUABLE)."""
    failed = []
    for net in WSW.PW_NETWORKS:
        for sid in (listings.get(net) or {}):
            ok, why = R8.presence_ok(presence.get(net, {}).get(sid), inv)
            if not ok:
                failed.append({"id": sid, "network": net, "why": why})
    return sorted(failed, key=lambda x: (x["network"], x["id"]))


def pw4_config(doc: dict) -> dict:
    n = len(doc["stations"])
    if n < MIN_PW_STATIONS:
        raise Refused(f"REFUSED: the PW4 station document holds {n} stations (< {MIN_PW_STATIONS}); nothing is fetched")
    with _patched(WSW, PW_COUNT=n):
        cfg = WSW.pw_config(doc)
    cfg["version"] = f"{PROTOCOL_ID} PW4 stations"
    for lake in cfg["lakes"].values():
        lake["role"] = "R9 PW4 carrier for the NBM B0 point (R8 carrier rule); HRRR uses the nearest grid point"
    return cfg


# ---------------------------------------------------------------------------------------------------------- the classifier
def _finite(v) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def features(r: dict) -> dict | None:
    """x1 = S10, x2 = ln((S80 + 0.5) / (S10 + 0.5)), x3 = TMP 2 m - TMP surface (K); None when any input is missing."""
    s10, s80, t2m, tsfc = (r.get(k) for k in ("s10", "s80", "t2m", "tsfc"))
    if not all(_finite(v) for v in (s10, s80, t2m, tsfc)):
        return None
    return {"x1": s10, "x2": math.log((max(s80, 0.0) + SHEAR_OFFSET) / (max(s10, 0.0) + SHEAR_OFFSET)), "x3": t2m - tsfc}


def _softplus(z: float) -> float:
    return (z if z > 0 else 0.0) + math.log1p(math.exp(-abs(z)))


def fit_logistic(X: list[list[float]], y: list[int], lam: float = RIDGE_LAMBDA, max_iter: int = NEWTON_MAX_ITER,
                 tol: float = NEWTON_TOL, max_halvings: int = MAX_HALVINGS) -> dict:
    """Ridge logistic regression by DAMPED Newton with backtracking (methods.H-S.fit.estimator). X rows are standardized features
    WITHOUT the intercept column; the intercept is unpenalized and starts at logit(ybar), the slopes at 0.

    Each iteration solves (X'WX + lam I_slopes) step = gradient. Converged when max|step| < tol (checked before the line search).
    Otherwise the step is tried at t = 1, 1/2, ..., 1/2^max_halvings and the first t at which the penalized log-likelihood improves
    (gain > 0, the gain summed row by row with math.fsum so rounding cannot fake or hide it) is accepted. No improving t, a singular
    system or max_iter iterations: not converged (the caller records NOT_FITTED)."""
    n, k = len(X), len(X[0]) if X else 0
    ybar = sum(y) / n if n else 0.0
    if not 0.0 < ybar < 1.0:
        raise ValueError("the outcome has no events or no non-events")
    b = [math.log(ybar / (1 - ybar))] + [0.0] * k
    Z = [[1.0] + list(x) for x in X]
    halvings = 0
    for it in range(1, max_iter + 1):
        z = [sum(bj * zj for bj, zj in zip(b, zi)) for zi in Z]
        g = [0.0] * (k + 1)
        H = [[0.0] * (k + 1) for _ in range(k + 1)]
        for zi, yi, zz in zip(Z, y, z):
            p = R8._sigmoid(zz)
            w = p * (1 - p)
            for a in range(k + 1):
                g[a] += (yi - p) * zi[a]
                wa = w * zi[a]
                for c in range(a, k + 1):
                    H[a][c] += wa * zi[c]
        for a in range(k + 1):
            for c in range(a):
                H[a][c] = H[c][a]
        for j in range(1, k + 1):
            g[j] -= lam * b[j]
            H[j][j] += lam
        step = R8._solve(H, g)                        # raises ArithmeticError on a singular system
        if max(abs(s) for s in step) < tol:
            return {"coef": b, "iterations": it, "converged": True, "halvings": halvings, "maxAbsGradient": max(abs(x) for x in g)}
        d = [sum(sj * zj for sj, zj in zip(step, zi)) for zi in Z]
        t = 1.0
        for h in range(max_halvings + 1):
            gain = math.fsum([yi * t * di - (_softplus(zz + t * di) - _softplus(zz)) for yi, zz, di in zip(y, z, d)])
            gain -= lam / 2 * math.fsum([(b[j] + t * step[j]) ** 2 - b[j] ** 2 for j in range(1, k + 1)])
            if gain > 0:
                b = [bj + t * sj for bj, sj in zip(b, step)]
                halvings += h
                break
            t /= 2
        else:
            return {"coef": b, "iterations": it, "converged": False, "halvings": halvings,
                    "reason": f"no improving step after {max_halvings} halvings (max|step| {max(abs(s) for s in step):.3g})"}
    return {"coef": b, "iterations": max_iter, "converged": False, "halvings": halvings, "reason": f"no convergence in {max_iter} iterations"}


def fit_model(rows: list[dict], names: tuple) -> dict:
    """One classifier (H-S or H-W) on CAL9 rows that have an observation and all three features (R8's fit_model with the R9 features
    and solver). Returns a fit record (status FITTED or NOT_FITTED)."""
    use = [(r, features(r)) for r in rows if r.get("obsSpeed") is not None]
    fit_rows = [(r, f) for r, f in use if f is not None]
    ev = sum(1 for r, _ in fit_rows if r["obsEvent"])
    rec = {"features": list(names), "lambda": RIDGE_LAMBDA, "solver": "damped Newton with backtracking", "fitRows": len(fit_rows),
           "fitEventRows": ev, "rowsWithObsMissingPredictor": len(use) - len(fit_rows)}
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
        return dict(rec, status="NOT_FITTED", reason=f"damped Newton failed ({e})")
    if not lr["converged"]:
        return dict(rec, status="NOT_FITTED", reason=lr["reason"], iterations=lr["iterations"])
    model = {"features": list(names), "mean": mean, "sd": sd, "coef": lr["coef"]}
    th = R8.choose_threshold([r for r, _ in use], [R8.prob(model, f) for _, f in use])
    rec.update({"mean": [round(x, 8) for x in mean], "sd": [round(x, 8) for x in sd], "coef": [round(x, 8) for x in lr["coef"]],
                "iterations": lr["iterations"], "halvings": lr["halvings"], "maxAbsGradient": lr["maxAbsGradient"], **th})
    rec["status"] = "FITTED" if th["pStar"] is not None else "NOT_FITTED"
    if th["pStar"] is None:
        rec["reason"] = "NO_FEASIBLE_THRESHOLD"
    if names == ("x1",) and th["pStar"] is not None:
        b0, b1 = lr["coef"]
        lg = math.log(th["pStar"] / (1 - th["pStar"]))
        rec["impliedS10CutMS"] = round(mean[0] + sd[0] * (lg - b0) / b1, 4) if b1 else None
    return rec


CAL9_GAP_TAIL = "; run cal9-check before fit; after a gap, R9 cannot complete (a COMPLETED fetch month never re-runs, and nothing is fitted on a gappy CAL9)"


def cal9_check(out: str) -> tuple[str | None, dict]:
    """CAL9 completeness (R8.completeness_gap) on the CAL9 store, read only, no ledger: (gap or None, accounting summary). CAL9 is training
    data, so reading it is allowed. fit runs the same check before it begins."""
    rows, acc = build_rows("cal9", os.path.join(out, "cal9", "store"))
    summ = {k: v for k, v in acc.items() if not k.endswith("Keys") and k != "obsMissingByStation"}
    summ["missingPairKeys"] = acc["missingPairKeys"][:50]
    return R8.completeness_gap(acc), summ


def guard_fit_rows(rows: list[dict]) -> None:
    for r in rows:
        t = dt.datetime.strptime(r["init"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        v = dt.datetime.strptime(r["valid"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        if not (CAL9_VALID_DATES[0] <= v.date() <= CAL9_VALID_DATES[1]) or v.hour not in NIGHT_HOURS or v >= H2_START \
                or v - t != dt.timedelta(hours=r["lead"]) or r["lead"] not in LEADS:
            raise Refused(f"REFUSED: fit row init {r['init']} valid {r['valid']} is outside the CAL9 night rows")


def fit_from_rows(rows: list[dict], acc: dict) -> dict:
    """fit:cal9. Refuses on CAL9 gaps (R8's completeness rule; the operator re-fetches); otherwise always returns a record."""
    gap = R8.completeness_gap(acc)
    if gap:
        raise Refused(f"REFUSED: CAL9 gap: {gap}" + CAL9_GAP_TAIL)
    guard_fit_rows(rows)
    out = {m: fit_model(rows, FEATURES[m]) for m in ("H-S", "H-W")}
    out["status"] = out["H-S"]["status"]
    return out


# ---------------------------------------------------------------------------------------------------------------- scoring
def forecasts(r: dict, fit: dict) -> dict:
    """Yes/no per method; a missing input is 'no event forecast'. B0 reads the NBM 10 m speed (b0S10), H-S/H-W the HRRR fields."""
    out = {"B0": _finite(r.get("b0S10")) and r["b0S10"] >= T15}
    for m in ("H-S", "H-W"):
        mf = fit[m]
        if mf.get("status") != "FITTED":
            out[m] = False
            continue
        model = {"features": mf["features"], "mean": mf["mean"], "sd": mf["sd"], "coef": mf["coef"]}
        ff = ({"x1": r["s10"]} if _finite(r.get("s10")) else None) if m == "H-W" else features(r)
        p = R8.prob(model, ff)
        out[m] = p is not None and p >= mf["pStar"]
    return out


def bootstrap(scored: list[dict], fc: list[dict], n: int = BOOT_N, seed: int = BOOT_SEED) -> dict:
    """R8's block bootstrap (blocks = station x UTC valid date, random.Random(seed), 0.5th percentile lower bound), with H-S in R8's
    C-S column and H-W in R8's C-W column; the output names are R9's."""
    mapped = [{"B0": f["B0"], "C-S": f["H-S"], "C-W": f["H-W"]} for f in fc]
    bs = R8.bootstrap(scored, mapped, n, seed)
    if bs["lowerPercentile"] != LOWER_PCT:
        raise Refused("REFUSED: R8's bootstrap lower percentile differs from R9's")
    bs["csiHsMinusB0"] = bs.pop("csiCsMinusB0")
    bs["csiHsMinusHw"] = bs.pop("csiCsMinusCw")
    return bs


def score(rows: list[dict], fit: dict, acc: dict, boot_n: int = BOOT_N) -> dict:
    """score:pw: metrics, dimension 1 gate, bootstrap and the decision (protocol decision.precedence, identical to R8)."""
    _r = R8._r
    res = {"labels": LABELS, "windowLabel": WINDOW_LABEL, "accounting": {k: v for k, v in acc.items() if not k.endswith("Keys")}}
    if fit.get("H-S", {}).get("status") != "FITTED":
        res.update({"outcome": "NOT_FITTED", "why": fit.get("H-S", {}).get("reason")})
        return res
    scored = [r for r in rows if r.get("obsSpeed") is not None]
    for r in scored:
        r["obsEvent"] = r["obsSpeed"] >= T15
    fc = [forecasts(r, fit) for r in scored]
    metrics = {}
    for m in METHODS:
        bl = R8.by_lead_tables(scored, [f[m] for f in fc])
        metrics[m] = {"byLead": {l: {k: (_r(v) if isinstance(v, float) else v) for k, v in t.items()} for l, t in bl.items()},
                      "pooled": WSW.table((f[m], r["obsEvent"]) for f, r in zip(fc, scored)),
                      "rubricDim1Gate": {l: bool(t["pod"] is not None and t["pod"] >= 0.5 and (t["far"] is None or t["far"] <= 0.5))
                                         for l, t in bl.items()},
                      "rubricDim1GatePass": WSW.scoreboard_gate(bl), "wi4Credit": WSW.wi4_credit(bl)}
    res["metrics"] = metrics
    res["dim1Gate"] = {m: metrics[m]["rubricDim1GatePass"] for m in METHODS}
    gap = R8.completeness_gap(acc)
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
    ok = all(bs["csiHsMinusB0"][str(l)]["lowerBound"] is not None and bs["csiHsMinusB0"][str(l)]["lowerBound"] > 0 for l in LEADS)
    res["outcome"] = "SUPPORTED" if ok else "NOT_SUPPORTED"
    res["why"] = "Bonferroni lower bound of CSI(H-S) - CSI(B0) > 0 at every lead" if ok else \
        "the Bonferroni lower bound of CSI(H-S) - CSI(B0) is <= 0 at one or more leads"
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


def guard_r9_out(out: str) -> str:
    real = os.path.realpath(out)
    if os.path.basename(real) != OUT_NAME or set(Path(real).parts[:-1]) & FOREIGN_RUN_FOLDERS:
        raise Refused(f"REFUSED: --out must be the research folder's {OUT_NAME}, outside the R6/R7/R7b/R8 folders (got {out})")
    return out


def began(led, step: str, key: str) -> bool:
    return any(e["step"] == step and e["key"] == key and e["status"] == PRL.STARTED for e in led.entries())


def code_identity() -> dict:
    import subprocess
    out = {"runnerSha256": sha256_file(os.path.abspath(__file__)), "r8RunnerSha256": sha256_file(os.path.abspath(R8.__file__)),
           "r6RunnerSha256": sha256_file(os.path.abspath(WSW.__file__)), "ledgerModuleSha256": sha256_file(PRL.__file__),
           "windRuntime": PRL.sha256_tree(os.path.join(WSW.WIND_RUNTIME, "sector_wind"))}
    try:
        out["gitCommit"] = subprocess.run(["git", "-C", REPO, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        out["gitDirty"] = bool(subprocess.run(["git", "-C", REPO, "status", "--porcelain", "--", "tools/research", "brains/wind/runtime",
                                               "docs/brains/wind-strong-wind"], capture_output=True, text=True, check=True).stdout.strip())
    except Exception:
        out["gitCommit"], out["gitDirty"] = "UNKNOWN (not a git checkout)", None
    return out


def input_files(store_root: str, out: str) -> dict:
    return {"hrrr": Path(store_root, "hrrr"), "nbm": Path(store_root, "nbm"), "metar": Path(store_root, "metar"),
            "grids": Path(store_root, "grids"), "stations": Path(out, "pw", STATIONS_FILE), "lakes.json": Path(WSW.LAKES_JSON),
            "runner": Path(os.path.abspath(__file__)), "r8Runner": Path(os.path.abspath(R8.__file__)),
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
    """R6/R7/R8 sequence: begin -> start posted and confirmed -> compute -> complete -> result posted and confirmed."""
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
        e = led.require("select", "select:pw")
    except PRL.LedgerRefusal as e:
        raise Refused(f"REFUSED: no counted PW4 station selection in the run ledger ({e}); run `select` first")
    if (e.get("result") or {}).get("status") != "SELECTED":
        raise Refused(f"REFUSED: the counted select:pw result is {(e.get('result') or {}).get('status')} "
                      f"(fewer than {MIN_PW_STATIONS} stations); the outcome is NOT_EVALUABLE and nothing is fetched")
    return e


def guard_pw_stations(led, out: str) -> tuple[dict, dict]:
    recorded = guard_select(led)["outputs"]["stations"]
    path = os.path.join(out, "pw", STATIONS_FILE)
    if not os.path.exists(path) or sha256_file(path) != recorded:
        raise Refused(f"REFUSED: {STATIONS_FILE} in --out/pw is missing or differs from the counted selection ({recorded})")
    doc = json.load(open(path))
    if doc.get("protocolSha256") != REGISTERED_SHA256 or doc.get("schema") != STATIONS_SCHEMA:
        raise Refused("REFUSED: the PW4 station document was made under a different protocol")
    return doc, pw4_config(doc)


def guard_fit_sha(led, out: str, given: str | None) -> tuple[dict, str]:
    try:
        recorded = led.require("fit", "fit:cal9")["outputs"]["fit"]
    except PRL.LedgerRefusal as e:
        raise Refused(f"REFUSED: no counted fit in the run ledger ({e})")
    if not given or given.strip().lower() != recorded:
        raise Refused(f"REFUSED: --fit-sha {given} is not the counted fit in the run ledger ({recorded})")
    fit, fsha = WSW.load_fit(os.path.join(out, FIT_FILE), REGISTERED_SHA256)
    if fsha != recorded:
        raise Refused(f"REFUSED: the fit file in --out ({fsha}) is not the counted fit ({recorded})")
    return fit, fsha


def guard_confirmed(led, step: str, key: str, window: str) -> None:
    """runBinding.resultStepSequence: the 'Run result:' of select:pw and fit:cal9 must be posted AND confirmed (RESULT_CONFIRMED)
    before any PW4 fetch, rows or score."""
    if not any(e["step"] == step and e["key"] == key and e["status"] == PRL.RESULT_CONFIRMED for e in led.entries()):
        raise Refused(f"REFUSED: the 'Run result:' for {key} is not confirmed on #51; post it once, then run "
                      f"`confirm-result --step {step} --window {window}` before any PW4 step")


def guard_results_confirmed(led) -> None:
    guard_confirmed(led, "select", "select:pw", "pw")
    guard_confirmed(led, "fit", "fit:cal9", "cal9")


def guard_pw_fetched(led) -> None:
    """runBinding.order for rows:pw: every fetch:pw key (smoke included) COMPLETED and no fetch:pw attempt still open."""
    es = led.entries()
    for m in FETCH_MONTHS["pw"]:
        k = f"fetch:pw:{m}"
        mine = [e for e in es if e["step"] == "fetch" and e["key"] == k]
        if PRL.Ledger._open_attempt(mine) is not None:
            raise Refused(f"REFUSED: {k} has an open attempt (STARTED without an end); rows:pw does not begin")
        if not any(e["status"] == PRL.COMPLETED for e in mine):
            raise Refused(f"REFUSED: {k} has not COMPLETED; fetch every PW4 key (smoke, 2025-10..2026-02) before rows")


def guard_fitted(fit: dict) -> None:
    if fit.get("H-S", {}).get("status") != "FITTED":
        raise Refused(f"REFUSED: H-S is NOT_FITTED ({fit.get('H-S', {}).get('reason')}); the outcome is NOT_FITTED and no PW4 data is fetched")


def guard_smoke(led, out: str) -> dict:
    done = [e for e in led.entries() if e["step"] == "fetch" and e["key"] == "fetch:pw:smoke" and e["status"] == PRL.COMPLETED]
    if not done:
        raise Refused("REFUSED: fetch:pw:smoke has not completed; run the smoke step first")
    path = os.path.join(out, "pw", SMOKE_FILE)
    if not os.path.exists(path) or sha256_file(path) != done[0]["outputs"].get("smoke"):
        raise Refused(f"REFUSED: {SMOKE_FILE} in --out differs from the completed smoke step")
    sm = json.load(open(path))
    proj = sm.get("projectedWindowBytes")
    if (sm.get("storedPairs") or 0) < SMOKE_MIN_STORED:
        raise Refused(f"REFUSED: the smoke record has {sm.get('storedPairs')} stored pairs (< {SMOKE_MIN_STORED}); no PW4 month starts")
    if proj is None or proj > PROJECTED_STOP_BYTES:
        raise Refused(f"REFUSED: the smoke projection {proj} bytes is missing or above {PROJECTED_STOP_BYTES}; stop and report")
    return sm


def cal9_projection(led, out: str) -> dict:
    """budget.projection for cal9 (no smoke step): with >= 40 stored pairs, the window's measured bytes per stored pair x all
    planned pairs; before that the plan estimate. A fetch month refuses to start above PROJECTED_STOP_BYTES."""
    pairs = night_pairs("cal9")
    root = os.path.join(out, "cal9", "store")
    stored = sum(1 for t, l in pairs if os.path.exists(os.path.join(root, hrrr_key(t, l))))
    bpath = os.path.join(str(led.dir), f"{PROTOCOL_ID}.budget-cal9.json")
    used = json.load(open(bpath)).get("bytes", 0) if os.path.exists(bpath) else 0
    if stored >= PROJECTION_MIN_PAIRS and used:
        proj, how = round(used / stored * len(pairs)), "measured"
    else:
        proj, how = plan("cal9")["estimatedBytes"], "plan estimate"
    return {"projectedWindowBytes": proj, "basis": how, "storedPairs": stored, "bytesSoFar": used, "stopIfAbove": PROJECTED_STOP_BYTES}


# --------------------------------------------------------------------------------------------------- runtime (lazy imports)
def hrrr_url(init: dt.datetime, lead: int) -> str:
    return HRRR_URL.format(d=f"{init:%Y%m%d}", h=init.hour, f=lead)


def hrrr_key(init: dt.datetime, lead: int) -> str:
    return f"hrrr/{init:%Y%m%d%H}f{lead:02d}.json.gz"


def pick_messages(entries, lead: int) -> dict:
    """The six instantaneous messages: exact variable, level and step 'N hour fcst' (never 'a-b hour max/ave fcst'), empty tail,
    exactly one each and a known end byte."""
    step = f"{lead} hour fcst"
    out = {}
    for var, level, name in HRRR_FIELDS:
        hits = [e for e in entries if e.var == var and e.level == level and e.step == step and e.tail == ""]
        if len(hits) != 1 or hits[0].end == "":
            raise R8._runtime()[0].DecodeError(f"{var}:{level}:{step} found {len(hits)} times (or as the last message) in the .idx")
        out[name] = hits[0]
    return out


class _SerialBudget:
    """R6's Budget shared by the range-request threads: check, add and the attempt count run under one lock. R6's budgeted_fetch
    writes the attempt count only as `budget.attempts += 1`, so the setter adds exactly one under the lock."""

    def __init__(self, budget):
        self._b, self._lock = budget, threading.Lock()

    def check(self, url: str) -> None:
        with self._lock:
            self._b.check(url)

    def add(self, n: int) -> None:
        with self._lock:
            self._b.add(n)

    @property
    def attempts(self) -> int:
        return self._b.attempts

    @attempts.setter
    def attempts(self, _value) -> None:
        with self._lock:
            self._b.attempts += 1


def serial_budgeted_fetch(budget, error_cls, opener=None):
    """R6's budgeted_fetch (host check, budget check before every attempt, every byte counted, redirects refused), thread-safe."""
    return WSW.budgeted_fetch(_SerialBudget(budget), error_cls, opener)


_GRID_SHA: dict[str, str] = {}
_NEAREST: dict[tuple, dict] = {}


def grid_sha256(grid_key: str) -> str:
    """sha256 of the HRRR latitudes and longitudes (float64, eccodes order) of a decoded grid; computed once per grid and process."""
    if grid_key not in _GRID_SHA:
        import numpy as np
        grib = R8._runtime()[0]
        lat, lon = grib.grid(grid_key)
        _GRID_SHA[grid_key] = sha256_bytes(np.ascontiguousarray(lat, "<f8").tobytes() + np.ascontiguousarray(lon, "<f8").tobytes())
    return _GRID_SHA[grid_key]


def nearest_points(lat, lon, stations: dict) -> dict:
    """{station: {index, distanceKm, gridLat, gridLon}}: the grid point nearest to each station by great-circle distance (R6's
    haversine, Earth radius 6371.0088 km), on the full HRRR latitude/longitude arrays."""
    import numpy as np
    out = {}
    la, lo = np.radians(np.asarray(lat, float)), np.radians(np.asarray(lon, float))
    for sid, s in sorted(stations.items()):
        p1, l1 = math.radians(s["lat"]), math.radians(s["lon"])
        a = np.sin((la - p1) / 2) ** 2 + math.cos(p1) * np.cos(la) * np.sin((lo - l1) / 2) ** 2
        d = 2 * WSW.EARTH_RADIUS_KM * np.arcsin(np.minimum(1.0, np.sqrt(a)))
        i = int(np.argmin(d))
        out[sid] = {"index": i, "distanceKm": round(float(d[i]), 4), "gridLat": round(float(lat[i]), 5), "gridLon": round(float(lon[i]), 5),
                    "lat": s["lat"], "lon": s["lon"]}
    return out


def station_index(st, grid_key: str, stations: dict) -> tuple[dict, str, str]:
    """The cached nearest-point index for this grid and these stations: grids/hrrr/nearest-<grid sha256 prefix>.json, holding the grid
    key, the grid sha256 and every station's index. Recomputed (and rewritten) only when the grid hash or a station coordinate differs.
    Returns (index, grid sha256, cache key)."""
    gsha = grid_sha256(grid_key)
    sig = (grid_key, gsha, tuple(sorted((k, v["lat"], v["lon"]) for k, v in stations.items())))
    key = f"grids/hrrr/nearest-{gsha[:16]}.json"
    if sig in _NEAREST:
        return _NEAREST[sig], gsha, key
    doc = st.get_json(key)
    ok = bool(doc) and doc.get("gridSha256") == gsha and doc.get("gridKey") == grid_key and \
        {k: (v["lat"], v["lon"]) for k, v in (doc.get("stations") or {}).items()} == {k: (v["lat"], v["lon"]) for k, v in stations.items()}
    if not ok:
        grib = R8._runtime()[0]
        lat, lon = grib.grid(grid_key)
        doc = {"schema": "sector-wind-wsw-r9-hrrr-nearest-v1", "producer": PROTOCOL_ID, "gridKey": grid_key, "gridSha256": gsha,
               "rule": "nearest HRRR grid point by great-circle distance (haversine, R = 6371.0088 km) on the eccodes latitudes/longitudes",
               "stations": nearest_points(lat, lon, stations)}
        st.put_json(key, doc)
    far = {k: v["distanceKm"] for k, v in doc["stations"].items() if v["distanceKm"] > MAX_NEAREST_KM}
    if far:
        raise R8._runtime()[0].DecodeError(f"stations farther than {MAX_NEAREST_KM} km from every HRRR point: {far}")
    _NEAREST[sig] = doc["stations"]
    return doc["stations"], gsha, key


@contextlib.contextmanager
def _pair_errors(grib, stage: str):
    """Per-pair error conversion: any Exception (gribapi errors, ValueError, KeyError, IndexError, ...) becomes grib.DecodeError, a
    failed pair under the FETCH_RETRIES rule. Network errors already arrive as grib.FetchError (R6's budgeted fetch) and stay failed
    pairs. OSError is re-raised: inside these blocks it can only come from a LOCAL write or read (e.g. the nearest-point cache), which
    must stop the run, not be counted as a missing pair. KeyboardInterrupt and SystemExit (Refused, BudgetExceeded) always propagate."""
    try:
        yield
    except (grib.FetchError, grib.DecodeError, OSError):
        raise
    except Exception as e:
        raise grib.DecodeError(f"{stage} failed ({type(e).__name__}: {e})") from e


def ingest_hrrr_pair(st, stations: dict, init: dt.datetime, lead: int, workers: int = HRRR_WORKERS) -> str:
    """One (init, lead): the HRRR .idx, then the six messages as concurrent byte ranges, decoded with sector_wind.grib; one object with
    the point values at every station (the GRIB bytes are discarded). Returns 'complete' or the error (nothing written on error)."""
    import numpy as np
    from concurrent.futures import ThreadPoolExecutor
    grib, ingest, _, _, _ = R8._runtime()
    from sector_wind import DECODER_VERSION, SCHEMA
    url = hrrr_url(init, lead)
    try:
        with _pair_errors(grib, ".idx"):
            ent = pick_messages(grib.read_idx(url), lead)
        names = [n for _, _, n in HRRR_FIELDS]
        with ThreadPoolExecutor(max_workers=min(workers, HRRR_WORKERS)) as ex:
            blobs = list(ex.map(lambda n: grib.fetch(url, (ent[n].start, ent[n].end)), names))
        with _pair_errors(grib, "decode"):   # forecastRows.cycleStatus: ANY decode/grid/point error makes the pair missing
            fl = {n: grib.decode(b) for n, b in zip(names, blobs)}
            del blobs
            keys = {f.grid_key for f in fl.values()}
            if len(keys) != 1:
                raise grib.DecodeError(f"fields on different grids {sorted(keys)}")
            gkey = keys.pop()
            nxny = gkey.split(":")[1]
            if nxny != f"{HRRR_SHAPE[0]}x{HRRR_SHAPE[1]}":
                raise grib.DecodeError(f"grid {nxny} is not the HRRR CONUS {HRRR_SHAPE[0]}x{HRRR_SHAPE[1]}")
            idx, gsha, nkey = station_index(st, gkey, stations)
            s10 = np.hypot(fl["u10"].values, fl["v10"].values)
            first = next(iter(sorted(stations.values(), key=lambda s: (s["lat"], s["lon"]))))
            box = (first["lon"] - 0.25, first["lat"] - 0.25, first["lon"] + 0.25, first["lat"] + 0.25)
            ratio = grib.row_scramble_ratio(s10, grib.cells_in_bbox(gkey, box), HRRR_SHAPE[0])
            if not (ratio < 3.0):
                raise grib.DecodeError(f"decoder self-check failed (row/col ratio {ratio:.2f})")
            point = {}
            for sid, nx in sorted(idx.items()):
                i = nx["index"]
                v = {n: (None if bool(fl[n].missing[i]) or not math.isfinite(float(fl[n].values[i])) else float(fl[n].values[i])) for n in names}
                for n in ("u10", "v10", "u80", "v80"):
                    if v[n] is not None and abs(v[n]) > SPEED_MAX_MS:
                        raise grib.DecodeError(f"{n} {v[n]} at {sid} is not a plausible wind component")
                for n in ("t2m", "tsfc"):
                    if v[n] is not None and not (TEMP_RANGE_K[0] <= v[n] <= TEMP_RANGE_K[1]):
                        raise grib.DecodeError(f"{n} {v[n]} K at {sid} is not a plausible temperature")
                sp = {h: (round(math.hypot(v[f"u{h}"], v[f"v{h}"]), 3) if v[f"u{h}"] is not None and v[f"v{h}"] is not None else None)
                      for h in ("10", "80")}
                point[sid] = {"s10": sp["10"], "s80": sp["80"], "t2m": None if v["t2m"] is None else round(v["t2m"], 3),
                              "tsfc": None if v["tsfc"] is None else round(v["tsfc"], 3)}
    except (grib.FetchError, grib.DecodeError) as e:
        st.append_ledger({"product": "HRRR", "cycle": f"{init:%Y-%m-%dT%H:%M:%SZ}", "lead": lead, "status": "failed", "error": str(e)[:200]})
        return str(e)[:200]
    obj = {"schema": SCHEMA, "kind": "forecast", "model": "HRRR", "producer": PROTOCOL_ID, "source": url,
           "fields": "UGRD/VGRD 10 m and 80 m, TMP 2 m and surface (instantaneous); speeds = hypot(u, v)",
           "initTime": f"{init:%Y-%m-%dT%H:%M:%SZ}", "leadHours": lead, "validTime": f"{init + dt.timedelta(hours=lead):%Y-%m-%dT%H:%M:%SZ}",
           "retrievedAt": f"{ingest._now():%Y-%m-%dT%H:%M:%SZ}", "decoderVersion": DECODER_VERSION, "gridKey": gkey, "gridSha256": gsha,
           "nearest": nkey, "uvRelativeToGrid": bool(fl["u10"].uv_relative_to_grid), "status": "complete", "stations": point}
    st.put_json(hrrr_key(init, lead), obj)
    st.append_ledger({"product": "HRRR", "cycle": f"{init:%Y-%m-%dT%H:%M:%SZ}", "lead": lead, "status": "complete"})
    return "complete"


def _nbm_complete(st, cfg: dict, t: dt.datetime, lead: int) -> bool:
    return all((st.get_json(R8.pair_key(lk, t, lead)) or {}).get("status") == "complete" for lk in cfg["lakes"])


def do_fetch(window: str, out: str, pairs, budget, min_free_gb: float = WSW.DEFAULT_MIN_FREE_GB, opener=None,
             cfg: dict | None = None) -> dict:
    """Fetch the pairs (HRRR; plus R8's NBM B0 pair in pw) and their observation days into <out>/<window>/store through R6's budgeted,
    host-checked fetch (thread-safe). Stored complete pairs and days are skipped (resumable inside a key)."""
    grib, ingest, _, store, _ = R8._runtime()
    real = (grib.fetch, ingest.fetch)
    saved_hosts = WSW.ALLOWED_HOSTS

    def _on_signal(signum, frame):
        budget.save()
        raise SystemExit(128 + signum)
    old = {s: signal.signal(s, _on_signal) for s in (signal.SIGTERM, signal.SIGINT)}
    done = failed = days = 0
    hrrr_bytes = nbm_bytes = metar_bytes = 0
    errors = []
    try:
        WSW.ALLOWED_HOSTS = set(saved_hosts) | {HRRR_HOST}
        for u in (HRRR_URL, ingest.IEM) + ((ingest.NBM_CORE,) if window == "pw" else ()):
            WSW.check_host(u)
        guarded = serial_budgeted_fetch(budget, grib.FetchError, opener)
        grib.fetch = ingest.fetch = guarded
        cfg = cfg if cfg is not None else ingest.load_config(WSW.LAKES_JSON)
        st = store.LocalStore(os.path.join(out, window, "store"))
        for t, lead in pairs:
            need_h = not st.exists(hrrr_key(t, lead))
            need_n = window == "pw" and not _nbm_complete(st, cfg, t, lead)
            if not (need_h or need_n):
                continue
            WSW.guard_free_space(out, min_free_gb)
            errs = []
            if need_h:
                b0 = budget.bytes
                r = ingest_hrrr_pair(st, cfg["stations"], t, lead)
                hrrr_bytes += budget.bytes - b0
                if r != "complete":
                    errs.append(f"HRRR: {r}")
            if need_n:
                b0 = budget.bytes
                r = R8.ingest_pair(st, cfg, t, lead)
                nbm_bytes += budget.bytes - b0
                if r != "complete":
                    errs.append(f"NBM: {r}")
            done += 1
            if errs:
                failed += 1
                errors.append({"init": f"{t:%Y-%m-%dT%H:%M:%SZ}", "lead": lead, "error": " | ".join(errs)[:300]})
            budget.save()
        for d in obs_days(window, pairs):
            if not st.exists(f"metar/{d:%Y%m%d}.json.gz"):
                WSW.guard_free_space(out, min_free_gb)
                b0 = budget.bytes
                ingest.ingest_metar_day(st, cfg, dt.datetime(d.year, d.month, d.day, tzinfo=UTC))
                metar_bytes += budget.bytes - b0
                days += 1
                budget.save()
        stored = sum(1 for t, lead in pairs if st.exists(hrrr_key(t, lead)) and (window != "pw" or _nbm_complete(st, cfg, t, lead)))
        st.flush_ledger()
    finally:
        grib.fetch, ingest.fetch = real
        WSW.ALLOWED_HOSTS = saved_hosts
        for s, h in old.items():
            signal.signal(s, h)
        budget.save()
    return {"window": window, "pairsFetched": done, "pairsFailed": failed, "storedPairs": stored, "errors": errors[:50], "metarDaysFetched": days,
            "hrrrBytes": hrrr_bytes, "nbmBytes": nbm_bytes, "metarBytes": metar_bytes,
            "budget": {"bytes": budget.bytes, "attempts": budget.attempts, "hours": round(budget.seconds() / 3600, 2)}}


def smoke_document(pairs, res: dict, psha: str) -> dict:
    """budget.projection for PW4, from the pairs that STORED successfully only: the window's cumulative bytes so far (every smoke
    attempt, failed requests included, minus this run's METAR) per stored smoke pair x all planned pairs, plus METAR per day x days.
    Refuses below the floor of 30 stored smoke pairs. Smoke pairs still missing are left to the 2025-10 month's own retries and to the
    1% rule at rows."""
    stored = res.get("storedPairs") or 0
    if stored < SMOKE_MIN_STORED:
        raise Refused(f"REFUSED: only {stored} of {len(pairs)} smoke pairs stored (< {SMOKE_MIN_STORED}); no projection is made; "
                      f"stop and report")
    n_all, d_all = len(night_pairs("pw")), len(obs_days("pw"))
    fbytes = res["budget"]["bytes"] - res["metarBytes"]
    proj = round(fbytes / stored * n_all + res["metarBytes"] / max(res["metarDaysFetched"], 1) * d_all) if fbytes > 0 else None
    return {"schema": "sector-wind-wsw-r9-smoke-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS,
            "validDate": f"{SMOKE_DATE}", "pairs": len(pairs), "pairsFailed": res["pairsFailed"], "storedPairs": res["storedPairs"],
            "windowBytesSoFar": res["budget"]["bytes"], "hrrrBytes": res["hrrrBytes"],
            "nbmBytes": res["nbmBytes"], "metarBytes": res["metarBytes"], "projectedWindowBytes": proj,
            "stopIfProjectedAbove": PROJECTED_STOP_BYTES}


def build_rows(window: str, store_root: str, cfg: dict | None = None) -> tuple[list[dict], dict]:
    """Rows for every planned (init, lead) x station from the store (read only), with the accounting. HRRR point values per row; in pw
    also R8's NBM rows (R8.build_rows: bilinear blend in the carrier box, non-bilinear = missing) for B0. A planned pair is missing
    when its HRRR object or (pw) its NBM pair is missing; every missing value is 'no event forecast' and counted."""
    _, ingest, _, store, validate = R8._runtime()
    cfg = cfg if cfg is not None else ingest.load_config(WSW.LAKES_JSON)
    if not os.path.isdir(store_root):
        raise Refused(f"REFUSED: store folder {store_root} not found")
    st = store.LocalStore(store_root)
    pairs = night_pairs(window)
    days = obs_days(window, pairs)
    lo, hi = dt.datetime.combine(days[0], dt.time(), UTC), dt.datetime.combine(days[-1], dt.time(23, 59), UTC)
    obs = {k: v for k, v in validate.load_obs(st, lo, hi).items() if k[1] < H2_START}
    stations = sorted(cfg["stations"])
    acc = {"plannedPairs": len(pairs), "plannedRows": len(pairs) * len(stations), "plannedRowsPerStation": len(pairs),
           "plannedObsDays": len(days), "missingObsDays": [f"{d:%Y-%m-%d}" for d in days if not st.exists(f"metar/{d:%Y%m%d}.json.gz")],
           "missingPairs": 0, "missingPairKeys": [], "hrrrMissingPairs": 0, "hrrrMissingPairKeys": [], "rowsBuilt": 0, "rowsNotBuilt": 0,
           "obsMissing": 0, "obsMissingByStation": {s: 0 for s in stations}, "s10Missing": 0, "s80Missing": 0, "t2mMissing": 0,
           "tsfcMissing": 0, "featuresMissing": 0}
    rows = []
    for t, lead in pairs:
        o = st.get_json(hrrr_key(t, lead))
        ok = bool(o) and o.get("status") == "complete"
        if not ok:
            acc["hrrrMissingPairs"] += 1
            acc["hrrrMissingPairKeys"].append(f"{t:%Y%m%d%H}f{lead:02d}")
        vt = t + dt.timedelta(hours=lead)
        for sid in stations:
            ob = obs.get((sid, vt))
            v = ((o.get("stations") or {}).get(sid) if ok else None) or {}
            r = {"station": sid, "init": f"{t:%Y-%m-%dT%H:%M:%SZ}", "lead": lead, "valid": f"{vt:%Y-%m-%dT%H:%M:%SZ}",
                 "obsSpeed": None if not ob else ob["speedMS"], "s10": v.get("s10"), "s80": v.get("s80"), "t2m": v.get("t2m"),
                 "tsfc": v.get("tsfc")}
            if not ok:
                r["hrrrPairMissing"] = True
            acc["rowsBuilt" if ok else "rowsNotBuilt"] += 1
            acc["obsMissing"] += ob is None
            acc["obsMissingByStation"][sid] += ob is None
            for k in ("s10", "s80", "t2m", "tsfc"):
                acc[f"{k}Missing"] += not _finite(r[k])
            acc["featuresMissing"] += features(r) is None
            rows.append(r)
    missing = set(acc["hrrrMissingPairKeys"])
    if window == "pw":
        if R8.night_pairs("pw") != pairs:
            raise Refused("REFUSED: R8's pw pairs differ from R9's; B0 cannot be built with R8's rows")
        nrows, nacc = R8.build_rows("pw", store_root, cfg)
        nb = {(r["station"], r["init"], r["lead"]): r for r in nrows}
        for r in rows:
            n = nb[(r["station"], r["init"], r["lead"])]
            if n.get("obsSpeed") != r["obsSpeed"]:
                raise Refused(f"REFUSED: R8's NBM row and the R9 row disagree on the observation at {r['station']} {r['valid']}")
            r.update({"b0S10": n.get("s10"), "nbmVersion": n.get("nbmVersion"), "nbmWeights": n.get("weights")})
            if n.get("pairMissing"):
                r["nbmPairMissing"] = True
        acc["nbm"] = {k: nacc[k] for k in ("missingPairs", "rowsBuilt", "rowsNotBuilt", "s10Missing", "weightsNotBilinear")}
        acc["nbmMissingPairKeys"] = list(nacc["missingPairKeys"])
        missing |= set(nacc["missingPairKeys"])
    acc["missingPairKeys"] = sorted(missing)
    acc["missingPairs"] = len(missing)
    return rows, acc


# ---------------------------------------------------------------------------------------------------------------------- CLI
def _budget(led, window: str, max_bytes: int = BUDGET_BYTES):
    return WSW.Budget(os.path.join(str(led.dir), f"{PROTOCOL_ID}.budget-{window}.json"), max_bytes=max_bytes)


def fetch_metadata(budget, opener=None) -> dict:
    """select: R8's metadata fetch (IEM listings and the GHCNh inventory through R6's budgeted fetch)."""
    return R8.fetch_metadata(budget, opener)


def _cmd_select(a, psha, led) -> int:
    key = key_for("select", "pw")
    if not (a.w_now_3_stations and a.r6_pw_stations and a.r7_pw2_stations and a.r8_pw3_stations):
        raise Refused("REFUSED: select needs --w-now-3-stations, --r6-pw-stations, --r7-pw2-stations and --r8-pw3-stations (all sha256 pinned)")
    csv_path, r6_path, r7_path, r8_path = (os.path.realpath(x) for x in (a.w_now_3_stations, a.r6_pw_stations, a.r7_pw2_stations,
                                                                          a.r8_pw3_stations))
    w_now_3 = WSW.read_w_now_3(csv_path)
    extra = R8.read_pinned_stations(r6_path, R8.R6_PW_STATIONS_SHA256, R8.R6_PW_IDS, "R6 PW") + \
        R8.read_pinned_stations(r7_path, R8.R7_PW2_STATIONS_SHA256, R8.R7_PW2_IDS, "R7 PW2") + \
        R8.read_pinned_stations(r8_path, R8_PW3_STATIONS_SHA256, R8_PW3_IDS, "R8 PW3")
    WSW.check_points()
    stations_path = os.path.join(a.out, "pw", STATIONS_FILE)
    meta_dir = os.path.join(a.out, "pw", "metadata")
    files = {"r6PwStations": Path(r6_path), "r7Pw2Stations": Path(r7_path), "r8Pw3Stations": Path(r8_path), "wNow3Stations": Path(csv_path),
             "points.json": Path(WSW.POINTS_JSON), "lakes.json": Path(WSW.LAKES_JSON), "runner": Path(os.path.abspath(__file__)),
             "r8Runner": Path(os.path.abspath(R8.__file__)), "r6Runner": Path(os.path.abspath(WSW.__file__)), "ledgerModule": Path(PRL.__file__)}
    led.bind_inputs("select", key, files)

    def compute(run):
        if os.path.exists(stations_path):
            raise Refused(f"REFUSED: {STATIONS_FILE} already exists in --out/pw; it is never overwritten")
        raw = fetch_metadata(_budget(led, "select", R8.SELECT_BUDGET_BYTES))
        os.makedirs(meta_dir, exist_ok=True)
        shas = {}
        for name, b in raw.items():
            fn = name if name.endswith(".txt") else f"{name}.geojson"
            with open(os.path.join(meta_dir, fn), "xb") as fh:
                fh.write(b)
            shas[name] = sha256_bytes(b)
        inv = R8.parse_ghcnh_inventory(raw["ghcnh-inventory.txt"].decode("latin-1"))
        lag_ok, lag_share = R8.inventory_lag_ok(inv)
        if not lag_ok:
            raise Refused(f"REFUSED: the GHCNh inventory covers 2026-02 for only {lag_share:.1%} of US stations (< {R8.LAG_SHARE:.0%})")
        listings = {net: WSW.parse_network_listing(raw[net], net) for net in WSW.PW_NETWORKS + WSW.COORD_NETWORKS}
        presence = {net: R8.parse_presence(raw[net], net) for net in WSW.PW_NETWORKS}
        sel = select_pw4(listings, presence, inv, w_now_3, extra)
        doc = {"schema": STATIONS_SCHEMA, "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS, "runNumber": run,
               "status": sel["status"], "stationCount": sel["stationCount"], "selectedAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}",
               "rule": {"candidates": list(WSW.PW_NETWORKS), "archiveBeginOnOrBefore": WSW.PW_ARCHIVE_BEGIN_MAX, "bufferKm": WSW.PW_BUFFER_KM,
                        "salt": PW_SALT, "count": sel["countUsed"], "maximum": WSW.PW_COUNT, "minimum": MIN_PW_STATIONS, "maxPerState": WSW.PW_MAX_PER_STATE,
                        "carrierBoxDeg": WSW.PW_BOX_DEG,
                        "presence": ["online", "archive_end null", "METAR_RESET_MINUTE", "GHCNH_ID",
                                     "GHCNh count >= 24 x days in each of " + ", ".join(f"{y}-{m:02d}" for y, m in R8.PRESENCE_MONTHS)],
                        "excluded": ["frozen 8", "W-NOW-3", "points.json", "iem-wind", "R6 PW", "R7 PW2", "R8 PW3",
                                     "25 km buffer around all of them"]},
               "metadata": {name: {"path": os.path.join(meta_dir, name if name.endswith('.txt') else f'{name}.geojson'), "sha256": s}
                            for name, s in shas.items()},
               "inventoryFeb2026Share": lag_share,
               "exclusionSources": {"lakesJsonSha256": WSW.LAKES_JSON_SHA256, "pointsJsonSha256": WSW.POINTS_JSON_SHA256,
                                    "wNow3Stations": {"path": csv_path, "sha256": WSW.W_NOW_3_STATIONS_SHA256},
                                    "r6PwStations": {"path": r6_path, "sha256": R8.R6_PW_STATIONS_SHA256},
                                    "r7Pw2Stations": {"path": r7_path, "sha256": R8.R7_PW2_STATIONS_SHA256},
                                    "r8Pw3Stations": {"path": r8_path, "sha256": R8_PW3_STATIONS_SHA256}},
               "counts": dict(sel["counts"], presenceFailed=len(sel["presenceFailed"])), "presenceFailed": sel["presenceFailed"],
               "perState": sel["perState"], "dropped": sel["dropped"], "eligibleRanking": sel["eligibleRanking"], "stations": sel["stations"],
               "transferCaveat": "PW4 stations are not the frozen 8 (HRRR fitted at the frozen 8 in 2024-25, scored at inland AL/TN/MS/GA "
                                 "stations in 2025-26)."}
        if sel["status"] == "SELECTED":
            doc["config"] = pw4_config(doc)
        else:
            doc["why"] = sel["why"]
        WSW._write_once(stations_path, doc)
        return {"stations": Path(stations_path)}, {"status": sel["status"], "stationCount": sel["stationCount"], "stations": [s["id"] for s in sel["stations"]],
                                                  "perState": sel["perState"], "counts": doc["counts"], "runNumber": run}
    entry, run = result_step(led, "select", key, {"window": "pw", "r6": r6_path, "r7": r7_path, "r8": r8_path, "wNow3": csv_path},
                             files, compute)
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], "result": entry["result"]}, indent=1))
    return 0


def _cmd_fetch(a, psha, led) -> int:
    if not a.month:
        raise Refused("REFUSED: fetch needs --month (a fixed key, or 'smoke' for the scored window)")
    key = key_for("fetch", a.window, a.month)
    guard_busy_minute()
    guard_select(led)
    cfg = guard_pw_stations(led, a.out)[1] if a.window == "pw" else None
    smoke = a.month == "smoke"
    projection = None
    if a.window == "pw":
        guard_fitted(guard_fit_sha(led, a.out, a.fit_sha)[0])
        guard_results_confirmed(led)
        if smoke and os.path.exists(os.path.join(a.out, "pw", SMOKE_FILE)):
            raise Refused(f"REFUSED: {SMOKE_FILE} already exists; the smoke result is never overwritten")
        if not smoke:
            guard_smoke(led, a.out)
    else:
        projection = cal9_projection(led, a.out)
        if projection["projectedWindowBytes"] > PROJECTED_STOP_BYTES:
            raise Refused(f"REFUSED: CAL9 is projected at {projection['projectedWindowBytes']} bytes ({projection['basis']}), above "
                          f"{PROJECTED_STOP_BYTES}; stop and report")
    if began(led, "rows", "rows:pw") if a.window == "pw" else began(led, "fit", "fit:cal9"):
        raise Refused("REFUSED: the inputs of this window are fixed (rows or fit has begun); no further fetch")
    pairs = month_pairs(a.window, a.month)
    free = WSW.guard_free_space(a.out, a.min_free_gb)
    led.begin("fetch", key, {"window": a.window, "month": a.month, "pairs": len(pairs)})
    try:
        res = do_fetch(a.window, a.out, pairs, _budget(led, a.window), a.min_free_gb, cfg=cfg)
    except BaseException as e:
        led.abort_before_result("fetch", key, f"{type(e).__name__}: {e}"[:300])
        raise
    outputs = None
    if res.get("pairsFailed"):
        # R8's rule (review of #286), smoke included: failed pairs get FETCH_RETRIES re-runs (stored pairs are kept and skipped); then
        # the key completes with its failures in a write-once file, and the completeness rule (<= 1% of pairs missing) decides at
        # fit/rows. For smoke the projection floor (>= 30 of 40 stored) must also hold.
        prior = sum(1 for e in led.entries() if e["step"] == "fetch" and e["key"] == key and e["status"] == PRL.ABORTED
                    and "pairs failed" in str(e.get("reason") or ""))
        if prior < FETCH_RETRIES:
            led.abort_before_result("fetch", key, f"{res['pairsFailed']} pairs failed; re-run this key")
            print(json.dumps(res, indent=1))
            raise Refused(f"REFUSED: {res['pairsFailed']} pairs failed in {key}; re-run the same fetch command "
                          f"(stored pairs are kept; retry {prior + 1} of {FETCH_RETRIES})")
        if smoke and (res.get("storedPairs") or 0) < SMOKE_MIN_STORED:
            led.abort_before_result("fetch", key, f"{res['pairsFailed']} pairs failed after {FETCH_RETRIES} retries; "
                                                  f"{res.get('storedPairs')} stored, below the smoke floor")
            print(json.dumps(res, indent=1))
            raise Refused(f"REFUSED: after {FETCH_RETRIES} retries only {res.get('storedPairs')} of {len(pairs)} smoke pairs stored "
                          f"(< {SMOKE_MIN_STORED}); no projection is made; stop and report")
        p = os.path.join(a.out, a.window, f"fetch-failures-{a.month}.json")
        WSW._write_once(p, {"key": key, "pairsFailed": res["pairsFailed"], "errors": res.get("errors", []),
                            "afterRetries": FETCH_RETRIES, "rule": "the completeness rule (<= 1% of pairs missing) decides at fit/rows"
                            + ("; smoke pairs still missing are left to the 2025-10 month's own retries" if smoke else "")})
        outputs = {"failures": Path(p)}
    if smoke:
        try:
            p = os.path.join(a.out, "pw", SMOKE_FILE)
            WSW._write_once(p, smoke_document(pairs, res, psha))
        except BaseException as e:
            led.abort_before_result("fetch", key, f"{type(e).__name__}: {e}"[:300])
            raise
        outputs = dict(outputs or {}, smoke=Path(p))
    led.complete("fetch", key, outputs)
    res.update({"freeGbBefore": round(free, 1), "key": key})
    if projection:
        res["projectionBeforeMonth"] = projection
    print(json.dumps(res, indent=1))
    return 0


def _cmd_fit(a, psha, led) -> int:
    guard_select(led)
    done = {e["key"] for e in led.entries() if e["step"] == "fetch" and e["status"] == PRL.COMPLETED}
    todo = [m for m in FETCH_MONTHS["cal9"] if f"fetch:cal9:{m}" not in done]
    if todo:
        raise Refused(f"REFUSED: CAL9 months not completed: {', '.join(todo)}; fetch them before fit")
    fit_path = os.path.join(a.out, FIT_FILE)
    src = os.path.join(a.out, "cal9", "store")
    gap, _ = cal9_check(a.out)                      # before bind/begin: a gap refuses WITHOUT beginning fit:cal9
    if gap:
        raise Refused(f"REFUSED: CAL9 gap: {gap}" + CAL9_GAP_TAIL)
    files = {"hrrr": Path(src, "hrrr"), "metar": Path(src, "metar")}
    led.bind_inputs("fit", "fit:cal9", files)

    def compute(run):
        if os.path.exists(fit_path):
            raise Refused("REFUSED: a fit file already exists in --out")
        rows, acc = build_rows("cal9", src)
        for r in rows:
            r["obsEvent"] = r.get("obsSpeed") is not None and r["obsSpeed"] >= T15
        fit = fit_from_rows(rows, acc)
        fit.update({"schema": "sector-wind-wsw-r9-fit-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS,
                    "window": "CAL9: HRRR hourly inits, night valid hours 01..08 UTC on valid dates 2024-10-07..2025-03-31, 8 frozen stations",
                    "accounting": {k: v for k, v in acc.items() if not k.endswith("Keys")}, "runNumber": run,
                    "frozenAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}"})
        WSW._write_once(fit_path, fit)
        summ = {m: {k: fit[m].get(k) for k in ("status", "reason", "pStar", "thresholdRule", "calCsi", "fitRows", "fitEventRows", "coef",
                                               "iterations")} for m in ("H-S", "H-W")}
        return {"fit": Path(fit_path)}, dict(summ, runNumber=run)
    entry, run = result_step(led, "fit", "fit:cal9", {"source": "fetched", "storePath": src}, files, compute)
    print(f"fit sha256 {entry['outputs']['fit']} (run {run}, counted {entry['counted']}). Post it on Sector_Ops #51 before any PW4 fetch.")
    return 0


def _cmd_rows(a, psha, led) -> int:
    cfg = guard_pw_stations(led, a.out)[1]
    fit, fsha = guard_fit_sha(led, a.out, a.fit_sha)
    guard_fitted(fit)
    guard_results_confirmed(led)
    guard_smoke(led, a.out)
    guard_pw_fetched(led)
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
    guard_pw_stations(led, a.out)
    fit, fsha = guard_fit_sha(led, a.out, a.fit_sha)
    guard_results_confirmed(led)
    guard_confirmed(led, "rows", "rows:pw", "pw")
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
    res_path = os.path.join(a.out, "pw", "wsw-r9-result.json")
    inputs = {"fit": fsha, "rows": rows_entry["outputs"]["rows"], "accounting": rows_entry["outputs"]["accounting"]}

    def compute(run):
        if os.path.exists(res_path):
            raise Refused("REFUSED: a result is already recorded in --out")
        rows = [json.loads(l) for l in open(rows_path) if l.strip()]
        res = score(rows, fit, json.load(open(acc_path)))
        res.update({"schema": "sector-wind-wsw-r9-result-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "fitSha256": fsha,
                    "rowsSha256": inputs["rows"], "accountingSha256": inputs["accounting"], "inputHashes": ihash, "ledgerAnchor": led.anchor(),
                    "code": code_identity(), "runNumber": run, "window": "pw", "scoredAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}",
                    "h2": "R9 has no H2 step; H2 stays sealed until 2027-01-01",
                    "admission": "none: evidence only; any score or evidence change goes through refresh_wind_score.py (HELD) and Michael"})
        WSW._write_once(res_path, res)
        return {"result": Path(res_path)}, {"outcome": res["outcome"], "dim1Gate": res.get("dim1Gate"), "runNumber": run}
    entry, run = result_step(led, "score", key, {"fitSha256": fsha, "window": "pw"}, inputs, compute)
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], "result": entry["result"]}, indent=1))
    return 0


def plan(window: str) -> dict:
    p = night_pairs(window)
    per_pair = HRRR_PAIR_BYTES + (NBM_PAIR_BYTES if window == "pw" else 0)
    n_st = WSW.PW_COUNT if window == "pw" else WSW.STATIONS_N
    return {"window": window, "initLeadPairs": len(p), "plannedRows": len(p) * n_st, "hrrrMessages": len(p) * len(HRRR_FIELDS),
            "nbmMessages": len(p) * len(R8.NBM_FIELDS) if window == "pw" else 0,
            "byLead": {l: sum(1 for _, x in p if x == l) for l in LEADS}, "obsDays": len(obs_days(window, p)),
            "estimatedBytes": len(p) * per_pair, "projectedStopBytes": PROJECTED_STOP_BYTES, "budgetBytes": BUDGET_BYTES}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    ap.add_argument("cmd", choices=("verify", "anchor", "plan", "cal9-check", "select", "fit", "fetch", "rows", "score", "confirm-result",
                                    "audit"))
    ap.add_argument("--window", choices=WINDOWS)
    ap.add_argument("--step", choices=("select", "fit", "rows", "score"))
    ap.add_argument("--out", help=f"output folder <research root>/{OUT_NAME}")
    ap.add_argument("--fit-sha", help="pw: the counted fit's sha256")
    ap.add_argument("--month", help="fetch: YYYY-MM (valid month) of the window, or 'smoke' (pw only)")
    ap.add_argument("--min-free-gb", type=float, default=WSW.DEFAULT_MIN_FREE_GB)
    ap.add_argument("--r6-pw-stations", help="select: R6's counted pw/pw-stations.json (sha256 pinned)")
    ap.add_argument("--r7-pw2-stations", help="select: R7's counted pw/pw2-stations.json (sha256 pinned)")
    ap.add_argument("--r8-pw3-stations", help="select: R8's counted pw/pw3-stations.json (sha256 pinned)")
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
        if a.cmd == "cal9-check":                   # diagnostic, no ledger: CAL9 completeness before fit
            if not a.out:
                raise Refused("REFUSED: cal9-check needs --out")
            gap, summ = cal9_check(guard_r9_out(os.path.realpath(a.out)))
            print(json.dumps(summ, indent=1))
            print(f"CAL9 GAP: {gap}" + CAL9_GAP_TAIL if gap else "OK: CAL9 has no gap (R8 completeness rule)")
            return 3 if gap else 0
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
        a.out = guard_r9_out(WSW.guard_out(a.out, led))
        guard_clock(led)
        if a.cmd == "fit":
            return _cmd_fit(a, psha, led)
        if not a.window:
            raise Refused(f"REFUSED: {a.cmd} needs --window")
        if a.cmd == "select":
            if a.window != "pw":
                raise Refused("REFUSED: select is the scored-window station selection (--window pw)")
            return _cmd_select(a, psha, led)
        if a.cmd == "fetch":
            return _cmd_fetch(a, psha, led)
        if a.window == "cal9":
            raise Refused("REFUSED: CAL9 is used only by fit")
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
