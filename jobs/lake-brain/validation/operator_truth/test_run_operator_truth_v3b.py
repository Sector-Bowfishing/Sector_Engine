"""Offline tests of the v3b runner: registration checks, references, window, fetch store, replay through v2's functions, ledger steps."""
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
import urllib.parse
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_operator_truth_v3b as R  # noqa: E402

UTC = dt.timezone.utc
NIGHTS = [dt.date(2027, 1, 5) + dt.timedelta(days=i) for i in range(21)]
TSID = "Test-Lake.Elev.Inst.1Hour.0.OBS"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network")
    monkeypatch.setattr(R.LGC.Fetcher, "_urllib", boom)
    monkeypatch.setattr(R.PRL, "_gh_api", boom)


def record(lid="Test Lake|KS", provider="cwms", tz="America/Chicago", offset=None, history=()):
    station, series = ("LRX", TSID) if provider != "usgs" else ("05000000", "62615")
    live = {"provider": provider, "station": station, "series": series, "cadenceMin": 60, "lagMin": 120}
    if offset:
        live["datumOffsetFt"] = offset
    return {"lakeId": lid, "timeZone": tz, "live": [live], "history": list(history)}


def truth(provider="usgs", tier="INDEPENDENT_AGENCY", **kw):
    c = {"provider": provider, "station": "09999999", "series": "62615", "datum": "NAVD88", "tier": tier, "ivAvailable": True}
    if provider == "cwms":
        c.update(station="LRY", series="Other.Elev.Inst.1Hour.0.OBS", ivAvailable=None)
    return dict(c, **kw)


def row(rec, status="VERDICT", t=None, report=()):
    v = rec["live"][0]
    return {"lakeId": rec["lakeId"], "status": status, "primaryProvider": v["provider"], "discoveryGaps": [], "truth": t, "reportOnly": list(report),
            "value": {"provider": v["provider"], "station": v["station"], "series": v["series"], "datum": "NAVD88", "offsetFt": v.get("datumOffsetFt") or 0.0,
                      "cwmsOffice": None if v["provider"] == "usgs" else v["station"].split(":")[0],
                      "reading": {"cadenceMin": 60, "lagMin": 120, "timeZone": rec["timeZone"]}}}


def frozen(*rows, **kw):
    return dict({"protocol": R.PROTOCOL, "lakes": list(rows), "goNoGo": "INCONCLUSIVE_IN_ADVANCE", "openCases": [], "inputs": {}}, **kw)


class Net:
    """Serves hourly CWMS readings, 15-minute USGS iv and daily dv. `usgs(site, t)` and `cwms(tsid, t)` give the level."""

    def __init__(self, cwms=lambda n, t: 100.0, usgs=lambda s, t: 100.1, fail=None, robots="User-agent: *\nAllow: /\n"):
        self.cwms, self.usgs, self.fail, self.robots, self.urls = cwms, usgs, fail or {}, robots, []

    def __call__(self, url, headers):
        u = urllib.parse.urlsplit(url)
        q = dict(urllib.parse.parse_qsl(u.query))
        if u.path == "/robots.txt":
            return 200, self.robots.encode()
        self.urls.append(url)
        for part, status in self.fail.items():
            if part in url:
                s = (status.pop(0) if status else None) if isinstance(status, list) else status
                if s:
                    return s, b"error page"
        if u.hostname.startswith("cwms"):
            a, b = (dt.datetime.fromisoformat(q[k].replace("Z", "+00:00")) for k in ("begin", "end"))
            mid = a + (b - a) / 2
            lo, hi, nxt = (a, mid, "p2") if "page" not in q else (mid, b, None)
            out, t = [], lo
            while t < hi:
                out.append([int(t.timestamp() * 1000), self.cwms(q["name"], t), 0])
                t += dt.timedelta(hours=1)
            return 200, json.dumps({"units": "ft", "values": out, "next-page": nxt}).encode()
        day = q["startDT"][:10]
        t, vals = dt.datetime.fromisoformat(day + "T00:00:00+00:00"), []
        step = dt.timedelta(days=1) if "/dv/" in url else dt.timedelta(hours=1)
        for _ in range(29 * (1 if "/dv/" in url else 24)):
            vals.append({"value": str(self.usgs(q["sites"], t)), "dateTime": t.isoformat()})
            t += step
        return 200, json.dumps({"value": {"timeSeries": [{"variable": {"options": {"option": [{"optionCode": "00003"}]}}, "values": [{"value": vals}]}]}}).encode()


def reg_of(todo, fz):
    w = R.window(NIGHTS, todo)
    return {"nights": NIGHTS, "frozen": fz, "sha256": "a" * 64, "pins": {}, "entries": todo, "window": w, "mergedAt": w["firstM"] - dt.timedelta(hours=80)}


def fetcher(reg, net, now):
    return R.LGC.Fetcher(R.fetch_rules(reg["window"], R.request_budget(reg["entries"])), transport=net, sleep=lambda s: None, clock=lambda: 0.0, now=now)


def result(tmp_path, rows, recs, net):
    fz = frozen(*rows)
    todo = R.entries(fz)
    reg = reg_of(todo, fz)
    now = lambda: reg["window"]["fetchFrom"] + dt.timedelta(hours=1)  # noqa: E731
    live = R.Store(str(tmp_path / "s"), fetcher(reg, net, now), reg["window"]["fetchUntil"], now)
    man = R.run_fetch(todo, NIGHTS, live)
    R.FZ.write_once(str(tmp_path / "s" / "MANIFEST.json"), R.FZ.dumps(man))
    return R.evaluate_all(todo, NIGHTS, R.Store(str(tmp_path / "s")).get, fz), man


# ------------------------------------------------------------------------------------------------------------- registration
def registered(tmp_path, night="2027-01-05", pins=None, evidence=None, drop=None):
    files = {}
    for name in R.PINNED:
        p = tmp_path / name
        p.write_text("{}" if name != "frozen_v3b.json" else "")
        files[name] = str(p)
    sha = {n: R.LGC.sha256_file(p) for n, p in files.items()}
    inputs = {k: sha[os.path.basename(p)] for k, p in R.EVIDENCE.items()}
    Path(files["frozen_v3b.json"]).write_text(json.dumps(frozen(inputs=dict(inputs, **(evidence or {})))))
    sha["frozen_v3b.json"] = R.LGC.sha256_file(files["frozen_v3b.json"])
    sha.update(pins or {})
    sha.pop(drop, None)
    text = f"# x\n<!-- window:begin -->\nfirst night: {night}\n<!-- window:end -->\n<!-- pins:begin -->\n" + \
        "".join(f"`{n}` {h}\n" for n, h in sha.items()) + "<!-- pins:end -->\n"
    (tmp_path / "P.md").write_text(text)
    (tmp_path / "P.sha256").write_text(hashlib.sha256(text.encode()).hexdigest() + "\n")
    return str(tmp_path / "P.md"), str(tmp_path / "P.sha256"), files


def test_nothing_runs_before_the_registration_exists(capsys):
    if os.path.exists(R.PREREG):
        pytest.skip("v3b is registered")
    for cmd in ("verify", "anchor-text", "fetch", "evaluate", "confirm-result"):
        assert R.main([cmd]) == 2
    assert "not registered" in capsys.readouterr().out


def test_a_complete_registration_is_accepted_and_gives_21_nights(tmp_path):
    reg = R.read_registration(*registered(tmp_path))
    assert (reg["nights"][0], reg["nights"][-1], len(reg["nights"])) == (dt.date(2027, 1, 5), dt.date(2027, 1, 25), 21)


@pytest.mark.parametrize("kw,why", [
    ({"night": "soon"}, "window"), ({"night": "2027-02-30"}, "not a date"), ({"pins": {"freeze_v3b.py": "0" * 64}}, "freeze_v3b.py is missing or differs"),
    ({"drop": "lake_gauge_census.py"}, "must pin exactly"), ({"pins": {"other.py": "0" * 64}}, "must pin exactly"),
    ({"evidence": {"log": "0" * 64}}, "evidence_log_v3b.jsonl")])
def test_a_wrong_registration_refuses(tmp_path, kw, why):
    with pytest.raises(R.Refusal, match=why):
        R.read_registration(*registered(tmp_path, **kw))


def test_an_edited_registration_refuses(tmp_path):
    md, lock, files = registered(tmp_path)
    with open(md, "a") as f:
        f.write("more\n")
    with pytest.raises(R.Refusal, match="lock"):
        R.read_registration(md, lock, files)


def test_every_module_the_verdict_depends_on_is_pinned():
    assert {"run_operator_truth_v3b.py", "run_operator_truth_v2.py", "build_sample_v2.py", "freeze_v3b.py", "v3b_reachability.py", "lake_gauge_census.py",
            "lake_gauge_census_by_state.py", "protocol_run_ledger.py", "frozen_v3b.json", "origin_evidence_v3b.json", "relays_v3b.json",
            "evidence_log_v3b.jsonl", "ORIGIN_EVIDENCE_PROCEDURE_v3b.md", "LGC-2026-12-18.1.rules.json"} == set(R.PINNED)


def test_the_thresholds_are_v2s():
    v2 = R.load_v2(NIGHTS)
    assert (v2.AGREE_FT, v2.LAKE_MIN_N, v2.LAKE_MIN_SHARE, v2.LAKE_MAX_MEDAE) == (0.50, 14, 0.90, 0.25)
    assert (v2.V1_MIN_SCORED, v2.V1_MIN_STRATA, v2.V1_STRATUM_N, v2.V2_MIN_PASS, v2.V3_MIN_NIGHT_SHARE, v2.V4_MIN_STRATUM_PASS) == (45, 3, 5, 0.90, 0.95, 0.75)
    import run_operator_truth_v2 as shared
    assert shared.NIGHTS[0] == dt.date(2026, 11, 3) and v2.NIGHTS == NIGHTS                 # the shared module is untouched


def test_a_late_merge_refuses(monkeypatch):
    fz = frozen(row(record(), t=truth()))
    monkeypatch.setattr(R, "read_registration", lambda: {"nights": NIGHTS, "frozen": fz, "sha256": "a", "pins": {}})
    first = dt.datetime(2027, 1, 5, 6, tzinfo=UTC)
    assert R.prepare(lambda: first - dt.timedelta(hours=72))["window"]["firstM"] == first
    with pytest.raises(R.Refusal, match="VOID"):
        R.prepare(lambda: first - dt.timedelta(hours=71, minutes=59))


def test_the_merge_time_is_when_main_last_took_the_file(tmp_path, monkeypatch):
    def git(*a, cwd=None, when=None):
        env = dict(os.environ, GIT_AUTHOR_NAME="a", GIT_AUTHOR_EMAIL="a@x", GIT_COMMITTER_NAME="a", GIT_COMMITTER_EMAIL="a@x")
        if when:
            env.update(GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
        subprocess.run(["git", "-c", "commit.gpgsign=false", *a], cwd=cwd, check=True, capture_output=True, env=env)
    up, repo = tmp_path / "up", tmp_path / "repo"
    up.mkdir()
    git("init", "-q", "-b", "main", cwd=up)
    (up / "x").write_text("x")
    git("add", ".", cwd=up), git("commit", "-qm", "0", cwd=up, when="2027-01-01T00:00:00Z")
    git("checkout", "-qb", "work", cwd=up)
    (up / "P.md").write_text("p"), (up / "P.sha256").write_text("s")
    git("add", ".", cwd=up), git("commit", "-qm", "1", cwd=up, when="2027-01-02T00:00:00Z")
    git("checkout", "-q", "main", cwd=up), git("merge", "-q", "--no-ff", "-m", "m", "work", cwd=up, when="2027-01-03T00:00:00Z")
    git("clone", "-q", str(up), str(repo), cwd=tmp_path)
    for k, v in (("REPO", repo), ("PREREG", repo / "P.md"), ("LOCK", repo / "P.sha256")):
        monkeypatch.setattr(R, k, str(v))
    assert R.merged_at() == dt.datetime(2027, 1, 3, tzinfo=UTC)                             # the merge, not the branch commit
    (repo / "P.md").write_text("changed")
    with pytest.raises(R.Refusal, match="not what main holds"):
        R.merged_at()


# ------------------------------------------------------------------------------------------------------------- references and window
def test_truth_references_and_cadence():
    assert R.truth_ref(truth())["kind"] == "usgs" and R.truth_ref(truth())["cadence"] == "SUB_DAILY"
    d = R.truth_ref(truth(ivAvailable=False))
    assert (d["kind"], d["cadence"], d["site"], d["param"], d["stat"]) == ("usgsDaily", "DAILY", "09999999", "62615", "dv")
    assert R.truth_ref(truth("cwms"))["key"] == ["LRY", "Other.Elev.Inst.1Hour.0.OBS"]
    assert R.truth_ref(truth("cwms", series="Other.Elev.Ave.~1Day.1Day.OBS"))["cadence"] == "DAILY"
    assert R.truth_ref(truth("cwms", series="Other.Elev.Inst.0.0.OBS"))["cadence"] == "SUB_DAILY"
    for bad in (truth(ivAvailable=None), truth(provider="rise")):
        with pytest.raises(R.Refusal):
            R.truth_ref(bad)


def test_the_value_series_is_read_as_frozen():
    v = row(record(provider="a2w", offset=-0.18))["value"]
    got = R.value_ref("A", v)
    assert (got["kind"], got["key"], got["offsetFt"], got["lagMin"], got["cadenceMin"]) == ("a2w", ["LRX", TSID], -0.18, 120, 60)
    for change in ({"reading": None}, {"cwmsOffice": None}, {"reading": {"cadenceMin": 60, "timeZone": "America/Chicago"}}):
        with pytest.raises(R.Refusal, match="A: the frozen value series has no"):
            R.value_ref("A", dict(v, **change))


def test_every_evaluable_lake_of_the_real_frame_can_be_read():
    """The bindings as the Brain resolves them: a hand-written row (Lake Hartwell|SC) overrides its generated one."""
    generated, seen = R.BS.load_generated(), 0
    for t in R.FZ.load_frame()["lakes"]:
        if not t["reviewed"] or not t["bound"] or R.FZ.not_evaluable(t):
            assert t["reading"] is None
            continue
        v, seen = R.V3B.primary(t), seen + 1
        office = R.FZ.office_of(t, v) if v["provider"] != "usgs" else None
        got = R.value_ref(t["lakeId"], {**v, "offsetFt": v.get("offsetFt") or 0.0, "cwmsOffice": office, "reading": t["reading"]})
        if t["lakeId"] == "Lake Hartwell|SC":
            assert got["key"] == ["SAS", "Hartwell.Elev-Pool.Inst.1Hour.0.Raw-SHEF_SAS"] and t["reading"] == \
                {"cadenceMin": 60, "lagMin": 120, "timeZone": "America/New_York"}
            continue
        want = R.BS.assign(generated[t["lakeId"]], {})                                       # v2's own reconstruction
        p = want["primary"]
        assert [got[k] for k in ("kind", "key", "offsetFt", "lagMin", "cadenceMin")] == [p[k] for k in ("kind", "key", "offsetFt", "lagMin", "cadenceMin")]
        assert t["reading"]["timeZone"] == want["timeZone"]
    assert seen == 185


def test_only_the_chosen_truth_is_in_the_verdict_set():
    recs = [record("A|KS"), record("B|KS"), record("C|KS")]
    fz = frozen(row(recs[0], t=truth(tier="INDEPENDENT_SITE"), report=[truth("cwms", reasons=["DATUM_UNNAMED"])]),
                row(recs[1], "REPORT_ONLY", report=[truth(reasons=["VALUE_OFFSET"])]), {"lakeId": "C|KS", "status": "NO_TRUTH"})
    got = [(e["lakeId"], e["set"], e["independentTruth"]) for e in R.entries(fz)]
    assert got == [("A|KS", "verdict", False), ("A|KS", "reportOnly", False), ("B|KS", "reportOnly", False)]
    fz["lakes"][0]["truth"] = None
    with pytest.raises(R.Refusal, match="disagree"):
        R.entries(fz)


def test_the_window_spans_every_time_zone():
    recs = [record("A|ME", tz="America/New_York"), record("B|WA", tz="America/Los_Angeles")]
    w = R.window(NIGHTS, R.entries(frozen(*(row(r, t=truth()) for r in recs))))
    assert w["firstM"] == dt.datetime(2027, 1, 5, 5, tzinfo=UTC) and w["lastM"] == dt.datetime(2027, 1, 25, 8, tzinfo=UTC)
    assert w["fetchFrom"] == dt.datetime(2027, 1, 26, 8, tzinfo=UTC) and w["fetchUntil"] == dt.datetime(2027, 1, 31, 8, tzinfo=UTC)


# ------------------------------------------------------------------------------------------------------------- fetch and replay
def test_the_replay_gives_what_v2_gives_on_the_same_answers(tmp_path):
    recs, net = [record("A|KS"), record("B|KS")], Net(cwms=lambda n, t: 100.0 if n == TSID else 100.9)
    rows = [row(recs[0], t=truth(), report=[truth("cwms", reasons=["DATUM_UNNAMED"])]), row(recs[1], t=truth(ivAvailable=False))]
    got, man = result(tmp_path, rows, recs, net)
    todo = R.entries(frozen(*rows))
    direct = [R.load_v2(NIGHTS).evaluate_lake(e, lambda url, accept="": net(url, {})) for e in todo]
    for x, y in zip(got["lakes"] + got["reportOnly"], [direct[0], direct[2], direct[1]], strict=True):
        assert x["nights"] == y["nights"] and x["n"] == 21 and (x["result"], x["medAE"]) == (y["result"], y["medAE"])
    assert [x["result"] for x in got["lakes"]] == ["PASS", "PASS"] and got["reportOnly"][0]["result"] == "FAIL"
    assert got["summary"]["lakes"] == 2 and got["verdict"]["verdict"] == "INCONCLUSIVE"     # the report-only FAIL is not counted
    assert len(man["requests"]) == len({r["url"] for r in man["requests"]}) == 2 + 2 + 1 + 1    # both lakes share one value series; CWMS has two pages
    assert all(set(r) == {"key", "url", "accept", "status", "sha256", "refused", "json", "at"} for r in man["requests"])


def test_a_failed_series_leaves_its_lake_insufficient_and_never_passing(tmp_path):
    got, man = result(tmp_path, [row(record(), t=truth())], [record()], Net(fail={"sites=09999999": 500}))
    x = got["lakes"][0]
    assert (x["result"], x["insufficientReason"]) == ("INSUFFICIENT", "fetch error") and "HTTP 500" in x["errors"][0]
    assert [r["status"] for r in man["requests"] if "usgs" in r["url"]] == [500]


def test_a_cwms_timeout_answer_is_asked_again(tmp_path):
    got, _ = result(tmp_path, [row(record(), t=truth())], [record()], Net(fail={"cwms-data": [408, 408]}))
    assert got["lakes"][0]["result"] == "PASS"


def test_a_robots_refusal_is_recorded_and_the_rest_goes_on(tmp_path):
    got, man = result(tmp_path, [row(record(), t=truth())], [record()], Net(robots="User-agent: *\nDisallow: /nwis/iv/\n"))
    assert got["lakes"][0]["result"] == "INSUFFICIENT"
    assert [r["refused"] for r in man["requests"] if "usgs" in r["url"]][0].startswith("ROBOTS_DISALLOWED")


def test_a_closed_window_or_an_empty_budget_stops_the_attempt(tmp_path):
    rec = record()
    fz = frozen(row(rec, t=truth()))
    todo = R.entries(fz)
    reg = reg_of(todo, fz)
    late = lambda: reg["window"]["fetchUntil"] + dt.timedelta(seconds=1)  # noqa: E731
    with pytest.raises(R.Refusal, match="closed"):
        R.run_fetch(todo, NIGHTS, R.Store(str(tmp_path / "a"), fetcher(reg, Net(), late), reg["window"]["fetchUntil"], late))
    ok = lambda: reg["window"]["fetchFrom"]  # noqa: E731
    f = fetcher(reg, Net(), ok)
    f.budget = 2
    with pytest.raises(R.Refusal, match="budget"):
        R.run_fetch(todo, NIGHTS, R.Store(str(tmp_path / "b"), f, reg["window"]["fetchUntil"], ok))
    early = lambda: reg["window"]["fetchFrom"] - dt.timedelta(seconds=1)  # noqa: E731
    with pytest.raises(R.Refusal, match="no request may be sent before"):
        R.run_fetch(todo, NIGHTS, R.Store(str(tmp_path / "c"), fetcher(reg, Net(), early), reg["window"]["fetchUntil"], early))


def test_a_missing_or_altered_stored_answer_refuses(tmp_path):
    rec = record()
    result(tmp_path, [row(rec, t=truth())], [rec], Net())
    store = R.Store(str(tmp_path / "s"))
    with pytest.raises(R.Refusal, match="no stored answer"):
        store.get("https://waterservices.usgs.gov/nwis/iv/?sites=1")
    key = next(iter(store.rows))
    for bad, why in ((R.gzip.compress(b"{}"), "does not hash"), (b"damaged", "cannot be read")):
        Path(store.path(key)).write_bytes(bad)
        assert store.get(store.rows[key]["url"], store.rows[key]["accept"])[0] == 200        # an open store no longer depends on the disk
        with pytest.raises(R.Refusal, match=why):
            R.Store(str(tmp_path / "s"))


def test_a_verdict_needs_the_agency_set_to_hold_alone(monkeypatch):
    """Through evaluate_all: 45 passing lakes in three strata pass only when all 45 truths are another agency's."""
    class Fake:
        def __getattr__(self, name):
            return getattr(real, name)

        def evaluate_lake(self, e, get):
            return {"lakeId": e["lakeId"], "stratum": e["primaryProvider"], "truthClass": "x", "truthCadence": "y", "truthSeries": "z", "fetchedAt": "t",
                    "independent": e["independentTruth"], "result": "PASS" if e["set"] == "verdict" else "FAIL", "n": 21, "within": 21}
    real = R.load_v2(NIGHTS)
    monkeypatch.setattr(R, "load_v2", lambda nights: Fake())
    providers = ("cwms", "usgs", "a2w")

    def verdict(site):
        rows = [row(record(f"L{i:02d}|KS", providers[i % 3]), t=truth(tier="INDEPENDENT_SITE" if i < site else "INDEPENDENT_AGENCY"),
                    report=[truth(reasons=["DATUM_UNNAMED"])]) for i in range(45)]
        return R.evaluate_all(R.entries(frozen(*rows)), NIGHTS, None, frozen(*rows))["verdict"]["verdict"]
    assert verdict(0) == "PASS" and verdict(1) == "INCONCLUSIVE"


def test_45_lakes_in_three_strata_can_pass_and_the_agency_set_alone_can_stop_it():
    rows = []
    for i in range(45):
        rows.append({"lakeId": str(i), "stratum": ("cwms", "usgs", "a2w")[i % 3], "truthClass": "x", "truthCadence": "y", "result": "PASS", "n": 21, "within": 21})
    v2 = R.load_v2(NIGHTS)
    s = v2.summarize(rows)
    assert v2.verdict(s, s)["verdict"] == "PASS" and v2.verdict(s, v2.summarize(rows[:44]))["verdict"] == "INCONCLUSIVE"


# ------------------------------------------------------------------------------------------------------------- ledger steps
class Issue:
    """#51 as a list: `post` is the operator."""

    def __init__(self):
        self.comments = []

    def post(self, text):
        at = dt.datetime.now(UTC).isoformat()
        self.comments.append({"id": len(self.comments) + 1, "body": text, "created_at": at, "updated_at": at, "html_url": "x"})

    def gh(self, _path):
        return json.dumps(self.comments)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    for k in ("PREREG", "FROZEN"):
        (tmp_path / k).write_text(k)
        monkeypatch.setattr(R, k, str(tmp_path / k))
    monkeypatch.delenv("SECTOR_RESEARCH_ROOT", raising=False)
    root, issue, rec = tmp_path / "root", Issue(), record()
    root.mkdir()
    fz = frozen(row(rec, t=truth()))
    reg = reg_of(R.entries(fz), fz)
    ledger = R.PRL.Ledger(str(root), R.PROTOCOL, "a" * 64, result_steps=R.RESULT_STEPS, gh=issue.gh)
    issue.post(ledger.post_anchor_text())
    now = lambda: reg["window"]["fetchFrom"] + dt.timedelta(hours=1)  # noqa: E731

    def operator(_seconds):
        for f in sorted((root / "validation" / "operator-truth-v3b" / "to-post").glob("*.md")):
            if f.read_text() not in [c["body"] for c in issue.comments]:
                issue.post(f.read_text())
    return {"root": root, "reg": reg, "ledger": ledger, "now": now, "operator": operator}


def fetch(s, net=None, now=None):
    now = now or s["now"]
    return R.fetch_step(s["ledger"], s["reg"], fetcher(s["reg"], net or Net(), now), now)


def test_the_whole_run_counts_once(setup, capsys):
    s = setup
    assert fetch(s) == 0 and R.evaluate_step(s["ledger"], s["reg"], s["operator"]) == 0
    done = s["ledger"].first(R.EVALUATE, R.KEY)
    assert done["counted"] is True and done["result"]["verdict"] == "INCONCLUSIVE" and done["result"]["proposedStatusChange"] is None
    out = s["root"] / "validation" / "operator-truth-v3b" / "result" / "attempt-1"
    doc = json.loads((out / "operator_truth_v3b_result.json").read_text())
    assert doc["lakes"][0]["result"] == "PASS" and doc["proposedStatusChange"] is None and "Test Lake|KS" in (out / "operator_truth_v3b_lakes.csv").read_text()
    assert any(e["status"] == R.PRL.RESULT_CONFIRMED for e in s["ledger"].entries())
    for again in (lambda: fetch(s), lambda: R.evaluate_step(s["ledger"], s["reg"], s["operator"])):
        with pytest.raises(R.PRL.LedgerRefusal, match="already"):
            again()


def test_the_fetch_prints_no_level_and_refuses_outside_its_window(setup, capsys):
    s = setup
    for t in (s["reg"]["window"]["fetchFrom"] - dt.timedelta(minutes=1), s["reg"]["window"]["fetchUntil"] + dt.timedelta(minutes=1)):
        with pytest.raises(R.Refusal, match="fetched once"):
            fetch(s, now=lambda: t)
    assert fetch(s) == 0
    assert "100" not in capsys.readouterr().out.replace(str(s["root"]), "")


def test_an_aborted_fetch_may_be_tried_again_three_attempts_in_all(setup):
    s = setup

    def broken(url, headers):
        if url.endswith("/robots.txt"):
            return Net()(url, headers)
        raise KeyboardInterrupt
    for _ in range(2):
        with pytest.raises(KeyboardInterrupt):
            fetch(s, broken)
    f = fetcher(s["reg"], Net(), s["now"])
    f.budget = 3
    assert R.fetch_step(s["ledger"], s["reg"], f, s["now"]) == 3
    with pytest.raises(R.Refusal, match="3 fetch attempts"):
        fetch(s)


def test_an_unreachable_robots_file_or_a_host_that_is_down_is_not_an_answer(setup):
    s = setup
    down = lambda url, h: (503, b"") if url.endswith("/robots.txt") else Net()(url, h)  # noqa: E731
    with pytest.raises(R.Refusal, match="robots.txt could not be read"):
        fetch(s, down)
    assert not any(e["step"] == R.FETCH for e in s["ledger"].entries())                     # no attempt was spent
    for status in (503, 302, 408):
        s2 = lambda url, h, st=status: (st, b"") if "/nwis/" in url else Net()(url, h)  # noqa: E731
        assert fetch(s, s2) == 3
    assert [e["status"] for e in s["ledger"].entries() if e["step"] == R.FETCH] == [R.PRL.STARTED, R.PRL.ABORTED] * 3


def test_more_than_a_fifth_of_unsettled_requests_aborts(monkeypatch):
    def rows(bad, n=10, **kw):
        r = {"url": "https://waterservices.usgs.gov/nwis/iv/", "status": 200, "refused": None, "json": True}
        return [dict(r, **(kw if i < bad else {})) for i in range(n)]
    for kw in ({"status": -1}, {"status": 429}, {"status": 200, "json": False}, {"status": 0, "refused": "redirect 302 from x"}):
        assert R.hosts_settled(rows(2, **kw)) is None
        with pytest.raises(R.Refusal, match="3 of 10"):
            R.hosts_settled(rows(3, **kw))
    R.hosts_settled(rows(10, status=404) + rows(10, status=0, refused="ROBOTS_DISALLOWED x"))


def test_a_robots_file_lost_during_the_fetch_stops_it(setup):
    s = setup
    f = fetcher(s["reg"], Net(), s["now"])
    get = f.get

    def lose(url, **kw):
        f.robots["waterservices.usgs.gov"] = {"parser": R.LGC.RobotsRules("User-agent: *\nDisallow: /", f.ua), "state": "HTTP_503_DISALLOW_ALL", "sha256": None,
                                              "disallowed": []}
        return get(url, **kw)
    f.get = lose
    assert R.fetch_step(s["ledger"], s["reg"], f, s["now"]) == 3


def test_an_incomplete_store_neither_completes_a_fetch_nor_begins_the_run(setup, monkeypatch):
    s, real = setup, R.run_fetch

    def short(todo, nights, store):
        doc = real(todo, nights, store)
        return dict(doc, requests=doc["requests"][1:])
    monkeypatch.setattr(R, "run_fetch", short)
    assert fetch(s) == 3
    monkeypatch.setattr(R, "run_fetch", real)
    fetch(s)
    store, path = R.fetched(s["ledger"])
    store.rows.pop(next(iter(store.rows)))
    monkeypatch.setattr(R, "fetched", lambda ledger: (store, path))
    with pytest.raises(R.Refusal, match="no stored answer"):
        R.evaluate_step(s["ledger"], s["reg"], s["operator"])
    assert not any(e["step"] == R.EVALUATE for e in s["ledger"].entries())


def test_answers_lost_while_waiting_for_the_start_comment_change_nothing(setup):
    s = setup
    fetch(s)

    def operator(seconds):
        for f in (s["root"] / "validation" / "operator-truth-v3b" / "raw").rglob("*.gz"):
            f.unlink()
        s["operator"](seconds)
    assert R.evaluate_step(s["ledger"], s["reg"], operator) == 0
    assert s["ledger"].first(R.EVALUATE, R.KEY)["result"]["verdictSet"]["pass"] == 1
    assert {e["status"] for e in s["ledger"].entries()} >= {R.PRL.INPUTS_BOUND, R.PRL.OUTPUTS_RECORDED}


def test_a_start_text_that_could_not_be_written_aborts_the_run(setup, monkeypatch):
    s, real = setup, R.announce
    fetch(s)
    monkeypatch.setattr(R, "announce", lambda *a: (_ for _ in ()).throw(OSError(28, "full")))
    with pytest.raises(OSError):
        R.evaluate_step(s["ledger"], s["reg"], s["operator"])
    monkeypatch.setattr(R, "announce", real)
    assert R.evaluate_step(s["ledger"], s["reg"], s["operator"]) == 0


def test_a_missing_series_is_an_answer(setup):
    assert fetch(setup, lambda url, h: (404, b"") if "/nwis/" in url else Net()(url, h)) == 0


def test_a_full_disk_aborts_the_attempt_instead_of_completing_it(setup, monkeypatch):
    s, real = setup, R.gzip.compress

    def full(body, **kw):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(R.gzip, "compress", full)
    assert fetch(s) == 3
    monkeypatch.setattr(R.gzip, "compress", real)
    assert fetch(s) == 0


def test_a_signal_while_the_run_is_begun_aborts_it_and_the_run_may_begin_again(setup, monkeypatch):
    s = setup
    fetch(s)
    real, old = s["ledger"].begin, R.signal.signal(R.signal.SIGTERM, R._raise_interrupted)

    def begin(*a, **k):
        run = real(*a, **k)
        os.kill(os.getpid(), R.signal.SIGTERM)
        return run
    monkeypatch.setattr(s["ledger"], "begin", begin)
    try:
        with pytest.raises(R.Interrupted):
            R.evaluate_step(s["ledger"], s["reg"], s["operator"])
    finally:
        R.signal.signal(R.signal.SIGTERM, old)
        monkeypatch.undo()
    assert [e["status"] for e in s["ledger"].entries() if e["step"] == R.EVALUATE][-1] == R.PRL.ABORTED


def test_a_failed_read_of_51_after_the_start_is_posted_does_not_burn_the_run(setup):
    s, gh, n = setup, setup["ledger"]._gh, [0]

    def flaky(path):
        n[0] += 1
        if n[0] in (3, 4):
            raise R.PRL.LedgerRefusal("gh api failed (exit 1): HTTP 502")
        return gh(path)
    fetch(s)
    s["ledger"]._gh = flaky
    assert R.evaluate_step(s["ledger"], s["reg"], s["operator"]) == 0 and n[0] > 4
    assert s["ledger"].first(R.EVALUATE, R.KEY)["run"] == 1


def test_the_result_comment_can_still_be_written_after_a_stop(setup, monkeypatch):
    s, real = setup, R.confirm_step
    fetch(s)

    def stop(*a):
        raise KeyboardInterrupt
    monkeypatch.setattr(R, "confirm_step", stop)
    with pytest.raises(KeyboardInterrupt):
        R.evaluate_step(s["ledger"], s["reg"], s["operator"])
    for _ in range(2):
        assert real(s["ledger"], s["operator"]) == 0
    assert sum(e["status"] == R.PRL.RESULT_CONFIRMED for e in s["ledger"].entries()) == 1
    assert (s["root"] / "validation" / "operator-truth-v3b" / "to-post" / "evaluate-run1-result.md").exists()


def test_evaluate_needs_the_completed_fetch_unaltered(setup):
    s = setup
    with pytest.raises(R.Refusal, match="0 completed"):
        R.evaluate_step(s["ledger"], s["reg"], s["operator"])
    fetch(s)
    raw = s["root"] / "validation" / "operator-truth-v3b" / "raw" / "attempt-1"
    one = next((raw / "responses").glob("*.gz"))
    for path, bad in ((one, None), (one, R.gzip.compress(b"{}")), (raw / "MANIFEST.json", b"{}")):
        keep = path.read_bytes()
        path.unlink() if bad is None else path.write_bytes(bad)
        with pytest.raises(R.Refusal, match="missing|does not hash"):
            R.evaluate_step(s["ledger"], s["reg"], s["operator"])
        path.write_bytes(keep)
    assert not any(e["step"] == R.EVALUATE for e in s["ledger"].entries())                  # refused before the run was begun


def test_a_failure_after_the_computation_began_is_never_aborted(setup, monkeypatch):
    s = setup
    fetch(s)
    monkeypatch.setattr(R, "write_results", lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        R.evaluate_step(s["ledger"], s["reg"], s["operator"])
    assert not any(e["step"] == R.EVALUATE and e["status"] == R.PRL.ABORTED for e in s["ledger"].entries())
    with pytest.raises(R.PRL.LedgerRefusal, match="terminal"):
        R.evaluate_step(s["ledger"], s["reg"], s["operator"])
