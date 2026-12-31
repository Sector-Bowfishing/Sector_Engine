"""deploy-job.sh keeps the live job's CUSTOMER-lane switches (Sector_Ops #51, comment 6895061367). --set-env-vars replaces the whole env
list, so before this a Publisher redeploy for another reason silently turned an enabled lane off. The whole script runs against a FAKE
gcloud on PATH that records every call; nothing reaches Google Cloud."""
import json
import os
import re
import stat
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "deploy-job.sh")

FAKE_GCLOUD = r'''#!/usr/bin/env bash
echo "gcloud $*" >> "$FAKE_LOG"
case "$*" in
  "run jobs describe"*)
    case "$FAKE_DESCRIBE_MODE" in
      missing) echo "ERROR: (gcloud.run.jobs.describe) Cannot find job [brain-publisher]." >&2; exit 1;;
      error) echo "ERROR: (gcloud.run.jobs.describe) PERMISSION_DENIED" >&2; exit 1;;
      location) echo "ERROR: (gcloud.run.jobs.describe) NOT_FOUND: Location us-centrl1 not found." >&2; exit 1;;
      badjson) echo "{";;
      *) cat "$FAKE_DESCRIBE";;
    esac;;
  "iam service-accounts describe"*) exit 0;;
  "run jobs deploy"*) exit 0;;
esac
exit 0
'''


def run(tmp_path, live_env=None, mode="ok", **passed):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    g = bin_dir / "gcloud"
    g.write_text(FAKE_GCLOUD)
    g.chmod(g.stat().st_mode | stat.S_IEXEC)
    desc = tmp_path / "describe.json"
    env_list = [{"name": k, "value": v} for k, v in (live_env or {}).items()]
    desc.write_text(json.dumps({"metadata": {"labels": {"mode": "live"}},
                                "spec": {"template": {"spec": {"template": {"spec": {"containers": [{"env": env_list}]}}}}}}))
    log = tmp_path / "gcloud.log"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PUBLISHER_CUSTOMER_")}
    env.update(PATH=f"{bin_dir}:{os.environ['PATH']}", FAKE_LOG=str(log), FAKE_DESCRIBE=str(desc), FAKE_DESCRIBE_MODE=mode,
               MICHAEL_APPROVED_BRAIN_PUBLISHER_DEPLOY="yes", PUBLISHER_MODE="live", PUBLICATION_ARTIFACT_BUCKET="b", **passed)
    r = subprocess.run(["bash", SCRIPT], capture_output=True, text=True, env=env, timeout=300)
    calls = log.read_text().splitlines() if log.exists() else []
    deploy = [c for c in calls if c.startswith("gcloud run jobs deploy")]
    switches = {}
    if deploy:
        m = re.search(r"--set-env-vars (\S+)", deploy[0])
        switches = {k: v for k, v in (p.split("=", 1) for p in m.group(1).split(",")) if k.startswith("PUBLISHER_CUSTOMER_")}
    return r, deploy, switches


def test_a_live_switch_not_passed_here_is_kept(tmp_path):
    r, deploy, sw = run(tmp_path, {"PUBLISHER_CUSTOMER_CLARITY": "1", "PUBLISHER_CUSTOMER_LAKE_LEVEL": "0"})
    assert r.returncode == 0, r.stderr
    assert sw == {"PUBLISHER_CUSTOMER_CLARITY": "1", "PUBLISHER_CUSTOMER_LAKE_LEVEL": "0"}
    assert "carried from the live job" in r.stdout


def test_a_switch_passed_here_wins_over_the_live_value(tmp_path):
    r, deploy, sw = run(tmp_path, {"PUBLISHER_CUSTOMER_CLARITY": "1"}, PUBLISHER_CUSTOMER_CLARITY="0", PUBLISHER_CUSTOMER_WATER_TEMP="1")
    assert r.returncode == 0, r.stderr
    assert sw == {"PUBLISHER_CUSTOMER_CLARITY": "0", "PUBLISHER_CUSTOMER_WATER_TEMP": "1"}


def test_the_intelligence_switch_is_carried_and_checked_like_the_others(tmp_path):
    r, deploy, sw = run(tmp_path, {"PUBLISHER_CUSTOMER_INTELLIGENCE": "0", "PUBLISHER_CUSTOMER_CLARITY": "1"})
    assert r.returncode == 0, r.stderr
    assert sw == {"PUBLISHER_CUSTOMER_INTELLIGENCE": "0", "PUBLISHER_CUSTOMER_CLARITY": "1"}
    bad = tmp_path / "bad"
    bad.mkdir()
    r, deploy, sw = run(bad, {}, PUBLISHER_CUSTOMER_INTELLIGENCE="yes")
    assert r.returncode != 0 and deploy == []


def test_every_lane_switch_is_carried_by_the_deploy_and_cleared_by_the_owner_redeploy():
    import sys
    sys.path.insert(0, os.path.join(HERE, "..", "..", "brain_platform"))
    from sector_brain_platform.publisher_live import customer_lane as CL
    sh = open(SCRIPT, encoding="utf-8").read()
    owner = open(os.path.join(HERE, "..", "..", "..", "tools", "ops", "owner-redeploy.sh"), encoding="utf-8").read()
    for _brain, (_copy, switch) in CL.LANE.items():
        assert sh.count(switch) == 2, switch                 # the passed-through loop and the carry list
        assert f"-u {switch} " in owner, switch


def test_no_live_switch_means_none_is_added(tmp_path):
    r, deploy, sw = run(tmp_path, {"BRAIN_TOKEN_MODE": "metadata"})
    assert r.returncode == 0, r.stderr
    assert len(deploy) == 1 and sw == {}


def test_a_missing_job_carries_nothing_and_still_deploys(tmp_path):
    r, deploy, sw = run(tmp_path, mode="missing")
    assert r.returncode == 0, r.stderr
    assert len(deploy) == 1 and sw == {}


def test_any_other_describe_error_refuses_the_deploy(tmp_path):
    r, deploy, sw = run(tmp_path, mode="error")
    assert r.returncode == 2 and deploy == []
    assert "refusing to deploy" in r.stderr


def test_a_live_value_other_than_0_or_1_refuses_the_deploy(tmp_path):
    r, deploy, sw = run(tmp_path, {"PUBLISHER_CUSTOMER_CLARITY": "yes"})
    assert r.returncode == 2 and deploy == []
    assert "pass PUBLISHER_CUSTOMER_CLARITY=0 or PUBLISHER_CUSTOMER_CLARITY=1 explicitly" in r.stderr


def test_one_switch_passed_and_another_carried_in_the_same_deploy(tmp_path):
    r, deploy, sw = run(tmp_path, {"PUBLISHER_CUSTOMER_CLARITY": "1", "PUBLISHER_CUSTOMER_LAKE_LEVEL": "1"}, PUBLISHER_CUSTOMER_CLARITY="0")
    assert r.returncode == 0, r.stderr
    assert sw == {"PUBLISHER_CUSTOMER_CLARITY": "0", "PUBLISHER_CUSTOMER_LAKE_LEVEL": "1"}


def test_a_not_found_error_that_is_not_the_job_refuses_the_deploy(tmp_path):
    r, deploy, sw = run(tmp_path, mode="location")
    assert r.returncode == 2 and deploy == []


def test_malformed_describe_output_refuses_the_deploy(tmp_path):
    r, deploy, sw = run(tmp_path, mode="badjson")
    assert r.returncode == 2 and deploy == []


def test_a_secret_backed_switch_refuses_the_deploy(tmp_path):
    r, deploy, sw = run(tmp_path, {"PUBLISHER_CUSTOMER_CLARITY": None})
    assert r.returncode == 2 and deploy == []


def test_the_fish_switch_and_its_list_location_are_carried_and_checked(tmp_path):
    live = {"PUBLISHER_CUSTOMER_FISH": "0", "PUBLISHER_CUSTOMER_FISH_LIST": "gs://private-bkt/fish/list.json"}
    r, deploy, sw = run(tmp_path, live)
    assert r.returncode == 0, r.stderr
    assert sw == live
    assert "private-bkt" not in r.stdout + r.stderr and "PUBLISHER_CUSTOMER_FISH_LIST=(set)" in r.stdout
    for name, env, passed in [("clear", live, {"PUBLISHER_CUSTOMER_FISH_LIST": ""}), ("empty", {**live, "PUBLISHER_CUSTOMER_FISH_LIST": ""}, {})]:
        d = tmp_path / name
        d.mkdir()
        r, deploy, sw = run(d, env, **passed)
        assert r.returncode == 0 and sw == {"PUBLISHER_CUSTOMER_FISH": "0"}, r.stderr
    for i, (env, passed) in enumerate([({}, {"PUBLISHER_CUSTOMER_FISH": "yes"}), ({}, {"PUBLISHER_CUSTOMER_FISH_LIST": "gs://b,X=1"}),
                                       ({"PUBLISHER_CUSTOMER_FISH_LIST": "x"}, {})]):
        d = tmp_path / str(i)
        d.mkdir()
        r, deploy, sw = run(d, env, **passed)
        assert r.returncode != 0 and deploy == []
    owner = open(os.path.join(HERE, "..", "..", "..", "tools", "ops", "owner-redeploy.sh"), encoding="utf-8").read()
    assert "-u PUBLISHER_CUSTOMER_FISH -u PUBLISHER_CUSTOMER_FISH_LIST " in owner
    line = next(x for x in owner.splitlines() if x.startswith("PUB_SWITCHES="))
    expr = line.split('" "', 1)[1].rsplit('")"', 1)[0].replace("$C", "C")
    shown = eval(expr, {"C": {"env": [{"name": k, "value": v} for k, v in live.items()]}})       # the owner script's own expression
    assert shown == "PUBLISHER_CUSTOMER_FISH=0,PUBLISHER_CUSTOMER_FISH_LIST=(set)"


def _owner_publisher_check():
    owner = open(os.path.join(HERE, "..", "..", "..", "tools", "ops", "owner-redeploy.sh"), encoding="utf-8").read()
    start = owner.index('"$STATE/pub-before.json" "$STATE/pub-after.json"')
    body = owner[owner.index("\n", owner.index("<<'EOF'", start)) + 1:]
    return body[:body.index("\nEOF\n")]


def test_owner_redeploy_accepts_an_empty_list_location_being_cleared(tmp_path):
    """An empty location on the live job is cleared by deploy-job.sh (above); the owner script must not call that a change and roll back."""
    code = tmp_path / "check.py"
    code.write_text(_owner_publisher_check())

    def check(before_env, after_env):
        snap = {"commit": "a" * 12, "args": ["--live"], "memory": "1Gi", "serviceAccount": "sa"}
        b, a = tmp_path / "b.json", tmp_path / "a.json"
        b.write_text(json.dumps({**snap, "image": "old", "commit": "b" * 12, "env": before_env}))
        a.write_text(json.dumps({**snap, "image": "new", "env": {**after_env, "DEPLOYMENT_VERSION": "brain-publisher@" + "a" * 12}}))
        r = subprocess.run([sys.executable, str(code), str(b), str(a), "a" * 12, "--live"], capture_output=True, text=True)
        assert "bkt" not in r.stdout + r.stderr
        return r.returncode

    sw = {"PUBLISHER_CUSTOMER_FISH": "0"}
    assert check({**sw, "PUBLISHER_CUSTOMER_FISH_LIST": ""}, sw) == 0
    assert check({**sw, "PUBLISHER_CUSTOMER_FISH_LIST": "gs://private-bkt/fish/list.json"}, sw) == 1
    loc = {"PUBLISHER_CUSTOMER_FISH_LIST": "gs://private-bkt/fish/list.json"}
    assert check({**sw, **loc}, {**sw, **loc}) == 0
    assert check(sw, {**sw, "PUBLISHER_CUSTOMER_FISH_LIST": ""}) == 1


def test_an_empty_list_location_that_gcloud_prints_without_a_value_is_cleared(tmp_path):
    """Cloud Run's describe can leave out `value` for an empty string; that is an empty location, not a malformed one."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    g = bin_dir / "gcloud"
    g.write_text(FAKE_GCLOUD)
    g.chmod(g.stat().st_mode | stat.S_IEXEC)
    desc = tmp_path / "describe.json"
    desc.write_text(json.dumps({"metadata": {"labels": {"mode": "live"}}, "spec": {"template": {"spec": {"template": {"spec": {
        "containers": [{"env": [{"name": "PUBLISHER_CUSTOMER_FISH", "value": "0"}, {"name": "PUBLISHER_CUSTOMER_FISH_LIST"}]}]}}}}}}))
    log = tmp_path / "log"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PUBLISHER_CUSTOMER")}
    env.update(PATH=f"{bin_dir}:{env['PATH']}", FAKE_LOG=str(log), FAKE_DESCRIBE=str(desc), FAKE_DESCRIBE_MODE="ok",
               MICHAEL_APPROVED_BRAIN_PUBLISHER_DEPLOY="yes", PUBLISHER_MODE="live", PUBLICATION_ARTIFACT_BUCKET="b")   # fake gcloud, as in run()
    r = subprocess.run(["bash", SCRIPT], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    deploy = [x for x in log.read_text().splitlines() if x.startswith("gcloud run jobs deploy")]
    assert len(deploy) == 1 and "PUBLISHER_CUSTOMER_FISH=0" in deploy[0] and "PUBLISHER_CUSTOMER_FISH_LIST" not in deploy[0]
