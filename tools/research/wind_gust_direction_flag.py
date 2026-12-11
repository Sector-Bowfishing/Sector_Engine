#!/usr/bin/env python3
"""Wind gust, direction and confidence-flag methods: read-only fetcher and scorer for protocol WSW-2026-12-11-R7.

The protocol (docs/brains/wind-strong-wind/WSW-2026-12-11-R7.protocol.json) was pre-registered and hashed before any data was
fetched; its sha256 is pinned below and the runner refuses any other file. Three parts, each scored once on the never-read PW2
window (NBM v4.2 inits 2025-01-02..2025-05-26 at 8 fresh stations):
  Part G  gust >= 20 kt: G0 deterministic NBM GUST vs G-QM (quantile mapping fitted on CAL+H1 at the 8 frozen stations)
  Part D  direction within 22.5 deg: D0 NBM WDIR vs D-BC (one fleet-wide circular bias fitted on CAL+H1)
  Part F  the frozen pW15 confidence-lowering flag (pW15 >= 0.15 while NBM < 15 mph, local-standard night); no fitted parameter.
          F never changes the wind value, so it cannot raise rubric dimension 1 by construction.
It reads public NOAA NBM grib2 and IEM ASOS/AWOS observations and writes local files only. It never writes Firebase or a bucket,
never changes a score, an evidence file, a binding or a schedule, and admits nothing: every output is labelled
INTERNAL_EXPERIMENTAL / NOT_FOR_CUSTOMERS. R7 has no H2 step: there is no h2 window or key.

R6's runner (tools/research/wind_strong_wind.py, sha256 bound in R6's ledger) is reused by import and never modified: the PW
station rule, budget and host checks, quantile mapping, contingency tables, truth-gap rule and observation-day rule are R6's code.

    verify                              protocol sha256 == the pinned registration
    anchor                              open the ledger and write the 'Run anchor:' text to post on #51 (before any step)
    plan    --window cal_h1|pw          (init, lead) pairs, rows and the message estimate; no network
    select  --window pw --out O         key select:pw (result step): the 8 PW2 stations from R6's stored IEM metadata only
            --r6-pw-stations F --w-now-3-stations CSV [--r6-metadata D]
    fetch   --window W --month M|smoke  key fetch:<W>:<M>; resumable inside a key; --min-free-gb (default 80); pw needs --fit-sha
    fit     --out O                     key fit:cal_h1 (result step): G-QM and D-BC on CAL+H1; needs the counted select:pw
    rows    --window pw --fit-sha S     key rows:pw (result step); inputs bound in the ledger first
    score   --window pw --fit-sha S     key score:pw (result step); inputs re-checked
    confirm-result --step S --window W  retry confirming a posted 'Run result:' comment
    audit                               the ledger summary, checked against #51

Scoring and fitting are standard library. fetch/rows import the Wind runtime (numpy,
eccodes) lazily: the same decoder, row-scan fix, self-check and pW15 code as the corpus and the shadow.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import random
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import protocol_run_ledger as PRL  # noqa: E402
import wind_strong_wind as WSW  # noqa: E402  (R6 runner, reused by import; never modified)

Refused, BudgetExceeded = WSW.Refused, WSW.BudgetExceeded
sha256_bytes, sha256_file = WSW.sha256_bytes, WSW.sha256_file

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = WSW.REPO
PROTOCOL = os.path.join(REPO, "docs", "brains", "wind-strong-wind", "WSW-2026-12-11-R7.protocol.json")
REGISTERED_SHA256 = "55ba9f07d5888040ec2cf94314d833a0881f002d50a1e769658ff9fdbee6ff8e"
PROTOCOL_ID = "WSW-2026-12-11-R7"
RESULT_STEPS = frozenset({"select", "fit", "rows", "score"})
WINDOWS = ("cal_h1", "pw")                       # no H2 step in R7
FETCH_MONTHS = {"cal_h1": ("2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10"),
                "pw": ("smoke", "2025-01", "2025-02", "2025-03", "2025-04", "2025-05")}
SMOKE_PAIRS = 5                                   # one cycle: 2025-01-02 00Z, leads 1, 3, 6, 12, 18
WAIT_SECONDS, WAIT_LIMIT_SECONDS = 30, 6 * 3600
WIND_RUNTIME = WSW.WIND_RUNTIME
LABELS = ["INTERNAL_EXPERIMENTAL", "NOT_FOR_CUSTOMERS"]
UTC = dt.timezone.utc
WINDOW_LABEL = "NBM v4.2 winter-spring at PW2 stations (version, season and site-transfer caveats)"

KT, MPH = 0.514444, 0.44704
T20KT = 20 * KT                                   # 10.2889 m/s, rubric dimension 3 gust event
T15 = 15 * MPH                                    # 6.7056 m/s
DIR_MIN_SPEED = 2.6                               # scoreboard: both speeds >= 2.6 m/s
WITHIN_DEG = 22.5
P_STAR = 0.15                                     # frozen pW15 rule (pw15.P_STAR), never tuned
LEADS, SYNOPTIC = WSW.LEADS, WSW.SYNOPTIC
H2_START = WSW.H2_START
MIN_FIT_ROWS = WSW.MIN_FIT_ROWS                   # 5000, G-QM and D-BC
MIN_G_EVENTS = 25                                 # per lead
MIN_D_ROWS = 1000
MIN_F_MISSED = 15
F_MIN_CAPTURE, F_PRECISION_FACTOR = 0.30, 2.0
MIN_PW15_COVERAGE = 0.80
MIN_QMD_THRESHOLDS = 4                            # Part F: >= 4 carried thresholds bracketing 15 mph
BOOT_N, BOOT_SEED = 2000, 20261211
LOWER_PCT = {"G": 2.5 / 5, "D": 2.5, "F": 2.5}   # G: Bonferroni over 1 method x 5 leads
G_GATE_POD, G_GATE_FAR = 0.6, 0.6
BUSY_FROM_MINUTE = 36                             # a fetch may not START :36-:59 UTC (Pulse busy minutes :40-:59)
SMOKE_STOP_BYTES = 55_000_000_000
FIT_FILE = "wsw-r7-fit.json"
STATIONS_FILE = "pw2-stations.json"
STATIONS_SCHEMA = "sector-wind-wsw-r7-pw2-stations-v1"
SMOKE_FILE = "qmd-smoke.json"
PW2_SALT = "WSW-2026-12-11-R7|"
R6_PW_STATIONS_SHA256 = "e313964e97962623c4daaa04dfd274fa8359e867e60b58b4e90952986fdb509f"
R6_PW_IDS = ("HDL", "IIY", "HSA", "M08", "CWV", "4A7", "SEM", "SXS")
R6_LISTING_SHA256 = {
    "AL_ASOS": "dc12df52fe077368453bf518aa4c3300d5efeb6827529012def5ce565ec30ea8",
    "AR_ASOS": "106f3cbe87fbae29a385912e711f5adb9de8a7ad269f9cea0d3d74c120b1cd9f",
    "GA_ASOS": "61256f07a81014120281daa67a65f5827bc64d01d11d0b88c62a97b2c9a4e277",
    "MO_ASOS": "a27072a3cb1c546ae7c6f7f398289943220e16373489179483f66a2713a6b54c",
    "MS_ASOS": "2a1550d06d09fa428f0cc0d6de3f580ac47ddd6b73635fbb74cf3f8da6fd79f6",
    "OK_ASOS": "41d1dcb4cc0abb0725b829835eb1f44fe882f26ebd1bb27888434b3ca6f8a6f2",
    "TN_ASOS": "02d00a5f5455f36be5271e0ebd0723fa63f3d842e5702dedce804c2a4d42f7de",
}


def _utcnow() -> dt.datetime:
    """The system clock (ledger ordering and the busy-minute start check)."""
    return dt.datetime.now(UTC)


# ----------------------------------------------------------------------------------------------------------------- protocol
def load_protocol(path: str = PROTOCOL) -> tuple[dict, str]:
    """The registered protocol only: its bytes must hash to the pinned sha256 (and agree with the committed sidecar)."""
    raw = open(path, "rb").read()
    got = sha256_bytes(raw)
    if got != REGISTERED_SHA256:
        raise Refused(f"REFUSED: protocol sha256 {got} is not the registered {REGISTERED_SHA256}")
    side = path + ".sha256"
    if os.path.exists(side) and open(side).read().split()[0].strip() != got:
        raise Refused("REFUSED: protocol sidecar disagrees with the registered sha256")
    return json.loads(raw), got


# ------------------------------------------------------------------------------------------------------------------ windows
def all_pairs(window: str) -> list[tuple[dt.datetime, int]]:
    """Every synoptic (init, lead) pair of the window, all valid hours. CAL+H1 never plans a valid time in H2."""
    if window not in WINDOWS:
        raise Refused(f"REFUSED: window {window!r} is not part of R7 (cal_h1, pw only; R7 has no H2 step)")
    start, end = WSW.WINDOWS[window]
    out, t = [], start
    while t <= end:
        if t.hour in SYNOPTIC:
            for lead in LEADS:
                vt = t + dt.timedelta(hours=lead)
                if not (window == "cal_h1" and vt >= H2_START):
                    out.append((t, lead))
        t += dt.timedelta(hours=1)
    return out


def month_pairs(window: str, month: str | None) -> list[tuple[dt.datetime, int]]:
    pairs = all_pairs(window)
    if month is None:
        return pairs
    if month == "smoke":
        if window != "pw":
            raise Refused("REFUSED: smoke is the past-window qmd check (--window pw)")
        return pairs[:SMOKE_PAIRS]
    sel = [p for p in pairs if f"{p[0]:%Y-%m}" == month]
    if not sel:
        raise Refused(f"REFUSED: month {month} has no init in the {window} window")
    return sel


def ledger_keys() -> dict:
    return {"select": ["select:pw"], "fit": ["fit:cal_h1"],
            "fetch": [f"fetch:{w}:{m}" for w in WINDOWS for m in FETCH_MONTHS[w]],
            "rows": ["rows:pw"], "score": ["score:pw"]}


def key_for(step: str, window: str, month: str | None = None) -> str:
    key = f"{step}:{window}" + (f":{month}" if step == "fetch" else "")
    if key not in ledger_keys().get(step, []):
        raise Refused(f"REFUSED: {step} key {key} is not one of the protocol's fixed keys")
    return key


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


def began(led, step: str, key: str) -> bool:
    return any(e["step"] == step and e["key"] == key and e["status"] == PRL.STARTED for e in led.entries())


def code_identity() -> dict:
    import subprocess
    out = {"runnerSha256": sha256_file(os.path.abspath(__file__)), "r6RunnerSha256": sha256_file(os.path.abspath(WSW.__file__)),
           "ledgerModuleSha256": sha256_file(PRL.__file__), "windRuntime": PRL.sha256_tree(os.path.join(WIND_RUNTIME, "sector_wind"))}
    try:
        out["gitCommit"] = subprocess.run(["git", "-C", REPO, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        out["gitDirty"] = bool(subprocess.run(["git", "-C", REPO, "status", "--porcelain", "--", "tools/research", "brains/wind/runtime",
                                               "docs/brains/wind-strong-wind"], capture_output=True, text=True, check=True).stdout.strip())
    except Exception:
        out["gitCommit"], out["gitDirty"] = "UNKNOWN (not a git checkout)", None
    return out


def input_files(store_root: str, out: str) -> dict:
    """What rows:pw reads (score re-checks them)."""
    from pathlib import Path
    return {"nbm": Path(store_root, "nbm"), "metar": Path(store_root, "metar"), "grids": Path(store_root, "grids"),
            "stations": Path(out, "pw", STATIONS_FILE), "qmdSmoke": Path(out, "pw", SMOKE_FILE), "lakes.json": Path(WSW.LAKES_JSON),
            "runner": Path(os.path.abspath(__file__)), "r6Runner": Path(os.path.abspath(WSW.__file__)), "ledgerModule": Path(PRL.__file__),
            "windRuntime": Path(WIND_RUNTIME, "sector_wind")}


# ------------------------------------------------------------------------------------------------------------- #51 records
_sleep = time.sleep


def pending_path(led, key: str, kind: str) -> str:
    d = os.path.join(str(led.dir), f"{PROTOCOL_ID}.pending")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{key.replace(':', '_')}.{kind}.md")


def publish(led, key: str, kind: str, text: str) -> str:
    """Write the comment text for the Mac mini session to post on Sector_Ops #51, exactly once."""
    p = pending_path(led, key, kind)
    if os.path.exists(p) and open(p).read() != text:
        raise Refused(f"REFUSED: a different pending {kind} text for {key} already exists ({p})")
    with open(p, "w") as fh:
        fh.write(text)
    print(f"POST ONCE on {PRL.ANCHOR_REPO}#{PRL.ANCHOR_ISSUE} (research record; never edit or repost): {p}", flush=True)
    print(f"  gh api repos/{PRL.ANCHOR_REPO}/issues/{PRL.ANCHOR_ISSUE}/comments -F body=@'{p}'", flush=True)
    return p


def await_listed(confirm, limit: float = WAIT_LIMIT_SECONDS) -> dict:
    """Retry confirm() while #51 does not list the comment yet ('wait and retry; never repost')."""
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
    """R6 sequence: begin -> 'Run start:' posted and confirmed -> compute -> complete -> 'Run result:' posted and confirmed."""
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


# ------------------------------------------------------------------------------------------------------------ PW2 stations
def read_r6_pw_stations(path: str) -> tuple[list[dict], dict]:
    """R6's counted pw-stations.json: ids and coordinates only (sha256 pinned). Returns (excluded entries, R6 listing sha256)."""
    got = sha256_file(path)
    if got != R6_PW_STATIONS_SHA256:
        raise Refused(f"REFUSED: R6 pw-stations.json sha256 {got} is not the registered {R6_PW_STATIONS_SHA256}")
    doc = json.load(open(path))
    sts = doc.get("stations") or []
    if tuple(sorted(s["id"] for s in sts)) != tuple(sorted(R6_PW_IDS)):
        raise Refused(f"REFUSED: R6 pw-stations.json does not hold the registered R6 PW stations {R6_PW_IDS}")
    ex = [{"id": s["id"], "lat": float(s["lat"]), "lon": float(s["lon"]), "why": "R6 PW"} for s in sts]
    return ex, {net: v.get("sha256") for net, v in (doc.get("listings") or {}).items()}


def load_listings(metadata_dir: str, r6_listing_sha: dict) -> tuple[dict, dict]:
    """R6's stored IEM network listings (metadata only), each refused unless its sha256 is the registered one (and R6's record)."""
    listings, paths = {}, {}
    for net, want in R6_LISTING_SHA256.items():
        p = os.path.join(metadata_dir, f"{net}.geojson")
        if not os.path.exists(p):
            raise Refused(f"REFUSED: stored listing {p} missing; select makes no network request")
        raw = open(p, "rb").read()
        if sha256_bytes(raw) != want or r6_listing_sha.get(net) != want:
            raise Refused(f"REFUSED: stored listing {net} sha256 differs from the registered {want}")
        listings[net] = WSW.parse_network_listing(raw, net)
        paths[net] = p
    return listings, paths


def select_pw2(listings: dict, w_now_3: list[dict], r6_pw: list[dict]) -> dict:
    """R6's pwStations rule (R6 code) with R7's salt; R6's PW stations are added to the exclusion set (id and 25 km buffer)."""
    excluded = WSW.exclusions(listings, w_now_3) + list(r6_pw)
    saved = WSW.PW_SALT
    try:
        WSW.PW_SALT = PW2_SALT
        sel = WSW.select_pw_stations(listings, excluded)
    finally:
        WSW.PW_SALT = saved
    for st in sel["stations"]:
        if st["rankKey"] != sha256_bytes((PW2_SALT + st["id"]).encode()) or st["id"] in R6_PW_IDS:
            raise Refused(f"REFUSED: station {st['id']} was not ranked with the R7 salt; selection not made")
    return sel


def pw2_config(doc: dict) -> dict:
    cfg = WSW.pw_config(doc)
    cfg["version"] = f"{PROTOCOL_ID} PW2 stations"
    for lake in cfg["lakes"].values():
        lake["role"] = "R7 PW2 carrier for point extraction"
    return cfg


def guard_select(led) -> dict:
    try:
        return led.require("select", "select:pw")
    except PRL.LedgerRefusal as e:
        raise Refused(f"REFUSED: no counted PW2 station selection in the run ledger ({e}); run `select` first")


def guard_pw_stations(led, out: str) -> tuple[dict, dict]:
    recorded = guard_select(led)["outputs"]["stations"]
    path = os.path.join(out, "pw", STATIONS_FILE)
    if not os.path.exists(path):
        raise Refused(f"REFUSED: {STATIONS_FILE} missing in --out/pw; the counted selection is {recorded}")
    if sha256_file(path) != recorded:
        raise Refused(f"REFUSED: {STATIONS_FILE} in --out differs from the counted selection ({recorded})")
    doc = json.load(open(path))
    if doc.get("protocolSha256") != REGISTERED_SHA256 or doc.get("schema") != STATIONS_SCHEMA:
        raise Refused("REFUSED: the PW2 station document was made under a different protocol")
    return doc, pw2_config(doc)


OUT_NAME = "wsw-2026-12-11-r7"


def guard_r7_out(out: str) -> str:
    """The protocol's `writes`: R7 writes only under <root>/wsw-2026-12-11-r7, never into R6's (or any other) run folder
    (review of #285: both runners share the store layout, so a mistaken --out could overwrite R6's bound stores)."""
    if os.path.basename(os.path.realpath(out)) != OUT_NAME:
        raise Refused(f"REFUSED: --out must be the research folder's {OUT_NAME} (got {out})")
    return out


def guard_projection(smoke: dict) -> None:
    """The smoke step's projected PW download must stay under the stop mark before any monthly pw fetch (R7 request step 7)."""
    proj = smoke.get("projectedWindowBytes")
    if proj is None or proj > SMOKE_STOP_BYTES:
        raise Refused(f"REFUSED: the smoke projection {proj} bytes is missing or above {SMOKE_STOP_BYTES}; stop and report")


def guard_smoke(led, out: str) -> dict:
    """The monthly pw fetches, rows and score need the completed fetch:pw:smoke and its unchanged qmd-smoke.json."""
    done = [e for e in led.entries() if e["step"] == "fetch" and e["key"] == "fetch:pw:smoke" and e["status"] == PRL.COMPLETED]
    if not done:
        raise Refused("REFUSED: fetch:pw:smoke has not completed; run the smoke step first")
    path = os.path.join(out, "pw", SMOKE_FILE)
    if not os.path.exists(path) or sha256_file(path) != done[0]["outputs"].get("qmdSmoke"):
        raise Refused(f"REFUSED: {SMOKE_FILE} in --out differs from the completed smoke step")
    return json.load(open(path))


def guard_fit_sha(led, out: str, given: str | None) -> tuple[dict, str]:
    try:
        recorded = led.require("fit", "fit:cal_h1")["outputs"]["fit"]
    except PRL.LedgerRefusal as e:
        raise Refused(f"REFUSED: no counted fit in the run ledger ({e})")
    if not given:
        raise Refused("REFUSED: --fit-sha is required (the counted fit's sha256, also posted on Sector_Ops #51)")
    if given.strip().lower() != recorded:
        raise Refused(f"REFUSED: --fit-sha {given} is not the counted fit in the run ledger ({recorded})")
    fit, fsha = WSW.load_fit(os.path.join(out, FIT_FILE), REGISTERED_SHA256)
    if fsha != recorded:
        raise Refused(f"REFUSED: the fit file in --out ({fsha}) is not the counted fit ({recorded})")
    return fit, fsha


# ------------------------------------------------------------------------------------------------------------ circular math
def wrap180(d: float) -> float:
    """Signed angle in [-180, 180)."""
    return (d + 180.0) % 360.0 - 180.0


def circ_err(fc: float, ob: float) -> float:
    """|smallest angle| between two FROM directions (sector_wind.sample.circular_error)."""
    return abs(wrap180(fc - ob))


def circular_mean_bias(pairs) -> tuple[float, float]:
    """pairs (forecast dir, observed dir) -> (circular mean of wrap(fc - ob) in degrees, mean resultant length)."""
    s = c = 0.0
    n = 0
    for f, o in pairs:
        r = math.radians(wrap180(f - o))
        s += math.sin(r)
        c += math.cos(r)
        n += 1
    if not n:
        raise Refused("REFUSED: no direction pairs")
    return math.degrees(math.atan2(s / n, c / n)), math.hypot(s / n, c / n)


def apply_dbc(fc_dir: float, bias: float) -> float:
    return (fc_dir - bias) % 360.0


# ------------------------------------------------------------------------------------------------------------------ truth
def gust_event(r: dict) -> bool:
    """Scoreboard rule: a report with a gust group and gust >= 20 kt. No gust group = no gust event."""
    return r.get("obsGust") is not None and r["obsGust"] >= T20KT


def gust_truth(r: dict):
    """Observed gust value for the G-QM fit: the gust group, else sknt."""
    return r["obsGust"] if r.get("obsGust") is not None else r.get("obsSpeed")


# -------------------------------------------------------------------------------------------------------------------- fit
def fit_from_rows(rows: list[dict], acc: dict) -> dict:
    """CAL+H1 rows -> G-QM (R6 M-B code) and D-BC; refused on any cycle or truth gap or any row outside CAL+H1."""
    gaps = acc["missingCycles"] + acc["incompleteCycles"]
    if gaps:
        raise Refused(f"REFUSED: {gaps} planned CAL+H1 cycles missing or incomplete; nothing is fitted on a gappy CAL+H1")
    why = WSW.truth_gap(acc)
    if why:
        raise Refused(f"REFUSED: CAL+H1 truth gap: {why}; nothing is fitted")
    WSW.guard_fit_rows(rows)
    g = [(r["fcGust"], gust_truth(r)) for r in rows if r.get("obsSpeed") is not None and r.get("fcGust") is not None]
    d = [(r["fcDir"], r["obsDir"]) for r in rows if r.get("obsSpeed") is not None and r.get("fcSpeed") is not None
         and r["obsSpeed"] >= DIR_MIN_SPEED and r["fcSpeed"] >= DIR_MIN_SPEED and r.get("obsDir") is not None and r.get("fcDir") is not None]
    if len(g) < MIN_FIT_ROWS:
        raise Refused(f"REFUSED: {len(g)} CAL+H1 gust pairs < {MIN_FIT_ROWS}; G-QM not fitted")
    if len(d) < MIN_FIT_ROWS:
        raise Refused(f"REFUSED: {len(d)} CAL+H1 direction pairs < {MIN_FIT_ROWS}; D-BC not fitted")
    bias, rlen = circular_mean_bias(d)
    return {"gqm": WSW.fit_qm(g), "dbc": {"biasDeg": round(bias, 4), "meanResultantLength": round(rlen, 4), "n": len(d)}}


# ---------------------------------------------------------------------------------------------------------------- scoring
def _ratio(a, b):
    return a / b if b else None


def _pct(xs, p):
    xs = sorted(xs)
    return round(WSW.quantile(xs, p / 100.0), 4) if xs else None


def part_g_forecasts(r: dict, gqm: dict) -> dict:
    """Yes/no per method and the forecast gust value; a missing value is 'no event forecast'."""
    g = r.get("fcGust")
    q = WSW.apply_qm(gqm, g) if g is not None else None
    return {"G0": g is not None and g >= T20KT, "G-QM": q is not None and q >= T20KT, "_val": {"G0": g, "G-QM": q}}


def d_errors(r: dict, bias: float):
    """None when the row is not a direction row; else (error D0, error D-BC, forecast missing). Eligible: observed speed >= 2.6 with a
    direction, and forecast speed >= 2.6 or missing; a missing forecast speed or direction is a 180 degree error."""
    if r.get("obsSpeed") is None or r["obsSpeed"] < DIR_MIN_SPEED or r.get("obsDir") is None:
        return None
    fs, fd = r.get("fcSpeed"), r.get("fcDir")
    if fs is not None and fs < DIR_MIN_SPEED:
        return None
    if fs is None or fd is None:
        return 180.0, 180.0, True
    return circ_err(fd, r["obsDir"]), circ_err(apply_dbc(fd, bias), r["obsDir"]), False


def f_row(r: dict) -> bool:
    return bool(r.get("localNight")) and r.get("fcSpeed") is not None and r["fcSpeed"] < T15


def f_flag(r: dict) -> bool:
    return r.get("pW15") is not None and r["pW15"] >= P_STAR


def _g_cols():
    return [f"G|{l}|{m}|{k}" for l in LEADS for m in ("G0", "G-QM") for k in ("h", "m", "fa")]


COLS = _g_cols() + ["D|n", "D|w0", "D|wbc", "F|flags", "F|flaghits"]


def contributions(scored: list[dict], fit: dict) -> list[tuple[tuple, list]]:
    """Per scored row: (block key = (station, UTC valid date), count vector over COLS)."""
    ix = {c: i for i, c in enumerate(COLS)}
    bias = fit["dbc"]["biasDeg"]
    out = []
    for r in scored:
        v = [0] * len(COLS)
        fc, ob = part_g_forecasts(r, fit["gqm"]), gust_event(r)
        for m in ("G0", "G-QM"):
            k = "h" if fc[m] and ob else "m" if ob else "fa" if fc[m] else None
            if k:
                v[ix[f"G|{r['lead']}|{m}|{k}"]] += 1
        de = d_errors(r, bias)
        if de is not None:
            v[ix["D|n"]] += 1
            v[ix["D|w0"]] += de[0] <= WITHIN_DEG
            v[ix["D|wbc"]] += de[1] <= WITHIN_DEG
        if f_row(r) and f_flag(r):
            v[ix["F|flags"]] += 1
            v[ix["F|flaghits"]] += r["obsSpeed"] >= T15
        out.append(((r["station"], r["valid"][:10]), v))
    return out


def resample_totals(contribs: list[tuple[tuple, list]], n: int = BOOT_N, seed: int = BOOT_SEED):
    """Block bootstrap: blocks = station x UTC valid date (sorted), n resamples drawn with random.Random(seed). Returns (n rows of
    len(COLS) integer totals, number of blocks). Standard library only (the CI architecture job has no numpy); the draw order is
    the same as before, so the totals are identical."""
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


def bootstrap(scored: list[dict], fit: dict, n: int = BOOT_N, seed: int = BOOT_SEED) -> dict:
    tot, nblocks = resample_totals(contributions(scored, fit), n, seed)
    ix = {c: i for i, c in enumerate(COLS)}

    def csi(row, l, m):
        h, mi, fa = (int(row[ix[f"G|{l}|{m}|{k}"]]) for k in ("h", "m", "fa"))
        return h / (h + mi + fa) if h + mi + fa else 0.0
    g = {str(l): [csi(row, l, "G-QM") - csi(row, l, "G0") for row in tot] for l in LEADS}
    d = [((int(row[ix["D|wbc"]]) - int(row[ix["D|w0"]])) / int(row[ix["D|n"]])) if row[ix["D|n"]] else 0.0 for row in tot]
    f = [(int(row[ix["F|flaghits"]]) / int(row[ix["F|flags"]])) if row[ix["F|flags"]] else 0.0 for row in tot]
    return {"resamples": n, "seed": seed, "blocks": "station x UTC valid date", "nBlocks": nblocks,
            "G": {"lowerPercentile": LOWER_PCT["G"], "csiDifferenceGqmMinusG0": {l: {"lowerBound": _pct(v, LOWER_PCT["G"]), "median": _pct(v, 50)}
                                                                              for l, v in g.items()}},
            "D": {"lowerPercentile": LOWER_PCT["D"], "within22_5DifferenceDbcMinusD0": {"lowerBound": _pct(d, LOWER_PCT["D"]), "median": _pct(d, 50)}},
            "F": {"lowerPercentile": LOWER_PCT["F"], "precision": {"lowerBound": _pct(f, LOWER_PCT["F"]), "median": _pct(f, 50)}}}


def g_metrics(scored: list[dict], gqm: dict) -> dict:
    out = {}
    for m in ("G0", "G-QM"):
        by_lead = {}
        for l in LEADS:
            rs = [r for r in scored if r["lead"] == l]
            fcs = [part_g_forecasts(r, gqm) for r in rs]
            t = WSW.table((fc[m], gust_event(r)) for fc, r in zip(fcs, rs))
            cb = [fc["_val"][m] - r["obsGust"] for fc, r in zip(fcs, rs) if r.get("obsGust") is not None and fc["_val"][m] is not None]
            t.update({"condGustBias": round(sum(cb) / len(cb), 4) if cb else None, "condGustN": len(cb)})
            by_lead[str(l)] = t
        fcs = [part_g_forecasts(r, gqm) for r in scored]
        cb = [fc["_val"][m] - r["obsGust"] for fc, r in zip(fcs, scored) if r.get("obsGust") is not None and fc["_val"][m] is not None]
        pooled_bias = round(sum(cb) / len(cb), 4) if cb else None
        bl = {k: v for k, v in by_lead.items() if v["n"]}
        gate = bool(bl) and all(v["pod"] is not None and v["pod"] >= G_GATE_POD and (v["far"] is None or v["far"] <= G_GATE_FAR) for v in bl.values())
        credit = min(WSW.lin(abs(pooled_bias) if pooled_bias is not None else 9.0, 3.0, 1.0), 1.0 if gate else 0.0)
        out[m] = {"byLead": by_lead, "pooledCondGustBias": pooled_bias, "pooledCondGustN": len(cb), "rubricDim3Gate": gate,
                  "rubricDim3Credit": round(credit, 4)}
    return out


def d_metrics(scored: list[dict], bias: float) -> dict:
    out = {}
    errs = [(r["lead"], d_errors(r, bias)) for r in scored]
    errs = [(l, e) for l, e in errs if e is not None]
    for j, m in enumerate(("D0", "D-BC")):
        def summ(es):
            n = len(es)
            return {"n": n, "within22_5": round(sum(e[j] <= WITHIN_DEG for e in es) / n, 4) if n else None,
                    "circularMae": round(sum(e[j] for e in es) / n, 3) if n else None, "forecastMissing": sum(e[2] for e in es)}
        pooled = summ([e for _, e in errs])
        credit = min(WSW.lin(pooled["within22_5"], 0.65, 0.85), 1.0 if pooled["circularMae"] is not None and pooled["circularMae"] <= 20 else 0.0)
        out[m] = {"byLead": {str(l): summ([e for x, e in errs if x == l]) for l in LEADS}, "pooled": pooled, "rubricDim2Credit": round(credit, 4)}
    return out


def f_metrics(scored: list[dict]) -> dict:
    def summ(rs):
        n = len(rs)
        ev = [r["obsSpeed"] >= T15 for r in rs]
        fl = [f_flag(r) for r in rs]
        flags, events = sum(fl), sum(ev)
        hits = sum(a and b for a, b in zip(fl, ev))
        cov = sum(r.get("pW15") is not None for r in rs)
        return {"rows": n, "missedEvents": events, "flags": flags, "flagHits": hits, "baseRate": _ratio(events, n), "flagRate": _ratio(flags, n),
                "capture": _ratio(hits, events), "precision": _ratio(hits, flags), "pw15Coverage": _ratio(cov, n)}
    rows = [r for r in scored if f_row(r)]
    return {"pooled": summ(rows), "byLead": {str(l): summ([r for r in rows if r["lead"] == l]) for l in LEADS}}


def score(rows: list[dict], fit: dict, acc: dict, smoke: dict, boot_n: int = BOOT_N) -> dict:
    """Scored rows = every built PW row with an observation (R6 accounting rules: unknowns count against)."""
    scored = [r for r in rows if r.get("obsSpeed") is not None]
    acc = dict(acc)
    acc.update({"rowsScored": len(scored), "sustainedGe20ktNoGustGroup": sum(r["obsSpeed"] >= T20KT and r.get("obsGust") is None for r in scored),
                "fB0Missing": sum(bool(r.get("localNight")) and r.get("fcSpeed") is None for r in scored)})
    res = {"labels": LABELS, "windowLabel": WINDOW_LABEL, "accounting": acc,
           "G": {"metrics": g_metrics(scored, fit["gqm"])}, "D": {"metrics": d_metrics(scored, fit["dbc"]["biasDeg"])},
           "F": {"metrics": f_metrics(scored),
                 "effect": "lowers wind confidence only; never changes the wind value, so it cannot raise rubric dimension 1 by construction"}}
    gap = None
    if acc.get("missingCycles", 0) or acc.get("incompleteCycles", 0):
        gap = f"{acc.get('missingCycles', 0)} missing and {acc.get('incompleteCycles', 0)} incomplete planned cycles"
    else:
        gap = WSW.truth_gap(acc)
    ev = {str(l): res["G"]["metrics"]["G0"]["byLead"][str(l)]["obsEvents"] for l in LEADS}
    dn = res["D"]["metrics"]["D0"]["pooled"]["n"]
    fp = res["F"]["metrics"]["pooled"]
    out, why = {}, {}
    if gap:
        out = {"G": "INCOMPLETE", "D": "INCOMPLETE", "F": "INCOMPLETE"}
        why = {"G": gap, "D": gap, "F": gap}
    else:
        if min(ev.values()) < MIN_G_EVENTS:
            out["G"], why["G"] = "INSUFFICIENT_EVENTS", f"observed gust events per lead {ev} (< {MIN_G_EVENTS} at some lead)"
        if dn < MIN_D_ROWS:
            out["D"], why["D"] = "INSUFFICIENT_DATA", f"{dn} eligible direction rows (< {MIN_D_ROWS})"
        if not smoke.get("qmdProbServed"):
            out["F"], why["F"] = "NOT_EVALUABLE", "the smoke step found no qmd WIND exceedance probabilities (with the pw15 thresholds) for NBM v4.2"
        elif (fp["pw15Coverage"] or 0.0) < MIN_PW15_COVERAGE:
            out["F"], why["F"] = "NOT_EVALUABLE", f"pW15 on {fp['pw15Coverage'] or 0.0:.1%} of F rows (< {MIN_PW15_COVERAGE:.0%})"
        elif fp["missedEvents"] < MIN_F_MISSED:
            out["F"], why["F"] = "INSUFFICIENT_EVENTS", f"{fp['missedEvents']} missed events (< {MIN_F_MISSED})"
        if len(out) < 3:
            b = bootstrap(scored, fit, boot_n)
            res["bootstrap"] = b
            if "G" not in out:
                lbs = {l: v["lowerBound"] for l, v in b["G"]["csiDifferenceGqmMinusG0"].items()}
                ok = all(x is not None and x > 0 for x in lbs.values())
                out["G"], why["G"] = ("SUPPORTED" if ok else "NOT_SUPPORTED"), f"CSI(G-QM) - CSI(G0) lower bounds {lbs}"
            if "D" not in out:
                lb = b["D"]["within22_5DifferenceDbcMinusD0"]["lowerBound"]
                out["D"], why["D"] = ("SUPPORTED" if lb is not None and lb > 0 else "NOT_SUPPORTED"), f"within-22.5 difference lower bound {lb}"
            if "F" not in out:
                lb = b["F"]["precision"]["lowerBound"]
                need = F_PRECISION_FACTOR * (fp["baseRate"] or 0.0)
                ok = (fp["capture"] or 0.0) >= F_MIN_CAPTURE and lb is not None and lb >= need
                out["F"], why["F"] = ("SUPPORTED" if ok else "NOT_SUPPORTED"), (f"missed {fp['missedEvents']}, capture {fp['capture']}, precision lower "
                                                                                f"bound {lb} vs 2 x base rate {round(need, 4)}")
    for p in ("G", "D", "F"):
        res[p].update({"outcome": out[p], "why": why[p]})
    res["outcome"] = {
        "G": {"G-QM": out["G"], "rubricDim3Gate": {m: res["G"]["metrics"][m]["rubricDim3Gate"] for m in ("G0", "G-QM")},
              "rubricDim3Credit": {m: res["G"]["metrics"][m]["rubricDim3Credit"] for m in ("G0", "G-QM")}},
        "D": {"D-BC": out["D"], "rubricDim2Credit": {m: res["D"]["metrics"][m]["rubricDim2Credit"] for m in ("D0", "D-BC")}},
        "F": {"F": out["F"], "capture": fp["capture"], "precision": fp["precision"], "baseRate": fp["baseRate"], "flagRate": fp["flagRate"]}}
    return res


# --------------------------------------------------------------------------------------------------- runtime (lazy imports)
def _runtime():
    if WIND_RUNTIME not in sys.path:
        sys.path.insert(0, WIND_RUNTIME)
    from sector_wind import grib, ingest, interp, pw15, store, validate   # numpy + eccodes
    return grib, ingest, interp, pw15, store, validate


def thresholds_ok(thr) -> bool:
    """R7 Part F: the qmd WIND exceedance thresholds a cycle carries are accepted when there are at least 4 and they bracket 15 mph
    (one <= 6.7056 m/s and one >= 6.7056 m/s). NBM v4.2 may publish other thresholds than v5.0 (pw15.EXPECT_THR); p* and the
    interpolation (pw15.exceed) are unchanged."""
    thr = [t for t in (thr or []) if t is not None]
    return len(thr) >= MIN_QMD_THRESHOLDS and min(thr) <= T15 <= max(thr)


def qmd_fields(qurl: str, f: int):
    """pw15._qmd_fields without the EXPECT_THR equality check: every 'prob >' WIND threshold at 10 m the cycle carries (sorted
    ascending, parsed as pw15 parses them) and the 50/75/90% levels. Thresholds that are fewer than 4 or do not bracket 15 mph are
    refused BEFORE any probability field is downloaded (DecodeError naming them), so that lead has no pW15."""
    grib, _, _, pw15, _, _ = _runtime()
    qe = grib.read_idx(qurl)
    step = f"{f} hour fcst"
    pr = sorted([(float(x.tail[6:].split(":")[0]), x) for x in qe
                 if x.var == "WIND" and x.level == pw15.LEVEL and step in x.step and x.tail.startswith("prob >")], key=lambda z: z[0])
    thr = [t for t, _ in pr]
    if not thresholds_ok(thr):
        raise grib.DecodeError(f"qmd thresholds {thr} (need >= {MIN_QMD_THRESHOLDS} bracketing {T15:.4f} m/s)")
    probs = [(t, pw15.decode(pw15.fetch(qurl, (e.start, e.end)))) for t, e in pr]
    lv = {}
    for l in (50, 75, 90):
        e = grib.find(qe, "WIND", pw15.LEVEL, f"{l}% level", step)
        if e is None:
            raise grib.DecodeError(f"{l}% level missing")
        lv[l] = pw15.decode(pw15.fetch(qurl, (e.start, e.end)))
    return probs, lv, thr


def _idx_thresholds(msg: str):
    """The thresholds named in a qmd_fields refusal (for the record), else None."""
    import re
    m = re.match(r"qmd thresholds (\[[^\]]*\])", msg)
    return json.loads(m.group(1)) if m else None


def ingest_cycle(st, cfg: dict, init: dt.datetime, leads, with_pw15: bool) -> dict:
    """One NBM cycle for R7, one archive object per lake/carrier: core WIND, WDIR, GUST at 10 m (ingest._field, row fix, self-check),
    plus, if with_pw15, the qmd exceedance probabilities (every threshold carried, if >= 4 and bracketing 15 mph) and 50/75/90% levels. Returns {lake: status, '_qmd': {}}."""
    import numpy as np
    grib, ingest, _, pw15, _, _ = _runtime()
    from sector_wind import DECODER_VERSION, SCHEMA
    retrieved = ingest._now()
    lakes = cfg["lakes"]
    per_lake = {k: [] for k in lakes}
    missing, qmd, qthr = [], {}, {}
    for f in leads:
        url = ingest.NBM_CORE.format(d=f"{init:%Y%m%d}", h=init.hour, f=f)
        step = f"{f} hour fcst"
        try:
            ent = grib.read_idx(url)
            spd = ingest._field(url, ent, "WIND", "", step)
            dr = ingest._field(url, ent, "WDIR", "", step)
            gs = ingest._field(url, ent, "GUST", "", step)
        except (grib.FetchError, grib.DecodeError) as e:
            missing.append({"lead": f, "error": str(e)[:200]})
            continue
        nx = int(spd.grid_key.split(":")[1].split("x")[0])
        ratio = grib.row_scramble_ratio(spd.values, grib.cells_in_bbox(spd.grid_key, tuple(next(iter(lakes.values()))["bbox"])), nx)
        if not (ratio < 3.0):
            missing.append({"lead": f, "error": f"decoder self-check failed (row/col ratio {ratio:.2f})"})
            continue
        probs = lv = None
        if with_pw15 and init.hour % 6 == 0:
            try:
                probs, lv, qthr[f] = qmd_fields(ingest.NBM_QMD.format(d=f"{init:%Y%m%d}", h=init.hour, f=f), f)
                if any(fl.grid_key != spd.grid_key for _, fl in probs) or any(fl.grid_key != spd.grid_key for fl in lv.values()):
                    raise grib.DecodeError("qmd grid differs from the core grid")
                qmd[f] = "ok"
            except (grib.FetchError, grib.DecodeError, ValueError, IndexError, KeyError) as e:
                probs = lv = None
                qmd[f] = str(e)[:200]
                if qthr.get(f) is None:
                    qthr[f] = _idx_thresholds(str(e))
        else:
            qmd[f] = "not requested"
        for lake, lc in lakes.items():
            cells = ingest._ensure_grid_manifest(st, "nbm", lake, lc["bbox"], spd.grid_key, 2.5)
            d = dr.values[cells].copy()
            s = spd.values[cells]
            d[s < 0.5] = np.nan
            so = {"leadHours": f, "validTime": f"{init + dt.timedelta(hours=f):%Y-%m-%dT%H:%M:%SZ}",
                  "speedMS": ingest._round(np.where(spd.missing[cells], np.nan, s), 2),
                  "dirFromDeg": ingest._round(np.where(dr.missing[cells], np.nan, d), 0),
                  "gustMS": ingest._round(np.where(gs.missing[cells], np.nan, gs.values[cells]), 2)}
            if probs is not None:
                so["pw15ThrMS"] = [round(t, 4) for t, _ in probs]
                so["pw15ProbPct"] = [ingest._round(np.where(fl.missing[cells], np.nan, fl.values[cells]), 3) for _, fl in probs]
                so["pw15LevelMS"] = {str(l): ingest._round(np.where(lv[l].missing[cells], np.nan, lv[l].values[cells]), 2) for l in (50, 75, 90)}
            per_lake[lake].append(so)
    out = {"_qmd": qmd}
    for lake, steps in per_lake.items():
        status = "complete" if steps and not missing else ("partial" if steps else "failed")
        obj = {"schema": SCHEMA, "kind": "forecast", "model": "NBM", "modelVersion": ingest.nbm_version(init), "producer": PROTOCOL_ID,
               "fields": "core WIND/WDIR/GUST 10 m" + ("; qmd WIND prob>thr and 50/75/90% levels (pW15)" if with_pw15 else ""),
               "lake": lake, "initTime": f"{init:%Y-%m-%dT%H:%M:%SZ}", "retrievedAt": f"{retrieved:%Y-%m-%dT%H:%M:%SZ}",
               "decoderVersion": DECODER_VERSION, "grid": f"grids/nbm/{lake}.json", "status": status, "missing": missing,
               "qmd": {str(k): v for k, v in qmd.items()}, "qmdThresholdsMS": {str(k): v for k, v in qthr.items()}, "steps": steps}
        if steps:
            st.put_json(f"nbm/{lake}/{init:%Y%m%d%H}.json.gz", obj)
        st.append_ledger({"product": "NBM", "cycle": obj["initTime"], "lake": lake, "status": status, "leads": len(steps), "missing": len(missing)})
        out[lake] = status
    return out


def do_fetch(window: str, out: str, pairs, budget, with_pw15: bool, min_free_gb: float = WSW.DEFAULT_MIN_FREE_GB, opener=None,
             cfg: dict | None = None) -> dict:
    """Fetch the pairs' cycles and observation days into <out>/<window>/store, through R6's budgeted, host-checked fetch."""
    grib, ingest, _, pw15, store, _ = _runtime()
    for u in (ingest.NBM_CORE, ingest.NBM_QMD, ingest.IEM):
        WSW.check_host(u)
    real = (grib.fetch, ingest.fetch, pw15.fetch)
    guarded = WSW.budgeted_fetch(budget, grib.FetchError, opener)
    grib.fetch = ingest.fetch = pw15.fetch = guarded     # read_idx, _field, _qmd_fields and ingest_metar_day

    def _on_signal(signum, frame):
        budget.save()
        raise SystemExit(128 + signum)
    old = {s: signal.signal(s, _on_signal) for s in (signal.SIGTERM, signal.SIGINT)}
    done = failed = days = 0
    nbm_bytes = metar_bytes = 0
    try:
        cfg = cfg if cfg is not None else ingest.load_config(WSW.LAKES_JSON)
        st = store.LocalStore(os.path.join(out, window, "store"))
        by_init: dict[dt.datetime, list[int]] = {}
        for t, l in pairs:
            by_init.setdefault(t, []).append(l)
        for t, leads in sorted(by_init.items()):
            o = [st.get_json(f"nbm/{lk}/{t:%Y%m%d%H}.json.gz") for lk in cfg["lakes"]]
            if all(x and x.get("status") == "complete" and len(x["steps"]) == len(leads) for x in o):
                continue
            WSW.guard_free_space(out, min_free_gb)
            b0 = budget.bytes
            r = ingest_cycle(st, cfg, t, leads, with_pw15)
            nbm_bytes += budget.bytes - b0
            done += 1
            failed += any(v != "complete" for k, v in r.items() if k != "_qmd")
            budget.save()
        for d in WSW.obs_days(window, pairs):
            if not st.exists(f"metar/{d:%Y%m%d}.json.gz"):
                WSW.guard_free_space(out, min_free_gb)
                b0 = budget.bytes
                ingest.ingest_metar_day(st, cfg, dt.datetime(d.year, d.month, d.day, tzinfo=UTC))
                metar_bytes += budget.bytes - b0
                days += 1
                budget.save()
        st.flush_ledger()
    finally:
        grib.fetch, ingest.fetch, pw15.fetch = real
        for s, h in old.items():
            signal.signal(s, h)
        budget.save()
    return {"window": window, "cyclesFetched": done, "cyclesNotComplete": failed, "metarDaysFetched": days, "nbmBytes": nbm_bytes,
            "metarBytes": metar_bytes, "budget": {"bytes": budget.bytes, "attempts": budget.attempts, "hours": round(budget.seconds() / 3600, 2)}}


def smoke_document(st_root: str, cfg: dict, pairs, res: dict, psha: str) -> dict:
    """Whether the smoke cycle's stored objects carry the pW15 fields at every lead and carrier (metadata of the store, no value read)."""
    st = _runtime()[4].LocalStore(st_root)
    init = pairs[0][0]
    leads = [l for _, l in pairs]
    per, found = {}, {}
    for l in leads:
        ok = True
        for lake in cfg["lakes"]:
            obj = st.get_json(f"nbm/{lake}/{init:%Y%m%d%H}.json.gz")
            step = next((s for s in (obj or {}).get("steps", []) if s["leadHours"] == l), None)
            ok = ok and step is not None and thresholds_ok(step.get("pw15ThrMS"))
            if obj and str(l) not in found:
                found[str(l)] = (step or {}).get("pw15ThrMS") or (obj.get("qmdThresholdsMS") or {}).get(str(l))
        per[str(l)] = ok
    n_all = len(all_pairs("pw"))
    proj = round(res["nbmBytes"] / len(pairs) * n_all + res["metarBytes"] / max(res["metarDaysFetched"], 1) * len(WSW.obs_days("pw", all_pairs("pw")))) \
        if res["nbmBytes"] else None
    return {"schema": "sector-wind-wsw-r7-qmd-smoke-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS,
            "init": f"{init:%Y-%m-%dT%H:%M:%SZ}", "leads": leads, "pw15FieldsPerLead": per, "qmdProbServed": all(per.values()),
            "thresholdsFoundMS": found, "v50ExpectThresholdsMS": [3.6011, 5.6588, 8.7456, 11.3177],
            "thresholdRule": f">= {MIN_QMD_THRESHOLDS} thresholds bracketing {round(T15, 4)} m/s (15 mph); EXPECT_THR equality not required", "nbmBytes": res["nbmBytes"], "metarBytes": res["metarBytes"],
            "projectedWindowBytes": proj, "stopIfProjectedAbove": SMOKE_STOP_BYTES,
            "rule": "qmdProbServed false -> Part F NOT_EVALUABLE on PW; the monthly pw fetches then skip the qmd requests"}


def _blend_pw15(step: dict, w, interp, pw15):
    """pW15 at the station: bilinear blend of per-cell pW15 (pw15.exceed on the cell's curve, built as ingest_pw15_shadow)."""
    if "pw15ThrMS" not in step or not thresholds_ok(step["pw15ThrMS"]):
        return None
    thr, probs, lv = step["pw15ThrMS"], step["pw15ProbPct"], step["pw15LevelMS"]

    def cell(i):
        ps = [p[i] for p in probs]
        ls = [lv[str(l)][i] for l in (50, 75, 90)]
        if any(v is None or (isinstance(v, float) and math.isnan(v)) for v in ps + ls):
            return None
        curve = [(t, 1 - p / 100) for t, p in zip(thr, ps)] + [(x, l / 100) for x, l in zip(ls, (50, 75, 90))]
        return pw15.exceed(curve, T15)
    return interp.blend({i: cell(i) for i in w.idx}, w)


def build_rows(window: str, store_root: str, cfg: dict | None = None) -> tuple[list[dict], dict]:
    """Rows for every planned (init, lead) pair x station from the store (read only), with R6's accounting plus the R7 fields."""
    _, ingest, interp, pw15, store, validate = _runtime()
    cfg = cfg if cfg is not None else ingest.load_config(WSW.LAKES_JSON)
    if not os.path.isdir(store_root):
        raise Refused(f"REFUSED: store folder {store_root} not found")
    st = store.LocalStore(store_root)
    lo = WSW.WINDOWS[window][0]
    obs = {k: v for k, v in validate.load_obs(st, lo - dt.timedelta(days=1), WSW.obs_end(window)).items() if k[1] < H2_START}
    by_lake: dict[str, list[str]] = {}
    for sid, s in cfg["stations"].items():
        by_lake.setdefault(s["lake"], []).append(sid)
    pairs = all_pairs(window)
    days = WSW.obs_days(window, pairs)
    acc = {"plannedPairs": len(pairs), "plannedRows": len(pairs) * sum(len(v) for v in by_lake.values()),
           "plannedRowsPerStation": len(pairs), "plannedObsDays": len(days),
           "missingObsDays": [f"{d:%Y-%m-%d}" for d in days if not st.exists(f"metar/{d:%Y%m%d}.json.gz")],
           "plannedCycles": 0, "missingCycles": 0, "incompleteCycles": 0, "rowsBuilt": 0, "rowsNotBuilt": 0, "obsMissing": 0,
           "obsMissingByStation": {s: 0 for s in cfg["stations"]}, "speedMissing": 0, "dirMissing": 0, "gustMissing": 0, "pw15Missing": 0,
           "weightsNotBilinear": 0, "missingCycleKeys": [], "incompleteCycleKeys": []}
    wts, rows, seen = {}, [], set()
    for t, lead in pairs:
        for lake in cfg["lakes"]:
            key = f"nbm/{lake}/{t:%Y%m%d%H}.json.gz"
            c = st.get_json(key)
            if key not in seen:
                seen.add(key)
                acc["plannedCycles"] += 1
                if not c:
                    acc["missingCycles"] += 1
                    acc["missingCycleKeys"].append(key)
                elif c.get("status") != "complete":
                    acc["incompleteCycles"] += 1
                    acc["incompleteCycleKeys"].append(key)
            step = next((s for s in c["steps"] if s["leadHours"] == lead), None) if c else None
            if c and not step and key not in acc["incompleteCycleKeys"]:
                acc["incompleteCycles"] += 1
                acc["incompleteCycleKeys"].append(key)
            if not step:
                acc["rowsNotBuilt"] += len(by_lake.get(lake, []))
                continue
            if lake not in wts:
                g = st.get_json(c["grid"])
                ci = interp.CutoutIndex(g["cells"], g["lat"], g["lon"], g["nx"])
                wts[lake] = {s: ci.weights(cfg["stations"][s]["lat"], cfg["stations"][s]["lon"]) for s in by_lake[lake]}
            vt = t + dt.timedelta(hours=lead)
            for sid, w in wts[lake].items():
                o = obs.get((sid, vt))
                fs, fd = interp.blend_wind(step["speedMS"], step["dirFromDeg"], w)
                fg = interp.blend(step["gustMS"], w)
                p15 = _blend_pw15(step, w, interp, pw15)
                if w.method != "bilinear":
                    acc["weightsNotBilinear"] += 1
                    if window == "pw":
                        fs = fd = fg = p15 = None       # R6 carrier rule: not a point value, counted as missing
                acc["obsMissing"] += o is None
                acc["obsMissingByStation"][sid] += o is None
                acc["speedMissing"] += fs is None
                acc["dirMissing"] += fd is None
                acc["gustMissing"] += fg is None
                acc["pw15Missing"] += p15 is None
                lon = cfg["stations"][sid]["lon"]
                rows.append({"station": sid, "lake": lake, "init": f"{t:%Y-%m-%dT%H:%M:%SZ}", "lead": lead, "valid": f"{vt:%Y-%m-%dT%H:%M:%SZ}",
                             "nbmVersion": c.get("modelVersion"), "localNight": pw15.local_night(vt, lon),
                             "obsSpeed": None if not o else o["speedMS"], "obsDir": None if not o else o["dirFromDeg"],
                             "obsGust": None if not o else o["gustMS"], "fcSpeed": fs, "fcDir": fd, "fcGust": fg, "pW15": p15, "weights": w.method})
    acc["rowsBuilt"] = len(rows)
    return rows, acc


# ---------------------------------------------------------------------------------------------------------------------- CLI
def _budget(led, window: str):
    return WSW.Budget(os.path.join(str(led.dir), f"{PROTOCOL_ID}.budget-{window}.json"))


def _cmd_select(a, psha, led) -> int:
    from pathlib import Path
    key = key_for("select", "pw")
    if not (a.w_now_3_stations and a.r6_pw_stations):
        raise Refused("REFUSED: select needs --r6-pw-stations (R6's counted pw-stations.json) and --w-now-3-stations (both sha256 pinned)")
    csv_path, r6_path = os.path.realpath(a.w_now_3_stations), os.path.realpath(a.r6_pw_stations)
    meta = os.path.realpath(a.r6_metadata or os.path.join(os.path.dirname(r6_path), "metadata"))
    w_now_3 = WSW.read_w_now_3(csv_path)
    r6_pw, r6_lsha = read_r6_pw_stations(r6_path)
    WSW.check_points()
    stations_path = os.path.join(a.out, "pw", STATIONS_FILE)
    files = {"r6PwStations": Path(r6_path), "wNow3Stations": Path(csv_path), "points.json": Path(WSW.POINTS_JSON), "lakes.json": Path(WSW.LAKES_JSON),
             "runner": Path(os.path.abspath(__file__)), "r6Runner": Path(os.path.abspath(WSW.__file__)), "ledgerModule": Path(PRL.__file__)}
    files.update({f"listing:{net}": Path(meta, f"{net}.geojson") for net in R6_LISTING_SHA256})
    led.bind_inputs("select", key, files)

    def compute(run):
        if os.path.exists(stations_path):
            raise Refused(f"REFUSED: {STATIONS_FILE} already exists in --out/pw; it is never overwritten")
        listings, paths = load_listings(meta, r6_lsha)
        sel = select_pw2(listings, w_now_3, r6_pw)
        doc = {"schema": STATIONS_SCHEMA, "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS, "runNumber": run,
               "selectedAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}",
               "rule": {"candidates": list(WSW.PW_NETWORKS), "archiveBeginOnOrBefore": WSW.PW_ARCHIVE_BEGIN_MAX, "bufferKm": WSW.PW_BUFFER_KM,
                        "salt": PW2_SALT, "count": WSW.PW_COUNT, "maxPerState": WSW.PW_MAX_PER_STATE, "carrierBoxDeg": WSW.PW_BOX_DEG,
                        "excluded": ["frozen 8 (lakes.json)", "W-NOW-3 stations", "points.json stations", "iem-wind stations",
                                     "R6 PW stations", "25 km buffer around all of them"]},
               "listings": {net: {"path": paths[net], "sha256": R6_LISTING_SHA256[net], "source": "stored with R6's counted selection"}
                            for net in R6_LISTING_SHA256},
               "exclusionSources": {"lakesJsonSha256": WSW.LAKES_JSON_SHA256, "pointsJsonSha256": WSW.POINTS_JSON_SHA256,
                                    "wNow3Stations": {"path": csv_path, "sha256": WSW.W_NOW_3_STATIONS_SHA256}, "iemWindIds": list(WSW.IEM_WIND_IDS),
                                    "r6PwStations": {"path": r6_path, "sha256": R6_PW_STATIONS_SHA256, "ids": list(R6_PW_IDS)}},
               "counts": sel["counts"], "perState": sel["perState"], "dropped": sel["dropped"], "eligibleRanking": sel["eligibleRanking"],
               "stations": sel["stations"],
               "transferCaveat": "PW2 stations are not the home-lake stations: a PW result measures the methods' transfer to inland "
                                 "AL/TN/MS/GA stations on NBM v4.2, not the 8 home stations."}
        doc["config"] = pw2_config(doc)
        WSW._write_once(stations_path, doc)
        return {"stations": Path(stations_path)}, {"stations": [s["id"] for s in sel["stations"]], "perState": sel["perState"],
                                                  "counts": sel["counts"], "runNumber": run}
    entry, run = result_step(led, "select", key, {"window": "pw", "r6PwStationsPath": r6_path, "wNow3StationsPath": csv_path,
                                                  "r6MetadataPath": meta}, files, compute)
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], "stations": entry["outputs"]["stations"], "result": entry["result"]}, indent=1))
    return 0


def _cmd_fetch(a, psha, led) -> int:
    from pathlib import Path
    if not a.month:
        raise Refused("REFUSED: fetch needs --month (one of the protocol's fixed keys, or 'smoke' for the past window)")
    key = key_for("fetch", a.window, a.month)
    guard_busy_minute()
    guard_select(led)
    cfg = guard_pw_stations(led, a.out)[1] if a.window == "pw" else None
    with_pw15 = False
    smoke = a.month == "smoke"
    if a.window == "pw":
        guard_fit_sha(led, a.out, a.fit_sha)
        if smoke:
            if os.path.exists(os.path.join(a.out, "pw", SMOKE_FILE)):
                raise Refused(f"REFUSED: {SMOKE_FILE} already exists; the smoke result is never overwritten")
            with_pw15 = True
        else:
            sm = guard_smoke(led, a.out)
            guard_projection(sm)
            with_pw15 = bool(sm.get("qmdProbServed"))
    if began(led, "rows", "rows:pw") if a.window == "pw" else began(led, "fit", "fit:cal_h1"):
        raise Refused("REFUSED: the inputs of this window are fixed (rows or fit has begun); no further fetch")
    pairs = month_pairs(a.window, a.month)
    free = WSW.guard_free_space(a.out, a.min_free_gb)
    led.begin("fetch", key, {"window": a.window, "month": a.month, "pairs": len(pairs), "withPw15": with_pw15})
    try:
        res = do_fetch(a.window, a.out, pairs, _budget(led, a.window), with_pw15, a.min_free_gb, cfg=cfg)
        outputs = None
        if smoke:
            doc = smoke_document(os.path.join(a.out, "pw", "store"), cfg, pairs, res, psha)
            p = os.path.join(a.out, "pw", SMOKE_FILE)
            WSW._write_once(p, doc)
            outputs = {"qmdSmoke": Path(p)}
            res["smoke"] = {k: doc.get(k) for k in ("qmdProbServed", "pw15FieldsPerLead", "thresholdsFoundMS", "projectedWindowBytes")}
    except BaseException as e:
        led.abort_before_result("fetch", key, f"{type(e).__name__}: {e}"[:300])
        raise
    led.complete("fetch", key, outputs)
    res.update({"freeGbBefore": round(free, 1), "key": key, "month": a.month})
    print(json.dumps(res, indent=1))
    return 0


def _cmd_fit(a, psha, led) -> int:
    from pathlib import Path
    guard_select(led)
    fit_path = os.path.join(a.out, FIT_FILE)
    src = os.path.join(a.out, "cal_h1", "store")
    files = {"nbm": Path(src, "nbm"), "metar": Path(src, "metar")}
    led.bind_inputs("fit", "fit:cal_h1", files)

    def compute(run):
        if os.path.exists(fit_path):
            raise Refused("REFUSED: a fit file already exists in --out")
        rows, acc = build_rows("cal_h1", src)
        fit = fit_from_rows(rows, acc)
        fit.update({"schema": "sector-wind-wsw-r7-fit-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS,
                    "window": "CAL+H1 synoptic inits 2026-05-06T00Z..2026-10-06T18Z, all leads 1/3/6/12/18 valid before 2026-10-07, 8 frozen stations",
                    "accounting": acc, "runNumber": run, "frozenAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}"})
        WSW._write_once(fit_path, fit)
        return {"fit": Path(fit_path)}, {"gqmN": fit["gqm"]["n"], "gqmTopKnot": fit["gqm"]["knots"][-1], "dbc": fit["dbc"], "runNumber": run}
    entry, run = result_step(led, "fit", "fit:cal_h1", {"source": "fetched", "storePath": src}, files, compute)
    print(f"fit sha256 {entry['outputs']['fit']} (run {run}, counted {entry['counted']}). Post it on Sector_Ops #51 before any past-window fetch.")
    return 0


def _cmd_rows(a, psha, led) -> int:
    from pathlib import Path
    cfg = guard_pw_stations(led, a.out)[1]
    _, fsha = guard_fit_sha(led, a.out, a.fit_sha)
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
    smoke = guard_smoke(led, a.out)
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
    res_path = os.path.join(a.out, "pw", "wsw-r7-result.json")
    inputs = {"fit": fsha, "rows": rows_entry["outputs"]["rows"], "accounting": rows_entry["outputs"]["accounting"],
              "qmdSmoke": ihash["qmdSmoke"]}

    def compute(run):
        if os.path.exists(res_path):
            raise Refused("REFUSED: a result is already recorded in --out")
        rows = [json.loads(l) for l in open(rows_path) if l.strip()]
        res = score(rows, fit, json.load(open(acc_path)), smoke)
        res.update({"schema": "sector-wind-wsw-r7-result-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "fitSha256": fsha,
                    "rowsSha256": inputs["rows"], "accountingSha256": inputs["accounting"], "inputHashes": ihash, "ledgerAnchor": led.anchor(),
                    "code": code_identity(), "runNumber": run, "window": "pw", "scoredAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}",
                    "countedBy": "the ledger's COMPLETED entry for this key (see the 'Run result:' comment on #51)",
                    "h2": "R7 has no H2 step; H2 stays sealed until 2027-01-01",
                    "admission": "none: evidence only; any score or evidence change goes through refresh_wind_score.py (HELD) and Michael"})
        WSW._write_once(res_path, res)
        return {"result": Path(res_path)}, {"outcome": res["outcome"], "runNumber": run}
    entry, run = result_step(led, "score", key, {"fitSha256": fsha, "window": "pw"}, inputs, compute)
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], "result": entry["result"]}, indent=1))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    ap.add_argument("cmd", choices=("verify", "anchor", "plan", "select", "fit", "fetch", "rows", "score", "confirm-result", "audit"))
    ap.add_argument("--window", choices=WINDOWS)
    ap.add_argument("--step", choices=("select", "fit", "rows", "score"), help="confirm-result: the result step")
    ap.add_argument("--out", help="output folder, inside the Wind research folder on the research SSD")
    ap.add_argument("--fit-sha", help="pw: the counted fit's sha256 (ledger), also posted on Sector_Ops #51")
    ap.add_argument("--month", help="fetch: YYYY-MM of the window, or 'smoke' (past window only)")
    ap.add_argument("--min-free-gb", type=float, default=WSW.DEFAULT_MIN_FREE_GB, help="fetch: refuse below this free space")
    ap.add_argument("--r6-pw-stations", help="select: R6's counted pw/pw-stations.json (sha256 pinned)")
    ap.add_argument("--r6-metadata", help="select: the IEM listings stored with it (default: its sibling metadata/ folder)")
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
            w = a.window or "pw"
            p = all_pairs(w)
            per = 3 + (7 if w == "pw" else 0)
            print(json.dumps({"window": w, "initLeadPairs": len(p), "plannedRows": len(p) * WSW.PW_COUNT, "nbmMessages": len(p) * per,
                              "messagesPerPair": per, "byLead": {l: sum(1 for _, x in p if x == l) for l in LEADS},
                              "obsDays": len(WSW.obs_days(w, p)), "budgetBytes": WSW.BUDGET_BYTES}, indent=1))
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
        a.out = guard_r7_out(WSW.guard_out(a.out, led))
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
