#!/usr/bin/env python3
"""Wind gust, direction and confidence-flag methods: read-only scorer for protocol WSW-2026-12-14-R12.

The protocol (docs/brains/wind-strong-wind/WSW-2026-12-14-R12.protocol.json) is pinned by sha256 below; the runner refuses any
other file. R12 is a NEW protocol, not a recovery of R7 or R7b. R7b (WSW-2026-12-12-R7b) adopted R7's store, repaired it (0 cycles
still incomplete) and then its counted fit:cal_h1 refused after its Run start was public: "2338 CAL+H1 direction pairs < 5000; D-BC
not fitted" (#51 7712245855). R7b is terminal under the ledger's one-shot rule; its PW2 stations were never fetched or read.

R12 keeps R7's rules verbatim (pairs, truth, rows, G0/G-QM, D0/D-BC, F with p* = 0.15, metrics, Bonferroni, gates, decisions,
accounting, smoke step and 55 GB stop) and reuses R7's runner by import (tools/research/wind_gust_direction_flag.py, unchanged).
What changes:
  1. D-BC's fit minimum is 1000 CAL+H1 direction pairs (G-QM keeps 5000). Each method is fitted independently: a method below its
     minimum is NOT_FITTED (counted, recorded) and never blocks the other method or Part F.
  2. CAL+H1 = R7b's adopted and repaired store, reused READ ONLY and bound by its sha256-tree-v1 hash; R7b's pw/pw2-stations.json
     is bound by sha256. Both are frozen in the protocol and verified before anything is read and again after. No CAL fetch, no
     adopt step, no select step. Symlinks are refused.
  3. PW = R7's PW2 stations (never fetched or read). R12's own fetch:pw:smoke and fetch:pw:2025-01..05 (R7b's retry rule: only a
     run that ends with 'cycles failed' counts as a retry; an exception exit does not), rows and score, in wsw-2026-12-14-r12.
  4. Retry-safe outputs (R11's pattern): every output is built first and the files are written back to back at the end; a
     byte-identical leftover from a failed attempt is accepted, a different one refuses.
  5. Bootstrap seed 20261216 (R7/R7b used 20261211).
Every output is labelled INTERNAL_EXPERIMENTAL / NOT_FOR_CUSTOMERS. Nothing is admitted to any score. R12 has no H2 step.

    verify                              protocol sha256 == the pinned registration (and lakes.json, points.json)
    anchor                              write the 'Run anchor:' text to post on #51 (before any step)
    plan    --window pw                 (init, lead) pairs and rows; no network (CAL+H1: nothing is fetched)
    fit     --out O                     key fit:cal_h1 (result step): verify the bound store and PW2 file, then G-QM and D-BC
    fetch   --window pw --month M|smoke key fetch:pw:<M>; resumable inside a key; needs --fit-sha
    rows    --window pw --fit-sha S     key rows:pw (result step)
    score   --window pw --fit-sha S     key score:pw (result step)
    confirm-result --step S --window W  retry confirming a posted 'Run result:' comment
    audit                               the ledger summary, checked against #51

Fitting and scoring are standard library; fit/fetch/rows import the Wind runtime (numpy, eccodes) lazily through R7's runner.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import protocol_run_ledger as PRL  # noqa: E402
import wind_gust_direction_flag as W7  # noqa: E402  (R7 runner, reused by import; never modified)
import wind_gust_direction_flag_r7b as W7B  # noqa: E402  (R7b runner: pins, smoke guard, cycle check; never modified)

WSW = W7.WSW                                        # R6's runner, as R7 imports it (never modified)
Refused = W7.Refused
sha256_bytes, sha256_file = W7.sha256_bytes, W7.sha256_file

REPO = W7.REPO
PROTOCOL = os.path.join(REPO, "docs", "brains", "wind-strong-wind", "WSW-2026-12-14-R12.protocol.json")
REGISTERED_SHA256 = "d60215c7db59d4bdef169ae980ef2c41e0c47a171710d10b7ccb106c2e1c0e1e"
PROTOCOL_ID = "WSW-2026-12-14-R12"
RESULT_STEPS = frozenset({"fit", "rows", "score"})  # no select and no adopt step: the PW2 list and CAL+H1 store are reused
WINDOWS = W7.WINDOWS                                # cal_h1 (fit only), pw; no H2 step
FETCH_MONTHS = {"pw": W7.FETCH_MONTHS["pw"]}        # no CAL fetch in R12
FETCH_RETRIES = W7B.FETCH_RETRIES                   # 2 (R7b's rule, from R8)
CYCLES_FAILED = re.compile(r"^[0-9]+ cycles failed; re-run$")   # the only abort reason that counts as a retry
LABELS = W7.LABELS
UTC = dt.timezone.utc
WINDOW_LABEL = W7.WINDOW_LABEL
BOOT_N, BOOT_SEED = W7.BOOT_N, 20261216             # R7 and R7b used 20261211, R11 20261215
GQM_MIN_ROWS = WSW.MIN_FIT_ROWS                     # 5000, unchanged from R7
DBC_MIN_ROWS = 1000                                 # R7: 5000 (change 1)
FITTED, NOT_FITTED = "FITTED", "NOT_FITTED"
BUSY_FROM_MINUTE = W7.BUSY_FROM_MINUTE              # 36
FIT_FILE = "wsw-r12-fit.json"
RESULT_FILE = "wsw-r12-result.json"
OUT_NAME = "wsw-2026-12-14-r12"
FOREIGN_RUN_FOLDERS = frozenset({"wsw-2026-11-25-r6", "wsw-2026-12-11-r7", "wsw-2026-12-12-r7b", "wsw-2026-12-12-r8",
                                 "wsw-2026-12-12-r9", "wsw-2026-12-12-r10", "wsw-2026-12-12-r11"})
H2_PATH_MARKERS = ("h2-", "FROZEN_", "history-live-mirror")   # path components that begin the sealed H2 holdout folders; never read
WAIT_SECONDS, WAIT_LIMIT_SECONDS = 30, 6 * 3600

# The bound inputs (frozen 2026-12-14 before registration; see the protocol section calH1Binding). READ ONLY, inside R7b's folder.
R7B_OUT_NAME = W7B.OUT_NAME                         # wsw-2026-12-12-r7b
CAL_STORE_REL = f"{R7B_OUT_NAME}/cal_h1/store"
CAL_STORE_TREE_SHA256 = "76a18fce131b4f21706c6d507a1bf3d5ce625d37f73420f45184778bc7e70e62"
PW2_REL = f"{R7B_OUT_NAME}/pw/{W7.STATIONS_FILE}"
PW2_SHA256 = "3c5361cd348ed2e89fce5a9cba67715a2dd93c8b9943df16570729976e24c3bf"
PW2_IDS = W7B.PW2_IDS                               # RNC, BHC, 0A9, PVE, 48A, DBN, AUB, NJW (R7's counted select:pw)
R7_SHA256 = W7B.R7_SHA256
R7B_PROTOCOL_ID, R7B_SHA256 = W7B.PROTOCOL_ID, W7B.REGISTERED_SHA256


def _utcnow() -> dt.datetime:
    return dt.datetime.now(UTC)


@contextlib.contextmanager
def _patched(mod, **attrs):
    """Temporarily set module attributes (R7's module globals), restored on exit."""
    old = {k: getattr(mod, k) for k in attrs}
    try:
        for k, v in attrs.items():
            setattr(mod, k, v)
        yield
    finally:
        for k, v in old.items():
            setattr(mod, k, v)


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
def month_pairs(window: str, month: str | None):
    if window != "pw":
        raise Refused("REFUSED: R12 fetches nothing for CAL+H1 (R7b's repaired store is reused read only)")
    return W7.month_pairs("pw", month)


def store_root(out: str, window: str) -> str:
    """Where R7's do_fetch (reused unchanged) keeps the PW store: <out>/pw/store. CAL+H1 has no store in --out."""
    if window != "pw":
        raise Refused("REFUSED: R12 keeps no CAL+H1 store in --out; CAL+H1 is R7b's bound store, read only")
    return os.path.join(out, "pw", "store")


def ledger_keys() -> dict:
    return {"fit": ["fit:cal_h1"], "fetch": [f"fetch:pw:{m}" for m in FETCH_MONTHS["pw"]], "rows": ["rows:pw"], "score": ["score:pw"]}


def key_for(step: str, window: str, month: str | None = None) -> str:
    key = f"{step}:{window}" + (f":{month}" if step == "fetch" else "")
    if key not in ledger_keys().get(step, []):
        raise Refused(f"REFUSED: {step} key {key} is not one of the protocol's fixed keys")
    return key


# ------------------------------------------------------------------------------------------------- bound inputs (read only)
def _guard_not_h2(path: str) -> str:
    if any(part.startswith(H2_PATH_MARKERS) for part in Path(os.path.realpath(path)).parts):
        raise Refused(f"REFUSED: {path} is inside the sealed H2 holdout; R12 never reads it")
    return path


def refuse_symlinks(path: str, name: str) -> None:
    """No symlink at or anywhere under a path that is read (a tree hash does not follow a symlinked folder, but a store read does)."""
    if os.path.islink(path):
        raise Refused(f"REFUSED: {name} ({path}) is a symlink; R12 reads no symlinked input")
    if os.path.isdir(path):
        for dirpath, dirnames, filenames in os.walk(path):
            for n in dirnames + filenames:
                if os.path.islink(os.path.join(dirpath, n)):
                    raise Refused(f"REFUSED: {os.path.join(dirpath, n)} under {name} is a symlink; R12 reads no symlinked input")


def read_pinned(path: str, sha: str, name: str) -> bytes:
    """The file's bytes, read ONCE, hashed and returned (the caller parses these same bytes)."""
    refuse_symlinks(path, name)
    if not os.path.isfile(path):
        raise Refused(f"REFUSED: {name} is missing ({path})")
    with open(path, "rb") as fh:
        raw = fh.read()
    got = sha256_bytes(raw)
    if got != sha:
        raise Refused(f"REFUSED: {name} hashes to {got}, not the frozen {sha}; nothing is read")
    return raw


def _json_body(obj) -> bytes:
    return json.dumps(obj, indent=1, sort_keys=True).encode()          # WSW._write_once's serialization


def write_or_same(path: str, body: bytes) -> str:
    """Write once; an existing file is accepted only if it is byte-identical (a retry of the same deterministic output)."""
    if os.path.exists(path):
        with open(path, "rb") as fh:
            if fh.read() == body:
                return sha256_bytes(body)
        raise Refused(f"REFUSED: {os.path.basename(path)} already exists with different content; it is never overwritten")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "xb") as fh:
        fh.write(body)
    return sha256_bytes(body)


def bound_paths(root: str) -> dict:
    """The bound inputs at fixed paths under the research root, each inside R7b's run folder (never under R12's --out)."""
    p = {"calH1Store": os.path.join(root, CAL_STORE_REL), "pw2Stations": os.path.join(root, PW2_REL)}
    rroot = os.path.realpath(root)
    for name, path in p.items():
        real = os.path.realpath(path)
        if os.path.commonpath([rroot, real]) != rroot or R7B_OUT_NAME not in Path(real).parts:
            raise Refused(f"REFUSED: the bound input {name} ({path}) is not inside R7b's run folder {R7B_OUT_NAME}")
        _guard_not_h2(path)
    return p


def verify_binding(root: str) -> dict:
    """calH1Binding: the store's sha256-tree-v1 and the PW2 file's sha256 must equal the frozen values BEFORE anything is read."""
    p = bound_paths(root)
    WSW.check_lakes()                                # the frozen 8 (CAL+H1 stations) and their coordinates
    got = {}
    for name, path in p.items():
        refuse_symlinks(path, f"the bound input {name}")
        if name == "calH1Store":
            if not os.path.isdir(path):
                raise Refused(f"REFUSED: the bound CAL+H1 store is missing ({path})")
            got[name], want = PRL.sha256_tree(path), CAL_STORE_TREE_SHA256
        else:
            if not os.path.isfile(path):
                raise Refused(f"REFUSED: the bound PW2 station file is missing ({path})")
            got[name], want = sha256_file(path), PW2_SHA256
        if got[name] != want:
            raise Refused(f"REFUSED: the bound input {name} hashes to {got[name]}, not the frozen {want}; nothing is read")
    got["lakes.json"] = WSW.LAKES_JSON_SHA256
    return got


def read_pw2(root: str) -> tuple[dict, dict]:
    """R7's counted PW2 station document (R7b's byte-identical copy), sha256 pinned, and its fetch/rows configuration."""
    path = bound_paths(root)["pw2Stations"]
    doc = json.loads(read_pinned(path, PW2_SHA256, "R7b's pw2-stations.json"))
    if doc.get("protocolSha256") != R7_SHA256 or doc.get("schema") != W7.STATIONS_SCHEMA or tuple(s["id"] for s in doc["stations"]) != PW2_IDS:
        raise Refused("REFUSED: the PW2 station document is not R7's counted selection")
    cfg = W7.pw2_config(doc)
    cfg["version"] = f"{PROTOCOL_ID} PW2 stations (R7's counted selection, never fetched)"
    for lake in cfg["lakes"].values():
        lake["role"] = "R12 PW2 carrier for point extraction"
    return doc, cfg


def read_r7b_chain(path: str) -> list:
    """Read-only verification of R7b's ledger: canonical lines, seq 1..n, prev_entry_sha256 chain, one protocol, head file match."""
    refuse_symlinks(path, "R7b's ledger")
    raw = open(path, "rb").read()
    if not raw or not raw.endswith(b"\n"):
        raise Refused("REFUSED: R7b's ledger is empty or its last line is incomplete")
    ents, prev = [], PRL.GENESIS
    for i, line in enumerate(raw.split(b"\n")[:-1], start=1):
        try:
            e = json.loads(line)
        except ValueError:
            raise Refused(f"REFUSED: R7b's ledger line {i} is not JSON") from None
        if (not isinstance(e, dict) or tuple(sorted(e)) != tuple(sorted(PRL.FIELDS)) or PRL._canon(e).encode("ascii") != line
                or e["seq"] != i or e["prev_entry_sha256"] != prev or e["protocol_id"] != R7B_PROTOCOL_ID or e["protocol_sha256"] != R7B_SHA256):
            raise Refused(f"REFUSED: R7b's ledger chain does not verify at line {i}")
        ents.append(e)
        prev = sha256_bytes(line)
    try:
        head = json.load(open(os.path.join(os.path.dirname(path), f"{R7B_PROTOCOL_ID}.head.json")))
    except (OSError, ValueError):
        raise Refused("REFUSED: R7b's head file is missing or unreadable") from None
    if (head.get("seq"), head.get("entry_sha256"), head.get("protocol_id")) != (len(ents), prev, R7B_PROTOCOL_ID):
        raise Refused("REFUSED: R7b's ledger tail does not match its head file")
    return ents


def check_r7b_record(root: str) -> dict:
    """R7b (read only) must hold no fit result and no pw fetch, rows or score entry: PW2 was never fetched or read under R7b."""
    path = os.path.join(root, PRL.LEDGER_DIR, f"{R7B_PROTOCOL_ID}.jsonl")
    ents = read_r7b_chain(path)
    if any(e["status"] == PRL.COMPLETED and e["step"] == "fit" for e in ents):
        raise Refused("REFUSED: R7b's ledger holds a fit result; R12's premise (R7b never fitted) does not hold")
    if any((e.get("key") or "").startswith("fetch:pw") or e["step"] in ("rows", "score") for e in ents):
        raise Refused("REFUSED: R7b's ledger has a pw fetch, rows or score entry; R12's premise (PW2 never fetched) does not hold")
    return {"r7bEntries": len(ents), "r7bLastEntrySha256": PRL.Ledger._entry_sha(ents[-1])}


def build_rows(window: str, root: str, cfg: dict | None = None):
    """R7's build_rows (reused unchanged) on one store, read only."""
    _guard_not_h2(root)
    return W7.build_rows(window, root, cfg)


# ------------------------------------------------------------------------------------------------------------- the R12 fit
def store_gap(acc: dict) -> str | None:
    """R7's zero-gap rule on CAL+H1 (missing/incomplete cycles, then the truth gap). Returns the reason, or None."""
    gaps = acc["missingCycles"] + acc["incompleteCycles"]
    if gaps:
        return f"{gaps} planned CAL+H1 cycles missing or incomplete"
    why = WSW.truth_gap(acc)
    return f"CAL+H1 truth gap: {why}" if why else None


def fit_methods(rows: list[dict], acc: dict) -> dict:
    """CAL+H1 rows -> G-QM and D-BC, each INDEPENDENTLY. R7's zero-gap rule and CAL+H1 row guard refuse the whole fit (they concern
    the data, not one method). A method below its minimum is NOT_FITTED with its count; it never blocks the other method."""
    why = store_gap(acc)
    if why:
        raise Refused(f"REFUSED: {why}; nothing is fitted on a gappy CAL+H1")
    WSW.guard_fit_rows(rows)
    g = [(r["fcGust"], W7.gust_truth(r)) for r in rows if r.get("obsSpeed") is not None and r.get("fcGust") is not None]
    d = [(r["fcDir"], r["obsDir"]) for r in rows if r.get("obsSpeed") is not None and r.get("fcSpeed") is not None
         and r["obsSpeed"] >= W7.DIR_MIN_SPEED and r["fcSpeed"] >= W7.DIR_MIN_SPEED and r.get("obsDir") is not None and r.get("fcDir") is not None]
    if len(g) >= GQM_MIN_ROWS:
        gqm = dict(WSW.fit_qm(g), status=FITTED, minimumRows=GQM_MIN_ROWS)
    else:
        gqm = {"status": NOT_FITTED, "n": len(g), "minimumRows": GQM_MIN_ROWS,
               "reason": f"{len(g)} CAL+H1 gust pairs < {GQM_MIN_ROWS}; G-QM not fitted"}
    if len(d) >= DBC_MIN_ROWS:
        bias, rlen = W7.circular_mean_bias(d)
        dbc = {"status": FITTED, "biasDeg": round(bias, 4), "meanResultantLength": round(rlen, 4), "n": len(d), "minimumRows": DBC_MIN_ROWS}
    else:
        dbc = {"status": NOT_FITTED, "n": len(d), "minimumRows": DBC_MIN_ROWS,
               "reason": f"{len(d)} CAL+H1 direction pairs < {DBC_MIN_ROWS}; D-BC not fitted"}
    return {"gqm": gqm, "dbc": dbc}


def fit_summary(fit: dict) -> dict:
    g, d = fit["gqm"], fit["dbc"]
    out = {"G-QM": {k: g.get(k) for k in ("status", "n", "minimumRows", "reason")},
           "D-BC": {k: d.get(k) for k in ("status", "n", "minimumRows", "reason", "biasDeg", "meanResultantLength")}}
    if g["status"] == FITTED:
        out["G-QM"]["topKnot"] = g["knots"][-1]
    return {m: {k: v for k, v in s.items() if v is not None} for m, s in out.items()}


# ---------------------------------------------------------------------------------------------------------------- scoring
_W7_BOOTSTRAP = W7.bootstrap
IDENTITY_QM = {"knots": [[0.0, 0.0]]}               # placeholder only; never reported (a NOT_FITTED method has no metrics)


def bootstrap(scored: list[dict], fit: dict, n: int = BOOT_N, seed: int = BOOT_SEED) -> dict:
    """R7's block bootstrap with R12's seed."""
    return _W7_BOOTSTRAP(scored, fit, n, seed)


def _effective(fit: dict) -> dict:
    """The fit R7's score() reads. A NOT_FITTED method gets a neutral placeholder so R7's code runs unchanged; its metrics and
    outcome are replaced by NOT_FITTED afterwards. The resample draws depend only on the blocks and the seed, so the other parts'
    numbers are the same whether or not a method was fitted."""
    g, d = fit["gqm"], fit["dbc"]
    return {"gqm": g if g.get("status") == FITTED else IDENTITY_QM, "dbc": {"biasDeg": d["biasDeg"] if d.get("status") == FITTED else 0.0}}


def score(rows: list[dict], fit: dict, acc: dict, smoke: dict, boot_n: int = BOOT_N) -> dict:
    """R7's score (metrics, gates, decisions, precedence) with R12's seed; a NOT_FITTED method's part is NOT_FITTED (first in the
    precedence) and carries no metric for that method. G0, D0 and Part F are always scored."""
    with _patched(W7, bootstrap=bootstrap):
        res = W7.score(rows, _effective(fit), acc, smoke, boot_n)
    res["fitStatus"] = {"G-QM": fit["gqm"].get("status"), "D-BC": fit["dbc"].get("status")}
    if fit["gqm"].get("status") != FITTED:
        why = fit["gqm"].get("reason")
        res["G"]["metrics"]["G-QM"] = {"status": NOT_FITTED, "reason": why}
        res["G"].update({"outcome": NOT_FITTED, "why": why})
        o = res["outcome"]["G"]
        o["G-QM"] = NOT_FITTED
        o["rubricDim3Gate"]["G-QM"] = o["rubricDim3Credit"]["G-QM"] = None
        if "bootstrap" in res:
            res["bootstrap"]["G"] = {"status": NOT_FITTED}
    if fit["dbc"].get("status") != FITTED:
        why = fit["dbc"].get("reason")
        res["D"]["metrics"]["D-BC"] = {"status": NOT_FITTED, "reason": why}
        res["D"].update({"outcome": NOT_FITTED, "why": why})
        o = res["outcome"]["D"]
        o["D-BC"] = NOT_FITTED
        o["rubricDim2Credit"]["D-BC"] = None
        if "bootstrap" in res:
            res["bootstrap"]["D"] = {"status": NOT_FITTED}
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


def guard_r12_out(out: str) -> str:
    """R12 writes only under <root>/wsw-2026-12-14-r12, never inside the R6, R7, R7b, R8, R9, R10 or R11 run folders."""
    real = os.path.realpath(out)
    if os.path.basename(real) != OUT_NAME or set(Path(real).parts[:-1]) & FOREIGN_RUN_FOLDERS:
        raise Refused(f"REFUSED: --out must be the research folder's {OUT_NAME}, outside the R6/R7/R7b/R8/R9/R10/R11 folders (got {out})")
    _guard_not_h2(real)
    return out


def began(led, step: str, key: str) -> bool:
    return any(e["step"] == step and e["key"] == key and e["status"] == PRL.STARTED for e in led.entries())


def completed(led, key: str) -> list:
    return [e for e in led.entries() if e["key"] == key and e["status"] == PRL.COMPLETED]


def code_identity() -> dict:
    out = W7.code_identity()                        # R7's: its runnerSha256 is R7's file
    out["r7RunnerSha256"] = out.pop("runnerSha256")
    out["r7bRunnerSha256"] = sha256_file(os.path.abspath(W7B.__file__))
    out["runnerSha256"] = sha256_file(os.path.abspath(__file__))
    return out


def runner_files() -> dict:
    return {"runner": Path(os.path.abspath(__file__)), "r7Runner": Path(os.path.abspath(W7.__file__)),
            "r7bRunner": Path(os.path.abspath(W7B.__file__)), "r6Runner": Path(os.path.abspath(WSW.__file__)), "ledgerModule": Path(PRL.__file__)}


def fit_input_files(root: str) -> dict:
    p = bound_paths(root)
    return dict({"calH1Store": Path(p["calH1Store"]), "pw2Stations": Path(p["pw2Stations"]), "lakes.json": Path(WSW.LAKES_JSON)},
                **runner_files())


def input_files(root: str, out: str) -> dict:
    """What rows:pw reads (score re-checks them)."""
    s = store_root(out, "pw")
    return dict({"nbm": Path(s, "nbm"), "metar": Path(s, "metar"), "grids": Path(s, "grids"), "stations": Path(bound_paths(root)["pw2Stations"]),
                 "qmdSmoke": Path(out, "pw", W7.SMOKE_FILE), "lakes.json": Path(WSW.LAKES_JSON),
                 "windRuntime": Path(W7.WIND_RUNTIME, "sector_wind")}, **runner_files())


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
    """R6-R11 sequence: begin -> start posted and confirmed -> compute -> complete -> result posted and confirmed."""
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
    """A 'Run result:' must be posted AND confirmed (RESULT_CONFIRMED) before the steps that use it."""
    if not any(e["step"] == step and e["key"] == key and e["status"] == PRL.RESULT_CONFIRMED for e in led.entries()):
        raise Refused(f"REFUSED: the 'Run result:' for {key} is not confirmed on #51; post it once, then run "
                      f"`confirm-result --step {step} --window {window}` first")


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


def guard_pw_stations(led) -> tuple[dict, dict]:
    return read_pw2(str(led.root))


guard_smoke = W7B.guard_smoke                       # fetch:pw:smoke COMPLETED and its qmd-smoke.json unchanged
guard_projection = W7.guard_projection              # the 55 GB stop before any monthly pw fetch


def guard_pw_fetched(led) -> None:
    """rows needs every fetch:pw key COMPLETED and none open (no started attempt without an end)."""
    missing = [k for k in ledger_keys()["fetch"] if not completed(led, k)]
    if missing:
        raise Refused(f"REFUSED: fetch keys not COMPLETED: {missing}; rows reads a fully fetched PW store only")


# ------------------------------------------------------------------------------------------------------------- fetch (R7's)
def do_fetch(window: str, out: str, pairs, budget, with_pw15: bool, min_free_gb: float = WSW.DEFAULT_MIN_FREE_GB, opener=None,
             cfg: dict | None = None) -> dict:
    """R7's do_fetch (budgeted, host-checked, skips complete cycles) with the PW2 configuration; objects are labelled with R12's id."""
    if window != "pw":
        raise Refused("REFUSED: R12 fetches nothing for CAL+H1 (R7b's repaired store is reused read only)")
    if cfg is None:
        raise Refused("REFUSED: R12's fetch needs the PW2 station configuration")
    with _patched(W7, PROTOCOL_ID=PROTOCOL_ID):
        return W7.do_fetch("pw", out, pairs, budget, with_pw15, min_free_gb, opener, cfg)


def not_complete_keys(store: str, pairs, cfg: dict) -> list[str]:
    """R7b's check (store metadata only), indirected for tests."""
    return W7B.not_complete_keys(store, pairs, cfg)


def smoke_document(store: str, cfg: dict, pairs, res: dict, psha: str) -> dict:
    doc = W7.smoke_document(store, cfg, pairs, res, psha)
    doc.update({"schema": "sector-wind-wsw-r12-qmd-smoke-v1", "protocolId": PROTOCOL_ID})
    return doc


# ---------------------------------------------------------------------------------------------------------------------- CLI
def _budget(led, window: str):
    return WSW.Budget(os.path.join(str(led.dir), f"{PROTOCOL_ID}.budget-{window}.json"))


def guard_pw_store(out: str) -> str:
    """The PW store path, checked: no symlink at or anywhere under <out>/pw (if it exists), and its real path stays under --out."""
    pw = os.path.join(out, "pw")
    if os.path.lexists(pw):
        refuse_symlinks(pw, "the PW folder")
    sroot = store_root(out, "pw")
    rout, rs = os.path.realpath(out), os.path.realpath(sroot)
    if os.path.commonpath([rout, rs]) != rout:
        raise Refused(f"REFUSED: the PW store {sroot} resolves outside --out ({rs})")
    return sroot


def _cmd_fetch(a, psha, led) -> int:
    if a.window != "pw":
        raise Refused("REFUSED: R12 has no CAL+H1 fetch: CAL+H1 is R7b's repaired store, reused read only and bound by hash")
    if not a.month:
        raise Refused("REFUSED: fetch needs --month (smoke or YYYY-MM of the past window)")
    key = key_for("fetch", "pw", a.month)
    guard_busy_minute()
    cfg = guard_pw_stations(led)[1]
    guard_fit_sha(led, a.out, a.fit_sha)
    guard_confirmed(led, "fit", "fit:cal_h1", "cal_h1")
    smoke, with_pw15 = a.month == "smoke", False
    if smoke:
        if os.path.exists(os.path.join(a.out, "pw", W7.SMOKE_FILE)):
            raise Refused(f"REFUSED: {W7.SMOKE_FILE} already exists; the smoke result is never overwritten")
        with_pw15 = True
    else:
        sm = guard_smoke(led, a.out)
        guard_projection(sm)
        with_pw15 = bool(sm.get("qmdProbServed"))
    if began(led, "rows", "rows:pw"):
        raise Refused("REFUSED: the inputs of this window are fixed (rows has begun); no further fetch")
    pairs = month_pairs("pw", a.month)
    sroot = guard_pw_store(a.out)                   # before begin: no symlink at or under <out>/pw, the store stays under --out
    free = WSW.guard_free_space(a.out, a.min_free_gb)
    led.begin("fetch", key, {"window": "pw", "month": a.month, "pairs": len(pairs), "withPw15": with_pw15})
    try:
        res = do_fetch("pw", a.out, pairs, _budget(led, "pw"), with_pw15, a.min_free_gb, cfg=cfg)
        outputs = None
        if smoke:
            doc = smoke_document(sroot, cfg, pairs, res, psha)
            p = os.path.join(a.out, "pw", W7.SMOKE_FILE)
            WSW._write_once(p, doc)
            outputs = {"qmdSmoke": Path(p)}
            res["smoke"] = {k: doc.get(k) for k in ("qmdProbServed", "pw15FieldsPerLead", "thresholdsFoundMS", "projectedWindowBytes")}
        bad = [] if smoke else not_complete_keys(sroot, pairs, cfg)
    except BaseException as e:
        led.abort_before_result("fetch", key, f"{type(e).__name__}: {e}"[:300])   # an exception exit: never counted as a retry
        raise
    if bad:
        prior = sum(1 for e in led.entries() if e["step"] == "fetch" and e["key"] == key and e["status"] == PRL.ABORTED
                    and CYCLES_FAILED.match(str(e.get("reason") or "")))
        if prior < FETCH_RETRIES:
            led.abort_before_result("fetch", key, f"{len(bad)} cycles failed; re-run")
            print(json.dumps(dict(res, notComplete=bad[:50]), indent=1))
            raise Refused(f"REFUSED: {len(bad)} cycles failed in {key}; re-run the same fetch command "
                          f"(stored complete cycles are kept; retry {prior + 1} of {FETCH_RETRIES})")
        p = os.path.join(a.out, "pw", f"fetch-failures-{a.month}.json")
        WSW._write_once(p, {"key": key, "cyclesNotComplete": len(bad), "keys": bad, "afterRetries": FETCH_RETRIES,
                            "rule": "R7's rules decide: rows/score charge PW gaps as INCOMPLETE"})
        outputs = dict(outputs or {}, failures=Path(p))
    led.complete("fetch", key, outputs)
    res.update({"freeGbBefore": round(free, 1), "key": key, "cyclesStillNotComplete": len(bad)})
    print(json.dumps(res, indent=1))
    return 0


def _cmd_fit(a, psha, led) -> int:
    root = str(led.root)
    hashes = verify_binding(root)                   # before anything is read, bound or begun
    read_pw2(root)
    r7b = check_r7b_record(root)
    src = bound_paths(root)["calH1Store"]
    if os.path.lexists(os.path.join(a.out, FIT_FILE)):
        raise Refused(f"REFUSED: {FIT_FILE} already exists in --out; fit not begun (the fit key is not spent)")
    # Every deterministic check of compute runs here first: a refusal after the public Run start would make R12 terminal (as R7b).
    # The result is discarded; nothing is written or reported before the Run start.
    rows, acc = build_rows("cal_h1", src)
    try:
        fit_methods(rows, acc)                      # R7's zero-gap rule, guard_fit_rows, fit_qm, circular_mean_bias
    except Refused as e:
        raise Refused(f"{e.msg}; fit not begun (the fit key is not spent)") from None
    except (ArithmeticError, ValueError, KeyError, TypeError, IndexError) as e:
        raise Refused(f"REFUSED: the fit cannot be computed on the bound store ({type(e).__name__}: {e}); fit not begun "
                      "(the fit key is not spent)") from None
    del rows
    code_identity()                                 # recorded in the fit file; any error here also comes before begin
    files = fit_input_files(root)
    led.bind_inputs("fit", "fit:cal_h1", files)
    entry, run = result_step(led, "fit", "fit:cal_h1", {"source": "R7b's repaired CAL+H1 store (read only)", "bindings": hashes, "r7b": r7b},
                             files, lambda run: compute_fit(root, a.out, hashes, psha, run))
    print(f"fit sha256 {entry['outputs']['fit']} (run {run}, counted {entry['counted']}). Post it on Sector_Ops #51 before any PW fetch.")
    return 0


def compute_fit(root: str, out: str, hashes: dict, psha: str, run: int) -> tuple[dict, dict]:
    """fit:cal_h1's compute: rows from the bound store, re-verify the binding, fit each method independently, and only then write
    the fit file. The file is deterministic (no run number, no time), so an identical leftover of a failed attempt is accepted. It
    records the code identity (runners, ledger module, sector_wind runtime tree hash, git commit), so a runtime change between fit
    and rows is visible (rows binds the runtime tree too)."""
    fit_path = os.path.join(out, FIT_FILE)
    src = bound_paths(root)["calH1Store"]
    rows, acc = build_rows("cal_h1", src)
    try:                                            # the bound inputs did not change while they were read
        again = verify_binding(root)
    except Refused as e:
        raise Refused(f"REFUSED: a bound input changed while it was read ({e.msg})") from None
    if again != hashes:
        raise Refused("REFUSED: a bound input changed while it was read")
    fit = fit_methods(rows, acc)
    fit.update({"schema": "sector-wind-wsw-r12-fit-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS,
                "window": "CAL+H1 synoptic inits 2026-05-06T00Z..2026-10-06T18Z, all leads 1/3/6/12/18 valid before 2026-10-07, 8 frozen "
                          "stations (R7b's adopted and repaired store, read only)",
                "bindings": hashes, "accounting": acc, "code": code_identity(),
                "minimumRows": {"G-QM": GQM_MIN_ROWS, "D-BC": DBC_MIN_ROWS},
                "independence": "each method is fitted or NOT_FITTED on its own count; NOT_FITTED never blocks the other method or Part F"})
    body = _json_body(fit)
    summary = dict(fit_summary(fit), runNumber=run)
    write_or_same(fit_path, body)
    return {"fit": Path(fit_path)}, summary


def _cmd_rows(a, psha, led) -> int:
    root = str(led.root)
    cfg = guard_pw_stations(led)[1]
    _, fsha = guard_fit_sha(led, a.out, a.fit_sha)
    guard_confirmed(led, "fit", "fit:cal_h1", "cal_h1")
    guard_smoke(led, a.out)
    guard_pw_fetched(led)
    key = key_for("rows", "pw")
    sroot = guard_pw_store(a.out)
    refuse_symlinks(sroot, "the PW store")
    if not os.path.isdir(sroot):
        raise Refused(f"REFUSED: the PW store {sroot} is missing; rows not begun")
    for name in ("rows.jsonl", "accounting.json"):  # compute writes them; a leftover could only refuse after the Run start
        if os.path.lexists(os.path.join(a.out, "pw", name)):
            raise Refused(f"REFUSED: pw/{name} already exists in --out; rows not begun (the rows key is not spent)")
    files = input_files(root, a.out)
    led.bind_inputs("rows", key, files)
    entry, run = result_step(led, "rows", key, {"fitSha256": fsha, "window": "pw"}, files,
                             lambda run: compute_rows(sroot, a.out, cfg, run))
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], **entry["outputs"]}, indent=1))
    return 0


def compute_rows(sroot: str, out: str, cfg: dict, run: int) -> tuple[dict, dict]:
    """rows:pw's compute: both outputs are built first and written back to back at the end. They are deterministic (no run number,
    no time), so identical files left by an attempt that failed while writing them are accepted."""
    rows_path, acc_path = os.path.join(out, "pw", "rows.jsonl"), os.path.join(out, "pw", "accounting.json")
    refuse_symlinks(sroot, "the PW store")
    rows, acc = build_rows("pw", sroot, cfg)
    rows_body = "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows).encode()
    acc_body = _json_body(acc)
    summary = {k: v for k, v in acc.items() if not k.endswith("Keys") and k not in ("obsMissingByStation", "missingObsDays")}
    summary.update({"missingObsDays": len(acc["missingObsDays"]), "runNumber": run})
    write_or_same(rows_path, rows_body)
    write_or_same(acc_path, acc_body)
    return {"rows": Path(rows_path), "accounting": Path(acc_path)}, summary


def _cmd_score(a, psha, led) -> int:
    root = str(led.root)
    guard_pw_stations(led)
    fit, fsha = guard_fit_sha(led, a.out, a.fit_sha)
    guard_confirmed(led, "fit", "fit:cal_h1", "cal_h1")
    guard_confirmed(led, "rows", "rows:pw", "pw")
    smoke = guard_smoke(led, a.out)
    rkey, key = key_for("rows", "pw"), key_for("score", "pw")
    try:
        rows_entry = led.require("rows", rkey)
    except PRL.LedgerRefusal as e:
        raise Refused(f"REFUSED: no counted rows for this window ({e})")
    refuse_symlinks(store_root(a.out, "pw"), "the PW store")
    ihash = led.check_inputs("rows", rkey, input_files(root, a.out))
    raw = {}
    for name in ("rows", "accounting"):
        path = os.path.join(a.out, "pw", "rows.jsonl" if name == "rows" else "accounting.json")
        try:
            raw[name] = read_pinned(path, rows_entry["outputs"][name], f"pw/{os.path.basename(path)}")
        except Refused:
            raise Refused(f"REFUSED: {os.path.basename(path)} differs from the counted rows entry") from None
    res_path = os.path.join(a.out, "pw", RESULT_FILE)
    # Deterministic checks of compute, before begin (the score itself is computed only after the public Run start).
    if os.path.lexists(res_path):
        raise Refused("REFUSED: a result is already recorded in --out; score not begun (the score key is not spent)")
    try:
        rows = [json.loads(l) for l in raw["rows"].decode().splitlines() if l.strip()]
        acc = json.loads(raw["accounting"])
    except ValueError as e:
        raise Refused(f"REFUSED: the counted rows or accounting do not parse ({e}); score not begun") from None
    if not isinstance(acc, dict) or any(not isinstance(r, dict) for r in rows):
        raise Refused("REFUSED: the counted rows or accounting are not the rows step's documents; score not begun")
    for m in ("gqm", "dbc"):
        if not isinstance(fit.get(m), dict) or fit[m].get("status") not in (FITTED, NOT_FITTED):
            raise Refused(f"REFUSED: the counted fit has no {m} status; score not begun")
    code, anchor = code_identity(), led.anchor()
    inputs = {"fit": fsha, "rows": rows_entry["outputs"]["rows"], "accounting": rows_entry["outputs"]["accounting"], "qmdSmoke": ihash["qmdSmoke"]}

    def compute(run):
        if os.path.exists(res_path):
            raise Refused("REFUSED: a result is already recorded in --out")
        res = score(rows, fit, acc, smoke)
        res.update({"schema": "sector-wind-wsw-r12-result-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "fitSha256": fsha,
                    "rowsSha256": inputs["rows"], "accountingSha256": inputs["accounting"], "inputHashes": ihash, "ledgerAnchor": anchor,
                    "code": code, "runNumber": run, "window": "pw", "scoredAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}",
                    "countedBy": "the ledger's COMPLETED entry for this key (see the 'Run result:' comment on #51)",
                    "h2": "R12 has no H2 step; H2 stays sealed until 2027-01-01",
                    "admission": "none: evidence only; any score or evidence change goes through refresh_wind_score.py (HELD) and Michael"})
        WSW._write_once(res_path, res)
        return {"result": Path(res_path)}, {"outcome": res["outcome"], "fitStatus": res["fitStatus"], "runNumber": run}
    entry, run = result_step(led, "score", key, {"fitSha256": fsha, "window": "pw"}, inputs, compute)
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], "result": entry["result"]}, indent=1))
    return 0


def plan(window: str) -> dict:
    if window != "pw":
        raise Refused("REFUSED: R12 fetches nothing for CAL+H1 (R7b's repaired store is reused read only); plan is for pw")
    p = W7.all_pairs("pw")
    return {"window": "pw", "initLeadPairs": len(p), "plannedRows": len(p) * len(PW2_IDS),
            "byLead": {l: sum(1 for _, x in p if x == l) for l in W7.LEADS}, "obsDays": len(WSW.obs_days("pw", p)),
            "fetchKeys": ledger_keys()["fetch"], "budgetBytes": WSW.BUDGET_BYTES}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    ap.add_argument("cmd", choices=("verify", "anchor", "plan", "fit", "fetch", "rows", "score", "confirm-result", "audit"))
    ap.add_argument("--window", choices=WINDOWS)
    ap.add_argument("--step", choices=("fit", "rows", "score"), help="confirm-result: the result step")
    ap.add_argument("--out", help=f"output folder: the research folder's {OUT_NAME}")
    ap.add_argument("--fit-sha", help="pw: the counted fit's sha256 (ledger), also posted on Sector_Ops #51")
    ap.add_argument("--month", help="fetch: 'smoke' or YYYY-MM of the past window")
    ap.add_argument("--min-free-gb", type=float, default=WSW.DEFAULT_MIN_FREE_GB, help="fetch: refuse below this free space")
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
        a.out = guard_r12_out(WSW.guard_out(a.out, led))
        guard_clock(led)
        if a.cmd == "fit":
            return _cmd_fit(a, psha, led)
        if not a.window:
            raise Refused(f"REFUSED: {a.cmd} needs --window")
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
