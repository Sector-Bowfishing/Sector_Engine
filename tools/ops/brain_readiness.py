#!/usr/bin/env python3
"""Read-only Brain readiness: six gates per registered Brain, from real evidence (Sector_Ops #51, owner batch 2026-12-14, item 4).

Output: JSON in the shape of the Engine Brain Readiness page (one row per Brain: brain, pct, gates "✓|½|✗|…", strength, strength_note, …),
plus per-gate detail. A gate with no evidence is UNVERIFIED: it scores 0 and is listed in `unverified`. Nothing is ever guessed up.

Evidence (all reads; this tool never writes anywhere but stdout or --out):
  registered Brains  the control manifest (jobs/brain_platform/.../control_manifest via orchestration.load_manifest)
  /jobs              the Cloud Run job records the orchestrator syncs (code live, last success)
  /control/orchestratorV1/executions   the last 24 h of executions per Brain (runs clean on schedule)
  /control/orchestrator.publication    what the Publisher published per Brain this cycle
  /brains/{id}       each Brain's registry (lastSuccessfulRun, staleAfterHours)
  /control/conditionsSourcesV1         the Engine /conditions probe: which tile is served from the Brain's copy, contract-checked
  /validation/{id}, /scores/{id}       validation status and the published score
  docs/brains/scoring/SCORING.md       frozen scores (strength when no published score)

Sources: --evidence FILE (a JSON object keyed by those RTDB paths, e.g. a saved read) or --rtdb URL (live GETs through a read-only wrapper
that has no write method at all). The gate definitions are in GATES below; they say what counts, and every mark carries the value it read.

Box 2 ("runs clean") also takes two saved, read-only evidence files (Sector_Ops #51, Engine afternoon 2026-12-15):
  --run-history FILE   a `pulse-run-history-v1` file (the Mac mini's Pulse runs, last 24 h; posted on #51 under "Pulse run history for
                       readiness"). Only the Brain's CENTRAL jobs count (research and shadow jobs never do). Used only when its window
                       ended no more than 6 h before the assessment time and not after it.
  --ops-status FILE..  saved `tools/deploy/ops_status.py report` outputs (the ops-status workflow's step summary or log). Their
                       brain-orchestrator executions table gives the orchestrator's own cycles; only `real` (scheduled, not dry-run)
                       completed cycles started in the last 24 h count, and only for Brains that run IN the orchestrator (in-process).
                       Several reports merge by execution name, so hourly runs together cover the day.
Every source that has evidence for a Brain is added up; a Brain with none of them keeps "?".

  python3 tools/ops/brain_readiness.py --evidence snapshot.json [--run-history pulse.json] [--ops-status a.md b.md] \
      [--now 2026-12-14T20:00:00Z] [--out readiness.json]
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "jobs", "brain_platform"))
from sector_brain_platform import orchestration as O  # noqa: E402

SCORING_MD = os.path.join(ROOT, "docs", "brains", "scoring", "SCORING.md")
NODES = ("brains", "jobs", "scores", "validation", "control/orchestratorV1/executions", "control/orchestrator/publication",
         "control/conditionsSourcesV1")
READ_ERRORS = "_readErrors"          # {node: exception type} for nodes a live read could not get (absent from a saved snapshot read)
MARK = {1.0: "✓", 0.5: "½", 0.0: "✗"}
GATES = (
    ("codeLive", "Code live in prod: the Brain's Cloud Run job (or, for an in-process Brain, the orchestrator job) has a /jobs record that ran"),
    ("runsClean", "Runs clean on schedule: last 24 h of runs (orchestrator executions; for in-process Brains, the orchestrator's real cycles "
                  "from ops-status; Pulse central-job runs from the run-history file); all ok ✓, some failed ½, all failed ✗; no executor ✗"),
    ("realValuesOnly", "Real values only: the Engine serves the Brain's tile with status AVAILABLE/ESTIMATE and its contract check passed"),
    ("customerCopyPublishing", "Customer copy publishing: published this cycle, or lastSuccessfulRun within staleAfterHours"),
    ("reachesApp", "Reaches the app: /conditions serves this Brain's tile from the Brain copy (path brain); Engine/app path ✗"),
    ("validatedAgainstBar", "Validated against its bar: validation status VALIDATED or PRODUCTION ✓; any other recorded status ✗"),
)
DISPLAY = {"water-clarity": "Water Clarity", "lake-brain": "Lake level", "water-temp": "Water Temperature", "wind": "Wind", "weather": "Weather",
           "moon": "Moon", "generation": "Generation", "sector-intelligence": "Sector Intelligence", "depth": "Depth",
           "biological-state": "Fish (biological state)", "vegetation": "Vegetation"}
SCORING_NAME = {"Water Temperature": "water-temp", "Water Clarity": "water-clarity", "Wind": "wind"}


def parse_time(s):
    if not isinstance(s, str) or not s:
        return None
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(dt.timezone.utc)
    except ValueError:
        return None


class ReadOnlyRtdb:
    """GET only. There is deliberately no update/put/patch/delete on this object."""

    def __init__(self, url: str):
        from sector_brain_platform import BrainRtdb, TokenProvider
        self._db = BrainRtdb(url, TokenProvider(), brain_id="readiness-readonly")

    def get(self, path: str):
        return self._db.get(path)


def read_evidence(src) -> dict:
    """{node: value} for NODES from a dict (a saved snapshot) or an object with get(path)."""
    if isinstance(src, dict):
        def pick(path):
            if path in src:
                return src[path]
            cur = src
            for part in path.split("/"):
                if not isinstance(cur, dict) or part not in cur:
                    return None
                cur = cur[part]
            return cur
        return {n: pick(n) for n in NODES}
    ev, errors = {}, {}
    for n in NODES:
        try:
            ev[n] = src.get(n)
        except Exception as e:  # noqa: BLE001 - one unreadable node must not abort the run: it is read as absent, so its gates are UNVERIFIED
            ev[n], errors[n] = None, type(e).__name__          # the type only: a message could carry a URL or a header
            print(f"[readiness] read error on {n}: {type(e).__name__}; its gates count as UNVERIFIED", file=sys.stderr, flush=True)
    if errors:
        ev[READ_ERRORS] = errors
    return ev


def frozen_scores(path: str = SCORING_MD) -> dict:
    """brainId -> (value, note) from the 'Frozen scores' table of SCORING.md."""
    out = {}
    try:
        text = open(path, encoding="utf-8").read()
    except OSError:
        return out
    for m in re.finditer(r"^\| ([^|]+?) \| \*\*([0-9.]+) / 10[^|]*\| (\w+) \|", text, re.M):
        bid = SCORING_NAME.get(m.group(1).strip())
        if bid:
            out[bid] = (float(m.group(2)), f"SCORING.md frozen table ({m.group(3)})")
    return out


def _gate(score, value, unverified=False):
    return {"score": 0.0 if unverified else score, "mark": "?" if unverified else MARK[score], "value": value, "unverified": unverified}


def gate_code_live(bid, brain, ev):
    tgt = brain.get("executionTarget") or {}
    kind = tgt.get("kind")
    if kind in (None, "none"):
        return _gate(0.0, f"executionTarget kind {kind!r}: no deployed executor")
    job = tgt.get("job") if kind == "cloud-run-job" else "brain-orchestrator"
    rec = (ev["jobs"] or {}).get(job)
    if not isinstance(rec, dict):
        return _gate(0.0, f"no /jobs/{job} record", unverified=True)
    last = rec.get("lastSuccessfulAt") or rec.get("lastCompletedAt") or rec.get("lastStartedAt")
    if not last:
        return _gate(0.0, f"/jobs/{job} has never run")
    return _gate(1.0, f"/jobs/{job} last ran {last}")


RUN_HISTORY_SCHEMA = "pulse-run-history-v1"
RUN_HISTORY_MAX_AGE_HOURS = 6
OPS_ROW = re.compile(r"^\|\s*(brain-orchestrator-[A-Za-z0-9-]+)\s*\|\s*([a-z-]+)\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|\s*(\d+)\s*\|"
                     r"\s*(\d+)\s*\|\s*(\d+)\s*\|\s*$")


def usable_run_history(doc, now) -> tuple[dict | None, str]:
    """(the file, '') when it is a pulse-run-history-v1 whose window ended within RUN_HISTORY_MAX_AGE_HOURS before `now`; else (None, why)."""
    if not isinstance(doc, dict) or doc.get("schema") != RUN_HISTORY_SCHEMA or not isinstance(doc.get("brains"), dict):
        return None, f"run history is not {RUN_HISTORY_SCHEMA}"
    end = parse_time(doc.get("windowEnd"))
    if end is None:
        return None, "run history has no windowEnd"
    if end > now + dt.timedelta(minutes=10):
        return None, f"run history window ends {doc.get('windowEnd')}, after the assessment time"
    if now - end > dt.timedelta(hours=RUN_HISTORY_MAX_AGE_HOURS):
        return None, f"run history window ended {doc.get('windowEnd')}, more than {RUN_HISTORY_MAX_AGE_HOURS} h before the assessment time"
    return doc, ""


def parse_ops_status(texts) -> list[dict]:
    """brain-orchestrator execution rows from saved ops_status.py reports, merged by execution name (a later report's completed row wins)."""
    rows: dict[str, dict] = {}
    for text in texts or []:
        for line in str(text).splitlines():
            # GitHub log lines carry a timestamp prefix; the table row starts at the first "|".
            m = OPS_ROW.match(line[line.find("|"):].strip()) if "|" in line else None
            if not m:
                continue
            name, kind, created, completed, ok, failed, running = m.groups()
            row = {"name": name, "kind": kind, "created": parse_time(created), "completed": parse_time(completed),
                   "succeeded": int(ok), "failed": int(failed), "running": int(running)}
            if name not in rows or (row["completed"] and not rows[name]["completed"]):
                rows[name] = row
    return sorted(rows.values(), key=lambda r: r["created"] or dt.datetime.min.replace(tzinfo=dt.timezone.utc), reverse=True)


def _orchestrator_executions(bid, ev, now):
    rows = [e for e in (ev["control/orchestratorV1/executions"] or {}).values() if isinstance(e, dict) and e.get("brainId") == bid]
    rows = [e for e in rows if (parse_time(e.get("startedAt")) or now - dt.timedelta(days=9)) > now - dt.timedelta(hours=24)]
    done = [e.get("status") for e in rows if e.get("status") in ("SUCCEEDED", "SKIPPED", "FAILED", "DEGRADED")]
    if not done:
        return None
    bad = sum(1 for x in done if x in ("FAILED", "DEGRADED"))
    return len(done) - bad, bad, f"{len(done) - bad} ok, {bad} failed in 24 h"   # the original wording (orchestrator executions)


def _ops_cycles(cycles, now):
    """The orchestrator's own real, completed cycles started in the last 24 h (cycle-level evidence for in-process Brains)."""
    real = [c for c in cycles or [] if c["kind"] == "real" and c["completed"] and c["running"] == 0 and c["created"]
            and now - dt.timedelta(hours=24) < c["created"] <= now]
    if not real:
        return None
    bad = sum(1 for c in real if c["failed"] > 0 or c["succeeded"] == 0)
    earliest = min(c["created"] for c in real).strftime("%Y-%m-%dT%H:%MZ")
    return len(real) - bad, bad, f"orchestrator cycles (ops-status): {len(real) - bad} ok, {bad} failed, earliest {earliest}"


def _pulse_runs(bid, hist):
    b = (hist or {}).get("brains", {}).get(bid) if hist else None
    if not isinstance(b, dict) or not b.get("centralJobs"):
        return None
    ok, bad = b.get("succeeded24h"), b.get("failed24h")
    if not isinstance(ok, int) or not isinstance(bad, int) or ok + bad == 0:
        return None
    return ok, bad, f"Pulse {', '.join(b['centralJobs'])}: {ok} ok, {bad} failed (window to {hist.get('windowEnd')})"


def gate_runs_clean(bid, brain, ev, now, run_history=None, ops_cycles=None):
    kind = (brain.get("executionTarget") or {}).get("kind")
    if kind in (None, "none"):
        return _gate(0.0, "not scheduled: no executor")
    found = [x for x in (_orchestrator_executions(bid, ev, now),
                         _ops_cycles(ops_cycles, now) if kind == "in-process" else None,
                         _pulse_runs(bid, run_history)) if x]
    if not found:
        return _gate(0.0, "no finished run in the last 24 h in any evidence given", unverified=True)
    ok, bad = sum(x[0] for x in found), sum(x[1] for x in found)
    return _gate(1.0 if bad == 0 else (0.0 if ok == 0 else 0.5), "; ".join(x[2] for x in found))


def _tiles_for(bid, ev):
    doc = ev["control/conditionsSourcesV1"]
    if not isinstance(doc, dict) or not isinstance(doc.get("tiles"), dict):
        return None
    return {t: v for t, v in doc["tiles"].items() if isinstance(v, dict) and v.get("brainId") == bid}


# conditions_sources.build() writes a document entry for every tile in its TILES on every probe, so when the probe document exists and no
# tile names this Brain, the Brain has no app tile: that is a fact (✗), not missing evidence.
NO_TILE = "the /conditions probe has no tile for this Brain (conditions_sources.TILES)"


def _covered(tile, kinds):
    """conditions_sources.build() tiles carry sourcePath "<path>:<source>" and coverage counts, not a status: ok = AVAILABLE/ESTIMATE points."""
    cov = tile.get("coverage")
    return isinstance(cov, dict) and sum(cov.get(k) or 0 for k in kinds) > 0


def gate_real_values(bid, brain, ev):
    tiles = _tiles_for(bid, ev)
    if tiles is None:
        return _gate(0.0, "no /control/conditionsSourcesV1 probe", unverified=True)
    if not tiles:
        return _gate(0.0, NO_TILE)
    if any(v.get("contractOk") is False for v in tiles.values()):
        return _gate(0.0, f"contract check failed on {sorted(t for t, v in tiles.items() if v.get('contractOk') is False)}")
    checked = [t for t, v in tiles.items() if v.get("contractOk") is True]
    if not checked:
        return _gate(0.0, f"tiles {sorted(tiles)} not contract-checked", unverified=True)
    good = [t for t in checked if _covered(tiles[t], ("ok",))]
    if not good:   # the probe checked the contract and saw no AVAILABLE/ESTIMATE value: a fact, not missing evidence
        return _gate(0.0, f"tiles {sorted(checked)} contract-checked but no AVAILABLE/ESTIMATE value served")
    return _gate(1.0 if len(good) == len(tiles) else 0.5, f"{len(good)}/{len(tiles)} tiles served and contract-checked")


def gate_customer_copy(bid, brain, ev, now, reg):
    pub = (((ev["control/orchestrator/publication"] or {}).get("summary") or {}).get("brains") or {}).get(bid) or {}
    if pub.get("published"):
        return _gate(1.0, f"Publisher published {pub['published']} this cycle")
    last = parse_time(reg.get("lastSuccessfulRun"))
    if last is None:
        return _gate(0.0, "no lastSuccessfulRun on /brains/" + bid, unverified=not reg)
    stale = reg.get("staleAfterHours") or brain.get("staleAfterHours") or 26
    age = (now - last).total_seconds() / 3600
    return _gate(1.0 if age <= stale else 0.0, f"lastSuccessfulRun {age:.1f} h ago (stale after {stale} h)")


def gate_reaches_app(bid, brain, ev):
    tiles = _tiles_for(bid, ev)
    if tiles is None:
        return _gate(0.0, "no /control/conditionsSourcesV1 probe", unverified=True)
    if not tiles:
        return _gate(0.0, NO_TILE)
    from_brain = [t for t, v in tiles.items() if str(v.get("sourcePath", "")).split(":", 1)[0] == "brain" and _covered(v, ("ok", "fallback"))]
    return _gate(1.0 if len(from_brain) == len(tiles) else (0.5 if from_brain else 0.0),
                 f"{len(from_brain)}/{len(tiles)} tiles served from the Brain copy")


def gate_validated(bid, brain, ev):
    v = (ev["validation"] or {}).get(bid)
    status = (v or {}).get("status") if isinstance(v, dict) else v
    if not status:
        status = ((ev["scores"] or {}).get(bid) or {}).get("validationStatus")
    if not status:
        return _gate(0.0, "no validation record", unverified=True)
    return _gate(1.0 if str(status).upper() in ("VALIDATED", "PRODUCTION") else 0.0, f"validation {status}")   # PRODUCTION is above VALIDATED on the ladder


def strength(bid, ev, frozen):
    s = (ev["scores"] or {}).get(bid)
    if isinstance(s, dict) and isinstance(s.get("value"), (int, float)):
        return s["value"], f"/scores/{bid} {s.get('basis', '?')} {s.get('scoreVersion', '')}".strip()
    if bid in frozen:
        return frozen[bid]
    return None, "no published or frozen score"


def assess(ev: dict, now: dt.datetime, manifest: dict | None = None, frozen: dict | None = None, run_history: dict | None = None,
           ops_cycles: list | None = None) -> list[dict]:
    manifest = manifest or O.load_manifest()
    frozen = frozen_scores() if frozen is None else frozen
    rows = []
    for bid, brain in sorted(manifest["brains"].items()):
        reg = (ev["brains"] or {}).get(bid) or {}
        reg = reg if isinstance(reg, dict) else {}
        g = {"codeLive": gate_code_live(bid, brain, ev), "runsClean": gate_runs_clean(bid, brain, ev, now, run_history, ops_cycles),
             "realValuesOnly": gate_real_values(bid, brain, ev), "customerCopyPublishing": gate_customer_copy(bid, brain, ev, now, reg),
             "reachesApp": gate_reaches_app(bid, brain, ev), "validatedAgainstBar": gate_validated(bid, brain, ev)}
        total = sum(x["score"] for x in g.values())
        val, note = strength(bid, ev, frozen)
        unverified = [k for k, x in g.items() if x["unverified"]]
        rows.append({"brainId": bid, "brain": DISPLAY.get(bid, bid), "pct": round(total / len(GATES) * 100),
                     "gates": "|".join(g[k]["mark"] for k, _ in GATES), "ready": "Ready" if total == len(GATES) else "Not ready",
                     "strength": val, "strength_note": note, "unverified": unverified, "gateDetail": g, "checked": now.strftime("%Y-%m-%d")})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--evidence", help="saved JSON snapshot keyed by RTDB path")
    src.add_argument("--rtdb", help="live RTDB URL (GET only)")
    ap.add_argument("--run-history", help="a pulse-run-history-v1 file (box 2: Pulse central-job runs)")
    ap.add_argument("--ops-status", nargs="+", help="saved ops_status.py report outputs (box 2: orchestrator cycles, in-process Brains)")
    ap.add_argument("--now", help="assessment time (ISO); default now")
    ap.add_argument("--out", help="write the JSON here instead of stdout (a local file, never a database path)")
    a = ap.parse_args(argv)
    now = parse_time(a.now) if a.now else dt.datetime.now(dt.timezone.utc)
    ev = read_evidence(json.load(open(a.evidence)) if a.evidence else ReadOnlyRtdb(a.rtdb))
    sources = {}
    hist = None
    if a.run_history:
        raw = open(a.run_history, "rb").read()
        parsed = json.loads(raw)
        hist, why = usable_run_history(parsed, now)
        sources["runHistory"] = {"sha256": hashlib.sha256(raw).hexdigest(), "used": hist is not None,
                                 "windowEnd": parsed.get("windowEnd") if isinstance(parsed, dict) else None, **({"why": why} if why else {})}
        if why:
            print(f"[readiness] run history not used: {why}", file=sys.stderr, flush=True)
    cycles = None
    if a.ops_status:
        cycles = parse_ops_status(open(f, encoding="utf-8").read() for f in a.ops_status)
        sources["opsStatus"] = {"files": len(a.ops_status), "cycles": len(cycles)}
    doc = {"schema": "brain-readiness-gates-v1", "generatedAt": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "gates": [{"id": k, "definition": d} for k, d in GATES], "marks": {"✓": 1, "½": 0.5, "✗": 0, "?": "unverified, counts 0"},
           "brains": assess(ev, now, run_history=hist, ops_cycles=cycles)}
    if sources:
        doc["evidenceSources"] = sources
    if ev.get(READ_ERRORS):
        doc["readErrors"] = ev[READ_ERRORS]
    text = json.dumps(doc, indent=1, ensure_ascii=False)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
