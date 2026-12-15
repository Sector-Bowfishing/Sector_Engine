"""wt-sat-1-recorder: offline (fake reads only)."""
import datetime as dt
import json
import os
import re
import stat
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import record as R  # noqa: E402

REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
UTC = dt.timezone.utc
UNTIL = R.parse_utc(R.DEFAULT_UNTIL)


def t(day, hour=5):
    return dt.datetime(2026, 12, day, hour, 10, tzinfo=UTC)


def state(lake, model=45.0):
    return {"lakeId": lake, "modelCurrentF": model, "currentTempF": 47.0, "lakeLocalDate": "2026-12-24",
            "lakeTimeZone": "America/Chicago", "kind": "measured"}


def fake_get(states=None, fail=()):
    calls = []

    def get(url, token):
        calls.append(url)
        key = url.split("/lakes/")[1].split("/")[0]
        lake = next(lk for lk in R.SCORED_LAKES if R.lake_key(lk) == key)
        if lake in fail:
            raise RuntimeError("boom")
        body = (states or {}).get(lake, state(lake))
        return (200, json.dumps(body).encode()) if body is not ... else (404, b"")
    get.calls = calls
    return get


def lines(data, day):
    return [json.loads(x) for x in open(R.day_path(data, day), encoding="utf-8")]


def test_lake_keys_match_the_brain_platform():
    sys.path.insert(0, os.path.join(REPO, "jobs", "brain_platform"))
    from sector_brain_platform.keys import lake_key
    for lake in R.SCORED_LAKES:
        assert R.lake_key(lake) == lake_key(lake)
    assert R.lake_key("Old Hickory Lake|TN") == "Old_Hickory_Lake_TN"
    assert len({R.lake_key(x) for x in R.SCORED_LAKES}) == 10


def test_scored_lakes_are_the_drafts_frozen_scored_lakes():
    text = open(os.path.join(REPO, "docs", "brains", "WATER_TEMP_SAT_1_PREREGISTRATION_DRAFT.md"), encoding="utf-8").read()
    rows = re.findall(r"^\| \d+ \| (.+?) \| (training|scored) \| ", text, re.M)
    if not rows:
        pytest.skip("the draft's Frozen values table is not on this branch yet")
    assert f"sha256: {R.LIST_SHA256}" in text
    assert tuple(lake.replace("\\|", "|") for lake, split in rows if split == "scored") == R.SCORED_LAKES


def test_records_one_line_per_lake_read_only_urls(tmp_path):
    get = fake_get()
    res = R.record(str(tmp_path), UNTIL, "tok", now=t(24), get=get)
    assert res["status"] == "OK" and res["recorded"] == 10 and res["withModelCurrentF"] == 10
    assert all(u.startswith(R.RTDB_URL + "/lakes/") and u.endswith("/states/waterTemp.json") for u in get.calls)
    got = lines(str(tmp_path), "2026-12-24")
    assert [x["lakeId"] for x in got] == list(R.SCORED_LAKES)
    first = got[0]
    assert first["readAtUtc"] == "2026-12-24T05:10:00Z" and first["modelCurrentF"] == 45.0
    assert first["lakeLocalDate"] == "2026-12-24" and first["state"]["currentTempF"] == 47.0 and first["error"] is None
    assert first["listSha256"] == R.LIST_SHA256 and len(first["stateSha256"]) == 64


def test_failures_are_recorded_as_lines(tmp_path):
    lake0, lake1, lake2 = R.SCORED_LAKES[:3]
    get = fake_get(states={lake1: ..., lake2: {"lakeId": lake2, "currentTempF": 40.0}}, fail={lake0})
    res = R.record(str(tmp_path), UNTIL, "tok", now=t(24), get=get)
    assert res["status"] == "PARTIAL" and res["withModelCurrentF"] == 7
    assert res["errors"] == {lake0: "RuntimeError: boom", lake1: "HTTP 404", lake2: "state has no numeric modelCurrentF"}
    assert len(lines(str(tmp_path), "2026-12-24")) == 10
    res = R.record(str(tmp_path), UNTIL, "tok", now=t(24, 6), get=fake_get(fail=set(R.SCORED_LAKES)))
    assert res["status"] == "FAILED"


def test_wrong_lake_id_in_state_is_flagged(tmp_path):
    lake = R.SCORED_LAKES[0]
    R.record(str(tmp_path), UNTIL, "tok", now=t(24), get=fake_get(states={lake: state("Other|XX")}))
    assert "names lakeId" in lines(str(tmp_path), "2026-12-24")[0]["error"]


def test_appends_and_seals_finished_days_write_once(tmp_path):
    data = str(tmp_path)
    R.record(data, UNTIL, "tok", now=t(24, 5), get=fake_get())
    R.record(data, UNTIL, "tok", now=t(24, 6), get=fake_get())
    assert len(lines(data, "2026-12-24")) == 20                                  # appended, not rewritten
    res = R.record(data, UNTIL, "tok", now=t(25, 0), get=fake_get())
    assert res["sealed"] == ["2026-12-24"]
    p = R.day_path(data, "2026-12-24")
    assert open(p + ".sha256").read() == f"{R.sha256_file(p)}  2026-12-24.jsonl\n"
    assert not os.stat(p).st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
    assert R.record(data, UNTIL, "tok", now=t(25, 1), get=fake_get())["sealed"] == []
    R.record(data, UNTIL, "tok", now=t(27, 0), get=fake_get())                  # 12-26 had no run: nothing to seal
    chain = R.chain_lines(data)
    assert [c[0] for c in chain] == ["2026-12-24", "2026-12-25"]
    assert chain[1][2] == R.chain_next(R.chain_next("", "2026-12-24", chain[0][1]), "2026-12-25", chain[1][1])
    assert R.verify(data) == {"status": "OK", "sealedDays": 2, "unsealedDays": ["2026-12-27"], "problems": []}


def test_refuses_to_append_to_a_sealed_day(tmp_path):
    data = str(tmp_path)
    R.record(data, UNTIL, "tok", now=t(24), get=fake_get())
    R.record(data, UNTIL, "tok", now=t(25), get=fake_get())
    with pytest.raises(RuntimeError, match="already sealed"):
        R.record(data, UNTIL, "tok", now=t(24, 7), get=fake_get())          # a clock that went back


def test_verify_finds_tampering(tmp_path):
    data = str(tmp_path)
    R.record(data, UNTIL, "tok", now=t(24), get=fake_get())
    R.record(data, UNTIL, "tok", now=t(25), get=fake_get())
    p = R.day_path(data, "2026-12-24")
    os.chmod(p, 0o644)
    with open(p, "a") as fh:
        fh.write("{}\n")
    res = R.verify(data)
    assert res["status"] == "BROKEN" and res["problems"] == ["2026-12-24: day file does not match the chain"]


def test_window_end_and_missing_token(tmp_path):
    data = str(tmp_path)
    R.record(data, UNTIL, "tok", now=t(24), get=fake_get())
    get = fake_get()
    end = R.parse_utc("2026-12-25T00:00:00Z")
    res = R.record(data, end, "tok", now=t(25), get=get)
    assert res == {"status": "WINDOW_ENDED", "until": "2026-12-25T00:00:00Z", "sealed": ["2026-12-24"], "recorded": 0}
    assert get.calls == []
    res = R.record(str(tmp_path / "b"), UNTIL, None, now=t(24), get=get)
    assert res["status"] == "NO_TOKEN" and get.calls == []


def test_main_exit_codes(tmp_path, monkeypatch):
    monkeypatch.delenv("BRAIN_ACCESS_TOKEN", raising=False)
    assert R.main(["record", "--data", str(tmp_path), "--until", "2026-01-01T00:00:00Z"]) == 0
    assert R.main(["record", "--data", str(tmp_path / "x"), "--until", "2099-01-01T00:00:00Z"]) == 1
    assert R.main(["verify", "--data", str(tmp_path)]) == 0
