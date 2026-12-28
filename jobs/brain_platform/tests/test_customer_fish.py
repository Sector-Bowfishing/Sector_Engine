"""The Publisher's draft Fish copy, customer/lakes/{k}/fish. Every lake and list here is made up."""
import datetime as dt
import os
import re

import pytest

from sector_brain_platform.publisher.paths import CUSTOMER_COPY_FAMILIES
from sector_brain_platform.publisher_live import customer_fish as F
from sector_brain_platform.publisher_live import customer_lane as LANE

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
SWIFT = open(os.path.join(ROOT, "Sources", "SectorEngine", "API", "LakeFishOutput.swift"), encoding="utf-8").read()
NOW = dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc)
ON = {F.SWITCH: "1"}


def row(lake="Test Lake|ZZ", *species, evidence="CONFIRMED"):
    return {"lakeId": lake, "species": [{"speciesId": s, "evidence": evidence} for s in species or ("bowfin", "common_carp")]}


def doc(*rows, **over):
    return {"schema": F.SOURCE_SCHEMA, "owner": F.OWNER, "status": "APPROVED", "version": "1", "reviewedAt": "2026-12-28T00:00:00Z",
            "lakes": list(rows) or [row()]} | over


def plan(d=None, previous=None, readiness="BETA", env=ON, now=NOW):
    return F.plan(doc() if d is None else d, previous or {}, readiness=readiness, runner="pulse", publish_id="p", now=now, env=env)


def test_an_approved_lake_names_its_confirmed_species_in_order():
    w, why = plan()
    c = w["customer/lakes/Test_Lake_ZZ/fish"]
    assert c["species"] == ["common_carp", "bowfin"] and c["status"] == "AVAILABLE" and c["reviewedAt"] == "2026-12-28T00:00:00Z"
    assert why == {"Test Lake|ZZ": "AVAILABLE"}


@pytest.mark.parametrize("env", [None, {}, {F.SWITCH: "0"}, {F.SWITCH: "true"}])
def test_off_computes_nothing_and_withdraws_a_stored_copy_once(env):
    assert plan(env=env) == ({}, {})
    stored = plan()[0]
    w, why = plan(previous=stored, env=env)
    assert [c["status"] for c in w.values()] == ["UNKNOWN"] and set(why.values()) == {"NOT_ENABLED"} and "species" not in str(w)
    assert plan(previous=w, env=env)[0] == {}


@pytest.mark.parametrize("over,reason", [
    ({"status": "CANDIDATE"}, "LIST_NOT_APPROVED"), ({"status": None}, "LIST_NOT_APPROVED"), ({"schema": "x"}, "NO_LIST"), ({"owner": "wind"}, "NO_LIST"),
    ({"version": ""}, "NO_LIST"), ({"reviewedAt": "2026-12-28"}, "NO_LIST"), ({"reviewedAt": "2027-01-02T00:00:00Z"}, "NO_LIST"),
    ({"reviewedAt": "2024-12-01T00:00:00Z"}, "STALE"),
    ({"lakes": [row(evidence="SAME_SOURCE")]}, "NO_CONFIRMED_SPECIES"), ({"lakes": [row("Test Lake|ZZ", "walleye")]}, "NO_CONFIRMED_SPECIES"),
    ({"lakes": [{"lakeId": "Test Lake|ZZ", "species": [{"speciesId": "bowfin", "evidence": e} for e in ("CONFIRMED", "CONTRADICTED")]}]}, "NO_CONFIRMED_SPECIES"),
    ({"lakes": [{"lakeId": "Test Lake|ZZ", "species": "bowfin"}]}, "NO_CONFIRMED_SPECIES"),
])
def test_each_failing_gate_writes_no_copy_and_withdraws_a_stored_one(over, reason):
    assert plan(doc(**over)) == ({}, {"Test Lake|ZZ": reason})
    w, _ = plan(doc(**over), previous=plan()[0])
    assert [c["status"] for c in w.values()] == ["UNKNOWN"]


@pytest.mark.parametrize("readiness", [None, "CALIBRATION", "PROFILED", "beta"])
def test_below_beta_writes_nothing(readiness):
    assert plan(readiness=readiness) == ({}, {"Test Lake|ZZ": "FISH_NOT_BETA"})


@pytest.mark.parametrize("bad", ["text", [], {"lakes": None}, {"lakes": ["x", 1]}])
def test_a_broken_list_writes_nothing(bad):
    assert plan(bad)[0] == {}


def test_a_lake_listed_twice_or_dropped_is_withdrawn():
    stored = plan()[0]
    for d in (doc(row(), row()), doc(row("Other Lake|ZZ"))):
        assert plan(d, previous=stored)[0]["customer/lakes/Test_Lake_ZZ/fish"]["status"] == "UNKNOWN"


def test_it_is_a_registered_placeholder_and_not_wired():
    fams = [f for f in CUSTOMER_COPY_FAMILIES if f.match("/" + F.copy_path("Test Lake|ZZ"))]
    assert len(fams) == 1 and fams[0].status == "PLACEHOLDER"
    assert F.COPY not in {name for name, _ in LANE.LANE.values()} and F.OWNER not in LANE.LANE


def test_the_engine_reads_what_the_publisher_writes():
    block = SWIFT[SWIFT.index("struct CustomerCopy"):]
    assert set(next(iter(plan()[0].values()))) == set(re.findall(r"let (\w+):", block[:block.index("}")]))
    assert f'copySchema = "{F.SCHEMA}"' in SWIFT and f'brainId = "{F.OWNER}"' in SWIFT and "/fish\"" in SWIFT
    assert f"maxAgeDays: Double = {F.MAX_AGE_DAYS}" in SWIFT
    assert tuple(re.findall(r'\("([a-z_]+)", "[A-Z]', SWIFT)) == F.SPECIES
