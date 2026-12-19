"""engine_switches: the allowlist matches the Swift code, requests are refused unless exact, and the deploy workflow passes them safely. Offline."""
import os
import re
import sys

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


def test_the_workflow_never_puts_the_inputs_into_shell_text():
    lines = [x.strip() for x in read(".github", "workflows", "deploy-engine.yml").splitlines() if "inputs.switches" in x]
    assert lines and all(re.match(r"(SWITCHES|SWITCHES_APPROVAL|ENGINE_SWITCHES): \$\{\{ inputs\.switches(_approval)? \}\}", x) for x in lines), lines
