"""Local satellite input: verified files in, plants-or-unknown observations out; a bad input refuses the run. Synthetic looks only."""
import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone

import helpers as H
import numpy as np
import pytest

from vegetation_brain import observer as O, scene_input as SI
from vegetation_research.build_scene_input import build

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN = os.path.join(HERE, "runtime", "run.py")
OFFLINE = {"PATH": "/usr/bin:/bin", "PYTHONPATH": os.path.join(HERE, "..", "..", "jobs", "brain_platform")}
LAKE, EMPTY = "Abiquiu Lake|NM", "Gull Lake|MN"                                    # both PROFILED in the packaged fleet manifest
BED = H.patch((40, 60), (40, 60))
TODAY = date(2025, 8, 1)


def dn(a):
    return np.round(a / 1e-4).astype("uint16")


def write_looks(d, key, days, *, plant=None, water_swir=0.003, mask=None, **meta):
    np.savez(d / f"{key}_mask.npz", mask=H.lake_mask() if mask is None else mask)
    for day in days:
        scl, red, nir, swir = H.scene_arrays(plant=plant, swir_water=water_swir)
        scl[0, 0] = day.day                                                        # off the lake: makes each synthetic look a different file
        np.savez(d / f"{key}_{day}.npz", scl=scl, red=dn(red), nir=dn(nir), swir=dn(swir), **meta)


def make(d, *, ref=H.REF, lakes=((LAKE, "a", BED),), edit=None, **kw):
    for _, key, plant in lakes:
        write_looks(d, key, [ref + timedelta(days=i) for i in (-4, -2, 0)], plant=plant, **kw)
    index = build(str(d), [{"lakeId": lid, "key": key, "referenceDate": ref.isoformat()} for lid, key, _ in lakes])
    if edit:
        edit(index)
    (d / SI.INDEX).write_text(json.dumps(index))
    return str(d / SI.INDEX)


def test_looks_become_observations(tmp_path):
    obs, ctx = SI.load(make(tmp_path, lakes=((LAKE, "a", BED), (EMPTY, "b", None))), TODAY)
    assert O.presence(obs[LAKE])[0] == "PRESENT" and obs[LAKE].plant_cells == 16 and obs[LAKE].n_accepted == 3
    assert O.presence(obs[EMPTY])[0] == "UNKNOWN" and ctx[LAKE] == {"collection": "sentinel-2-l2a"}


def test_a_lake_with_no_looks_is_unknown(tmp_path):
    obs, _ = SI.load(make(tmp_path, edit=lambda i: i["lakes"][0].update(scenes=[])), TODAY)
    assert O.presence(obs[LAKE]) == ("UNKNOWN", "NO_SCENE")


def test_a_look_without_open_water_is_skipped_and_said_so(tmp_path):
    obs, _ = SI.load(make(tmp_path, lakes=((LAKE, "a", np.ones((100, 100), bool)),)), TODAY)
    assert O.presence(obs[LAKE])[0] == "UNKNOWN" and any("3 look(s) skipped" in n for n in obs[LAKE].notes)


def scene0(**kw):
    return lambda i: i["lakes"][0]["scenes"][0].update(kw)


@pytest.mark.parametrize("edit,match", [
    (scene0(sha256="0" * 64), "SHA-256"),
    (scene0(file="../a_mask.npz"), "plain file name"),
    (scene0(file="missing.npz"), "unreadable"),
    (scene0(date="2025-08-02"), "after the run date"),
    (scene0(date="soon"), "ValueError"),
    (scene0(collection="sentinel-2-c1-l2a"), "one collection"),
    (scene0(id="2025-07-20"), "same id"),
    (scene0(date="2025-07-20"), "same date"),
    (lambda i: i["lakes"][0]["scenes"][0].update({k: i["lakes"][0]["scenes"][1][k] for k in ("file", "sha256")}), "same file"),
    (lambda i: i.update(schema="other"), "schema"),
    (lambda i: i["lakes"].append(i["lakes"][0]), "listed twice"),
    (lambda i: i["lakes"][0].update(referenceDate="2025-08-02"), "after the run date"),
    (lambda i: i["lakes"][0].pop("mask"), "KeyError"),
    (lambda i: [s.update(collection="landsat") for s in i["lakes"][0]["scenes"]], "offset convention|unknown S2 collection"),
    (lambda i: [s.update(collection="sentinel-2-c1-l2a") for s in i["lakes"][0]["scenes"]], "expected ~1000-1100"),
])
def test_a_bad_index_refuses(tmp_path, edit, match):
    with pytest.raises(SI.SceneInputError, match=match):
        SI.load(make(tmp_path, edit=edit), TODAY)


def test_bad_pixels_refuse(tmp_path):
    with pytest.raises(SI.SceneInputError, match="offset convention"):             # digital numbers that still carry the +1000 offset
        SI.load(make(tmp_path, water_swir=0.103), TODAY)
    with pytest.raises(SI.SceneInputError, match="grid"):
        SI.load(make(tmp_path, mask=np.ones((50, 50), bool)), TODAY)
    with pytest.raises(SI.SceneInputError, match="boolean"):
        SI.load(make(tmp_path, mask=np.ones((100, 100))), TODAY)


@pytest.mark.parametrize("damage", ["text", "empty", "deflate"])
def test_a_damaged_file_with_a_matching_hash_refuses(tmp_path, damage):
    path = make(tmp_path)
    f = tmp_path / "a_mask.npz"
    if damage == "deflate":
        np.savez_compressed(f, mask=np.random.default_rng(0).random((100, 100)) > 0.5)
        raw = bytearray(f.read_bytes())
        raw[200:400] = b"\xff" * 200
        f.write_bytes(bytes(raw))
    else:
        f.write_bytes(b"not an array file" if damage == "text" else b"")
    index = json.loads((tmp_path / SI.INDEX).read_text())
    index["lakes"][0]["mask"]["sha256"] = SI.hashlib.sha256(f.read_bytes()).hexdigest()
    (tmp_path / SI.INDEX).write_text(json.dumps(index))
    with pytest.raises(SI.SceneInputError, match="not a usable array file"):
        SI.load(path, TODAY)


def test_a_confirmed_offset_never_vouches_for_the_collection_that_carries_one(tmp_path):
    def as_c1(i):
        for s in i["lakes"][0]["scenes"]:
            s.update(collection="sentinel-2-c1-l2a", offsetConfirmed=True)
    with pytest.raises(SI.SceneInputError, match="expected ~1000-1100"):
        SI.load(make(tmp_path, edit=as_c1), TODAY)


@pytest.mark.parametrize("meta,confirmed", [
    ({"boa": [True], "baseline": ["05.00"]}, True), ({"boa": [False], "baseline": ["02.14"]}, True), ({"boa": [True, False], "baseline": ["05.00", "04.00"]}, False),
    ({"boa": [False], "baseline": [""]}, False), ({"boa": [True], "baseline": []}, False), ({}, False)])
def test_a_hazy_look_is_read_only_when_its_metadata_confirms_the_offset(tmp_path, meta, confirmed):
    """Three real Minnesota looks have water at 809-1,105 digital numbers from haze, with the offset already removed."""
    path = make(tmp_path, water_swir=0.09, **meta)
    assert {s["offsetConfirmed"] for s in json.loads((tmp_path / SI.INDEX).read_text())["lakes"][0]["scenes"]} == {confirmed}
    if confirmed:
        assert O.presence(SI.load(path, TODAY)[0][LAKE])[0] == "PRESENT"
    else:
        with pytest.raises(SI.SceneInputError, match="offset convention"):
            SI.load(path, TODAY)


def test_only_observable_fleet_lakes_are_accepted():
    m = {"candidates": [{"lakeId": "A", "readiness": "PROFILED"}, {"lakeId": "B", "readiness": "BLOCKED"}]}
    SI.check_lakes({"A": 1}, m)
    for bad in ("B", "Nowhere"):
        with pytest.raises(SI.SceneInputError, match=bad):
            SI.check_lakes({"A": 1, bad: 1}, m)


# ------------------------------------------------------------------------------------- run.py
def run(*args, cwd):
    return subprocess.run([sys.executable, RUN, *args], capture_output=True, text=True, env=OFFLINE, timeout=120, cwd=str(cwd))


def dry(tmp_path, *extra):
    out = tmp_path / "out.json"
    r = run("--dry-run", str(out), "--allow-unapproved-release", *extra, cwd=tmp_path)
    return r, (json.loads(r.stdout) if r.returncode == 0 else None), (json.loads(out.read_text()) if out.exists() else None)


def test_the_flag_is_off_by_default_and_adds_only_the_given_lakes(tmp_path):
    d = tmp_path / "in"
    d.mkdir()
    make(d, ref=datetime.now(timezone.utc).date() - timedelta(days=2), lakes=((LAKE, "a", BED), (EMPTY, "b", None)))
    r0, off, _ = dry(tmp_path)
    assert r0.returncode == 0 and off["observed"] == 0
    r1, on, dumped = dry(tmp_path, "--scene-input", str(d))
    assert r1.returncode == 0, r1.stderr
    assert on["observed"] == 1 and on["evaluated"] == off["evaluated"] + 2 and on["published"] is False
    lakes = dumped.get("tree", dumped)["lakes"]
    a, b = (lakes[k]["states"]["vegetation"] for k in ("Abiquiu_Lake_NM", "Gull_Lake_MN"))
    assert a["surfaceVegetation"]["status"] == "PRESENT" and a["surfaceVegetation"]["source"]["collection"] == "sentinel-2-l2a"
    assert b["surfaceVegetation"]["status"] == "UNKNOWN" and b["surfaceVegetation"]["statusReason"] == "ABSENCE_NOT_CLAIMED"


def test_refusals_write_nothing(tmp_path):
    for missing in (str(tmp_path / "nowhere"), ""):                                # an empty value (an unset shell variable) is not "off"
        r, _, dumped = dry(tmp_path, "--scene-input", missing)
        assert r.returncode == 2 and "REFUSED" in r.stderr and dumped is None
    d = tmp_path / "in"
    d.mkdir()
    make(d, lakes=(("Not A Lake|ZZ", "a", BED),))
    r, _, dumped = dry(tmp_path, "--scene-input", str(d))
    assert r.returncode == 2 and "not observable" in r.stderr and dumped is None
    r = run("--dry-run", str(tmp_path / "x.json"), "--scene-input", str(d), cwd=tmp_path)
    assert r.returncode == 2 and "BLOCKED_AWAITING_APPROVED_RELEASE" in r.stderr   # the flag never stands in for the release approval
    r = run("--plan", "--scene-input", str(d), cwd=tmp_path)
    assert r.returncode == 2 and "needs --dry-run" in r.stderr
