#!/usr/bin/env python3
"""Wind strong-wind nights from HRRR: read-only fetcher and scorer for protocol WSW-2026-12-12-R10.

The protocol (docs/brains/wind-strong-wind/WSW-2026-12-12-R10.protocol.json) is pinned by sha256 below; the runner refuses any
other file. R10 is a NEW protocol, not a recovery of R9 (R9 stalled before its fit, #51 7651475040: 21.3% of its CAL9 rows had no
observation because its training stations were never put through the presence rule). R10 is R9's method unchanged (features,
damped Newton solver, threshold, decision, block bootstrap with a new seed, leads, hours, windows, budget, guards, retry rule,
smoke floor, cal-check and confirmation guards) plus two changes:
  1. the TRAINING stations are chosen by a counted, metadata-only result step select:cal: every candidate among the frozen 8 and
     R6's 8 PW stations that passes R8's presence rule in EVERY month 2024-10..2025-03 (and IEM archive_begin <= 2024-10-07);
     at least 5, else NOT_EVALUABLE and nothing is fetched;
  2. the SCORED stations (PW5) are chosen by select:pw after select:cal: R9's select (R8's presence rule, R6's ranking walk 8 -> 7
     -> 6, R10's salt) excluding everything R9 excluded PLUS R9's PW4 stations (sha256 pinned) PLUS the R10 CAL stations.
One method is decided, once, on the PW window (night valid hours 01..08 UTC on the valid dates 2025-10-07..2026-02-28):
  B0   deterministic NBM v4.3 10 m speed >= 15 mph (reference; R8's B0, imported through R9)
  H-S  R9's ridge logistic classifier on HRRR x1 = S10, x2 = ln((S80+0.5)/(S10+0.5)), x3 = TMP 2 m - TMP surface (primary),
       fitted with its threshold on CAL (HRRR, valid dates 2024-10-07..2025-03-31, the counted CAL stations)
  H-W  the same classifier on x1 only (descriptive)
SUPPORTED iff the Bonferroni (1 method x 5 leads) block-bootstrap lower bound of CSI(H-S) - CSI(B0) > 0 at every lead.
Every output is labelled INTERNAL_EXPERIMENTAL / NOT_FOR_CUSTOMERS. No H2 step; no init on or after 2026-10-07.

R9's runner (wind_strong_night_r9.py), and through it R8's and R6's, is reused by import and never modified.

    verify                              protocol sha256 == the pinned registration
    anchor                              write the 'Run anchor:' text to post on #51 (before any step)
    plan    --window cal|pw             (init, lead) pairs and the byte estimate; no network
    select  --window cal --out O        key select:cal (result step): IEM listings + GHCNh inventory (metadata only)
            --r6-pw-stations F
    select  --window pw --out O         key select:pw (result step), after select:cal is confirmed
            --r6-pw-stations F --r7-pw2-stations F --r8-pw3-stations F --r9-pw4-stations F --w-now-3-stations CSV
    fetch   --window W --month M|smoke  key fetch:<W>:<M>; resumable inside a key; pw needs --fit-sha
    cal-check --out O                   no ledger: the CAL completeness check (run it before fit)
    fit     --out O                     key fit:cal (result step): H-S and H-W on CAL
    rows    --window pw --fit-sha S     key rows:pw (result step)
    score   --window pw --fit-sha S     key score:pw (result step)
    confirm-result --step S --window W  retry confirming a posted 'Run result:' comment
    audit                               the ledger summary, checked against #51

Selection, fitting and scoring are standard library; fetch/rows import the Wind runtime (numpy, eccodes) lazily.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import protocol_run_ledger as PRL  # noqa: E402
import wind_strong_night_r9 as R9  # noqa: E402  (R9 runner, reused by import; never modified)

R8, WSW = R9.R8, R9.WSW                             # R8's and R6's runners, as R9 imports them (never modified)
Refused, BudgetExceeded = WSW.Refused, WSW.BudgetExceeded
sha256_bytes, sha256_file = WSW.sha256_bytes, WSW.sha256_file
_patched = R9._patched

REPO = WSW.REPO
PROTOCOL = os.path.join(REPO, "docs", "brains", "wind-strong-wind", "WSW-2026-12-12-R10.protocol.json")
REGISTERED_SHA256 = "0d943cd1f5a1b296a5bf9524910c9c72ef66462ae4161abed4277c4898587e76"
PROTOCOL_ID = "WSW-2026-12-12-R10"
RESULT_STEPS = R9.RESULT_STEPS                      # select, fit, rows, score
WINDOWS = ("cal", "pw")                             # no H2 step in R10
R9_WINDOW = {"cal": "cal9", "pw": "pw"}             # R9's name of the same pairs (CAL = R9's CAL9 dates and pairs)
FETCH_MONTHS = {"cal": R9.FETCH_MONTHS["cal9"], "pw": R9.FETCH_MONTHS["pw"]}
UTC = dt.timezone.utc
CAL_VALID_DATES = R9.CAL9_VALID_DATES               # 2024-10-07..2025-03-31
PW_VALID_DATES = R9.PW_VALID_DATES                  # 2025-10-07..2026-02-28
H2_START = R9.H2_START
LEADS, NIGHT_HOURS = R9.LEADS, R9.NIGHT_HOURS
LABELS = R9.LABELS
WINDOW_LABEL = ("HRRR (fit 2024-25 cool season, presence-checked CAL stations) vs NBM v4.3, 2025-26 cool-season nights at PW5 "
                "stations (season and site-transfer caveats)")
T15 = R9.T15
METHODS, FEATURES = R9.METHODS, R9.FEATURES
BOOT_N, BOOT_SEED = R9.BOOT_N, 20261214             # R9 used 20261213, R8 20261212
LOWER_PCT = R9.LOWER_PCT
BUSY_FROM_MINUTE = R9.BUSY_FROM_MINUTE              # 36
BUDGET_BYTES, PROJECTED_STOP_BYTES = R9.BUDGET_BYTES, R9.PROJECTED_STOP_BYTES
PROJECTION_MIN_PAIRS, SMOKE_MIN_STORED = R9.PROJECTION_MIN_PAIRS, R9.SMOKE_MIN_STORED
FETCH_RETRIES = R9.FETCH_RETRIES                    # 2
SELECT_BUDGET_BYTES = R8.SELECT_BUDGET_BYTES        # 200 MB per select step (each select step has its own budget file)
MIN_PW_STATIONS = R9.MIN_PW_STATIONS                # 6
FIT_FILE = "wsw-r10-fit.json"
SMOKE_FILE = R9.SMOKE_FILE                          # pw/smoke.json (R9's guard_smoke reads it)
STATIONS_FILE = "pw5-stations.json"
STATIONS_SCHEMA = "sector-wind-wsw-r10-pw5-stations-v1"
CAL_STATIONS_FILE = "cal-stations.json"
CAL_STATIONS_SCHEMA = "sector-wind-wsw-r10-cal-stations-v1"
RESULT_FILE = "wsw-r10-result.json"
OUT_NAME = "wsw-2026-12-12-r10"
FOREIGN_RUN_FOLDERS = frozenset(R9.FOREIGN_RUN_FOLDERS | {"wsw-2026-12-12-r9"})
PW_SALT = "WSW-2026-12-12-R10|"
WAIT_SECONDS, WAIT_LIMIT_SECONDS = R9.WAIT_SECONDS, R9.WAIT_LIMIT_SECONDS

# select:cal
MIN_CAL_STATIONS = 5
CAL_ARCHIVE_BEGIN_MAX = "2024-10-07"
CAL_PRESENCE_MONTHS = ((2024, 10), (2024, 11), (2024, 12), (2025, 1), (2025, 2), (2025, 3))
CAL_INVENTORY_YEARS = (2024, 2025)
FROZEN_IDS = WSW.STATION_IDS                        # 15M, 4A6, 8A1, 9A4, DCU, HSV, MSL, SNH (lakes.json)

# select:pw: R9's PW4 stations are excluded (sha256 pinned; R9 stalled before fit, no PW4 value was read)
R9_PW4_STATIONS_SHA256 = "47ed8845dccca27abcfe0778c369fd575823b268182cc0a89be025389b5a382a"
R9_PW4_IDS = ("AGS", "JAN", "ALX", "CKM", "RVJ", "2J5", "MGM", "PRN")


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
def _r9w(window: str) -> str:
    if window not in WINDOWS:
        raise Refused(f"REFUSED: window {window!r} is not part of R10 (cal, pw only; R10 has no H2 step)")
    return R9_WINDOW[window]


def night_pairs(window: str):
    """R9's pairs: cal = R9's CAL9 pairs (valid 2024-10-07..2025-03-31), pw = R9's (and R8's) pw pairs."""
    return R9.night_pairs(_r9w(window))


def month_pairs(window: str, month: str | None):
    return R9.month_pairs(_r9w(window), month)


def obs_days(window: str, pairs=None):
    return R9.obs_days(_r9w(window), pairs)


def store_root(out: str, window: str) -> str:
    """Where R9's do_fetch (reused unchanged) keeps the window's store: <out>/cal9/store for CAL, <out>/pw/store for PW."""
    return os.path.join(out, _r9w(window), "store")


def ledger_keys() -> dict:
    return {"select": ["select:cal", "select:pw"], "fit": ["fit:cal"],
            "fetch": [f"fetch:{w}:{m}" for w in WINDOWS for m in FETCH_MONTHS[w]],
            "rows": ["rows:pw"], "score": ["score:pw"]}


def key_for(step: str, window: str, month: str | None = None) -> str:
    key = f"{step}:{window}" + (f":{month}" if step == "fetch" else "")
    if key not in ledger_keys().get(step, []):
        raise Refused(f"REFUSED: {step} key {key} is not one of the protocol's fixed keys")
    return key


# ------------------------------------------------------------------------------------------------------ CAL station selection
def cal_candidates(r6_stations: list[dict]) -> list[dict]:
    """The frozen 8 (lakes.json coordinates) and R6's 8 PW stations (coordinates from R6's sha256-pinned pw-stations.json).
    Never R7's PW2 stations (R7b may still score them) and never R9's PW4 stations."""
    cfg = json.load(open(WSW.LAKES_JSON))
    out = [{"id": sid, "lat": cfg["stations"][sid]["lat"], "lon": cfg["stations"][sid]["lon"], "source": "frozen 8",
            "lake": cfg["stations"][sid]["lake"]} for sid in FROZEN_IDS]
    out += [{"id": s["id"], "lat": s["lat"], "lon": s["lon"], "source": "R6 PW", "lake": None} for s in r6_stations]
    ids = [c["id"] for c in out]
    if sorted(ids) != sorted(set(FROZEN_IDS) | set(R8.R6_PW_IDS)) or len(ids) != len(set(ids)):
        raise Refused("REFUSED: the CAL candidates are not exactly the frozen 8 and R6's 8 PW stations")
    banned = set(ids) & (set(R8.R7_PW2_IDS) | set(R9_PW4_IDS))
    if banned:
        raise Refused(f"REFUSED: {sorted(banned)} are R7 PW2 or R9 PW4 stations; they are never CAL candidates")
    return out


def cal_presence(sid: str, listings: dict, presence: dict, inv: dict) -> tuple[bool, str, dict]:
    """R8's presence rule over the CAL months, plus IEM archive_begin <= 2024-10-07: (pass, reason, the metadata used)."""
    nets = [n for n in WSW.PW_NETWORKS if sid in (listings.get(n) or {})]
    if len(nets) > 1:
        raise Refused(f"REFUSED: CAL candidate {sid} is listed in {nets}; the presence rule needs one entry per id")
    if not nets:
        return False, "not in the IEM AL/TN/MS/GA listings", {}
    net = nets[0]
    ab = listings[net][sid]["archiveBegin"]
    meta = presence.get(net, {}).get(sid)
    g = (meta or {}).get("ghcnhId")
    info = {"network": net, "archiveBegin": ab, "ghcnhId": g,
            "ghcnhCounts": {f"{y}-{m:02d}": (inv.get((g, y)) or [None] * 12)[m - 1] for y, m in CAL_PRESENCE_MONTHS} if g else None}
    if not ab or ab > CAL_ARCHIVE_BEGIN_MAX:
        return False, f"IEM archive_begin {ab} is not on or before {CAL_ARCHIVE_BEGIN_MAX}", info
    with _patched(R8, PRESENCE_MONTHS=CAL_PRESENCE_MONTHS):
        ok, why = R8.presence_ok(meta, inv)
    return ok, why, info


def select_cal(listings: dict, presence: dict, inv: dict, candidates: list[dict]) -> dict:
    """select:cal. Keep EVERY candidate that passes (no ranking, no count cap); at least 5 or NOT_EVALUABLE."""
    passed, failed = [], []
    for c in candidates:
        ok, why, info = cal_presence(c["id"], listings, presence, inv)
        rec = dict(c, **info)
        if ok:
            passed.append(rec)
        else:
            failed.append(dict(rec, why=why))
    sel = {"stations": passed, "stationCount": len(passed), "presenceFailed": failed,
           "counts": {"candidates": len(candidates), "passed": len(passed), "presenceFailed": len(failed)}}
    if len(passed) < MIN_CAL_STATIONS:
        sel.update({"status": "NOT_EVALUABLE", "stations": [], "stationCount": 0, "passedBelowMinimum": [s["id"] for s in passed],
                    "why": f"{len(passed)} CAL candidates pass the presence rule (< {MIN_CAL_STATIONS})"})
    else:
        sel["status"] = "SELECTED"
    return sel


def cal_config(doc: dict) -> dict:
    """The CAL fetch/rows configuration from the counted cal-stations.json: stations only (CAL has no NBM, so no carrier box)."""
    sts = doc.get("stations") or []
    if len(sts) < MIN_CAL_STATIONS:
        raise Refused(f"REFUSED: the CAL station document holds {len(sts)} stations (< {MIN_CAL_STATIONS}); nothing is fetched")
    return {"version": f"{PROTOCOL_ID} CAL stations", "lakes": {},
            "stations": {s["id"]: {"lake": s.get("lake"), "network": f"IEM {s['network']}", "lat": s["lat"], "lon": s["lon"],
                                   "sensorHeightM": 10.0} for s in sts}}


# ------------------------------------------------------------------------------------------------------- PW5 station selection
def select_pw5(listings: dict, presence: dict, inv: dict, w_now_3: list[dict], extra: list[dict]) -> dict:
    """R9's select (R9.select_pw4: R8's presence rule, R6's ranking walk 8 -> 7 -> 6) with R10's salt; extra holds R6 PW, R7 PW2,
    R8 PW3, R9 PW4 and the R10 CAL stations (all with the 25 km buffer)."""
    with _patched(R9, PW_SALT=PW_SALT):
        sel = R9.select_pw4(listings, presence, inv, w_now_3, extra)
    banned = set(R9_PW4_IDS) | {e["id"] for e in extra}
    for st in sel["stations"]:
        if st["rankKey"] != sha256_bytes((PW_SALT + st["id"]).encode()) or st["id"] in banned:
            raise Refused(f"REFUSED: station {st['id']} was not ranked with the R10 salt or is excluded; selection not made")
    return sel


def pw5_config(doc: dict) -> dict:
    cfg = R9.pw4_config(doc)
    cfg["version"] = f"{PROTOCOL_ID} PW5 stations"
    for lake in cfg["lakes"].values():
        lake["role"] = "R10 PW5 carrier for the NBM B0 point (R8 carrier rule); HRRR uses the nearest grid point"
    return cfg


# ---------------------------------------------------------------------------------------------------- method (R9, by import)
_R9_BOOTSTRAP = R9.bootstrap
features, fit_logistic, fit_model, forecasts = R9.features, R9.fit_logistic, R9.fit_model, R9.forecasts


def bootstrap(scored: list[dict], fc: list[dict], n: int = BOOT_N, seed: int = BOOT_SEED) -> dict:
    """R9's bootstrap (R8's block bootstrap) with R10's seed."""
    return _R9_BOOTSTRAP(scored, fc, n, seed)


def score(rows: list[dict], fit: dict, acc: dict, boot_n: int = BOOT_N) -> dict:
    """R9's score (metrics, dimension 1 gate, decision precedence) with R10's bootstrap seed and label."""
    with _patched(R9, bootstrap=bootstrap, WINDOW_LABEL=WINDOW_LABEL):
        return R9.score(rows, fit, acc, boot_n)


CAL_GAP_TAIL = ("; run cal-check before fit; after a gap, R10 cannot complete (a COMPLETED fetch month never re-runs, and nothing is "
                "fitted on a gappy CAL)")


def build_rows(window: str, root: str, cfg: dict):
    return R9.build_rows(_r9w(window), root, cfg)


def cal_check(out: str, cfg: dict) -> tuple[str | None, dict]:
    """CAL completeness (R8.completeness_gap) on the CAL store at the CAL stations, read only, no ledger."""
    rows, acc = build_rows("cal", store_root(out, "cal"), cfg)
    summ = {k: v for k, v in acc.items() if not k.endswith("Keys")}
    summ["missingPairKeys"] = acc["missingPairKeys"][:50]
    return R8.completeness_gap(acc), summ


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


def guard_r10_out(out: str) -> str:
    real = os.path.realpath(out)
    if os.path.basename(real) != OUT_NAME or set(Path(real).parts[:-1]) & FOREIGN_RUN_FOLDERS:
        raise Refused(f"REFUSED: --out must be the research folder's {OUT_NAME}, outside the R6/R7/R7b/R8/R9 folders (got {out})")
    return out


def began(led, step: str, key: str) -> bool:
    return any(e["step"] == step and e["key"] == key and e["status"] == PRL.STARTED for e in led.entries())


def code_identity() -> dict:
    out = R9.code_identity()
    out["r9RunnerSha256"] = out.pop("runnerSha256")
    out["runnerSha256"] = sha256_file(os.path.abspath(__file__))
    return out


def runner_files() -> dict:
    return {"runner": Path(os.path.abspath(__file__)), "r9Runner": Path(os.path.abspath(R9.__file__)),
            "r8Runner": Path(os.path.abspath(R8.__file__)), "r6Runner": Path(os.path.abspath(WSW.__file__)), "ledgerModule": Path(PRL.__file__)}


def input_files(root: str, out: str) -> dict:
    return dict({"hrrr": Path(root, "hrrr"), "nbm": Path(root, "nbm"), "metar": Path(root, "metar"), "grids": Path(root, "grids"),
                 "stations": Path(out, "pw", STATIONS_FILE), "lakes.json": Path(WSW.LAKES_JSON),
                 "windRuntime": Path(WSW.WIND_RUNTIME, "sector_wind")}, **runner_files())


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
    """R6/R7/R8/R9 sequence: begin -> start posted and confirmed -> compute -> complete -> result posted and confirmed."""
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


def guard_confirmed(led, step: str, key: str, window: str) -> None:
    """runBinding.resultStepSequence: a 'Run result:' must be posted AND confirmed (RESULT_CONFIRMED) before the steps that use it."""
    if not any(e["step"] == step and e["key"] == key and e["status"] == PRL.RESULT_CONFIRMED for e in led.entries()):
        raise Refused(f"REFUSED: the 'Run result:' for {key} is not confirmed on #51; post it once, then run "
                      f"`confirm-result --step {step} --window {window}` first")


def guard_results_confirmed(led) -> None:
    """Before any PW fetch, rows or score: select:cal, select:pw and fit:cal confirmed."""
    guard_confirmed(led, "select", "select:cal", "cal")
    guard_confirmed(led, "select", "select:pw", "pw")
    guard_confirmed(led, "fit", "fit:cal", "cal")


def guard_cal_select(led) -> dict:
    try:
        e = led.require("select", "select:cal")
    except PRL.LedgerRefusal as e:
        raise Refused(f"REFUSED: no counted CAL station selection in the run ledger ({e}); run `select --window cal` first")
    if (e.get("result") or {}).get("status") != "SELECTED":
        raise Refused(f"REFUSED: the counted select:cal result is {(e.get('result') or {}).get('status')} (fewer than "
                      f"{MIN_CAL_STATIONS} CAL stations); the outcome is NOT_EVALUABLE and nothing is fetched")
    return e


def read_cal_stations(path: str) -> dict:
    if not os.path.exists(path):
        raise Refused(f"REFUSED: {CAL_STATIONS_FILE} not found in --out/cal")
    doc = json.load(open(path))
    if doc.get("protocolSha256") != REGISTERED_SHA256 or doc.get("schema") != CAL_STATIONS_SCHEMA:
        raise Refused("REFUSED: the CAL station document was made under a different protocol")
    if doc.get("status") != "SELECTED":
        raise Refused(f"REFUSED: the CAL station document is {doc.get('status')}; nothing is fetched")
    return doc


def guard_cal_stations(led, out: str) -> tuple[dict, dict]:
    recorded = guard_cal_select(led)["outputs"]["stations"]
    path = os.path.join(out, "cal", CAL_STATIONS_FILE)
    if not os.path.exists(path) or sha256_file(path) != recorded:
        raise Refused(f"REFUSED: {CAL_STATIONS_FILE} in --out/cal is missing or differs from the counted selection ({recorded})")
    doc = read_cal_stations(path)
    return doc, cal_config(doc)


def guard_select(led) -> dict:
    """Every fetch, fit, rows and score: select:cal and select:pw both counted and SELECTED."""
    guard_cal_select(led)
    try:
        e = led.require("select", "select:pw")
    except PRL.LedgerRefusal as e:
        raise Refused(f"REFUSED: no counted PW5 station selection in the run ledger ({e}); run `select --window pw` first")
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
        raise Refused("REFUSED: the PW5 station document was made under a different protocol")
    return doc, pw5_config(doc)


def guard_fit_sha(led, out: str, given: str | None) -> tuple[dict, str]:
    try:
        recorded = led.require("fit", "fit:cal")["outputs"]["fit"]
    except PRL.LedgerRefusal as e:
        raise Refused(f"REFUSED: no counted fit in the run ledger ({e})")
    if not given or given.strip().lower() != recorded:
        raise Refused(f"REFUSED: --fit-sha {given} is not the counted fit in the run ledger ({recorded})")
    fit, fsha = WSW.load_fit(os.path.join(out, FIT_FILE), REGISTERED_SHA256)
    if fsha != recorded:
        raise Refused(f"REFUSED: the fit file in --out ({fsha}) is not the counted fit ({recorded})")
    return fit, fsha


guard_fitted = R9.guard_fitted                      # H-S NOT_FITTED: no PW fetch
guard_smoke = R9.guard_smoke                        # fetch:pw:smoke COMPLETED, pw/smoke.json, the 30-pair floor and the 95 GB stop
guard_pw_fetched = R9.guard_pw_fetched              # every fetch:pw key COMPLETED, none open


def cal_projection(led, out: str) -> dict:
    """budget.projection for CAL (no smoke step; R9's rule): with >= 40 stored pairs, the window's measured bytes per stored pair x
    all planned pairs; before that the plan estimate. A CAL fetch month refuses to start above PROJECTED_STOP_BYTES."""
    pairs = night_pairs("cal")
    root = store_root(out, "cal")
    stored = sum(1 for t, l in pairs if os.path.exists(os.path.join(root, R9.hrrr_key(t, l))))
    bpath = os.path.join(str(led.dir), f"{PROTOCOL_ID}.budget-cal.json")
    used = json.load(open(bpath)).get("bytes", 0) if os.path.exists(bpath) else 0
    if stored >= PROJECTION_MIN_PAIRS and used:
        proj, how = round(used / stored * len(pairs)), "measured"
    else:
        proj, how = plan("cal")["estimatedBytes"], "plan estimate"
    return {"projectedWindowBytes": proj, "basis": how, "storedPairs": stored, "bytesSoFar": used, "stopIfAbove": PROJECTED_STOP_BYTES}


# ------------------------------------------------------------------------------------------------------------- fetch (R9's)
def do_fetch(window: str, out: str, pairs, budget, min_free_gb: float = WSW.DEFAULT_MIN_FREE_GB, opener=None,
             cfg: dict | None = None) -> dict:
    """R9's fetch (HRRR; plus R8's NBM B0 pair in pw) with the CAL or PW5 configuration; objects are labelled with R10's id."""
    if cfg is None:
        raise Refused("REFUSED: R10's fetch needs the counted station configuration")
    with _patched(R9, PROTOCOL_ID=PROTOCOL_ID):
        res = R9.do_fetch(_r9w(window), out, pairs, budget, min_free_gb, opener, cfg)
    res["window"] = window
    return res


def smoke_document(pairs, res: dict, psha: str) -> dict:
    doc = R9.smoke_document(pairs, res, psha)          # R9's projection and its 30-pair floor
    doc.update({"schema": "sector-wind-wsw-r10-smoke-v1", "protocolId": PROTOCOL_ID})
    return doc


# ---------------------------------------------------------------------------------------------------------------------- CLI
def _budget(led, name: str, max_bytes: int = BUDGET_BYTES):
    return WSW.Budget(os.path.join(str(led.dir), f"{PROTOCOL_ID}.budget-{name}.json"), max_bytes=max_bytes)


def fetch_metadata(budget, opener=None) -> dict:
    """R8's metadata fetch (IEM AL/TN/MS/GA/OK/MO/AR listings and the GHCNh inventory through R6's budgeted fetch)."""
    return R8.fetch_metadata(budget, opener)


def _store_metadata(raw: dict, meta_dir: str) -> dict:
    os.makedirs(meta_dir, exist_ok=True)
    out = {}
    for name, b in raw.items():
        fn = name if name.endswith(".txt") else f"{name}.geojson"
        with open(os.path.join(meta_dir, fn), "xb") as fh:
            fh.write(b)
        out[name] = {"path": os.path.join(meta_dir, fn), "sha256": sha256_bytes(b)}
    return out


def _cmd_select_cal(a, psha, led) -> int:
    key = key_for("select", "cal")
    if not a.r6_pw_stations:
        raise Refused("REFUSED: select --window cal needs --r6-pw-stations (sha256 pinned)")
    r6_path = os.path.realpath(a.r6_pw_stations)
    r6 = R8.read_pinned_stations(r6_path, R8.R6_PW_STATIONS_SHA256, R8.R6_PW_IDS, "R6 PW")
    candidates = cal_candidates(r6)
    WSW.check_lakes()
    path = os.path.join(a.out, "cal", CAL_STATIONS_FILE)
    meta_dir = os.path.join(a.out, "cal", "metadata")
    files = dict({"r6PwStations": Path(r6_path), "lakes.json": Path(WSW.LAKES_JSON)}, **runner_files())
    led.bind_inputs("select", key, files)

    def compute(run):
        if os.path.exists(path):
            raise Refused(f"REFUSED: {CAL_STATIONS_FILE} already exists in --out/cal; it is never overwritten")
        raw = fetch_metadata(_budget(led, "select-cal", SELECT_BUDGET_BYTES))
        meta = _store_metadata(raw, meta_dir)
        inv = R8.parse_ghcnh_inventory(raw["ghcnh-inventory.txt"].decode("latin-1"), years=CAL_INVENTORY_YEARS)
        listings = {net: WSW.parse_network_listing(raw[net], net) for net in WSW.PW_NETWORKS}
        presence = {net: R8.parse_presence(raw[net], net) for net in WSW.PW_NETWORKS}
        sel = select_cal(listings, presence, inv, candidates)
        doc = {"schema": CAL_STATIONS_SCHEMA, "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS, "runNumber": run,
               "status": sel["status"], "stationCount": sel["stationCount"], "selectedAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}",
               "rule": {"candidates": "the frozen 8 (lakes.json) and R6's 8 PW stations; never R7 PW2 or R9 PW4",
                        "presence": ["IEM listing in AL/TN/MS/GA_ASOS", f"archive_begin on or before {CAL_ARCHIVE_BEGIN_MAX}", "online",
                                     "archive_end null", "METAR_RESET_MINUTE", "GHCNH_ID",
                                     "GHCNh count >= 24 x days in each of " + ", ".join(f"{y}-{m:02d}" for y, m in CAL_PRESENCE_MONTHS)],
                        "keep": "every candidate that passes", "minimum": MIN_CAL_STATIONS},
               "metadata": meta, "exclusionSources": {"lakesJsonSha256": WSW.LAKES_JSON_SHA256,
                                                       "r6PwStations": {"path": r6_path, "sha256": R8.R6_PW_STATIONS_SHA256}},
               "counts": sel["counts"], "presenceFailed": sel["presenceFailed"], "stations": sel["stations"]}
        if sel["status"] == "SELECTED":
            doc["config"] = cal_config(doc)
        else:
            doc.update({"why": sel["why"], "passedBelowMinimum": sel["passedBelowMinimum"]})
        WSW._write_once(path, doc)
        return {"stations": Path(path)}, {"status": sel["status"], "stationCount": sel["stationCount"],
                                          "stations": [s["id"] for s in sel["stations"]],
                                          "presenceFailed": {f["id"]: f["why"] for f in sel["presenceFailed"]}, "runNumber": run}
    entry, run = result_step(led, "select", key, {"window": "cal", "r6": r6_path}, files, compute)
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], "result": entry["result"]}, indent=1))
    return 0


def _cmd_select_pw(a, psha, led) -> int:
    key = key_for("select", "pw")
    cal_doc, _ = guard_cal_stations(led, a.out)
    guard_confirmed(led, "select", "select:cal", "cal")
    if not (a.w_now_3_stations and a.r6_pw_stations and a.r7_pw2_stations and a.r8_pw3_stations and a.r9_pw4_stations):
        raise Refused("REFUSED: select --window pw needs --w-now-3-stations, --r6-pw-stations, --r7-pw2-stations, --r8-pw3-stations "
                      "and --r9-pw4-stations (all sha256 pinned)")
    csv_path, r6_path, r7_path, r8_path, r9_path = (os.path.realpath(x) for x in (
        a.w_now_3_stations, a.r6_pw_stations, a.r7_pw2_stations, a.r8_pw3_stations, a.r9_pw4_stations))
    w_now_3 = WSW.read_w_now_3(csv_path)
    cal_extra = [{"id": s["id"], "lat": float(s["lat"]), "lon": float(s["lon"]), "why": "R10 CAL"} for s in cal_doc["stations"]]
    extra = R8.read_pinned_stations(r6_path, R8.R6_PW_STATIONS_SHA256, R8.R6_PW_IDS, "R6 PW") + \
        R8.read_pinned_stations(r7_path, R8.R7_PW2_STATIONS_SHA256, R8.R7_PW2_IDS, "R7 PW2") + \
        R8.read_pinned_stations(r8_path, R9.R8_PW3_STATIONS_SHA256, R9.R8_PW3_IDS, "R8 PW3") + \
        R8.read_pinned_stations(r9_path, R9_PW4_STATIONS_SHA256, R9_PW4_IDS, "R9 PW4") + cal_extra
    WSW.check_points()
    cal_path = os.path.join(a.out, "cal", CAL_STATIONS_FILE)
    stations_path = os.path.join(a.out, "pw", STATIONS_FILE)
    meta_dir = os.path.join(a.out, "pw", "metadata")
    files = dict({"calStations": Path(cal_path), "r6PwStations": Path(r6_path), "r7Pw2Stations": Path(r7_path),
                  "r8Pw3Stations": Path(r8_path), "r9Pw4Stations": Path(r9_path), "wNow3Stations": Path(csv_path),
                  "points.json": Path(WSW.POINTS_JSON), "lakes.json": Path(WSW.LAKES_JSON)}, **runner_files())
    led.bind_inputs("select", key, files)

    def compute(run):
        if os.path.exists(stations_path):
            raise Refused(f"REFUSED: {STATIONS_FILE} already exists in --out/pw; it is never overwritten")
        raw = fetch_metadata(_budget(led, "select-pw", SELECT_BUDGET_BYTES))
        meta = _store_metadata(raw, meta_dir)
        inv = R8.parse_ghcnh_inventory(raw["ghcnh-inventory.txt"].decode("latin-1"))
        lag_ok, lag_share = R8.inventory_lag_ok(inv)
        if not lag_ok:
            raise Refused(f"REFUSED: the GHCNh inventory covers 2026-02 for only {lag_share:.1%} of US stations (< {R8.LAG_SHARE:.0%})")
        listings = {net: WSW.parse_network_listing(raw[net], net) for net in WSW.PW_NETWORKS + WSW.COORD_NETWORKS}
        presence = {net: R8.parse_presence(raw[net], net) for net in WSW.PW_NETWORKS}
        sel = select_pw5(listings, presence, inv, w_now_3, extra)
        doc = {"schema": STATIONS_SCHEMA, "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS, "runNumber": run,
               "status": sel["status"], "stationCount": sel["stationCount"], "selectedAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}",
               "rule": {"candidates": list(WSW.PW_NETWORKS), "archiveBeginOnOrBefore": WSW.PW_ARCHIVE_BEGIN_MAX, "bufferKm": WSW.PW_BUFFER_KM,
                        "salt": PW_SALT, "count": sel["countUsed"], "maximum": WSW.PW_COUNT, "minimum": MIN_PW_STATIONS,
                        "maxPerState": WSW.PW_MAX_PER_STATE, "carrierBoxDeg": WSW.PW_BOX_DEG,
                        "presence": ["online", "archive_end null", "METAR_RESET_MINUTE", "GHCNH_ID",
                                     "GHCNh count >= 24 x days in each of " + ", ".join(f"{y}-{m:02d}" for y, m in R8.PRESENCE_MONTHS)],
                        "excluded": ["frozen 8", "W-NOW-3", "points.json", "iem-wind", "R6 PW", "R7 PW2", "R8 PW3", "R9 PW4", "R10 CAL",
                                     "25 km buffer around all of them"]},
               "metadata": meta, "inventoryFeb2026Share": lag_share,
               "exclusionSources": {"lakesJsonSha256": WSW.LAKES_JSON_SHA256, "pointsJsonSha256": WSW.POINTS_JSON_SHA256,
                                    "wNow3Stations": {"path": csv_path, "sha256": WSW.W_NOW_3_STATIONS_SHA256},
                                    "r6PwStations": {"path": r6_path, "sha256": R8.R6_PW_STATIONS_SHA256},
                                    "r7Pw2Stations": {"path": r7_path, "sha256": R8.R7_PW2_STATIONS_SHA256},
                                    "r8Pw3Stations": {"path": r8_path, "sha256": R9.R8_PW3_STATIONS_SHA256},
                                    "r9Pw4Stations": {"path": r9_path, "sha256": R9_PW4_STATIONS_SHA256},
                                    "calStations": {"path": cal_path, "sha256": sha256_file(cal_path), "ids": [s["id"] for s in cal_extra]}},
               "counts": dict(sel["counts"], presenceFailed=len(sel["presenceFailed"])), "presenceFailed": sel["presenceFailed"],
               "perState": sel["perState"], "dropped": sel["dropped"], "eligibleRanking": sel["eligibleRanking"], "stations": sel["stations"],
               "transferCaveat": "PW5 stations are not the CAL stations (HRRR fitted at the CAL stations in 2024-25, scored at fresh "
                                 "AL/TN/MS/GA stations in 2025-26)."}
        if sel["status"] == "SELECTED":
            doc["config"] = pw5_config(doc)
        else:
            doc["why"] = sel["why"]
        WSW._write_once(stations_path, doc)
        return {"stations": Path(stations_path)}, {"status": sel["status"], "stationCount": sel["stationCount"],
                                                  "stations": [s["id"] for s in sel["stations"]], "perState": sel["perState"],
                                                  "counts": doc["counts"], "runNumber": run}
    entry, run = result_step(led, "select", key, {"window": "pw", "cal": cal_path, "r6": r6_path, "r7": r7_path, "r8": r8_path,
                                                  "r9": r9_path, "wNow3": csv_path}, files, compute)
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], "result": entry["result"]}, indent=1))
    return 0


def _cmd_fetch(a, psha, led) -> int:
    if not a.month:
        raise Refused("REFUSED: fetch needs --month (a fixed key, or 'smoke' for the scored window)")
    key = key_for("fetch", a.window, a.month)
    guard_busy_minute()
    guard_select(led)
    smoke = a.month == "smoke"
    projection = None
    if a.window == "pw":
        cfg = guard_pw_stations(led, a.out)[1]
        guard_fitted(guard_fit_sha(led, a.out, a.fit_sha)[0])
        guard_results_confirmed(led)
        if smoke and os.path.exists(os.path.join(a.out, "pw", SMOKE_FILE)):
            raise Refused(f"REFUSED: {SMOKE_FILE} already exists; the smoke result is never overwritten")
        if not smoke:
            guard_smoke(led, a.out)
    else:
        cfg = guard_cal_stations(led, a.out)[1]
        projection = cal_projection(led, a.out)
        if projection["projectedWindowBytes"] > PROJECTED_STOP_BYTES:
            raise Refused(f"REFUSED: CAL is projected at {projection['projectedWindowBytes']} bytes ({projection['basis']}), above "
                          f"{PROJECTED_STOP_BYTES}; stop and report")
    if began(led, "rows", "rows:pw") if a.window == "pw" else began(led, "fit", "fit:cal"):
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
        # R8/R9's rule, smoke included: FETCH_RETRIES re-runs (stored pairs kept and skipped), then the key completes with its failures
        # in a write-once file and the completeness rule decides at fit/rows; smoke also needs >= 30 of 40 pairs stored.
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
    cal_doc, cfg = guard_cal_stations(led, a.out)
    done = {e["key"] for e in led.entries() if e["step"] == "fetch" and e["status"] == PRL.COMPLETED}
    todo = [m for m in FETCH_MONTHS["cal"] if f"fetch:cal:{m}" not in done]
    if todo:
        raise Refused(f"REFUSED: CAL months not completed: {', '.join(todo)}; fetch them before fit")
    fit_path = os.path.join(a.out, FIT_FILE)
    src = store_root(a.out, "cal")
    gap, _ = cal_check(a.out, cfg)                  # before bind/begin: a gap refuses WITHOUT beginning fit:cal
    if gap:
        raise Refused(f"REFUSED: CAL gap: {gap}" + CAL_GAP_TAIL)
    files = {"hrrr": Path(src, "hrrr"), "metar": Path(src, "metar"), "calStations": Path(a.out, "cal", CAL_STATIONS_FILE)}
    led.bind_inputs("fit", "fit:cal", files)

    def compute(run):
        if os.path.exists(fit_path):
            raise Refused("REFUSED: a fit file already exists in --out")
        rows, acc = build_rows("cal", src, cfg)
        for r in rows:
            r["obsEvent"] = r.get("obsSpeed") is not None and r["obsSpeed"] >= T15
        fit = R9.fit_from_rows(rows, acc)
        fit.update({"schema": "sector-wind-wsw-r10-fit-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS,
                    "window": "CAL: HRRR hourly inits, night valid hours 01..08 UTC on valid dates 2024-10-07..2025-03-31, the counted "
                              "CAL stations " + ", ".join(sorted(cfg["stations"])),
                    "calStations": sorted(cfg["stations"]), "accounting": {k: v for k, v in acc.items() if not k.endswith("Keys")},
                    "runNumber": run, "frozenAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}"})
        WSW._write_once(fit_path, fit)
        summ = {m: {k: fit[m].get(k) for k in ("status", "reason", "pStar", "thresholdRule", "calCsi", "fitRows", "fitEventRows", "coef",
                                               "iterations")} for m in ("H-S", "H-W")}
        return {"fit": Path(fit_path)}, dict(summ, runNumber=run)
    entry, run = result_step(led, "fit", "fit:cal", {"source": "fetched", "storePath": src}, files, compute)
    print(f"fit sha256 {entry['outputs']['fit']} (run {run}, counted {entry['counted']}). Post it on Sector_Ops #51 before any PW fetch.")
    return 0


def _cmd_rows(a, psha, led) -> int:
    cfg = guard_pw_stations(led, a.out)[1]
    fit, fsha = guard_fit_sha(led, a.out, a.fit_sha)
    guard_fitted(fit)
    guard_results_confirmed(led)
    guard_smoke(led, a.out)
    guard_pw_fetched(led)
    key = key_for("rows", "pw")
    root = store_root(a.out, "pw")
    rows_path, acc_path = os.path.join(a.out, "pw", "rows.jsonl"), os.path.join(a.out, "pw", "accounting.json")
    files = input_files(root, a.out)
    led.bind_inputs("rows", key, files)

    def compute(run):
        if os.path.exists(rows_path) or os.path.exists(acc_path):
            raise Refused("REFUSED: rows are already recorded in --out; they are never overwritten")
        rows, acc = build_rows("pw", root, cfg)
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
    ihash = led.check_inputs("rows", rkey, input_files(store_root(a.out, "pw"), a.out))
    rows_path, acc_path = os.path.join(a.out, "pw", "rows.jsonl"), os.path.join(a.out, "pw", "accounting.json")
    for path, name in ((rows_path, "rows"), (acc_path, "accounting")):
        if not os.path.exists(path) or sha256_file(path) != rows_entry["outputs"][name]:
            raise Refused(f"REFUSED: {os.path.basename(path)} differs from the counted rows entry")
    res_path = os.path.join(a.out, "pw", RESULT_FILE)
    inputs = {"fit": fsha, "rows": rows_entry["outputs"]["rows"], "accounting": rows_entry["outputs"]["accounting"]}

    def compute(run):
        if os.path.exists(res_path):
            raise Refused("REFUSED: a result is already recorded in --out")
        rows = [json.loads(l) for l in open(rows_path) if l.strip()]
        res = score(rows, fit, json.load(open(acc_path)))
        res.update({"schema": "sector-wind-wsw-r10-result-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "fitSha256": fsha,
                    "rowsSha256": inputs["rows"], "accountingSha256": inputs["accounting"], "inputHashes": ihash, "ledgerAnchor": led.anchor(),
                    "code": code_identity(), "runNumber": run, "window": "pw", "scoredAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}",
                    "h2": "R10 has no H2 step; H2 stays sealed until 2027-01-01",
                    "admission": "none: evidence only; any score or evidence change goes through refresh_wind_score.py (HELD) and Michael"})
        WSW._write_once(res_path, res)
        return {"result": Path(res_path)}, {"outcome": res["outcome"], "dim1Gate": res.get("dim1Gate"), "runNumber": run}
    entry, run = result_step(led, "score", key, {"fitSha256": fsha, "window": "pw"}, inputs, compute)
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], "result": entry["result"]}, indent=1))
    return 0


def plan(window: str) -> dict:
    p = dict(R9.plan(_r9w(window)))
    p["window"] = window
    p.pop("plannedRows", None)
    p["plannedRows"] = "pairs x the stations of the counted select:" + window
    return p


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    ap.add_argument("cmd", choices=("verify", "anchor", "plan", "cal-check", "select", "fit", "fetch", "rows", "score", "confirm-result",
                                    "audit"))
    ap.add_argument("--window", choices=WINDOWS)
    ap.add_argument("--step", choices=("select", "fit", "rows", "score"))
    ap.add_argument("--out", help=f"output folder <research root>/{OUT_NAME}")
    ap.add_argument("--fit-sha", help="pw: the counted fit's sha256")
    ap.add_argument("--month", help="fetch: YYYY-MM (valid month) of the window, or 'smoke' (pw only)")
    ap.add_argument("--min-free-gb", type=float, default=WSW.DEFAULT_MIN_FREE_GB)
    ap.add_argument("--r6-pw-stations", help="select: R6's counted pw/pw-stations.json (sha256 pinned)")
    ap.add_argument("--r7-pw2-stations", help="select pw: R7's counted pw/pw2-stations.json (sha256 pinned)")
    ap.add_argument("--r8-pw3-stations", help="select pw: R8's counted pw/pw3-stations.json (sha256 pinned)")
    ap.add_argument("--r9-pw4-stations", help="select pw: R9's counted pw/pw4-stations.json (sha256 pinned)")
    ap.add_argument("--w-now-3-stations", help="select pw: the W-NOW-3 out/stations.csv (sha256 pinned)")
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
        if a.cmd == "cal-check":                    # diagnostic, no ledger: CAL completeness before fit
            if not a.out:
                raise Refused("REFUSED: cal-check needs --out")
            out = guard_r10_out(os.path.realpath(a.out))
            gap, summ = cal_check(out, cal_config(read_cal_stations(os.path.join(out, "cal", CAL_STATIONS_FILE))))
            print(json.dumps(summ, indent=1))
            print(f"CAL GAP: {gap}" + CAL_GAP_TAIL if gap else "OK: CAL has no gap (R8 completeness rule)")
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
        a.out = guard_r10_out(WSW.guard_out(a.out, led))
        guard_clock(led)
        if a.cmd == "fit":
            return _cmd_fit(a, psha, led)
        if not a.window:
            raise Refused(f"REFUSED: {a.cmd} needs --window")
        if a.cmd == "select":
            return _cmd_select_cal(a, psha, led) if a.window == "cal" else _cmd_select_pw(a, psha, led)
        if a.cmd == "fetch":
            return _cmd_fetch(a, psha, led)
        if a.window == "cal":
            raise Refused("REFUSED: CAL is used only by fit")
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
