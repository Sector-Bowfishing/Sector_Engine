#!/usr/bin/env python3
"""Water Temp Level-4 protected truth, protocol v7 (PT-L4-2026-12-11-v7, gap WATER-VAL-001): read-only runner.

Protocol: docs/brains/water-temp-protected-truth-v7/PT-L4-2026-12-11-v7.protocol.json, pinned here by REGISTERED_SHA256 (and by its
committed .sha256 sidecar). The runner refuses any other file, including v1 to v6. It runs under the owner's direction of 2026-12-11
(protocol stepBAuthority): at least 5 lakes across seasons, each with >= 25 casts; the v6 pass mark (2.5 deg C); no score, rubric or
published value changes; results are evidence for Michael to approve.

v7 runs NO step A of its own. select reads v6's counted census.json, exclusions.json and stations.reviewed.csv (pinned by sha256 in
the protocol's inputs) and applies the v7 count-only rule: eligible = not excluded, >= 25 qualifying casts, and >= 2 meteorological
seasons (DJF, MAM, JJA, SON by the cast key date) with >= 5 casts each; 5 slots; SELECTED iff 5 lakes and >= 150 casts.

Reuse of v6 (import water_temp_protected_truth_v6 as V6; nothing in v6 is modified or monkeypatched):
  - used as is: V6._get_bytes (allowlisted fetch with retry), V6._save, V6.forcing_params / forcing_file / check_forcing /
    result_queries / counted_casts, V6.truth_values (surface value, truth rejects, CAST_NOT_RETURNED), V6.verify_against_provenance,
    V6._listing, V6._refuse_existing, V6._write_once, V6.gh_post, V6.publish_and_confirm, V6._publisher, and V1 (M0, metrics, hashing).
  - V6._run_result and V6._fetch_step read the module globals V6.STEP_KEYS; v7's steps use exactly v6's keys for the same step
    names (select 'all'; fetch-forcing, fetch-results, compare 'selection') and the same RESULT_STEPS, which an import-time check
    asserts, so those helpers behave identically for v7 without any global being changed.
  - written here because the v6 versions read v6-only globals or gates: load_protocol (v7 pin), select (5 slots, season rule),
    _completed / _require_output (v7 protocol id in messages, no census step), the step-B gate (--owner-direction, pinned station
    file), cmd_fetch_forcing / cmd_fetch_results (same bodies as v6 behind the v7 gate), compare (5 lakes, per-season metrics).

    verify          protocol sha256 == REGISTERED_SHA256 == committed sidecar; id, minimums, pins and ledger constants
    anchor          open the ledger and write (or, with --post, post) its Run anchor text; then check-anchor
    check-anchor    require_external_anchor(): the earliest Run anchor for this protocol id is this ledger's
    select          RESULT step (key all): binds the three pinned v6 inputs by sha256; writes selection.json once
Step B (opens values; needs the ledger's counted, confirmed SELECTED selection, the pinned station file and --owner-direction equal
to the protocol's stepBAuthority.id, a string check; the owner's recorded direction is the control):
    fetch-forcing   ledger step (key selection); the window the selection implies; files bound in the ledger
    fetch-results   ledger step (key selection); one WQP Result query per counted cast; files bound in the ledger
    compare         RESULT step (key selection); files checked against the ledger and the provenance; per-season metrics
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import water_temp_protected_truth_v6 as V6  # noqa: E402  (v6 runner: fetch, step-B helpers, ledger helpers; imported, never edited)

V1 = V6.V1
RL = V6.RL
REPO = V6.REPO
PROTOCOL_ID = "PT-L4-2026-12-11-v7"
PROTOCOL = os.path.join(REPO, "docs", "brains", "water-temp-protected-truth-v7", f"{PROTOCOL_ID}.protocol.json")
REGISTERED_SHA256 = "1cd98f9ee586a6187d2c052e257b92e07d0ce4c7ef7e441d4f4f91b57cbe7cec"
LABELS = V1.LABELS
BRAIN = "water-temp"
PER_LAKE, TOTAL, SLOTS = 25, 150, 5
MIN_SEASONS, MIN_PER_SEASON = 2, 5
SEASONS = ("DJF", "MAM", "JJA", "SON")
WINDOW_START, HOLDOUT_END, CUTOFF = V6.WINDOW_START, V6.HOLDOUT_END, V6.CUTOFF
RMSE_MARK = 2.5
RESULT_STEPS = frozenset({"select", "compare"})                       # protocol runLedger.resultSteps
STEP_KEYS = {"select": "all", "fetch-forcing": "selection", "fetch-results": "selection", "compare": "selection"}   # runLedger.keys
OWNER_DIRECTION_ID = "Owner direction (Michael, 2026-12-11, chat to the Mac mini session)"
V6_PROTOCOL_SHA256 = "0569912d4057a229a1ed89b0095abcdd0336ee65840a300e8bb304c40246f37f"
PINNED = {"census": "7be5394d5d897110fd4629aef6e1f2c18c86f824795dd9b85b99b0e56731f176",
          "exclusions": "7d5c23cef15b4899ec3e7ab66243b00063864f89a018e6af6ae0437892d67356",
          "stationsReviewed": "06599d92ca56cfdc5f771f76756a712786e690fb0cc231279165316939769b92"}
ISSUE = V6.ISSUE

# v6 helpers reused below (V6._run_result, V6._fetch_step) look keys up in V6.STEP_KEYS: they must agree with v7's for v7's steps.
assert V6.RESULT_STEPS == RESULT_STEPS and all(V6.STEP_KEYS[s] == k for s, k in STEP_KEYS.items()), "v6 ledger keys diverged from v7"


# ----------------------------------------------------------------------------------------------------------- protocol
def load_protocol(path: str = PROTOCOL) -> tuple[dict, str]:
    digest = V1.sha256_file(path)
    if digest != REGISTERED_SHA256:
        raise SystemExit(f"REFUSED: protocol sha256 {digest} is not the registered v7 protocol {REGISTERED_SHA256}")
    p, d2 = V1.load_protocol(path)                                     # also requires the committed sidecar to agree
    if p.get("protocolId") != PROTOCOL_ID or d2 != digest:
        raise SystemExit(f"REFUSED: this runner executes {PROTOCOL_ID} only, not {p.get('protocolId')}")
    files = (p.get("inputs") or {}).get("files") or {}
    checks = [p.get("censusCutoff") == CUTOFF,
              p.get("minimums") == {"perLake": PER_LAKE, "total": TOTAL, "lakes": SLOTS},
              p.get("seasonRule") == {"minSeasons": MIN_SEASONS, "minCastsPerSeason": MIN_PER_SEASON},
              (p.get("stepBAuthority") or {}).get("id") == OWNER_DIRECTION_ID,
              {k: (files.get(k) or {}).get("sha256") for k in PINNED} == PINNED,
              ((p.get("inputs") or {}).get("v6Protocol") or {}).get("sha256") == V6_PROTOCOL_SHA256,
              p["passMark"]["pooledEqualLakeRmseC"]["value"] == p["passMark"]["perLakeRmseC"]["value"] == RMSE_MARK]
    if not all(checks):
        raise SystemExit("REFUSED: the protocol's constants differ from the runner's")
    return p, digest


def check_ledger_constants(p: dict) -> None:
    rl = p.get("runLedger") or {}
    if sorted(rl.get("resultSteps") or []) != sorted(RESULT_STEPS) or (rl.get("keys") or {}) != STEP_KEYS:
        raise SystemExit("REFUSED: the runner's result steps or keys differ from the protocol's runLedger")


# ----------------------------------------------------------------------------------------------------------- selection
def season(date: str) -> str:
    """Meteorological season of a YYYY-MM-DD date by month (V1._season): DJF = Dec, Jan, Feb; years pooled."""
    return V1._season(date)


def season_counts(cast_keys) -> dict:
    out = {s: 0 for s in SEASONS}
    for k in cast_keys:
        out[season(V1._split_key(k)[2])] += 1
    return out


def seasons_ok(counts: dict) -> bool:
    return sum(1 for v in counts.values() if v >= MIN_PER_SEASON) >= MIN_SEASONS


def lake_status(p: dict, census_rec: dict, excl: dict) -> dict:
    """Per water: windowed cast keys, count, season counts and status (EXCLUDED, BELOW_25, SEASON_RULE or ELIGIBLE). Counts only."""
    frozen = set(p["frozenLakes"])
    out = {}
    for lid, w in census_rec["waters"].items():
        end = HOLDOUT_END if lid in frozen else CUTOFF
        keys = sorted(k for k in w["casts"] if V1._date_in_window(V1._split_key(k)[2], WINDOW_START, end))
        n, sc = len(keys), season_counts(keys)
        if excl.get(lid):
            st = "EXCLUDED"
        elif n < PER_LAKE:
            st = "BELOW_25"
        elif not seasons_ok(sc):
            st = "SEASON_RULE"
        else:
            st = "ELIGIBLE"
        out[lid] = {"keys": keys, "n": n, "seasonCounts": sc, "status": st, "window": [WINDOW_START, end]}
    return out


def _rank_key(lid: str, n: int):
    return (-n, hashlib.sha256(lid.encode("utf-8")).hexdigest())


def select(p: dict, census_rec: dict, excl: dict) -> dict:
    """The v7 count-only rule (protocol selection). Uses no value of any kind: only cast keys (dates), counts and exclusions."""
    info = lake_status(p, census_rec, excl)
    frozen = p["frozenLakes"]
    retained = [l for l in frozen if l in info and info[l]["status"] == "ELIGIBLE"]
    pool = sorted((l for l in info if l not in frozen and info[l]["status"] == "ELIGIBLE"), key=lambda l: _rank_key(l, info[l]["n"]))
    chosen = retained + pool[: max(0, SLOTS - len(retained))]
    total = sum(info[l]["n"] for l in chosen)
    outcome = "SELECTED" if len(chosen) == SLOTS and total >= TOTAL else "INSUFFICIENT_TRUTH"
    casts = lambda l: {k: census_rec["waters"][l]["casts"][k] for k in info[l]["keys"]}

    def frozen_status(l):
        if l not in info:
            return "NOT_IN_CENSUS"
        if info[l]["status"] == "EXCLUDED":
            return "EXCLUDED: " + "; ".join(excl[l])
        return f"{info[l]['status']}: {info[l]['n']} casts to {HOLDOUT_END}; seasons {info[l]['seasonCounts']}"
    return {"outcome": outcome, "retained": retained, "replacements": [l for l in chosen if l not in retained],
            "lakes": [{"lakeId": l, "qualifyingCasts": info[l]["n"], "seasonCounts": info[l]["seasonCounts"], "window": info[l]["window"],
                       "casts": casts(l)} for l in chosen],
            "total": total,
            "needed": {"perLake": PER_LAKE, "total": TOTAL, "lakes": SLOTS,
                       "seasonRule": {"minSeasons": MIN_SEASONS, "minCastsPerSeason": MIN_PER_SEASON}},
            "shortfall": None if outcome == "SELECTED" else {"eligibleLakesChosen": len(chosen), "total": total},
            "frozenLakeStatus": {l: frozen_status(l) for l in frozen},
            "rankedPool": [{"lakeId": l, "qualifyingCasts": info[l]["n"], "seasonCounts": info[l]["seasonCounts"]} for l in pool],
            "seasonRuleIneligible": [{"lakeId": l, "qualifyingCasts": info[l]["n"], "seasonCounts": info[l]["seasonCounts"],
                                      "reason": f"SEASON_RULE: fewer than {MIN_SEASONS} seasons with >= {MIN_PER_SEASON} casts"}
                                     for l in sorted(info, key=lambda l: _rank_key(l, info[l]["n"])) if info[l]["status"] == "SEASON_RULE"]}


# ----------------------------------------------------------------------------------------------------------- run ledger
def open_ledger(digest: str, outs: list, cortex_home: str | None = None):
    return RL.Ledger.for_brain(BRAIN, PROTOCOL_ID, digest, repo=REPO, forbid_under=[o for o in outs if o],
                               result_steps=RESULT_STEPS, cortex_home=cortex_home)


def _completed(L, step: str) -> dict:
    """The counted COMPLETED entry of a v7 step for its protocol key, with the inputs of its STARTED entry; refuses otherwise."""
    key = STEP_KEYS[step]
    ents = L.entries()
    if step in RESULT_STEPS:
        done = L.require(step, key)
    else:
        found = [e for e in ents if e["step"] == step and e["key"] == key and e["status"] == RL.COMPLETED and e.get("counted") is True]
        if not found:
            raise RL.LedgerRefusal(f"{PROTOCOL_ID}: step {step!r} key {key!r} has no COMPLETED run; it must run first")
        done = found[0]
    started = next(e for e in ents if e["step"] == step and e["key"] == key and e["status"] == RL.STARTED and e["run"] == done["run"])
    return {**done, "inputs": started["inputs"]}


def _require_output(L, step: str, name: str, path: str) -> dict:
    rec = _completed(L, step)
    if rec["outputs"].get(name) != V1.sha256_file(path):
        raise SystemExit(f"REFUSED: {os.path.basename(path)} is not the {step} output recorded in the run ledger")
    return rec


def _pinned_file(kind: str, path: str) -> str:
    h = V1.sha256_file(path)
    if h != PINNED[kind]:
        raise SystemExit(f"REFUSED: {os.path.basename(path)} sha256 {h} is not the pinned v6 {kind} {PINNED[kind]}")
    return h


def cmd_select(p: dict, digest: str, L, census_path: str, excl_path: str, stations_path: str, out: str, publish) -> dict:
    """A result step: the three v6 step-A outputs, each pinned by sha256, are the only inputs; selection.json is written once."""
    inputs = {"census.json": _pinned_file("census", census_path), "exclusions.json": _pinned_file("exclusions", excl_path),
              "stationReviewed": _pinned_file("stationsReviewed", stations_path)}
    c = json.load(open(census_path, encoding="utf-8"))
    ex = json.load(open(excl_path, encoding="utf-8"))
    if c.get("protocolSha256") != V6_PROTOCOL_SHA256 or ex.get("protocolSha256") != V6_PROTOCOL_SHA256:
        raise SystemExit("REFUSED: the census or exclusions were not made under the v6 protocol")
    if c.get("stationFileSha256") != PINNED["stationsReviewed"] or c.get("exclusionsSha256") != PINNED["exclusions"]:
        raise SystemExit("REFUSED: the census does not name the pinned station file and exclusions")
    if c.get("valuesOpened") is not False:
        raise SystemExit("REFUSED: the census does not record valuesOpened false")
    excl = ex["exclusions"]
    missing = sorted(set(c["waters"]) - set(excl))
    if missing:
        raise SystemExit(f"REFUSED: census waters without an exclusions record: {missing[:3]}")
    if os.path.exists(out):
        raise SystemExit(f"REFUSED: {os.path.basename(out)} already exists (write-once)")

    def compute():
        rec = {"labels": LABELS, "protocolId": p["protocolId"], "protocolSha256": digest, "step": "A_selection_v7", "valuesOpened": False,
               "censusSha256": inputs["census.json"], "exclusionsSha256": inputs["exclusions.json"],
               "stationFileSha256": inputs["stationReviewed"], "stationDraftSha256": c.get("stationDraftSha256"),
               "v6ProtocolSha256": V6_PROTOCOL_SHA256, "authoritativeScoresUnchanged": True, **select(p, c, excl)}
        V6._write_once(out, rec)
        sha = V1.sha256_file(out)
        return rec, {"selection.json": sha}, {"outcome": rec["outcome"], "selectionSha256": sha, "total": rec["total"],
                                             "lakes": [l["lakeId"] for l in rec["lakes"]]}
    return V6._run_result(L, "select", {}, inputs, compute, publish)


# ----------------------------------------------------------------------------------------------------------- step B
def load_selection_for_step_b(p: dict, L, sel_path: str, stations_path: str, digest: str, owner_direction: str | None) -> tuple[dict, str]:
    """The ledger's counted, confirmed SELECTED selection, the pinned station file and the owner's direction id. Returns (selection, sha)."""
    if owner_direction != p["stepBAuthority"]["id"]:
        raise SystemExit(f"REFUSED: step B opens protected values and needs --owner-direction exactly {p['stepBAuthority']['id']!r} "
                         "(a string check; the owner's recorded direction is the control)")
    rec = _require_output(L, "select", "selection.json", sel_path)
    if rec["result"].get("outcome") != "SELECTED":
        raise SystemExit("REFUSED: the recorded selection is not SELECTED; protected values stay closed")
    if not any(e["step"] == "select" and e["key"] == STEP_KEYS["select"] and e["status"] == RL.RESULT_CONFIRMED and e["run"] == rec["run"]
               for e in L.entries()):
        raise SystemExit(f"REFUSED: the selection's Run result is not confirmed on {ISSUE}")
    sel = json.load(open(sel_path, encoding="utf-8"))
    if sel.get("protocolSha256") != digest or sel.get("outcome") != "SELECTED" or len(sel.get("lakes") or []) != SLOTS:
        raise SystemExit("REFUSED: selection does not match this protocol or is not SELECTED with 5 lakes")
    st = V1.sha256_file(stations_path)
    if st != PINNED["stationsReviewed"] or sel.get("stationFileSha256") != st or rec["inputs"].get("stationReviewed") != st:
        raise SystemExit("REFUSED: the station file differs from the pinned v6 stations.reviewed.csv")
    return sel, V1.sha256_file(sel_path)


def cmd_fetch_forcing(p: dict, digest: str, L, sel_path: str, stations: str, owner_direction: str, out: str) -> dict:
    """v6's fetch-forcing body behind the v7 gate."""
    sel, sel_sha = load_selection_for_step_b(p, L, sel_path, stations, digest, owner_direction)
    names = [V6.forcing_file(l["lakeId"]) for l in sel["lakes"]]
    V6._refuse_existing(out, ["forcing.provenance.json"] + names)

    def fetch(receive):
        prov = []
        for l in sel["lakes"]:
            params = V6.forcing_params(p, sel, l["lakeId"])
            body = V6._get_bytes(V1.OPEN_METEO, params)
            receive(V6.forcing_file(l["lakeId"]), body)
            V6.check_forcing(json.loads(body), [d for lid, _, d in V6.counted_casts(sel) if lid == l["lakeId"]])
            V6._save(out, V6.forcing_file(l["lakeId"]), body, V1.OPEN_METEO, params, prov)
        V1.write_provenance(out, "forcing.provenance.json", prov)
    return V6._fetch_step(L, "fetch-forcing", sel_sha, out, "forcing.provenance.json", names, fetch)


def cmd_fetch_results(p: dict, digest: str, L, sel_path: str, stations: str, owner_direction: str, out: str) -> dict:
    """v6's fetch-results body behind the v7 gate."""
    sel, sel_sha = load_selection_for_step_b(p, L, sel_path, stations, digest, owner_direction)
    V6._refuse_existing(out, ["results.provenance.json", "results"])
    qs = V6.result_queries(sel)

    def fetch(receive):
        prov, url = [], V1.WQP.format(kind="Result")
        for q in qs:
            body = V6._get_bytes(url, q["params"])
            receive(q["file"], body)
            V6._save(out, q["file"], body, url, q["params"], prov)
        V1.write_provenance(out, "results.provenance.json", prov)
    return V6._fetch_step(L, "fetch-results", sel_sha, out, "results.provenance.json", [q["file"] for q in qs], fetch)


def _rmse_bias(errs: list) -> dict:
    n = len(errs)
    return {"n": n, "rmseC": round(math.sqrt(sum(e * e for e in errs) / n), 4), "biasC": round(sum(errs) / n, 4)}


def season_metrics(pairs_by_lake: dict) -> dict:
    """Reported only (protocol metrics.reported): RMSE and bias (M0 - truth) per season pooled over every paired cast of the selected
    lakes, and per lake per season; a season is reported only with >= MIN_PER_SEASON paired casts."""
    pooled, per = {}, {}
    for lid, pairs in pairs_by_lake.items():
        for d, m, t in pairs:
            pooled.setdefault(season(d), []).append(m - t)
            per.setdefault(lid, {}).setdefault(season(d), []).append(m - t)
    keep = lambda by: {s: _rmse_bias(by[s]) for s in SEASONS if len(by.get(s, [])) >= MIN_PER_SEASON}
    return {"seasonPooled": keep(pooled), "seasonPerLake": {lid: keep(by) for lid, by in sorted(per.items())}}


def compare(p: dict, sel: dict, results: list[dict], forcing: dict) -> dict:
    """v6's comparison (production M0, v6 truth values and sufficiency rules) over the 5 selected lakes, plus per-season metrics."""
    m0_daily, m0_for_date, m0_sha = V1.m0_functions()
    truth, rejects, not_returned = V6.truth_values(sel, results)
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
    return {"labels": LABELS, "protocolId": p["protocolId"], "step": "B_compare_v7", "valuesOpened": True,
            "model": "surface-energy-balance-v2 (M0, k = 0.09)", "m0ImplementationSha256": m0_sha, "perLake": per,
            "perLakePass": lake_pass, "pooledEqualLakeRmseC": None if pooled is None else round(pooled, 4), "outcome": outcome,
            **season_metrics(pairs_by_lake), "authoritativeScoresUnchanged": True,
            "scoreImpact": "none: the frozen water-temp block changes only by an owner decision in a separate change; results are evidence for Michael to approve"}


def cmd_compare(p: dict, digest: str, L, sel_path: str, stations: str, results_dir: str, forcing_dir: str,
                owner_direction: str, out: str, publish) -> dict:
    """A result step. Every check (ledger inputs, provenance) runs before begin; once it computes it is never aborted."""
    if os.path.exists(out):
        raise SystemExit("REFUSED: a comparison result already exists; compare is write-once")
    sel, sel_sha = load_selection_for_step_b(p, L, sel_path, stations, digest, owner_direction)
    _completed(L, "fetch-results")
    _completed(L, "fetch-forcing")
    exp_results = {q["file"]: q["params"] for q in V6.result_queries(sel)}
    exp_forcing = {V6.forcing_file(l["lakeId"]): V6.forcing_params(p, sel, l["lakeId"]) for l in sel["lakes"]}
    L.check_inputs("fetch-results", STEP_KEYS["fetch-results"], {n: Path(results_dir, n) for n in list(exp_results) + ["results.provenance.json"]})
    L.check_inputs("fetch-forcing", STEP_KEYS["fetch-forcing"], {n: Path(forcing_dir, n) for n in list(exp_forcing) + ["forcing.provenance.json"]})
    rhash = V6.verify_against_provenance(results_dir, "results.provenance.json", exp_results, V6._listing(results_dir, "results"),
                                         V1.WQP.format(kind="Result"))
    fhash = V6.verify_against_provenance(forcing_dir, "forcing.provenance.json", exp_forcing, V6._listing(forcing_dir, None, ".forcing.json"),
                                         V1.OPEN_METEO)
    inputs = {"selection.json": sel_sha, **{f"results/{k}": v for k, v in rhash.items()}, **{f"forcing/{k}": v for k, v in fhash.items()}}

    def compute():
        results = []
        for f in sorted(exp_results):
            results += V1.read_csv(os.path.join(results_dir, f))
        forcing = {l["lakeId"]: json.load(open(os.path.join(forcing_dir, V6.forcing_file(l["lakeId"])), encoding="utf-8")) for l in sel["lakes"]}
        rec = compare(p, sel, results, forcing)
        rec.update({"protocolSha256": digest, "selectionSha256": sel_sha, "stationFileSha256": sel["stationFileSha256"],
                    "inputSha256": {k: v for k, v in inputs.items() if k != "selection.json"}, "ownerDirection": owner_direction})
        V6._write_once(out, rec)
        summary = {"outcome": rec["outcome"], "pooledEqualLakeRmseC": rec["pooledEqualLakeRmseC"], "perLakePass": rec["perLakePass"],
                   "failed": {k: v["failed"] for k, v in rec["perLake"].items() if v["failed"]}}
        return rec, {"compare.json": V1.sha256_file(out)}, summary
    return V6._run_result(L, "compare", {}, inputs, compute, publish)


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
    s = sub.add_parser("select"); s.add_argument("--census", required=True); s.add_argument("--exclusions", required=True)
    s.add_argument("--stations", required=True); s.add_argument("--out", required=True)
    for name in ("fetch-forcing", "fetch-results", "compare"):
        s = sub.add_parser(name); s.add_argument("--selection", required=True)
        s.add_argument("--stations", required=True); s.add_argument("--owner-direction"); s.add_argument("--out", required=True)
        if name == "compare":
            s.add_argument("--results", required=True); s.add_argument("--forcing", required=True)
    a = ap.parse_args(argv)
    p, digest = load_protocol(a.protocol)
    check_ledger_constants(p)
    outs = [getattr(a, "out", None), getattr(a, "results", None), getattr(a, "forcing", None)]
    if a.cmd in ("anchor", "select", "compare") and getattr(a, "out", None):
        outs[0] = os.path.dirname(os.path.abspath(a.out))
    try:
        L = open_ledger(digest, outs, a.cortex_home) if a.cmd != "verify" else None
        if a.cmd == "verify":
            res = {"protocolId": p["protocolId"], "sha256": digest, "registeredSha256": REGISTERED_SHA256, "censusCutoff": CUTOFF,
                   "resultSteps": sorted(RESULT_STEPS), "keys": STEP_KEYS, "minimums": p["minimums"], "seasonRule": p["seasonRule"],
                   "pinnedInputs": {k: {"path": v["path"], "sha256": v["sha256"]} for k, v in p["inputs"]["files"].items()},
                   "stepBAuthority": p["stepBAuthority"]["id"], "status": "OK"}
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
        elif a.cmd == "select":
            r = cmd_select(p, digest, L, a.census, a.exclusions, a.stations, a.out, V6._publisher(a, a.out))
            res = {"outcome": r["outcome"], "lakes": [(l["lakeId"], l["qualifyingCasts"], l["seasonCounts"]) for l in r["lakes"]],
                   "total": r["total"], "selectionSha256": V1.sha256_file(a.out)}
        elif a.cmd == "fetch-forcing":
            res = cmd_fetch_forcing(p, digest, L, a.selection, a.stations, a.owner_direction, a.out)
        elif a.cmd == "fetch-results":
            res = cmd_fetch_results(p, digest, L, a.selection, a.stations, a.owner_direction, a.out)
        else:
            r = cmd_compare(p, digest, L, a.selection, a.stations, a.results, a.forcing, a.owner_direction, a.out, V6._publisher(a, a.out))
            res = {k: r[k] for k in ("outcome", "pooledEqualLakeRmseC", "perLakePass", "seasonPooled")}
        if L is not None:
            res = {"result": res, "ledger": L.audit()}
    except RL.LedgerRefusal as e:
        raise SystemExit(f"REFUSED (run ledger): {e}")
    print(json.dumps(res, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
