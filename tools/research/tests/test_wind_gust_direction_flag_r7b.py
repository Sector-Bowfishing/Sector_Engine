"""Protocol WSW-2026-12-12-R7b (recovery of R7): SYNTHETIC R7 ledger, store and #51, offline. No network, no real data."""
import datetime as dt
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import protocol_run_ledger as PRL  # noqa: E402
import wind_gust_direction_flag as W7  # noqa: E402
import wind_gust_direction_flag_r7b as B  # noqa: E402

UTC = dt.timezone.utc
ISSUE_PATH = "repos/Sector-Bowfishing/Sector_Ops/issues/51/comments?per_page=100"
CURRENT = {}


class Issue:
    def __init__(self):
        self.comments, self.next_id = [], 1000
        self.clock = dt.datetime(2000, 1, 1, tzinfo=UTC)

    def post(self, body):
        self.clock += dt.timedelta(minutes=1)
        t = self.clock.strftime("%Y-%m-%dT%H:%M:%SZ")
        self.comments.append({"id": self.next_id, "created_at": t, "updated_at": t, "body": body, "user": {"login": "mini"},
                              "html_url": f"https://example.invalid/51#issuecomment-{self.next_id}"})
        self.next_id += 1

    def __call__(self, path):
        assert path == ISSUE_PATH, path
        pages = [self.comments[i:i + 3] for i in range(0, len(self.comments), 3)] or [[]]
        return "".join(json.dumps(p) for p in pages)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.delenv(PRL.ENV_ROOT, raising=False)
    monkeypatch.setattr(PRL, "_gh_api", lambda path: (_ for _ in ()).throw(AssertionError(f"real gh reached: {path}")))
    monkeypatch.setattr(B, "_sleep", lambda s: None)
    monkeypatch.setattr(B, "_utcnow", lambda: dt.datetime(2026, 12, 13, 10, 5, tzinfo=UTC))


def _r7_world(root, monkeypatch, **bad):
    """A SYNTHETIC R7 run folder and ledger (statuses as recorded in the recovery section); pins re-pointed at the synthetic bytes."""
    r7 = root / W7.OUT_NAME
    store = r7 / "cal_h1" / "store"
    for sub in ("nbm/wheeler", "metar", "grids/nbm", "ledger"):
        (store / sub).mkdir(parents=True, exist_ok=True)
    (store / "nbm" / "wheeler" / "2026092912.json.gz").write_bytes(b"SYNTHETIC incomplete cycle")
    (store / "nbm" / "wheeler" / "2026092906.json.gz").write_bytes(b"SYNTHETIC complete cycle")
    (store / "metar" / "20260929.json.gz").write_bytes(b"SYNTHETIC metar")
    (store / "grids" / "nbm" / "wheeler.json").write_text("{}")
    (store / "ledger" / "ingest.jsonl").write_text("{}\n")
    (r7 / "pw").mkdir(parents=True)
    doc = {"schema": W7.STATIONS_SCHEMA, "protocolSha256": B.R7_SHA256, "stations": [{"id": i, "lat": 30.0, "lon": -85.0, "network": "AL_ASOS"} for i in B.PW2_IDS]}
    (r7 / "pw" / W7.STATIONS_FILE).write_text(json.dumps(doc))
    pw2_sha = B.sha256_file(str(r7 / "pw" / W7.STATIONS_FILE))
    plan = [dict(step=None, key=None, status=PRL.LEDGER_OPENED, result={"root": "synthetic"})]
    plan += [dict(step="select", key="select:pw", status=s) for s in (PRL.INPUTS_BOUND, PRL.STARTED, PRL.START_CONFIRMED)]
    plan.append(dict(step="select", key="select:pw", status=PRL.COMPLETED, counted=True, outputs={"stations": pw2_sha}))
    plan += [dict(step="fetch", key=k, status=PRL.COMPLETED) for k in B.R7_CAL_MONTHS if k != bad.get("drop_month")]
    if bad.get("pw_fetch"):
        plan.append(dict(step="fetch", key="fetch:pw:smoke", status=PRL.STARTED))
    while len(plan) < B.R7_LAST_SEQ - 1:
        plan.append(dict(step="fetch", key="fetch:cal_h1:2026-06", status=PRL.STARTED))
    plan.append(dict(step="fit", key="fit:cal_h1", status=PRL.COMPLETED if bad.get("fit_done") else PRL.ABORTED))
    lines, prev, ents = [], PRL.GENESIS, []
    for i, p in enumerate(plan, start=1):
        e = {f: None for f in PRL.FIELDS}
        e.update(p, seq=i, protocol_id=B.R7_PROTOCOL_ID, protocol_sha256=B.R7_SHA256, prev_entry_sha256=prev)
        lines.append(PRL._canon(e))
        ents.append(e)
        prev = PRL.sha256_bytes(lines[-1].encode())
    pinned_last = PRL.Ledger._entry_sha(ents[-1])
    if bad.get("grew"):
        e = {f: None for f in PRL.FIELDS}
        e.update(step="fit", key="fit:cal_h1", status=PRL.STARTED, seq=len(lines) + 1, protocol_id=B.R7_PROTOCOL_ID,
                 protocol_sha256=B.R7_SHA256, prev_entry_sha256=prev)
        lines.append(PRL._canon(e))
        prev = PRL.sha256_bytes(lines[-1].encode())
    if bad.get("edit"):
        lines[7] = lines[7].replace('"run":null', '"run":9')
    d = root / PRL.LEDGER_DIR
    d.mkdir(exist_ok=True)
    (d / f"{B.R7_PROTOCOL_ID}.jsonl").write_text("".join(l + "\n" for l in lines))
    head = {"protocol_id": B.R7_PROTOCOL_ID, "seq": len(lines), "entry_sha256": "f" * 64 if bad.get("bad_head") else prev}
    (d / f"{B.R7_PROTOCOL_ID}.head.json").write_text(PRL._canon(head) + "\n")
    sel = ents[4]
    monkeypatch.setattr(B, "R7_LAST_ENTRY_SHA256", pinned_last)
    monkeypatch.setattr(B, "PW2_SHA256", pw2_sha)
    monkeypatch.setattr(B, "R7_SELECT_ENTRY_SHA256", "0" * 64 if bad.get("tamper") else PRL.Ledger._entry_sha(sel))
    monkeypatch.setattr(B, "CAL_NBM_TREE", PRL.sha256_tree(store / "nbm"))
    monkeypatch.setattr(B, "CAL_METAR_TREE", PRL.sha256_tree(store / "metar"))
    return r7


@pytest.fixture
def home(tmp_path, monkeypatch):
    root = tmp_path / "Sector Research" / "wind-brain"
    out = root / B.OUT_NAME
    out.mkdir(parents=True)
    issue = Issue()
    monkeypatch.setattr(B, "_open_ledger", lambda forbid_under=(): PRL.Ledger(root, B.PROTOCOL_ID, B.REGISTERED_SHA256, forbid_under,
                                                                          result_steps=B.RESULT_STEPS, gh=issue))
    monkeypatch.setattr(B, "publish", lambda led, key, kind, text: issue.post(text) or "posted")
    assert B.main(["anchor", "--human-review-comment-id", "7700000001"]) == 0
    CURRENT.update(issue=issue, root=root)
    return out


# ------------------------------------------------------------------------------------------------------------------ protocol
VERBATIM = ("brainId", "gaps", "rubricItemsInformed", "ownerDirection", "labels", "neverReadAudit", "purpose", "versionTransferCaveat",
            "truth", "forecastRows", "methods", "scoring", "decision", "accounting")


def test_protocol_is_pinned_and_r7_rules_are_verbatim():
    proto, sha = B.load_protocol()
    r7, r7sha = W7.load_protocol()                                        # R7's file and runner pin are untouched
    assert sha == B.REGISTERED_SHA256 == open(B.PROTOCOL + ".sha256").read().split()[0] and r7sha == B.R7_SHA256
    assert proto["protocolId"] == B.PROTOCOL_ID and proto["supersedes"][0]["sha256"] == B.R7_SHA256
    for k in VERBATIM:
        assert proto[k] == r7[k], k
    assert proto["windows"]["PW"] == r7["windows"]["PW"]
    assert {k: v for k, v in proto["windows"]["CAL_H1"].items() if k != "source"} == {k: v for k, v in r7["windows"]["CAL_H1"].items() if k != "source"}
    assert {k: v for k, v in proto["pw2Stations"].items() if k not in ("reuse", "output")} == {k: v for k, v in r7["pw2Stations"].items() if k != "output"}
    assert proto["openDetailsDecided"][:len(r7["openDetailsDecided"])] == r7["openDetailsDecided"]
    for k in ("estimate", "monthAtATime"):
        r7["budget"].pop(k), proto["budget"].pop(k)
    assert proto["budget"] == r7["budget"]
    rb = proto["runBinding"]
    assert set(rb["resultSteps"]) == B.RESULT_STEPS and rb["keys"] == B.ledger_keys()
    pins = proto["recovery"]["pins"]
    assert (pins["pw2StationsSha256"], pins["r7SelectEntrySha256"], pins["calH1NbmTreeSha256"], pins["calH1MetarTreeSha256"]) == \
        (B.PW2_SHA256, B.R7_SELECT_ENTRY_SHA256, B.CAL_NBM_TREE, B.CAL_METAR_TREE)
    assert tuple(pins["pw2StationIds"]) == B.PW2_IDS and pins["r7FitStartComment"] == 7643352624 and tuple(pins["r7CalMonthsCompleted"]) == B.R7_CAL_MONTHS
    ev = proto["recovery"]["event"]
    assert "7643352624" in ev["fit"] and "2026092912" in ev["cause"] and "No PW2 value" in ev["noResult"]
    assert (W7.BOOT_N, W7.BOOT_SEED, W7.P_STAR) == (2000, 20261211, 0.15)


def test_out_folder_guard():
    assert B.guard_r7b_out("/x/wind-brain/wsw-2026-12-12-r7b")
    for bad in ("/x/wind-brain/wsw-2026-12-11-r7", "/x/wind-brain/wsw-2026-12-11-r7/wsw-2026-12-12-r7b",
                "/x/wsw-2026-11-25-r6/wsw-2026-12-12-r7b", "/x/wsw-2026-12-12-r8/wsw-2026-12-12-r7b", "/x/wind-brain/other"):
        with pytest.raises(B.Refused):
            B.guard_r7b_out(bad)


# ---------------------------------------------------------------------------------------------------------- recovery pins
def test_r7_record_checks(tmp_path, monkeypatch):
    root = tmp_path / "r"
    root.mkdir()
    _r7_world(root, monkeypatch)
    led = str(root / PRL.LEDGER_DIR / f"{B.R7_PROTOCOL_ID}.jsonl")
    assert B.check_r7_record(led)["r7CalMonthsCompleted"] == list(B.R7_CAL_MONTHS)
    for bad in ({"tamper": True}, {"drop_month": "fetch:cal_h1:2026-09"}, {"fit_done": True}, {"pw_fetch": True}, {"grew": True},
                {"edit": True}, {"bad_head": True}):
        r = tmp_path / f"r{len(str(bad))}{list(bad)[0]}"
        r.mkdir()
        _r7_world(r, monkeypatch, **bad)
        with pytest.raises(B.Refused):
            B.check_r7_record(str(r / PRL.LEDGER_DIR / f"{B.R7_PROTOCOL_ID}.jsonl"))


def test_adopt_copies_once_and_pins_the_sources(home, monkeypatch, capsys):
    root = CURRENT["root"]
    r7 = _r7_world(root, monkeypatch)
    out = str(home)
    assert B.main(["fit", "--out", out]) == 3 and "no counted adopt:r7" in capsys.readouterr().err
    src_nbm = PRL.sha256_tree(r7 / "cal_h1" / "store" / "nbm")
    assert B.main(["adopt", "--out", out, "--human-review-comment-id", "7700000001"]) == 0
    led = B._open_ledger()
    e = led.require("adopt", "adopt:r7")
    dst = home / "cal_h1" / "store"
    assert e["outputs"]["stations"] == B.PW2_SHA256 and e["outputs"]["nbm"] == B.CAL_NBM_TREE and e["outputs"]["metar"] == B.CAL_METAR_TREE
    assert (home / "pw" / W7.STATIONS_FILE).read_bytes() == (r7 / "pw" / W7.STATIONS_FILE).read_bytes()
    a, b = dst / "nbm" / "wheeler" / "2026092912.json.gz", r7 / "cal_h1" / "store" / "nbm" / "wheeler" / "2026092912.json.gz"
    assert os.stat(a).st_ino != os.stat(b).st_ino                       # a copy, never a hard link
    a.write_bytes(b"repaired")
    assert PRL.sha256_tree(r7 / "cal_h1" / "store" / "nbm") == src_nbm   # R7's store is untouched
    assert json.loads((home / B.ADOPT_FILE).read_text())["calH1Store"]["method"].startswith("copy")
    assert any(c["body"].startswith(f"Run result: {B.PROTOCOL_ID} adopt adopt:r7") for c in CURRENT["issue"].comments)
    assert B.main(["adopt", "--out", out, "--human-review-comment-id", "7700000001"]) == 3                          # one shot


def test_adopt_refuses_a_changed_source_before_writing_the_ledger(home, monkeypatch):
    r7 = _r7_world(CURRENT["root"], monkeypatch)
    (r7 / "cal_h1" / "store" / "metar" / "20260930.json.gz").write_bytes(b"x")
    n = len(B._open_ledger().entries())
    assert B.main(["adopt", "--out", str(home), "--human-review-comment-id", "7700000001"]) == 3
    assert len(B._open_ledger().entries()) == n and not (home / "cal_h1").exists()


# --------------------------------------------------------------------------------------------------- repair, retry, fit
def test_repair_retry_rule_and_fit_precondition(home, monkeypatch, capsys):
    pytest.importorskip("eccodes")   # the fit pre-check builds rows through the Wind runtime (CI architecture job has none)
    _r7_world(CURRENT["root"], monkeypatch)
    out = str(home)
    assert B.main(["adopt", "--out", out, "--human-review-comment-id", "7700000001"]) == 0
    calls = []
    monkeypatch.setattr(B, "do_fetch", lambda *a, **k: calls.append(a[2]) or {"cyclesFetched": 1, "budget": {"bytes": 0}})
    monkeypatch.setattr(B, "not_complete_keys", lambda root, pairs, cfg: ["nbm/wheeler/2026092912.json.gz"])
    assert B.main(["fit", "--out", out]) == 3 and "fetch:cal_h1:repair has not COMPLETED" in capsys.readouterr().err
    led = B._open_ledger()
    assert not [e for e in led.entries() if e["step"] == "fit"]          # refused before bind_inputs and begin
    args = ["fetch", "--window", "cal_h1", "--month", "repair", "--out", out, "--min-free-gb", "0"]
    for i in (1, 2):
        assert B.main(args) == 3 and f"retry {i} of 2" in capsys.readouterr().err
    assert not B.completed(led, "fetch:cal_h1:repair")
    assert B.main(args) == 0                                              # third run completes with the failures recorded
    fail = home / "cal_h1" / "fetch-failures-repair.json"
    e = B.completed(led, "fetch:cal_h1:repair")[0]
    assert e["outputs"]["failures"] == B.sha256_file(str(fail)) and json.loads(fail.read_text())["keys"] == ["nbm/wheeler/2026092912.json.gz"]
    assert len(calls) == 3 and all(len(p) == len(W7.all_pairs("cal_h1")) for p in calls)
    assert B.main(args) == 3                                              # completed: never again
    # fit now passes the ledger precondition; the store pre-check refuses the gappy store before the fit key is bound or begun
    monkeypatch.setattr(W7, "build_rows", lambda w, src, cfg=None: ([], {"missingCycles": 0, "incompleteCycles": 4}))
    assert B.main(["fit", "--out", out]) == 3 and "4 planned CAL+H1 cycles missing or incomplete" in capsys.readouterr().err
    assert not [e for e in led.entries() if e["step"] == "fit"]


def test_a_clean_repair_completes_at_once(home, monkeypatch):
    pytest.importorskip("eccodes")   # the fit pre-check builds rows through the Wind runtime (CI architecture job has none)
    _r7_world(CURRENT["root"], monkeypatch)
    assert B.main(["adopt", "--out", str(home), "--human-review-comment-id", "7700000001"]) == 0
    monkeypatch.setattr(B, "do_fetch", lambda *a, **k: {"budget": {"bytes": 0}})
    monkeypatch.setattr(B, "not_complete_keys", lambda root, pairs, cfg: [])
    assert B.main(["fetch", "--window", "cal_h1", "--month", "repair", "--out", str(home), "--min-free-gb", "0"]) == 0
    assert not (home / "cal_h1" / "fetch-failures-repair.json").exists()
    with pytest.raises(B.Refused):
        B.key_for("fetch", "cal_h1", "2026-09")                          # no CAL month keys in R7b


def test_pw_fetch_needs_the_counted_fit(home, monkeypatch, capsys):
    _r7_world(CURRENT["root"], monkeypatch)
    assert B.main(["adopt", "--out", str(home), "--human-review-comment-id", "7700000001"]) == 0
    assert B.main(["fetch", "--window", "pw", "--month", "smoke", "--out", str(home), "--min-free-gb", "0"]) == 3
    assert "no counted fit" in capsys.readouterr().err


def test_repair_fetches_only_missing_or_incomplete_cycles(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    pytest.importorskip("eccodes")
    _, ingest, _, _, store, _ = W7._runtime()
    d0 = dt.datetime(2026, 9, 29, 0, tzinfo=UTC)
    monkeypatch.setitem(W7.WSW.WINDOWS, "cal_h1", (d0, d0 + dt.timedelta(hours=12)))   # 00, 06, 12Z
    cfg = ingest.load_config(W7.WSW.LAKES_JSON)
    st = store.LocalStore(str(tmp_path / "cal_h1" / "store"))
    for h in (0, 6, 12):
        for lk in cfg["lakes"]:
            status = "partial" if (h == 12) else "complete"
            st.put_json(f"nbm/{lk}/{d0:%Y%m%d}{h:02d}.json.gz", {"status": status, "steps": [{"leadHours": l} for l in W7.LEADS]})
    pairs = W7.all_pairs("cal_h1")
    for d in W7.WSW.obs_days("cal_h1", pairs):
        st.put_json(f"metar/{d:%Y%m%d}.json.gz", {"observations": []})
    assert B.not_complete_keys(str(tmp_path / "cal_h1" / "store"), pairs, cfg) == [f"nbm/{lk}/2026092912.json.gz" for lk in cfg["lakes"]]
    seen = []
    monkeypatch.setattr(W7, "ingest_cycle", lambda s, c, t, leads, q: seen.append(t) or {"_qmd": {}})
    W7.do_fetch("cal_h1", str(tmp_path), pairs, W7.WSW.Budget(str(tmp_path / "b.json")), False, 0)
    assert seen == [d0 + dt.timedelta(hours=12)]                          # only the incomplete cycle is re-downloaded


# ------------------------------------------------------------------------------------------------------- review findings
def test_anchor_and_adopt_need_the_human_review_id(tmp_path, monkeypatch, capsys):
    root = tmp_path / "wind-brain"
    out = root / B.OUT_NAME
    out.mkdir(parents=True)
    issue = Issue()
    monkeypatch.setattr(B, "_open_ledger", lambda forbid_under=(): PRL.Ledger(root, B.PROTOCOL_ID, B.REGISTERED_SHA256, forbid_under,
                                                                          result_steps=B.RESULT_STEPS, gh=issue))
    monkeypatch.setattr(B, "publish", lambda led, key, kind, text: issue.post(text) or "posted")
    for bad in ([], ["--human-review-comment-id", "abc"], ["--human-review-comment-id", ""]):
        assert B.main(["anchor"] + bad) == 3 and "--human-review-comment-id" in capsys.readouterr().err
    assert not issue.comments
    assert B.main(["anchor", "--human-review-comment-id", "7700000001"]) == 0
    _r7_world(root, monkeypatch)
    assert B.main(["adopt", "--out", str(out)]) == 3 and "--human-review-comment-id" in capsys.readouterr().err
    assert not [e for e in B._open_ledger().entries() if e["step"] == "adopt"]
    assert B.main(["adopt", "--out", str(out), "--human-review-comment-id", "7700000002"]) == 0
    assert json.loads((out / B.ADOPT_FILE).read_text())["humanReviewCommentId"] == "7700000002"
    e = [e for e in B._open_ledger().entries() if e["step"] == "adopt" and e["status"] == PRL.STARTED][0]
    assert e["args"]["humanReviewCommentId"] == "7700000002"


def test_real_style_r7_tail_pin_and_growth(tmp_path, monkeypatch):
    root = tmp_path / "r"
    root.mkdir()
    _r7_world(root, monkeypatch)
    led = str(root / PRL.LEDGER_DIR / f"{B.R7_PROTOCOL_ID}.jsonl")
    assert len(B.read_r7_chain(led)) == B.R7_LAST_SEQ
    monkeypatch.setattr(B, "R7_LAST_ENTRY_SHA256", "1" * 64)
    with pytest.raises(B.Refused, match="grew or changed"):
        B.check_r7_record(led)


def test_first_repair_needs_the_store_as_adopted(home, monkeypatch, capsys):
    _r7_world(CURRENT["root"], monkeypatch)
    assert B.main(["adopt", "--out", str(home), "--human-review-comment-id", "7700000001"]) == 0
    (home / "cal_h1" / "store" / "nbm" / "wheeler" / "2026092906.json.gz").write_bytes(b"changed after adopt")
    monkeypatch.setattr(B, "do_fetch", lambda *a, **k: pytest.fail("fetched from a changed store"))
    args = ["fetch", "--window", "cal_h1", "--month", "repair", "--out", str(home), "--min-free-gb", "0"]
    assert B.main(args) == 3 and "differs from what adopt:r7 recorded" in capsys.readouterr().err
    assert not [e for e in B._open_ledger().entries() if e["step"] == "fetch"]


def test_fit_truth_gap_is_refused_before_the_key_is_spent(home, monkeypatch, capsys):
    pytest.importorskip("eccodes")   # the fit pre-check builds rows through the Wind runtime (CI architecture job has none)
    _r7_world(CURRENT["root"], monkeypatch)
    assert B.main(["adopt", "--out", str(home), "--human-review-comment-id", "7700000001"]) == 0
    monkeypatch.setattr(B, "do_fetch", lambda *a, **k: {"budget": {"bytes": 0}})
    monkeypatch.setattr(B, "not_complete_keys", lambda root, pairs, cfg: [])
    assert B.main(["fetch", "--window", "cal_h1", "--month", "repair", "--out", str(home), "--min-free-gb", "0"]) == 0
    monkeypatch.setattr(W7, "build_rows", lambda w, src, cfg=None: ([], {"missingCycles": 0, "incompleteCycles": 0,
                                                                         "missingObsDays": ["2026-09-29"], "plannedRows": 10}))
    assert B.main(["fit", "--out", str(home)]) == 3 and "truth gap" in capsys.readouterr().err
    assert not [e for e in B._open_ledger().entries() if e["step"] == "fit"]
