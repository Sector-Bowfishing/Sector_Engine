"""engine_switches: the allowlist matches the Swift code, requests are refused unless exact, and the deploy workflow passes them safely. Offline."""
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "deploy"))

import engine_switches as S  # noqa: E402

LINK = "https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7862624551"


def read(*path):
    with open(os.path.join(ROOT, *path), encoding="utf-8") as f:
        return f.read()


@pytest.mark.parametrize("name,path", [("ENGINE_USGS_FLOW_API", "Hydrology/USGSDischarge.swift"), ("ENGINE_USGS_SITE_API", "Fetchers/USGSSiteSeries.swift")])
def test_usgs_switches_match_the_engine(name, path):
    src = read("Sources", "SectorEngine", *path.split("/"))
    assert f'environmentKey = "{name}"' in src and "?? .legacy" in src
    cases = set(re.search(r"case (legacy[^\n]*)", src).group(1).replace(" ", "").split(","))
    assert set(S.SWITCHES[name]) == cases - {"v1"}                       # v1 moves customers: a separate reviewed change


def test_wind_switch_matches_the_engine():
    src = read("Sources", "SectorEngine", "Forecast", "ConditionsForecast.swift")
    assert 'env["SECTOR_WIND_FORECAST_MODEL"], allowed.contains(v) else { return nil }' in src
    assert set(re.findall(r'"([^"]+)"', re.search(r"static let allowed: Set<String> = \[([^\]]*)\]", src).group(1))) == {S.SWITCHES["SECTOR_WIND_FORECAST_MODEL"][1]}


def test_brain_feed_switches_match_the_engine():
    src = read("Sources", "SectorEngine", "API", "ConditionsBrainFeed.swift")
    names = re.search(r'intelligenceKey = "(\w+)", fishKey = "(\w+)"', src).groups()
    assert [S.SWITCHES[n] for n in names] == [("0", "1"), ("0", "1")]
    assert 'env[intelligenceKey] == "1"' in src and 'env[fishKey] == "1"' in src            # unset, "0" and anything else are off
    for n in names:
        with pytest.raises(S.Refused):
            S.check_approval({n: "1"}, "")


def test_parse_and_canonical_order():
    assert S.parse("") == S.parse("  ") == {}
    got = S.parse(" ENGINE_USGS_SITE_API=shadow , ENGINE_USGS_FLOW_API=legacy")
    assert S.canonical(got) == "ENGINE_USGS_FLOW_API=legacy,ENGINE_USGS_SITE_API=shadow"


@pytest.mark.parametrize("bad", ["ENGINE_USGS_FLOW_API", "ENGINE_USGS_FLOW_API=", "ENGINE_USGS_FLOW_API=v1", "ENGINE_USGS_FLOW_API=Shadow", "USGS_API_KEY=x",
                                 "ENGINE_USGS_FLOW_API=shadow,", "ENGINE_USGS_FLOW_API=shadow,ENGINE_USGS_FLOW_API=legacy",
                                 "ENGINE_USGS_FLOW_API=shadow --image=x"])
def test_bad_requests_are_refused(bad):
    with pytest.raises(S.Refused):
        S.parse(bad)


def test_switches_need_an_approval_link():
    S.check_approval({}, "")
    S.check_approval({"ENGINE_USGS_FLOW_API": "shadow"}, LINK)
    for bad in ("", "yes", LINK + "x", LINK.replace("/51", "/52"), LINK.split("#")[0], "see " + LINK):
        with pytest.raises(S.Refused):
            S.check_approval({"ENGINE_USGS_FLOW_API": "shadow"}, bad)
    S.check_approval({"ENGINE_USGS_FLOW_API": "legacy", "SECTOR_WIND_FORECAST_MODEL": "best_match"}, "")      # the way back is never blocked
    with pytest.raises(S.Refused):
        S.check_approval({"ENGINE_USGS_FLOW_API": "legacy", "SECTOR_WIND_FORECAST_MODEL": "ncep_nbm_conus"}, "")
    assert S.main(["check", "--switches", "ENGINE_USGS_FLOW_API=shadow", "--approval", ""]) == 1


def test_verify_treats_unset_and_explicit_off_as_the_same():
    assert S.verify({}, {}, {"ENGINE_USGS_FLOW_API": "legacy"}) == []
    assert S.verify({"ENGINE_USGS_FLOW_API": "legacy"}, {"ENGINE_USGS_FLOW_API": "shadow"}, {}) == []
    assert len(S.verify({"ENGINE_USGS_FLOW_API": "legacy"}, {}, {"ENGINE_USGS_FLOW_API": "shadow"})) == 1
    assert len(S.verify({}, {"ENGINE_USGS_FLOW_API": "shadow"}, {})) == 1          # a live switch silently lost


def test_only_the_switches_are_read_from_a_revision():
    env = [{"name": "USGS_API_KEY", "valueFrom": {}}, {"name": "OTHER", "value": "private"}, {"name": "ENGINE_USGS_SITE_API", "value": "shadow"}]
    assert S.of_revision({"spec": {"containers": [{"env": env}]}}) == {"ENGINE_USGS_SITE_API": "shadow"}
    for bad in ({}, {"spec": {"containers": []}}, {"spec": {"containers": [{"env": [{"name": "ENGINE_USGS_SITE_API", "valueFrom": {}}]}]}}):
        with pytest.raises(S.Refused):
            S.of_revision(bad)


def test_messages_tell_a_left_over_from_a_lost_live_switch():
    assert "to clear it, deploy with switches ENGINE_USGS_FLOW_API=legacy" in S.verify({}, {}, {"ENGINE_USGS_FLOW_API": "shadow"})[0]
    lost = S.verify({}, {"ENGINE_USGS_FLOW_API": "v1"}, {})[0]
    assert "left over" not in lost and "would change it unasked" in lost


STEPS = {"gate": "The commit is HEAD of main", "preview": "No switch would go live unasked", "deploy": "deploy.sh IMAGE mode"}
ON = "SECTOR_WIND_FORECAST_MODEL=ncep_nbm_conus"


def step(key):
    """(env names -> expression, shell) of one deploy-engine.yml step, read as text (no YAML library in this suite)."""
    text = read(".github", "workflows", "deploy-engine.yml")
    body = re.split(r"\n      - ", text[text.index("name: " + STEPS[key]):])[0]
    env = dict(re.findall(r"^          ([A-Z_]+): (\$\{\{ [^}]+ \}\})", body, re.M))
    run = body.split("        run: ", 1)[1]
    return env, textwrap.dedent(run[2:]) if run.startswith("|") else run.strip()


def shell(tmp_path, key, fakes, **env):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    for name, body in fakes.items():
        (b / name).write_text("#!/usr/bin/env bash\n" + body)
        (b / name).chmod(0o755)
    full = {**os.environ, "PATH": f"{b}:{os.environ['PATH']}", "RUNNER_TEMP": str(tmp_path), "TOOL": os.path.join(ROOT, "tools", "deploy", "engine_switches.py"), **env}
    return subprocess.run(["bash", "-e", "-c", step(key)[1]], cwd=tmp_path, env=full, capture_output=True, text=True)


def test_the_inputs_reach_every_step_that_needs_them():
    ask, link = "${{ inputs.switches }}", "${{ inputs.switches_approval }}"
    assert step("gate")[0]["SWITCHES"] == ask and step("gate")[0]["SWITCHES_APPROVAL"] == link
    assert step("preview")[0]["SWITCHES"] == ask and step("preview")[0]["WORKFLOW_SHA"] == "${{ github.sha }}"
    block = re.split(r"\n      - ", read(".github", "workflows", "deploy-engine.yml").split("- id: switches\n")[1])[0]
    assert not re.search(r"^        (if|continue-on-error):", block, re.M)                     # the check can't be skipped or ignored
    assert step("deploy")[0]["ENGINE_SWITCHES"] == ask and step("deploy")[1] == "./deploy.sh"
    text = read(".github", "workflows", "deploy-engine.yml")
    assert text.index(STEPS["preview"]) < text.index("name: " + STEPS["deploy"])


@pytest.mark.parametrize("ask,link,tool,ok", [("", "", False, True), (ON, LINK, True, True), (ON, "", True, False), (ON, LINK, False, False),
                                             ("X=1", LINK, True, False)])
def test_the_build_gate_shell(tmp_path, ask, link, tool, ok):
    (tmp_path / "deploy.sh").write_text("SMOKE_SKIP_BUILD=1 IMAGE=\n" + ("ENGINE_SWITCHES\n" if tool else ""))
    if tool:
        (tmp_path / "tools" / "deploy").mkdir(parents=True)
        shutil.copy(os.path.join(ROOT, "tools", "deploy", "engine_switches.py"), tmp_path / "tools" / "deploy")
    p = shell(tmp_path, "gate", {"git": 'case "$*" in "rev-parse HEAD") echo abc;; esac\n'}, SHA="abc", SWITCHES=ask, SWITCHES_APPROVAL=link)
    assert (p.returncode == 0) is ok, p.stdout + p.stderr
    assert ("cannot set switches" in p.stdout) is bool(ask and not tool) and ("main is at" in p.stdout) is ok


@pytest.mark.parametrize("ask,serving,template,ok", [
    ("", {}, {}, True), (ON, {}, {}, True),
    ("", {}, {"SECTOR_WIND_FORECAST_MODEL": "ncep_nbm_conus"}, False),                                    # left over: stopped for any commit
    ("SECTOR_WIND_FORECAST_MODEL=best_match", {}, {"SECTOR_WIND_FORECAST_MODEL": "ncep_nbm_conus"}, True),       # cleared by name
    ("", {"SECTOR_WIND_FORECAST_MODEL": "ncep_nbm_conus"}, {"SECTOR_WIND_FORECAST_MODEL": "ncep_nbm_conus"}, True),
    ("", {"SECTOR_WIND_FORECAST_MODEL": "ncep_nbm_conus"}, {}, False)])
def test_the_preview_shell(tmp_path, ask, serving, template, ok):
    spec = lambda e: {"spec": {"containers": [{"env": [{"name": k, "value": v} for k, v in e.items()]}]}}   # noqa: E731
    fakes = {"git": '[[ "$*" == "show wf:tools/deploy/engine_switches.py" ]] && cat "$TOOL"\n',
             "gcloud": 'case "$*" in "run revisions describe old "*) echo "$SERVING_JSON";; "run services describe svc "*) echo "$SERVICE_JSON";; esac\n'}
    p = shell(tmp_path, "preview", fakes, SWITCHES=ask, PREV="old", SERVICE="svc", REGION="r", PROJECT_ID="p", WORKFLOW_SHA="wf",
              SERVING_JSON=json.dumps(spec(serving)), SERVICE_JSON=json.dumps({"spec": {"template": spec(template)}}))
    assert (p.returncode == 0) is ok, p.stdout + p.stderr


def test_the_workflow_never_puts_the_inputs_into_shell_text():
    lines = [x.strip() for x in read(".github", "workflows", "deploy-engine.yml").splitlines() if "inputs.switches" in x]
    assert lines and all(re.match(r"(SWITCHES|SWITCHES_APPROVAL|ENGINE_SWITCHES): \$\{\{ inputs\.switches(_approval)? \}\}", x) for x in lines), lines
