"""PT-L4-2026-12-12-v8 runner, offline. Every fixture is hand-built and synthetic: synthetic station ids (SYN-*), cast keys, reading
ids and temperatures; no real selection, result, forcing or ledger is read. A synthetic v7 run (select, fetches, and a compare that
refuses on a duplicate reading id exactly as the real v7 compare did) is built in pytest's tmp_path with the v7 runner, and the v8
pins of v7's artefacts are replaced by the synthetic run's hashes with monkeypatch. Sector_Ops #51 is a fake issue (no network)."""
import csv
import datetime as dt
import io
import json
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import water_temp_protected_truth_v8 as W  # noqa: E402
import test_water_temp_protected_truth_v7 as T7  # noqa: E402  (synthetic v7 helpers: fake #51, v6 inputs, select)

V7, V6, V1, RL = W.V7, W.V6, W.V1, W.RL
P, DIGEST = W.load_protocol()
P7, DIGEST7 = V7.load_protocol()
DIRECTION = "Owner direction (Michael, 2026-12-11, chat to the Mac mini session)"
REVIEW = "7640000001"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.delenv(RL.ENV_ROOT, raising=False)

    def refuse(path):
        raise AssertionError(f"a test reached the real gh: {path}")
    monkeypatch.setattr(RL, "_gh_api", refuse)

    def no_fetch(*a, **k):
        raise AssertionError("a test reached the network")
    monkeypatch.setattr(V6, "_get_bytes", no_fetch)


# ------------------------------------------------------------------------------------------------------- protocol and pin
def test_protocol_is_the_registered_preregistration():
    assert DIGEST == W.REGISTERED_SHA256 == open(W.PROTOCOL + ".sha256").read().split()[0]
    assert P["protocolId"] == "PT-L4-2026-12-12-v8" and P["status"] == "PRE-REGISTERED"
    assert P["stepBAuthority"]["id"] == DIRECTION == P7["stepBAuthority"]["id"] and P["stepBAuthority"]["humanReview"]["required"] is True
    assert P["inputs"]["v7"]["protocol"]["sha256"] == V1.sha256_file(V7.PROTOCOL) == W.V7_PROTOCOL_SHA256
    assert P["inputs"]["v7"]["selection"]["lakes"] == ["Claytor Lake|VA", "Lake Gaston|VA", "West Point|GA", "Oconee|GA", "Sinclair|GA"]
    assert P["blindCharacterisation"]["counts"] == {"readingIdsSeenTwice": 16, "byteIdenticalDuplicateRows": 6, "differOnlyInResultMeasureValue": 10}
    W.check_ledger_constants(P)
    assert P["runLedger"]["keys"] == {"compare": "selection"} and P["runLedger"]["resultSteps"] == ["compare"]


def test_everything_but_the_duplicate_rule_is_v7s():
    for k in ("universe", "frozenLakes", "exclusions", "independence", "metrics", "passMark", "publication", "minimums", "seasonRule",
              "censusCutoff", "brainId", "gap", "scoreGate", "direction"):
        assert P[k] == P7[k], k
    tu = dict(P["truthUnit"])
    assert tu.pop("duplicateReadings")["spreadMaxC"] == 1.0 and tu == P7["truthUnit"]
    assert P["selection"]["asRunInV7"] == P7["selection"] and P["stepB"]["asRunInV7"] == P7["stepB"]


def test_any_other_protocol_file_is_refused_even_with_a_matching_sidecar(tmp_path):
    q = tmp_path / "p.json"
    q.write_text(open(W.PROTOCOL).read().replace('"spreadMaxC": 1.0', '"spreadMaxC": 2.0'))
    (tmp_path / "p.json.sha256").write_text(f"{V1.sha256_file(str(q))}  p.json\n")
    for path in (str(q), V7.PROTOCOL):
        with pytest.raises(SystemExit, match="not the registered v8 protocol"):
            W.load_protocol(path)


def test_imports_leave_v6_and_v7_untouched():
    assert V6.PROTOCOL_ID == "PT-L4-2026-11-23-v6" and V7.PROTOCOL_ID == "PT-L4-2026-12-11-v7"
    assert V7.RESULT_STEPS == frozenset({"select", "compare"}) and V6.truth_values.__module__ == "water_temp_protected_truth_v6"


# ------------------------------------------------------------------------------------------------------- the duplicate rule
SID, DATE, LID = "SYN-S1", "2022-07-01", "Lay|AL"
SEL1 = {"lakes": [{"lakeId": LID, "casts": {f"{LID}|{SID}|{DATE}": ["A1@0.5", "A2@0.2"]}}]}
CAST = (LID, SID, DATE)


def row(value, act="A1", depth="0.5", unit="deg C", **kw):
    r = {"OrganizationIdentifier": "SYN", "MonitoringLocationIdentifier": SID, "ActivityIdentifier": act, "ActivityStartDate": DATE,
         "CharacteristicName": "Temperature, water", "ResultStatusIdentifier": "Accepted", "ResultMeasureValue": value,
         "ResultMeasure/MeasureUnitCode": unit, "ResultDepthHeightMeasure/MeasureValue": depth, "ResultDepthHeightMeasure/MeasureUnitCode": "m",
         "ActivityStartTime/Time": "09:00:00"}
    r.update(kw)
    return r


def tv(rows):
    return W.truth_values(SEL1, rows + [row("20.0", act="A2", depth="0.2")])


def test_v6_still_refuses_and_v8_matches_v6_without_duplicates():
    with pytest.raises(SystemExit, match="appears twice"):
        V6.truth_values(SEL1, [row("20.0"), row("20.0")])
    rows = [row("21.0"), row("20.0", act="A2", depth="0.2")]
    out = W.truth_values(SEL1, rows)
    assert out[:3] == V6.truth_values(SEL1, rows) and out[3] == []


def test_identical_rows_collapse_to_one_reading():
    truth, rej, nr, dec = tv([row("22.0"), row("22.0")])
    assert truth[CAST] == 21.0 and rej == {} and nr == {}
    assert dec == [{"cast": "|".join(CAST), "readingId": "A1@0.5", "rows": 2, "distinctRows": 1, "kind": "identical",
                    "outcome": "collapsed to one reading"}]


def test_rows_differing_only_outside_the_whitelist_collapse():
    truth, rej, _, dec = tv([row("22.0"), row("22.0", **{"ActivityStartTime/Time": "09:05:00", "ResultCommentText": "x"})])
    assert dec[0]["kind"] == "identical" and truth[CAST] == 21.0


def test_replicates_take_the_mean_including_deg_f():
    truth, rej, _, dec = tv([row("17.25"), row("17.85")])
    assert math.isclose(truth[CAST], (17.55 + 20.0) / 2) and rej == {}
    assert dec[0]["kind"] == "replicate" and dec[0]["outcome"] == "mean of 2 replicates" and "17" not in json.dumps(dec)
    truth, _, _, dec = tv([row("68.0", unit="deg F"), row("20.4")])            # 20.0 C and 20.4 C
    assert math.isclose(truth[CAST], (20.2 + 20.0) / 2)


def test_identical_then_replicate():
    truth, _, _, dec = tv([row("22.0"), row("22.0"), row("22.5")])
    assert dec[0]["kind"] == "identical+replicate" and dec[0]["rows"] == 3 and dec[0]["distinctRows"] == 2
    assert math.isclose(truth[CAST], (22.25 + 20.0) / 2)


@pytest.mark.parametrize("a,b,ok", [("20.0", "21.0", True), ("20.0", "21.01", False), ("30.0", "28.5", False)])
def test_replicate_spread_over_one_degree_is_a_truth_reject(a, b, ok):
    truth, rej, nr, dec = tv([row(a), row(b)])
    if ok:
        assert rej == {} and dec[0]["outcome"] == "mean of 2 replicates"
    else:
        assert rej == {CAST: ["A1@0.5: replicate spread > 1.0 C"]} and truth[CAST] == 20.0     # A2 alone remains
        assert dec[0]["outcome"] == "truth reject: replicate spread > 1.0 C" and nr == {}


@pytest.mark.parametrize("bad", [("", "deg C"), ("n/a", "deg C"), ("nan", "deg C"), ("21.0", "deg K")])
def test_replicate_with_a_missing_value_or_unit_failure_is_a_truth_reject(bad, monkeypatch):
    monkeypatch.setattr(V6, "reading_status", lambda r: None)    # let a 'deg K' row through the metadata filter to reach to_c
    truth, rej, _, dec = tv([row("21.0"), row(bad[0], unit=bad[1])])
    assert rej == {CAST: ["A1@0.5: replicate: no value"]} and dec[0]["outcome"] == "truth reject: replicate: no value"
    assert truth[CAST] == 20.0


def test_single_missing_value_keeps_v7_wording():
    _, rej, _, dec = tv([row(""), row("")])
    assert rej == {CAST: ["A1@0.5: no value"]} and dec[0]["kind"] == "identical"


def test_range_check_applies_to_the_replicate_mean():
    _, rej, _, _ = tv([row("40.3")])
    assert rej == {CAST: ["A1@0.5: outside -0.5..40 C"]}                      # a single 40.3 is out of range
    truth, rej, _, dec = tv([row("40.3"), row("39.5")])                       # mean 39.9: in range
    assert rej == {} and math.isclose(truth[CAST], (39.9 + 20.0) / 2)
    _, rej, _, dec = tv([row("40.4"), row("39.8")])                           # mean 40.1: out of range
    assert rej == {CAST: ["A1@0.5: outside -0.5..40 C"]} and dec[0]["outcome"] == "truth reject: outside -0.5..40 C"
    _, rej, _, _ = tv([row("-0.9"), row("-0.2")])                             # mean -0.55
    assert rej == {CAST: ["A1@0.5: outside -0.5..40 C"]}


def test_not_returned_and_summary():
    truth, rej, nr, dec = W.truth_values(SEL1, [row("20.0"), row("20.0")])
    assert nr == {CAST: ["A2@0.2"]}
    s = W.duplicate_summary(dec + [{"kind": "replicate", "outcome": "truth reject: replicate spread > 1.0 C"},
                                   {"kind": "replicate", "outcome": "mean of 2 replicates"}])
    assert s == {"readingIdsWithMoreThanOneRow": 3, "identical": 1, "replicate": 2, "identical+replicate": 0,
                 "collapsed": 1, "replicateMean": 1, "truthRejects": 1}


def five_lake_rows(monkeypatch, tmp_path):
    cp, ex, st = T7.v6_inputs(tmp_path, monkeypatch)
    sel = V7.select(P7, json.load(open(cp)), {})
    rows = []
    for l in sel["lakes"]:
        for k, rids in l["casts"].items():
            _, s, d = V1._split_key(k)
            r = T7.result_row(s, d)
            r["ActivityIdentifier"] = rids[0].split("@")[0]
            rows.append(r)
    return sel, rows, {l["lakeId"]: T7.forcing(20.0) for l in sel["lakes"]}


def test_compare_is_v7s_compare_when_there_are_no_duplicates(tmp_path, monkeypatch):
    sel, rows, f = five_lake_rows(monkeypatch, tmp_path)
    a, b = W.compare(P, sel, rows, f), V7.compare(P7, sel, rows, f)
    assert a.pop("step") == "B_compare_v8" and b.pop("step") == "B_compare_v7" and a.pop("protocolId") != b.pop("protocolId")
    assert a.pop("duplicateReadings") == [] and a.pop("duplicateSummary")["readingIdsWithMoreThanOneRow"] == 0
    assert a == b and a["outcome"] == "PASS"


# ------------------------------------------------------------------------------------------------------- v7 run, v8 inputs
def fake_sources(monkeypatch, dup_sites: dict):
    """As T7.fake_sources, plus extra rows for some sites: dup_sites {siteid suffix: [extra values]}."""
    def get(url, params=None):
        if url == V1.OPEN_METEO:
            return json.dumps(T7.forcing(20.0)).encode()
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(T7.result_row("x", "2022-01-01")))
        w.writeheader()
        d = dt.datetime.strptime(params["startDateLo"], "%m-%d-%Y").date().isoformat()
        suffix = params["siteid"].rsplit("-", 1)[1]
        for v in ["21.0"] + dup_sites.get((params["siteid"], d), []):
            r = T7.result_row(params["siteid"], d, v)
            r["ActivityIdentifier"] = "SYN-" + suffix
            w.writerow(r)
        return buf.getvalue().encode()
    monkeypatch.setattr(V6, "_get_bytes", get)


def v7_world(tmp_path, monkeypatch):
    """A synthetic v7 run: counted select, both fetches (two casts carry duplicate rows), and a v7 compare that refuses on the
    duplicate reading id and stays STARTED. The v8 pins are replaced by this run's hashes."""
    L7 = T7.new_ledger(tmp_path)
    sel, sp, st, *_ = T7.run_select(tmp_path, L7, monkeypatch)
    keys = sorted(k for l in sel["lakes"] for k in l["casts"])
    (l1, s1, d1), (l2, s2, d2) = V1._split_key(keys[0]), V1._split_key(keys[1])
    fake_sources(monkeypatch, {(s1, d1): ["21.0"], (s2, d2): ["21.4"]})       # one identical row, one replicate
    rd, fd = str(tmp_path / "v7" / "results"), str(tmp_path / "v7" / "forcing")
    V7.cmd_fetch_results(P7, DIGEST7, L7, sp, st, DIRECTION, rd)
    V7.cmd_fetch_forcing(P7, DIGEST7, L7, sp, st, DIRECTION, fd)
    with pytest.raises(SystemExit, match="appears twice in the step-B results"):
        V7.cmd_compare(P7, DIGEST7, L7, sp, st, rd, fd, DIRECTION, str(tmp_path / "v7" / "compare.json"), T7.publisher(L7))
    ents = L7.entries()
    started = next(e for e in ents if e["step"] == "compare" and e["status"] == RL.STARTED)
    pins = {"ledgerEntries": len(ents), "ledgerHeadEntrySha256": L7.head()["entry_sha256"],
            "v7CompareStartedInputsSha256": RL.sha256_bytes(RL._canon(started["inputs"]).encode("ascii")),
            "selection.json": V1.sha256_file(sp),
            "forcing.provenance.json": V1.sha256_file(os.path.join(fd, "forcing.provenance.json")),
            "results.provenance.json": V1.sha256_file(os.path.join(rd, "results.provenance.json")),
            "forcingTree": RL.sha256_tree(fd), "resultsTree": RL.sha256_tree(rd)}
    for k, v in pins.items():
        monkeypatch.setitem(W.V7_PINNED, k, v)
    # v7's load_protocol re-checks v7's pins of the v6 files, which T7.v6_inputs replaced by synthetic hashes: return the real v7 protocol
    monkeypatch.setattr(V7, "load_protocol", lambda path=V7.PROTOCOL: (P7, DIGEST7))
    root = L7.root
    issue = T7.Issue()
    L8 = RL.Ledger(root, W.PROTOCOL_ID, DIGEST, gh=issue, result_steps=W.RESULT_STEPS)
    L8.issue = issue
    issue.post(L8.post_anchor_text())
    return {"L7": L7, "L8": L8, "sel": sp, "st": st, "rd": rd, "fd": fd, "out": str(tmp_path / "v8" / "compare.json"),
            "dups": [(l1, s1, d1), (l2, s2, d2)], "n7": len(ents)}


def run_v8(w, **kw):
    a = {"owner_direction": DIRECTION, "human_review": REVIEW}
    a.update(kw)
    os.makedirs(os.path.dirname(w["out"]), exist_ok=True)
    pub = T7.publisher(w["L8"])
    rec = W.cmd_compare(P, DIGEST, w["L8"], w["sel"], w["st"], w["rd"], w["fd"], a["owner_direction"], a["human_review"], w["out"], pub)
    return rec, pub


def test_full_recovery_flow(tmp_path, monkeypatch):
    w = v7_world(tmp_path, monkeypatch)
    rec, pub = run_v8(w)
    assert pub.posted == ["start", "result"] and rec["step"] == "B_compare_v8" and rec["outcome"] == "PASS"
    assert rec["humanReviewCommentId"] == REVIEW and rec["ownerDirection"] == DIRECTION and rec["v7ProtocolSha256"] == DIGEST7
    assert [(d["cast"], d["kind"], d["outcome"]) for d in rec["duplicateReadings"]] == [
        ("|".join(w["dups"][0]), "identical", "collapsed to one reading"), ("|".join(w["dups"][1]), "replicate", "mean of 2 replicates")]
    assert rec["duplicateSummary"]["readingIdsWithMoreThanOneRow"] == 2 and set(rec["seasonPooled"]) == {"JJA", "SON"}
    e = w["L8"].require("compare", "selection")
    assert e["result"]["outcome"] == "PASS" and e["result"]["duplicateSummary"]["collapsed"] == 1
    started = next(x for x in w["L8"].entries() if x["step"] == "compare" and x["status"] == RL.STARTED)
    assert started["args"] == {"humanReviewCommentId": REVIEW}
    assert started["inputs"]["v7-ledger-head"] == W.V7_PINNED["ledgerHeadEntrySha256"] and started["inputs"]["selection.json"] == W.V7_PINNED["selection.json"]
    assert len(w["L7"].entries()) == w["n7"]                                     # the v7 ledger is only read
    assert w["L8"].audit(check_external=True)["findings"] == []
    with pytest.raises(SystemExit, match="write-once"):
        run_v8(w)


@pytest.mark.parametrize("bad", [None, "", "abc", "7640000001 x", "#7640000001"])
def test_missing_or_malformed_human_review_is_refused(tmp_path, monkeypatch, bad):
    w = v7_world(tmp_path, monkeypatch)
    with pytest.raises(SystemExit, match="needs --human-review-comment-id"):
        run_v8(w, human_review=bad)
    assert not any(e["step"] == "compare" for e in w["L8"].entries()) and not os.path.exists(w["out"])


def test_owner_direction_is_required(tmp_path, monkeypatch):
    w = v7_world(tmp_path, monkeypatch)
    for bad in (None, DIRECTION + " ", "Owner request (Michael, 2099-01-01): x"):
        with pytest.raises(SystemExit, match="needs --owner-direction"):
            run_v8(w, owner_direction=bad)


def _append(path, text="\n"):
    with open(path, "a") as fh:
        fh.write(text)


@pytest.mark.parametrize("tamper,match", [
    ("selection", "is not the select output recorded"),
    ("result_file", "folder tree sha256"),
    ("extra_result", "folder tree sha256"),
    ("forcing_file", "folder tree sha256"),
    ("pin_selection", "not the pinned v7 counted selection"),
    ("pin_results_prov", "did not record the pinned results.provenance.json"),
    ("pin_tree", "folder tree sha256"),
    ("pin_head", "not the pinned state"),
    ("pin_entries", "not the pinned state"),
    ("pin_started_inputs", "differ from those recorded on v7 compare's STARTED"),
    ("v7_ledger_grew", "not the pinned state"),
    ("v7_ledger_missing", "v7 run ledger .* is missing"),
    ("v7_ledger_edited", "REFUSED|not in canonical form|does not chain|tail does not match"),
])
def test_input_sha_refusals(tmp_path, monkeypatch, tamper, match):
    w = v7_world(tmp_path, monkeypatch)
    res = os.path.join(w["rd"], "results", sorted(os.listdir(os.path.join(w["rd"], "results")))[0])
    led = w["L7"].path
    if tamper == "selection":
        _append(w["sel"], " ")
    elif tamper == "result_file":
        _append(res, "x")
    elif tamper == "extra_result":
        _append(os.path.join(w["rd"], "results", "extra.csv"), "x")
    elif tamper == "forcing_file":
        _append(os.path.join(w["fd"], sorted(f for f in os.listdir(w["fd"]) if f.endswith(".forcing.json"))[0]), " ")
    elif tamper.startswith("pin_"):
        k = {"pin_selection": "selection.json", "pin_results_prov": "results.provenance.json", "pin_tree": "resultsTree",
             "pin_head": "ledgerHeadEntrySha256", "pin_started_inputs": "v7CompareStartedInputsSha256", "pin_entries": "ledgerEntries"}[tamper]
        monkeypatch.setitem(W.V7_PINNED, k, 1 if k == "ledgerEntries" else "0" * 64)
    elif tamper == "v7_ledger_grew":
        w["L7"].bind_inputs("fetch-later", "x", {"a": "1" * 64})
    elif tamper == "v7_ledger_missing":
        os.rename(led, str(led) + ".moved")
    elif tamper == "v7_ledger_edited":
        lines = open(led).read().splitlines(True)
        lines[3] = lines[3].replace('"counted":true', '"counted":false')
        open(led, "w").writelines(lines)
    with pytest.raises((SystemExit, RL.LedgerRefusal), match=match):
        run_v8(w)
    assert not any(e["step"] == "compare" for e in w["L8"].entries()) and not os.path.exists(w["out"])
    if tamper == "v7_ledger_missing":
        assert not led.exists()                                                # no new v7 ledger was opened


def test_a_completed_v7_compare_is_refused(tmp_path, monkeypatch):
    w = v7_world(tmp_path, monkeypatch)
    real = RL.Ledger.entries

    def with_completed(self):
        ents = real(self)
        if self.protocol_id == V7.PROTOCOL_ID:
            ents.append({**ents[-1], "step": "compare", "status": RL.COMPLETED})
        return ents
    monkeypatch.setattr(RL.Ledger, "entries", with_completed)
    with pytest.raises(SystemExit, match="v7 compare has a COMPLETED entry"):
        run_v8(w)


def test_cli_verify(capsys):
    assert W.main(["verify"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["sha256"] == DIGEST == W.REGISTERED_SHA256 and out["keys"] == {"compare": "selection"} and out["humanReviewRequired"] is True
    assert out["duplicateRule"]["spreadMaxC"] == 1.0 and out["v7Pinned"]["selection.json"].startswith("bda7d538")
