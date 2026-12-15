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
    if not rows and "`sha256: <to fill>`" in text:
        pytest.skip("the draft's lake list is not frozen on this branch yet (#302); fails, not skips, once it is")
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
    assert first["warnings"] == [] and res["warnings"] == [] and res["flaggedPartialLine"] is False


def test_failures_are_recorded_as_lines(tmp_path, job):
    lake0, lake1 = R.SCORED_LAKES[:2]
    states = {lk: state(lk) for lk in R.SCORED_LAKES[2:]}
    states[lake1] = {"lakeId": lake1, "currentTempF": 40.0}
    res = rec(tmp_path, job, t(24), run=fake_run(states))
    assert res["status"] == "PARTIAL" and res["withModelCurrentF"] == 8
    assert res["errors"] == {lake0: "the artifact has no state for this lake", lake1: "state has no finite numeric modelCurrentF"}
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
    res = R.verify(data, now=t(27))
    assert res == {"status": "OK", "sealedDays": 2, "unsealedDays": ["2026-12-27"], "problems": [],
                   "chainHead": {"date": "2026-12-25", "link": chain[1][2]}}


def test_refuses_to_append_to_a_sealed_day_and_verify_finds_tampering(tmp_path, job):
    data = str(tmp_path / "data")
    rec(tmp_path, job, t(24))
    rec(tmp_path, job, t(25))
    assert rec(tmp_path, job, t(24, 7))["status"] == "CLOCK_BEHIND"          # never appends to a sealed day
    p = R.day_path(data, "2026-12-24")
    os.chmod(p, 0o644)
    with open(p, "a") as fh:
        fh.write("{}\n")
    assert R.verify(data, now=t(25))["problems"] == ["2026-12-24: day file does not match the chain"]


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


def _main(tmp_path, name, job, until, run):
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = R.main(["record", "--data", str(tmp_path / name), "--job", job, "--work", str(tmp_path / f"w-{name}"),
                       "--until", until], run=run)
    return code, json.loads(buf.getvalue())


def test_main_exit_codes(tmp_path, job, monkeypatch):
    monkeypatch.setenv("SECTOR_ENGINE_COMMIT", "3a620751abcd")
    future = "2099-01-01T00:00:00Z"
    assert _main(tmp_path, "ok", job, future, fake_run())[0] == 0
    code, out = _main(tmp_path, "ok2", job, future, fake_run())
    assert code == 0 and out["status"] == "OK" and out["warnings"] == []
    code, out = _main(tmp_path, "partial", job, future, fake_run({R.SCORED_LAKES[0]: state(R.SCORED_LAKES[0])}))
    assert code == 0 and out["status"] == "PARTIAL" and out["withModelCurrentF"] == 1
    code, out = _main(tmp_path, "failed", job, future, fake_run(code=3))
    assert code == 1 and out["status"] == "FAILED"
    code, out = _main(tmp_path, "nojob", str(tmp_path / "none"), future, fake_run())
    assert code == 1 and out["status"] == "FAILED"
    code, out = _main(tmp_path, "ended", job, "2026-01-01T00:00:00Z", fake_run())
    assert code == 0 and out["status"] == "WINDOW_ENDED" and not os.path.exists(tmp_path / "ended" / "2026")
    assert R.main(["verify", "--data", str(tmp_path / "ok")]) == 0
    os.makedirs(tmp_path / "bad" / "2026")
    (tmp_path / "bad" / "2026" / "2026-01-01.jsonl.sha256").write_text("x")
    assert R.main(["verify", "--data", str(tmp_path / "bad")]) == 1


def test_engine_commit_unset_is_recorded_as_a_warning(tmp_path, job, monkeypatch):
    monkeypatch.delenv("SECTOR_ENGINE_COMMIT", raising=False)
    code, out = _main(tmp_path, "d", job, "2099-01-01T00:00:00Z", fake_run())
    assert code == 0 and out["warnings"] == [R.NO_ENGINE]
    import glob
    (day_file,) = glob.glob(str(tmp_path / "d" / "[0-9]*" / "*.jsonl"))
    got = [json.loads(x) for x in open(day_file)]
    assert all(x["engineCommit"] is None and x["warnings"] == [R.NO_ENGINE] for x in got)


def test_non_finite_model_value_is_an_error_line_and_lines_stay_strict_json(tmp_path, job):
    lake0 = R.SCORED_LAKES[0]
    states = {lk: state(lk) for lk in R.SCORED_LAKES}
    states[lake0] = dict(state(lake0), modelCurrentF=float("nan"), detail={"x": [float("inf")]})
    res = rec(tmp_path, job, t(24), run=fake_run(states))
    assert res["status"] == "PARTIAL" and res["errors"] == {lake0: "state has no finite numeric modelCurrentF"}
    raw = open(R.day_path(str(tmp_path / "data"), "2026-12-24")).read()
    assert "NaN" not in raw and "Infinity" not in raw
    first = json.loads(raw.splitlines()[0], parse_constant=lambda c: pytest.fail(c))
    assert first["modelCurrentF"] is None and first["state"]["detail"] == {"x": [None]}
    assert "modelCurrentF" in first["warnings"][0] and "detail.x[0]" in first["warnings"][0]


# ---------------------------------------------------------------- crash windows: sealing is resumable
def _clean_chain(tmp_path, job):
    """The chain a crash-free history gives: records on 12-24, then the 12-25 run seals 12-24."""
    (tmp_path / "clean").mkdir()
    rec(tmp_path / "clean", job, t(24))
    rec(tmp_path / "clean", job, t(25))
    return R.chain_lines(str(tmp_path / "clean" / "data"))


def _crashed(tmp_path, job, window):
    data = str(tmp_path / "data")
    rec(tmp_path, job, t(24))
    p = R.day_path(data, "2026-12-24")
    sha = R.sha256_file(p)
    link = R.chain_next("", "2026-12-24", sha)
    if window == "sha256 cut short":
        with open(p + ".sha256", "w") as fh:
            fh.write(sha[:20])
        os.chmod(p + ".sha256", 0o444)
    if window in ("sha256 written", "chmod done", "chain line cut short"):
        with open(p + ".sha256", "w") as fh:
            fh.write(f"{sha}  2026-12-24.jsonl\n")
        os.chmod(p + ".sha256", 0o444)
    if window in ("chmod done", "chain line cut short"):
        os.chmod(p, 0o444)
    if window == "chain line cut short":
        with open(os.path.join(data, "chain.sha256"), "w") as fh:
            fh.write(f"2026-12-24  {sha}  {link[:30]}")
    return data


@pytest.mark.parametrize("window", ["sha256 cut short", "sha256 written", "chmod done", "chain line cut short"])
def test_every_seal_crash_window_is_finished_by_the_next_run(tmp_path, job, window):
    clean = _clean_chain(tmp_path, job)
    data = _crashed(tmp_path, job, window)
    if window != "sha256 cut short":
        assert R.verify(data, now=t(25))["status"] == "BROKEN"              # visible until finished
    res = rec(tmp_path, job, t(25))
    assert res["status"] == "OK" and res["sealed"] == ["2026-12-24"]
    assert R.chain_lines(data) == clean                                      # the same chain as without the crash
    assert R.verify(data, now=t(25))["status"] == "OK"
    p = R.day_path(data, "2026-12-24")
    assert not os.stat(p).st_mode & 0o222


def test_a_complete_sha256_that_does_not_match_is_refused_not_overwritten(tmp_path, job):
    data = str(tmp_path / "data")
    rec(tmp_path, job, t(24))
    p = R.day_path(data, "2026-12-24")
    with open(p + ".sha256", "w") as fh:
        fh.write(f"{'0' * 64}  2026-12-24.jsonl\n")
    with pytest.raises(RuntimeError, match="does not match its .sha256"):
        rec(tmp_path, job, t(25))


# ---------------------------------------------------------------- verify is complete
def _two_sealed_days(tmp_path, job):
    data = str(tmp_path / "data")
    for day in (24, 25, 26):
        rec(tmp_path, job, t(day))
    return data


def test_verify_reports_a_truncated_chain(tmp_path, job):
    data = _two_sealed_days(tmp_path, job)
    c = os.path.join(data, "chain.sha256")
    lines = open(c).read().splitlines(True)
    open(c, "w").write(lines[0])
    assert R.verify(data, now=t(26))["problems"] == ["2026-12-25: .sha256 present but not in the chain",
                                                      "2026-12-25: finished day not sealed"]
    open(c, "w").write(lines[0] + lines[1][:40])
    assert "chain.sha256 ends with a line cut short" in R.verify(data, now=t(26))["problems"]


def test_verify_reports_a_deleted_chain(tmp_path, job):
    data = _two_sealed_days(tmp_path, job)
    os.unlink(os.path.join(data, "chain.sha256"))
    res = R.verify(data, now=t(26))
    assert res["status"] == "BROKEN" and res["chainHead"] is None and "chain.sha256 is missing" in res["problems"]
    assert "2026-12-24: finished day not sealed" in res["problems"]


def test_verify_reports_a_missing_sha256_and_a_missing_day_file(tmp_path, job):
    data = _two_sealed_days(tmp_path, job)
    os.unlink(R.day_path(data, "2026-12-24") + ".sha256")
    os.unlink(R.day_path(data, "2026-12-25"))
    assert R.verify(data, now=t(26))["problems"] == ["2026-12-24: .sha256 missing", "2026-12-25: day file missing"]


def test_verify_reports_garbage_lines_without_raising(tmp_path, job):
    data = _two_sealed_days(tmp_path, job)
    with open(os.path.join(data, "chain.sha256"), "ab") as fh:
        fh.write(b"garbage\n\xff\xfe  not a line\n")
    os.chmod(R.day_path(data, "2026-12-24") + ".sha256", 0o644)
    with open(R.day_path(data, "2026-12-24") + ".sha256", "w") as fh:
        fh.write("nonsense")
    res = R.verify(data, now=t(26))
    assert res["problems"] == ["chain.sha256 line 3 is malformed", "chain.sha256 line 4 is malformed",
                               "2026-12-24: .sha256 is malformed"]
    assert res["chainHead"]["date"] == "2026-12-25"


def test_verify_reports_an_unsealed_past_day(tmp_path, job):
    data = str(tmp_path / "data")
    rec(tmp_path, job, t(24))
    assert R.verify(data, now=t(24))["status"] == "OK"                      # today may be open
    assert R.verify(data, now=t(25))["problems"] == ["2026-12-24: finished day not sealed"]


# ---------------------------------------------------------------- appends
def test_a_line_cut_short_is_closed_and_flagged_not_merged(tmp_path, job):
    data = str(tmp_path / "data")
    rec(tmp_path, job, t(24, 5))
    p = R.day_path(data, "2026-12-24")
    with open(p, "ab") as fh:
        fh.write(b'{"schema":"wt-sat-1-recorder-v2","lakeId":"Cae')
    res = rec(tmp_path, job, t(24, 6))
    assert res["status"] == "OK" and res["flaggedPartialLine"] is True
    raw = open(p, "rb").read().split(b"\n")
    assert raw[10] == b'{"schema":"wt-sat-1-recorder-v2","lakeId":"Cae'
    flag = json.loads(raw[11])
    assert flag["flag"] == "PARTIAL_LINE_BEFORE" and flag["partialBytes"] == len(raw[10])
    assert [json.loads(x)["readAtUtc"] for x in raw[12:22]] == ["2026-12-24T06:10:00Z"] * 10 and raw[22] == b""


def test_a_line_cut_short_on_the_last_run_of_a_day_is_flagged_before_sealing(tmp_path, job):
    data = str(tmp_path / "data")
    rec(tmp_path, job, t(24, 23))
    p = R.day_path(data, "2026-12-24")
    with open(p, "ab") as fh:
        fh.write(b'{"cut')
    rec(tmp_path, job, t(25, 0))
    raw = open(p, "rb").read()
    assert raw.endswith(b"\n") and json.loads(raw.splitlines()[-1])["flag"] == "PARTIAL_LINE_BEFORE"
    assert R.verify(data, now=t(25))["status"] == "OK"


def test_a_run_spanning_midnight_goes_to_the_day_it_started(tmp_path, job):
    data = str(tmp_path / "data")
    start = dt.datetime(2026, 12, 24, 23, 59, 50, tzinfo=UTC)

    def slow(cmd):                                                           # finishes after midnight
        return fake_run()(cmd)
    rec(tmp_path, job, start, run=slow)
    assert len(lines(data, "2026-12-24")) == 10 and not os.path.exists(R.day_path(data, "2026-12-25"))
    assert rec(tmp_path, job, t(25, 0))["sealed"] == ["2026-12-24"]
    assert len(lines(data, "2026-12-25")) == 10


def test_clock_going_backwards(tmp_path, job):
    data = str(tmp_path / "data")
    rec(tmp_path, job, t(24, 6))
    res = rec(tmp_path, job, t(24, 5))                                       # same day, earlier: recorded with a warning
    assert res["status"] == "OK" and res["warnings"] == ["clock went backwards: the previous line was read at 2026-12-24T06:10:00Z"]
    rec(tmp_path, job, t(26))                                                # seals 12-24
    calls = []
    res = rec(tmp_path, job, t(24, 7), run=fake_run(calls=calls))            # back onto a sealed day: nothing written
    assert res["status"] == "CLOCK_BEHIND" and res["recorded"] == 0 and calls == []
    assert R.verify(data, now=t(26))["status"] == "OK"


def test_timeout_path_is_recorded(tmp_path, job):
    def timed_out(cmd):
        return 124, "artifact_entry timed out after 240 s (process group killed)"
    res = rec(tmp_path, job, t(24), run=timed_out)
    assert res["status"] == "FAILED" and "timed out" in next(iter(res["errors"].values()))


def test_run_entry_kills_the_whole_process_group_on_timeout(tmp_path):
    pidfile = tmp_path / "child.pid"
    script = (f"import subprocess, sys, time; c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
              f"open({str(pidfile)!r}, 'w').write(str(c.pid)); time.sleep(60)")
    t0 = __import__("time").monotonic()
    code, tail = R.run_entry([sys.executable, "-c", script], timeout=2)
    assert code == 124 and "process group killed" in tail and __import__("time").monotonic() - t0 < 30
    child = int(pidfile.read_text())
    for _ in range(50):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        __import__("time").sleep(0.1)
    else:
        pytest.fail("the grandchild survived the timeout")


# ---------------------------------------------------------------- review LOWs: refused chain rebuild, interrupt, lock
def test_a_deleted_chain_is_refused_not_rebuilt(tmp_path, job):
    data = str(tmp_path / "data")
    for day in (24, 25, 26):
        rec(tmp_path, job, t(day))
    os.unlink(os.path.join(data, "chain.sha256"))
    with pytest.raises(R.Refused, match="chain.sha256 is missing: 2 sealed days"):
        rec(tmp_path, job, t(27))
    assert not os.path.exists(os.path.join(data, "chain.sha256"))
    code, out = _main(tmp_path, "data", job, "2099-01-01T00:00:00Z", fake_run())
    assert code == 1 and out["status"] == "REFUSED" and "chain.sha256 is missing" in out["reason"]


def test_a_cut_down_chain_is_refused(tmp_path, job):
    data = str(tmp_path / "data")
    for day in (24, 25, 26, 27):
        rec(tmp_path, job, t(day))
    c = os.path.join(data, "chain.sha256")
    first = open(c).read().splitlines(True)[0]
    open(c, "w").write(first)
    with pytest.raises(R.Refused, match="lacks sealed days: 2 sealed days"):
        rec(tmp_path, job, t(28))


def test_a_single_pending_seal_without_a_chain_is_finished(tmp_path, job):
    data = _crashed(tmp_path, job, "chmod done")                             # the very first seal, before any chain line
    assert not os.path.exists(os.path.join(data, "chain.sha256"))
    assert rec(tmp_path, job, t(25))["sealed"] == ["2026-12-24"]


def test_record_holds_an_exclusive_lock_and_verify_does_not(tmp_path, job):
    import fcntl
    data = tmp_path / "data"
    data.mkdir()
    fd = os.open(str(data / R.LOCK_FILE), os.O_RDWR | os.O_CREAT)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        calls = []
        res = rec(tmp_path, job, t(24), run=fake_run(calls=calls))
        assert res["status"] == "LOCKED" and calls == [] and not os.path.exists(data / "2026")
        assert R.verify(str(data), now=t(24))["status"] == "OK"
    finally:
        os.close(fd)
    assert rec(tmp_path, job, t(24))["status"] == "OK"


def _sleeper_job(tmp_path):
    """A stand-in job that records its pid and hangs (as a stuck Swift job would)."""
    fake = tmp_path / "WaterTempBrainJob"
    fake.write_text(f"#!{sys.executable}\nimport os, time\nopen({str(tmp_path / 'job.pid')!r}, 'w').write(str(os.getpid()))\n"
                    "time.sleep(120)\n")
    fake.chmod(0o755)
    return str(fake)


def _wait_gone(pid):
    import time
    for _ in range(100):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)
    return False


def _wait_file(path):
    import time
    for _ in range(200):
        if os.path.exists(path) and open(path).read():
            return int(open(path).read())
        time.sleep(0.1)
    pytest.fail(f"{path} never appeared")


def test_keyboard_interrupt_kills_the_job_group(tmp_path, monkeypatch):
    import threading
    job = _sleeper_job(tmp_path)
    real = R.subprocess.Popen.communicate

    def interrupted(self, *a, **k):
        if threading.current_thread() is threading.main_thread() and not getattr(self, "_hit", False):
            self._hit = True
            _wait_file(str(tmp_path / "job.pid"))
            raise KeyboardInterrupt
        return real(self, *a, **k)
    monkeypatch.setattr(R.subprocess.Popen, "communicate", interrupted)
    with pytest.raises(KeyboardInterrupt):
        R.record(str(tmp_path / "data"), UNTIL, job, str(tmp_path / "w"), now=t(24), engine="e")
    assert _wait_gone(int((tmp_path / "job.pid").read_text())), "the job survived the interrupt"


def test_sigterm_to_the_recorder_kills_the_job_group(tmp_path):
    import signal
    import subprocess
    job = _sleeper_job(tmp_path)
    p = subprocess.Popen([sys.executable, "-B", os.path.join(HERE, "record.py"), "record", "--data", str(tmp_path / "data"),
                          "--job", job, "--work", str(tmp_path / "w"), "--until", "2099-01-01T00:00:00Z"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    pid = _wait_file(str(tmp_path / "job.pid"))
    p.send_signal(signal.SIGTERM)
    p.communicate(timeout=30)
    assert p.returncode == 128 + signal.SIGTERM
    assert _wait_gone(pid), "the job survived SIGTERM to the recorder"


def test_no_killpg_after_a_normal_exit(monkeypatch):
    calls = []
    monkeypatch.setattr(R.os, "killpg", lambda *a: calls.append(a))
    code, _ = R.run_entry([sys.executable, "-c", "pass"], timeout=30)
    assert code == 0 and calls == []                                         # the reaped leader's group id may be reused


def test_sigterm_while_popen_starts_the_child_still_kills_it(tmp_path, monkeypatch):
    real = R.subprocess.Popen
    started = []

    class TermDuringStart(real):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            started.append(self.pid)
            R.on_term(15, None)                                              # SIGTERM arrives before Popen returns
    monkeypatch.setattr(R.subprocess, "Popen", TermDuringStart)
    with pytest.raises(SystemExit) as e:
        R.run_entry([sys.executable, "-c", "import time; time.sleep(60)"], timeout=60)
    assert e.value.code == 143 and _wait_gone(started[0])
    assert R._TERM["defer"] is False


def test_main_off_the_main_thread_installs_no_handler(tmp_path, job):
    import signal
    import threading
    before, out = signal.getsignal(signal.SIGTERM), {}

    def go():
        out["code"] = _main(tmp_path, "thr", job, "2099-01-01T00:00:00Z", fake_run())[0]
    th = threading.Thread(target=go)
    th.start()
    th.join(60)
    assert out["code"] == 0 and signal.getsignal(signal.SIGTERM) is before
