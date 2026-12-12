#!/usr/bin/env python3
"""Recovery runner for protocol WSW-2026-12-12-R7b: R7's gust / direction / pW15-flag study (WSW-2026-12-11-R7) under a new id.

R7 can never fit: its fit:cal_h1 refused on one transient incomplete cycle (init 2026-09-29 12Z) after its inputs were bound and its
Sep fetch key COMPLETED (protocol section `recovery`). R7b keeps R7's rules verbatim and reuses R7's runner by import
(tools/research/wind_gust_direction_flag.py, unchanged): pairs, ingest, rows, fit, scoring and the smoke projection guard are R7's
code. What is new here:
  adopt   key adopt:r7 (result step): verify R7's ledger record (counted select:pw entry, six CAL months COMPLETED, no fit/rows/score
          result, no pw fetch), copy R7's counted pw2-stations.json and R7's CAL+H1 store (source tree hashes pinned) into the R7b out
          folder. No re-selection, no network.
  fetch   --window cal_h1 --month repair: re-download only missing/incomplete CAL+H1 cycles (and missing observation days);
          fetch --window pw --month smoke|2025-01..05 as R7. Repair and PW months follow R8's retry rule: failed cycles abort the run
          resumably for 2 re-runs, then it completes with a write-once failures file.
  fit     refuses before binding or beginning unless adopt:r7 is counted and fetch:cal_h1:repair COMPLETED; R7's zero-gap rule stays.
Everything is labelled INTERNAL_EXPERIMENTAL / NOT_FOR_CUSTOMERS; nothing is admitted to any score; R7b has no H2 step.

    verify | anchor | plan --window W | adopt --out O | fetch --window W --month M | fit --out O | rows/score --window pw --fit-sha S
    confirm-result --step S --window W | audit
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import protocol_run_ledger as PRL  # noqa: E402
import wind_gust_direction_flag as W7  # noqa: E402  (R7 runner, reused by import; never modified)

WSW = W7.WSW
Refused = W7.Refused
sha256_bytes, sha256_file = W7.sha256_bytes, W7.sha256_file

REPO = W7.REPO
PROTOCOL = os.path.join(REPO, "docs", "brains", "wind-strong-wind", "WSW-2026-12-12-R7b.protocol.json")
REGISTERED_SHA256 = "7f1476b87edcd61681d1fe8bead5f3377ceaf6f90b0931d137e6baf932ced67a"
PROTOCOL_ID = "WSW-2026-12-12-R7b"
RESULT_STEPS = frozenset({"adopt", "fit", "rows", "score"})
WINDOWS = W7.WINDOWS
FETCH_MONTHS = {"cal_h1": ("repair",), "pw": W7.FETCH_MONTHS["pw"]}
FETCH_RETRIES = 2                        # R8 rule: re-runs allowed for a fetch with failed cycles before it completes with its failures recorded
OUT_NAME = "wsw-2026-12-12-r7b"
FOREIGN_RUN_FOLDERS = {"wsw-2026-11-25-r6", "wsw-2026-12-11-r7", "wsw-2026-12-12-r8"}
FIT_FILE = "wsw-r7b-fit.json"
ADOPT_FILE = "adopt.json"
LABELS = W7.LABELS
UTC = dt.timezone.utc
WAIT_SECONDS, WAIT_LIMIT_SECONDS = 30, 6 * 3600

# recovery.pins (the R7 record; values read from R7's ledger at registration, no data values)
R7_PROTOCOL_ID, R7_SHA256 = W7.PROTOCOL_ID, "55ba9f07d5888040ec2cf94314d833a0881f002d50a1e769658ff9fdbee6ff8e"
R7_SELECT_SEQ = 5
R7_SELECT_ENTRY_SHA256 = "58f410415c4ab981ba2c3018dd971417e52a898119c22bf05c1e3952bb73711b"
PW2_SHA256 = "3c5361cd348ed2e89fce5a9cba67715a2dd93c8b9943df16570729976e24c3bf"
PW2_IDS = ("RNC", "BHC", "0A9", "PVE", "48A", "DBN", "AUB", "NJW")
CAL_NBM_TREE = "46b4e0eeefefb11e71b54409789e9f7cd34432b646d7d6ba64437ee50bd97237"
CAL_METAR_TREE = "93d0ae181308c6060c378d11df12d0a377fd6aed185a92d9727521a09178ce91"
R7_CAL_MONTHS = tuple(f"fetch:cal_h1:{m}" for m in W7.FETCH_MONTHS["cal_h1"])
R7_LAST_SEQ = 26                         # recovery.event.ledger: R7's ledger ends at seq 26 (fit ABORTED_BEFORE_RESULT) and must not grow
R7_LAST_ENTRY_SHA256 = "21526b277305c8fb7cd313d7f223a7f18fd9153f6520127c73c883c5b9847363"
HUMAN_REVIEW_ID = re.compile(r"^[0-9]{1,20}$")


def check_human_review(comment_id) -> str:
    """protocol oneShot rule: the #51 human review recording R7b as R7's revised protocol (a string check; the #51 comment is the control)."""
    cid = str(comment_id or "").strip()
    if not HUMAN_REVIEW_ID.match(cid):
        raise Refused("REFUSED: needs --human-review-comment-id: the id (digits) of the Sector_Ops #51 human review comment that records "
                      f"{PROTOCOL_ID} (sha256 {REGISTERED_SHA256}) as the revised protocol of {R7_PROTOCOL_ID}")
    return cid


def _utcnow() -> dt.datetime:
    return dt.datetime.now(UTC)


def load_protocol(path: str = PROTOCOL) -> tuple[dict, str]:
    raw = open(path, "rb").read()
    got = sha256_bytes(raw)
    if got != REGISTERED_SHA256:
        raise Refused(f"REFUSED: protocol sha256 {got} is not the registered {REGISTERED_SHA256}")
    side = path + ".sha256"
    if os.path.exists(side) and open(side).read().split()[0].strip() != got:
        raise Refused("REFUSED: protocol sidecar disagrees with the registered sha256")
    return json.loads(raw), got


def ledger_keys() -> dict:
    return {"adopt": ["adopt:r7"], "fit": ["fit:cal_h1"], "fetch": [f"fetch:{w}:{m}" for w in WINDOWS for m in FETCH_MONTHS[w]],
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
    if es and _utcnow() < WSW._utc_of(es[-1]):
        raise Refused(f"REFUSED: the system clock is earlier than the newest ledger entry {es[-1]['utc']}")


def guard_busy_minute() -> None:
    m = _utcnow().minute
    if m >= W7.BUSY_FROM_MINUTE:
        raise Refused(f"REFUSED: minute :{m:02d} UTC; a fetch starts only between :00 and :35 (Pulse busy minutes :40-:59)")


def guard_r7b_out(out: str) -> str:
    """R7b writes only under <root>/wsw-2026-12-12-r7b, never inside the R6, R7 or R8 run folders."""
    real = os.path.realpath(out)
    if os.path.basename(real) != OUT_NAME or set(Path(real).parts[:-1]) & FOREIGN_RUN_FOLDERS:
        raise Refused(f"REFUSED: --out must be the research folder's {OUT_NAME} (got {out})")
    return out


def began(led, step: str, key: str) -> bool:
    return any(e["step"] == step and e["key"] == key and e["status"] == PRL.STARTED for e in led.entries())


def completed(led, key: str) -> list:
    return [e for e in led.entries() if e["key"] == key and e["status"] == PRL.COMPLETED]


def code_identity() -> dict:
    out = W7.code_identity()
    out.update({"runnerSha256": sha256_file(os.path.abspath(__file__)), "r7RunnerSha256": sha256_file(os.path.abspath(W7.__file__))})
    return out


def input_files(store_root: str, out: str) -> dict:
    files = W7.input_files(store_root, out)          # R7's set (its 'runner' is R7's file), plus this runner
    files["r7Runner"] = files.pop("runner")
    files["runner"] = Path(os.path.abspath(__file__))
    return files


# ------------------------------------------------------------------------------------------------------------- #51 records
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
    print(f"  gh api repos/{PRL.ANCHOR_REPO}/issues/{PRL.ANCHOR_ISSUE}/comments -F body=@'{p}'", flush=True)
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


# ------------------------------------------------------------------------------------------------------------------- adopt
def check_r7_record(r7_ledger: str) -> dict:
    """recovery.adopt: R7's ledger (read only) must hold the pinned counted select:pw entry, the six CAL months COMPLETED, no fit / rows /
    score result and no pw fetch; its whole hash chain and head file verify and it ends at the pinned last entry (it has not grown).
    Read only: R7's ledger and lock are never opened for writing. Returns a summary for adopt.json."""
    ents = read_r7_chain(r7_ledger)
    if not ents or ents[0].get("protocol_sha256") != R7_SHA256 or ents[0].get("protocol_id") != R7_PROTOCOL_ID:
        raise Refused("REFUSED: the R7 ledger is not WSW-2026-12-11-R7 at its registered sha256")
    if len(ents) != R7_LAST_SEQ or PRL.Ledger._entry_sha(ents[-1]) != R7_LAST_ENTRY_SHA256:
        raise Refused(f"REFUSED: R7's ledger has {len(ents)} entries ending at {PRL.Ledger._entry_sha(ents[-1])}, not the pinned seq "
                      f"{R7_LAST_SEQ} entry {R7_LAST_ENTRY_SHA256} (it grew or changed)")
    sel = next((e for e in ents if e.get("seq") == R7_SELECT_SEQ), None)
    if (sel is None or sel["step"] != "select" or sel["key"] != "select:pw" or sel["status"] != PRL.COMPLETED or sel.get("counted") is not True
            or (sel.get("outputs") or {}).get("stations") != PW2_SHA256 or PRL.Ledger._entry_sha(sel) != R7_SELECT_ENTRY_SHA256):
        raise Refused("REFUSED: R7's ledger does not hold the pinned counted select:pw entry")
    done = {e["key"] for e in ents if e["status"] == PRL.COMPLETED}
    missing = [k for k in R7_CAL_MONTHS if k not in done]
    if missing:
        raise Refused(f"REFUSED: R7's CAL months not COMPLETED: {missing}")
    if any(e["status"] == PRL.COMPLETED and e["step"] in ("fit", "rows", "score") for e in ents):
        raise Refused("REFUSED: R7's ledger holds a fit, rows or score result; R7b's recovery premise does not hold")
    if any((e.get("key") or "").startswith("fetch:pw") for e in ents):
        raise Refused("REFUSED: R7's ledger has a pw fetch entry; R7b's recovery premise (no PW2 value fetched) does not hold")
    return {"r7Entries": len(ents), "r7SelectEntrySha256": R7_SELECT_ENTRY_SHA256, "r7CalMonthsCompleted": list(R7_CAL_MONTHS),
            "r7LastEntrySha256": PRL.Ledger._entry_sha(ents[-1])}


def read_r7_chain(r7_ledger: str) -> list:
    """Read-only verification of R7's whole ledger: canonical lines, seq 1..n, prev_entry_sha256 chain, one protocol, head file match."""
    raw = open(r7_ledger, "rb").read()
    if not raw or not raw.endswith(b"\n"):
        raise Refused("REFUSED: R7's ledger is empty or its last line is incomplete")
    ents, prev = [], PRL.GENESIS
    for i, line in enumerate(raw.split(b"\n")[:-1], start=1):
        try:
            e = json.loads(line)
        except ValueError:
            raise Refused(f"REFUSED: R7's ledger line {i} is not JSON") from None
        if (not isinstance(e, dict) or tuple(sorted(e)) != tuple(sorted(PRL.FIELDS)) or PRL._canon(e).encode("ascii") != line
                or e["seq"] != i or e["prev_entry_sha256"] != prev or e["protocol_id"] != R7_PROTOCOL_ID or e["protocol_sha256"] != R7_SHA256):
            raise Refused(f"REFUSED: R7's ledger chain does not verify at line {i}")
        ents.append(e)
        prev = sha256_bytes(line)
    head_path = os.path.join(os.path.dirname(r7_ledger), f"{R7_PROTOCOL_ID}.head.json")
    try:
        head = json.load(open(head_path))
    except (OSError, ValueError):
        raise Refused(f"REFUSED: R7's head file {head_path} is missing or unreadable") from None
    if (head.get("seq"), head.get("entry_sha256"), head.get("protocol_id")) != (len(ents), prev, R7_PROTOCOL_ID):
        raise Refused("REFUSED: R7's ledger tail does not match its head file")
    return ents


def check_pw2_file(path: str) -> dict:
    if sha256_file(path) != PW2_SHA256:
        raise Refused(f"REFUSED: {path} is not R7's counted pw2-stations.json ({PW2_SHA256})")
    doc = json.load(open(path))
    if doc.get("protocolSha256") != R7_SHA256 or doc.get("schema") != W7.STATIONS_SCHEMA or tuple(s["id"] for s in doc["stations"]) != PW2_IDS:
        raise Refused("REFUSED: the PW2 document is not R7's counted selection")
    return doc


def check_source_store(src: str) -> None:
    for sub, want in (("nbm", CAL_NBM_TREE), ("metar", CAL_METAR_TREE)):
        got = PRL.sha256_tree(os.path.join(src, sub))
        if got != want:
            raise Refused(f"REFUSED: R7's CAL+H1 store {sub}/ tree {got} is not the one R7's fit bound ({want})")


def copy_store(src: str, dst: str) -> dict:
    """A real copy (never a hard link: the repair rewrites cycle objects in place). Refuses an existing destination; re-hashes the copy."""
    if os.path.exists(dst):
        raise Refused(f"REFUSED: {dst} already exists; the adopted store is copied once")
    shutil.copytree(src, dst, copy_function=shutil.copy2)
    for sub, want in (("nbm", CAL_NBM_TREE), ("metar", CAL_METAR_TREE)):
        if PRL.sha256_tree(os.path.join(dst, sub)) != want:
            raise Refused(f"REFUSED: the copied {sub}/ does not hash to the pinned tree")
    return {sub: PRL.sha256_tree(os.path.join(dst, sub)) for sub in ("nbm", "metar", "grids")}


def guard_adopt(led) -> dict:
    try:
        return led.require("adopt", "adopt:r7")
    except PRL.LedgerRefusal as e:
        raise Refused(f"REFUSED: no counted adopt:r7 in the run ledger ({e}); run `adopt` first")


def guard_pw_stations(led, out: str) -> tuple[dict, dict]:
    recorded = guard_adopt(led)["outputs"]["stations"]
    path = os.path.join(out, "pw", W7.STATIONS_FILE)
    if not os.path.exists(path) or sha256_file(path) != recorded or recorded != PW2_SHA256:
        raise Refused(f"REFUSED: {W7.STATIONS_FILE} in --out differs from the adopted R7 selection ({PW2_SHA256})")
    doc = check_pw2_file(path)
    return doc, W7.pw2_config(doc)


def guard_smoke(led, out: str) -> dict:
    done = [e for e in completed(led, "fetch:pw:smoke") if e["step"] == "fetch"]
    if not done:
        raise Refused("REFUSED: fetch:pw:smoke has not completed; run the smoke step first")
    path = os.path.join(out, "pw", W7.SMOKE_FILE)
    if not os.path.exists(path) or sha256_file(path) != done[0]["outputs"].get("qmdSmoke"):
        raise Refused(f"REFUSED: {W7.SMOKE_FILE} in --out differs from the completed smoke step")
    return json.load(open(path))


def guard_fit_sha(led, out: str, given: str | None) -> tuple[dict, str]:
    try:
        recorded = led.require("fit", "fit:cal_h1")["outputs"]["fit"]
    except PRL.LedgerRefusal as e:
        raise Refused(f"REFUSED: no counted fit in the run ledger ({e})")
    if not given or given.strip().lower() != recorded:
        raise Refused(f"REFUSED: --fit-sha must be the counted fit in the run ledger ({recorded})")
    fit, fsha = WSW.load_fit(os.path.join(out, FIT_FILE), REGISTERED_SHA256)
    if fsha != recorded:
        raise Refused(f"REFUSED: the fit file in --out ({fsha}) is not the counted fit ({recorded})")
    return fit, fsha


def guard_fit_precondition(led) -> None:
    """recovery.fitPrecondition, checked before bind_inputs and begin."""
    guard_adopt(led)
    if not completed(led, "fetch:cal_h1:repair"):
        raise Refused("REFUSED: fetch:cal_h1:repair has not COMPLETED; run the repair before fit")


def guard_store_as_adopted(led, out: str) -> None:
    """Before the FIRST repair run: the copied CAL+H1 store must still equal adopt's recorded nbm/, metar/ and grids/ trees."""
    if any(e["step"] == "fetch" and e["key"] == "fetch:cal_h1:repair" for e in led.entries()):
        return
    rec = guard_adopt(led)["outputs"]
    st = os.path.join(out, "cal_h1", "store")
    for sub in ("nbm", "metar", "grids"):
        if not os.path.isdir(os.path.join(st, sub)) or PRL.sha256_tree(os.path.join(st, sub)) != rec[sub]:
            raise Refused(f"REFUSED: the copied CAL+H1 store's {sub}/ differs from what adopt:r7 recorded; it changed before the repair")


def guard_store_fittable(src: str) -> None:
    """Before fit binds or begins: R7's accounting of the store (build_rows) must show no missing/incomplete cycle and no truth gap,
    so the one-shot fit key is never spent on a store R7's zero-gap rule would refuse."""
    _, acc = W7.build_rows("cal_h1", src)
    gaps = acc["missingCycles"] + acc["incompleteCycles"]
    if gaps:
        raise Refused(f"REFUSED: {gaps} planned CAL+H1 cycles missing or incomplete in the store; fit not begun (the fit key is not spent)")
    why = WSW.truth_gap(acc)
    if why:
        raise Refused(f"REFUSED: CAL+H1 truth gap: {why}; fit not begun (the fit key is not spent)")


def not_complete_keys(store_root: str, pairs, cfg: dict) -> list[str]:
    """Store keys of planned cycles that are missing or not 'complete' with every planned lead (store metadata only)."""
    st = W7._runtime()[4].LocalStore(store_root)
    by_init: dict = {}
    for t, l in pairs:
        by_init.setdefault(t, []).append(l)
    bad = []
    for t, leads in sorted(by_init.items()):
        for lk in cfg["lakes"]:
            key = f"nbm/{lk}/{t:%Y%m%d%H}.json.gz"
            o = st.get_json(key)
            if not (o and o.get("status") == "complete" and {s["leadHours"] for s in o["steps"]} >= set(leads)):
                bad.append(key)
    return bad


# ---------------------------------------------------------------------------------------------------------------------- CLI
def _budget(led, window: str):
    return WSW.Budget(os.path.join(str(led.dir), f"{PROTOCOL_ID}.budget-{window}.json"))


def _cmd_adopt(a, psha, led) -> int:
    key = key_for("adopt", "r7")
    review = check_human_review(a.human_review_comment_id)
    root = str(led.root)
    r7_ledger = os.path.join(root, PRL.LEDGER_DIR, f"{R7_PROTOCOL_ID}.jsonl")
    r7_out = os.path.join(root, W7.OUT_NAME)
    src_pw2, src_store = os.path.join(r7_out, "pw", W7.STATIONS_FILE), os.path.join(r7_out, "cal_h1", "store")
    dst_pw2, dst_store = os.path.join(a.out, "pw", W7.STATIONS_FILE), os.path.join(a.out, "cal_h1", "store")
    adopt_path = os.path.join(a.out, ADOPT_FILE)
    files = {"r7Ledger": Path(r7_ledger), "r7Pw2Stations": Path(src_pw2), "srcNbm": Path(src_store, "nbm"), "srcMetar": Path(src_store, "metar"),
             "srcGrids": Path(src_store, "grids"), "lakes.json": Path(WSW.LAKES_JSON), "runner": Path(os.path.abspath(__file__)),
             "r7Runner": Path(os.path.abspath(W7.__file__)), "r6Runner": Path(os.path.abspath(WSW.__file__)), "ledgerModule": Path(PRL.__file__)}
    rec = check_r7_record(r7_ledger)                  # all checks before anything is bound or begun
    check_pw2_file(src_pw2)
    check_source_store(src_store)
    led.bind_inputs("adopt", key, files)

    def compute(run):
        for p in (dst_pw2, adopt_path):
            if os.path.exists(p):
                raise Refused(f"REFUSED: {p} already exists; adopt writes once")
        trees = copy_store(src_store, dst_store)
        os.makedirs(os.path.dirname(dst_pw2), exist_ok=True)
        shutil.copy2(src_pw2, dst_pw2)
        if sha256_file(dst_pw2) != PW2_SHA256:
            raise Refused("REFUSED: the copied pw2-stations.json differs")
        doc = {"schema": "sector-wind-wsw-r7b-adopt-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS, "runNumber": run,
               "adoptedAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}", "humanReviewCommentId": review, "r7": dict(rec, protocolSha256=R7_SHA256, ledger=r7_ledger),
               "pw2Stations": {"source": src_pw2, "sha256": PW2_SHA256, "ids": list(PW2_IDS)},
               "calH1Store": {"source": src_store, "copy": dst_store, "method": "copy (shutil.copytree, copy2), never a hard link", "trees": trees}}
        WSW._write_once(adopt_path, doc)
        return ({"stations": Path(dst_pw2), "nbm": Path(dst_store, "nbm"), "metar": Path(dst_store, "metar"), "grids": Path(dst_store, "grids"),
                 "adopt": Path(adopt_path)}, {"stations": list(PW2_IDS), "trees": trees, "runNumber": run})
    entry, run = result_step(led, "adopt", key, {"r7Ledger": r7_ledger, "r7Out": r7_out, "humanReviewCommentId": review}, files, compute)
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], "result": entry["result"]}, indent=1))
    return 0


def _cmd_fetch(a, psha, led) -> int:
    if not a.month:
        raise Refused("REFUSED: fetch needs --month (repair for cal_h1; smoke or YYYY-MM for pw)")
    key = key_for("fetch", a.window, a.month)
    guard_busy_minute()
    guard_adopt(led)
    if a.window == "cal_h1":
        guard_store_as_adopted(led, a.out)
    cfg = guard_pw_stations(led, a.out)[1] if a.window == "pw" else W7._runtime()[1].load_config(WSW.LAKES_JSON)
    smoke, with_pw15 = a.month == "smoke", False
    if a.window == "pw":
        guard_fit_sha(led, a.out, a.fit_sha)
        if smoke:
            if os.path.exists(os.path.join(a.out, "pw", W7.SMOKE_FILE)):
                raise Refused(f"REFUSED: {W7.SMOKE_FILE} already exists; the smoke result is never overwritten")
            with_pw15 = True
        else:
            sm = guard_smoke(led, a.out)
            W7.guard_projection(sm)
            with_pw15 = bool(sm.get("qmdProbServed"))
    if began(led, "rows", "rows:pw") if a.window == "pw" else began(led, "fit", "fit:cal_h1"):
        raise Refused("REFUSED: the inputs of this window are fixed (rows or fit has begun); no further fetch")
    pairs = W7.all_pairs("cal_h1") if a.window == "cal_h1" else W7.month_pairs("pw", a.month)
    free = WSW.guard_free_space(a.out, a.min_free_gb)
    led.begin("fetch", key, {"window": a.window, "month": a.month, "pairs": len(pairs), "withPw15": with_pw15})
    try:
        res = do_fetch(a.window, a.out, pairs, _budget(led, a.window), with_pw15, a.min_free_gb, cfg=None if a.window == "cal_h1" else cfg)
        outputs = None
        if smoke:
            doc = W7.smoke_document(os.path.join(a.out, "pw", "store"), cfg, pairs, res, psha)
            doc["protocolId"] = PROTOCOL_ID
            p = os.path.join(a.out, "pw", W7.SMOKE_FILE)
            WSW._write_once(p, doc)
            outputs = {"qmdSmoke": Path(p)}
            res["smoke"] = {k: doc.get(k) for k in ("qmdProbServed", "pw15FieldsPerLead", "thresholdsFoundMS", "projectedWindowBytes")}
        bad = [] if smoke else not_complete_keys(os.path.join(a.out, a.window, "store"), pairs, cfg)
    except BaseException as e:
        led.abort_before_result("fetch", key, f"{type(e).__name__}: {e}"[:300])
        raise
    if bad:
        prior = sum(1 for e in led.entries() if e["step"] == "fetch" and e["key"] == key and e["status"] == PRL.ABORTED
                    and "cycles failed" in str(e.get("reason") or ""))
        if prior < FETCH_RETRIES:
            led.abort_before_result("fetch", key, f"{len(bad)} cycles failed; re-run")
            print(json.dumps(dict(res, notComplete=bad[:50]), indent=1))
            raise Refused(f"REFUSED: {len(bad)} cycles failed in {key}; re-run the same fetch command "
                          f"(stored complete cycles are kept; retry {prior + 1} of {FETCH_RETRIES})")
        p = os.path.join(a.out, a.window, f"fetch-failures-{a.month}.json")
        WSW._write_once(p, {"key": key, "cyclesNotComplete": len(bad), "keys": bad, "afterRetries": FETCH_RETRIES,
                            "rule": "R7's rules decide: the zero-gap fit refuses (cal_h1); rows/score charge gaps as INCOMPLETE (pw)"})
        outputs = dict(outputs or {}, failures=Path(p))
    led.complete("fetch", key, outputs)
    res.update({"freeGbBefore": round(free, 1), "key": key, "cyclesStillNotComplete": len(bad)})
    print(json.dumps(res, indent=1))
    return 0


def do_fetch(*args, **kw):
    """R7's do_fetch (budgeted, host-checked; skips complete cycles), indirected for tests."""
    return W7.do_fetch(*args, **kw)


def _cmd_fit(a, psha, led) -> int:
    guard_fit_precondition(led)                       # before bind_inputs and begin
    fit_path = os.path.join(a.out, FIT_FILE)
    src = os.path.join(a.out, "cal_h1", "store")
    files = {"nbm": Path(src, "nbm"), "metar": Path(src, "metar")}
    guard_store_fittable(src)                         # before bind_inputs and begin
    led.bind_inputs("fit", "fit:cal_h1", files)

    def compute(run):
        if os.path.exists(fit_path):
            raise Refused("REFUSED: a fit file already exists in --out")
        rows, acc = W7.build_rows("cal_h1", src)
        fit = W7.fit_from_rows(rows, acc)             # R7's zero-gap rule and fit
        fit.update({"schema": "sector-wind-wsw-r7b-fit-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "labels": LABELS,
                    "window": "CAL+H1 synoptic inits 2026-05-06T00Z..2026-10-06T18Z, all leads 1/3/6/12/18 valid before 2026-10-07, 8 frozen stations "
                              "(R7's store, adopted and repaired)",
                    "accounting": acc, "runNumber": run, "frozenAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}"})
        WSW._write_once(fit_path, fit)
        return {"fit": Path(fit_path)}, {"gqmN": fit["gqm"]["n"], "gqmTopKnot": fit["gqm"]["knots"][-1], "dbc": fit["dbc"], "runNumber": run}
    entry, run = result_step(led, "fit", "fit:cal_h1", {"source": "adopted R7 store + repair", "storePath": src}, files, compute)
    print(f"fit sha256 {entry['outputs']['fit']} (run {run}, counted {entry['counted']}). Post it on Sector_Ops #51 before any past-window fetch.")
    return 0


def _cmd_rows(a, psha, led) -> int:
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
        rows, acc = W7.build_rows("pw", store_root, cfg)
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
    res_path = os.path.join(a.out, "pw", "wsw-r7b-result.json")
    inputs = {"fit": fsha, "rows": rows_entry["outputs"]["rows"], "accounting": rows_entry["outputs"]["accounting"], "qmdSmoke": ihash["qmdSmoke"]}

    def compute(run):
        if os.path.exists(res_path):
            raise Refused("REFUSED: a result is already recorded in --out")
        rows = [json.loads(l) for l in open(rows_path) if l.strip()]
        res = W7.score(rows, fit, json.load(open(acc_path)), smoke)
        res.update({"schema": "sector-wind-wsw-r7b-result-v1", "protocolId": PROTOCOL_ID, "protocolSha256": psha, "fitSha256": fsha,
                    "rowsSha256": inputs["rows"], "accountingSha256": inputs["accounting"], "inputHashes": ihash, "ledgerAnchor": led.anchor(),
                    "code": code_identity(), "runNumber": run, "window": "pw", "scoredAt": f"{_utcnow():%Y-%m-%dT%H:%M:%SZ}",
                    "countedBy": "the ledger's COMPLETED entry for this key (see the 'Run result:' comment on #51)",
                    "h2": "R7b has no H2 step; H2 stays sealed until 2027-01-01",
                    "admission": "none: evidence only; any score or evidence change goes through refresh_wind_score.py (HELD) and Michael"})
        WSW._write_once(res_path, res)
        return {"result": Path(res_path)}, {"outcome": res["outcome"], "runNumber": run}
    entry, run = result_step(led, "score", key, {"fitSha256": fsha, "window": "pw"}, inputs, compute)
    print(json.dumps({"key": key, "run": run, "counted": entry["counted"], "result": entry["result"]}, indent=1))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    ap.add_argument("cmd", choices=("verify", "anchor", "plan", "adopt", "fit", "fetch", "rows", "score", "confirm-result", "audit"))
    ap.add_argument("--window", choices=WINDOWS)
    ap.add_argument("--step", choices=("adopt", "fit", "rows", "score"), help="confirm-result: the result step")
    ap.add_argument("--out", help=f"output folder: the research folder's {OUT_NAME}")
    ap.add_argument("--fit-sha", help="pw: the counted fit's sha256 (ledger), also posted on Sector_Ops #51")
    ap.add_argument("--human-review-comment-id", help="anchor/adopt: id (digits) of the #51 human review recording R7b as R7's revision")
    ap.add_argument("--month", help="fetch: 'repair' (cal_h1), 'smoke' or YYYY-MM (pw)")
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
            w = a.window or "pw"
            p = W7.all_pairs(w)
            print(json.dumps({"window": w, "initLeadPairs": len(p), "plannedRows": len(p) * WSW.PW_COUNT,
                              "fetchKeys": [k for k in ledger_keys()["fetch"] if k.startswith(f"fetch:{w}:")]}, indent=1))
            return 0
        WSW.check_lakes()
        if a.cmd in ("anchor", "audit", "confirm-result"):
            led = _open_ledger()
            if a.cmd == "anchor":
                check_human_review(a.human_review_comment_id)
                publish(led, "anchor", "anchor", led.post_anchor_text())
                return 0
            if a.cmd == "audit":
                print(json.dumps(led.audit(check_external=True), indent=1, default=str))
                return 0
            if not (a.step and a.window):
                raise Refused("REFUSED: confirm-result needs --step and --window")
            win = "r7" if a.step == "adopt" else a.window
            print(json.dumps(await_listed(lambda: led.confirm_result(a.step, key_for(a.step, win))), indent=1, default=str))
            return 0
        if not a.out:
            raise Refused("REFUSED: --out is required")
        led = _open_ledger(forbid_under=[a.out])
        a.out = guard_r7b_out(WSW.guard_out(a.out, led))
        guard_clock(led)
        if a.cmd == "adopt":
            return _cmd_adopt(a, psha, led)
        if a.cmd == "fit":
            return _cmd_fit(a, psha, led)
        if not a.window:
            raise Refused(f"REFUSED: {a.cmd} needs --window")
        if a.cmd == "fetch":
            return _cmd_fetch(a, psha, led)
        if a.window == "cal_h1":
            raise Refused("REFUSED: CAL+H1 is used only by repair and fit")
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
