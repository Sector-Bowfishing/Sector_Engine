"""wt-sat-1-recorder: offline. The Brain dry run is faked (a stand-in job executable, or an injected runner); no network, no database."""
import datetime as dt
import json
import os
import re
import stat
import sys
import textwrap

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import record as R  # noqa: E402

REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
UTC = dt.timezone.utc
UNTIL = R.parse_utc(R.DEFAULT_UNTIL)


def t(day, hour=5):
    return dt.datetime(2026, 12, day, hour, 10, tzinfo=UTC)


def state(lake, model=45.0, date="2026-12-24"):
    return {"lakeId": lake, "modelCurrentF": model, "currentTempF": 47.0, "lakeLocalDate": date,
            "lakeTimeZone": "America/Chicago", "kind": "measured"}


def artifact(states):
    muts = [{"op": "SET", "path": f"/lakes/{R.lake_key(lk)}/states/waterTemp", "value": st} for lk, st in states.items()]
    return {"envelope": "x", "lineage": {"artifactId": "sha256:abc", "generatedAt": "2026-12-24T05:10:05Z"},
            "sections": [{"artifactSchema": "water-temp-publication-v1", "mutations": muts}]}


def fake_run(states=None, code=0, calls=None):
    """An injected runner: writes WORK/brain-artifact.json as artifact_entry --emit would."""
    def run(cmd):
        if calls is not None:
            calls.append(cmd)
        if code == 0:
            out = cmd[cmd.index("--emit") + 1]
            with open(out, "w") as fh:
                json.dump(artifact(states if states is not None else {lk: state(lk) for lk in R.SCORED_LAKES}), fh)
        return code, "" if code == 0 else "boom"
    return run


@pytest.fixture
def job(tmp_path):
    p = tmp_path / "bin" / "WaterTempBrainJob"
    p.parent.mkdir()
    p.write_bytes(b"not really a binary")
    return str(p)


def lines(data, day):
    return [json.loads(x) for x in open(R.day_path(data, day), encoding="utf-8")]


_N = [0]


def rec(tmp_path, job, now, run=None, until=UNTIL):
    _N[0] += 1
    return R.record(str(tmp_path / "data"), until, job, str(tmp_path / f"work{_N[0]}"), now=now,
                    run=run or fake_run(), engine="3a620751abcd")


def test_lake_keys_match_the_brain_platform():
    sys.path.insert(0, os.path.join(REPO, "jobs", "brain_platform"))
    from sector_brain_platform.keys import lake_key
    for lake in R.SCORED_LAKES:
        assert R.lake_key(lake) == lake_key(lake)
    assert len({R.lake_key(x) for x in R.SCORED_LAKES}) == 10


def test_scored_lakes_are_the_drafts_frozen_scored_lakes():
    text = open(os.path.join(REPO, "docs", "brains", "WATER_TEMP_SAT_1_PREREGISTRATION_DRAFT.md"), encoding="utf-8").read()
    rows = re.findall(r"^\| \d+ \| (.+?) \| (training|scored) \| ", text, re.M)
    if not rows:
        pytest.skip("the draft's Frozen values table is not on this branch yet")
    assert f"sha256: {R.LIST_SHA256}" in text
    assert tuple(lake.replace("\\|", "|") for lake, split in rows if split == "scored") == R.SCORED_LAKES


def test_command_is_a_dry_run_of_the_10_lakes_with_no_database_and_no_handoff(tmp_path):
    cmd = R.entry_command("/x/WaterTempBrainJob", str(tmp_path / "w"))
    assert cmd[2] == R.ARTIFACT_ENTRY and os.path.isfile(R.ARTIFACT_ENTRY)
    assert [cmd[i + 1] for i, a in enumerate(cmd) if a == "--lake"] == list(R.SCORED_LAKES)
    assert "--read-rtdb" not in cmd and "--artifact-bucket" not in cmd
    assert cmd[cmd.index("--artifact-dir") + 1] == str(tmp_path / "w" / "store")
    assert os.path.basename(cmd[cmd.index("--emit") + 1]) != "artifact.json"            # Pulse makes candidates of {out}/artifact.json


def test_records_one_line_per_lake_with_hashes(tmp_path, job):
    res = rec(tmp_path, job, t(24))
    assert res["status"] == "OK" and res["recorded"] == 10 and res["withModelCurrentF"] == 10
    got = lines(str(tmp_path / "data"), "2026-12-24")
    assert [x["lakeId"] for x in got] == list(R.SCORED_LAKES)
    first = got[0]
    assert first["modelCurrentF"] == 45.0 and first["lakeLocalDate"] == "2026-12-24" and first["error"] is None
    assert first["jobBinarySha256"] == R.sha256_file(job) and first["engineCommit"] == "3a620751abcd"
    assert first["artifactSha256"] == res["artifactSha256"] and len(first["artifactSha256"]) == 64
    assert first["artifactId"] == "sha256:abc" and first["state"]["currentTempF"] == 47.0 and len(first["stateSha256"]) == 64
    assert first["source"].startswith("WaterTempBrainJob dry run") and first["listSha256"] == R.LIST_SHA256


def test_failures_are_recorded_as_lines(tmp_path, job):
    lake0, lake1 = R.SCORED_LAKES[:2]
    states = {lk: state(lk) for lk in R.SCORED_LAKES[2:]}
    states[lake1] = {"lakeId": lake1, "currentTempF": 40.0}
    res = rec(tmp_path, job, t(24), run=fake_run(states))
    assert res["status"] == "PARTIAL" and res["withModelCurrentF"] == 8
    assert res["errors"] == {lake0: "the artifact has no state for this lake", lake1: "state has no numeric modelCurrentF"}
    res = rec(tmp_path, job, t(24, 6), run=fake_run(code=3))
    assert res["status"] == "FAILED" and set(res["errors"].values()) == {"artifact_entry exit 3: boom"}
    res = rec(tmp_path, str(tmp_path / "missing"), t(24, 7))
    assert res["status"] == "FAILED" and "not found" in next(iter(res["errors"].values()))
    assert len(lines(str(tmp_path / "data"), "2026-12-24")) == 30


def test_work_folder_must_be_new(tmp_path, job):
    (tmp_path / "w").mkdir()
    (tmp_path / "w" / "x").write_text("x")
    res = R.record(str(tmp_path / "d"), UNTIL, job, str(tmp_path / "w"), now=t(24), run=fake_run())
    assert res["status"] == "FAILED" and "not empty" in next(iter(res["errors"].values()))


def test_appends_and_seals_finished_days_write_once(tmp_path, job):
    data = str(tmp_path / "data")
    rec(tmp_path, job, t(24, 5))
    rec(tmp_path, job, t(24, 6))
    assert len(lines(data, "2026-12-24")) == 20
    assert rec(tmp_path, job, t(25, 0))["sealed"] == ["2026-12-24"]
    p = R.day_path(data, "2026-12-24")
    assert open(p + ".sha256").read() == f"{R.sha256_file(p)}  2026-12-24.jsonl\n"
    assert not os.stat(p).st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
    rec(tmp_path, job, t(27, 0))
    chain = R.chain_lines(data)
    assert [c[0] for c in chain] == ["2026-12-24", "2026-12-25"]
    assert chain[1][2] == R.chain_next(R.chain_next("", "2026-12-24", chain[0][1]), "2026-12-25", chain[1][1])
    assert R.verify(data) == {"status": "OK", "sealedDays": 2, "unsealedDays": ["2026-12-27"], "problems": []}


def test_refuses_to_append_to_a_sealed_day_and_verify_finds_tampering(tmp_path, job):
    data = str(tmp_path / "data")
    rec(tmp_path, job, t(24))
    rec(tmp_path, job, t(25))
    with pytest.raises(RuntimeError, match="already sealed"):
        rec(tmp_path, job, t(24, 7))
    p = R.day_path(data, "2026-12-24")
    os.chmod(p, 0o644)
    with open(p, "a") as fh:
        fh.write("{}\n")
    assert R.verify(data)["problems"] == ["2026-12-24: day file does not match the chain"]


def test_window_end_runs_nothing(tmp_path, job):
    rec(tmp_path, job, t(24))
    calls = []
    res = rec(tmp_path, job, t(25), run=fake_run(calls=calls), until=R.parse_utc("2026-12-25T00:00:00Z"))
    assert res == {"status": "WINDOW_ENDED", "until": "2026-12-25T00:00:00Z", "sealed": ["2026-12-24"], "recorded": 0}
    assert calls == []


def test_real_artifact_entry_with_a_stand_in_job(tmp_path):
    """End to end through the real artifact_entry.py and the water-temp builder, with a stand-in for the Swift job that writes the
    dry-run folder the way LocalDirectoryStore does (one file per path)."""
    golden = json.load(open(os.path.join(REPO, "brains", "water-temperature", "tests", "golden", "water_temp_run_updates.json")))
    template = golden["lakes/Guntersville_AL/states/waterTemp"]
    fake = tmp_path / "WaterTempBrainJob"
    fake.write_text(textwrap.dedent(f"""\
        #!{sys.executable}
        import json, os, re, sys
        a = sys.argv
        assert "--artifact-mode" in a and "--read-rtdb" not in a
        d = a[a.index("--dry-run") + 1]
        tmpl = json.loads({json.dumps(json.dumps(template))})
        for i, x in enumerate(a):
            if x == "--lake":
                lake = a[i + 1]
                k = re.sub(r"[^A-Za-z0-9]+", "_", lake)
                os.makedirs(os.path.join(d, "lakes", k, "states"), exist_ok=True)
                st = dict(tmpl, lakeId=lake, modelCurrentF=40.0 + i / 10, lakeLocalDate="2026-12-24")
                json.dump(st, open(os.path.join(d, "lakes", k, "states", "waterTemp.json"), "w"))
        """))
    fake.chmod(0o755)
    res = R.record(str(tmp_path / "data"), UNTIL, str(fake), str(tmp_path / "work"), now=t(24), engine="e")
    assert res["status"] == "OK", res
    got = lines(str(tmp_path / "data"), "2026-12-24")
    assert all(x["lakeLocalDate"] == "2026-12-24" and isinstance(x["modelCurrentF"], float) for x in got)
    assert len({x["modelCurrentF"] for x in got}) == 10 and got[0]["artifactId"]
    assert not os.path.exists(tmp_path / "work" / "artifact.json")


def test_main_exit_codes(tmp_path, job):
    assert R.main(["record", "--data", str(tmp_path / "a"), "--job", job, "--work", str(tmp_path / "w"),
                   "--until", "2026-01-01T00:00:00Z"]) == 0
    assert R.main(["record", "--data", str(tmp_path / "b"), "--job", str(tmp_path / "none"), "--work", str(tmp_path / "w2"),
                   "--until", "2099-01-01T00:00:00Z"]) == 1
    assert R.main(["verify", "--data", str(tmp_path / "a")]) == 0
