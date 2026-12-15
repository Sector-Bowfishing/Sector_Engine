#!/usr/bin/env python3
"""Lake gauge census, run 2 mechanics: one state at a time, each with its own request budget, resumable (Sector_Ops #51, Engine
overnight 2026-12-15, Job 4). CODE ONLY: nothing here has been run.

Why: census run 1 (LGC-2026-12-01.1) spent its single 12,000-request budget on the first 152 of 648 lakes and stopped. Here every
state gets its own budget, so one expensive state can no longer starve every state after it, and a state that runs out is simply
run again later.

How it works (every request still goes through lake_gauge_census.Fetcher: GET-only, allowlisted hosts, robots.txt, rate limit,
notBefore, write-once outputs; the discovery, classification and summary code is lake_gauge_census's, unchanged):
  * The rules file must be a registered rules file (its committed `.sha256` sidecar must match) that declares
    `fetch.maxRequestsPerState`. The current LGC-2026-12-01.1 rules do not, so this tool refuses them: a counted run 2 needs a new
    pre-registration (a new rules id with the per-state budget, and its ledger binding), which is a research step, not code.
  * Controls run once, first, with their own per-state-sized budget, and are written once to <out>/controls.json. The providers they
    disable stay disabled for every state (run_census(..., disabled=...)). A later invocation reads that file instead of re-running them.
  * Lakes are grouped by their directory `state`; states run in alphabetical order. Each state attempt gets a fresh Fetcher whose
    budget is `maxRequestsPerState`, and writes census.json, census.summary.json, robots.json and requests.jsonl write-once to
    <out>/states/<ST>/attempt-<n>/.
  * A state is DONE when an attempt discovered every one of its lakes without exhausting its budget; then <out>/states/<ST>/state.done.json
    is written once. A later invocation skips DONE states and re-runs the others (budget exhausted, error or never started).
  * Resume from where it stopped: all attempts share one response cache (<out>/cache, lake_gauge_census.Fetcher's cache). A cached
    response is replayed without a request and does not count against the budget, so a re-run of a state that ran out replays what it
    already fetched and spends its new budget on the lakes it had not reached. (USGS IV time stamps are never cached, as in run 1.)
  * Every invocation writes a combined manifest once, <out>/manifest-<n>.json: per state its status, latest attempt, output sha256s,
    requests and lakes discovered/targeted, plus totals. The newest manifest covers every state.

  python3 tools/research/lake_gauge_census_by_state.py plan   --rules R.json                    # offline: states, lakes, budget
  python3 tools/research/lake_gauge_census_by_state.py run    --rules R.json --out DIR [--states AL TN] [--max-states N]
  python3 tools/research/lake_gauge_census_by_state.py status --out DIR                         # offline: latest manifest

It never writes Firebase, buckets, bindings, accepted lists, the knowledge release or any score. It writes only under --out.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lake_gauge_census as LGC  # noqa: E402

DONE = "state.done.json"
SCHEMA = "sector-lake-gauge-census-by-state-v1"


class Refusal(SystemExit):
    pass


# ------------------------------------------------------------------------------------------------------------------ rules
def load_rules_file(path: str) -> tuple[dict, str]:
    """A registered rules file (sha256 equal to its committed sidecar) that declares fetch.maxRequestsPerState."""
    digest = LGC.sha256_file(path)
    side = path + ".sha256"
    if not os.path.exists(side):
        raise Refusal(f"REFUSED: no committed hash sidecar {os.path.basename(side)}")
    expected = open(side, encoding="utf-8").read().split()[0]
    if digest != expected:
        raise Refusal(f"REFUSED: rules sha256 {digest} != pre-registered {expected}")
    rules = json.load(open(path, encoding="utf-8"))
    per_state(rules)
    return rules, digest


def per_state(rules: dict) -> int:
    n = (rules.get("fetch") or {}).get("maxRequestsPerState")
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        raise Refusal(f"REFUSED: rules {rules.get('rulesId')} declare no fetch.maxRequestsPerState: a per-state census needs a rules "
                      "registration that sets it (LGC-2026-12-01.1 does not)")
    return n


def state_rules(rules: dict) -> dict:
    """The rules one state's Fetcher runs under: identical, except maxRequests is the per-state budget."""
    r = copy.deepcopy(rules)
    r["fetch"]["maxRequests"] = per_state(rules)
    return r


# ------------------------------------------------------------------------------------------------------------------ layout
def states_of(lakes: list[dict]) -> dict[str, list[str]]:
    """{state: [lakeId, ...]} in alphabetical state order, lakes in directory order."""
    out: dict[str, list[str]] = {}
    for l in lakes:
        out.setdefault(str(l.get("state") or "??"), []).append(l["lakeId"])
    return {k: out[k] for k in sorted(out)}


def state_dir(out: str, st: str) -> str:
    return os.path.join(out, "states", st)


def done_record(out: str, st: str) -> dict | None:
    p = os.path.join(state_dir(out, st), DONE)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def attempts(out: str, st: str) -> list[int]:
    return sorted(int(p.rsplit("-", 1)[1]) for p in glob.glob(os.path.join(state_dir(out, st), "attempt-*")))


def latest_summary(out: str, st: str) -> dict | None:
    a = attempts(out, st)
    if not a:
        return None
    p = os.path.join(state_dir(out, st), f"attempt-{a[-1]}", "census.summary.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def _write_json_once(path: str, obj) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return LGC._write_once(path, json.dumps(obj, indent=1, default=str).encode())


# ------------------------------------------------------------------------------------------------------------------ run
def controls(rules: dict, out: str, now: dt.datetime, registry: str | None, usgs_api: str, tt: dict, transport=None,
             sleep=time.sleep, skip: bool = False) -> dict:
    """The providers the positive controls disable, from <out>/controls.json, or by running the controls once (own budget)."""
    path = os.path.join(out, "controls.json")
    if os.path.exists(path):
        return json.load(open(path, encoding="utf-8"))
    if skip:
        return {"skipped": True, "disabledByControls": {}}
    fetcher = LGC.Fetcher(state_rules(rules), out=out, transport=transport, sleep=sleep, now=lambda: now)
    census = LGC.Census(rules, fetcher, now, usgs_api)
    ids = {c["lakeId"] for c in LGC.CONTROLS}
    targets = {t["lakeId"]: dict(t) for t in tt["lakes"] if t["lakeId"] in ids}
    try:
        census.load_geometry(list(targets.values()), registry)
    except Exception as ex:  # noqa: BLE001 - the lakes stay POINT_ONLY, as in run_census
        census.errors.append({"stage": "geometry", "error": str(ex)[:300]})
    res = LGC.run_controls(census, targets)
    res.update({"errors": census.errors, "requests": fetcher.count, "cacheHits": fetcher.cache_hits})
    _write_json_once(path, res)
    return res


def run_state(rules: dict, digest: str, st: str, lake_ids: list[str], out: str, now: dt.datetime, registry: str | None, usgs_api: str,
              tt: dict, disabled: dict, transport=None, sleep=time.sleep, evidence: dict | None = None) -> dict:
    """One attempt for one state with its own budget. Always writes its outputs; marks the state DONE only when it is complete."""
    n = (attempts(out, st) or [0])[-1] + 1
    fetcher = LGC.Fetcher(state_rules(rules), out=out, transport=transport, sleep=sleep, now=lambda: now)   # shared cache: <out>/cache
    rec = {"state": st, "attempt": n, "lakesTargeted": len(lake_ids)}
    try:
        result = LGC.run_census(rules, digest, fetcher, now, registry, only=lake_ids, usgs_api=usgs_api, skip_controls=True,
                                targets_table=tt, evidence=evidence, disabled=disabled)
    except LGC.Refused as ex:
        if fetcher.exhausted:      # the budget ran out where run_census does not catch it: this state stays not done
            rec.update(status="BUDGET_EXHAUSTED", error=str(ex)[:300], requests=fetcher.count)
            return rec
        raise                      # e.g. a request before notBefore: nothing more can run in this invocation
    except Exception as ex:        # noqa: BLE001 - recorded; this state stays not done and the next state runs
        rec.update(status="ERROR", error=f"{type(ex).__name__}: {str(ex)[:300]}", requests=fetcher.count)
        return rec
    result["byState"] = {"state": st, "attempt": n, "maxRequestsPerState": per_state(rules)}
    shas = LGC.write_outputs(os.path.join(state_dir(out, st), f"attempt-{n}"), result, fetcher)
    s = result["summary"]
    complete = not s["budgetExhausted"] and s["lakesDiscovered"] == s["lakesTargeted"] == len(lake_ids)
    rec.update(status="DONE" if complete else ("BUDGET_EXHAUSTED" if s["budgetExhausted"] else "INCOMPLETE"), outputs=shas,
               requests=fetcher.count, cacheHits=fetcher.cache_hits, lakesDiscovered=s["lakesDiscovered"])
    if complete:
        _write_json_once(os.path.join(state_dir(out, st), DONE), {k: rec[k] for k in ("state", "attempt", "outputs", "requests",
                                                                                     "cacheHits", "lakesDiscovered", "lakesTargeted")})
    return rec


def manifest(rules: dict, digest: str, out: str, groups: dict[str, list[str]], now: dt.datetime, this_run: dict[str, dict]) -> dict:
    states = {}
    for st, ids in groups.items():
        d = done_record(out, st)
        latest = latest_summary(out, st)
        row = {"lakesTargeted": len(ids), "attempts": attempts(out, st), "ranThisInvocation": st in this_run}
        if d:
            row.update(status="DONE", attempt=d["attempt"], outputs=d["outputs"], lakesDiscovered=d["lakesDiscovered"])
        elif st in this_run:
            row.update({k: v for k, v in this_run[st].items() if k in ("status", "attempt", "outputs", "error", "lakesDiscovered")})
        elif latest:
            row.update(status="BUDGET_EXHAUSTED" if latest["summary"].get("budgetExhausted") else "INCOMPLETE",
                       lakesDiscovered=latest["summary"].get("lakesDiscovered"))
        else:
            row["status"] = "NOT_STARTED"
        if st in this_run:
            row["requestsThisInvocation"] = this_run[st].get("requests")
        states[st] = row
    tally = {}
    for r in states.values():
        tally[r["status"]] = tally.get(r["status"], 0) + 1
    return {"schema": SCHEMA, "labels": LGC.LABELS, "rulesId": rules.get("rulesId"), "rulesSha256": digest,
            "maxRequestsPerState": per_state(rules), "generatedAt": now.isoformat(timespec="seconds"),
            "states": states, "totals": {"states": len(states), "byStatus": tally,
                                         "lakesTargeted": sum(r["lakesTargeted"] for r in states.values()),
                                         "lakesInDoneStates": sum(r["lakesTargeted"] for r in states.values() if r["status"] == "DONE"),
                                         "requestsThisInvocation": sum(r.get("requests") or 0 for r in this_run.values())},
            "valuesRead": "none (USGS IV time stamps only; values dropped at parse time)"}


def run_by_state(rules: dict, digest: str, out: str, now: dt.datetime, registry: str | None = LGC.REGISTRY_BASE, usgs_api: str = "auto",
                 transport=None, sleep=time.sleep, states: list[str] | None = None, max_states: int | None = None,
                 targets_table: dict | None = None, evidence: dict | None = None, skip_controls: bool = False) -> dict:
    per_state(rules)
    if now < LGC.not_before(rules):
        raise Refusal(f"REFUSED: the census may not run before {rules['notBefore']} ({rules.get('notBeforeReason')})")
    tt = targets_table or LGC.load_targets()
    groups = states_of(tt["lakes"])
    unknown = sorted(set(states or []) - set(groups))
    if unknown:
        raise Refusal(f"REFUSED: no directory lakes in state(s) {unknown}")
    os.makedirs(out, exist_ok=True)
    ctl = controls(rules, out, now, registry, usgs_api, tt, transport, sleep, skip=skip_controls)
    disabled = dict(ctl.get("disabledByControls") or {})
    this_run: dict[str, dict] = {}
    try:
        for st, ids in groups.items():
            if states and st not in states:
                continue
            if done_record(out, st):
                continue
            if max_states is not None and len(this_run) >= max_states:
                break
            print(f"  state {st}: {len(ids)} lakes, budget {per_state(rules)}", file=sys.stderr)
            this_run[st] = run_state(rules, digest, st, ids, out, now, registry, usgs_api, tt, disabled, transport, sleep, evidence)
    finally:   # a manifest is written even when a refusal stops the invocation
        doc = manifest(rules, digest, out, groups, now, this_run)
        n = len(glob.glob(os.path.join(out, "manifest-*.json"))) + 1
        doc["invocation"] = n
        _write_json_once(os.path.join(out, f"manifest-{n}.json"), doc)
    return doc


def latest_manifest(out: str) -> dict | None:
    ms = sorted(glob.glob(os.path.join(out, "manifest-*.json")), key=lambda p: int(p.rsplit("-", 1)[1].split(".")[0]))
    return json.load(open(ms[-1], encoding="utf-8")) if ms else None


# ------------------------------------------------------------------------------------------------------------------ cli
def main(argv=None, now: dt.datetime | None = None, transport=None, sleep=time.sleep) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--rules", required=True)
    r = sub.add_parser("run")
    r.add_argument("--rules", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--states", nargs="*")
    r.add_argument("--max-states", type=int)
    s = sub.add_parser("status")
    s.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "status":
            m = latest_manifest(a.out)
            print(json.dumps(m["totals"] if m else {"manifest": None}, indent=1))
            return 0
        rules, digest = load_rules_file(a.rules)
        if a.cmd == "plan":
            groups = states_of(LGC.load_targets()["lakes"])
            print(json.dumps({"rulesId": rules.get("rulesId"), "maxRequestsPerState": per_state(rules), "states": len(groups),
                              "lakes": sum(len(v) for v in groups.values()), "largestState": max(groups.items(), key=lambda kv: len(kv[1]))[0],
                              "lakesPerState": {k: len(v) for k, v in groups.items()}}, indent=1))
            return 0
        doc = run_by_state(rules, digest, a.out, now or dt.datetime.now(dt.timezone.utc), transport=transport, sleep=sleep,
                           states=a.states, max_states=a.max_states)
        print(json.dumps(doc["totals"], indent=1))
        return 0
    except Refusal as ex:
        print(str(ex), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
