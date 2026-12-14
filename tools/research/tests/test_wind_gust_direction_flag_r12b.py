"""Tests for tools/research/wind_gust_direction_flag_r12b.py (protocol WSW-2026-12-14-R12b, the recovery of R12).
No test reaches GitHub or the network: #51 is a fake issue and every store, ledger, station file, row and observation below is
invented (SYNTHETIC). Fake clocks are in 2099. Tests that need numpy or eccodes skip without them (the CI foundation job has neither)."""
import datetime as dt
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import protocol_run_ledger as PRL  # noqa: E402
import wind_gust_direction_flag as W7  # noqa: E402
import wind_gust_direction_flag_r7b as W7B  # noqa: E402
import wind_gust_direction_flag_r12 as R12  # noqa: E402
import wind_gust_direction_flag_r12b as R  # noqa: E402
import wind_strong_wind as WSW  # noqa: E402
import test_wind_gust_direction_flag as T7  # noqa: E402  (R7's synthetic rows, reused)

UTC = dt.timezone.utc
NOW = dt.datetime(2099, 1, 5, 10, 5, tzinfo=UTC)
ISSUE_PATH = "repos/Sector-Bowfishing/Sector_Ops/issues/51/comments?per_page=100"
SERVED = {"qmdProbServed": True}
CURRENT = {}
REVIEW = "7713800001"                                    # a SYNTHETIC #51 human review comment id
REAL_GH = PRL._gh_api                                    # captured before the no_network fixture replaces it
REAL_PUBLISH = R.publish
HTTP_503 = ("gh api " + ISSUE_PATH + " failed (exit 1): gh: No server is currently available to service your request. "
            "Sorry about that. Please try resubmitting your request and contact us if the problem persists. (HTTP 503)")


class Issue:
    """A fake Sector_Ops #51 behind `gh api --paginate`."""

    def __init__(self):
        self.comments, self.next_id = [], 1000
        self.clock = dt.datetime(2000, 1, 1, tzinfo=UTC)
        self.fail, self.reads = 0, 0                     # fail: the next n reads raise gh's HTTP 503 refusal

    def post(self, body):
        self.clock += dt.timedelta(minutes=1)
        t = self.clock.strftime("%Y-%m-%dT%H:%M:%SZ")
        self.comments.append({"id": self.next_id, "created_at": t, "updated_at": t, "body": body, "user": {"login": "mini"},
                              "html_url": f"https://example.invalid/51#issuecomment-{self.next_id}"})
        self.next_id += 1

    def __call__(self, path):
        assert path == ISSUE_PATH, path
        self.reads += 1
        if self.fail:
            self.fail -= 1
            raise PRL.LedgerRefusal(HTTP_503)
        pages = [self.comments[i:i + 3] for i in range(0, len(self.comments), 3)] or [[]]
        return "".join(json.dumps(p) for p in pages)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.delenv(PRL.ENV_ROOT, raising=False)
    monkeypatch.setattr(PRL, "_gh_api", lambda path: (_ for _ in ()).throw(AssertionError(f"real gh reached: {path}")))
    monkeypatch.setattr(R, "_sleep", lambda s: None)
    monkeypatch.setattr(R, "_utcnow", lambda: NOW)
    monkeypatch.setattr(W7, "do_fetch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network reached")))


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "Sector Research" / "wind-brain"
    (r / R.OUT_NAME).mkdir(parents=True)
    return r


@pytest.fixture
def home(root, monkeypatch):
    issue = Issue()
    monkeypatch.setattr(R, "_open_ledger", lambda forbid_under=(): PRL.Ledger(root, R.PROTOCOL_ID, R.REGISTERED_SHA256, forbid_under,
                                                                          result_steps=R.RESULT_STEPS, gh=issue))
    monkeypatch.setattr(R, "publish", lambda led, key, kind, text: issue.post(text) or "posted")
    assert R.main(["anchor", "--human-review-comment-id", REVIEW]) == 0
    CURRENT.update(issue=issue, root=root)
    return root / R.OUT_NAME


# --------------------------------------------------------------------------------------------------------------- fixtures
def _r7b_ledger(root, **bad):
    """A SYNTHETIC R7b ledger with R7b's recorded statuses (adopt counted, repair COMPLETED, fit started then refused)."""
    plan = [dict(step=None, key=None, status=PRL.LEDGER_OPENED, result={"root": "synthetic"})]
    plan += [dict(step="adopt", key="adopt:r7", status=s) for s in (PRL.INPUTS_BOUND, PRL.STARTED, PRL.START_CONFIRMED)]
    plan += [dict(step="adopt", key="adopt:r7", status=PRL.COMPLETED, counted=True), dict(step="adopt", key="adopt:r7", status=PRL.RESULT_CONFIRMED)]
    plan += [dict(step="fetch", key="fetch:cal_h1:repair", status=s) for s in (PRL.STARTED, PRL.ABORTED, PRL.STARTED, PRL.COMPLETED)]
    plan += [dict(step="fit", key="fit:cal_h1", status=s) for s in (PRL.INPUTS_BOUND, PRL.STARTED, PRL.START_CONFIRMED)]
    plan.append(dict(step="fit", key="fit:cal_h1", status=PRL.COMPLETED if bad.get("fit_done") else PRL.ABORTED,
                     reason="Refused: REFUSED: 2338 CAL+H1 direction pairs < 5000; D-BC not fitted"))
    if bad.get("pw_fetch"):
        plan.append(dict(step="fetch", key="fetch:pw:smoke", status=PRL.STARTED))
    lines, prev = [], PRL.GENESIS
    for i, p in enumerate(plan, start=1):
        e = {f: None for f in PRL.FIELDS}
        e.update(p, seq=i, protocol_id=R.R7B_PROTOCOL_ID, protocol_sha256=R.R7B_SHA256, prev_entry_sha256=prev)
        lines.append(PRL._canon(e))
        prev = PRL.sha256_bytes(lines[-1].encode())
    if bad.get("edit"):
        lines[3] = lines[3].replace('"run":null', '"run":9')
    d = root / PRL.LEDGER_DIR
    d.mkdir(exist_ok=True)
    (d / f"{R.R7B_PROTOCOL_ID}.jsonl").write_text("".join(l + "\n" for l in lines))
    (d / f"{R.R7B_PROTOCOL_ID}.head.json").write_text(PRL._canon({"protocol_id": R.R7B_PROTOCOL_ID, "seq": len(lines), "entry_sha256": prev}) + "\n")


def _r12_ledger(root, **bad):
    """A SYNTHETIC R12 ledger with R12's recorded statuses (anchored; fit bound, started, aborted on a 503, started, refused)."""
    plan = [dict(step=None, key=None, status=PRL.LEDGER_OPENED, result={"root": "synthetic"})]
    plan += [dict(step="fit", key="fit:cal_h1", status=PRL.INPUTS_BOUND), dict(step="fit", key="fit:cal_h1", status=PRL.STARTED, run=1),
             dict(step="fit", key="fit:cal_h1", status=PRL.ABORTED, run=1, reason="LedgerRefusal: gh api ... (HTTP 503)"),
             dict(step="fit", key="fit:cal_h1", status=PRL.STARTED, run=2),
             dict(step="fit", key="fit:cal_h1", status=PRL.ABORTED, run=2, reason="Refused: REFUSED: a different pending start text")]
    if bad.get("fit_done"):
        plan += [dict(step="fit", key="fit:cal_h1", status=PRL.STARTED, run=3), dict(step="fit", key="fit:cal_h1", status=PRL.COMPLETED, run=3)]
    if bad.get("outputs"):
        plan += [dict(step="fit", key="fit:cal_h1", status=PRL.STARTED, run=3), dict(step="fit", key="fit:cal_h1", status=PRL.OUTPUTS_RECORDED, run=3)]
    if bad.get("pw_fetch"):
        plan.append(dict(step="fetch", key="fetch:pw:smoke", status=PRL.STARTED, run=1))
    if bad.get("rows"):
        plan.append(dict(step="rows", key="rows:pw", status=PRL.STARTED, run=1))
    lines, prev = [], PRL.GENESIS
    for i, p in enumerate(plan, start=1):
        e = {f: None for f in PRL.FIELDS}
        e.update(p, seq=i, protocol_id=R.R12_PROTOCOL_ID, protocol_sha256=R.R12_SHA256, prev_entry_sha256=prev)
        lines.append(PRL._canon(e))
        prev = PRL.sha256_bytes(lines[-1].encode())
    if bad.get("edit"):
        lines[2] = lines[2].replace('"run":1', '"run":9')
    d = root / PRL.LEDGER_DIR
    d.mkdir(exist_ok=True)
    (d / f"{R.R12_PROTOCOL_ID}.jsonl").write_text("".join(l + "\n" for l in lines))
    (d / f"{R.R12_PROTOCOL_ID}.head.json").write_text(PRL._canon({"protocol_id": R.R12_PROTOCOL_ID, "seq": len(lines), "entry_sha256": prev}) + "\n")


def _world(root, monkeypatch, **bad):
    """SYNTHETIC R7b run folder at the fixed paths (opaque store files, a PW2 document with invented coordinates); pins re-pointed."""
    store = root / R.CAL_STORE_REL
    for sub in ("nbm/wheeler", "metar", "grids/nbm", "ledger"):
        (store / sub).mkdir(parents=True, exist_ok=True)
    (store / "nbm" / "wheeler" / "2026092912.json.gz").write_bytes(b"SYNTHETIC repaired cycle")
    (store / "metar" / "20260929.json.gz").write_bytes(b"SYNTHETIC metar")
    (store / "grids" / "nbm" / "wheeler.json").write_text("{}")
    (store / "ledger" / "ingest.jsonl").write_text("{}\n")
    pw2 = root / R.PW2_REL
    pw2.parent.mkdir(parents=True, exist_ok=True)
    doc = {"schema": W7.STATIONS_SCHEMA, "protocolSha256": R.R7_SHA256,
           "stations": [{"id": s, "network": "AL_ASOS", "lat": 31.0 + 0.4 * i, "lon": -86.0} for i, s in enumerate(R.PW2_IDS)]}
    pw2.write_text(json.dumps(doc))
    monkeypatch.setattr(R, "CAL_STORE_TREE_SHA256", PRL.sha256_tree(store))
    monkeypatch.setattr(R, "PW2_SHA256", R.sha256_file(str(pw2)))
    _r7b_ledger(root, **bad)
    _r12_ledger(root)
    return store, pw2


def _cal_rows(n_dir: int, n_gust_only: int):
    """SYNTHETIC CAL+H1 rows: n_dir direction-eligible rows (both speeds 5 m/s, forecast 20 deg clockwise of the observation) and
    n_gust_only rows with speeds below 2.6 m/s. Every row has a forecast gust and an observation, so all are gust pairs."""
    rows, t0 = [], dt.datetime(2026, 6, 1, tzinfo=UTC)
    for i in range(n_dir + n_gust_only):
        t = t0 + dt.timedelta(minutes=i)
        d = i < n_dir
        rows.append({"station": WSW.STATION_IDS[i % 8], "lead": 1, "init": f"{t:%Y-%m-%dT%H:%M:%SZ}",
                     "valid": f"{t + dt.timedelta(hours=1):%Y-%m-%dT%H:%M:%SZ}", "obsSpeed": 5.0 if d else 1.0, "obsDir": float(170 + i % 21),
                     "obsGust": None, "fcSpeed": 5.0 if d else 1.0, "fcDir": float(190 + i % 21), "fcGust": 4.0 + (i % 50) / 10})
    return rows


def _cal_acc(rows, **kw):
    a = T7._acc(rows)
    a.update(kw)
    return a


def _fit(gqm=True, dbc=True, bias=30.0, qm=T7.UP3):
    return {"gqm": dict(qm, status=R.FITTED) if gqm else {"status": R.NOT_FITTED, "n": 4999, "minimumRows": 5000, "reason": "4999 < 5000"},
            "dbc": {"status": R.FITTED, "biasDeg": bias, "n": 2338} if dbc else {"status": R.NOT_FITTED, "n": 999, "minimumRows": 1000,
                                                                                "reason": "999 < 1000"}}


def _fit_args(out, review=REVIEW):
    return ["fit", "--out", str(out)] + (["--human-review-comment-id", review] if review is not None else [])


def _fetch(month, home, *extra):
    return ["fetch", "--window", "pw", "--month", month, "--out", str(home), "--min-free-gb", "0", *extra]


def _fitted(home, monkeypatch, n_dir=1200):
    """Counted, confirmed fit:cal_h1 on SYNTHETIC rows (the store read is monkeypatched; the binding is real)."""
    _world(CURRENT["root"], monkeypatch)
    rows = _cal_rows(n_dir, 5000)
    monkeypatch.setattr(R, "build_rows", lambda w, src, cfg=None: ([dict(r) for r in rows], _cal_acc(rows)))
    assert R.main(_fit_args(home)) == 0
    return R._open_ledger().require("fit", "fit:cal_h1")["outputs"]["fit"]


# ------------------------------------------------------------------------------------------------------------------ protocol
REPLACED = {"protocolId", "supersedes", "relatedProtocols", "status", "preRegisteredAt", "preRegisteredBy", "runnerChangesNeeded"}
ADDED = {"coordinatorDirectionR12b", "readingRule", "recovery", "changesFromR12"}
SUBSTITUTED = (("scoring", "uncertainty"), ("outputsAndAdmission", "writes"), ("runBinding", "module"), ("runBinding", "anchor"),
               ("runBinding", "guards"), ("openDetailsDecided", 4))


def _back_to_r12(text):
    """Undo R12b's identity substitutions (and the added R12 folder) in one substituted value."""
    for a, b in (("R10, R11 or R12 run folders; R12's wsw-2026-12-14-r12 was never created)", "R10 or R11 run folders)"),
                 ("/R11/R12 run folder (", "/R11 run folder ("), (", wsw-2026-12-14-r12)", ")"), ("WSW-2026-12-14-R12b", "WSW-2026-12-14-R12"),
                 ("wsw-2026-12-14-r12b", "wsw-2026-12-14-r12"), ("20261217", "20261216")):
        text = text.replace(a, b)
    return text


def test_protocol_is_pinned_and_r12s_rules_are_word_for_word_except_the_listed_changes():
    proto, sha = R.load_protocol()
    side = open(R.PROTOCOL + ".sha256").read().split()
    assert sha == R.REGISTERED_SHA256 == side[0] and side[1] == os.path.basename(R.PROTOCOL)
    r12, r12sha = R12.load_protocol()                                     # R12's file and pin are untouched
    assert r12sha == R.R12_SHA256 == R12.REGISTERED_SHA256 and R.R12_PROTOCOL_ID == R12.PROTOCOL_ID == r12["protocolId"]
    assert proto["protocolId"] == R.PROTOCOL_ID == "WSW-2026-12-14-R12b" and proto["status"] == "PRE-REGISTERED"
    assert set(proto) == set(r12) | ADDED
    for k in set(r12) - REPLACED - {"scoring", "outputsAndAdmission", "runBinding", "openDetailsDecided", "dataExaminedBeforeRegistration",
                                    "neverReadAudit"}:
        assert proto[k] == r12[k], k                                      # word for word
    back = json.loads(json.dumps(proto))
    for sec, k in SUBSTITUTED:
        assert back[sec][k] != r12[sec][k]
        back[sec][k] = _back_to_r12(back[sec][k])
        assert back[sec][k] == r12[sec][k], (sec, k)
    added_rb = {"humanReview", "r12Ledger", "stalePendingStart", "transientGitHubErrors"}
    assert set(back["runBinding"]) == set(r12["runBinding"]) | added_rb
    for k in added_rb:
        back["runBinding"].pop(k)
    back["dataExaminedBeforeRegistration"].pop("r12bSession")
    back["neverReadAudit"].pop("r12bAddendum")
    for k in ("scoring", "outputsAndAdmission", "runBinding", "openDetailsDecided", "dataExaminedBeforeRegistration", "neverReadAudit"):
        assert back[k] == r12[k], k
    # identity values in the text match the runner
    assert f"seed {R.BOOT_SEED}" in proto["scoring"]["uncertainty"] and (R.BOOT_N, R.BOOT_SEED) == (2000, 20261217)
    rb = proto["runBinding"]
    assert f"'{R.PROTOCOL_ID}'" in rb["module"] and f"Run anchor: {R.PROTOCOL_ID} " in rb["anchor"]
    assert all(x in rb["guards"] for x in R.FOREIGN_RUN_FOLDERS | {R.OUT_NAME}) and R.R12_OUT_NAME in proto["outputsAndAdmission"]["writes"]
    assert set(rb["resultSteps"]) == R.RESULT_STEPS and rb["keys"] == R.ledger_keys()
    assert proto["calH1Binding"]["store"]["treeSha256"] == R.CAL_STORE_TREE_SHA256 and proto["calH1Binding"]["pw2Stations"]["sha256"] == R.PW2_SHA256
    m = proto["methods"]
    assert m["partD"]["D-BC"]["fit"]["minimumRows"] == R.DBC_MIN_ROWS == R12.DBC_MIN_ROWS == 1000
    assert m["partG"]["G-QM"]["fit"]["minimumRows"] == R.GQM_MIN_ROWS == 5000
    # the recovery
    assert proto["supersedes"][0]["protocolId"] == R.R12_PROTOCOL_ID and proto["supersedes"][0]["sha256"] == R.R12_SHA256
    assert proto["relatedProtocols"][0]["protocolId"] == R.R12_PROTOCOL_ID and proto["relatedProtocols"][1:] == r12["relatedProtocols"]
    rec = json.dumps(proto["recovery"])
    for x in ("7713779471", "7713751056", "0faff054aa0ee990dfbf5a905a346eef4572d863dc46199c7693c412de89eccf", "HTTP 503",
              "outside this repository"):
        assert x in rec, x
    assert "Michael" in rb["humanReview"] and "--human-review-comment-id" in rb["humanReview"] and "does not read" in rb["humanReview"]
    assert R.R12_SHA256 in rb["r12Ledger"] and "set-aside" in rb["stalePendingStart"] and "20 s and 40 s" in rb["transientGitHubErrors"]
    assert R.TRANSIENT_DELAYS == (20, 40)
    assert "wind_gust_direction_flag_r12b.py" in proto["runnerChangesNeeded"][0] and [c["item"] for c in proto["changesFromR12"]] == [1, 2, 3, 4, 5]
    with pytest.raises(R.Refused):
        R.load_protocol(R12.PROTOCOL)


def test_r12s_runner_and_constants_are_kept():
    """R12b's runner is R12's with the listed changes: every frozen rule constant is R12's."""
    for name in ("RESULT_STEPS", "WINDOWS", "FETCH_MONTHS", "FETCH_RETRIES", "LABELS", "BOOT_N", "GQM_MIN_ROWS", "DBC_MIN_ROWS",
                 "BUSY_FROM_MINUTE", "H2_PATH_MARKERS", "WAIT_SECONDS", "WAIT_LIMIT_SECONDS", "R7B_OUT_NAME", "CAL_STORE_REL",
                 "CAL_STORE_TREE_SHA256", "PW2_REL", "PW2_SHA256", "PW2_IDS", "R7_SHA256", "R7B_PROTOCOL_ID", "R7B_SHA256", "IDENTITY_QM"):
        assert getattr(R, name) == getattr(R12, name), name
    assert R.CYCLES_FAILED.pattern == R12.CYCLES_FAILED.pattern
    assert R.FOREIGN_RUN_FOLDERS == R12.FOREIGN_RUN_FOLDERS | {R12.OUT_NAME} and R.OUT_NAME == R12.OUT_NAME + "b"
    assert R.BOOT_SEED == 20261217 != R12.BOOT_SEED


def test_changed_protocol_is_refused(tmp_path):
    p = tmp_path / "x.protocol.json"
    p.write_bytes(open(R.PROTOCOL, "rb").read() + b" ")
    with pytest.raises(R.Refused):
        R.load_protocol(str(p))


def test_r6_r7_r7b_are_untouched_and_reused():
    assert (W7.PROTOCOL_ID, W7.BOOT_SEED, W7.MIN_FIT_ROWS, W7.P_STAR) == ("WSW-2026-12-11-R7", 20261211, 5000, 0.15)
    assert W7B.PROTOCOL_ID == "WSW-2026-12-12-R7b" and R.WINDOWS == W7.WINDOWS and R.WINDOW_LABEL == W7.WINDOW_LABEL
    assert R.guard_smoke is W7B.guard_smoke and R.guard_projection is W7.guard_projection and R.FETCH_RETRIES == 2


def test_import_stays_offline():
    code = ("import sys; sys.path.insert(0, %r); import wind_gust_direction_flag_r12b; "
            "assert not {'numpy', 'eccodes', 'sector_wind'} & set(sys.modules)") % os.path.dirname(HERE)
    subprocess.run([sys.executable, "-c", code], check=True)


# ---------------------------------------------------------------------------------------------- keys and no CAL fetch
def test_keys_and_plan_have_no_cal_fetch_select_or_adopt():
    assert R.ledger_keys() == {"fit": ["fit:cal_h1"], "fetch": ["fetch:pw:smoke", "fetch:pw:2025-01", "fetch:pw:2025-02", "fetch:pw:2025-03",
                                                               "fetch:pw:2025-04", "fetch:pw:2025-05"], "rows": ["rows:pw"], "score": ["score:pw"]}
    for bad in (lambda: R.key_for("fetch", "cal_h1", "2026-05"), lambda: R.key_for("fetch", "cal_h1", "repair"), lambda: R.key_for("select", "pw"),
                lambda: R.key_for("adopt", "r7"), lambda: R.month_pairs("cal_h1", "2026-05"), lambda: R.store_root("/x", "cal_h1"),
                lambda: R.plan("cal_h1"), lambda: R.do_fetch("cal_h1", "/x", [], None, False, 0, cfg={"stations": {}}),
                lambda: R.key_for("fetch", "pw", "2025-06")):
        with pytest.raises(R.Refused):
            bad()
    p = R.plan("pw")
    assert p["initLeadPairs"] == 2900 and p["plannedRows"] == 23200


def test_no_cal_fetch_command(home, monkeypatch, capsys):
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: pytest.fail("fetched"))
    for month in ("2026-05", "repair"):
        assert R.main(["fetch", "--window", "cal_h1", "--month", month, "--out", str(home), "--min-free-gb", "0"]) == 3
        assert "no CAL+H1 fetch" in capsys.readouterr().err
    assert not [e for e in R._open_ledger().entries() if e["step"] == "fetch"]
    with pytest.raises(SystemExit):
        R.main(["adopt", "--out", str(home)])                             # no adopt or select command exists
    with pytest.raises(SystemExit):
        R.main(["select", "--window", "pw", "--out", str(home)])


# ------------------------------------------------------------------------------------------------ change 1: D-BC minimum
def test_dbc_minimum_boundary_999_and_1000():
    rows = _cal_rows(999, 5000 - 999)
    f = R.fit_methods(rows, _cal_acc(rows))
    assert f["dbc"]["status"] == R.NOT_FITTED and f["dbc"]["n"] == 999 and "999 CAL+H1 direction pairs < 1000" in f["dbc"]["reason"]
    assert "biasDeg" not in f["dbc"] and f["gqm"]["status"] == R.FITTED and f["gqm"]["n"] == 5000      # G-QM still proceeds
    rows = _cal_rows(1000, 5000 - 1000)
    f = R.fit_methods(rows, _cal_acc(rows))
    assert f["dbc"]["status"] == R.FITTED and f["dbc"]["n"] == 1000 and f["dbc"]["minimumRows"] == 1000
    assert f["dbc"]["biasDeg"] == pytest.approx(20.0) and f["gqm"]["status"] == R.FITTED


def test_gqm_minimum_is_still_5000_and_independent_of_dbc():
    rows = _cal_rows(1000, 3999)                                          # 4999 gust pairs
    f = R.fit_methods(rows, _cal_acc(rows))
    assert f["gqm"]["status"] == R.NOT_FITTED and f["gqm"]["n"] == 4999 and "knots" not in f["gqm"]
    assert f["dbc"]["status"] == R.FITTED                                 # D-BC still proceeds
    rows = _cal_rows(10, 10)
    f = R.fit_methods(rows, _cal_acc(rows))
    assert f["gqm"]["status"] == f["dbc"]["status"] == R.NOT_FITTED      # both below: recorded, not refused
    with pytest.raises(R.Refused):                                        # R7 refused the whole fit here
        W7.fit_from_rows(_cal_rows(999, 4001), _cal_acc(_cal_rows(999, 4001)))


def test_the_zero_gap_rule_still_refuses_the_whole_fit():
    rows = _cal_rows(1000, 4000)
    for kw in ({"incompleteCycles": 1}, {"missingCycles": 2}, {"missingObsDays": ["2026-09-29"]}, {"obsMissing": len(rows)}):
        with pytest.raises(R.Refused):
            R.fit_methods(rows, _cal_acc(rows, **kw))
    bad = _cal_rows(1000, 4000)
    bad[0]["valid"] = "2026-10-07T01:00:00Z"                             # a fit row reaching H2
    with pytest.raises(R.Refused):
        R.fit_methods(bad, _cal_acc(bad))


def test_gqm_proceeds_when_dbc_is_not_fitted():
    rows = T7._g_rows() + T7._f_rows()
    both = R.score(rows, _fit(), T7._acc(rows), SERVED, boot_n=200)
    nod = R.score(rows, _fit(dbc=False), T7._acc(rows), SERVED, boot_n=200)
    assert nod["G"]["outcome"] == both["G"]["outcome"] == "SUPPORTED" and nod["G"]["metrics"] == both["G"]["metrics"]
    assert nod["F"] == both["F"] and nod["bootstrap"]["G"] == both["bootstrap"]["G"] and nod["bootstrap"]["F"] == both["bootstrap"]["F"]
    assert nod["D"]["outcome"] == "NOT_FITTED" and nod["D"]["metrics"]["D-BC"]["status"] == "NOT_FITTED" and "D0" in nod["D"]["metrics"]
    assert nod["outcome"]["D"]["D-BC"] == "NOT_FITTED" and nod["outcome"]["D"]["rubricDim2Credit"]["D-BC"] is None
    assert nod["bootstrap"]["D"] == {"status": "NOT_FITTED"} and nod["fitStatus"] == {"G-QM": "FITTED", "D-BC": "NOT_FITTED"}
    assert nod["bootstrap"]["seed"] == R.BOOT_SEED == 20261217 and R12.BOOT_SEED == 20261216


def test_dbc_proceeds_when_gqm_is_not_fitted_and_not_fitted_comes_first():
    rows = []
    for s in ("S1", "S2", "S3"):
        for d in range(1, 31):
            for h in range(12):
                rows.append(T7._row(station=s, day=d, hour=h, obs_dir=(355.0 + 7 * h) % 360, fc_dir=(25.0 + 7 * h) % 360))
    res = R.score(rows, _fit(gqm=False, bias=30.0), T7._acc(rows), SERVED, boot_n=100)
    assert res["D"]["outcome"] == "SUPPORTED" and res["G"]["outcome"] == "NOT_FITTED" and res["G"]["metrics"]["G-QM"]["status"] == "NOT_FITTED"
    assert res["outcome"]["G"]["rubricDim3Gate"]["G-QM"] is None and res["outcome"]["G"]["rubricDim3Gate"]["G0"] is not None
    gap = R.score(rows, _fit(gqm=False, dbc=False), T7._acc(rows, missingCycles=1), SERVED, boot_n=20)
    assert gap["G"]["outcome"] == gap["D"]["outcome"] == "NOT_FITTED" and gap["F"]["outcome"] == "INCOMPLETE"
    assert R.score(rows, _fit(), T7._acc(rows, missingCycles=1), SERVED, boot_n=20)["D"]["outcome"] == "INCOMPLETE"


def test_r7_score_is_unchanged_when_both_methods_are_fitted():
    rows = T7._g_rows(n_days=8) + T7._f_rows()
    a = R.score(rows, _fit(), T7._acc(rows), SERVED, boot_n=60)
    with R._patched(W7, bootstrap=lambda sc, f, n=60, seed=R.BOOT_SEED: R._W7_BOOTSTRAP(sc, f, n, R.BOOT_SEED)):
        b = W7.score(rows, {"gqm": T7.UP3, "dbc": {"biasDeg": 30.0}}, T7._acc(rows), SERVED, 60)
    a.pop("fitStatus")
    assert a == b and W7.bootstrap is R._W7_BOOTSTRAP                      # R7's module is restored after scoring


# --------------------------------------------------------------------------------------------- change 2: the bound store
def test_binding_verifies_and_a_changed_byte_refuses(root, monkeypatch):
    store, pw2 = _world(root, monkeypatch)
    h = R.verify_binding(str(root))
    assert h["calH1Store"] == R.CAL_STORE_TREE_SHA256 and h["pw2Stations"] == R.PW2_SHA256 and h["lakes.json"] == WSW.LAKES_JSON_SHA256
    doc, cfg = R.read_pw2(str(root))
    assert tuple(cfg["stations"]) == R.PW2_IDS and cfg["version"].startswith(R.PROTOCOL_ID)
    (store / "metar" / "20260930.json.gz").write_bytes(b"x")
    with pytest.raises(R.Refused, match="not the frozen"):
        R.verify_binding(str(root))
    os.remove(store / "metar" / "20260930.json.gz")
    pw2.write_text(pw2.read_text() + " ")
    with pytest.raises(R.Refused, match="not the frozen"):
        R.verify_binding(str(root))
    with pytest.raises(R.Refused):
        R.read_pw2(str(root))


def test_the_real_frozen_hashes_refuse_synthetic_inputs(root, monkeypatch):
    _world(root, monkeypatch)
    monkeypatch.setattr(R, "CAL_STORE_TREE_SHA256", "76a18fce131b4f21706c6d507a1bf3d5ce625d37f73420f45184778bc7e70e62")
    with pytest.raises(R.Refused):
        R.verify_binding(str(root))


def test_pw2_document_must_be_r7s_counted_selection(root, monkeypatch):
    _, pw2 = _world(root, monkeypatch)
    for change in ({"protocolSha256": R.R7B_SHA256}, {"schema": "other"}):
        doc = json.loads(pw2.read_text())
        doc.update(change)
        pw2.write_text(json.dumps(doc))
        monkeypatch.setattr(R, "PW2_SHA256", R.sha256_file(str(pw2)))
        with pytest.raises(R.Refused, match="not R7's counted selection"):
            R.read_pw2(str(root))
        _world(root, monkeypatch)


def test_symlinks_are_refused_even_with_a_matching_hash(root, monkeypatch, tmp_path):
    store, pw2 = _world(root, monkeypatch)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "x.json.gz").write_bytes(b"SYNTHETIC")
    os.symlink(elsewhere, store / "nbm" / "linked")
    monkeypatch.setattr(R, "CAL_STORE_TREE_SHA256", PRL.sha256_tree(store))      # the tree hash does not follow the link
    with pytest.raises(R.Refused, match="symlink"):
        R.verify_binding(str(root))
    os.remove(store / "nbm" / "linked")
    real = tmp_path / "pw2.json"
    real.write_bytes(pw2.read_bytes())
    os.remove(pw2)
    os.symlink(real, pw2)
    with pytest.raises(R.Refused):
        R.verify_binding(str(root))
    with pytest.raises(R.Refused, match="symlink"):
        R.read_pw2(str(root))
    with pytest.raises(R.Refused, match="symlink"):
        R.refuse_symlinks(str(pw2), "x")


def test_bound_inputs_must_be_inside_r7bs_folder(root, monkeypatch, tmp_path):
    _world(root, monkeypatch)
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.setattr(R, "CAL_STORE_REL", "../../other")
    with pytest.raises(R.Refused, match="not inside R7b's run folder"):
        R.bound_paths(str(root))
    monkeypatch.setattr(R, "CAL_STORE_REL", "h2-backfill/wsw-2026-12-12-r7b/cal_h1/store")
    with pytest.raises(R.Refused, match="H2"):
        R.bound_paths(str(root))


def test_r7b_ledger_must_show_no_fit_and_no_pw_fetch(tmp_path):
    for i, (bad, ok) in enumerate((({}, True), ({"fit_done": True}, False), ({"pw_fetch": True}, False), ({"edit": True}, False))):
        r = tmp_path / f"r{i}"
        r.mkdir()
        _r7b_ledger(r, **bad)
        if ok:
            assert R.check_r7b_record(str(r))["r7bEntries"] == 14
        else:
            with pytest.raises(R.Refused):
                R.check_r7b_record(str(r))


def test_fit_refuses_a_hash_mismatch_before_reading_or_beginning(home, monkeypatch, capsys):
    _world(CURRENT["root"], monkeypatch)
    monkeypatch.setattr(R, "CAL_STORE_TREE_SHA256", "0" * 64)
    monkeypatch.setattr(R, "build_rows", lambda *a, **k: pytest.fail("read before verifying"))
    assert R.main(_fit_args(home)) == 3 and "not the frozen" in capsys.readouterr().err
    assert not [e for e in R._open_ledger().entries() if e["step"] == "fit"]


def test_fit_zero_gap_precheck_does_not_spend_the_key(home, monkeypatch, capsys):
    _world(CURRENT["root"], monkeypatch)
    rows = _cal_rows(1000, 4000)
    monkeypatch.setattr(R, "build_rows", lambda w, src, cfg=None: (rows, _cal_acc(rows, incompleteCycles=4)))
    assert R.main(_fit_args(home)) == 3 and "fit key is not spent" in capsys.readouterr().err
    assert not [e for e in R._open_ledger().entries() if e["step"] == "fit"]


def test_fit_is_a_counted_one_shot_step_with_independent_methods(home, monkeypatch, capsys):
    fsha = _fitted(home, monkeypatch, n_dir=1000)
    led = R._open_ledger()
    e = led.require("fit", "fit:cal_h1")
    fit = json.loads((home / R.FIT_FILE).read_text())
    assert R.sha256_file(str(home / R.FIT_FILE)) == fsha and fit["protocolSha256"] == R.REGISTERED_SHA256
    assert fit["dbc"]["status"] == fit["gqm"]["status"] == R.FITTED and fit["minimumRows"] == {"G-QM": 5000, "D-BC": 1000}
    assert "runNumber" not in fit and "frozenAt" not in fit and fit["bindings"]["calH1Store"] == R.CAL_STORE_TREE_SHA256
    assert e["result"]["D-BC"]["status"] == "FITTED" and e["result"]["G-QM"]["n"] == 6000 and e["result"]["runNumber"] == 1
    bound = [x for x in led.entries() if x["status"] == PRL.INPUTS_BOUND][0]["inputs"]
    assert bound["calH1Store"] == R.CAL_STORE_TREE_SHA256 and bound["pw2Stations"] == R.PW2_SHA256 and "r7bRunner" in bound
    assert any(c["body"].startswith(f"Run result: {R.PROTOCOL_ID} fit fit:cal_h1") for c in CURRENT["issue"].comments)
    assert R.main(_fit_args(home)) == 3                      # one shot


def test_fit_with_dbc_not_fitted_is_counted_and_pw_steps_still_run(home, monkeypatch, capsys):
    _fitted(home, monkeypatch, n_dir=999)
    fit = json.loads((home / R.FIT_FILE).read_text())
    assert fit["dbc"]["status"] == R.NOT_FITTED and fit["gqm"]["status"] == R.FITTED
    assert R._open_ledger().require("fit", "fit:cal_h1")["counted"] is True


def test_a_bound_input_changed_during_the_read_refuses_and_aborts_fit(home, monkeypatch, capsys):
    store, _ = _world(CURRENT["root"], monkeypatch)
    rows = _cal_rows(1000, 4000)
    calls = []

    def mutating(w, src, cfg=None):
        calls.append(1)
        if len(calls) == 2:                                               # the compute read (the first is the pre-check)
            (store / "metar" / "20260930.json.gz").write_bytes(b"x")
        return rows, _cal_acc(rows)
    monkeypatch.setattr(R, "build_rows", mutating)
    assert R.main(_fit_args(home)) == 3 and "changed while it was read" in capsys.readouterr().err
    assert [e["status"] for e in R._open_ledger().entries() if e["step"] == "fit"][-1] == PRL.ABORTED
    assert not (home / R.FIT_FILE).exists()


# ---------------------------------------------------------------------------------------------- change 4: retry-safe outputs
def test_fit_retry_after_a_failed_write_accepts_the_identical_file(root, monkeypatch):
    _world(root, monkeypatch)
    out = root / R.OUT_NAME
    rows = _cal_rows(1000, 4000)
    monkeypatch.setattr(R, "build_rows", lambda w, src, cfg=None: ([dict(r) for r in rows], _cal_acc(rows)))
    h = R.verify_binding(str(root))
    real = R.write_or_same

    def flaky(path, body):
        real(path, body)
        raise OSError("disk hiccup after writing")
    monkeypatch.setattr(R, "write_or_same", flaky)
    with pytest.raises(OSError):
        R.compute_fit(str(root), str(out), h, "a" * 64, 1, REVIEW)
    monkeypatch.setattr(R, "write_or_same", real)
    first = (out / R.FIT_FILE).read_bytes()
    outputs, summary = R.compute_fit(str(root), str(out), h, "a" * 64, 2, REVIEW)  # identical leftover accepted
    assert (out / R.FIT_FILE).read_bytes() == first and summary["runNumber"] == 2
    (out / R.FIT_FILE).write_bytes(first + b" ")
    with pytest.raises(R.Refused, match="different content"):
        R.compute_fit(str(root), str(out), h, "a" * 64, 3, REVIEW)


def test_rows_retry_after_a_mid_write_exception_accepts_identical_files(root, monkeypatch):
    out = root / R.OUT_NAME
    sroot = out / "pw" / "store"
    sroot.mkdir(parents=True)
    rows = T7._g_rows(n_days=3)
    monkeypatch.setattr(R, "build_rows", lambda w, r, cfg=None: ([dict(x) for x in rows], T7._acc(rows)))
    real, n = R.write_or_same, []

    def flaky(path, body):
        n.append(path)
        if len(n) == 2:
            raise OSError("interrupted between the two writes")
        return real(path, body)
    monkeypatch.setattr(R, "write_or_same", flaky)
    with pytest.raises(OSError):
        R.compute_rows(str(sroot), str(out), {}, 1)
    assert (out / "pw" / "rows.jsonl").exists() and not (out / "pw" / "accounting.json").exists()
    monkeypatch.setattr(R, "write_or_same", real)
    outputs, summary = R.compute_rows(str(sroot), str(out), {}, 2)
    assert set(outputs) == {"rows", "accounting"} and summary["runNumber"] == 2


# ------------------------------------------------------------------------------------------- change 3: PW fetch and retries
def test_pw_fetch_needs_the_counted_confirmed_fit(home, monkeypatch, capsys):
    _world(CURRENT["root"], monkeypatch)
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: pytest.fail("fetched"))
    assert R.main(_fetch("smoke", home)) == 3 and "no counted fit" in capsys.readouterr().err
    fsha = _fitted(home, monkeypatch)
    assert R.main(_fetch("smoke", home, "--fit-sha", "0" * 64)) == 3 and "not the counted fit" in capsys.readouterr().err
    monkeypatch.setattr(R, "guard_fit_sha", lambda led, out, given: ({}, fsha))
    monkeypatch.setattr(R, "_open_ledger", _without_confirmation(R._open_ledger))
    assert R.main(_fetch("smoke", home, "--fit-sha", fsha)) == 3 and "confirm-result --step fit --window cal_h1" in capsys.readouterr().err


def _without_confirmation(opener):
    def open_(forbid_under=()):
        led = opener(forbid_under)
        real = led.entries
        led.entries = lambda: [e for e in real() if e["status"] != PRL.RESULT_CONFIRMED]
        return led
    return open_


def _smoke(home, monkeypatch, fsha, proj=1):
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: {"nbmBytes": 1, "metarBytes": 1, "metarDaysFetched": 1})
    monkeypatch.setattr(R, "smoke_document", lambda st, cfg, pairs, res, psha: {"qmdProbServed": True, "projectedWindowBytes": proj})
    monkeypatch.setattr(R, "not_complete_keys", lambda *a: pytest.fail("smoke uses no retry rule"))
    assert R.main(_fetch("smoke", home, "--fit-sha", fsha)) == 0


def test_monthly_fetch_needs_the_smoke_and_its_projection(home, monkeypatch, capsys):
    fsha = _fitted(home, monkeypatch)
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: pytest.fail("fetched"))
    assert R.main(_fetch("2025-01", home, "--fit-sha", fsha)) == 3 and "fetch:pw:smoke has not completed" in capsys.readouterr().err
    _smoke(home, monkeypatch, fsha, proj=W7.SMOKE_STOP_BYTES + 1)
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: pytest.fail("fetched above the stop"))
    assert R.main(_fetch("2025-01", home, "--fit-sha", fsha)) == 3 and "smoke projection" in capsys.readouterr().err
    assert R.main(_fetch("smoke", home, "--fit-sha", fsha)) == 3       # the smoke result is never overwritten


def test_pw_retry_rule_counts_only_cycles_failed(home, monkeypatch, capsys):
    fsha = _fitted(home, monkeypatch)
    _smoke(home, monkeypatch, fsha)
    calls = []
    mode = {"raise": None}

    def fake(*a, **k):
        calls.append(1)
        if mode["raise"]:
            raise mode["raise"]
        return {"cyclesFetched": 1, "budget": {"bytes": 0}}
    monkeypatch.setattr(R, "do_fetch", fake)
    monkeypatch.setattr(R, "not_complete_keys", lambda root, pairs, cfg: ["nbm/pw-RNC/2025010212.json.gz"])
    args = _fetch("2025-01", home, "--fit-sha", fsha)
    assert R.main(args) == 3 and "retry 1 of 2" in capsys.readouterr().err
    mode["raise"] = RuntimeError("network down")                          # an exception exit: aborted, never counted
    with pytest.raises(RuntimeError):
        R.main(args)
    mode["raise"] = WSW.BudgetExceeded("REFUSED: 3 cycles failed; re-run")   # even a guard whose text mimics the rule
    assert R.main(args) == 3
    mode["raise"] = None
    assert R.main(args) == 3 and "retry 2 of 2" in capsys.readouterr().err
    led = R._open_ledger()
    aborted = [e["reason"] for e in led.entries() if e["key"] == "fetch:pw:2025-01" and e["status"] == PRL.ABORTED]
    assert len(aborted) == 4 and sum(bool(R.CYCLES_FAILED.match(r)) for r in aborted) == 2
    assert not R.completed(led, "fetch:pw:2025-01")
    assert R.main(args) == 0                                              # the third counted run completes with its failures
    fail = home / "pw" / "fetch-failures-2025-01.json"
    e = R.completed(led, "fetch:pw:2025-01")[0]
    assert e["outputs"]["failures"] == R.sha256_file(str(fail)) and json.loads(fail.read_text())["keys"] == ["nbm/pw-RNC/2025010212.json.gz"]
    assert R.main(args) == 3 and len(calls) == 5                           # completed: never again


def test_a_clean_month_completes_at_once_and_do_fetch_uses_the_pw2_config(home, monkeypatch):
    fsha = _fitted(home, monkeypatch)
    _smoke(home, monkeypatch, fsha)
    seen = {}
    monkeypatch.setattr(R, "do_fetch", lambda w, out, pairs, budget, q, mfg, cfg=None: seen.update(w=w, cfg=cfg, q=q, n=len(pairs)) or {})
    monkeypatch.setattr(R, "not_complete_keys", lambda root, pairs, cfg: [])
    assert R.main(_fetch("2025-02", home, "--fit-sha", fsha)) == 0
    assert seen["w"] == "pw" and tuple(seen["cfg"]["stations"]) == R.PW2_IDS and seen["q"] is True and seen["n"] == len(W7.month_pairs("pw", "2025-02"))
    assert not (home / "pw" / "fetch-failures-2025-02.json").exists()


def test_do_fetch_runs_r7s_fetch_under_r12bs_id(monkeypatch):
    seen = {}

    def fake(window, out, pairs, budget, q, mfg, opener, cfg):
        seen.update(w=window, pid=W7.PROTOCOL_ID, cfg=cfg)
        return {}
    monkeypatch.setattr(W7, "do_fetch", fake)
    R.do_fetch("pw", "/x", [], None, True, 0, cfg={"stations": {}})
    assert seen == {"w": "pw", "pid": R.PROTOCOL_ID, "cfg": {"stations": {}}} and W7.PROTOCOL_ID == "WSW-2026-12-11-R7"
    with pytest.raises(R.Refused):
        R.do_fetch("pw", "/x", [], None, True, 0)


# ------------------------------------------------------------------------------------------------- rows and score (CLI)
def _all_fetched(home, monkeypatch, fsha, smoke=True):
    if smoke:
        _smoke(home, monkeypatch, fsha)
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: {})
    monkeypatch.setattr(R, "not_complete_keys", lambda root, pairs, cfg: [])
    for m in R.FETCH_MONTHS["pw"][1:]:
        assert R.main(_fetch(m, home, "--fit-sha", fsha)) == 0
    for sub in ("nbm", "metar", "grids"):
        (home / "pw" / "store" / sub).mkdir(parents=True, exist_ok=True)
        (home / "pw" / "store" / sub / "x").write_bytes(b"SYNTHETIC")


def test_rows_needs_every_fetch_key_then_score_runs_r7s_rules(home, monkeypatch, capsys):
    fsha = _fitted(home, monkeypatch, n_dir=999)                          # D-BC NOT_FITTED, G-QM FITTED
    _smoke(home, monkeypatch, fsha)
    assert R.main(["rows", "--window", "pw", "--out", str(home), "--fit-sha", fsha]) == 3 and "not COMPLETED" in capsys.readouterr().err
    _all_fetched(home, monkeypatch, fsha, smoke=False)
    rows = T7._g_rows() + T7._f_rows()
    monkeypatch.setattr(R, "build_rows", lambda w, src, cfg=None: ([dict(r) for r in rows], T7._acc(rows)))
    assert R.main(["score", "--window", "pw", "--out", str(home), "--fit-sha", fsha]) == 3     # rows not counted yet
    assert R.main(["rows", "--window", "pw", "--out", str(home), "--fit-sha", fsha]) == 0
    assert R.main(["score", "--window", "pw", "--out", str(home), "--fit-sha", fsha]) == 0
    res = json.loads((home / "pw" / R.RESULT_FILE).read_text())
    assert res["D"]["outcome"] == "NOT_FITTED" and res["fitStatus"]["D-BC"] == "NOT_FITTED" and res["bootstrap"]["seed"] == 20261217
    assert res["G"]["outcome"] in ("SUPPORTED", "NOT_SUPPORTED") and res["bootstrap"]["D"] == {"status": "NOT_FITTED"}   # G-QM scored
    assert res["code"]["r7RunnerSha256"] == R.sha256_file(W7.__file__) and res["protocolId"] == R.PROTOCOL_ID
    assert R.main(["score", "--window", "pw", "--out", str(home), "--fit-sha", fsha]) == 3     # one shot


def test_score_refuses_changed_rows_and_needs_confirmed_rows(home, monkeypatch, capsys):
    fsha = _fitted(home, monkeypatch)
    _all_fetched(home, monkeypatch, fsha)
    rows = T7._g_rows(n_days=3)
    monkeypatch.setattr(R, "build_rows", lambda w, src, cfg=None: ([dict(r) for r in rows], T7._acc(rows)))
    assert R.main(["rows", "--window", "pw", "--out", str(home), "--fit-sha", fsha]) == 0
    assert R.main(_fetch("2025-01", home, "--fit-sha", fsha)) == 3         # no fetch once rows has begun
    p = home / "pw" / "rows.jsonl"
    p.write_bytes(p.read_bytes() + b"\n")
    assert R.main(["score", "--window", "pw", "--out", str(home), "--fit-sha", fsha]) == 3 and "differs" in capsys.readouterr().err
    p.write_bytes(p.read_bytes()[:-1])
    monkeypatch.setattr(R, "_open_ledger", _without_confirmation(R._open_ledger))
    assert R.main(["score", "--window", "pw", "--out", str(home), "--fit-sha", fsha]) == 3
    assert "confirm-result --step fit" in capsys.readouterr().err


# ------------------------------------------------------------------------------------------------------------------ guards
def test_busy_minute_refuses_a_fetch_before_anything_else(home, monkeypatch, capsys):
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: pytest.fail("fetched"))
    for minute in (36, 40, 59):
        monkeypatch.setattr(R, "_utcnow", lambda m=minute: NOW.replace(minute=m))
        assert R.main(_fetch("smoke", home)) == 3 and f":{minute}" in capsys.readouterr().err
    monkeypatch.setattr(R, "_utcnow", lambda: NOW.replace(minute=35))
    assert R.main(_fetch("smoke", home)) == 3 and "minute :" not in capsys.readouterr().err


def test_clock_earlier_than_the_ledger_refuses(home, monkeypatch, capsys):
    _world(CURRENT["root"], monkeypatch)
    monkeypatch.setattr(R, "_utcnow", lambda: dt.datetime(2000, 1, 1, tzinfo=UTC))
    assert R.main(_fit_args(home)) == 3 and "earlier than the newest ledger entry" in capsys.readouterr().err


def test_out_folder_must_be_r12bs_own_and_r12s_folder_is_refused():
    assert R.guard_r12b_out("/x/wind-brain/wsw-2026-12-14-r12b")
    for bad in ("/x/wind-brain/wsw-2026-12-14-r12", "/x/wsw-2026-12-14-r12/wsw-2026-12-14-r12b",
                "/x/wind-brain/wsw-2026-12-12-r7b", "/x/wind-brain/wsw-2026-12-11-r7", "/x/wind-brain/wsw-2026-12-12-r11",
                "/x/wsw-2026-12-12-r7b/wsw-2026-12-14-r12b", "/x/wsw-2026-12-11-r7/wsw-2026-12-14-r12b", "/x/wsw-2026-11-25-r6/wsw-2026-12-14-r12b",
                "/x/wsw-2026-12-12-r8/wsw-2026-12-14-r12b", "/x/wsw-2026-12-12-r9/wsw-2026-12-14-r12b", "/x/wsw-2026-12-12-r10/wsw-2026-12-14-r12b",
                "/x/wsw-2026-12-12-r11/wsw-2026-12-14-r12b", "/x/h2-backfill-2026-11-01/wsw-2026-12-14-r12b", "/x/wind-brain/other"):
        with pytest.raises(R.Refused):
            R.guard_r12b_out(bad)
    assert "wsw-2026-12-14-r12" in R.FOREIGN_RUN_FOLDERS and R.OUT_NAME not in R.FOREIGN_RUN_FOLDERS


def test_cli_out_guard_refuses_foreign_folders(home, capsys):
    root = CURRENT["root"]
    for name in ("wsw-2026-12-12-r7b", "wsw-2026-12-11-r7", "wsw-2026-12-14-r12"):
        (root / name).mkdir(exist_ok=True)
        assert R.main(_fit_args(root / name)) == 3 and "--out must be" in capsys.readouterr().err


def test_h2_is_never_planned_or_read():
    assert all(t + dt.timedelta(hours=l) < WSW.H2_START for t, l in W7.all_pairs("cal_h1"))
    assert "h2" not in R.WINDOWS and "h2" not in json.dumps(R.ledger_keys())
    with pytest.raises(R.Refused):
        R._guard_not_h2("/x/validation/FROZEN_2026/store")


# ------------------------------------------------------------------------------------------ review of #299: before-begin checks
def _started(step):
    return [e for e in R._open_ledger().entries() if e["step"] == step and e["status"] == PRL.STARTED]


def test_fetch_refuses_a_symlinked_pw_folder_or_store_before_begin(home, monkeypatch, capsys, tmp_path):
    fsha = _fitted(home, monkeypatch)
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: pytest.fail("fetched through a symlink"))
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "store").mkdir(parents=True)
    os.symlink(elsewhere, home / "pw")                                    # <out>/pw itself
    assert R.main(_fetch("smoke", home, "--fit-sha", fsha)) == 3 and "symlink" in capsys.readouterr().err
    os.remove(home / "pw")
    (home / "pw").mkdir()
    os.symlink(elsewhere / "store", home / "pw" / "store")                # the store under it
    assert R.main(_fetch("smoke", home, "--fit-sha", fsha)) == 3 and "symlink" in capsys.readouterr().err
    os.remove(home / "pw" / "store")
    (home / "pw" / "store" / "nbm").mkdir(parents=True)
    os.symlink(elsewhere, home / "pw" / "store" / "nbm" / "x")            # anywhere below
    assert R.main(_fetch("smoke", home, "--fit-sha", fsha)) == 3 and "symlink" in capsys.readouterr().err
    assert not [e for e in R._open_ledger().entries() if e["step"] == "fetch"]


def test_pw_store_must_resolve_under_out(tmp_path, monkeypatch):
    out = tmp_path / R.OUT_NAME
    out.mkdir()
    assert R.guard_pw_store(str(out)) == os.path.join(str(out), "pw", "store")
    monkeypatch.setattr(R, "store_root", lambda o, w: str(tmp_path / "other" / "store"))
    with pytest.raises(R.Refused, match="outside --out"):
        R.guard_pw_store(str(out))


@pytest.mark.parametrize("breaker", ["fit_row_in_h2", "fit_qm", "circular_mean_bias", "existing_fit_file"])
def test_every_deterministic_fit_refusal_comes_before_begin(home, monkeypatch, capsys, breaker):
    _world(CURRENT["root"], monkeypatch)
    rows = _cal_rows(1000, 4000)
    if breaker == "fit_row_in_h2":
        rows[0]["valid"] = "2026-10-07T01:00:00Z"
    elif breaker == "fit_qm":
        monkeypatch.setattr(WSW, "fit_qm", lambda pairs: (_ for _ in ()).throw(R.Refused("REFUSED: synthetic fit_qm refusal")))
    elif breaker == "circular_mean_bias":
        monkeypatch.setattr(W7, "circular_mean_bias", lambda pairs: 1 / 0)
    else:
        (home / R.FIT_FILE).write_text("{}")
    monkeypatch.setattr(R, "build_rows", lambda w, src, cfg=None: ([dict(r) for r in rows], _cal_acc(rows)))
    assert R.main(_fit_args(home)) == 3 and "fit not begun" in capsys.readouterr().err
    assert not [e for e in R._open_ledger().entries() if e["step"] == "fit"]    # nothing bound, nothing STARTED


def test_fit_file_records_the_code_identity(home, monkeypatch):
    _fitted(home, monkeypatch)
    code = json.loads((home / R.FIT_FILE).read_text())["code"]
    assert code["windRuntime"] == PRL.sha256_tree(os.path.join(W7.WIND_RUNTIME, "sector_wind")) and "gitCommit" in code
    assert code["runnerSha256"] == R.sha256_file(R.__file__) and code["r7RunnerSha256"] == R.sha256_file(W7.__file__)


def test_rows_refuses_leftovers_or_a_missing_store_before_begin(home, monkeypatch, capsys):
    fsha = _fitted(home, monkeypatch)
    _all_fetched(home, monkeypatch, fsha)
    monkeypatch.setattr(R, "build_rows", lambda *a, **k: pytest.fail("rows read before the checks"))
    (home / "pw" / "accounting.json").write_text("{}")
    assert R.main(["rows", "--window", "pw", "--out", str(home), "--fit-sha", fsha]) == 3 and "rows not begun" in capsys.readouterr().err
    os.remove(home / "pw" / "accounting.json")
    import shutil
    shutil.rmtree(home / "pw" / "store")
    assert R.main(["rows", "--window", "pw", "--out", str(home), "--fit-sha", fsha]) == 3 and "missing" in capsys.readouterr().err
    assert not _started("rows") and not [e for e in R._open_ledger().entries() if e["step"] == "rows"]


def test_score_refuses_a_leftover_result_or_a_bad_fit_before_begin(home, monkeypatch, capsys):
    fsha = _fitted(home, monkeypatch)
    _all_fetched(home, monkeypatch, fsha)
    rows = T7._g_rows(n_days=3)
    monkeypatch.setattr(R, "build_rows", lambda w, src, cfg=None: ([dict(r) for r in rows], T7._acc(rows)))
    assert R.main(["rows", "--window", "pw", "--out", str(home), "--fit-sha", fsha]) == 0
    monkeypatch.setattr(R, "score", lambda *a, **k: pytest.fail("scored before the checks"))
    (home / "pw" / R.RESULT_FILE).write_text("{}")
    assert R.main(["score", "--window", "pw", "--out", str(home), "--fit-sha", fsha]) == 3 and "score not begun" in capsys.readouterr().err
    os.remove(home / "pw" / R.RESULT_FILE)
    real = R.guard_fit_sha
    monkeypatch.setattr(R, "guard_fit_sha", lambda led, out, given: (dict(real(led, out, given)[0], dbc={"biasDeg": 1.0}), fsha))
    assert R.main(["score", "--window", "pw", "--out", str(home), "--fit-sha", fsha]) == 3 and "no dbc status" in capsys.readouterr().err
    assert not [e for e in R._open_ledger().entries() if e["step"] == "score"]


# ------------------------------------------------------------------------------------------- R12b: human review (as R7b)
def test_anchor_and_fit_need_the_human_review_comment_id(home, monkeypatch, capsys):
    for bad in (None, "", "abc", "12x", "1" * 21):
        assert R.main(["anchor"] + (["--human-review-comment-id", bad] if bad is not None else [])) == 3
        assert "--human-review-comment-id" in capsys.readouterr().err
    _world(CURRENT["root"], monkeypatch)
    monkeypatch.setattr(R, "build_rows", lambda *a, **k: pytest.fail("read before the review check"))
    for bad in (None, "not-digits"):
        assert R.main(_fit_args(home, bad)) == 3 and "--human-review-comment-id" in capsys.readouterr().err
    assert not [e for e in R._open_ledger().entries() if e["step"] == "fit"]
    assert R.check_human_review(" 7713800001 ") == "7713800001"


def test_fit_records_the_human_review_id_in_its_args_and_output(home, monkeypatch):
    fsha = _fitted(home, monkeypatch)
    led = R._open_ledger()
    st = [e for e in led.entries() if e["step"] == "fit" and e["status"] == PRL.STARTED][0]
    assert st["args"]["humanReviewCommentId"] == REVIEW and st["args"]["r12"]["r12Entries"] == 6 and st["args"]["r7b"]["r7bEntries"] == 14
    fit = json.loads((home / R.FIT_FILE).read_text())
    assert fit["humanReviewCommentId"] == REVIEW and fit["recoveryOf"] == {"protocolId": R.R12_PROTOCOL_ID, "protocolSha256": R.R12_SHA256}
    assert led.require("fit", "fit:cal_h1")["result"]["humanReviewCommentId"] == REVIEW and fsha


# ------------------------------------------------------------------------------------------------ R12b: R12's ledger
def test_r12_ledger_must_show_no_fit_result_and_no_pw_entry(tmp_path):
    for i, (bad, ok) in enumerate((({}, True), ({"fit_done": True}, False), ({"outputs": True}, False), ({"pw_fetch": True}, False),
                                   ({"rows": True}, False), ({"edit": True}, False))):
        r = tmp_path / f"r{i}"
        r.mkdir()
        _r12_ledger(r, **bad)
        if ok:
            got = R.check_r12_record(str(r))
            assert got["r12Entries"] == 6 and len(got["r12LastEntrySha256"]) == 64
        else:
            with pytest.raises(R.Refused):
                R.check_r12_record(str(r))
    empty = tmp_path / "none"
    (empty / PRL.LEDGER_DIR).mkdir(parents=True)
    with pytest.raises(R.Refused, match="missing"):
        R.check_r12_record(str(empty))
    r = tmp_path / "r0"
    p = r / PRL.LEDGER_DIR / f"{R.R12_PROTOCOL_ID}.jsonl"
    p.write_text(p.read_text().replace(R.R12_SHA256, R.R7B_SHA256))      # another protocol's sha refuses
    with pytest.raises(R.Refused):
        R.check_r12_record(str(r))


def test_fit_refuses_before_begin_when_r12s_ledger_holds_a_fit_result(home, monkeypatch, capsys):
    _world(CURRENT["root"], monkeypatch)
    _r12_ledger(CURRENT["root"], fit_done=True)
    monkeypatch.setattr(R, "build_rows", lambda *a, **k: pytest.fail("read before the R12 check"))
    assert R.main(_fit_args(home)) == 3 and "R12's ledger holds a fit result" in capsys.readouterr().err
    assert not [e for e in R._open_ledger().entries() if e["step"] == "fit"]


# ---------------------------------------------------------------------------------- R12b: a stale pending start text
def _real_publish_then(issue, post_start=True):
    """The runner's own publish (writes the pending file), followed by the operator posting it once (if post_start)."""
    def pub(led, key, kind, text):
        p = REAL_PUBLISH(led, key, kind, text)
        if kind != "start" or post_start:
            issue.post(open(p).read())
        return p
    return pub


def _r12_style_abort(home, monkeypatch):
    """Reproduce R12's attempt 1: the start text is written to the pending folder, every #51 read then fails with HTTP 503 until the
    wait limit, and the attempt is aborted. R12 left the text in the pending folder (set_aside disabled here to reproduce that)."""
    issue = CURRENT["issue"]
    _world(CURRENT["root"], monkeypatch)
    rows = _cal_rows(1200, 5000)
    monkeypatch.setattr(R, "build_rows", lambda w, src, cfg=None: ([dict(r) for r in rows], _cal_acc(rows)))
    monkeypatch.setattr(R, "publish", _real_publish_then(issue, post_start=False))
    real_set_aside = R.set_aside
    monkeypatch.setattr(R, "set_aside", lambda *a, **k: None)
    monkeypatch.setattr(R, "WAIT_LIMIT_SECONDS", 60)
    real_await = R.await_listed

    def failing(confirm, limit=60):
        issue.fail = 10 ** 6
        try:
            return real_await(confirm, limit)
        finally:
            issue.fail = 0
    monkeypatch.setattr(R, "await_listed", failing)
    assert R.main(_fit_args(home)) == 3
    monkeypatch.setattr(R, "await_listed", real_await)
    monkeypatch.setattr(R, "set_aside", real_set_aside)
    led = R._open_ledger()
    fit = [e for e in led.entries() if e["step"] == "fit"]
    assert [e["status"] for e in fit] == [PRL.INPUTS_BOUND, PRL.STARTED, PRL.ABORTED] and "HTTP 503" in fit[-1]["reason"]
    p = R.pending_path(led, "fit:cal_h1", "start")
    text = open(p).read()
    assert text.startswith(f"Run start: {R.PROTOCOL_ID} fit fit:cal_h1 {PRL.Ledger._entry_sha(fit[1])}")
    return issue, p, text


def test_a_stale_start_text_not_on_51_is_set_aside_replaced_and_recorded(home, monkeypatch, capsys):
    issue, p, old = _r12_style_abort(home, monkeypatch)
    assert not issue.comments[1:]                                         # only the anchor is on #51: the stale text was never posted
    monkeypatch.setattr(R, "publish", _real_publish_then(issue))
    assert R.main(_fit_args(home)) == 0
    led = R._open_ledger()
    st = [e for e in led.entries() if e["step"] == "fit" and e["status"] == PRL.STARTED]
    assert [e["run"] for e in st] == [1, 2]
    rec = st[1]["args"]["stalePendingStart"]
    assert rec["abortedRun"] == 1 and rec["startHash"] == PRL.Ledger._entry_sha(st[0]) and rec["textSha256"] == R.sha256_bytes(old.encode())
    assert led.require("fit", "fit:cal_h1")["counted"] is True and led.require("fit", "fit:cal_h1")["run"] == 2
    kept = os.path.join(os.path.dirname(p), "set-aside", os.path.basename(p) + ".run1")
    assert open(kept).read() == old                                       # kept, never deleted, and no longer a '*.md' text to post
    starts = [c["body"].split("\n")[0] for c in issue.comments if c["body"].startswith("Run start:")]
    assert starts == [f"Run start: {R.PROTOCOL_ID} fit fit:cal_h1 {PRL.Ledger._entry_sha(st[1])}"]
    assert "set aside" in capsys.readouterr().out


def test_a_stale_start_text_already_on_51_refuses_before_begin(home, monkeypatch, capsys):
    issue, p, old = _r12_style_abort(home, monkeypatch)
    issue.post(old)                                                        # R12's event: a helper posts the aborted attempt's text
    monkeypatch.setattr(R, "publish", _real_publish_then(issue))
    assert R.main(_fit_args(home)) == 3
    err = capsys.readouterr().err
    assert "already lists 1 `Run start:" in err and "terminal" in err and "Nothing was begun" in err
    led = R._open_ledger()
    assert [e["status"] for e in led.entries() if e["step"] == "fit"] == [PRL.INPUTS_BOUND, PRL.STARTED, PRL.ABORTED]   # no new attempt
    assert open(p).read() == old                                          # left in place for review


def test_any_listed_start_refuses_and_a_foreign_pending_text_refuses(home, monkeypatch, capsys):
    issue, p, old = _r12_style_abort(home, monkeypatch)
    led = R._open_ledger()
    with open(p, "w") as fh:                                              # a text that is no start of this ledger
        fh.write(f"Run start: {R.PROTOCOL_ID} fit fit:cal_h1 {'e' * 64}\n")
    with pytest.raises(R.Refused, match="no STARTED entry"):
        R.check_start_slot(led, "fit", "fit:cal_h1")
    with open(p, "w") as fh:
        fh.write(f"Run start: {R.R12_PROTOCOL_ID} fit fit:cal_h1 {'e' * 64}\n")
    with pytest.raises(R.Refused, match="is not a Run start text"):
        R.check_start_slot(led, "fit", "fit:cal_h1")
    os.remove(p)
    assert R.check_start_slot(led, "fit", "fit:cal_h1") is None          # nothing pending, nothing listed
    issue.post(f"Run start: {R.PROTOCOL_ID} fit fit:cal_h1 {'d' * 64}\n")  # any listed start: a new attempt would be a REPEAT
    with pytest.raises(R.Refused, match="REPEAT"):
        R.check_start_slot(led, "fit", "fit:cal_h1")


def test_an_aborted_attempt_sets_its_own_start_text_aside(home, monkeypatch, capsys):
    issue = CURRENT["issue"]
    _world(CURRENT["root"], monkeypatch)
    rows = _cal_rows(1200, 5000)
    monkeypatch.setattr(R, "build_rows", lambda w, src, cfg=None: ([dict(r) for r in rows], _cal_acc(rows)))
    monkeypatch.setattr(R, "publish", _real_publish_then(issue, post_start=False))
    monkeypatch.setattr(R, "await_listed", lambda confirm, limit=0: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        R.main(_fit_args(home))
    led = R._open_ledger()
    p = R.pending_path(led, "fit:cal_h1", "start")
    assert not os.path.exists(p) and os.path.exists(os.path.join(os.path.dirname(p), "set-aside", os.path.basename(p) + ".run1"))
    assert "set aside" in capsys.readouterr().err


# ----------------------------------------------------------------------------------------- R12b: transient GitHub errors
def test_ledger_gh_failures_are_classified_from_the_real_refusal_text(monkeypatch):
    class Run:
        def __init__(self, code, err):
            self.returncode, self.stderr, self.stdout = code, err, ""

    def refusal(code, err):
        monkeypatch.setattr(PRL.subprocess, "run", lambda *a, **k: Run(code, err))
        with pytest.raises(PRL.LedgerRefusal) as e:
            REAL_GH(ISSUE_PATH)
        return e.value
    for err in ("gh: No server is currently available to service your request. (HTTP 503)", "HTTP 502: Bad Gateway",
                "error connecting to api.github.com", "Post \"https://api.github.com\": dial tcp: lookup api.github.com: no such host",
                "read: connection reset by peer", "unexpected EOF"):
        assert R.is_transient(refusal(1, err)), err
    for err in ("HTTP 404: Not Found", "HTTP 401: Bad credentials", "HTTP 403: Resource not accessible", "HTTP 422"):
        assert not R.is_transient(refusal(1, err)), err

    def timeout(*a, **k):
        raise PRL.subprocess.TimeoutExpired("gh", 120)
    monkeypatch.setattr(PRL.subprocess, "run", timeout)
    with pytest.raises(PRL.LedgerRefusal) as e:
        REAL_GH(ISSUE_PATH)
    assert R.is_transient(e.value)

    def missing(*a, **k):
        raise FileNotFoundError(2, "No such file or directory: 'gh'")
    monkeypatch.setattr(PRL.subprocess, "run", missing)
    with pytest.raises(PRL.LedgerRefusal) as e:
        REAL_GH(ISSUE_PATH)
    assert not R.is_transient(e.value)
    assert not R.is_transient(PRL.RepeatDetected("REPEAT: gh api HTTP 503")) and not R.is_transient(RuntimeError(HTTP_503))


def test_transient_retry_is_bounded_to_3_tries_over_about_60_s(monkeypatch):
    slept, calls = [], []
    monkeypatch.setattr(R, "_sleep", slept.append)

    def flaky(n, err=HTTP_503):
        def call():
            calls.append(1)
            if len(calls) <= n:
                raise PRL.LedgerRefusal(err)
            return "ok"
        return call
    assert R.with_transient_retry(flaky(2), "x") == "ok" and slept == [20, 40] and len(calls) == 3
    slept.clear(), calls.clear()
    with pytest.raises(PRL.LedgerRefusal, match="HTTP 503"):
        R.with_transient_retry(flaky(3), "x")
    assert slept == [20, 40] and len(calls) == 3 and sum(slept) == 60
    slept.clear(), calls.clear()
    with pytest.raises(PRL.LedgerRefusal, match="404"):
        R.with_transient_retry(flaky(1, "gh api x failed (exit 1): HTTP 404: Not Found"), "x")
    assert slept == [] and len(calls) == 1


def test_a_503_while_confirming_the_start_waits_instead_of_aborting(home, monkeypatch):
    """R12's attempt 1 failed here; R12b keeps the attempt open and confirms once #51 answers again."""
    issue = CURRENT["issue"]
    _world(CURRENT["root"], monkeypatch)
    rows = _cal_rows(1200, 5000)
    monkeypatch.setattr(R, "build_rows", lambda w, src, cfg=None: ([dict(r) for r in rows], _cal_acc(rows)))
    real_confirm = PRL.Ledger.confirm_started

    def outage(self, step, key):
        if not getattr(outage, "done", False):
            outage.done = True
            issue.fail = 7                                                # more than one call's 3 tries: await_listed waits on
        return real_confirm(self, step, key)
    monkeypatch.setattr(PRL.Ledger, "confirm_started", outage)
    assert R.main(_fit_args(home)) == 0
    led = R._open_ledger()
    fit = [e["status"] for e in led.entries() if e["step"] == "fit"]
    assert PRL.ABORTED not in fit and fit.count(PRL.STARTED) == 1 and led.require("fit", "fit:cal_h1")["counted"] is True
    assert issue.fail == 0


def test_a_503_at_begin_is_retried_and_spends_nothing_when_it_persists(home, monkeypatch, capsys):
    issue = CURRENT["issue"]
    _world(CURRENT["root"], monkeypatch)
    rows = _cal_rows(1200, 5000)
    monkeypatch.setattr(R, "build_rows", lambda w, src, cfg=None: ([dict(r) for r in rows], _cal_acc(rows)))
    issue.fail = 10 ** 6
    assert R.main(_fit_args(home)) == 3 and "HTTP 503" in capsys.readouterr().err
    issue.fail = 0
    assert not [e for e in R._open_ledger().entries() if e["step"] == "fit" and e["status"] == PRL.STARTED]
    issue.fail = 2                                                        # a short outage at the start-slot read: retried
    assert R.main(_fit_args(home)) == 0


def test_complete_after_compute_retries_only_transient_errors(monkeypatch):
    class Led:
        def __init__(self, errors):
            self.errors, self.calls = list(errors), 0

        def complete(self, step, key, outputs, result):
            self.calls += 1
            if self.errors:
                raise self.errors.pop(0)
            return {"status": PRL.COMPLETED}
    led = Led([PRL.LedgerRefusal(HTTP_503)] * 5)
    assert R.complete_after_compute(led, "fit", "fit:cal_h1", {}, {})["status"] == PRL.COMPLETED and led.calls == 6
    led = Led([PRL.LedgerRefusal("complete: fit/fit:cal_h1 run 1 has no confirmed `Run start:` record")])
    with pytest.raises(PRL.LedgerRefusal, match="no confirmed"):
        R.complete_after_compute(led, "fit", "fit:cal_h1", {}, {})
    assert led.calls == 1
    led = Led([PRL.LedgerRefusal(HTTP_503)] * 10)
    with pytest.raises(PRL.LedgerRefusal):
        R.complete_after_compute(led, "fit", "fit:cal_h1", {}, {}, limit=60)
    assert led.calls == 9                                                 # 3 waits of the outer loop x 3 tries each


def test_retries_wait_outside_the_ledger_lock(monkeypatch, tmp_path):
    """The ledger gets the plain gh reader; the runner retries whole ledger calls, so no wait happens while the lock is held."""
    seen = {}
    monkeypatch.setattr(PRL.Ledger, "for_brain", classmethod(lambda cls, *a, **k: seen.update(k) or "led"))
    assert R._open_ledger() == "led" and "gh" not in seen
    held = {"n": 0}
    real_locked = PRL.Ledger._locked

    def counting(self):
        import contextlib

        @contextlib.contextmanager
        def cm():
            held["n"] += 1
            try:
                with real_locked(self):
                    yield
            finally:
                held["n"] -= 1
        return cm()
    monkeypatch.setattr(PRL.Ledger, "_locked", counting)
    slept = []
    monkeypatch.setattr(R, "_sleep", lambda s: slept.append((s, held["n"])))
    issue = Issue()
    issue.fail = 3
    root = tmp_path / "r"
    root.mkdir()
    led = PRL.Ledger(root, R.PROTOCOL_ID, R.REGISTERED_SHA256, result_steps=R.RESULT_STEPS, gh=issue)
    with pytest.raises(PRL.LedgerRefusal, match="HTTP 503"):            # begin reads #51 inside the lock; the waits are outside it
        R.with_transient_retry(lambda: led.begin("fetch", "fetch:pw:smoke"), "begin")
    assert slept == [(20, 0), (40, 0)] and issue.reads == 3 and held["n"] == 0


# ---------------------------------------------------------------------------------------- review of #300: MED-1, LOW-2
def test_a_start_slot_refusal_leaves_no_inputs_bound_entry(home, monkeypatch, capsys):
    issue = CURRENT["issue"]
    _world(CURRENT["root"], monkeypatch)
    rows = _cal_rows(1200, 5000)
    monkeypatch.setattr(R, "build_rows", lambda w, src, cfg=None: ([dict(r) for r in rows], _cal_acc(rows)))
    issue.fail = 10 ** 6                                                  # #51 unreadable: refused before bind_inputs
    assert R.main(_fit_args(home)) == 3 and "HTTP 503" in capsys.readouterr().err
    issue.fail = 0
    issue.post(f"Run start: {R.PROTOCOL_ID} fit fit:cal_h1 {'d' * 64}\n")  # a listed start: refused before bind_inputs
    assert R.main(_fit_args(home)) == 3 and "REPEAT" in capsys.readouterr().err
    assert not [e for e in R._open_ledger().entries() if e["step"] == "fit"]


def test_rows_start_slot_refusal_leaves_no_inputs_bound_entry(home, monkeypatch, capsys):
    fsha = _fitted(home, monkeypatch)
    _all_fetched(home, monkeypatch, fsha)
    monkeypatch.setattr(R, "build_rows", lambda *a, **k: pytest.fail("rows read before the start-slot check"))
    CURRENT["issue"].post(f"> Run start: {R.PROTOCOL_ID} rows rows:pw {'d' * 64}\n")
    assert R.main(["rows", "--window", "pw", "--out", str(home), "--fit-sha", fsha]) == 3 and "Nothing was begun" in capsys.readouterr().err
    assert not [e for e in R._open_ledger().entries() if e["step"] == "rows"]


@pytest.mark.parametrize("fmt", ["`{line}`", "> {line}", "Note: the helper posted\n```\n{line}\n```", "{line} (posted by the helper)", "hash only: {h}"])
def test_a_reformatted_or_quoted_start_on_51_counts_as_public(home, monkeypatch, capsys, fmt):
    issue, p, old = _r12_style_abort(home, monkeypatch)
    first = old.split("\n")[0]
    h = first.split()[-1]
    issue.post(fmt.format(line=first, h=h.upper()))
    led = R._open_ledger()
    assert not led._starts(led._comments(led.entries()), "fit", "fit:cal_h1")   # the exact first-line matcher misses it
    with pytest.raises(R.Refused, match="Treated as public"):
        R.check_start_slot(led, "fit", "fit:cal_h1")
    monkeypatch.setattr(R, "publish", _real_publish_then(issue))
    assert R.main(_fit_args(home)) == 3 and "Treated as public" in capsys.readouterr().err
    assert [e["status"] for e in R._open_ledger().entries() if e["step"] == "fit"] == [PRL.INPUTS_BOUND, PRL.STARTED, PRL.ABORTED]
