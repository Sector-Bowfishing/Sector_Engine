"""FISH-PRESENCE-LIST-2 order and scorer. Every survey and reading here is made up."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import fish_presence as fp  # noqa: E402
import fish_presence_survey as fs  # noqa: E402

ORDER = fs.order(fs.directory())


def survey(lake, **k):
    return {"lakeId": lake, "source": "https://a.example/x", "title": "Survey", "agency": "Agency", "year": 2020, "fileSha256": "0"} | k


SURVEYS = [survey(x["lakeId"]) for g, q in fs.QUOTA.items() for x in ORDER[g][:q]]
IDS = [r["lakeId"] for r in SURVEYS]


def read(named, ids=IDS):
    return [{"lakeId": i, "species": s, "reading": "NAMED", "quote": "q", "where": "p1"} if (i, s) in named else
            {"lakeId": i, "species": s, "reading": "NOT_NAMED"} for i in ids for s in fp.SPECIES]


CARP = [(i, "common_carp") for i in IDS]


def test_order_is_fixed_and_leaves_out_lakes_already_used():
    assert ORDER == fs.order(fs.directory())
    ids = [x["lakeId"] for v in ORDER.values() for x in v]
    used = {x["lakeId"] for x in fp.draw(fs.directory())} | fp.PILOTS
    assert len(ids) == len(set(ids)) and not set(ids) & used
    assert all(fs.QUOTA[g] <= len(v) <= fs.MAX_LOOKED_AT for g, v in ORDER.items())


def test_verdicts():
    n = len(CARP)
    assert fs.score(SURVEYS, read(CARP), read(CARP), ORDER)["verdict"] == "PASS"
    cut = int(n * 0.9) - 1
    r = fs.score(SURVEYS, read(CARP), read(CARP[:cut]), ORDER)
    assert r["verdict"] == "FAIL" and (r["confirmed"], r["claims"]) == (cut, n)
    assert fs.score(SURVEYS, read(CARP[:29]), read(CARP[:29]), ORDER)["verdict"] == "INSUFFICIENT"
    assert fs.score(SURVEYS, read([]), read(CARP), ORDER)["namedOnlyByB"] == n


def test_a_skipped_lake_needs_a_reason_and_the_next_one_is_taken():
    g = ORDER["SOUTHEAST"]
    q = fs.QUOTA["SOUTHEAST"]
    rest = [r for r in SURVEYS if r["lakeId"] not in {x["lakeId"] for x in g}]
    good = [{"lakeId": g[0]["lakeId"], "skip": "NO_SURVEY_FOUND"}] + [survey(x["lakeId"]) for x in g[1:q + 1]] + rest
    assert len(fs.taken(good, ORDER)) == len(SURVEYS)
    for bad in (good[1:], [dict(good[0], skip="HARD")] + good[1:], good + [survey(g[q + 1]["lakeId"])], good + [good[0]],
                good + [survey("Nowhere|XX")], [survey(good[0]["lakeId"], year=1999)] + good[1:], good[:3] + good[4:]):
        with pytest.raises(SystemExit):
            fs.taken(bad, ORDER)


def test_a_region_may_run_out_of_lakes():
    g = ORDER["TEXAS"]
    rest = [r for r in SURVEYS if r["lakeId"] not in {x["lakeId"] for x in g}]
    assert len(fs.taken(rest + [{"lakeId": x["lakeId"], "skip": "SITE_REFUSED"} for x in g], ORDER)) == len(rest)


def test_incomplete_readings_are_refused():
    full = read(CARP)
    for bad in (full[1:], full + full[:1], [dict(full[0], reading="MAYBE")] + full[1:], [{**r, "quote": ""} for r in full]):
        with pytest.raises(SystemExit):
            fs.score(SURVEYS, bad, full, ORDER)


def test_result_names_no_lake():
    text = json.dumps(fs.score(SURVEYS, read(CARP), read(CARP), ORDER))
    assert not any(i in text for i in IDS)


def test_list_3_goes_on_where_list_2_stopped_and_has_its_own_quota():
    o = fs.order_3(fs.directory())
    assert all(ORDER[g][fs.LOOKED_AT_2[g]:] == v and len(v) >= fs.QUOTA_3[g] for g, v in o.items())
    sv = [survey(x["lakeId"]) for g, q in fs.QUOTA_3.items() for x in o[g][:q]]
    ids = [r["lakeId"] for r in sv]
    one = [(ids[0], "bowfin")]
    assert fs.score(sv, read(one, ids), read(one, ids), o, 3)["verdict"] == "PASS"
    assert fs.score(sv, read(one, ids), read([], ids), o, 3)["verdict"] == "FAIL"
    assert fs.score(sv, read([], ids), read([], ids), o, 3)["verdict"] == "INSUFFICIENT"
    with pytest.raises(SystemExit):
        fs.score(sv, read(one, ids), read(one, ids), o)


def test_a_long_quote_and_another_lists_skip_reason_are_refused():
    full = read(CARP)
    with pytest.raises(SystemExit):
        fs.score(SURVEYS, [{**r, "quote": "w " * 15} for r in full], full, ORDER)
    row = {"lakeId": fs.order_3(fs.directory())["TEXAS"][0]["lakeId"], "skip": "NOT_ALL_SPECIES"}
    with pytest.raises(SystemExit, match="unknown reason"):
        fs.taken([row], {"TEXAS": [row]})
    assert fs.taken([row], {"TEXAS": [row]}, fs.QUOTA_3) == {}


def test_command_line_scores_list_3_and_refuses_changed_or_shared_files(tmp_path):
    (tmp_path / "s.txt").write_text("survey")
    sv = [survey(x["lakeId"], file="s.txt", fileSha256=fp.sha(str(tmp_path / "s.txt"))) for g, q in fs.QUOTA_3.items() for x in fs.order_3(fs.directory())[g][:q]]
    ids = [r["lakeId"] for r in sv]
    a, b = read([(ids[0], "bowfin")], ids), read([(ids[0], "bowfin")], ids)[::-1]
    for n, d in (("s.json", sv), ("a.json", a), ("b.json", b)):
        (tmp_path / n).write_text(json.dumps(d))

    def run(second="b.json", bad=None):
        args = ["--list", "3", "score", "--out", str(tmp_path / "out.json")]
        for flag, short, n in (("--surveys", "--surveys-sha", "s.json"), ("--reader-a", "--a-sha", "a.json"), ("--reader-b", "--b-sha", second)):
            args += [flag, str(tmp_path / n), short, "0" if n == bad else fp.sha(str(tmp_path / n))]
        return fs.main(args)

    assert run() == 0 and json.loads((tmp_path / "out.json").read_text())["verdict"] == "PASS"
    for k in ({"second": "a.json"}, {"bad": "b.json"}):
        with pytest.raises(SystemExit):
            run(**k)
    (tmp_path / "s.txt").write_text("changed")
    with pytest.raises(SystemExit, match="survey file"):
        run()
