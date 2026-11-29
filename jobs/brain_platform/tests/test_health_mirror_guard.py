"""Sector_Ops #51 owner approval 2026-11-29 item 2 ("guard"): the health mirror follows the write guard's own rule. A Brain whose health family has no
Orchestrator cutover row (Lake, Sector Intelligence) is skipped and reported, not written, and it no longer blocks the other Brains' health or fails the
publication stage with OwnershipError."""
from sector_brain_platform import health_mirror as HM
from sector_brain_platform.ownership import PLATFORM_WRITER, assert_owned
from sector_brain_platform.publisher.registry import LAKE, WATER_TEMP, _owned_sources


class GuardedDB:
    """Enforces the platform write guard on every update, as the Orchestrator's BrainRtdb does."""
    def __init__(self, tree): self.tree, self.updates = tree, []
    def get(self, path): return self.tree.get(path)
    def update(self, d):
        assert_owned(d, PLATFORM_WRITER)
        self.updates.append(d)
        self.tree.update(d)


def _tree():
    wt_src = sorted(_owned_sources(WATER_TEMP))[0]
    lake_src = sorted(_owned_sources(LAKE))[0]
    return {f"brains/{LAKE}/health": "WARNING", f"brains/{LAKE}/staleLakeCount": 2, f"brains/{LAKE}/lastSuccessfulRun": "2026-11-29T12:00:00Z",
            f"brains/{WATER_TEMP}/health": "HEALTHY", f"brains/{WATER_TEMP}/staleLakeCount": 0, f"brains/{WATER_TEMP}/lastSuccessfulRun": "2026-11-29T12:51:00Z",
            "sources": {wt_src: {"health": "HEALTHY"}, lake_src: {"health": "HEALTHY"}}}


def test_lake_without_a_cutover_row_is_skipped_and_water_temp_is_still_written():
    db = GuardedDB(_tree())
    done = HM.stage(db, [LAKE, WATER_TEMP], write=True)          # Lake sorts first: it used to raise and stop Water Temp
    assert all(not k.startswith(f"health/brains/{LAKE}/") for u in db.updates for k in u)
    assert any(k == f"health/brains/{WATER_TEMP}/status" for u in db.updates for k in u)
    assert done[WATER_TEMP]["written"] and "skipped" not in done[WATER_TEMP]
    assert done[LAKE]["skipped"]["reason"] == "NOT_ORCHESTRATOR_OWNED" and done[LAKE]["skipped"]["count"] > 0
    assert not done[LAKE]["written"]


def test_every_written_path_passes_the_guard():
    db = GuardedDB(_tree())
    HM.stage(db, [LAKE, WATER_TEMP, "sector-intelligence", "water-clarity"], write=True)
    for u in db.updates:
        assert all(HM.orchestrator_may_write(k) for k in u)


def test_one_brains_error_does_not_block_the_others():
    class Boom(GuardedDB):
        def get(self, path):
            if path.startswith(f"brains/{LAKE}/"):
                raise RuntimeError("read failed")
            return super().get(path)
    db = Boom(_tree())
    done = HM.stage(db, [LAKE, WATER_TEMP], write=True)
    assert "read failed" in done[LAKE]["error"] and not done[LAKE]["written"]
    assert done[WATER_TEMP]["written"]


def test_dry_run_writes_nothing():
    db = GuardedDB(_tree())
    done = HM.stage(db, [LAKE, WATER_TEMP], write=False)
    assert db.updates == [] and done[WATER_TEMP]["changed"] > 0 and not done[WATER_TEMP]["written"]


def test_a_code_bug_still_fails_loudly(monkeypatch):
    import pytest
    monkeypatch.setattr(HM, "derive", lambda *a, **k: (_ for _ in ()).throw(AssertionError("derived a path outside the registry")))
    with pytest.raises(AssertionError):
        HM.stage(GuardedDB(_tree()), [WATER_TEMP], write=True)
