"""Depth's NEW candidate release: each lake's own-image curve (DEPTH-OWN-CURVE-1, attempt 3). Hidden: nothing is served or published from it."""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

import pytest

from depth_brain import knowledge as K
from depth_brain import own_curve as OC
from depth_brain.publish import publish
from depth_brain.state import build_state
from depth_brain.writer import DryRunWriter
from helpers import NOW, candidate, lake_state

HERE = os.path.dirname(os.path.abspath(__file__))
DEPTH = os.path.dirname(HERE)
PROTOCOL = os.path.join(DEPTH, "research", "tools", "depth_research", "records", "DEPTH-OWN-CURVE-1.protocol.json")
RESULT = os.path.join(DEPTH, "research", "tools", "depth_research", "records", "DEPTH-OWN-CURVE-1.result.json")

CURVE = {"poolFt": 595.0, "protocol": OC.PROTOCOL, "curve": [[0.02, 0.0], [1.5, 0.03], [6.1, 0.12], [12.0, 0.30]], "stepsFt": [0, 1.5, 6, 12],
         "imagesPerLevel": {"0": 4, "1.5": 2, "6": 2, "12": 1}, "imageYears": ["2018", "2019"]}


def own_rec(**kw):
    zones, why = OC.reference_zones(CURVE, 595.0)
    assert why == "ok"
    return candidate(tier="D", referenceZones=zones, **kw)


def test_the_rules_are_the_locked_ones():
    p = json.load(open(PROTOCOL))
    assert (OC.MIN_STEPS, OC.MIN_RISE_PER_FT, OC.FLAG_AREA_DIFF, OC.SHARE_TOLERANCE_ABS) == (
        p["measure"]["minSteps"], p["measure"]["minRisePerFt"], p["marks"]["flagAreaDiff"], p["marks"]["toleranceAbs"])
    r = json.load(open(RESULT))["primary"]
    assert r["verdict"] == "PASS" and round(r["feet"]["ft"], 2) == OC.MEASURED["maeFt"] and (r["lakes"], r["pairs"]) == (17, 45)
    assert [round(x, 2) for x in r["feet"]["range95"]] == pytest.approx(OC.MEASURED["range95Ft"], abs=0.01)


def test_the_share_is_read_on_straight_lines_and_only_inside_the_known_levels():
    pts, why = OC.check_curve(CURVE, 595.0)
    assert why == "ok"
    assert OC.share_at(pts, 3.8) == pytest.approx(0.03 + 0.09 * (3.8 - 1.5) / 4.6)
    for x in (0.02, 12.0, 13.0, -1.0, 0.0):                                 # the test's rule: strictly between the first and last known level
        assert OC.share_at(pts, x) is None
    assert OC.share_bounds(pts, -0.5) == (0.0, 0.0) and OC.share_bounds(pts, 12.5) == (0.0, 1.0)
    assert OC.cumulative_at(pts) == {3.0: pytest.approx(0.0593, abs=1e-4), 6.0: pytest.approx(0.118, abs=1e-3), 10.0: pytest.approx(0.239, abs=1e-3)}


@pytest.mark.parametrize("entry,why", [
    (None, OC.NO_CURVE),
    ({**CURVE, "curve": [[0.0, 0.0], [1.5, 0.03]]}, OC.TOO_FEW_KNOWN_LEVELS),
    ({**CURVE, "curve": [[0.0, 0.0], [1.5, 0.002], [6.0, 0.02]]}, OC.TOO_STEEP),           # 0.33% per foot, 0.5% needed
    ({**CURVE, "curve": [[0.0, 0.0], [6.0, 0.1], [1.5, 0.03]]}, OC.MALFORMED),
    ({**CURVE, "curve": [[0.0, 0.0], [1.5, float("nan")], [6.0, 0.1]]}, OC.MALFORMED),
    ({**CURVE, "poolFt": 594.0}, OC.POOL_MISMATCH),
])
def test_a_curve_the_test_would_not_read_gives_no_answer(entry, why):
    assert OC.check_curve(entry, 595.0) == (None, why)


@pytest.mark.parametrize("shares", [(0.0, -0.0049, 0.044), (0.0, 0.05, 0.0499)])          # the first is Lake Martin AL's shape in the 2027-01-02.1 build
def test_a_curve_that_gets_wetter_as_the_lake_falls_gives_no_answer(shares):
    entry = {**CURVE, "curve": [[x, y] for x, y in zip((0.0, 1.5, 6.0), shares)]}
    assert OC.check_curve(entry, 595.0) == (None, OC.DIPS) and OC.reference_zones(entry, 595.0) == (None, OC.DIPS)
    st, _ = build_state(own_rec(), lake_state(elev=591.2), NOW, own_curves={"Guntersville|AL": entry})
    assert "effectiveZones" not in st and st["effectiveDepth"]["mode"] == "shiftOnly"


def test_a_flat_stretch_is_not_a_dip():
    assert OC.check_curve({**CURVE, "curve": [[0.0, 0.0], [1.5, 0.0], [6.0, 0.1]]}, 595.0)[1] == "ok"


def test_a_steepness_of_exactly_half_a_percent_per_foot_is_read():
    assert OC.check_curve({**CURVE, "curve": [[0.0, 0.0], [5.0, 0.01], [10.0, 0.05]]}, 595.0)[1] == "ok"


def test_state_from_an_own_curve_reports_the_dry_share_and_says_how_much_never_where():
    st, meta = build_state(own_rec(), lake_state(elev=591.2), NOW, own_curves={"Guntersville|AL": CURVE})
    assert meta["kind"] == "observed" and st["effectiveDepth"]["mode"] == "zoned"
    assert st["referenceZones"]["evidenceKind"] == OC.KIND and st["referenceZones"]["support"]["knownLevelsFt"] == [0.02, 1.5, 6.1, 12.0]
    ez = st["effectiveZones"]
    dry = OC.share_at(OC.check_curve(CURVE, 595.0)[0], 3.8)
    assert ez["available"] and ez["shares"]["dry"]["lo"] <= round(dry, 3) <= ez["shares"]["dry"]["hi"]
    assert "deeper" in ez["withheldBands"]                                  # 10 ft below a level 3.8 ft down is outside the curve: no answer
    assert ez["shareToleranceAbs"] == 0.13 and ez["measuredAccuracy"]["maeFt"] == 0.40
    assert any("never where" in x for x in st["limitations"]) and not any("modeled bathymetry" in x for x in st["limitations"])


def test_a_level_beyond_the_curve_gets_no_share():
    st, _ = build_state(own_rec(), lake_state(elev=582.0), NOW, own_curves={"Guntersville|AL": CURVE})    # 13 ft down, the curve ends at 12
    assert "dry" not in st["effectiveZones"]["shares"] and "dry" in st["effectiveZones"]["withheldBands"]


def test_above_pool_no_flooded_margin_is_claimed():
    st, _ = build_state(own_rec(), lake_state(elev=596.0), NOW, own_curves={"Guntersville|AL": CURVE})
    assert st["effectiveZones"]["floodedMarginUnquantified"] is True and "floodedMarginShare" not in st["effectiveZones"]


@pytest.mark.parametrize("curves", [None, {}, {"Guntersville|AL": {**CURVE, "curve": [[0.0, 0.0], [1.5, 0.001], [6.0, 0.01]]}}])
def test_an_own_curve_record_without_its_own_valid_curve_gets_no_zones(curves):
    st, _ = build_state(own_rec(), lake_state(elev=591.2), NOW, own_curves=curves)
    assert "referenceZones" not in st and "effectiveZones" not in st and st["effectiveDepth"]["mode"] == "shiftOnly"


def make_release(d, lakes=None, recs=None):
    """A release directory as the offline builder writes it (research/tools/depth_research/own_curve_release.py)."""
    from sector_brain_platform import knowledge_release as KR
    d.mkdir()
    lakes = {"Guntersville|AL": CURVE} if lakes is None else lakes
    recs = [own_rec()] if recs is None else recs
    (d / "candidates.json").write_text(json.dumps({"schema": "depth-candidates-own-curve-v1", "manifestVersion": "t.1", "candidates": recs}))
    (d / "own_image_curves.json").write_text(json.dumps({"schema": OC.SCHEMA, "protocol": OC.PROTOCOL, "lakes": lakes, "noAnswer": {}}))
    files = KR.describe_files(str(d), list(K.OWN_CURVE_FILES))
    (d / "knowledge-release.json").write_text(json.dumps({"schemaVersion": "1.0.0", "brainId": "depth", "releaseId": "depth-knowledge-own-curve-candidate-t.1",
                                                          "store": "PACKAGED_IN_IMAGE", "owner": "depth", "approval": {"status": "NOT_RECORDED", "record": None},
                                                          "files": files, "releaseDigest": KR.release_digest(files)}))
    return str(d)


def test_the_new_release_loads_verified_and_unapproved_and_todays_release_is_unchanged(tmp_path):
    k = K.load_own_curve(make_release(tmp_path / "rel"))
    assert sorted(k.release["files"]) == sorted(K.OWN_CURVE_FILES) and not k.approved and list(K.own_curves(k)) == ["Guntersville|AL"]
    with pytest.raises(K.KnowledgeNotApproved):
        K.require_approved(k)
    today = K.load()                                                        # the one packaged release (BR-11), operator tables, untouched
    assert today.release["releaseId"] == "depth-knowledge-candidate-2026-10-20.1" and "stage_area_curves.json" in today.release["files"]


def test_a_tampered_or_wrong_release_is_refused(tmp_path):
    d = make_release(tmp_path / "rel")
    with open(os.path.join(d, "own_image_curves.json"), "a") as fh:
        fh.write(" ")
    with pytest.raises(K.KnowledgeReleaseError):
        K.load_own_curve(d)
    with pytest.raises(K.KnowledgeReleaseError):                              # today's release is not an own-curve release
        K.load_own_curve(K.RELEASE_DIR)


def test_a_local_dry_run_from_the_new_release_reads_its_own_curves(tmp_path):
    d = make_release(tmp_path / "rel")
    states = tmp_path / "states.json"
    states.write_text(json.dumps({"Guntersville|AL": lake_state(elev=591.2, obs=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))}))
    out = subprocess.run([sys.executable, os.path.join(DEPTH, "runtime", "run.py"), "--dry-run", "--own-curve-release", d, "--allow-unapproved-release",
                          "--lake-states", f"file:{states}"], capture_output=True, text=True, timeout=60)
    rep = json.loads(out.stdout.strip().splitlines()[-1])
    assert rep["published"] is False and rep["knowledgeRelease"]["releaseId"] == "depth-knowledge-own-curve-candidate-t.1" and rep["evaluated"] == 1
    assert rep["writes"] > 0 and out.returncode == 0                       # in memory only: --dry-run never builds a live writer


def test_a_dry_run_from_the_new_release_uses_own_curves_and_writes_nothing():
    manifest = {"manifestVersion": "t", "candidates": [own_rec(), candidate(lakeId="Wheeler|AL")]}
    w = DryRunWriter()
    rep = publish(manifest, {"Guntersville|AL": lake_state(elev=591.2), "Wheeler|AL": lake_state(elev=591.2)}, w, now=NOW,
                  own_curves={"Guntersville|AL": CURVE})
    assert rep["ok"] and rep["lakes"]["Guntersville|AL"]["mode"] == "zoned" and rep["lakes"]["Wheeler|AL"]["mode"] == "shiftOnly"
    st = next(p[k] for p in w.patches for k in p if k.startswith("lakes/") and k.endswith("/states/depth") and p[k]["lakeId"] == "Guntersville|AL")
    assert st["referenceZones"]["support"]["imagesPerLevel"] == [[0.0, 4], [1.5, 2], [6.0, 2], [12.0, 1]]


def test_the_new_release_can_never_be_written_from():
    out = subprocess.run([sys.executable, os.path.join(DEPTH, "runtime", "run.py"), "--write", "--own-curve-release", "x"], capture_output=True, text=True, timeout=60,
                         env={**os.environ, "DEPTH_SHADOW_WRITE_APPROVED": "1"})
    assert out.returncode == 2 and "dry-run only" in out.stderr
