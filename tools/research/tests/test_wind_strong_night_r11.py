"""Tests for tools/research/wind_strong_night_r11.py (protocol WSW-2026-12-12-R11).
No test reaches GitHub or the network: #51 is a fake issue and every store, station file, row and observation below is invented.
Fake clocks are in 2099. Tests that need numpy or eccodes skip without them (the CI foundation job has neither)."""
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
import wind_strong_night_r11 as R  # noqa: E402
import wind_strong_night_r10 as R10  # noqa: E402
import wind_strong_night_r9 as R9  # noqa: E402
import wind_strong_night_r8 as R8  # noqa: E402
import wind_strong_wind as WSW  # noqa: E402
import test_wind_strong_night_r8 as T8  # noqa: E402  (R8's fake #51)
import test_wind_strong_night_r9 as T9  # noqa: E402  (R9's synthetic rows and fit, reused)

UTC = dt.timezone.utc
NOW = dt.datetime(2099, 1, 5, 10, 5, tzinfo=UTC)
FIT_SHA = "f" * 64


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.delenv(PRL.ENV_ROOT, raising=False)
    monkeypatch.setattr(PRL, "_gh_api", lambda path: (_ for _ in ()).throw(AssertionError(f"real gh reached: {path}")))
    monkeypatch.setattr(R, "_sleep", lambda s: None)
    monkeypatch.setattr(R, "_utcnow", lambda: NOW)
    monkeypatch.setattr(R9, "do_fetch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network reached")))
    R9._GRID_SHA.clear()
    R9._NEAREST.clear()


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "Sector Research" / "wind-brain"
    (r / R.OUT_NAME).mkdir(parents=True)
    return r


@pytest.fixture
def home(root, monkeypatch):
    issue = T8.Issue()
    monkeypatch.setattr(R, "_open_ledger", lambda forbid_under=(): PRL.Ledger(root, R.PROTOCOL_ID, R.REGISTERED_SHA256, forbid_under,
                                                                          result_steps=R.RESULT_STEPS, gh=issue))
    monkeypatch.setattr(R, "publish", lambda led, key, kind, text: issue.post(text) or "posted")
    assert R.main(["anchor"]) == 0
    return root / R.OUT_NAME


# --------------------------------------------------------------------------------------------------------------- fixtures
def _bound_inputs(root, monkeypatch, pw=True):
    """SYNTHETIC bound inputs at the fixed paths under the research root (opaque files; their hashes are pinned for the test)."""
    for rel in (R.R9_CAL_STORE_REL, R.R10_CAL_STORE_REL):
        for sub in ("hrrr", "metar"):
            d = root / rel / sub
            d.mkdir(parents=True, exist_ok=True)
            (d / "x.json.gz").write_bytes(f"SYNTHETIC {rel} {sub}".encode())
    cal = root / R.R10_CAL_STATIONS_REL
    cal.parent.mkdir(parents=True, exist_ok=True)
    lakes = json.load(open(WSW.LAKES_JSON))["stations"]
    sts = [{"id": s, "network": "AL_ASOS", "lat": lakes[s]["lat"] if s in lakes else 31.0 + i, "lon": lakes[s]["lon"] if s in lakes else -85.0,
            "lake": None} for i, s in enumerate(R.R10_CAL_IDS)]
    cal.write_text(json.dumps({"schema": R10.CAL_STATIONS_SCHEMA, "protocolSha256": R10.REGISTERED_SHA256, "status": "SELECTED",
                               "stations": sts}))
    monkeypatch.setattr(R, "R9_CAL_STORE_TREE_SHA256", PRL.sha256_tree(root / R.R9_CAL_STORE_REL))
    monkeypatch.setattr(R, "R10_CAL_STORE_TREE_SHA256", PRL.sha256_tree(root / R.R10_CAL_STORE_REL))
    monkeypatch.setattr(R, "R10_CAL_STATIONS_SHA256", R.sha256_file(str(cal)))
    if pw:
        _pw5_file(root, monkeypatch)
    return cal


def _pw5_file(root, monkeypatch, ids=None):
    p = root / R.R10_PW5_STATIONS_REL
    p.parent.mkdir(parents=True, exist_ok=True)
    ids = ids or R.R10_PW5_IDS
    p.write_text(json.dumps({"schema": R10.STATIONS_SCHEMA, "protocolSha256": R10.REGISTERED_SHA256, "status": "SELECTED",
                             "stations": [{"id": s, "network": "AL_ASOS", "lat": 32.0 + 0.3 * i, "lon": -87.0} for i, s in enumerate(ids)]}))
    monkeypatch.setattr(R, "R10_PW5_STATIONS_SHA256", R.sha256_file(str(p)))
    return p


def _acc(per, missing: dict):
    """Accounting with presence counts only."""
    return {"plannedPairs": per, "plannedRowsPerStation": per, "plannedRows": per * len(missing), "obsMissingByStation": dict(missing),
            "obsMissing": sum(missing.values()), "missingObsDays": [], "missingPairs": 0, "missingPairKeys": []}


def _rows_with_missing(missing: dict, n_days=60, seed=11):
    """R9's SYNTHETIC rows at the given stations, with the first k rows of each station set to 'no observation'."""
    rows = T9._rows(n_days=n_days, stations=tuple(sorted(missing)), seed=seed)
    seen = {s: 0 for s in missing}
    for r in rows:
        if seen[r["station"]] < missing[r["station"]]:
            r["obsSpeed"] = None
            seen[r["station"]] += 1
    acc = {"plannedPairs": len(rows) // len(missing), "plannedObsDays": n_days, "missingObsDays": [], "missingPairs": 0,
           "missingPairKeys": [], "hrrrMissingPairs": 0, "hrrrMissingPairKeys": []}
    return rows, R.accounting_for(rows, sorted(missing), acc)


def _fetch(month, home, *extra):
    return ["fetch", "--window", "pw", "--month", month, "--out", str(home), "--min-free-gb", "0", *extra]


def _fitted_union(n_stations=6, dropped=("D1",)):
    """A SYNTHETIC cal_union result (status OK) on R9's synthetic CAL rows."""
    rows = T9._cal_rows()
    kept = ["S1", "S2"]
    rec = {"status": "OK", "dropped": list(dropped), "kept": kept, "obsMissingByStation": {"S1": 0, "S2": 0, "D1": 9999},
           "plannedRowsPerStation": len(rows) // 2, "rule": "x", "minimumStations": R.MIN_STATIONS_AFTER_DROP}
    return {"status": "OK", "why": None, "rows": rows, "acc": T9._acc(rows), "unionAccounting": {}, "dataQuality": rec,
            "overlap": {"agree": True, "disagreeingRows": 0, "byStation": {}}, "storeAccounting": {}}


# ------------------------------------------------------------------------------------------------------------------ protocol
def test_protocol_is_pinned_and_matches_runner_constants():
    proto, sha = R.load_protocol()
    side = open(R.PROTOCOL + ".sha256").read().split()
    assert sha == R.REGISTERED_SHA256 == side[0] and side[1] == os.path.basename(R.PROTOCOL)
    assert proto["protocolId"] == R.PROTOCOL_ID == "WSW-2026-12-12-R11" and proto["status"] == "PRE-REGISTERED"
    assert proto["labels"] == R.LABELS and proto["supersedes"] == [] and "THIRD" in proto["thirdAttempt"]
    rb = proto["runBinding"]
    assert set(rb["resultSteps"]) == R.RESULT_STEPS and rb["keys"] == R.ledger_keys() and "h2" not in json.dumps(rb["keys"])
    assert "select" not in rb["keys"] and not any(k.startswith("fetch:cal") for k in rb["keys"]["fetch"])
    assert all(x in rb["guards"] for x in ("wsw-2026-12-12-r11", "wsw-2026-12-12-r10", "wsw-2026-12-12-r9", "wsw-2026-12-12-r7b"))
    cu = proto["calUnion"]
    stores = {s["name"]: s for s in cu["stores"]}
    assert stores["r9"]["treeSha256"] == R.R9_CAL_STORE_TREE_SHA256 and stores["r10"]["treeSha256"] == R.R10_CAL_STORE_TREE_SHA256
    assert R.R9_CAL_STORE_REL in stores["r9"]["path"] and R.R10_CAL_STORE_REL in stores["r10"]["path"]
    assert R.R10_CAL_STATIONS_SHA256 in stores["r10"]["stations"] and WSW.LAKES_JSON_SHA256 in stores["r9"]["stations"]
    assert "NO CAL fetch" in proto["windows"]["CAL"]["source"] and proto["budget"]["cal"].startswith("0 bytes")
    pw = proto["pw5Stations"]
    assert tuple(pw["stations"]) == R.R10_PW5_IDS and R.R10_PW5_STATIONS_SHA256 in pw["rule"] and R10.REGISTERED_SHA256 in pw["rule"]
    dq = proto["dataQualityDrop"]
    assert "more than 15%" in dq["rule"] and "exactly 15% stays" in dq["rule"] and "at least 5" in dq["rule"]
    assert "1056 of 7040 kept, 1057 dropped" in dq["boundary"] and (R.DROP_MAX_OBS_MISSING_PCT, R.MIN_STATIONS_AFTER_DROP) == (15, 5)
    ka = proto["knownInAdvance"]["calStationSet"]
    assert all(f"{s} (" in ka for s in ("8A1", "15M", "9A4", "SEM")) and "KEPT 4A6, DCU, HSV, MSL, SNH, IIY, SXS" in ka
    pub = proto["dataExaminedBeforeRegistration"]["a_publishedPresenceCounts"]
    assert pub["r10CalStore"]["SEM"] == 1450 and pub["r9Cal9Store"]["8A1"] == 7040 and "7655225911" in pub["what"]
    assert "exactly 2000 resamples, seed 20261215" in proto["scoring"]["uncertainty"] and (R.BOOT_N, R.BOOT_SEED) == (2000, 20261215)
    rel = {x["protocolId"]: x for x in proto["relatedProtocols"]}
    assert rel["WSW-2026-12-12-R10"]["sha256"] == R10.REGISTERED_SHA256 and rel["WSW-2026-12-12-R9"]["sha256"] == R9.REGISTERED_SHA256
    assert "NOT a recovery of R10" in rel["WSW-2026-12-12-R10"]["relation"]
    assert proto["windows"]["H2"]["role"].startswith("NONE") and proto["windows"]["CAL"]["nightValidDates"] == ["2024-10-07", "2025-03-31"]
    assert proto["windows"]["PW"]["nightValidDates"] == ["2025-10-07", "2026-02-28"] and LABEL_OK(proto)
    assert proto["budget"]["downloadBytesPerWindow"] == R.BUDGET_BYTES and proto["budget"]["projectedStopBytes"] == R.PROJECTED_STOP_BYTES
    assert "wind_strong_night_r11.py" in proto["runnerChangesNeeded"][0]
    with pytest.raises(R.Refused):
        R.load_protocol(R10.PROTOCOL)


def LABEL_OK(proto):
    return R.WINDOW_LABEL in proto["decision"]["label"] and R.WINDOW_LABEL in proto["transferCaveat"]["howTheResultIsUsed"]


def test_changed_protocol_is_refused(tmp_path):
    p = tmp_path / "x.protocol.json"
    p.write_bytes(open(R.PROTOCOL, "rb").read() + b" ")
    with pytest.raises(R.Refused):
        R.load_protocol(str(p))


def test_r6_r8_r9_r10_are_untouched_and_r9s_method_is_reused():
    assert R10.load_protocol()[0]["protocolId"] == "WSW-2026-12-12-R10" and R10.BOOT_SEED == 20261214 and R10.PROTOCOL_ID == "WSW-2026-12-12-R10"
    assert R9.load_protocol()[0]["protocolId"] == "WSW-2026-12-12-R9" and R9.BOOT_SEED == 20261213 and R9.PROTOCOL_ID == "WSW-2026-12-12-R9"
    assert R.fit_logistic is R9.fit_logistic and R.fit_model is R9.fit_model and R.features is R9.features and R.forecasts is R9.forecasts
    assert R.FEATURES == R9.FEATURES and (R.SMOKE_MIN_STORED, R.FETCH_RETRIES, R.BUSY_FROM_MINUTE) == (30, 2, 36)
    assert R.T15 == 6.7056 and R.LEADS == (1, 3, 6, 12, 18) and tuple(R.NIGHT_HOURS) == tuple(range(1, 9))


def test_import_stays_offline():
    code = ("import sys; sys.path.insert(0, %r); import wind_strong_night_r11; "
            "assert not {'numpy', 'eccodes', 'sector_wind'} & set(sys.modules)") % os.path.dirname(HERE)
    subprocess.run([sys.executable, "-c", code], check=True)


# ---------------------------------------------------------------------------------------------- windows, keys, no CAL fetch
def test_windows_keys_and_plan_have_no_cal_fetch():
    assert R.night_pairs("cal") == R9.night_pairs("cal9") and len(R.night_pairs("cal")) == 7040
    assert R.night_pairs("pw") == R9.night_pairs("pw") and len(R.night_pairs("pw")) == 5800
    assert R.ledger_keys() == {"fit": ["fit:cal"], "fetch": ["fetch:pw:smoke", "fetch:pw:2025-10", "fetch:pw:2025-11", "fetch:pw:2025-12",
                                                            "fetch:pw:2026-01", "fetch:pw:2026-02"], "rows": ["rows:pw"], "score": ["score:pw"]}
    for bad in (lambda: R.key_for("fetch", "cal", "2024-10"), lambda: R.key_for("select", "cal"), lambda: R.key_for("select", "pw"),
                lambda: R.month_pairs("cal", "2024-10"), lambda: R.store_root("/x", "cal"), lambda: R.plan("cal"),
                lambda: R.do_fetch("cal", "/x", [], None, 0, cfg={"stations": {}}), lambda: R.key_for("fit", "pw")):
        with pytest.raises(R.Refused):
            bad()
    assert R.store_root("/x", "pw") == os.path.join("/x", "pw", "store")
    p = R.plan("pw")
    assert p["window"] == "pw" and p["estimatedBytes"] < R.PROJECTED_STOP_BYTES < p["budgetBytes"]


def test_no_cal_fetch_command_exists(home, monkeypatch, capsys):
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
    capsys.readouterr()
    for month in ("2024-10", "2025-03"):
        assert R.main(["fetch", "--window", "cal", "--month", month, "--out", str(home)]) == 3
        assert "R11 has no CAL fetch" in capsys.readouterr().err
    assert R.main(["plan", "--window", "cal"]) == 3
    with pytest.raises(SystemExit):
        R.main(["select", "--window", "cal", "--out", str(home)])                       # no select command at all
    assert not any(e["step"] for e in R._open_ledger().entries())


def test_h2_is_never_planned_or_read(tmp_path):
    for w in R.WINDOWS:
        assert all(t < R.H2_START and t + dt.timedelta(hours=l) < R.H2_START for t, l in R.night_pairs(w))
    with pytest.raises(R.Refused):
        R.night_pairs("h2")
    for bad in ("research/h2-2026/x", "validation/candidate-archive/FROZEN_2026/x", "history-live-mirror/x"):
        with pytest.raises(R.Refused) as e:
            R._guard_not_h2(str(tmp_path / bad))
        assert "sealed H2" in str(e.value)
    with pytest.raises(R.Refused):
        R.guard_r11_out(str(tmp_path / "research" / "h2-2026" / R.OUT_NAME))
    with pytest.raises(R.Refused):
        R9.guard_fit_rows([{"init": "2026-10-06T23:00:00Z", "valid": "2026-10-07T01:00:00Z", "lead": 2}])
    assert R._guard_not_h2(str(tmp_path / "ch2-ok" / "x"))                              # only a component BEGINNING with h2-


def test_out_folder_must_be_r11s_own(tmp_path):
    for bad in ("wsw-2026-12-12-r10", "wsw-2026-12-12-r9", "wsw-2026-12-12-r8", "wsw-2026-12-12-r7b", "wsw-2026-12-11-r7",
                "wsw-2026-11-25-r6"):
        with pytest.raises(R.Refused):
            R.guard_r11_out(str(tmp_path / bad))
        with pytest.raises(R.Refused):
            R.guard_r11_out(str(tmp_path / bad / R.OUT_NAME))
    assert R.guard_r11_out(str(tmp_path / R.OUT_NAME)).endswith(R.OUT_NAME)


def test_cli_out_guard_refuses_foreign_folders(home, capsys):
    bad = home.parent / "wsw-2026-12-12-r10"
    bad.mkdir()
    capsys.readouterr()
    assert R.main(["fit", "--out", str(bad)]) == 3
    assert "outside the R6/R7/R7b/R8/R9/R10 folders" in capsys.readouterr().err


# ------------------------------------------------------------------------------------------------------------ the drop rule
def test_drop_rule_boundary_is_more_than_fifteen_percent():
    assert not R.station_over_limit(1056, 7040) and R.station_over_limit(1057, 7040)        # exactly 15% stays
    assert not R.station_over_limit(870, 5800) and R.station_over_limit(871, 5800)
    assert not R.station_over_limit(0, 7040) and R.station_over_limit(7040, 7040)
    with pytest.raises(R.Refused):
        R.station_over_limit(0, 0)
    rec = R.drop_rule(_acc(7040, {"A": 1056, "B": 1057, "C": 0, "D": 0, "E": 0, "F": 0}))
    assert rec["dropped"] == ["B"] and rec["kept"] == ["A", "C", "D", "E", "F"] and rec["status"] == "OK" and rec["keptCount"] == 5
    assert rec["obsMissingByStation"]["B"] == 1057 and rec["obsMissingShareByStation"]["A"] == 0.15
    # after the drop no kept station can fail R6's per-station truth check
    kept = {s: n for s, n in rec["obsMissingByStation"].items() if s in rec["kept"]}
    assert "at A" not in (WSW.truth_gap(_acc(7040, kept)) or "")


def test_drop_rule_needs_five_stations_after_the_drop():
    five = R.drop_rule(_acc(100, {"A": 0, "B": 0, "C": 0, "D": 0, "E": 15, "X": 16, "Y": 100}))
    assert five["status"] == "OK" and five["kept"] == ["A", "B", "C", "D", "E"] and five["dropped"] == ["X", "Y"]
    four = R.drop_rule(_acc(100, {"A": 0, "B": 0, "C": 0, "D": 16, "E": 15}))
    assert four["status"] == "INCOMPLETE" and four["kept"] == ["A", "B", "C", "E"] and "(< 5)" in four["why"]
    assert R.drop_rule(_acc(100, {"A": 0, "B": 0, "C": 0, "D": 0}))["status"] == "INCOMPLETE"   # 4 stations, none dropped


def test_drop_rule_on_the_published_cal_counts_gives_the_known_in_advance_set():
    pub = R.load_protocol()[0]["dataExaminedBeforeRegistration"]["a_publishedPresenceCounts"]
    union = dict(pub["r9Cal9Store"], **pub["r10CalStore"])
    rec = R.drop_rule(_acc(7040, union))
    assert sorted(rec["dropped"]) == ["15M", "8A1", "9A4", "SEM"] and rec["kept"] == ["4A6", "DCU", "HSV", "IIY", "MSL", "SNH", "SXS"]
    assert rec["status"] == "OK" and sum(union[s] for s in rec["kept"]) == 625


def test_apply_drop_keeps_only_the_remaining_stations_and_recounts():
    rows, acc = _rows_with_missing({"S1": 0, "S2": 10, "S3": 0, "S4": 0, "S5": 0, "S6": 1000})
    per = acc["plannedRowsPerStation"]
    assert per == 60 * 8 * 5 and acc["obsMissingByStation"]["S6"] == 1000 and acc["obsMissing"] == 1010
    kept, kacc, rec = R.apply_drop(rows, acc)
    assert rec["dropped"] == ["S6"] and {r["station"] for r in kept} == {"S1", "S2", "S3", "S4", "S5"}
    assert kacc["plannedRows"] == 5 * per == len(kept) and kacc["obsMissing"] == 10 and set(kacc["obsMissingByStation"]) == set(rec["kept"])
    assert R8.completeness_gap(kacc) is None and R8.completeness_gap(acc) is not None      # the gap was S6 alone
    rows, acc = _rows_with_missing({"S1": 0, "S2": 0, "S3": 0, "S4": 1000, "S5": 0, "S6": 1000})
    kept, kacc, rec = R.apply_drop(rows, acc)
    assert rec["status"] == "INCOMPLETE" and kept == [] and kacc["plannedRows"] == 0


def test_accounting_for_refuses_missing_rows():
    rows, acc = _rows_with_missing({"S1": 0, "S2": 0})
    with pytest.raises(R.Refused):
        R.accounting_for(rows[1:], ["S1", "S2"], acc)


def test_accounting_for_matches_r9s_build_rows(tmp_path, monkeypatch):
    root, pairs = T9._built_store(tmp_path, monkeypatch, window="pw", n_days=5, obs_missing_share=0.1, hrrr_missing=1, nbm_missing=1)
    rows, acc = R9.build_rows("pw", root, T9._cfg())
    again = R.accounting_for(rows, sorted(T9.STN), acc)
    for k in ("plannedRows", "plannedRowsPerStation", "rowsBuilt", "rowsNotBuilt", "obsMissing", "obsMissingByStation", "s10Missing",
              "s80Missing", "t2mMissing", "tsfcMissing", "featuresMissing", "missingPairs", "missingObsDays"):
        assert again[k] == acc[k], k
    assert again["nbm"]["missingPairs"] == acc["nbm"]["missingPairs"] and again["nbm"]["rowsNotBuilt"] == acc["nbm"]["rowsNotBuilt"]


# -------------------------------------------------------------------------------------------------------- CAL: bound inputs
def test_bound_cal_inputs_verify_and_a_changed_byte_refuses(root, monkeypatch):
    _bound_inputs(root, monkeypatch)
    got = R.verify_cal_binding(str(root))
    assert got["r9Store"] == R.R9_CAL_STORE_TREE_SHA256 and got["lakes.json"] == WSW.LAKES_JSON_SHA256
    (root / R.R9_CAL_STORE_REL / "metar" / "x.json.gz").write_bytes(b"CHANGED")
    with pytest.raises(R.Refused) as e:
        R.verify_cal_binding(str(root))
    assert "r9Store" in str(e.value) and "nothing is read" in str(e.value)
    _bound_inputs(root, monkeypatch)
    (root / R.R10_CAL_STORE_REL / "hrrr" / "extra.json.gz").write_bytes(b"NEW FILE")
    with pytest.raises(R.Refused) as e:
        R.verify_cal_binding(str(root))
    assert "r10Store" in str(e.value)
    _bound_inputs(root, monkeypatch)
    cal = root / R.R10_CAL_STATIONS_REL
    cal.write_text(cal.read_text() + " ")
    with pytest.raises(R.Refused) as e:
        R.verify_cal_binding(str(root))
    assert "r10CalStations" in str(e.value)


def test_the_real_frozen_hashes_refuse_synthetic_stores(root, monkeypatch):
    for rel in (R.R9_CAL_STORE_REL, R.R10_CAL_STORE_REL):
        (root / rel).mkdir(parents=True)
    with pytest.raises(R.Refused) as e:
        R.verify_cal_binding(str(root))
    assert "not the frozen 7b1a813e" in str(e.value)


def test_cal_inputs_must_be_inside_the_r9_or_r10_folder(root, monkeypatch, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (root / "wsw-2026-12-12-r9" / "cal9").mkdir(parents=True)
    os.symlink(elsewhere, root / R.R9_CAL_STORE_REL)
    with pytest.raises(R.Refused) as e:
        R.cal_paths(str(root))
    assert "not inside R9's or R10's run folder" in str(e.value)


def test_fit_refuses_a_hash_mismatch_before_beginning(home, monkeypatch, capsys):
    _bound_inputs(home.parent, monkeypatch)
    monkeypatch.setattr(R, "R10_CAL_STORE_TREE_SHA256", "0" * 64)
    monkeypatch.setattr(R, "cal_union", lambda root: (_ for _ in ()).throw(AssertionError("read before verifying")))
    capsys.readouterr()
    assert R.main(["fit", "--out", str(home)]) == 3
    assert "r10Store" in capsys.readouterr().err
    assert not any(e["step"] == "fit" for e in R._open_ledger().entries())


def test_cal_configs_take_r10_stations_from_r10_and_the_rest_of_the_frozen_8_from_r9(root, monkeypatch):
    _bound_inputs(root, monkeypatch)
    c = R.cal_configs(str(root))
    assert c["r9Only"] == ["15M", "8A1", "9A4"] and c["overlap"] == ["4A6", "DCU", "HSV", "MSL", "SNH"]
    assert sorted(c["r10"]["stations"]) == sorted(R.R10_CAL_IDS) and sorted(c["r9"]["stations"]) == sorted(R.FROZEN_IDS)
    cal = root / R.R10_CAL_STATIONS_REL
    doc = json.loads(cal.read_text())
    doc["protocolSha256"] = "e" * 64
    cal.write_text(json.dumps(doc))
    with pytest.raises(R.Refused):
        R.cal_configs(str(root))


# ------------------------------------------------------------------------------------------------- CAL: union on real stores
def _cal_store(root, stations, pairs, missing=None, shift=0.0):
    """A SYNTHETIC store in R9's layout: HRRR point objects and METAR day files; missing = {station: number of valid hours with no
    observation (the earliest ones)}."""
    store = T9._runtime()[3]
    st = store.LocalStore(str(root))
    for t, l in pairs:
        st.put_json(R9.hrrr_key(t, l), {"status": "complete", "stations": {
            s: {"s10": 4.0 + l + shift, "s80": 9.0, "t2m": 271.0, "tsfc": 270.0} for s in stations}})
    valids = sorted({t + dt.timedelta(hours=l) for t, l in pairs})
    miss = {s: set(valids[:(missing or {}).get(s, 0)]) for s in stations}
    for d in sorted({v.date() for v in valids}):
        st.put_json(f"metar/{d:%Y%m%d}.json.gz", {"observations": [
            {"station": s, "validTime": f"{v - dt.timedelta(minutes=3):%Y-%m-%dT%H:%M:%SZ}", "speedMS": 5.0, "dirFromDeg": 200.0,
             "gustMS": None} for v in valids if v.date() == d for s in stations if v not in miss[s]]})


def _union_setup(root, monkeypatch, r9_missing=None, r10_missing=None, shift=0.0):
    T9._runtime()
    pairs = T9._small_pairs(4, dt.date(2024, 11, 1))
    monkeypatch.setattr(R9, "night_pairs", lambda w: list(pairs))
    monkeypatch.setattr(R8, "night_pairs", lambda w: list(pairs))
    _cal_store(root / R.R9_CAL_STORE_REL, R.FROZEN_IDS, pairs, r9_missing)
    _cal_store(root / R.R10_CAL_STORE_REL, R.R10_CAL_IDS, pairs, r10_missing)
    if shift:
        _cal_store(root / R.R9_CAL_STORE_REL, R.FROZEN_IDS, pairs, r9_missing, shift=shift)
    _bound_inputs_keep_stores(root, monkeypatch)
    return pairs


def _bound_inputs_keep_stores(root, monkeypatch):
    cal = root / R.R10_CAL_STATIONS_REL
    cal.parent.mkdir(parents=True, exist_ok=True)
    lakes = json.load(open(WSW.LAKES_JSON))["stations"]
    sts = [{"id": s, "network": "AL_ASOS", "lat": lakes[s]["lat"] if s in lakes else 34.0 + 0.1 * i,
            "lon": lakes[s]["lon"] if s in lakes else -86.5, "lake": None} for i, s in enumerate(R.R10_CAL_IDS)]
    cal.write_text(json.dumps({"schema": R10.CAL_STATIONS_SCHEMA, "protocolSha256": R10.REGISTERED_SHA256, "status": "SELECTED",
                               "stations": sts}))
    monkeypatch.setattr(R, "R9_CAL_STORE_TREE_SHA256", PRL.sha256_tree(root / R.R9_CAL_STORE_REL))
    monkeypatch.setattr(R, "R10_CAL_STORE_TREE_SHA256", PRL.sha256_tree(root / R.R10_CAL_STORE_REL))
    monkeypatch.setattr(R, "R10_CAL_STATIONS_SHA256", R.sha256_file(str(cal)))


def test_cal_union_drops_by_presence_and_never_writes_the_stores(root, monkeypatch):
    pairs = _union_setup(root, monkeypatch, r9_missing={"8A1": 32, "15M": 10, "9A4": 5}, r10_missing={"SEM": 6, "DCU": 4})
    hashes = R.verify_cal_binding(str(root))
    u = R.cal_union(str(root))
    per = len(pairs)                                                               # 4 days x 8 hours x 5 leads = 160
    dq = u["dataQuality"]
    assert dq["plannedRowsPerStation"] == per and len(dq["obsMissingByStation"]) == 11
    # valid hours missing x 5 leads: 8A1 160, 15M 50 (31%), 9A4 25 (15.6%), SEM 30 (18.8%), DCU 20 (12.5%, kept)
    assert dq["obsMissingByStation"]["8A1"] == 160 and dq["obsMissingByStation"]["9A4"] == 25 and dq["obsMissingByStation"]["DCU"] == 20
    assert sorted(dq["dropped"]) == ["15M", "8A1", "9A4", "SEM"] and dq["kept"] == ["4A6", "DCU", "HSV", "IIY", "MSL", "SNH", "SXS"]
    assert dq["sources"]["15M"] == "R9 CAL9 store" and dq["sources"]["DCU"] == "R10 CAL store"
    assert not u["overlap"]["agree"] and set(u["overlap"]["byStation"]) == {"4A6", "DCU", "HSV", "MSL", "SNH"}
    assert u["overlap"]["byStation"]["DCU"]["obsPresence"] == 20                    # R9's DCU has every hour; R10's misses 4
    assert u["status"] == "INCOMPLETE" and "disagree" in u["why"]                   # ... which is a disagreement between the stores
    assert R.verify_cal_binding(str(root)) == hashes                                # read only


def test_cal_union_ok_fits_on_the_remaining_stations_only(root, monkeypatch):
    _union_setup(root, monkeypatch, r9_missing={"8A1": 32, "15M": 10, "9A4": 5}, r10_missing={"SEM": 6})
    u = R.cal_union(str(root))
    assert u["status"] == "OK" and u["overlap"]["disagreeingRows"] == 0
    assert {r["station"] for r in u["rows"]} == {"4A6", "DCU", "HSV", "IIY", "MSL", "SNH", "SXS"}
    assert u["acc"]["plannedRows"] == 7 * 160 == len(u["rows"]) and u["acc"]["obsMissing"] == 0
    rep = R.cal_report(u)
    assert "rows" not in rep and "obsSpeed" not in json.dumps(rep) and "s10" not in json.dumps(rep["dataQuality"])


def test_cal_union_overlap_value_disagreement_is_incomplete(root, monkeypatch):
    _union_setup(root, monkeypatch, r9_missing={"8A1": 32, "15M": 10, "9A4": 5}, r10_missing={"SEM": 6}, shift=0.5)
    u = R.cal_union(str(root))
    assert u["status"] == "INCOMPLETE" and u["overlap"]["byStation"]["HSV"]["features"] == 160 and u["rows"] == []


def test_cal_union_below_five_stations_is_incomplete(root, monkeypatch):
    many = {s: 32 for s in ("4A6", "DCU", "HSV")}
    _union_setup(root, monkeypatch, r9_missing=dict(many, **{"8A1": 32, "15M": 10, "9A4": 5}), r10_missing=dict(many, SEM=6))
    u = R.cal_union(str(root))
    assert u["status"] == "INCOMPLETE" and u["dataQuality"]["kept"] == ["IIY", "MSL", "SNH", "SXS"] and "(< 5)" in u["why"]


def test_cal_check_prints_counts_only_and_writes_no_ledger_step(home, monkeypatch, capsys):
    _union_setup(home.parent, monkeypatch, r9_missing={"8A1": 32, "15M": 10, "9A4": 5}, r10_missing={"SEM": 6})
    capsys.readouterr()
    assert R.main(["cal-check", "--out", str(home)]) == 0
    out = capsys.readouterr().out
    assert "CAL OK: fit would proceed on 4A6, DCU, HSV, IIY, MSL, SNH, SXS" in out and '"speedMS"' not in out and '"s10":' not in out
    assert not any(e["step"] for e in R._open_ledger().entries())


# --------------------------------------------------------------------------------------------------------------- CLI: fit
def test_fit_is_a_counted_step_on_the_kept_rows(home, monkeypatch, capsys):
    _bound_inputs(home.parent, monkeypatch)
    monkeypatch.setattr(R, "cal_union", lambda root: _fitted_union())
    assert R.main(["fit", "--out", str(home)]) == 0
    led = R._open_ledger()
    e = led.require("fit", "fit:cal")
    fit = json.loads((home / R.FIT_FILE).read_text())
    dq = json.loads((home / "cal" / R.DATA_QUALITY_FILE).read_text())
    assert e["outputs"]["fit"] == R.sha256_file(str(home / R.FIT_FILE)) and e["outputs"]["dataQuality"] == R.sha256_file(str(home / "cal" / R.DATA_QUALITY_FILE))
    assert fit["H-S"]["status"] == "FITTED" and fit["schema"] == "sector-wind-wsw-r11-fit-v1" and fit["calStations"] == ["S1", "S2"]
    assert fit["H-S"]["coef"] == R9.fit_from_rows(T9._cal_rows(), T9._acc(T9._cal_rows()))["H-S"]["coef"]     # R9's method
    assert fit["calStores"]["r9Store"] == R.R9_CAL_STORE_TREE_SHA256 and dq["dataQuality"]["dropped"] == ["D1"]
    assert e["result"]["dataQuality"]["dropped"] == ["D1"] and e["result"]["dataQuality"]["obsMissingByStation"]["D1"] == 9999
    assert any("r9CalStore" in x["inputs"] for x in led.entries() if x["status"] == PRL.INPUTS_BOUND)
    capsys.readouterr()
    assert R.main(["fit", "--out", str(home)]) == 3                                  # one shot


def test_cal_incomplete_is_counted_and_stops_every_pw_step(home, monkeypatch, capsys):
    _bound_inputs(home.parent, monkeypatch)
    u = dict(_fitted_union(), status="INCOMPLETE", why="4 stations remain after the data-quality drop (< 5)", rows=[])
    u["dataQuality"] = dict(u["dataQuality"], status="INCOMPLETE", why=u["why"])
    monkeypatch.setattr(R, "cal_union", lambda root: u)
    assert R.main(["fit", "--out", str(home)]) == 0
    fit = json.loads((home / R.FIT_FILE).read_text())
    assert fit["status"] == "INCOMPLETE" and fit["H-S"]["status"] == "NOT_FITTED" and "CAL INCOMPLETE" in fit["H-S"]["reason"]
    sha = R._open_ledger().require("fit", "fit:cal")["outputs"]["fit"]
    assert R._open_ledger().require("fit", "fit:cal")["result"]["status"] == "INCOMPLETE"
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
    capsys.readouterr()
    for cmd in (_fetch("smoke", home, "--fit-sha", sha), ["rows", "--window", "pw", "--out", str(home), "--fit-sha", sha]):
        assert R.main(cmd) == 3
        assert "the outcome is INCOMPLETE" in capsys.readouterr().err


# --------------------------------------------------------------------------------------------------------- CLI: fetch guards
def test_busy_minute_refuses_a_fetch_before_anything_else(home, monkeypatch, capsys):
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
    for minute in (36, 41, 59):
        monkeypatch.setattr(R, "_utcnow", lambda m=minute: NOW.replace(minute=m))
        capsys.readouterr()
        assert R.main(_fetch("smoke", home, "--fit-sha", FIT_SHA)) == 3
        assert "busy minutes" in capsys.readouterr().err
    monkeypatch.setattr(R, "_utcnow", lambda: NOW.replace(minute=35))
    assert R.main(_fetch("smoke", home, "--fit-sha", FIT_SHA)) == 3
    assert "busy minutes" not in capsys.readouterr().err


def test_clock_earlier_than_the_ledger_refuses(home, monkeypatch, capsys):
    _bound_inputs(home.parent, monkeypatch)
    monkeypatch.setattr(R, "_utcnow", lambda: dt.datetime(2000, 1, 1, tzinfo=UTC))
    capsys.readouterr()
    assert R.main(["fit", "--out", str(home)]) == 3
    assert "earlier than the newest ledger entry" in capsys.readouterr().err


def test_pw_steps_need_the_counted_confirmed_fit(home, monkeypatch, capsys):
    _bound_inputs(home.parent, monkeypatch)
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
    capsys.readouterr()
    assert R.main(_fetch("smoke", home, "--fit-sha", FIT_SHA)) == 3
    assert "no counted fit" in capsys.readouterr().err
    monkeypatch.setattr(R, "guard_fit_sha", lambda led, out, given: ({"H-S": {"status": "FITTED"}}, FIT_SHA))
    for cmd in (_fetch("smoke", home, "--fit-sha", FIT_SHA), ["rows", "--window", "pw", "--out", str(home), "--fit-sha", FIT_SHA],
                ["score", "--window", "pw", "--out", str(home), "--fit-sha", FIT_SHA]):
        assert R.main(cmd) == 3
        assert "confirm-result --step fit --window cal" in capsys.readouterr().err
    assert not any((e["key"] or "").startswith(("fetch:pw", "rows", "score")) for e in R._open_ledger().entries())


def test_pw5_file_is_pinned_and_screened(root, monkeypatch):
    p = _pw5_file(root, monkeypatch)
    doc, cfg = R.read_pw5(str(root))
    assert sorted(cfg["stations"]) == sorted(R.R10_PW5_IDS) and set(cfg["lakes"]) == {f"pw-{s}" for s in R.R10_PW5_IDS}
    assert cfg["version"].startswith(R.PROTOCOL_ID)
    p.write_text(p.read_text() + " ")
    with pytest.raises(R.Refused):
        R.read_pw5(str(root))                                                       # sha256 mismatch
    _pw5_file(root, monkeypatch, ids=R.R10_PW5_IDS[:-1] + ("HSV",))
    with pytest.raises(R.Refused):
        R.read_pw5(str(root))                                                       # not the pinned ids
    monkeypatch.setattr(R, "R10_PW5_IDS", R.R10_PW5_IDS[:-1] + ("HSV",))
    with pytest.raises(R.Refused) as e:
        R.read_pw5(str(root))
    assert "never scored" in str(e.value)


def test_do_fetch_runs_r9s_fetch_under_r11s_id(monkeypatch):
    got = {}

    def fake(window, out, pairs, budget, min_free_gb, opener, cfg):
        got.update(window=window, producer=R9.PROTOCOL_ID, cfg=cfg)
        return {"window": window, "pairsFailed": 0}
    monkeypatch.setattr(R9, "do_fetch", fake)
    res = R.do_fetch("pw", "/x", [], None, 0, cfg={"stations": {}})
    assert got == {"window": "pw", "producer": "WSW-2026-12-12-R11", "cfg": {"stations": {}}} and res["window"] == "pw"
    assert R9.PROTOCOL_ID == "WSW-2026-12-12-R9"                                      # restored
    with pytest.raises(R.Refused):
        R.do_fetch("pw", "/x", [], None, 0)


def _bypass_pw_guards(monkeypatch, root):
    _pw5_file(root, monkeypatch)
    for name in ("guard_results_confirmed", "guard_smoke"):
        monkeypatch.setattr(R, name, lambda *a, **k: {})
    monkeypatch.setattr(R, "guard_pw_stations", lambda led, out: ({}, T9._cfg()))
    monkeypatch.setattr(R, "guard_fit_sha", lambda led, out, given: ({"H-S": {"status": "FITTED"}}, FIT_SHA))


def test_smoke_follows_r9s_retry_rule_and_floor(home, monkeypatch, capsys):
    _bypass_pw_guards(monkeypatch, home.parent)
    real_guard_smoke = R9.guard_smoke
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: T9._smoke_res(1, 39))
    smoke = _fetch("smoke", home, "--fit-sha", FIT_SHA)
    for _ in range(R.FETCH_RETRIES):
        assert R.main(smoke) == 3
    assert R.main(smoke) == 0
    doc = json.loads((home / "pw" / R.SMOKE_FILE).read_text())
    assert doc["schema"] == "sector-wind-wsw-r11-smoke-v1" and doc["protocolId"] == R.PROTOCOL_ID and doc["storedPairs"] == 39
    assert real_guard_smoke(R._open_ledger(), str(home))["pairsFailed"] == 1
    capsys.readouterr()
    assert R.main(["rows", "--window", "pw", "--out", str(home), "--fit-sha", FIT_SHA]) == 3
    assert "fetch:pw:2025-10 has not COMPLETED" in capsys.readouterr().err
    with pytest.raises(R.Refused):
        R.smoke_document([None] * 40, T9._smoke_res(11, 29), "x" * 64)              # R9's 30-pair floor


# ------------------------------------------------------------------------------------------------- CLI: rows (drop), score
def _pw_store_dirs(home):
    for d in ("hrrr", "nbm", "metar", "grids"):
        p = home / "pw" / "store" / d
        p.mkdir(parents=True, exist_ok=True)
        (p / "x").write_bytes(b"SYNTHETIC")


def _all_pw_months(home, monkeypatch):
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: {"window": "pw", "pairsFetched": 1, "pairsFailed": 0, "storedPairs": 40, "errors": []})
    monkeypatch.setattr(R, "smoke_document", lambda pairs, res, psha: {"storedPairs": 40, "projectedWindowBytes": 1})
    for m in R.FETCH_MONTHS["pw"]:
        assert R.main(_fetch(m, home, "--fit-sha", FIT_SHA)) == 0


def test_rows_applies_the_drop_before_scoring_and_score_uses_only_kept_rows(home, monkeypatch, capsys):
    _bypass_pw_guards(monkeypatch, home.parent)
    _all_pw_months(home, monkeypatch)
    _pw_store_dirs(home)
    rows, acc = _rows_with_missing({"P1": 0, "P2": 3, "P3": 0, "P4": 0, "P5": 0, "P6": 400})
    seen = {}
    monkeypatch.setattr(R, "build_rows", lambda w, root, cfg: (seen.setdefault("w", w), ([dict(r) for r in rows], dict(acc)))[1])
    fit = T9._fit()
    monkeypatch.setattr(R, "guard_fit_sha", lambda led, out, given: (fit, FIT_SHA))
    assert R.main(["rows", "--window", "pw", "--out", str(home), "--fit-sha", FIT_SHA]) == 0
    e = R._open_ledger().require("rows", "rows:pw")
    assert seen["w"] == "pw" and e["result"]["dataQuality"]["dropped"] == ["P6"] and e["result"]["dataQuality"]["obsMissingByStation"]["P6"] == 400
    kept = [json.loads(l) for l in open(home / "pw" / "rows.jsonl")]
    assert {r["station"] for r in kept} == {"P1", "P2", "P3", "P4", "P5"} and len(kept) == 5 * acc["plannedRowsPerStation"]
    dq = json.loads((home / "pw" / R.DATA_QUALITY_FILE).read_text())
    assert dq["dataQuality"]["kept"] == ["P1", "P2", "P3", "P4", "P5"] and dq["accountingBeforeDrop"]["obsMissing"] == 403
    assert e["outputs"]["dataQuality"] == R.sha256_file(str(home / "pw" / R.DATA_QUALITY_FILE))
    seen_rows = {}
    real_score = R.score

    def spy(rws, f, a, d, boot_n=R.BOOT_N):
        seen_rows["stations"] = {r["station"] for r in rws}
        return real_score(rws, f, a, d, boot_n=50)
    monkeypatch.setattr(R, "score", spy)
    capsys.readouterr()
    assert R.main(["score", "--window", "pw", "--out", str(home), "--fit-sha", FIT_SHA]) == 0
    res = json.loads((home / "pw" / R.RESULT_FILE).read_text())
    assert seen_rows["stations"] == {"P1", "P2", "P3", "P4", "P5"} and res["dataQuality"]["dropped"] == ["P6"]
    assert res["outcome"] in ("SUPPORTED", "NOT_SUPPORTED") and res["bootstrap"]["seed"] == R.BOOT_SEED
    assert res["windowLabel"] == R.WINDOW_LABEL and res["code"]["r10RunnerSha256"] == R.sha256_file(R10.__file__)
    assert R.main(["score", "--window", "pw", "--out", str(home), "--fit-sha", FIT_SHA]) == 3   # one shot


def test_pw_below_five_stations_after_the_drop_is_incomplete_with_a_record(home, monkeypatch, capsys):
    _bypass_pw_guards(monkeypatch, home.parent)
    _all_pw_months(home, monkeypatch)
    _pw_store_dirs(home)
    rows, acc = _rows_with_missing({"P1": 0, "P2": 0, "P3": 0, "P4": 0, "P5": 400, "P6": 400})
    monkeypatch.setattr(R, "build_rows", lambda w, root, cfg: ([dict(r) for r in rows], dict(acc)))
    assert R.main(["rows", "--window", "pw", "--out", str(home), "--fit-sha", FIT_SHA]) == 0
    assert (home / "pw" / "rows.jsonl").read_text() == ""
    e = R._open_ledger().require("rows", "rows:pw")
    assert e["result"]["dataQuality"]["status"] == "INCOMPLETE" and e["result"]["dataQuality"]["dropped"] == ["P5", "P6"]
    monkeypatch.setattr(R, "guard_fit_sha", lambda led, out, given: (T9._fit(), FIT_SHA))
    assert R.main(["score", "--window", "pw", "--out", str(home), "--fit-sha", FIT_SHA]) == 0
    res = json.loads((home / "pw" / R.RESULT_FILE).read_text())
    assert res["outcome"] == "INCOMPLETE" and "metrics" not in res and "(< 5)" in res["why"]


def test_score_refuses_rows_of_a_dropped_station():
    rows, acc = _rows_with_missing({"S1": 0, "S2": 0, "S3": 0, "S4": 0, "S5": 0, "S6": 1000})
    kept, kacc, rec = R.apply_drop(rows, acc)
    with pytest.raises(R.Refused) as e:
        R.score(rows, T9._fit(), kacc, rec, boot_n=10)                               # the dropped station's rows were not removed
    assert "dropped station" in str(e.value)
    res = R.score(kept, T9._fit(), kacc, rec, boot_n=40)
    assert res["dataQuality"]["dropped"] == ["S6"] and res["bootstrap"]["seed"] == 20261215
    assert R9.bootstrap is R._R9_BOOTSTRAP and R9.WINDOW_LABEL.startswith("HRRR (fit 2024-25 cool season, frozen 8)")   # restored
    r9 = R9.score([dict(r) for r in kept], T9._fit(), kacc, boot_n=40)
    assert r9["metrics"] == res["metrics"] and r9["bootstrap"]["seed"] == 20261213
    assert R.score(kept, {"H-S": {"status": "NOT_FITTED", "reason": "x"}}, kacc, rec)["outcome"] == "NOT_FITTED"


# ---------------------------------------------------------------------------------------- review fixes (PR #291 MED-1, LOW-1..3)
def test_symlinks_under_a_bound_store_or_the_pw_store_are_refused(root, monkeypatch, tmp_path):
    _bound_inputs(root, monkeypatch)
    target = root / R.R10_CAL_STORE_REL / "metar" / "x.json.gz"
    link = root / R.R10_CAL_STORE_REL / "hrrr" / "linked.json.gz"
    os.symlink(target, link)                                                         # a file symlink inside the store
    monkeypatch.setattr(R, "R10_CAL_STORE_TREE_SHA256", PRL.sha256_tree(root / R.R10_CAL_STORE_REL))   # even with a matching hash
    with pytest.raises(R.Refused) as e:
        R.verify_cal_binding(str(root))
    assert "is a symlink" in str(e.value)
    os.unlink(link)
    outside = tmp_path / "outside"
    outside.mkdir()
    os.symlink(outside, root / R.R9_CAL_STORE_REL / "grids")                         # a folder symlink: os.walk would not hash it
    monkeypatch.setattr(R, "R10_CAL_STORE_TREE_SHA256", PRL.sha256_tree(root / R.R10_CAL_STORE_REL))
    monkeypatch.setattr(R, "R9_CAL_STORE_TREE_SHA256", PRL.sha256_tree(root / R.R9_CAL_STORE_REL))
    with pytest.raises(R.Refused) as e:
        R.verify_cal_binding(str(root))
    assert "grids" in str(e.value) and "is a symlink" in str(e.value)
    sroot = root / R.OUT_NAME / "pw" / "store"
    (sroot / "metar").mkdir(parents=True)
    os.symlink(outside, sroot / "hrrr")
    with pytest.raises(R.Refused) as e:
        R.compute_rows(str(sroot), str(root / R.OUT_NAME), {}, "x" * 64, 1)
    assert "is a symlink" in str(e.value)
    p = _pw5_file(root, monkeypatch)
    real = p.parent / "real-pw5.json"                                                # inside R10's folder: only the symlink check stops it
    real.write_bytes(p.read_bytes())
    p.unlink()
    os.symlink(real, p)
    with pytest.raises(R.Refused) as e:
        R.read_pw5(str(root))
    assert "is a symlink" in str(e.value)


def test_station_files_are_parsed_from_the_bytes_that_were_hashed(root, monkeypatch):
    _bound_inputs(root, monkeypatch)
    reads = []
    real_open = open

    def counting_open(path, *a, **k):
        if str(path).endswith((".json",)) and "wsw-2026-12-12-r10" in str(path):
            reads.append(str(path))
        return real_open(path, *a, **k)
    monkeypatch.setattr("builtins.open", counting_open)
    R.cal_configs(str(root))
    R.read_pw5(str(root))
    assert sorted(reads) == sorted([str(root / R.R10_CAL_STATIONS_REL), str(root / R.R10_PW5_STATIONS_REL)])   # one read each


def test_fit_retry_after_a_mid_fit_exception_accepts_the_identical_data_quality_file(root, monkeypatch):
    _bound_inputs(root, monkeypatch)
    out = root / R.OUT_NAME
    monkeypatch.setattr(R, "cal_union", lambda r: _fitted_union())
    hashes = R.verify_cal_binding(str(root))
    real_write = R.write_or_same
    calls = {"n": 0}

    def flaky(path, body):
        if path.endswith(R.FIT_FILE) and calls["n"] == 0:
            calls["n"] += 1
            raise OSError("SYNTHETIC disk error after the data-quality file")
        return real_write(path, body)
    monkeypatch.setattr(R, "write_or_same", flaky)
    with pytest.raises(OSError):
        R.compute_fit(str(root), str(out), hashes, R.REGISTERED_SHA256, 1)
    dq_path = out / "cal" / R.DATA_QUALITY_FILE
    assert dq_path.exists() and not (out / R.FIT_FILE).exists()
    outputs, result = R.compute_fit(str(root), str(out), hashes, R.REGISTERED_SHA256, 2)     # the retry succeeds
    fit = json.loads((out / R.FIT_FILE).read_text())
    assert fit["runNumber"] == 2 and fit["dataQualitySha256"] == R.sha256_file(str(dq_path)) and result["runNumber"] == 2
    (out / R.FIT_FILE).unlink()
    dq_path.write_text(dq_path.read_text().replace('"OK"', '"TAMPERED"', 1))
    with pytest.raises(R.Refused) as e:
        R.compute_fit(str(root), str(out), hashes, R.REGISTERED_SHA256, 3)            # a different file is never overwritten
    assert "different content" in str(e.value)


def test_rows_retry_after_a_mid_write_exception_accepts_identical_files(root, monkeypatch):
    out = root / R.OUT_NAME
    sroot = out / "pw" / "store"
    sroot.mkdir(parents=True)
    rows, acc = _rows_with_missing({"P1": 0, "P2": 0, "P3": 0, "P4": 0, "P5": 0, "P6": 400})
    monkeypatch.setattr(R, "build_rows", lambda w, r, cfg: ([dict(x) for x in rows], dict(acc)))
    real_write = R.write_or_same
    calls = {"n": 0}

    def flaky(path, body):
        if path.endswith("accounting.json") and calls["n"] == 0:
            calls["n"] += 1
            raise OSError("SYNTHETIC disk error")
        return real_write(path, body)
    monkeypatch.setattr(R, "write_or_same", flaky)
    with pytest.raises(OSError):
        R.compute_rows(str(sroot), str(out), {}, "x" * 64, 1)
    assert (out / "pw" / "rows.jsonl").exists() and not (out / "pw" / "accounting.json").exists()
    outputs, summary = R.compute_rows(str(sroot), str(out), {}, "x" * 64, 2)
    assert summary["dataQuality"]["dropped"] == ["P6"] and summary["runNumber"] == 2 and (out / "pw" / "accounting.json").exists()


def test_cli_retry_after_a_mid_fit_exception_is_refused_by_the_ledger_not_by_the_files(home, monkeypatch, capsys):
    """The run ledger treats a second public 'Run start:' for fit:cal as a REPEAT (one-shot rule); the leftover files no longer are
    the reason a retry stops."""
    _bound_inputs(home.parent, monkeypatch)
    monkeypatch.setattr(R, "cal_union", lambda r: _fitted_union())
    real_write = R.write_or_same
    calls = {"n": 0}

    def flaky(path, body):
        if path.endswith(R.FIT_FILE) and calls["n"] == 0:
            calls["n"] += 1
            raise R.Refused("REFUSED: SYNTHETIC failure after the data-quality file")
        return real_write(path, body)
    monkeypatch.setattr(R, "write_or_same", flaky)
    assert R.main(["fit", "--out", str(home)]) == 3
    assert any(e["key"] == "fit:cal" and e["status"] == PRL.ABORTED for e in R._open_ledger().entries())
    capsys.readouterr()
    assert R.main(["fit", "--out", str(home)]) == 3
    err = capsys.readouterr().err
    assert "REPEAT" in err and "already exists" not in err


def test_a_store_changed_during_the_union_refuses_and_aborts_fit(home, monkeypatch, capsys):
    root = home.parent
    _union_setup(root, monkeypatch, r9_missing={"8A1": 32, "15M": 10, "9A4": 5}, r10_missing={"SEM": 6})
    real_build = R.build_rows

    def mutating(window, store, cfg):
        res = real_build(window, store, cfg)
        (root / R.R10_CAL_STORE_REL / "metar" / "late.json.gz").write_bytes(b"SYNTHETIC LATE WRITE")
        return res
    monkeypatch.setattr(R, "build_rows", mutating)
    capsys.readouterr()
    assert R.main(["fit", "--out", str(home)]) == 3
    assert "changed while it was read" in capsys.readouterr().err
    es = [e for e in R._open_ledger().entries() if e["key"] == "fit:cal"]
    assert [e["status"] for e in es][-1] == PRL.ABORTED and not any(e["status"] == PRL.COMPLETED for e in es)
    assert not (home / R.FIT_FILE).exists() and not (home / "cal" / R.DATA_QUALITY_FILE).exists()


def test_one_fit_through_the_real_union_and_binding_on_synthetic_stores(home, monkeypatch):
    root = home.parent
    _union_setup(root, monkeypatch, r9_missing={"8A1": 32, "15M": 10, "9A4": 5}, r10_missing={"SEM": 6})
    assert R.main(["fit", "--out", str(home)]) == 0
    e = R._open_ledger().require("fit", "fit:cal")
    fit = json.loads((home / R.FIT_FILE).read_text())
    dq = json.loads((home / "cal" / R.DATA_QUALITY_FILE).read_text())
    kept = ["4A6", "DCU", "HSV", "IIY", "MSL", "SNH", "SXS"]
    assert fit["calStations"] == kept and sorted(fit["dataQuality"]["dropped"]) == ["15M", "8A1", "9A4", "SEM"]
    assert fit["calStores"]["r9Store"] == R.R9_CAL_STORE_TREE_SHA256 and fit["overlap"]["agree"]
    assert fit["accounting"]["plannedRows"] == 7 * 160 and fit["dataQualitySha256"] == e["outputs"]["dataQuality"]
    assert fit["H-S"]["status"] == "NOT_FITTED" and "(< 5000" in fit["H-S"]["reason"]     # 1120 synthetic rows: below R9's minimum
    assert dq["dataQuality"]["kept"] == kept and "runNumber" not in dq and e["result"]["dataQuality"]["kept"] == kept
    bound = {k for x in R._open_ledger().entries() if x["status"] == PRL.INPUTS_BOUND for k in x["inputs"]}
    assert {"r9CalStore", "r10CalStore", "r10CalStations", "lakes.json", "runner", "r10Runner"} <= bound
