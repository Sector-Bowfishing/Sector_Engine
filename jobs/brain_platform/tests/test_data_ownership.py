"""Cortex 3.1 data ownership as the Engine enforces it: Brains produce; the Publisher is the target writer; the Orchestrator owns operational records; the Scorer owns scores."""
import json
import os
import shutil
import subprocess

import pytest

from sector_brain_platform import data_ownership as DO
from sector_brain_platform.keys import BRAINS
from sector_brain_platform.ownership import OwnershipError, PLATFORM_WRITER, assert_owned, path_allowed
from sector_brain_platform.publisher_live.security_model import ORCHESTRATOR, PUBLISHER, SCORER, SPECIALIST, rtdb_write_allowed


def test_the_engine_ownership_table_has_no_conflict_with_the_cortex_registry():
    assert DO.audit() == []


def test_roles_are_separate_orchestrator_owns_control_scorer_owns_scores_nobody_overlaps():
    for p in ("control/orchestratorV1", "control/fleet/probe_lake", "jobs/x", "health/engine/api", "health/rtdb"):
        assert rtdb_write_allowed(ORCHESTRATOR, p) and not rtdb_write_allowed(SCORER, p), p
    for p in ("scores/wind", "scores/engine", "engine/score"):
        assert rtdb_write_allowed(SCORER, p) and not rtdb_write_allowed(ORCHESTRATOR, p), p
    for role in (ORCHESTRATOR, SCORER):
        assert not rtdb_write_allowed(role, "lakes/probe_lake/states/wind"), role              # neither platform role writes Brain intelligence
        assert not rtdb_write_allowed(role, "species/bluegill")


def test_only_the_publisher_writes_brain_intelligence_in_the_target_and_it_never_writes_platform_paths():
    assert rtdb_write_allowed(PUBLISHER, "lakes/probe_lake/states/wind", brain_id="wind")
    for p in ("scores/wind", "control/orchestratorV1", "jobs/x", "health/jobs/x", "brains/wind/score"):
        assert not rtdb_write_allowed(PUBLISHER, p, brain_id="wind"), p
    assert not rtdb_write_allowed(SPECIALIST, "lakes/probe_lake/states/wind", brain_id="wind", phase="TARGET")      # target: a specialist writes nothing
    assert rtdb_write_allowed(SPECIALIST, "lakes/probe_lake/states/wind", brain_id="wind", phase="CURRENT")        # today: direct writers stay operational until their cutover


def test_existing_direct_writers_keep_every_path_production_uses():
    for b, p in (("wind", "lakes/k/states/wind"), ("lake-brain", "lakes/k/states/lake"), ("water-temp", "lakeFleet/k/slots/waterTemp"), ("biological-state", "species/bluegill"),
                 ("wind", "brains/wind/lastSuccessfulRun"), ("wind", "brains/wind/scores"), ("sector-intelligence", "snapshots/k/latest/sectorIntelligence"), ("depth", "validation/depth/x"),
                 ("lake-brain", "health/brains/lake-brain/status"), ("lake-brain", "lakes/k/speciesPresence/x")):
        assert path_allowed(b, p), (b, p)
    # Water Clarity is CENTRAL and has no database write site (X14); its health family moved to the Orchestrator (option a, 2026-11-04, CG-3.1-15)
    assert not path_allowed("water-clarity", "health/brains/water-clarity/status") and path_allowed(PLATFORM_WRITER, "health/brains/water-clarity/status")
    # Water Temp G3 (DRAFT, Sector_Ops #52): its health family moves with its CENTRAL cutover; this branch must land in that same change
    assert not path_allowed("water-temp", "health/brains/water-temp/status") and path_allowed(PLATFORM_WRITER, "health/brains/water-temp/status")
    assert path_allowed(PLATFORM_WRITER, "scores/wind") and path_allowed(PLATFORM_WRITER, "control/orchestratorV1") and path_allowed(PLATFORM_WRITER, "jobs/probe")


def test_whole_node_and_shared_key_overwrites_are_refused():
    assert not path_allowed("biological-state", "species")                                 # the whole /species root
    assert not path_allowed("wind", "brains/wind/score") and not path_allowed("depth", "brains/depth/scores")
    with pytest.raises(OwnershipError):
        assert_owned({"brains/wind": {"status": "OK", "score": {"value": 1}}}, "wind")      # a whole-node write that would erase the scorer's field
    assert_owned({"brains/wind": {"status": "OK", "scores": {"x": 1}}}, "wind")             # the registered LEGACY wind family is allowed
    assert_owned({"brains/wind/status": "OK"}, "wind")


def test_external_admin_families_are_never_a_platform_write():
    assert not path_allowed(PLATFORM_WRITER, "access/opsUsers/u1") and not path_allowed(PLATFORM_WRITER, "control/executionControlV1")
    assert not any(path_allowed(b, "control/executionControlV1") or path_allowed(b, "access/opsUsers/u1") for b in BRAINS)


def test_brains_cannot_write_other_brains_keys():
    for a in BRAINS:
        for b in BRAINS:
            if a != b:
                assert not path_allowed(a, f"brains/{b}/status") and not path_allowed(a, f"validation/{b}/x") and not path_allowed(a, f"health/brains/{b}/status")


def test_pre_cutover_direct_writers_are_reported_as_information_with_their_publisher_target():
    fams = {x["family"]: x for x in DO.pre_cutover_direct_writes()}
    assert {"fam.brains", "fam.species", "fam.lake-states", "fam.lakefleet", "fam.snapshots", "fam.validation", "fam.activity", "fam.lake-brain-node"} <= set(fams)
    assert all(x["targetWriter"] == "platform.publisher-live" for x in fams.values())
    assert "fam.scores" not in fams and "fam.control-orchestrator-v1" not in fams                  # scores and control never go through the Publisher


def test_registry_lookup_resolves_children_to_their_family_and_writer():
    assert DO.registered_writer("/brains/wind/publication")["family"] == "fam.brains"
    assert DO.registered_writer("/lakeFleet/k/lastUpdatedAt")["family"] == "fam.lakefleet-last-updated" and DO.registered_writer("/lakeFleet/k/lastUpdatedAt")["current"] == "none"
    assert DO.registered_writer("/scores/wind")["current"] == "platform.scorer"
    assert DO.registered_writer("/health/brains/wind")["target"] == "platform.orchestrator"
    assert DO.registered_writer("/nope")["current"] == "UNREGISTERED"


# ---------------------------------------------------------------------------------------------------- python3 -m sector_brain_platform.data_ownership --sync
def _git(d, *a):
    subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *a], check=True, capture_output=True)


@pytest.fixture
def cortex(tmp_path, monkeypatch):
    """A synthetic Cortex checkout that implies today's mirror, plus a scratch copy of the mirror so no test can write the real one."""
    here = tmp_path / "pkg"
    here.mkdir()
    shutil.copy(os.path.join(DO.HERE, "data_ownership.json"), here)
    monkeypatch.setattr(DO, "HERE", str(here))
    m, root = DO.mirror(), tmp_path / "cortex"
    data = root / "projects/sector/shared/data"
    data.mkdir(parents=True)
    (root / "VERSION").write_text("9.9.9\n")
    (data / "firebase-data-contracts.json").write_text(json.dumps({"asOf": m["registryAsOf"], "families": [{**{k: v for k, v in f.items() if k != "targetWriter" or v}, "notes": "n"} for f in m["families"]]}))
    (data / "brain-architecture.json").write_text(json.dumps({"brains": [{**b, "mission": "x"} for b in m["targetBrains"]], "legacyIdentities": m["legacyIdentities"]}))
    _git(tmp_path, "init", "-q", str(root))
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "c")
    return data


def _edit_families(data, fn):
    p = data / "firebase-data-contracts.json"
    d = json.loads(p.read_text())
    fn(d["families"])
    p.write_text(json.dumps(d))


def _bytes():
    return open(os.path.join(DO.HERE, "data_ownership.json"), "rb").read()


def test_sync_keeps_only_the_mirrored_columns_and_the_file_format(cortex, capsys):
    before = _bytes()
    assert DO.main(["--sync", str(cortex)]) == 0
    sha = subprocess.run(["git", "-C", str(cortex), "rev-parse", "--short=7", "HEAD"], capture_output=True, text=True).stdout.strip()
    old = json.loads(before)["cortexVersionAtSync"]
    assert _bytes() == before.replace(old.encode(), f"9.9.9 ({sha})".encode())                     # nothing but the recorded version moved
    assert "no row changed" in capsys.readouterr().out
    after = _bytes()
    assert DO.main(["--sync", str(cortex)]) == 0 and _bytes() == after and "nothing written" in capsys.readouterr().out


def test_sync_reports_every_added_removed_and_changed_row(cortex, capsys):
    def change(fams):
        gone = fams.pop()
        next(f for f in fams if f["id"] == "fam.brains")["writer"] = "platform.publisher-live"
        fams.append({**gone, "id": "fam.new", "pattern": "/new"})
        change.gone = gone["id"]
    _edit_families(cortex, change)
    _git(cortex, "commit", "-qam", "c2")
    DO.main(["--sync", str(cortex)])
    out = capsys.readouterr().out
    for line in ("families: + fam.new", f"families: - {change.gone}", "families: ~ fam.brains.writer: '@owning-brain' -> 'platform.publisher-live'"):
        assert line in out
    assert "fam.new" in {f["id"] for f in DO.mirror()["families"]}


def test_sync_refuses_uncommitted_incomplete_or_non_git_sources_and_writes_nothing(cortex, tmp_path):
    before = _bytes()
    _edit_families(cortex, lambda fams: fams[0].pop("writer"))
    with pytest.raises(SystemExit, match="uncommitted changes"):
        DO.main(["--sync", str(cortex)])
    _git(cortex, "commit", "-qam", "c2")
    with pytest.raises(SystemExit, match="no 'writer' column"):
        DO.main(["--sync", str(cortex)])
    plain = tmp_path / "plain"
    shutil.copytree(cortex, plain)
    with pytest.raises(SystemExit, match="not readable as a Cortex git checkout"):
        DO.main(["--sync", str(plain)])
    with pytest.raises(SystemExit):
        DO.main([])                                                                                # no silent no-op: that is how the missing command went unnoticed
    assert _bytes() == before


@pytest.mark.parametrize("change,message", [(lambda fams: fams.clear(), "no families"), (lambda fams: fams.append({**fams[0], "writer": "brain.wind"}), "repeats an id")])
def test_sync_refuses_an_empty_registry_and_a_repeated_id(cortex, change, message):
    before = _bytes()
    _edit_families(cortex, change)
    _git(cortex, "commit", "-qam", "c2")
    with pytest.raises(SystemExit, match=message):
        DO.main(["--sync", str(cortex)])
    assert _bytes() == before


def test_sync_refuses_an_uncommitted_version_and_the_wrong_folder(cortex):
    before, root = _bytes(), cortex.parents[3]
    with pytest.raises(SystemExit, match="has no firebase-data-contracts.json"):
        DO.main(["--sync", str(root)])
    (root / "VERSION").write_text("10.0.0\n")
    with pytest.raises(SystemExit, match="uncommitted changes"):
        DO.main(["--sync", str(cortex)])
    assert _bytes() == before


def test_sync_takes_the_registry_date_from_cortex_and_keeps_text_readable(cortex):
    p = cortex / "firebase-data-contracts.json"
    d = json.loads(p.read_text())
    d["asOf"] = "2099-01-01"
    d["families"][0]["status"] = "é"
    p.write_text(json.dumps(d))
    _git(cortex, "commit", "-qam", "c2")
    DO.main(["--sync", str(cortex)])
    assert DO.mirror()["registryAsOf"] == "2099-01-01" and "é".encode() in _bytes()
