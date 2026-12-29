"""The Publisher's draft Sector Intelligence copy, customer/lakes/{k}/intelligence. The evaluation is real `evaluate()` output on made-up inputs."""
import copy
import datetime as dt
import json
import os
import re
import subprocess
import sys

import pytest

from sector_brain_platform.publisher.paths import CUSTOMER_COPY_FAMILIES
from sector_brain_platform.publisher_live import customer_intelligence as I
from sector_brain_platform.publisher_live import customer_lane as LANE

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
SWIFT = open(os.path.join(ROOT, "Sources", "SectorEngine", "API", "ConditionsBrainFeed.swift"), encoding="utf-8").read()
SI = os.path.join(ROOT, "brains", "sector-intelligence")
LAKE, PATH = "Guntersville|AL", "customer/lakes/Guntersville_AL/intelligence"
ON = {I.SWITCH: "1"}


def _published() -> dict:
    """One real Sector Intelligence write set, built in its own process: the Brain's modules have generic names and must not leak into this suite."""
    code = "import json, intelligence_support as S; print(json.dumps(S.run_updates()))"
    paths = [os.path.join(SI, "tests"), os.path.join(SI, "runtime"), os.path.join(ROOT, "jobs", "brain_platform"), os.path.join(ROOT, "jobs", "lib")]
    p = subprocess.run([sys.executable, "-c", code], env={**os.environ, "PYTHONPATH": os.pathsep.join(paths)}, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-2000:]
    return json.loads(p.stdout)


REAL = _published()
STATE = REAL["/lakes/Guntersville_AL/states/intelligence"]
NOW = dt.datetime.fromisoformat(STATE["generatedAt"].replace("Z", "+00:00")) + dt.timedelta(hours=1)


def updates(**over):
    """The real write set with the evaluation at BETA (it is CALIBRATION today) and `over` applied to it; `a__b` sets a nested key."""
    u = copy.deepcopy(REAL)
    s = u["/lakes/Guntersville_AL/states/intelligence"]
    s["provenance"]["readiness"] = "BETA"
    for k, v in over.items():
        *parents, leaf = k.split("__")
        node = s
        for p in parents:
            node = node[p]
        node[leaf] = v
    return u


def plan(u=None, previous=None, readiness="BETA", env=ON, now=NOW):
    return I.plan(updates() if u is None else u, previous or {}, readiness=readiness, runner="pulse", publish_id="p", now=now, env=env)


def test_a_beta_evaluation_is_copied_and_an_inventory_only_lake_is_not():
    writes, why = plan()
    assert why == {LAKE: "AVAILABLE", "Beta Reservoir|TN": "NOT_EVALUATED"}
    assert writes == {PATH: {
        "schema": "sector-customer-intelligence-v1", "lakeId": LAKE, "status": "AVAILABLE", "validationStatus": "NOT_VALIDATED", "readiness": "BETA",
        "evaluationStatus": "EVALUATED_PILOT", "evaluationVersion": "intelligence-eval-v1", "brainVersion": STATE["provenance"]["brainVersion"],
        "evaluatedAt": STATE["generatedAt"], "oldestInputAt": STATE["freshness"]["sourceObservationAt"], "inputsFresh": 4, "inputsDegraded": 1,
        "inputs": {"lake": "PUBLISHED", "waterTemp": "PUBLISHED", "waterClarity": "PUBLISHED", "wind": "PUBLISHED", "biology": "DEGRADED"},
        "runner": "pulse", "publishId": "p"}}


def test_nothing_another_brain_said_is_copied():
    species = list(STATE["inputs"]["biology"]["species"])
    assert species and "knowledgeMedian" in json.dumps(STATE)                                  # they are there to leak
    text = json.dumps(plan()[0])
    for private in [*species, "knowledge", "species", "values", "fact", "limiting", "76.2", "593", "KHSV", "elevation"]:
        assert private not in text, private


def test_what_is_published_today_is_not_copied():
    """The real evaluation says CALIBRATION, so the switch alone writes nothing."""
    assert STATE["provenance"]["readiness"] == "CALIBRATION"
    for readiness in ("CALIBRATION", "BETA", None):
        assert plan(REAL, readiness=readiness)[0] == {}
        assert plan(REAL, readiness=readiness)[1][LAKE] == "INTELLIGENCE_NOT_BETA"


@pytest.mark.parametrize("env", [None, {}, {I.SWITCH: "0"}, {I.SWITCH: "true"}])
def test_off_computes_nothing_and_withdraws_a_stored_copy_once(env):
    assert plan(env=env) == ({}, {})
    w, why = plan(previous=plan()[0], env=env)
    assert w == {PATH: {"schema": I.SCHEMA, "lakeId": LAKE, "status": "UNKNOWN", "runner": "pulse", "publishId": "p"}} and why == {LAKE: "NOT_ENABLED"}
    assert plan(previous=w, env=env)[0] == {}


STALE4 = {s: {"status": "STALE"} for s in ("lake", "waterTemp", "waterClarity", "wind")}


@pytest.mark.parametrize("over,reason", [
    ({"provenance__readiness": "PRODUCTION"}, "INTELLIGENCE_NOT_BETA"), ({"evaluationVersion": "intelligence-eval-v2"}, "UNKNOWN_CONTRACT"),
    ({"validation__status": "VALIDATED"}, "UNKNOWN_CONTRACT"), ({"kind": "not_evaluated"}, "NOT_EVALUATED"),
    ({"provenance__qualityFlags": ["PILOT", "ABSTAINED"]}, "ABSTAINED"), ({"inputs": {**STATE["inputs"], **STALE4}}, "ABSTAINED"),
    ({"provenance__qualityFlags": None}, "MALFORMED"), ({"provenance__brainVersion": ""}, "MALFORMED"), ({"synthesis__inputsFresh": 5}, "MALFORMED"),
    ({"inputs__moon": {"status": "PUBLISHED"}}, "MALFORMED"), ({"inputs__wind": {"status": "FINE"}}, "MALFORMED"), ({"inputs": None}, "MALFORMED"),
    ({"generatedAt": "2026-10-12T23:00:00"}, "MALFORMED"), ({"freshness__sourceObservationAt": "x"}, "MALFORMED"),
    ({"freshness__sourceObservationAt": "0001-01-01T00:00:00Z"}, "MALFORMED"), ({"freshness__sourceObservationAt": "2026-10-05T22:59:59Z"}, "MALFORMED"),
    ({"freshness__sourceObservationAt": "2026-10-12T23:00:01Z"}, "MALFORMED"),
    ({"generatedAt": "2026-10-11T23:59:59Z", "freshness__sourceObservationAt": "2026-10-11T22:00:00Z"}, "STALE"), ({"generatedAt": "2026-10-13T00:10:01Z"}, "STALE"),
])
def test_each_failing_gate_writes_no_copy_and_withdraws_a_stored_one(over, reason):
    writes, why = plan(updates(**over))
    assert writes == {} and why[LAKE] == reason
    assert [c["status"] for c in plan(updates(**over), previous=plan()[0])[0].values()] == ["UNKNOWN"]


@pytest.mark.parametrize("oldest", ["2026-10-05T23:00:00Z", "2026-10-12T23:00:00Z"])
def test_an_input_time_at_either_limit_is_copied(oldest):
    assert plan(updates(freshness__sourceObservationAt=oldest))[0][PATH]["oldestInputAt"] == oldest


def test_the_oldest_input_time_is_left_out_when_the_brain_states_none():
    u = updates()
    del u["/lakes/Guntersville_AL/states/intelligence"]["freshness"]["sourceObservationAt"]
    assert "oldestInputAt" not in plan(u)[0][PATH]


def test_it_is_a_registered_placeholder_wired_behind_its_own_switch():
    fams = [f for f in CUSTOMER_COPY_FAMILIES if f.match("/" + I.copy_path(LAKE))]
    assert len(fams) == 1 and fams[0].status == "PLACEHOLDER"
    assert LANE.LANE[I.BRAIN_ID] == (I.COPY, I.SWITCH)
    assert [b for b, (name, _sw) in LANE.LANE.items() if name == I.COPY] == [I.BRAIN_ID]


class _Db:
    def __init__(self, tree=None):
        self.tree, self.gets, self.updates = copy.deepcopy(tree or {}), [], []

    def get(self, path):
        self.gets.append(path)
        node = self.tree
        for part in [p for p in path.strip("/").split("/") if p]:
            node = node.get(part) if isinstance(node, dict) else None
        return copy.deepcopy(node)

    def update(self, u):
        self.updates.append(copy.deepcopy(u))


def _lane(u, env, db, now=NOW):
    return LANE.write_pass(I.BRAIN_ID, u, {"publishId": "p"}, rtdb=db, env=env, runner="pulse", now=now)


def _beta_registry(u):
    u["/brains/sector-intelligence"]["status"] = "BETA"
    return u


@pytest.mark.parametrize("env", [None, {}, {"PUBLISHER_CUSTOMER_CLARITY": "1"}])
def test_the_lane_does_nothing_while_the_switch_is_absent(env):
    db = _Db({"customer": {"lakes": {"Guntersville_AL": {"intelligence": {"lakeId": LAKE, "status": "AVAILABLE"}}}}})
    assert _lane(_beta_registry(updates()), env, db) is None
    assert db.gets == [] and db.updates == []


def test_the_lane_writes_the_copy_when_on_and_both_say_beta():
    db = _Db()
    rep = _lane(_beta_registry(updates()), ON, db)
    assert db.updates == [plan()[0]] and list(db.updates[0]) == [PATH]
    assert rep["copy"] == I.COPY and rep["switchedOn"] and rep["readiness"] == "BETA" and rep["written"] == 1


def test_the_lane_writes_nothing_at_todays_calibration_registry():
    db = _Db()
    rep = _lane(updates(), ON, db)                       # registry says CALIBRATION, as the Brain does today
    assert db.updates == [] and rep["written"] == 0 and rep["readiness"] == "CALIBRATION"


def test_the_lane_withdraws_a_stored_copy_once_when_switched_off():
    db = _Db({"customer": {"lakes": {"Guntersville_AL": {"intelligence": {"lakeId": LAKE, "status": "AVAILABLE"}}}}})
    _lane(_beta_registry(updates()), {I.SWITCH: "0"}, db)
    assert db.updates == [{PATH: {"schema": I.SCHEMA, "lakeId": LAKE, "status": "UNKNOWN", "runner": "pulse", "publishId": "p"}}]
    db2 = _Db({"customer": {"lakes": {"Guntersville_AL": {"intelligence": db.updates[0][PATH]}}}})
    _lane(_beta_registry(updates()), {I.SWITCH: "0"}, db2)
    assert db2.updates == []


def test_the_lane_refuses_any_key_but_its_own_copy():
    for k in (PATH.replace("intelligence", "fish"), "lakes/Guntersville_AL/states/intelligence", "customer/lakes/A.B/intelligence"):
        assert not LANE.key_allowed(I.BRAIN_ID, k)
    assert LANE.key_allowed(I.BRAIN_ID, PATH)


def test_the_engine_reads_what_the_publisher_writes():
    block = SWIFT[SWIFT.index("struct CustomerCopy"):]
    assert set(plan()[0][PATH]) == set(re.findall(r"let (\w+):", block[:block.index("}")]))
    for name, value in (("copySchema", I.SCHEMA), ("brainId", I.BRAIN_ID), ("evaluationStatus", I.EVALUATION_STATUS), ("evaluationVersion", I.EVALUATION_VERSION),
                        ("notValidated", I.VALIDATION), ("readinessServed", I.READINESS)):
        assert f'{name} = "{value}"' in SWIFT, name
    assert f"maxInputAgeHours: Double = {I.MAX_INPUT_AGE_HOURS}\n" in SWIFT
    assert f"maxAgeHours: Double = {I.MAX_AGE_HOURS}\n" in SWIFT and f"minFreshInputs = {I.MIN_FRESH_INPUTS}\n" in SWIFT
    for name, values in (("inputNames", I.INPUTS), ("inputStatuses", I.INPUT_STATUSES)):
        assert set(re.findall(r'"(\w+)"', re.search(rf"{name}: Set<String> = \[([^\]]*)\]", SWIFT).group(1))) == set(values)
    assert '/intelligence"' in SWIFT


def test_the_brain_abstains_at_the_same_number_of_inputs():
    src = open(os.path.join(SI, "runtime", "evaluation.py"), encoding="utf-8").read()
    assert re.search(rf"^MIN_FRESH_INPUTS = {I.MIN_FRESH_INPUTS}\b", src, re.M)
