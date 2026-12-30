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


class Db:
    def __init__(self, tree=None):
        self.tree, self.gets, self.sent = tree or {}, [], []

    def get(self, path):
        self.gets.append(path)
        return self.tree.get(path)

    def update(self, u):
        self.sent.append(u)


def run(db, env=ON, load=doc, **kw):
    return F.write_pass(load_list=load, rtdb=db, env=env, runner="cloud", publish_id="p", now=NOW, **kw)


def boom():
    raise OSError("list unreadable")


def stored(w):
    return {k.split("/")[2]: {"fish": c, "clarity": {"status": "AVAILABLE"}} for k, c in w.items()}


def test_pass_absent_switch_touches_nothing():
    db = Db()
    assert run(db, env={}, load=boom) is None and run(db, env={F.LIST_ENV: "gs://bkt/x"}, load=boom) is None
    assert db.gets == db.sent == []


def test_pass_writes_only_fish_copies_once_and_reports_counts_only():
    db = Db({"brains/biological-state/status": "BETA"})
    rep = run(db)
    assert list(db.sent[0]) == ["customer/lakes/Test_Lake_ZZ/fish"] and rep["written"] == 1 and rep["reasons"] == {"AVAILABLE": 1}
    assert "Test" not in str(rep) and "bowfin" not in str(rep)
    again = Db({"brains/biological-state/status": "BETA", "customer/lakes": stored(db.sent[0])})
    assert F.write_pass(load_list=doc, rtdb=again, env=ON, runner="cloud", publish_id="later", now=NOW)["written"] == 0 and again.sent == []


@pytest.mark.parametrize("status", [None, "CALIBRATION"])
def test_pass_below_beta_writes_nothing(status):
    db = Db({"brains/biological-state/status": status})
    assert run(db, load=boom)["written"] == 0 and db.sent == []
    db.tree["customer/lakes"] = stored(plan()[0])                              # a drop below BETA withdraws even when the list can't be read
    assert run(db, load=boom)["written"] == 1 and [c["status"] for c in db.sent[0].values()] == ["UNKNOWN"]


def test_two_lakes_that_share_a_database_key_get_no_copy():
    assert plan(doc(row("A B|ZZ"), row("A.B|ZZ"), row()))[0].keys() == {"customer/lakes/Test_Lake_ZZ/fish"}


def test_pass_off_withdraws_without_reading_the_list_even_when_fish_is_disabled():
    db = Db({"customer/lakes": stored(plan()[0])})
    assert run(db, env={F.SWITCH: "0"}, load=boom, brain_enabled=False)["written"] == 1
    assert [c["status"] for c in db.sent[0].values()] == ["UNKNOWN"]


def test_pass_with_fish_disabled_computes_nothing():
    db = Db({"customer/lakes": stored(plan()[0])})
    assert run(db, load=boom, brain_enabled=False)["status"] == "HELD" and db.gets == db.sent == []


def test_pass_an_unreadable_list_raises_and_withdraws_nothing():
    db = Db({"brains/biological-state/status": "BETA", "customer/lakes": stored(plan()[0])})
    with pytest.raises(OSError):
        run(db, load=boom)
    assert db.sent == []


def test_list_location_is_a_private_object_or_absent():
    assert F.list_location({F.LIST_ENV: "gs://my-bkt/a/b.json"}) == ("my-bkt", "a/b.json")
    for bad in ("", "gs://b1/a=b.json", "gs://bkt/a\n", "https://x/y", "gs://bucket", "/tmp/x", "gs://bkt/a b"):
        with pytest.raises(ValueError):
            F.list_location({F.LIST_ENV: bad})


@pytest.mark.parametrize("key", ["customer/lakes/A/clarity", "customer/lakes/A/B/fish", "brains/biological-state/fish", "customer/lakes/fish"])
def test_no_other_key_can_be_written(key):
    with pytest.raises(PermissionError):
        F.assert_keys({key: {}})


def test_it_is_a_registered_placeholder_with_its_own_step_not_a_lane_entry():
    fams = [f for f in CUSTOMER_COPY_FAMILIES if f.match("/" + F.copy_path("Test Lake|ZZ"))]
    assert len(fams) == 1 and fams[0].status == "PLACEHOLDER"
    assert F.COPY not in {name for name, _ in LANE.LANE.values()} and F.OWNER not in LANE.LANE


def test_the_engine_reads_what_the_publisher_writes():
    block = SWIFT[SWIFT.index("struct CustomerCopy"):]
    assert set(next(iter(plan()[0].values()))) == set(re.findall(r"let (\w+):", block[:block.index("}")]))
    assert f'copySchema = "{F.SCHEMA}"' in SWIFT and f'brainId = "{F.OWNER}"' in SWIFT and "/fish\"" in SWIFT
    assert f"maxAgeDays: Double = {F.MAX_AGE_DAYS}" in SWIFT
    assert tuple(re.findall(r'\("([a-z_]+)", "[A-Z]', SWIFT)) == F.SPECIES
