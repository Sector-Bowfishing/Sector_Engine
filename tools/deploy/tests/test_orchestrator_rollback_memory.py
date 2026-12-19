"""deploy-orchestrator.yml: the rollback step also restores the memory limit (without it, a failed deploy would leave the old version on the
script's default). The step's own shell runs against a FAKE gcloud that keeps the job as a JSON file; nothing reaches Google Cloud."""
import copy
import json
import os
import re
import subprocess
import textwrap

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
WORKFLOW = open(os.path.join(ROOT, ".github", "workflows", "deploy-orchestrator.yml"), encoding="utf-8").read()
IMAGE = "us-central1-docker.pkg.dev/p/r/brain-orchestrator@sha256:"

FAKE_GCLOUD = '''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as fh:
    fh.write(" ".join(a) + "\\n")
p = os.environ["FAKE_JOB"]
job = json.load(open(p))
if a[:3] == ["run", "jobs", "describe"]:
    print(json.dumps(job))
elif a[:3] == ["run", "jobs", "update"]:
    opt = {a[i]: a[i + 1] for i in range(4, len(a) - 1) if a[i].startswith("--")}
    spec = job["spec"]["template"]["spec"]["template"]["spec"]
    c = spec["containers"][0]
    c["image"] = opt["--image"]
    spec["serviceAccountName"] = opt.get("--service-account", spec["serviceAccountName"])
    if "--memory" in opt and not os.environ.get("FAKE_IGNORE_MEMORY"):
        c["resources"]["limits"]["memory"] = opt["--memory"]
    c["env"] = [dict(zip(("name", "value"), (json.loads(x) for x in l.split(": ", 1)))) for l in open(opt["--env-vars-file"]).read().splitlines()]
    job["metadata"]["labels"]["commit"] = opt["--update-labels"].split("=", 1)[1]
    json.dump(job, open(p, "w"))
'''


def step(step_id: str) -> str:
    body = WORKFLOW.split(f"- id: {step_id}\n", 1)[1].split("        run: |\n", 1)[1]
    lines = []
    for line in body.splitlines():
        if line.strip() and not line.startswith(" " * 10):
            break
        lines.append(line)
    return textwrap.dedent("\n".join(lines))


def job(image="a", memory="2Gi", commit="aaaaaaaaaaaa"):
    return {"metadata": {"labels": {"commit": commit}}, "spec": {"template": {"spec": {"template": {"spec": {
        "serviceAccountName": "brain-orchestrator@x", "containers": [{
            "image": IMAGE + image * 64, "env": [{"name": "RUNNER_LEASES", "value": "on"}], "args": ["--publish-health"],
            "resources": {"limits": {"cpu": "1", "memory": memory}}}]}}}}}}


@pytest.fixture()
def rollback(tmp_path):
    def go(now, old_commit_tools=False, **env):
        state, b = tmp_path / "state", tmp_path / "bin"
        state.mkdir()
        b.mkdir()
        (b / "gcloud").write_text(FAKE_GCLOUD)
        (b / "gcloud").chmod(0o755)
        (state / "before-describe.json").write_text(json.dumps(job()))
        tool = os.path.join(ROOT, "tools", "deploy", "job_env.py")
        for args in (["snapshot", "--describe", "before-describe.json", "--out", "before.json"], ["restore", "--snapshot", "before.json", "--out", "restore.yaml"]):
            subprocess.run(["python3", tool, *args], cwd=state, check=True, capture_output=True)
        if old_commit_tools:                                             # a commit from before job_env.py recorded memory
            snap = json.loads((state / "before.json").read_text())
            del snap["memory"]
            (state / "before.json").write_text(json.dumps(snap))
        live = tmp_path / "job.json"
        live.write_text(json.dumps(now))
        full = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "STATE": str(state), "JOB": "brain-orchestrator", "REGION": "r", "PROJECT_ID": "p",
                "FAKE_LOG": str(tmp_path / "log"), "FAKE_JOB": str(live), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"), **env}
        r = subprocess.run(["bash", "-eo", "pipefail", "-c", step("rollback")], cwd=ROOT, env=full, capture_output=True, text=True, timeout=60)
        summary = (tmp_path / "summary").read_text() if (tmp_path / "summary").exists() else ""
        return r, json.loads(live.read_text()), (tmp_path / "log").read_text(), summary
    return go


@pytest.mark.parametrize("old", [False, True])
def test_a_failed_deploy_puts_the_memory_limit_back(rollback, old):
    r, live, _, summary = rollback(job(image="b", memory="1Gi", commit="bbbbbbbbbbbb"), old_commit_tools=old)
    assert r.returncode == 1 and live == job(), r.stdout + r.stderr       # exit 1: the run stays red after a rollback
    assert "memory limit (2Gi) restored" in summary


def test_a_changed_memory_limit_alone_is_rolled_back(rollback):
    _, live, log, _ = rollback(job(memory="1Gi"))
    assert live == job() and "--memory 2Gi" in log


def test_an_unchanged_job_is_left_alone(rollback):
    r, live, log, _ = rollback(job())
    assert r.returncode == 1 and "nothing to roll back" in r.stdout and " update " not in log and live == job()


def test_a_limit_that_did_not_come_back_is_not_reported_as_restored(rollback):
    r, _, _, summary = rollback(job(image="b", memory="1Gi"), FAKE_IGNORE_MEMORY="1")
    assert "the memory limit was not restored" in r.stdout and "ROLLED BACK" not in summary


@pytest.mark.parametrize("before,after,ok", [({"memory": "2Gi"}, "2Gi", True), ({"memory": "2Gi"}, "1Gi", False), ({}, "1Gi", True)])
def test_verify_fails_when_a_carried_limit_changed(tmp_path, before, after, ok):
    code = re.search(r"python3 - \"\$STATE/before\.json\".*?<<'EOF'\n(.*?)\nEOF", step("verify"), re.S).group(1)
    base = {"args": [], "serviceAccount": "s", "commit": "c" * 12}
    a, b = copy.deepcopy(base), {**base, **before}
    a["memory"] = after
    (tmp_path / "b.json").write_text(json.dumps(b))
    (tmp_path / "a.json").write_text(json.dumps(a))
    r = subprocess.run(["python3", "-c", code, str(tmp_path / "b.json"), str(tmp_path / "a.json"), "build", "c" * 12], capture_output=True, text=True)
    assert (r.returncode == 0) is ok, r.stdout + r.stderr
    assert ("::warning::" in r.stdout) is (not before)
