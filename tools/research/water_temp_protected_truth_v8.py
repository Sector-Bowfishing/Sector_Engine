#!/usr/bin/env python3
"""Water Temp Level-4 protected truth, protocol v8 (PT-L4-2026-12-12-v8, gap WATER-VAL-001): read-only recovery runner for v7's compare.

Protocol: docs/brains/water-temp-protected-truth-v8/PT-L4-2026-12-12-v8.protocol.json, pinned here by REGISTERED_SHA256 (and by its
committed .sha256 sidecar). The runner refuses any other file, v7 included.

Why v8: v7 compare (terminal, STARTED) refused inside V6.truth_values because 16 reading ids appear twice in the step-B results (6
byte-identical rows, 10 replicates). No comparison result was ever computed. v8 changes ONLY the duplicate handling (protocol
truthUnit.duplicateReadings) and re-runs compare on v7's counted inputs. Everything else is v7's.

v8 runs NO select and NO fetch. Its inputs are v7's counted selection.json, forcing folder and results folder, each verified before any
value is read: the v7 ledger (read-only: chain, head pinned, no v7 compare result), v7's own step-B gate over that ledger, the pinned
provenance and folder tree hashes, the files bound in the v7 ledger, the fetch provenance (one to one), and finally the input map recorded
on v7 compare's STARTED entry.

Reuse (import water_temp_protected_truth_v7 as V7, and V6/V1 through it; nothing in them is modified or monkeypatched):
  - used as is: V7.load_protocol (the v7 pin), V7.load_selection_for_step_b, V7._completed, V7.season_metrics, V7.SLOTS / PER_LAKE /
    RMSE_MARK; V6.reading_status, V6.reading_id, V6.reading_depth, V6.counted_casts, V6.result_queries, V6.forcing_params,
    V6.forcing_file, V6.check_forcing, V6.verify_against_provenance, V6._listing, V6._write_once, V6._run_result, V6._publisher,
    V6.gh_post; V1.to_c, V1.m0_functions, V1.lake_metrics.
  - V6._run_result reads V6.STEP_KEYS['compare'] ('selection'), which is v8's key for compare too (asserted at import).
  - written here: load_protocol (v8 pin), truth_values (duplicate rule), compare (v7's body with v8's truth_values and the duplicate
    record), the v7-input checks and cmd_compare.

    verify          protocol sha256 == REGISTERED_SHA256 == committed sidecar; id, pins and ledger constants
    anchor          open the v8 ledger and write (or, with --post, post) its Run anchor text; then check-anchor
    check-anchor    require_external_anchor(): the earliest Run anchor for this protocol id is this ledger's
    compare         RESULT step (key selection). Needs --owner-direction (v7's stepBAuthority.id) and --human-review-comment-id (the
                    #51 human review naming this protocol's sha256; a string check, the #51 comment is the control)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import water_temp_protected_truth_v7 as V7  # noqa: E402  (v7 runner; imported, never edited)

V6 = V7.V6
V1 = V7.V1
RL = V7.RL
REPO = V7.REPO
PROTOCOL_ID = "PT-L4-2026-12-12-v8"
PROTOCOL = os.path.join(REPO, "docs", "brains", "water-temp-protected-truth-v8", f"{PROTOCOL_ID}.protocol.json")
REGISTERED_SHA256 = "a300d68f48d7040046aca58cdd5f80b0729aad4cd92fcfc82e6308df459695fb"
LABELS = V1.LABELS
BRAIN = "water-temp"
SLOTS, PER_LAKE, RMSE_MARK = V7.SLOTS, V7.PER_LAKE, V7.RMSE_MARK
RESULT_STEPS = frozenset({"compare"})                                 # protocol runLedger.resultSteps
STEP_KEYS = {"compare": "selection"}                                  # protocol runLedger.keys (v7's key)
OWNER_DIRECTION_ID = V7.OWNER_DIRECTION_ID
V7_PROTOCOL_SHA256 = "1cd98f9ee586a6187d2c052e257b92e07d0ce4c7ef7e441d4f4f91b57cbe7cec"
V7_PINNED = {"ledgerEntries": 548,
             "ledgerHeadEntrySha256": "0529a4060f61571ec9153e7ab377b0e966addd93d0a66cdf76558fad22705f0e",
             "v7CompareStartedInputsSha256": "de32df4c23dc9be8d7326dfcfc9465aeb99f046a9acaed21585ab76b4bc10170",
             "selection.json": "bda7d5383c1e45d17516a4d74af3bd104852ba5698717372a2b0bdd61b0fca6b",
             "forcing.provenance.json": "4734b60901b2030b24edb5a452a88e108a89be404f8ed481b18eaebb5579e901",
             "results.provenance.json": "2659f1337a679263fe6381de10ed3c298ffdc2d6ddae1d45e50824db6bacfebb",
             "forcingTree": "af46d334cd94c93cf67e307089df4091f60d5f011ebcc8836dcced50665e04cf",
             "resultsTree": "5f5c6ffad3be6dbc10d5c3d6e3d4dccc312e80c0ca7629260dc76048478736b5"}
DUP_COLUMNS = V6.RESULT_DEPTH_COLUMNS + ("ResultMeasureValue",)       # protocol truthUnit.duplicateReadings.whitelistedColumns
SPREAD_MAX_C = 1.0
RANGE_C = (-0.5, 40.0)
HUMAN_REVIEW_ID = re.compile(r"^[0-9]{1,20}$")
ISSUE = V6.ISSUE

assert V7.REGISTERED_SHA256 == V7_PROTOCOL_SHA256, "the imported v7 runner pins a different v7 protocol"
assert V6.STEP_KEYS["compare"] == V7.STEP_KEYS["compare"] == STEP_KEYS["compare"], "v6/v7 compare key diverged from v8"


# ----------------------------------------------------------------------------------------------------------- protocol
def load_protocol(path: str = PROTOCOL) -> tuple[dict, str]:
    digest = V1.sha256_file(path)
    if digest != REGISTERED_SHA256:
        raise SystemExit(f"REFUSED: protocol sha256 {digest} is not the registered v8 protocol {REGISTERED_SHA256}")
    p, d2 = V1.load_protocol(path)                                     # also requires the committed sidecar to agree
    if p.get("protocolId") != PROTOCOL_ID or d2 != digest:
        raise SystemExit(f"REFUSED: this runner executes {PROTOCOL_ID} only, not {p.get('protocolId')}")
    v7 = (p.get("inputs") or {}).get("v7") or {}
    led = v7.get("ledger") or {}
    pins = {"ledgerEntries": led.get("ledgerEntries"), "ledgerHeadEntrySha256": led.get("ledgerHeadEntrySha256"),
            "v7CompareStartedInputsSha256": led.get("v7CompareStartedInputsSha256"),
            "selection.json": (v7.get("selection") or {}).get("sha256"),
            "forcing.provenance.json": (v7.get("forcing") or {}).get("provenanceSha256"),
            "results.provenance.json": (v7.get("results") or {}).get("provenanceSha256"),
            "forcingTree": (v7.get("forcing") or {}).get("treeSha256"), "resultsTree": (v7.get("results") or {}).get("treeSha256")}
    dup = (p.get("truthUnit") or {}).get("duplicateReadings") or {}
    sb = p.get("stepBAuthority") or {}
    checks = [p.get("minimums") == {"perLake": PER_LAKE, "total": V7.TOTAL, "lakes": SLOTS},
              p.get("seasonRule") == {"minSeasons": V7.MIN_SEASONS, "minCastsPerSeason": V7.MIN_PER_SEASON},
              p.get("censusCutoff") == V7.CUTOFF,
              sb.get("id") == OWNER_DIRECTION_ID, (sb.get("humanReview") or {}).get("required") is True,
              (v7.get("protocol") or {}).get("sha256") == V7_PROTOCOL_SHA256,
              pins == V7_PINNED,
              tuple(dup.get("whitelistedColumns") or ()) == DUP_COLUMNS, dup.get("spreadMaxC") == SPREAD_MAX_C,
              p["passMark"]["pooledEqualLakeRmseC"]["value"] == p["passMark"]["perLakeRmseC"]["value"] == RMSE_MARK]
    if not all(checks):
        raise SystemExit("REFUSED: the protocol's constants differ from the runner's")
    return p, digest


def check_ledger_constants(p: dict) -> None:
    rl = p.get("runLedger") or {}
    if sorted(rl.get("resultSteps") or []) != sorted(RESULT_STEPS) or (rl.get("keys") or {}) != STEP_KEYS:
        raise SystemExit("REFUSED: the runner's result steps or keys differ from the protocol's runLedger")


def open_ledger(digest: str, outs: list, cortex_home: str | None = None):
    return RL.Ledger.for_brain(BRAIN, PROTOCOL_ID, digest, repo=REPO, forbid_under=[o for o in outs if o],
                               result_steps=RESULT_STEPS, cortex_home=cortex_home)


# ----------------------------------------------------------------------------------------------------------- truth values (v8 rule)
def _signature(r: dict) -> tuple:
    return tuple(r.get(c) for c in DUP_COLUMNS)


def _value_c(r: dict):
    t = V1.to_c(r.get("ResultMeasureValue"), r.get("ResultMeasure/MeasureUnitCode"))
    return t if t is not None and math.isfinite(t) else None


def truth_values(sel: dict, results: list[dict]) -> tuple[dict, dict, dict, list]:
    """v6's truth_values with the v8 duplicate rule (protocol truthUnit.duplicateReadings) in place of the refusal. Returns
    ({castKey: surface deg C}, {castKey: [truth rejects]}, {castKey: [counted readings not returned]}, [duplicate decisions]).
    The decisions hold no values."""
    counted = {}
    for l in sel["lakes"]:
        for k, readings in l["casts"].items():
            lid, sid, d = V1._split_key(k)
            counted[(sid, d)] = ((lid, sid, d), set(readings))
    groups = {}
    for r in results:
        key = (r.get("MonitoringLocationIdentifier"), r.get("ActivityStartDate", ""))
        if key not in counted or V6.reading_status(r) is not None:
            continue
        cast, ids = counted[key]
        rid = V6.reading_id(r)
        if rid not in ids:
            continue
        groups.setdefault((cast, rid), []).append(r)
    vals, rejects, decisions = {}, {}, []
    lo, hi = RANGE_C
    for (cast, rid), rows in groups.items():
        distinct, sigs = [], set()
        for r in rows:                                               # (1) byte-identical in every whitelisted column: one row
            s = _signature(r)
            if s not in sigs:
                sigs.add(s)
                distinct.append(r)
        t, why = None, None
        if len(distinct) == 1:                                       # (2) one row: exactly v7
            t = V1.to_c(distinct[0].get("ResultMeasureValue"), distinct[0].get("ResultMeasure/MeasureUnitCode"))
            if t is None:
                why = "no value"
        else:                                                        # (3) replicates
            ts = [_value_c(r) for r in distinct]
            if any(x is None for x in ts):
                why = "replicate: no value"
            elif max(ts) - min(ts) > SPREAD_MAX_C:
                why = "replicate spread > 1.0 C"
            else:
                t = sum(ts) / len(ts)
        if why is None and not (lo <= t <= hi):                       # (4) range check on the value or the replicate mean
            why = "outside -0.5..40 C"
        if len(rows) > 1:
            kind = "identical" if len(distinct) == 1 else ("replicate" if len(distinct) == len(rows) else "identical+replicate")
            if why:
                outcome = f"truth reject: {why}"
            elif len(distinct) == 1:
                outcome = "collapsed to one reading"
            else:
                outcome = f"mean of {len(distinct)} replicates"
            decisions.append({"cast": "|".join(cast), "readingId": rid, "rows": len(rows), "distinctRows": len(distinct),
                              "kind": kind, "outcome": outcome})
        if why:
            rejects.setdefault(cast, []).append(f"{rid}: {why}")
            continue
        vals.setdefault(cast, {})[rid] = (V6.reading_depth(distinct[0]), t)
    not_returned = {}
    for cast, ids in counted.values():
        missing = sorted(rid for rid in ids if (cast, rid) not in groups)
        if missing:
            not_returned[cast] = missing
    out = {}
    for cast, rs in vals.items():                                    # (5) surface value exactly as v6/v7
        top = [t for dpt, t in rs.values() if dpt <= 1.0]
        out[cast] = sum(top) / len(top) if top else sorted(rs.values())[0][1]
    return out, rejects, not_returned, sorted(decisions, key=lambda x: (x["cast"], x["readingId"]))


def duplicate_summary(decisions: list) -> dict:
    s = {"readingIdsWithMoreThanOneRow": len(decisions), "identical": 0, "replicate": 0, "identical+replicate": 0,
         "collapsed": 0, "replicateMean": 0, "truthRejects": 0}
    for d in decisions:
        s[d["kind"]] += 1
        if d["outcome"].startswith("truth reject"):
            s["truthRejects"] += 1
        elif d["outcome"].startswith("collapsed"):
            s["collapsed"] += 1
        else:
            s["replicateMean"] += 1
    return s


def compare(p: dict, sel: dict, results: list[dict], forcing: dict) -> dict:
    """v7's compare (production M0, v6/v7 truth rules and sufficiency, 5 lakes, per-season metrics) with v8's truth_values."""
    m0_daily, m0_for_date, m0_sha = V1.m0_functions()
    truth, rejects, not_returned, decisions = truth_values(sel, results)
    per, pairs_by_lake = {}, {}
    for l in sel["lakes"]:
        lid = l["lakeId"]
        casts = [c for c in V6.counted_casts(sel) if c[0] == lid]
        rec = {"counted": len(casts), "truthRejectsStepB": {"|".join(c): rejects[c] for c in casts if c in rejects},
               "notReturned": {"|".join(c): not_returned[c] for c in casts if c in not_returned}, "failed": []}
        if rec["notReturned"]:
            rec["failed"].append("CAST_NOT_RETURNED")
        if lid not in forcing:
            rec["failed"].append("FORCING_MISSING")
            rec["n"] = 0
            per[lid] = rec
            continue
        V6.check_forcing(forcing[lid], [c[2] for c in casts])
        forc = m0_daily(forcing[lid]["daily"])
        pairs, unpaired = [], []
        for c in casts:
            if c not in truth:
                continue
            m = m0_for_date(forc, c[2])
            if m is None:
                unpaired.append("|".join(c))
                continue
            pairs.append((c[2], m, truth[c]))
        pairs_by_lake[lid] = pairs
        rec.update({**V1.lake_metrics(pairs), "castsWithoutTruth": sum(1 for c in casts if c not in truth), "unpairedCasts": unpaired})
        if unpaired:
            rec["failed"].append("UNPAIRED_CAST")
        if rec["n"] < PER_LAKE:
            rec["failed"].append("SCORED_BELOW_25")
        per[lid] = rec
    scored = {k: v for k, v in per.items() if not v["failed"]}
    pooled = math.sqrt(sum(v["mseC2"] for v in scored.values()) / len(scored)) if len(scored) == SLOTS else None
    lake_pass = {k: (not v["failed"] and v["rmseC"] <= RMSE_MARK) for k, v in per.items()}
    outcome = "PASS" if len(per) == SLOTS and pooled is not None and pooled <= RMSE_MARK and all(lake_pass.values()) else "FAIL"
    for v in per.values():
        v.pop("mseC2", None)
    return {"labels": LABELS, "protocolId": p["protocolId"], "step": "B_compare_v8", "valuesOpened": True,
            "model": "surface-energy-balance-v2 (M0, k = 0.09)", "m0ImplementationSha256": m0_sha, "perLake": per,
            "perLakePass": lake_pass, "pooledEqualLakeRmseC": None if pooled is None else round(pooled, 4), "outcome": outcome,
            **V7.season_metrics(pairs_by_lake), "duplicateReadings": decisions, "duplicateSummary": duplicate_summary(decisions),
            "authoritativeScoresUnchanged": True,
            "scoreImpact": "none: the frozen water-temp block changes only by an owner decision in a separate change; results are evidence for Michael to approve"}


# ----------------------------------------------------------------------------------------------------------- v7 inputs (read-only)
def open_v7_ledger(root) -> "RL.Ledger":
    """The v7 run ledger beside v8's, used read-only: refuses unless it exists, its chain and head verify, it has exactly the pinned
    number of entries with the pinned last-entry sha256, and v7 compare has no COMPLETED entry."""
    path = Path(root) / RL.LEDGER_DIR / f"{V7.PROTOCOL_ID}.jsonl"
    if not path.is_file():                                            # never let the Ledger constructor open a new v7 ledger
        raise SystemExit(f"REFUSED: the v7 run ledger {path.name} is missing from {path.parent}")
    L7 = RL.Ledger(root, V7.PROTOCOL_ID, V7_PROTOCOL_SHA256, result_steps=V7.RESULT_STEPS, repo=REPO)
    n = L7.verify_chain()
    head = L7.head()
    if n != V7_PINNED["ledgerEntries"] or head["entry_sha256"] != V7_PINNED["ledgerHeadEntrySha256"]:
        raise SystemExit(f"REFUSED: the v7 ledger is not the pinned state ({n} entries, head {head['entry_sha256']}; pinned "
                         f"{V7_PINNED['ledgerEntries']}, {V7_PINNED['ledgerHeadEntrySha256']})")
    if any(e["step"] == "compare" and e["status"] == RL.COMPLETED for e in L7.entries()):
        raise SystemExit("REFUSED: v7 compare has a COMPLETED entry; v8 recovers only a v7 compare that produced no result")
    return L7


def verify_v7_inputs(p7: dict, d7: str, L7, sel_path: str, stations: str, results_dir: str, forcing_dir: str,
                     owner_direction: str | None) -> tuple[dict, str, dict]:
    """Every protocol inputs.rule check, in order, before any value is read. Returns (selection, selection sha256, input map)."""
    sel, sel_sha = V7.load_selection_for_step_b(p7, L7, sel_path, stations, d7, owner_direction)
    if sel_sha != V7_PINNED["selection.json"]:
        raise SystemExit("REFUSED: selection.json is not the pinned v7 counted selection")
    for step, prov in (("fetch-results", "results.provenance.json"), ("fetch-forcing", "forcing.provenance.json")):
        rec = V7._completed(L7, step)
        if rec["outputs"] != {prov: V7_PINNED[prov]}:
            raise SystemExit(f"REFUSED: v7 {step} did not record the pinned {prov}")
        if rec["inputs"].get("selection.json") != sel_sha:
            raise SystemExit(f"REFUSED: v7 {step} was not run on the pinned selection")
    for folder, pin in ((results_dir, "resultsTree"), (forcing_dir, "forcingTree")):
        if RL.sha256_tree(folder) != V7_PINNED[pin]:
            raise SystemExit(f"REFUSED: {os.path.basename(os.path.normpath(folder))} folder tree sha256 is not the pinned v7 {pin}")
    exp_results = {q["file"]: q["params"] for q in V6.result_queries(sel)}
    exp_forcing = {V6.forcing_file(l["lakeId"]): V6.forcing_params(p7, sel, l["lakeId"]) for l in sel["lakes"]}
    L7.check_inputs("fetch-results", V7.STEP_KEYS["fetch-results"],
                    {n: Path(results_dir, n) for n in list(exp_results) + ["results.provenance.json"]})
    L7.check_inputs("fetch-forcing", V7.STEP_KEYS["fetch-forcing"],
                    {n: Path(forcing_dir, n) for n in list(exp_forcing) + ["forcing.provenance.json"]})
    rhash = V6.verify_against_provenance(results_dir, "results.provenance.json", exp_results, V6._listing(results_dir, "results"),
                                         V1.WQP.format(kind="Result"))
    fhash = V6.verify_against_provenance(forcing_dir, "forcing.provenance.json", exp_forcing, V6._listing(forcing_dir, None, ".forcing.json"),
                                         V1.OPEN_METEO)
    inputs = {"selection.json": sel_sha, **{f"results/{k}": v for k, v in rhash.items()}, **{f"forcing/{k}": v for k, v in fhash.items()}}
    started = [e for e in L7.entries() if e["step"] == "compare" and e["status"] == RL.STARTED]
    if len(started) != 1 or started[0]["inputs"] != inputs or \
            RL.sha256_bytes(RL._canon(started[0]["inputs"]).encode("ascii")) != V7_PINNED["v7CompareStartedInputsSha256"]:
        raise SystemExit("REFUSED: the inputs differ from those recorded on v7 compare's STARTED entry")
    return sel, sel_sha, inputs


def check_human_review(comment_id) -> str:
    cid = str(comment_id or "").strip()
    if not HUMAN_REVIEW_ID.match(cid):
        raise SystemExit("REFUSED: compare needs --human-review-comment-id: the id (digits) of the Sector_Ops #51 human review comment "
                         "that names this protocol's sha256 (stepBAuthority.humanReview; a string check, the #51 comment is the control)")
    return cid


def cmd_compare(p: dict, digest: str, L, sel_path: str, stations: str, results_dir: str, forcing_dir: str,
                owner_direction: str | None, human_review: str | None, out: str, publish) -> dict:
    """The only step: a result step. Every check runs before begin; once it computes it is never aborted."""
    if os.path.exists(out):
        raise SystemExit("REFUSED: a comparison result already exists; compare is write-once")
    if owner_direction != p["stepBAuthority"]["id"]:
        raise SystemExit(f"REFUSED: compare opens protected values and needs --owner-direction exactly {p['stepBAuthority']['id']!r} "
                         "(a string check; the owner's recorded direction is the control)")
    cid = check_human_review(human_review)
    p7, d7 = V7.load_protocol()
    L7 = open_v7_ledger(L.root)
    sel, sel_sha, inputs = verify_v7_inputs(p7, d7, L7, sel_path, stations, results_dir, forcing_dir, owner_direction)
    v7_head = L7.head()["entry_sha256"]
    exp_results = sorted(k[len("results/"):] for k in inputs if k.startswith("results/"))

    def compute():
        results = []
        for f in exp_results:
            results += V1.read_csv(os.path.join(results_dir, f))
        forcing = {l["lakeId"]: json.load(open(os.path.join(forcing_dir, V6.forcing_file(l["lakeId"])), encoding="utf-8")) for l in sel["lakes"]}
        rec = compare(p, sel, results, forcing)
        rec.update({"protocolSha256": digest, "selectionSha256": sel_sha, "stationFileSha256": sel["stationFileSha256"],
                    "v7ProtocolSha256": d7, "v7LedgerHeadEntrySha256": v7_head,
                    "inputSha256": {k: v for k, v in inputs.items() if k != "selection.json"}, "ownerDirection": owner_direction,
                    "humanReviewCommentId": cid})
        V6._write_once(out, rec)
        summary = {"outcome": rec["outcome"], "pooledEqualLakeRmseC": rec["pooledEqualLakeRmseC"], "perLakePass": rec["perLakePass"],
                   "failed": {k: v["failed"] for k, v in rec["perLake"].items() if v["failed"]},
                   "duplicateSummary": rec["duplicateSummary"]}
        return rec, {"compare.json": V1.sha256_file(out)}, summary
    return V6._run_result(L, "compare", {"humanReviewCommentId": cid}, {**inputs, "v7-ledger-head": v7_head}, compute, publish)


# ----------------------------------------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--protocol", default=PROTOCOL)
    ap.add_argument("--cortex-home", default=None, help="Cortex location (default: CORTEX_HOME); the ledger root comes from its research-path")
    ap.add_argument("--post", action="store_true", help="post anchor/start/result records on Sector_Ops #51 with gh (research records)")
    ap.add_argument("--wait-seconds", type=int, default=3600, help="how long to wait for #51 to list a record (never reposting)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("verify")
    s = sub.add_parser("anchor"); s.add_argument("--out", required=True, help="file to write the Run anchor text to")
    sub.add_parser("check-anchor")
    s = sub.add_parser("compare"); s.add_argument("--selection", required=True); s.add_argument("--stations", required=True)
    s.add_argument("--results", required=True); s.add_argument("--forcing", required=True)
    s.add_argument("--owner-direction"); s.add_argument("--human-review-comment-id"); s.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    p, digest = load_protocol(a.protocol)
    check_ledger_constants(p)
    outs = [getattr(a, "out", None), getattr(a, "results", None), getattr(a, "forcing", None)]
    if a.cmd in ("anchor", "compare"):
        outs[0] = os.path.dirname(os.path.abspath(a.out))
    try:
        L = open_ledger(digest, outs, a.cortex_home) if a.cmd != "verify" else None
        if a.cmd == "verify":
            res = {"protocolId": p["protocolId"], "sha256": digest, "registeredSha256": REGISTERED_SHA256,
                   "resultSteps": sorted(RESULT_STEPS), "keys": STEP_KEYS, "v7ProtocolSha256": V7_PROTOCOL_SHA256, "v7Pinned": V7_PINNED,
                   "duplicateRule": {"whitelistedColumns": list(DUP_COLUMNS), "spreadMaxC": SPREAD_MAX_C},
                   "stepBAuthority": p["stepBAuthority"]["id"], "humanReviewRequired": True, "status": "OK"}
        elif a.cmd == "anchor":
            text = L.post_anchor_text()
            if os.path.exists(a.out):
                raise SystemExit(f"REFUSED: {os.path.basename(a.out)} already exists")
            with open(a.out, "x", encoding="utf-8") as fh:
                fh.write(text)
            if a.post:
                V6.gh_post(text)
            res = {"anchor": L.anchor(), "text": a.out, "posted": bool(a.post), "next": "check-anchor (wait and retry if not listed yet; never repost)"}
        elif a.cmd == "check-anchor":
            res = L.require_external_anchor()
        else:
            r = cmd_compare(p, digest, L, a.selection, a.stations, a.results, a.forcing, a.owner_direction, a.human_review_comment_id,
                            a.out, V6._publisher(a, a.out))
            res = {k: r[k] for k in ("outcome", "pooledEqualLakeRmseC", "perLakePass", "seasonPooled", "duplicateSummary")}
        if L is not None:
            res = {"result": res, "ledger": L.audit()}
    except RL.LedgerRefusal as e:
        raise SystemExit(f"REFUSED (run ledger): {e}")
    print(json.dumps(res, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
