"""CycleReads: whole-node reads reused within one phase of the Orchestrator cycle, never across a write that can change them (Sector_Ops #51)."""
import copy
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import orchestrate as OR          # noqa: E402


class Counting:
    def __init__(self, tree):
        self.tree, self.gets, self.writes, self.deleted = tree, [], [], []

    def get(self, path, shallow=False):
        self.gets.append((path, shallow))
        node = self.tree
        for p in path.strip("/").split("/"):
            node = node.get(p) if isinstance(node, dict) else None
        return {k: True for k in node} if shallow and isinstance(node, dict) else copy.deepcopy(node)   # fresh objects, like parsed JSON

    def update(self, updates):
        self.writes.append(dict(updates))
        for k, v in updates.items():
            parts = k.strip("/").split("/")
            node = self.tree
            for p in parts[:-1]:
                node = node.setdefault(p, {})
            node[parts[-1]] = v

    def delete(self, path):
        self.deleted.append(path)

    other = "passed through"


def world():
    return {"brains": {"wind": {"v": 1}}, "health": {"brains": {"wind": "OK"}, "jobs": {"x": 1}}, "jobs": {"j": 1}, "scores": {"wind": 3},
            "sources": {"s": 1}, "control": {"orchestratorV1": {"a": 1}}}


@pytest.fixture
def cr():
    inner = Counting(world())
    return OR.CycleReads(inner), inner


def test_whole_nodes_are_read_once_per_phase(cr):
    c, inner = cr
    for _ in range(3):
        for p in ("brains", "/health/brains", "jobs", "scores", "sources/"):
            c.get(p)
    assert [g[0] for g in inner.gets] == ["brains", "/health/brains", "jobs", "scores", "sources/"] and c.reads_reused == 10


def test_other_paths_and_shallow_reads_always_go_to_the_database(cr):
    c, inner = cr
    for _ in range(2):
        c.get("brains/wind")
        c.get("control/orchestratorV1")
        c.get("brains", shallow=True)
    assert len(inner.gets) == 6 and c.reads_reused == 0


def test_copies_are_deep(cr):
    c, inner = cr
    c.get("brains")["wind"]["v"] = 99
    assert c.get("brains") == {"wind": {"v": 1}}
    c.get("brains")["wind"]["v"] = 98
    assert c.get("brains") == {"wind": {"v": 1}} and inner.tree["brains"]["wind"]["v"] == 1


@pytest.mark.parametrize("written,dropped", [
    ("brains/wind/v", {"brains"}),                       # inside
    ("brains", {"brains"}),                              # the node itself
    ("health", {"health/brains"}),                       # above
    ("/", {"brains", "health/brains", "jobs", "scores", "sources"}),  # root
    ("health/jobs/x", set()),                            # a sibling that only shares a prefix segment
    ("brainsX/y", set()),                                # a name that only shares leading characters
    ("control/orchestrator", set()),
])
def test_a_write_drops_exactly_the_copies_it_can_change(cr, written, dropped):
    c, inner = cr
    for p in OR.CycleReads.REUSABLE:
        c.get(p)
    n = len(inner.gets)
    c.update({written: {"new": 1}})
    for p in sorted(OR.CycleReads.REUSABLE):
        c.get(p)
    reread = {g[0] for g in inner.gets[n:]}
    assert reread == dropped


def test_a_read_after_a_write_sees_the_write(cr):
    c, _ = cr
    assert c.get("scores") == {"wind": 3}
    c.update({"scores/wind": 4})
    assert c.get("scores") == {"wind": 4}


def test_a_failed_write_still_drops_the_copy(cr):
    c, inner = cr
    c.get("jobs")

    def boom(u):
        inner.tree["jobs"]["j"] = "half-applied"
        raise RuntimeError("ambiguous")
    inner.update = boom
    with pytest.raises(RuntimeError):
        c.update({"jobs/j": 2})
    assert c.get("jobs") == {"j": "half-applied"}


def test_delete_drops_and_passes_through(cr):
    c, inner = cr
    c.get("sources")
    c.delete("sources/s")
    c.get("sources")
    assert inner.deleted == ["sources/s"] and [g[0] for g in inner.gets].count("sources") == 2


def test_new_phase_drops_everything(cr):
    c, inner = cr
    for p in OR.CycleReads.REUSABLE:
        c.get(p)
    c.new_phase()
    for p in OR.CycleReads.REUSABLE:
        c.get(p)
    assert len(inner.gets) == 2 * len(OR.CycleReads.REUSABLE)


def test_other_attributes_pass_through(cr):
    c, _ = cr
    assert c.other == "passed through"


def test_main_resets_after_every_stage_where_another_writer_runs():
    src = open(os.path.join(HERE, "..", "orchestrate.py"), encoding="utf-8").read()
    body = src[src.index("def main("):]
    for stage in ('prof.mark("execute")', 'prof.mark("publication")', 'prof.mark("scores")', 'prof.mark("shadowLane")'):
        assert body.index("live.new_phase()", body.index(stage)) - body.index(stage) < 120, stage
    pair = body.index('brains = live.get("brains") or {}')
    assert 0 < pair - body.rindex("live.new_phase()", 0, pair) < 200          # registry and health read together, never health from an earlier copy
    mirror = body.index("HM.stage(db")
    assert 0 < mirror - body.rindex("live.new_phase()", 0, mirror) < 200
    assert "live = CycleReads(BrainRtdb(RTDB_URL, tokens, brain_id=WRITER))" in body
