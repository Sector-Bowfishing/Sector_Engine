"""tools/ops/owner-redeploy.sh (Sector_Ops #51): the refusals that must change nothing. The script runs from a throwaway git repository
against a FAKE gcloud that records every call; nothing reaches Google Cloud."""
import os
import re
import shutil
import subprocess

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
SCRIPT = os.path.join(ROOT, "tools", "ops", "owner-redeploy.sh")
MUTATING = re.compile(r"gcloud (scheduler jobs (pause|resume)|run jobs (deploy|update|execute)|run deploy)")

FAKE_GCLOUD = r'''#!/usr/bin/env bash
echo "gcloud $*" >> "$FAKE_LOG"
case "$*" in
  "config get-value account"*) echo owner@example.com;;
  "auth print-access-token"*) echo "";;
esac
exit 0
'''


@pytest.fixture()
def repo(tmp_path):
    origin = tmp_path / "origin.git"
    r = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    for rel in ("tools/ops/owner-redeploy.sh", "tools/ops/resume-orchestrator.sh", "tools/deploy/ops_status.py", "tools/deploy/job_env.py"):
        os.makedirs(r / os.path.dirname(rel), exist_ok=True)
        shutil.copy(os.path.join(ROOT, rel), r / rel)
    g = lambda *a: subprocess.run(["git", "-C", str(r), *a], check=True, capture_output=True, text=True).stdout.strip()   # noqa: E731
    g("init", "-q", "-b", "main")
    g("-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "x")
    g("remote", "add", "origin", str(origin))
    g("push", "-q", "origin", "main")
    sha = g("rev-parse", "HEAD")
    g("checkout", "-q", "--detach", sha)
    b = tmp_path / "bin"
    b.mkdir()
    (b / "gcloud").write_text(FAKE_GCLOUD)
    (b / "gcloud").chmod(0o755)
    log = tmp_path / "gcloud.log"
    env = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "FAKE_LOG": str(log), "HOME": str(tmp_path),
           "OWNER_REDEPLOY_STATE": str(tmp_path / "state")}
    return r, sha, env, log


def run(r, env, *args):
    return subprocess.run(["bash", str(r / "tools/ops/owner-redeploy.sh"), *args], env=env, capture_output=True, text=True, timeout=60)


def calls(log):
    return log.read_text().splitlines() if log.exists() else []


@pytest.mark.parametrize("args", [(), ("abc",), ("A" * 40,), ("0" * 40, "--everything")])
def test_usage_refused_before_anything(repo, args):
    r, _, env, log = repo
    p = run(r, env, *args)
    assert p.returncode == 2 and "usage" in p.stderr
    assert calls(log) == []


def test_another_checkout_is_refused_and_nothing_changes(repo):
    r, sha, env, log = repo
    other = ("1" if sha[0] != "1" else "2") + sha[1:]
    p = run(r, env, other)
    assert p.returncode == 1
    assert "the checkout is" in p.stdout and "nothing was changed" in p.stdout
    assert not [c for c in calls(log) if MUTATING.search(c)]


def test_a_dirty_checkout_is_refused(repo):
    r, sha, env, log = repo
    with open(r / "tools/deploy/job_env.py", "a") as f:
        f.write("\n# local edit\n")
    p = run(r, env, sha)
    assert p.returncode == 1 and "uncommitted changes" in p.stdout
    assert not [c for c in calls(log) if MUTATING.search(c)]


@pytest.mark.parametrize("mode", [(), ("--publisher-only",)])
def test_a_refused_cycle_gate_stops_before_any_change(repo, mode):
    r, sha, env, log = repo
    p = run(r, env, sha, *mode)
    assert p.returncode == 1
    assert "the cycle gate refused" in p.stdout and "nothing was changed" in p.stdout
    assert "paste everything between the lines" in p.stdout
    assert not [c for c in calls(log) if MUTATING.search(c)]


def test_resume_only_through_the_owner_script_and_memory_only_in_the_rollback():
    text = open(SCRIPT).read()
    assert "scheduler jobs resume" not in text                       # resuming goes through resume-orchestrator.sh and its preflight
    assert text.count("--memory") == 1 and "${prev_mem:+--memory" in text
    assert "MICHAEL_APPROVED_BRAIN_PUBLISHER_DEPLOY=yes PUBLISHER_MODE=live" in text


# ---- scenarios past the pause: fake gcloud with state, stub deploy/resume/gate (copies in the throwaway repository only) --------------
import json   # noqa: E402
import signal   # noqa: E402
import time   # noqa: E402

SCENARIO_GCLOUD = r'''#!/usr/bin/env bash
echo "gcloud $*" >> "$FAKE_LOG"
d="$FAKE_DIR"
case "$*" in
  "config get-value account"*) echo owner@example.com;;
  "auth print-access-token"*) echo token;;
  "scheduler jobs describe"*) cat "$d/sched";;
  "scheduler jobs pause"*) echo PAUSED > "$d/sched";;
  "run jobs describe brain-publisher"*) cat "$d/pub.json";;
  "run jobs describe brain-orchestrator"*) cat "$d/orch-$(cat "$d/orch")".json;;
  "run jobs executions list"*) cat "$d/running";;
  "run jobs execute"*) exit "$(cat "$d/dry_rc")";;
  "run jobs update brain-orchestrator"*) echo before > "$d/orch";;
esac
exit 0
'''


def job(image, commit, env, sa="brain-orchestrator@p.iam.gserviceaccount.com", args=(), memory="2Gi"):
    return json.dumps({"metadata": {"labels": {"commit": commit}}, "spec": {"template": {"spec": {"template": {"spec": {
        "serviceAccountName": sa, "containers": [{"image": image, "args": list(args), "resources": {"limits": {"memory": memory}},
                                                  "env": [{"name": k, "value": v} for k, v in env.items()]}]}}}}}})


@pytest.fixture()
def scenario(repo, tmp_path):
    r, sha, env, log = repo
    d = tmp_path / "fake"
    d.mkdir()
    (d / "sched").write_text("ENABLED\n")
    (d / "orch").write_text("before")
    (d / "running").write_text("")
    (d / "dry_rc").write_text("0")
    (d / "orch-before.json").write_text(job("img@sha256:old", "0ldc0mm1t000", {"CONDITIONS_SOURCES_PROJECTION": "1", "DEPLOYMENT_VERSION": "brain-orchestrator@0ldc0mm1t000"}))
    # a Publisher this script skips (different args), so these scenarios stay on the Orchestrator
    (d / "pub.json").write_text(job("pimg@sha256:old", "0ldc0mm1t000", {"PUBLICATION_ARTIFACT_BUCKET": "b"}, sa="sector-publisher@p.iam.gserviceaccount.com", args=["--dry"], memory="1Gi"))
    (d / "control").mkdir()
    (d / "control" / "executionControlV1.json").write_text(json.dumps({"schema": "brain-execution-control-v1", "state": "ENABLED",
                                                                     "approvalRef": "owner-decisions-2026-11-24/sector-ops-51-7154041302"}))
    stubs = {
        "tools/deploy/ops_status.py": "import sys\nprint('GATE PASSED (stub)')\nsys.exit(0)\n",
        "jobs/brain-orchestrator/check_preproduction_schedules.py": "print('schedule audit ok (stub)')\n",
        "jobs/brain-orchestrator/deploy-job.sh": f'#!/usr/bin/env bash\necho "DEPLOY CARRY_ENV=$CARRY_ENV PROJ=$CONDITIONS_SOURCES_PROJECTION" >> "$FAKE_LOG"\necho after > "{d}/orch"\n',
        "tools/ops/resume-orchestrator.sh": f'#!/usr/bin/env bash\necho "RESUME $OWNER_APPROVAL_REF" >> "$FAKE_LOG"\necho ENABLED > "{d}/sched"\n',
    }
    for rel, text in stubs.items():
        os.makedirs(r / os.path.dirname(rel), exist_ok=True)
        (r / rel).write_text(text)
    g = lambda *a: subprocess.run(["git", "-C", str(r), *a], check=True, capture_output=True, text=True).stdout.strip()   # noqa: E731
    g("checkout", "-q", "main")
    g("-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "stubs")
    g("push", "-q", "origin", "main")
    sha = g("rev-parse", "HEAD")
    g("checkout", "-q", "--detach", sha)
    (d / "orch-after.json").write_text(job("img@sha256:new", sha[:12], {"CONDITIONS_SOURCES_PROJECTION": "1", "DEPLOYMENT_VERSION": f"brain-orchestrator@{sha[:12]}"}))
    (tmp_path / "bin" / "gcloud").write_text(SCENARIO_GCLOUD)
    env = {**env, "FAKE_DIR": str(d), "BRAIN_RTDB_URL": (d).as_uri(), "SKIP_MINUTE_WAIT": "1"}
    return r, sha, env, log, d


def test_a_failed_dry_cycle_rolls_back_then_resumes(scenario):
    r, sha, env, log, d = scenario
    (d / "dry_rc").write_text("1")
    p = run(r, env, sha)
    assert p.returncode == 1, p.stdout
    c = calls(log)
    i_pause = next(i for i, x in enumerate(c) if "scheduler jobs pause" in x)
    i_deploy = next(i for i, x in enumerate(c) if x.startswith("DEPLOY CARRY_ENV=1 PROJ=1"))
    i_update = next(i for i, x in enumerate(c) if "run jobs update brain-orchestrator" in x)
    i_resume = next(i for i, x in enumerate(c) if x.startswith("RESUME owner-decisions-2026-11-24"))
    assert i_pause < i_deploy < i_update < i_resume, c
    assert "--memory 2Gi" in c[i_update] and "commit=0ldc0mm1t000" in c[i_update]
    assert "ROLLED BACK" in p.stdout and "scheduler resumed on the previous Orchestrator" in p.stdout
    assert (d / "sched").read_text().strip() == "ENABLED"


def test_ctrl_c_after_the_pause_still_resumes_and_logs_it(scenario, tmp_path):
    r, sha, env, log, d = scenario
    (d / "running").write_text("1\n")                            # a cycle "keeps running", so step 1 waits
    p = subprocess.Popen(["bash", str(r / "tools/ops/owner-redeploy.sh"), sha], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, start_new_session=True)
    deadline = time.time() + 30
    while time.time() < deadline and not any("scheduler jobs pause" in x for x in calls(log)):
        time.sleep(0.2)
    time.sleep(1.0)
    os.killpg(p.pid, signal.SIGINT)                              # what Ctrl-C does: the whole group, tee included
    out, _ = p.communicate(timeout=60)
    assert p.returncode == 130, out
    resumes = [x for x in calls(log) if x.startswith("RESUME ")]
    assert len(resumes) == 1, (resumes, out)
    assert not any(x.startswith("DEPLOY") for x in calls(log))
    assert (d / "sched").read_text().strip() == "ENABLED"
    run_log = next((tmp_path / "state").glob("run.log")).read_text()
    assert "scheduler resumed: cycles are running" in run_log and "paste everything between the lines" in run_log, (run_log, out)
