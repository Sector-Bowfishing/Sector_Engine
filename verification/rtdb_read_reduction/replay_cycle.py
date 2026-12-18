#!/usr/bin/env python3
"""Offline before/after replay for the sector-brain read reduction (Sector_Ops #51, 2026-12-18). No network: every socket except 127.0.0.1 is refused.

One recorded Brain database tree (`--tree`, built by `build-tree`) is served by a local stand-in for the Firebase RTDB REST API (GET with `shallow`,
multi-path PATCH, HTTP/1.1 keep-alive allowed). Against it this script runs, with the code of ONE Engine checkout (`--engine-root`):

  cycle      orchestrate.main(["--publish-health", "--publish-engineering-status"]) with the real BrainRtdb client, the real sync_jobs, the real
             control plane, health plane and record, and the REAL scorer (score_brains.main, run in-process instead of as a subprocess so the network
             guard covers it). Cloud Run / Scheduler answers and Brain plans are fixed stand-ins; a started Brain writes its registry row and
             health through its OWN client while the cycle runs (as a real Brain job does). A copy kept across ALL the post-stage resets shows;
             a single missing reset does not, because the later ones clear the same copies (see evidence-2026-12-18.json, sensitivity).
             The clock is frozen. `--warm-up` runs one unmeasured cycle first, so the measured one is a quiet hour (nothing new to score).
  publisher  a Lake-sized plan applied through RtdbRestPublisherClient.update (its key guard and failure mapping; keys the guard refuses are
             left out and counted), with the authoritative readback (publisher_live.apply.readback) before and after. Only the success path.

It writes one JSON result: every PATCH body in order, the final tree's sha256, the printed output, the GET count by path and the number of TCP
connections the server accepted. Run it once with main and once with the branch, then `compare`.

  python replay_cycle.py build-tree --engine-root ROOT --lakes 294 [--scenario busy|quiet] --out tree.json
  python replay_cycle.py run --engine-root ROOT --tree tree.json [--warm-up] --out result.json
  python replay_cycle.py compare before.json after.json
"""
from __future__ import annotations

import argparse
import collections
import contextlib
import copy
import datetime as dt
import hashlib
import http.server
import io
import json
import os
import socket
import sys
import threading
import types
import urllib.parse

NOW = dt.datetime(2026, 12, 17, 22, 50, 7, tzinfo=dt.timezone.utc)          # a real cycle start (brain-orchestrator, 12-17 22:50Z)
TOKEN = "replay-token-not-a-secret"


def canon(o) -> str:
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha(o) -> str:
    return hashlib.sha256(canon(o).encode()).hexdigest()


def iso(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def ago(h: float) -> str:
    return iso(NOW - dt.timedelta(hours=h))


def put(tree: dict, path: str, value) -> None:
    parts = [p for p in path.split("/") if p]
    node = tree
    for p in parts[:-1]:
        node = node.setdefault(p, {})
    node[parts[-1]] = value


# --------------------------------------------------------------------------------------------------------------------------------- the recorded tree
def build_tree(root: str, n_lakes: int, scenario: str = "busy") -> dict:
    """The fixture world of jobs/brain-orchestrator/tests (control-plane tree) at a fixed clock, plus the Lake golden run output
    (brains/lake/tests/golden/lake_run_updates.json) copied to `n_lakes` lakes, so the scorer's per-lake reads and the Publisher readback run at
    production scale. Synthetic values from the repository only; no production data."""
    brains = ("biological-state", "wind", "water-clarity", "lake-brain", "water-temp", "sector-intelligence", "depth", "vegetation")
    t = {"schemaVersion": 1,
         "control": {"executionControlV1": {"schema": "brain-execution-control-v1", "state": "ENABLED", "approvalRef": "REPLAY", "changedBy": "replay",
                                            "changedAt": "2026-10-23T00:00:00Z", "limits": {"maxStartsPerCycle": 10},
                                            "brains": {b: {"enabled": True, "limits": {"maxRunsPerDay": 99}} for b in brains}}},
         "brains": {"lake-brain": {"lastSuccessfulRun": ago(7), "staleAfterHours": 3, "stalenessModel": "TIME", "status": "CALIBRATION", "version": "1"},
                    "water-temp": {"lastSuccessfulRun": ago(17), "staleAfterHours": 6, "stalenessModel": "TIME", "status": "CALIBRATION", "version": "1"},
                    "wind": {"lastSuccessfulRun": ago(0.5), "staleAfterHours": 1.5, "stalenessModel": "TIME", "status": "CALIBRATION", "version": "1",
                             "readinessCounts": {"x": 1}},
                    "biological-state": {"lastSuccessfulRun": ago(30), "status": "PROFILED", "stalenessModel": "VERSION", "version": "b1"},
                    "sector-intelligence": {"lastSuccessfulRun": ago(20), "fingerprint": "f1", "status": "CALIBRATION", "stalenessModel": "FINGERPRINT"}},
         "health": {"brains": {"wind": {"status": "HEALTHY"}}}, "scores": {"wind": {"value": 3.3, "basis": "COMPUTED"}}, "jobs": {}}
    golden = json.load(open(os.path.join(root, "brains", "lake", "tests", "golden", "lake_run_updates.json")))
    lake_keys = sorted({p.split("/")[1] for p in golden if p.startswith(("lakes/", "lakeFleet/", "snapshots/"))})
    for path, value in golden.items():
        if not path.startswith(("lakes/", "lakeFleet/", "snapshots/", "activity/")):
            put(t, path, value)                                  # registry, health, sources of the golden run
    for i in range(n_lakes):
        src = lake_keys[i % len(lake_keys)]
        dst = f"Replay_Lake_{i:04d}"
        for path, value in golden.items():
            parts = path.split("/")
            if len(parts) > 1 and parts[0] in ("lakes", "lakeFleet", "snapshots") and parts[1] == src:
                put(t, "/".join([parts[0], dst] + parts[2:]), copy.deepcopy(value))
    t["brains"]["lake-brain"].update({"lastSuccessfulRun": ago(7), "staleAfterHours": 3, "stalenessModel": "TIME", "directoryLakeCount": 648})
    if scenario == "quiet":                                      # an hour with nothing due: every Brain fresh, every Brain but Wind disabled
        for b, row in t["brains"].items():
            if isinstance(row, dict) and "lastSuccessfulRun" in row:
                row["lastSuccessfulRun"] = ago(0.2)
        for b, row in t["control"]["executionControlV1"]["brains"].items():
            row["enabled"] = b == "wind"
    return t


# --------------------------------------------------------------------------------------------------------------------------------- the stand-in RTDB
class FakeRtdbServer:
    """GET {base}/{path}.json[?shallow=true] and PATCH {base}/.json (multi-path). Compact JSON like the REST API; 204 for print=silent."""

    def __init__(self, tree: dict):
        self.tree, self.lock = tree, threading.Lock()
        self.connections, self.gets, self.patches = 0, collections.Counter(), []
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self):
                super().setup()
                with outer.lock:
                    outer.connections += 1

            def log_message(self, *a):
                pass

            def _path(self):
                u = urllib.parse.urlsplit(self.path)
                q = urllib.parse.parse_qs(u.query)
                assert q.get("access_token") == [TOKEN], "every request carries the token"
                p = u.path[len("/sector-brain"):].strip("/")
                return (p[:-len(".json")] if p.endswith(".json") else p).strip("/"), q

            def _send(self, code, body: bytes):
                self.send_response(code)
                if body:
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path, q = self._path()
                with outer.lock:
                    node = outer.tree
                    for part in [x for x in path.split("/") if x]:
                        node = node.get(part) if isinstance(node, dict) else None
                    if q.get("shallow") == ["true"] and isinstance(node, dict):
                        node = {k: True for k in node}
                    outer.gets[path or "/"] += 1
                    body = json.dumps(node, separators=(",", ":"), ensure_ascii=False).encode()
                self._send(200, body)

            def do_PATCH(self):
                path, q = self._path()
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                updates = json.loads(raw)
                with outer.lock:
                    outer.patches.append(canon({"at": path, "updates": updates}))
                    for k, v in updates.items():
                        parts = [x for x in (path + "/" + k).split("/") if x]
                        node = outer.tree
                        for part in parts[:-1]:
                            if not isinstance(node.get(part), dict):
                                node[part] = {}
                            node = node[part]
                        if v is None:
                            node.pop(parts[-1], None)
                        else:
                            node[parts[-1]] = v
                self._send(204 if q.get("print") == ["silent"] else 200, b"" if q.get("print") == ["silent"] else raw)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/sector-brain"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


def guard_network() -> None:
    """Refuse every connection and every name lookup that is not 127.0.0.1 (the scorer has a default-URL write; nothing here may reach production)."""
    real = socket.socket.connect

    def connect(self, addr):
        if not (isinstance(addr, tuple) and addr[0] in ("127.0.0.1", "localhost")):
            raise OSError(f"replay: network refused ({addr!r})")
        return real(self, addr)
    socket.socket.connect = connect
    real_gai = socket.getaddrinfo

    def getaddrinfo(host, *a, **k):
        if host not in ("127.0.0.1", "localhost"):
            raise OSError(f"replay: name lookup refused ({host!r})")
        return real_gai(host, *a, **k)
    socket.getaddrinfo = getaddrinfo


class FrozenDateTime(dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz else NOW.replace(tzinfo=None)

    @classmethod
    def utcnow(cls):
        return NOW.replace(tzinfo=None)


def frozen_dt_module():
    m = types.ModuleType("datetime_frozen")
    m.__dict__.update({k: getattr(dt, k) for k in dir(dt) if not k.startswith("__")})
    m.datetime = FrozenDateTime
    return m


# --------------------------------------------------------------------------------------------------------------------------------- the runs
def run(root: str, tree_path: str, warm_up: bool = False) -> dict:
    tree = json.load(open(tree_path))
    server = FakeRtdbServer(copy.deepcopy(tree))
    guard_network()
    os.environ.update({"BRAIN_RTDB_URL": server.url, "BRAIN_ACCESS_TOKEN": TOKEN, "BRAIN_TOKEN_MODE": "gcloud", "CONDITIONS_SOURCES_PROJECTION": "0",
                       "DEPLOYMENT_VERSION": "brain-orchestrator@replay"})
    for k in ("CLOUD_RUN_EXECUTION", "CLOUD_RUN_JOB", "PUBLICATION_COORDINATION", "PUBLICATION_HANDOFF", "RUNNER_LEASES", "SI_ARTIFACT_JOB"):
        os.environ.pop(k, None)
    for p in ("jobs/brain-orchestrator", "jobs/brain_platform", "jobs/brain-scores"):
        sys.path.insert(0, os.path.join(root, p))
    import orchestrate as OR                                       # noqa: E402  (BRAIN_RTDB_URL is read at import)
    import score_brains as SB                                      # noqa: E402
    from sector_brain_platform import gcp, cycle_profile as PROF  # noqa: E402

    fdt = frozen_dt_module()
    OR.dt, SB.dt = fdt, fdt
    OR.time = types.SimpleNamespace(**{k: getattr(OR.time, k) for k in dir(OR.time) if not k.startswith("__")})
    OR.time.time = lambda: NOW.timestamp()
    real_profile = PROF.CycleProfile
    OR.PROF = types.SimpleNamespace(**vars(PROF))
    OR.PROF.CycleProfile = lambda *a, **k: real_profile(clock=lambda: 0.0, snapshot=lambda: {})
    # Cloud Run / Scheduler: fixed answers (no Google call)
    gcp.list_scheduler_jobs = lambda *a, **k: [{"name": "projects/p/locations/us-central1/jobs/brain-orchestrator", "state": "ENABLED",
                                                "schedule": "50 * * * *"}]
    gcp.list_run_jobs = lambda *a, **k: [{"metadata": {"name": n, "labels": {"commit": "replay"}}} for n in ("brain-orchestrator", "wind-hourly", "lake-brain")]
    gcp.list_executions = lambda *a, **k: []
    gcp.get_service = lambda *a, **k: None
    OR.watchdog_stage = lambda *a, **k: {"hold": False}
    OR.cycle_executions_listed = lambda pol, executions, tokens, me=None, sleep=None: executions
    OR.brain_plan = lambda b, timeout=600: {"action": "PUBLISH", "reasons": ["inputs changed"]}
    from sector_brain_platform.rtdb import BrainRtdb as _Raw       # noqa: E402

    def brain_writes(b):
        """A Brain's own run, as another client: it publishes its registry row and health while the cycle is under way (one multi-path PATCH)."""
        _Raw(server.url, brain_id=None).update({f"brains/{b}/lastSuccessfulRun": iso(NOW), f"brains/{b}/replayRun": f"{b}-replay",
                                                 f"health/brains/{b}/status": "HEALTHY", f"health/brains/{b}/lastRunAt": iso(NOW)})

    def start_job(b, tokens):
        brain_writes(b)
        return {"brainId": b, "how": "cloud-run-job", "ok": True, "execution": f"x/{b}-replay", "startedAt": iso(NOW)}

    def run_in_process(b, timeout=1800):
        brain_writes(b)
        return {"brainId": b, "how": "in-process", "ok": True, "seconds": 1, "tail": ""}
    OR.start_job, OR.run_in_process = start_job, run_in_process
    OR.run_shadow = lambda b, timeout=900: {"brainId": b, "ok": False, "exit": 2, "seconds": 0, "output": None}

    def scorer_in_process(cmd, capture_output=True, text=True, timeout=None, **kw):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            saved, sys.argv = sys.argv, [cmd[1]] + cmd[2:] + ["--db", server.url]
            try:
                rc = SB.main() or 0
            except SystemExit as e:
                rc = e.code or 0
            except Exception as e:                                 # a scorer crash is a non-zero exit, as for the subprocess
                print(f"scorer raised {type(e).__name__}: {e}", file=sys.stderr)
                rc = 1
            finally:
                sys.argv = saved
        return types.SimpleNamespace(returncode=rc, stdout=out.getvalue(), stderr=err.getvalue())
    OR.subprocess = types.SimpleNamespace(run=scorer_in_process, TimeoutExpired=OR.subprocess.TimeoutExpired)

    if warm_up:                                                    # a previous hour: its record (lastSeen) makes the measured cycle a quiet one
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            OR.main(["--publish-health", "--publish-engineering-status"])
        with server.lock:
            server.patches.clear()
            server.gets.clear()
            server.connections = 0
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        rc = OR.main(["--publish-health", "--publish-engineering-status"])
    cycle = {"exit": rc, "patches": list(server.patches), "finalTreeSha256": sha(server.tree), "output": out.getvalue(),
             "getsByPath": dict(sorted(server.gets.items())), "gets": sum(server.gets.values()), "connections": server.connections}

    # Publisher: apply + authoritative readback of a Lake-sized plan (every lake key of the recorded tree, values bumped)
    from sector_brain_platform.publisher_live import apply as AP                       # noqa: E402
    from sector_brain_platform.publisher_live.rtdb_client import RtdbRestPublisherClient  # noqa: E402
    pub_server = FakeRtdbServer(copy.deepcopy(tree))
    plan = {}
    for k in sorted(tree.get("lakeFleet") or {}):
        for sub in ("lakes/{k}/brain", "lakes/{k}/states/lake", "snapshots/{k}/latest/lake", "lakeFleet/{k}/slots/lake", "lakeFleet/{k}/readiness/lake"):
            path = sub.format(k=k)
            node = tree
            for part in path.split("/"):
                node = node.get(part) if isinstance(node, dict) else None
            if node is not None:
                plan[path] = {"replay": True, "v": node} if isinstance(node, dict) else node
    client = RtdbRestPublisherClient(pub_server.url, brain_id="lake-brain", armed=True)
    from sector_brain_platform.publisher_live import security_model as SM   # noqa: E402
    refused = sorted(k for k in plan if not SM.publisher_key_allowed("lake-brain", k))
    plan = {k: v for k, v in plan.items() if k not in set(refused)}
    readback_before_apply = AP.readback(client, plan)
    client.update(plan)                                            # the Publisher client: its key guard, its DEFINITE/AMBIGUOUS mapping
    readback_after_apply = AP.readback(client, plan)
    publisher = {"planKeys": len(plan), "keysRefusedByGuard": len(refused), "mismatchBeforeApply": len(readback_before_apply), "mismatchAfterApply": readback_after_apply,
                 "patches": list(pub_server.patches), "finalTreeSha256": sha(pub_server.tree), "gets": sum(pub_server.gets.values()),
                 "connections": pub_server.connections}
    return {"engineRoot": root, "tree": os.path.basename(tree_path), "treeSha256": sha(tree), "warmUp": warm_up, "cycle": cycle, "publisher": publisher}


def compare(a: dict, b: dict) -> dict:
    same = {
        "cycle.exit": a["cycle"]["exit"] == b["cycle"]["exit"],
        "cycle.patches (every write, in order, byte for byte)": a["cycle"]["patches"] == b["cycle"]["patches"],
        "cycle.finalTreeSha256": a["cycle"]["finalTreeSha256"] == b["cycle"]["finalTreeSha256"],
        "cycle.output (printed cycle log)": a["cycle"]["output"] == b["cycle"]["output"],
        "publisher.mismatchBeforeApply": a["publisher"]["mismatchBeforeApply"] == b["publisher"]["mismatchBeforeApply"],
        "publisher.mismatchAfterApply": a["publisher"]["mismatchAfterApply"] == b["publisher"]["mismatchAfterApply"],
        "publisher.patches": a["publisher"]["patches"] == b["publisher"]["patches"],
        "publisher.finalTreeSha256": a["publisher"]["finalTreeSha256"] == b["publisher"]["finalTreeSha256"],
    }
    return {"identical": same, "allIdentical": all(same.values()),
            "cycle": {"writes": len(a["cycle"]["patches"]), "getsBefore": a["cycle"]["gets"], "getsAfter": b["cycle"]["gets"],
                      "connectionsBefore": a["cycle"]["connections"], "connectionsAfter": b["cycle"]["connections"],
                      "getsByPathChanged": {p: [a["cycle"]["getsByPath"].get(p, 0), b["cycle"]["getsByPath"].get(p, 0)]
                                            for p in sorted(set(a["cycle"]["getsByPath"]) | set(b["cycle"]["getsByPath"]))
                                            if a["cycle"]["getsByPath"].get(p, 0) != b["cycle"]["getsByPath"].get(p, 0)}},
            "publisher": {"planKeys": a["publisher"]["planKeys"], "getsBefore": a["publisher"]["gets"], "getsAfter": b["publisher"]["gets"],
                          "connectionsBefore": a["publisher"]["connections"], "connectionsAfter": b["publisher"]["connections"]}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build-tree")
    b.add_argument("--engine-root", required=True)
    b.add_argument("--lakes", type=int, default=294)
    b.add_argument("--scenario", choices=("busy", "quiet"), default="busy")
    b.add_argument("--out", required=True)
    r = sub.add_parser("run")
    r.add_argument("--engine-root", required=True)
    r.add_argument("--tree", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--warm-up", action="store_true", help="run one unmeasured cycle first (the quiet scenario)")
    c = sub.add_parser("compare")
    c.add_argument("before")
    c.add_argument("after")
    a = ap.parse_args(argv)
    if a.cmd == "build-tree":
        json.dump(build_tree(os.path.abspath(a.engine_root), a.lakes, a.scenario), open(a.out, "w"), sort_keys=True)
        print(f"tree: {a.out} sha256 {sha(json.load(open(a.out)))}")
        return 0
    if a.cmd == "run":
        res = run(os.path.abspath(a.engine_root), a.tree, a.warm_up)
        json.dump(res, open(a.out, "w"), indent=1, sort_keys=True)
        print(f"{a.out}: cycle exit {res['cycle']['exit']}, {len(res['cycle']['patches'])} writes, {res['cycle']['gets']} GETs, "
              f"{res['cycle']['connections']} connections; publisher {res['publisher']['planKeys']} keys, {res['publisher']['gets']} GETs, "
              f"{res['publisher']['connections']} connections")
        return 0
    rep = compare(json.load(open(a.before)), json.load(open(a.after)))
    print(json.dumps(rep, indent=1, sort_keys=True))
    return 0 if rep["allIdentical"] else 1


if __name__ == "__main__":
    sys.exit(main())
