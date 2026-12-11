"""PT-L4-2026-12-11-v7 runner, offline. Every fixture is hand-built and synthetic: synthetic station ids (SYN-*), synthetic cast keys,
counts and temperatures; no real census, cast, site or value is read. The pinned v6 input hashes are replaced by the synthetic files'
hashes with monkeypatch. Run ledgers live in pytest's tmp_path and Sector_Ops #51 is a fake issue (no network)."""
import csv
import datetime as dt
import hashlib
import io
import json
import os
import shutil
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import water_temp_protected_truth_v7 as W  # noqa: E402

V6 = W.V6
RL = W.RL
P, DIGEST = W.load_protocol()
DIRECTION = "Owner direction (Michael, 2026-12-11, chat to the Mac mini session)"
ISSUE_PATH = f"repos/{RL.ANCHOR_REPO}/issues/{RL.ANCHOR_ISSUE}/comments?per_page=100"


# ------------------------------------------------------------------------------------------------------- protocol and pin
def test_protocol_is_the_registered_preregistration():
    assert DIGEST == W.REGISTERED_SHA256 == open(W.PROTOCOL + ".sha256").read().split()[0]
    assert P["protocolId"] == "PT-L4-2026-12-11-v7" and P["status"] == "PRE-REGISTERED" and P["preRegisteredAt"] == "2026-12-11"
    assert P["minimums"] == {"perLake": 25, "total": 150, "lakes": 5}
    assert P["passMark"]["pooledEqualLakeRmseC"]["value"] == P["passMark"]["perLakeRmseC"]["value"] == 2.5
    assert P["stepBAuthority"]["id"] == DIRECTION and len(P["stepBAuthority"]["text"]) == 2
    assert P["inputs"]["files"]["census"]["path"] == "protected-truth-v6/census.json"
    assert P["inputs"]["v6Protocol"]["sha256"] == V6.V1.sha256_file(V6.PROTOCOL)
    W.check_ledger_constants(P)
    assert P["runLedger"]["keys"] == W.STEP_KEYS and P["runLedger"]["resultSteps"] == ["compare", "select"]


def test_v6_globals_are_untouched_by_the_v7_import():
    assert V6.PROTOCOL_ID == "PT-L4-2026-11-23-v6" and V6.SLOTS == 4 and V6.load_protocol()[0]["protocolId"] == "PT-L4-2026-11-23-v6"


def test_any_other_protocol_file_is_refused_even_with_a_matching_sidecar(tmp_path):
    q = tmp_path / "p.json"
    q.write_text(open(W.PROTOCOL).read().replace('"perLake": 25', '"perLake": 20'))
    (tmp_path / "p.json.sha256").write_text(f"{W.V1.sha256_file(str(q))}  p.json\n")
    with pytest.raises(SystemExit, match="not the registered v7 protocol"):
        W.load_protocol(str(q))
    with pytest.raises(SystemExit, match="not the registered v7 protocol"):
        W.load_protocol(V6.PROTOCOL)


# ------------------------------------------------------------------------------------------------------- season rule
def keys_for(lid, dates):
    return {f"{lid}|SYN-{W.V1.lake_slug(lid)}-{i}|{d}": [f"SYN-{i}-{d}@0.5"] for i, d in enumerate(dates)}


def spread(**by_month):
    """Synthetic dates: by_month like {'2022-07': 3} -> three dates in July 2022."""
    out = []
    for ym, n in by_month.items():
        out += [f"{ym.replace('_', '-')}-{d:02d}" for d in range(1, n + 1)]
    return out


def census_of(lakes: dict) -> dict:
    return {"waters": {lid: {"qualifyingCasts": len(ds), "casts": keys_for(lid, ds)} for lid, ds in lakes.items()}}


def test_season_of_a_date_djf_crosses_the_year():
    assert [W.season(d) for d in ("2022-12-31", "2023-01-01", "2023-02-28", "2023-03-01", "2023-06-01", "2023-09-01", "2023-11-30")] == \
           ["DJF", "DJF", "DJF", "MAM", "JJA", "SON", "SON"]


@pytest.mark.parametrize("dates,status", [
    (spread(**{"2022_07": 20, "2022_10": 5}), "ELIGIBLE"),                        # exactly 5 in a second season passes
    (spread(**{"2022_07": 21, "2022_10": 4}), "SEASON_RULE"),                     # 4 in the second season fails
    (spread(**{"2022_06": 10, "2022_07": 10, "2022_08": 10}), "SEASON_RULE"),     # one season only fails
    (spread(**{"2022_12": 3, "2023_01": 1, "2023_02": 1, "2023_07": 20}), "ELIGIBLE"),   # DJF across the year boundary
    (spread(**{"2022_07": 19, "2022_10": 5}), "BELOW_25"),
])
def test_season_eligibility_edges(dates, status):
    info = W.lake_status(P, census_of({"Lay|AL": dates}), {"Lay|AL": []})
    assert info["Lay|AL"]["status"] == status, info["Lay|AL"]["seasonCounts"]


def test_excluded_and_frozen_window():
    ds = spread(**{"2022_07": 20, "2022_10": 5})
    info = W.lake_status(P, census_of({"Lay|AL": ds}), {"Lay|AL": ["RESOLVER_SENSOR: x"]})
    assert info["Lay|AL"]["status"] == "EXCLUDED"
    late = spread(**{"2022_07": 20, "2026_09": 6})                            # frozen lake: September 2026 is outside its holdout window
    info = W.lake_status(P, census_of({"Wheeler|AL": late, "Lay|AL": late}), {})
    assert info["Wheeler|AL"]["n"] == 20 and info["Wheeler|AL"]["status"] == "BELOW_25"
    assert info["Lay|AL"]["n"] == 26 and info["Lay|AL"]["status"] == "ELIGIBLE"


# ------------------------------------------------------------------------------------------------------- ranking and slots
def two_seasons(n):
    """n casts, >= 5 in each of JJA and SON."""
    a = n // 2
    return [f"2022-07-{(i % 28) + 1:02d}" if i < a else f"2022-10-{(i % 28) + 1:02d}" for i in range(n)]


def uniq(lid, ds):
    return {f"{lid}|SYN-{W.V1.lake_slug(lid)}-{i}|{d}": [f"SYN-{i}@0.5"] for i, d in enumerate(ds)}


def census_n(counts, one_season=()):
    w = {}
    for lid, n in counts.items():
        ds = [f"2022-07-{(i % 28) + 1:02d}" for i in range(n)] if lid in one_season else two_seasons(n)
        w[lid] = {"qualifyingCasts": n, "casts": uniq(lid, ds)}
    return {"waters": w}


def test_ranking_tie_break_and_five_slots():
    counts = {"Guntersville|AL": 36, "Wheeler|AL": 22, "Logan Martin|AL": 80, "Lay|AL": 40, "Jordan|AL": 40,
              "Weiss|AL": 120, "Seminole|GA": 30, "Bankhead|AL": 90, "Sinclair|GA": 28}
    sel = W.select(P, census_n(counts, one_season={"Bankhead|AL"}), {"Weiss|AL": ["RESOLVER_SENSOR: x"]})
    tie = sorted(["Lay|AL", "Jordan|AL"], key=lambda l: hashlib.sha256(l.encode()).hexdigest())
    assert sel["retained"] == ["Guntersville|AL"]
    assert sel["replacements"] == ["Logan Martin|AL"] + tie + ["Seminole|GA"]
    assert sel["outcome"] == "SELECTED" and sel["total"] == 36 + 80 + 40 + 40 + 30 and len(sel["lakes"]) == 5
    assert [r["lakeId"] for r in sel["rankedPool"]] == ["Logan Martin|AL"] + tie + ["Seminole|GA", "Sinclair|GA"]
    assert [r["lakeId"] for r in sel["seasonRuleIneligible"]] == ["Bankhead|AL"]
    assert sel["seasonRuleIneligible"][0]["seasonCounts"] == {"DJF": 0, "MAM": 0, "JJA": 90, "SON": 0}
    assert all(set(l["seasonCounts"]) == {"DJF", "MAM", "JJA", "SON"} for l in sel["lakes"])
    assert sel["frozenLakeStatus"]["Wheeler|AL"].startswith("BELOW_25") and sel["frozenLakeStatus"]["Wilson|AL"] == "NOT_IN_CENSUS"


def test_insufficient_truth_with_four_lakes_or_a_short_total():
    four = W.select(P, census_n({"Lay|AL": 40, "Jordan|AL": 40, "Seminole|GA": 40, "Sinclair|GA": 40, "Bankhead|AL": 90},
                                one_season={"Bankhead|AL"}), {})
    assert four["outcome"] == "INSUFFICIENT_TRUTH" and four["shortfall"] == {"eligibleLakesChosen": 4, "total": 160}
    short = W.select(P, census_n({"Lay|AL": 29, "Jordan|AL": 29, "Seminole|GA": 29, "Sinclair|GA": 29, "Bankhead|AL": 29}), {})
    assert len(short["lakes"]) == 5 and short["total"] == 145 and short["outcome"] == "INSUFFICIENT_TRUTH"


# ------------------------------------------------------------------------------------------------------- run ledger (fake #51)
@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.delenv(RL.ENV_ROOT, raising=False)

    def refuse(path):
        raise AssertionError(f"a test reached the real gh: {path}")
    monkeypatch.setattr(RL, "_gh_api", refuse)

    def no_fetch(*a, **k):
        raise AssertionError("a test reached the network")
    monkeypatch.setattr(V6, "_get_bytes", no_fetch)


class Issue:
    def __init__(self):
        self.comments, self.next_id = [], 7000
        self.clock = dt.datetime(2026, 12, 11, tzinfo=dt.timezone.utc)

    def post(self, body):
        self.clock += dt.timedelta(minutes=1)
        t = self.clock.strftime("%Y-%m-%dT%H:%M:%SZ")
        cid, self.next_id = self.next_id, self.next_id + 1
        self.comments.append({"id": cid, "created_at": t, "updated_at": t, "body": body, "html_url": f"https://example.invalid/51#{cid}"})

    def __call__(self, path):
        assert path == ISSUE_PATH, path
        return json.dumps(self.comments)


def new_ledger(tmp_path, anchored=True):
    root = tmp_path / "research" / "water-temperature"
    root.mkdir(parents=True, exist_ok=True)
    issue = Issue()
    L = RL.Ledger(root, W.PROTOCOL_ID, DIGEST, gh=issue, result_steps=W.RESULT_STEPS)
    L.issue = issue
    if anchored:
        issue.post(L.post_anchor_text())
    return L


def publisher(L, confirm_result=True):
    posted = []

    def publish(text, confirm, what):
        posted.append(what)
        if what == "result" and not confirm_result:
            return None                                            # the operator never posted the Run result
        L.issue.post(text)
        return confirm()
    publish.posted = posted
    return publish


def test_anchor_text_names_the_v7_protocol(tmp_path):
    L = new_ledger(tmp_path, anchored=False)
    assert L.post_anchor_text().splitlines()[0] == f"Run anchor: {W.PROTOCOL_ID} {L.anchor()} compare,select {DIGEST}"


SEL = {"Guntersville|AL": 36, "Logan Martin|AL": 40, "Lay|AL": 40, "Jordan|AL": 40, "Seminole|GA": 30}


def v6_inputs(tmp_path, monkeypatch, counts=SEL, folder="v6"):
    """Synthetic stand-ins for v6's census.json, exclusions.json and stations.reviewed.csv; their hashes replace the pins."""
    d = tmp_path / folder
    d.mkdir()
    st = d / "stations.reviewed.csv"
    with open(st, "w", newline="") as fh:
        csv.DictWriter(fh, fieldnames=W.V1.STATION_FIELDS).writeheader()
    ex = d / "exclusions.json"
    ex.write_text(json.dumps({"protocolSha256": W.V6_PROTOCOL_SHA256, "exclusions": {l: [] for l in counts}}))
    cp = d / "census.json"
    cp.write_text(json.dumps({"protocolSha256": W.V6_PROTOCOL_SHA256, "valuesOpened": False, "stationDraftSha256": W.V1.sha256_file(str(st)),
                              "stationFileSha256": W.V1.sha256_file(str(st)), "exclusionsSha256": W.V1.sha256_file(str(ex)),
                              **census_n(counts)}))
    monkeypatch.setitem(W.PINNED, "census", W.V1.sha256_file(str(cp)))
    monkeypatch.setitem(W.PINNED, "exclusions", W.V1.sha256_file(str(ex)))
    monkeypatch.setitem(W.PINNED, "stationsReviewed", W.V1.sha256_file(str(st)))
    return str(cp), str(ex), str(st)


def run_select(tmp_path, L, monkeypatch, confirm_result=True, counts=SEL):
    cp, ex, st = v6_inputs(tmp_path, monkeypatch, counts)
    out = tmp_path / "v7"
    out.mkdir()
    pub = publisher(L, confirm_result)
    sel = W.cmd_select(P, DIGEST, L, cp, ex, st, str(out / "selection.json"), pub)
    assert pub.posted == ["start", "result"]
    return sel, str(out / "selection.json"), st, cp, ex


def test_select_refuses_unpinned_inputs(tmp_path):
    L = new_ledger(tmp_path)
    (tmp_path / "c.json").write_text("{}")
    with pytest.raises(SystemExit, match="not the pinned v6 census"):
        W.cmd_select(P, DIGEST, L, str(tmp_path / "c.json"), str(tmp_path / "c.json"), str(tmp_path / "c.json"), str(tmp_path / "s.json"), publisher(L))
    assert not any(e["step"] == "select" for e in L.entries())


def test_select_is_a_result_step_bound_to_the_pinned_inputs(tmp_path, monkeypatch):
    L = new_ledger(tmp_path)
    sel, sp, st, cp, ex = run_select(tmp_path, L, monkeypatch)
    assert sel["outcome"] == "SELECTED" and [l["lakeId"] for l in sel["lakes"]][0] == "Guntersville|AL" and sel["valuesOpened"] is False
    e = L.require("select", "all")
    assert e["outputs"]["selection.json"] == W.V1.sha256_file(sp) and e["result"]["outcome"] == "SELECTED"
    started = next(x for x in L.entries() if x["step"] == "select" and x["status"] == RL.STARTED)
    assert started["inputs"] == {"census.json": W.PINNED["census"], "exclusions.json": W.PINNED["exclusions"],
                                 "stationReviewed": W.PINNED["stationsReviewed"]}
    with pytest.raises(SystemExit, match="write-once"):
        W.cmd_select(P, DIGEST, L, cp, ex, st, sp, publisher(L))
    (tmp_path / "again").mkdir()
    with pytest.raises(RL.LedgerRefusal, match="already ran"):
        W.cmd_select(P, DIGEST, L, cp, ex, st, str(tmp_path / "again" / "selection.json"), publisher(L))


# ------------------------------------------------------------------------------------------------------- step B
def test_step_b_gate_refusals(tmp_path, monkeypatch):
    L = new_ledger(tmp_path)
    sel, sp, st, *_ = run_select(tmp_path, L, monkeypatch)
    assert W.load_selection_for_step_b(P, L, sp, st, DIGEST, DIRECTION)[1] == W.V1.sha256_file(sp)
    for bad in (None, "Owner request (Michael, 2099-01-01): x", DIRECTION + " ", "Owner direction (Michael, 2026-12-11)"):
        with pytest.raises(SystemExit, match="needs --owner-direction"):
            W.load_selection_for_step_b(P, L, sp, st, DIGEST, bad)
    with open(st, "a") as fh:
        fh.write("SYN-X,SYN,SYNTHETIC,1,1,Lay|AL,MAIN_BODY,late,\n")
    with pytest.raises(SystemExit, match="station file differs from the pinned"):
        W.load_selection_for_step_b(P, L, sp, st, DIGEST, DIRECTION)


def test_step_b_refuses_an_unconfirmed_select(tmp_path, monkeypatch):
    L = new_ledger(tmp_path)
    sel, sp, st, *_ = run_select(tmp_path, L, monkeypatch, confirm_result=False)
    with pytest.raises(SystemExit, match="Run result is not confirmed"):
        W.load_selection_for_step_b(P, L, sp, st, DIGEST, DIRECTION)
    with pytest.raises(SystemExit, match="Run result is not confirmed"):
        W.cmd_fetch_results(P, DIGEST, L, sp, st, DIRECTION, str(tmp_path / "rb"))


def test_step_b_refuses_insufficient_truth_and_a_missing_select(tmp_path, monkeypatch):
    L = new_ledger(tmp_path)
    sel, sp, st, *_ = run_select(tmp_path, L, monkeypatch, counts={"Lay|AL": 40, "Jordan|AL": 40})
    assert sel["outcome"] == "INSUFFICIENT_TRUTH"
    with pytest.raises(SystemExit, match="not SELECTED"):
        W.cmd_fetch_forcing(P, DIGEST, L, sp, st, DIRECTION, str(tmp_path / "fb"))
    with pytest.raises(RL.LedgerRefusal):
        W.load_selection_for_step_b(P, new_ledger(tmp_path / "elsewhere"), sp, st, DIGEST, DIRECTION)


def forcing(air_c, start="2022-01-01", end="2023-12-31"):
    d0, d1 = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    days = [(d0 + dt.timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]
    n = len(days)
    return {"daily": {"time": days, "temperature_2m_mean": [air_c] * n, "shortwave_radiation_sum": [0.0] * n,
                      "wind_speed_10m_mean": [5.0] * n, "relative_humidity_2m_mean": [0.0] * n}}


def result_row(s, d, value="21.0"):
    return {"MonitoringLocationIdentifier": s, "ActivityStartDate": d, "ActivityIdentifier": f"{s}-{d}", "CharacteristicName": "Temperature, water",
            "ResultStatusIdentifier": "Accepted", "ResultMeasureValue": value, "ResultMeasure/MeasureUnitCode": "deg C",
            "ResultDepthHeightMeasure/MeasureValue": "0.5", "ResultDepthHeightMeasure/MeasureUnitCode": "m"}


def fake_sources(monkeypatch, value="21.0"):
    def get(url, params=None):
        if url == W.V1.OPEN_METEO:
            return json.dumps(forcing(20.0)).encode()
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(result_row("x", "2022-01-01")))
        w.writeheader()
        r = result_row(params["siteid"], dt.datetime.strptime(params["startDateLo"], "%m-%d-%Y").date().isoformat(), value)
        r["ActivityIdentifier"] = "SYN-" + params["siteid"].rsplit("-", 1)[1]        # the census reading id is SYN-<i>@0.5
        w.writerow(r)
        return buf.getvalue().encode()
    monkeypatch.setattr(V6, "_get_bytes", get)


def test_full_step_b_flow_with_per_season_metrics(tmp_path, monkeypatch):
    L = new_ledger(tmp_path)
    sel, sp, st, *_ = run_select(tmp_path, L, monkeypatch)
    fake_sources(monkeypatch)
    with pytest.raises(SystemExit, match="needs --owner-direction"):
        W.cmd_fetch_results(P, DIGEST, L, sp, st, "Owner request (Michael, 2099-01-01): x", str(tmp_path / "rb"))
    W.cmd_fetch_results(P, DIGEST, L, sp, st, DIRECTION, str(tmp_path / "rb"))
    W.cmd_fetch_forcing(P, DIGEST, L, sp, st, DIRECTION, str(tmp_path / "fb"))
    pub = publisher(L)
    rec = W.cmd_compare(P, DIGEST, L, sp, st, str(tmp_path / "rb"), str(tmp_path / "fb"), DIRECTION, str(tmp_path / "c.json"), pub)
    assert pub.posted == ["start", "result"] and rec["step"] == "B_compare_v7" and rec["ownerDirection"] == DIRECTION
    assert set(rec["perLake"]) == set(SEL) and rec["outcome"] == "PASS" and set(rec["seasonPooled"]) == {"JJA", "SON"}
    assert L.require("compare", "selection")["result"]["outcome"] == "PASS"
    assert L.audit(check_external=True)["findings"] == []


def test_compare_passes_five_lakes_and_reports_seasons(tmp_path, monkeypatch):
    cp, ex, st = v6_inputs(tmp_path, monkeypatch)
    sel = W.select(P, json.load(open(cp)), {})
    rows = []
    for l in sel["lakes"]:
        for k, rids in l["casts"].items():
            lid, s, d = W.V1._split_key(k)
            r = result_row(s, d)
            r["ActivityIdentifier"] = rids[0].split("@")[0]
            rows.append(r)
    f = {l["lakeId"]: forcing(20.0) for l in sel["lakes"]}
    rec = W.compare(P, sel, rows, f)
    assert rec["outcome"] == "PASS" and all(not v["failed"] for v in rec["perLake"].values())
    assert rec["pooledEqualLakeRmseC"] is not None and set(rec["seasonPooled"]) == {"JJA", "SON"}
    assert set(rec["seasonPerLake"]) == set(SEL)
    gone = dict(f)
    gone.pop("Lay|AL")
    del rows[0]
    r2 = W.compare(P, sel, rows, gone)
    assert "CAST_NOT_RETURNED" in r2["perLake"][sel["lakes"][0]["lakeId"]]["failed"]
    assert r2["pooledEqualLakeRmseC"] is None and r2["outcome"] == "FAIL" and r2["perLake"]["Lay|AL"]["failed"] == ["FORCING_MISSING"]


def test_season_metrics_arithmetic():
    pairs = {"A|X": [("2022-07-01", 21.0, 20.0)] * 5 + [("2022-12-01", 5.0, 8.0)] * 4,
             "B|X": [("2022-07-02", 19.0, 20.0)] * 5 + [("2023-01-05", 6.0, 8.0)] * 1}
    m = W.season_metrics(pairs)
    assert m["seasonPooled"]["JJA"] == {"n": 10, "rmseC": 1.0, "biasC": 0.0}
    assert m["seasonPooled"]["DJF"]["n"] == 5 and m["seasonPooled"]["DJF"]["biasC"] == round((4 * -3 + -2) / 5, 4)
    assert m["seasonPerLake"]["A|X"] == {"JJA": {"n": 5, "rmseC": 1.0, "biasC": 1.0}}         # 4 DJF casts: not reported
    assert m["seasonPerLake"]["B|X"] == {"JJA": {"n": 5, "rmseC": 1.0, "biasC": -1.0}}


def test_cli_verify(capsys):
    assert W.main(["verify"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["sha256"] == DIGEST == W.REGISTERED_SHA256 and out["minimums"]["lakes"] == 5 and out["stepBAuthority"] == DIRECTION
