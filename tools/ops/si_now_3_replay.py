"""SI-NOW-3: replay Sector Intelligence's freshness labels, facts and abstentions over its stored production runs. Offline and read-only.

Protocol: ../SI_NOW_3_PREREGISTRATION.md. For every stored `sector-intelligence-central` run at time t, the specialist states as they stood at t are
rebuilt from the stored Lake, Water Temp and Water Clarity artifacts. A stored run is published later by the Publisher, so "the latest run started before
t" is NOT what SI read; the artifact is identified by the input timestamps the SI run recorded (Lake: the registry's last successful run; other Brains and
the pilots: the state's own time). Only that identity is taken from the record, never a label. What cannot be identified is counted and left out.
Wind has no stored run, Clarity none before 2026-12-14 and early runs no presence: for the pilots those inputs are rebuilt from the values and times the
SI run recorded, again without its labels. The code under test (--runtime) then labels every lake.

  --mode fidelity   the labels must equal the ones that run really published (use the OLD runtime): proves the rebuild
  --mode score      the labels, facts and abstentions must equal the oracle's

The oracle is written from the Brain contracts and research/CHARTER.json, reads the specialist STATES (never the fleet slots the code reads for its
labels), and imports nothing from the code under test. Every miss is written to --out, uncapped.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import hashlib
import json
import os
import re
import sys

JOBS = ("lake-central", "water-temp-central", "water-clarity-central")
SI_JOB = "sector-intelligence-central"
PILOTS = ("Guntersville_AL", "Wheeler_AL", "Wilson_AL", "Pickwick_Lake_TN", "Lake_Hartwell_SC")
SNAPSHOT = {"lake": "lakeState", "waterTemp": "waterTemperature", "waterClarity": "waterClarity"}
PARTS = ("slots", "readiness", "modelVersions")
FIELD = {**SNAPSHOT, "wind": "wind"}
BRAIN_OF = {"lake": "lake-brain", "waterTemp": "water-temp", "waterClarity": "water-clarity", "wind": "wind"}
KEEP = re.compile(r"^/lakes/[^/]+/(states/(lake|waterTemp|waterClarity)|speciesPresence)$"
                  r"|^/lakeFleet/[^/]+/(slots|readiness|modelVersions)/(lake|waterTemp|waterClarity)$")


def when(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")) if isinstance(s, str) else None


def run_ms(path):
    return int(path.split(os.sep)[-2].split("_")[1])


def mutations(raw):
    return {m["path"]: m.get("value") for s in json.loads(raw)["sections"] for m in s["mutations"]}


def read(path):
    with open(path, "rb") as fh:
        return fh.read()


def generated(state):
    """The time a specialist state says it was generated."""
    return (state.get("provenance") or {}).get("generatedAt") or (state.get("freshness") or {}).get("generatedAt") or state.get("generatedAt")


def from_record(slot, seen):
    """A specialist state rebuilt from the values and time an SI run recorded for it. Its recorded status, stale flag and age are NOT carried over."""
    val = seen.get("values") or {}
    state = {**val, "kind": seen.get("kind"), "provenance": {"generatedAt": seen["generatedAt"], "readiness": seen.get("readiness")}}
    if slot == "wind":
        state["analysis"] = {"sustainedMph": val.get("sustainedMph"), "product": val.get("analysisProduct")}
    return state


def oracle_fresh(slot, state, dep, now, *, per_state_age):
    """May this specialist state be called fresh at `now`? The Brain did not flag it stale, it has a value, and it is inside the Brain's own
    staleAfterHours. Lake re-judges every level on each run, so its label ages by the run (platform AGE_EXEMPT rule); the evaluation
    (`per_state_age`) reads the state itself, so there every slot ages by the state's own generatedAt."""
    if not state:
        return False
    limit, fr = dep.get("staleAfterHours"), state.get("freshness") or {}
    if limit is None or fr.get("stale") or state.get("stale"):
        return False
    if str(state.get("kind") or state.get("stateType") or "").upper() == "UNAVAILABLE":
        return False
    if per_state_age and (state.get("evidenceStale") or fr.get("evidenceStale")):
        return False
    if slot == "lake" and not per_state_age:
        stamp = when(dep.get("lastUpdatedAt"))
    else:
        stamp = when(generated(state))
    if stamp is None:
        return False
    hours = (now - stamp).total_seconds() / 3600
    return -1 / 6 <= hours <= float(limit)                 # strict (SI-NOW-3b); SI-NOW-3 allowed 0.05 h, which was wrong


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", required=True)
    ap.add_argument("--runtime", required=True)
    ap.add_argument("--mode", choices=("fidelity", "score"), required=True)
    ap.add_argument("--until-ms", type=int, required=True)
    ap.add_argument("--out", help="new local file for the full result (create-only)")
    a = ap.parse_args(argv)
    sys.path.insert(0, os.path.abspath(a.runtime))
    import evaluation as ev
    import sector_intelligence_brain as sib

    paths = {j: sorted(((run_ms(f), f) for f in glob.glob(os.path.join(a.runs, j, "*", "artifact.json")))) for j in JOBS}
    digest = hashlib.sha256()
    lake_feed, by_time = [], collections.defaultdict(dict)          # by_time[(slot, lake)][a time in that version] -> the version
    for j in JOBS:
        for _, f in paths[j]:
            raw = read(f)
            m = mutations(raw)
            if j == "lake-central":
                lake_feed.append((when(m["/brains/lake-brain/lastSuccessfulRun"]), f))
                for k in PILOTS:
                    v = m.get(f"/lakes/{k}/states/lake")
                    if v:
                        by_time[("lake", k)][generated(v)] = {"state": v}
                continue
            for p, v in m.items():
                q = p.split("/")
                if p.startswith("/lakes/") and q[3] == "states" and q[4] in SNAPSHOT and v:
                    row = {part: m.get(f"/lakeFleet/{q[2]}/{part}/{q[4]}") for part in PARTS}
                    ver = {"state": v, **row}
                    for t in {generated(v), (row["slots"] or {}).get("lastUpdatedAt")} - {None}:
                        by_time[(q[4], q[2])][t] = ver
    lake_feed.sort()
    si = sorted((run_ms(f), f) for f in glob.glob(os.path.join(a.runs, SI_JOB, "*", "artifact.json")) if run_ms(f) <= a.until_ms)
    db, pos, tally, misses = {}, 0, collections.Counter(), []
    ready_per_run, pilot_fresh = [], collections.Counter()

    def check(kind, run, lake, got, want):
        tally[(kind, "ok" if got == want else "miss")] += 1
        if got != want:
            misses.append({"kind": kind, "run": run, "lake": lake, "got": got, "want": want})

    for ms, path in si:
        raw = read(path)
        digest.update(raw)
        rec = mutations(raw)
        now, deps = when(rec["/brains/sector-intelligence/lastSuccessfulRun"]), rec["/brains/sector-intelligence/dependencies"]
        lake_run = when(deps["lake-brain"].get("lastUpdatedAt"))      # the Lake publication this run read
        while pos < len(lake_feed) and lake_feed[pos][0] <= lake_run:
            raw = read(lake_feed[pos][1])
            digest.update(raw)
            db.update({p: v for p, v in mutations(raw).items() if KEEP.match(p)})
            pos += 1
        lake_known = pos > 0 and lake_feed[pos - 1][0] == lake_run
        tally[("lake publication identified", "yes" if lake_known else "no")] += 1
        states = {p.split("/")[2]: v for p, v in rec.items() if p.endswith("/states/intelligence")}
        species = {}                                          # as the run itself recorded it for the pilots
        for k in PILOTS:
            for sid, r in (((states.get(k) or {}).get("inputs") or {}).get("biology") or {}).get("species", {}).items():
                species[sid] = {"assessment": r.get("assessment"), "researchMaturity": r.get("researchMaturity"),
                                "knowledge": {"overallRounded": r.get("knowledgeScore"), "rubric": r.get("knowledgeRubric")}}
        ready = 0
        for k, recorded in states.items():
            pilot, was = k in PILOTS, recorded["inputs"]
            st, fleet = {}, {part: {} for part in PARTS}
            for s in SNAPSHOT:
                seen = was.get(s) or {}
                if s == "lake" and not pilot:
                    v = lake_known and {"state": db.get(f"/lakes/{k}/states/lake"), **{part: db.get(f"/lakeFleet/{k}/{part}/lake") for part in PARTS}}
                else:
                    v = by_time[(s, k)].get(seen.get("generatedAt") or seen.get("lastUpdatedAt"))
                if pilot and not v and seen.get("generatedAt"):
                    v = {"state": from_record(s, seen)}
                    tally[(f"pilot state from the record:{s}", "used")] += 1
                if v and v.get("state"):
                    st[s] = v["state"]
                    for part in PARTS:
                        if v.get(part):
                            fleet[part][s] = v[part]
            if recorded.get("kind") != "evaluated" or a.mode == "score":            # 1. the per-lake input labels
                got = sib.lake_inputs(fleet, deps, now)
                for s in SNAPSHOT:
                    if pilot and not fleet["slots"].get(s):
                        continue                              # the record holds the pilot's state, not its fleet slot
                    label = (was.get(s) or {}).get("status")
                    if not st.get(s):
                        tally[(f"label:{s}", f"not identified (published as {label})" if label != "NOT_PUBLISHED" else "never published")] += 1
                    elif a.mode == "fidelity":
                        check(f"label:{s}", ms, k, got[s]["status"], label)
                    else:
                        check(f"label:{s}", ms, k, got[s]["status"],
                              "PUBLISHED" if oracle_fresh(s, st[s], deps[BRAIN_OF[s]], now, per_state_age=False) else "STALE")
            if a.mode == "fidelity" and not pilot:                             # 2. the evaluation
                continue
            snap = {SNAPSHOT[s]: v for s, v in st.items()}
            w = was.get("wind") or {}
            if pilot and w.get("generatedAt"):
                snap["wind"] = from_record("wind", w)
            presence = db.get(f"/lakes/{k}/speciesPresence")
            if pilot and not presence:
                presence = {sid: {"presenceState": r.get("presenceState"), "confidence": r.get("presenceConfidence")}
                            for sid, r in ((was.get("biology") or {}).get("species") or {}).items()}
            if not snap and not presence:
                continue
            e = ev.evaluate(recorded["lakeId"], snapshot=snap, fleet_row=fleet, presence=presence, species=species, deps=deps, cat={}, serving={}, now=now)
            stated = sorted(d["slot"] for d in e.get("drivers", []))
            if a.mode == "fidelity":
                for s in ev.CONDITION_SLOTS:
                    check(f"pilot input:{s[1]}", ms, k, e["inputs"][s[1]]["status"], recorded["inputs"][s[1]]["status"])
                check("pilot input:biology", ms, k, e["inputs"]["biology"]["status"], recorded["inputs"]["biology"]["status"])
                check("pilot facts", ms, k, stated, sorted(d["slot"] for d in recorded.get("drivers", [])))
                continue
            fresh = {s for s in FIELD if oracle_fresh(s, snap.get(FIELD[s]), deps[BRAIN_OF[s]], now, per_state_age=True)}
            group = "pilots" if pilot else "other lakes"
            for s in FIELD:
                if snap.get(FIELD[s]):
                    check(f"evaluation input:{s}:{group}", ms, k, e["inputs"][s]["status"] == "PUBLISHED", s in fresh)
            bio = bool(presence) and all((species.get(sid) or {}).get("researchMaturity") not in (None, "NOT_STARTED")
                                         and species[sid]["assessment"] != "NOT_ASSESSED" for sid in presence)
            n = len(fresh) + bio
            check(f"abstention:{group}", ms, k, "ABSTAINED" in e["provenance"]["qualityFlags"], n < 3)
            check(f"facts stated only when 3 fresh:{group}", ms, k, bool(stated), n >= 3)
            check(f"no stale fact:{group}", ms, k, [s for s in stated if s != "biology" and s not in fresh], [])
            check(f"no stale input used:{group}", ms, k, [s for s in e.get("inputsUsed", {}) if s != "biology" and s not in fresh], [])
            if pilot:
                pilot_fresh[n] += 1
            ready += (not pilot) and n >= 3
        ready_per_run.append(ready)
    kinds = sorted({k for k, _ in tally})
    s = sorted(ready_per_run)
    out = {"mode": a.mode, "siRuns": len(si), "firstRunMs": si[0][0], "lastRunMs": si[-1][0], "inputDigest": digest.hexdigest(),
           "tally": {k: {r: n for (kk, r), n in sorted(tally.items()) if kk == k} for k in kinds},
           "checks": sum(n for (_, r), n in tally.items() if r in ("ok", "miss")), "misses": len(misses),
           "missesByKind": dict(collections.Counter(m["kind"] for m in misses)), "pilotFreshInputs": dict(sorted(pilot_fresh.items())),
           "otherLakesReadyPerRun": {"min": s[0], "median": s[len(s) // 2], "max": s[-1], "last": ready_per_run[-1]}}
    print(json.dumps(out | {"firstMisses": misses[:10]}, indent=1))
    if a.out:
        with open(a.out, "x") as fh:
            json.dump(out | {"allMisses": misses}, fh, indent=1)
    return 0 if not misses else 1


if __name__ == "__main__":
    sys.exit(main())
