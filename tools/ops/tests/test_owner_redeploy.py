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
