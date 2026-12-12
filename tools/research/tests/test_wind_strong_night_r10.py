"""Tests for tools/research/wind_strong_night_r10.py (protocol WSW-2026-12-12-R10).
No test reaches GitHub or the network: #51 is a fake issue and every listing, inventory, row and observation below is invented.
Tests that need numpy or eccodes skip without them (the CI foundation job has neither)."""
import datetime as dt
import json
import math
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import protocol_run_ledger as PRL  # noqa: E402
import wind_strong_night_r10 as R  # noqa: E402
import wind_strong_night_r9 as R9  # noqa: E402
import wind_strong_night_r8 as R8  # noqa: E402
import wind_strong_wind as WSW  # noqa: E402
import test_wind_strong_night_r8 as T8  # noqa: E402  (R8's synthetic listing helpers, reused)
import test_wind_strong_night_r9 as T9  # noqa: E402  (R9's synthetic rows, grids and stores, reused)

UTC = dt.timezone.utc


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.delenv(PRL.ENV_ROOT, raising=False)
    monkeypatch.setattr(PRL, "_gh_api", lambda path: (_ for _ in ()).throw(AssertionError(f"real gh reached: {path}")))
    monkeypatch.setattr(R, "_sleep", lambda s: None)
    monkeypatch.setattr(R, "_utcnow", lambda: dt.datetime(2026, 12, 13, 10, 5, tzinfo=UTC))
    for mod in (R, R9, R8):
        monkeypatch.setattr(mod, "fetch_metadata", lambda budget, opener=None: (_ for _ in ()).throw(AssertionError("network reached")))
    R9._GRID_SHA.clear()
    R9._NEAREST.clear()


@pytest.fixture
def home(tmp_path, monkeypatch):
    root = tmp_path / "Sector Research" / "wind-brain"
    out = root / R.OUT_NAME
    out.mkdir(parents=True)
    issue = T8.Issue()
    monkeypatch.setattr(R, "_open_ledger", lambda forbid_under=(): PRL.Ledger(root, R.PROTOCOL_ID, R.REGISTERED_SHA256, forbid_under,
                                                                          result_steps=R.RESULT_STEPS, gh=issue))
    monkeypatch.setattr(R, "publish", lambda led, key, kind, text: issue.post(text) or "posted")
    assert R.main(["anchor"]) == 0
    return out


# --------------------------------------------------------------------------------------------------------------- fixtures
LAKES = json.load(open(WSW.LAKES_JSON))["stations"]
FROZEN_NET = {"15M": "MS", "SNH": "TN"}                     # the others are listed in AL_ASOS (HSV is already in R8's listings)
R9_SYNTH = [(sid, 29.0, -88.0 + 0.4 * i, st) for i, (sid, st) in
            enumerate(zip(R.R9_PW4_IDS, ("GA", "MS", "AL", "MS", "GA", "GA", "AL", "AL")))]
CAL_FAIL = {"8A1", "15M", "9A4", "HDL"}                     # the SYNTHETIC presence failures among the 16 candidates


def _networks(drop=(), late=()):
    """R9's SYNTHETIC listings, plus the frozen 8 at their lakes.json coordinates (8A1: archive_begin 2025-08-13 and no attributes;
    15M: no GHCNH_ID; 9A4: a low 2024-10 count in the inventory), R6's HDL offline, R9's PW4 ids (about 29.0 N) and NEAR9, a candidate
    10 km from R9's AGS. `late` ids get archive_begin 2024-10-08 (one day after the first CAL valid date)."""
    nets = T9._networks()
    for sid in R.FROZEN_IDS:
        if sid == "HSV":
            continue
        s = LAKES[sid]
        kw = {"ab": "2025-08-13", "attrs": {}} if sid == "8A1" else {"attrs": {"METAR_RESET_MINUTE": "55"}} if sid == "15M" else {}
        nets[f"{FROZEN_NET.get(sid, 'AL')}_ASOS"].append(T8._feature(sid, s["lat"], s["lon"], **kw))
    nets["AL_ASOS"] = [T8._feature("HDL", 28.0, -84.0, online=False, end="2025-04-07") if f["id"] == "HDL" else f for f in nets["AL_ASOS"]]
    for sid, lat, lon, st in R9_SYNTH:
        nets[f"{st}_ASOS"].append(T8._feature(sid, lat, lon))
    nets["TN_ASOS"].append(T8._feature("NEAR9", 29.0, -88.0 + 10.0 / (111.32 * math.cos(math.radians(29.0)))))
    for net in nets:
        nets[net] = [dict(f, properties=dict(f["properties"], archive_begin="2024-10-08")) if f["id"] in late else f
                     for f in nets[net] if f["id"] not in drop]
    return nets


def _inventory(nets, low=("LOW",), low_oct24=("9A4",)):
    """GHCNh counts for 2024, 2025 and 2026 (2026: January and February only, so R8's lag check passes)."""
    lines = ["GHCNh_ID    YEAR    JAN   FEB   MAR   APR   MAY   JUN   JUL   AUG   SEP   OCT   NOV   DEC"]
    for feats in nets.values():
        for f in feats:
            g = (f["properties"]["attributes"] or {}).get("GHCNH_ID")
            if not g:
                continue
            c = 300 if f["id"] in low else 900
            y24 = [c] * 12
            if f["id"] in low_oct24:
                y24[9] = 700                                 # 2024-10 needs 24 x 31 = 744
            lines.append(f"{g} 2024 " + " ".join(map(str, y24)))
            lines.append(f"{g} 2025 " + " ".join([str(c)] * 12))
            lines.append(f"{g} 2026 " + " ".join([str(c), str(c)] + ["0"] * 10))
    return "\n".join(lines) + "\n"


def _raw(nets):
    raw = T8._raw(nets)
    raw["ghcnh-inventory.txt"] = _inventory(nets).encode()
    return raw


def _pinned_files(tmp_path, monkeypatch):
    r6, r7, r8, csv = T9._pinned_files(tmp_path, monkeypatch)
    p = tmp_path / "r9-pw4-stations.json"
    p.write_text(json.dumps({"stations": [{"id": s, "lat": la, "lon": lo, "network": f"{st}_ASOS"} for s, la, lo, st in R9_SYNTH]}))
    monkeypatch.setattr(R, "R9_PW4_STATIONS_SHA256", R.sha256_file(str(p)))
    return r6, r7, r8, p, csv


def _parsed(raw, years=None):
    listings = {n: WSW.parse_network_listing(raw[n], n) for n in WSW.PW_NETWORKS + WSW.COORD_NETWORKS}
    presence = {n: R8.parse_presence(raw[n], n) for n in WSW.PW_NETWORKS}
    text = raw["ghcnh-inventory.txt"].decode()
    inv = R8.parse_ghcnh_inventory(text, years=years) if years else R8.parse_ghcnh_inventory(text)
    return listings, presence, inv


def _cal_inputs(tmp_path, monkeypatch, drop=(), late=()):
    raw = _raw(_networks(drop, late))
    r6 = _pinned_files(tmp_path, monkeypatch)[0]
    cands = R.cal_candidates(R8.read_pinned_stations(str(r6), R8.R6_PW_STATIONS_SHA256, R8.R6_PW_IDS, "R6 PW"))
    listings, presence, inv = _parsed(raw, R.CAL_INVENTORY_YEARS)
    return listings, presence, inv, cands


def _cal_args(home, tmp_path, monkeypatch, drop=(), late=()):
    raw = _raw(_networks(drop, late))
    r6, r7, r8, r9, csv = _pinned_files(tmp_path, monkeypatch)
    monkeypatch.setattr(R, "fetch_metadata", lambda budget, opener=None: dict(raw))
    cal = ["select", "--window", "cal", "--out", str(home), "--r6-pw-stations", str(r6)]
    pw = ["select", "--window", "pw", "--out", str(home), "--r6-pw-stations", str(r6), "--r7-pw2-stations", str(r7),
          "--r8-pw3-stations", str(r8), "--r9-pw4-stations", str(r9), "--w-now-3-stations", str(csv)]
    return cal, pw, raw


def _fetch(window, month, home, *extra):
    return ["fetch", "--window", window, "--month", month, "--out", str(home), "--min-free-gb", "0", *extra]


# ------------------------------------------------------------------------------------------------------------------ protocol
def test_protocol_is_pinned_and_matches_runner_constants():
    proto, sha = R.load_protocol()
    side = open(R.PROTOCOL + ".sha256").read().split()
    assert sha == R.REGISTERED_SHA256 == side[0] and side[1] == os.path.basename(R.PROTOCOL)
    assert proto["protocolId"] == R.PROTOCOL_ID == "WSW-2026-12-12-R10" and proto["status"] == "PRE-REGISTERED"
    assert proto["labels"] == R.LABELS and proto["supersedes"] == []
    rb = proto["runBinding"]
    assert set(rb["resultSteps"]) == R.RESULT_STEPS and rb["keys"] == R.ledger_keys() and "h2" not in json.dumps(rb["keys"])
    assert rb["order"].startswith("anchor -> select:cal -> select:pw") and "cal-check (no ledger) -> fit:cal" in rb["order"]
    assert all(x in rb["guards"] for x in ("wsw-2026-12-12-r10", "wsw-2026-12-12-r9", "wsw-2026-12-12-r8", "wsw-2026-12-12-r7b"))
    assert f"sha256('{R.PW_SALT}' + id)" in proto["pw5Stations"]["selection"]
    assert R.R9_PW4_STATIONS_SHA256 in json.dumps(proto["pw5Stations"]) and all(i in json.dumps(proto["pw5Stations"]) for i in R.R9_PW4_IDS)
    cs = proto["calStations"]
    assert "2024-10-07" in cs["presenceRule"] and "2024-10, 2024-11, 2024-12, 2025-01, 2025-02, 2025-03" in cs["presenceRule"]
    assert "At least 5" in cs["selection"] and R.MIN_CAL_STATIONS == 5 and R.CAL_ARCHIVE_BEGIN_MAX == "2024-10-07"
    assert all(i in cs["candidates"] for i in R.FROZEN_IDS + R8.R6_PW_IDS + R8.R7_PW2_IDS)
    assert "exactly 2000 resamples, seed 20261214" in proto["scoring"]["uncertainty"] and (R.BOOT_N, R.BOOT_SEED) == (2000, 20261214)
    rel = {x["protocolId"]: x for x in proto["relatedProtocols"]}
    assert rel["WSW-2026-12-12-R9"]["sha256"] == R9.REGISTERED_SHA256 and rel["WSW-2026-12-12-R8"]["sha256"] == R8.REGISTERED_SHA256
    assert "7651475040" in rel["WSW-2026-12-12-R9"]["relation"] and "NOT a recovery of R9" in rel["WSW-2026-12-12-R9"]["relation"]
    assert "unread and unused" in rel["WSW-2026-12-12-R9"]["relation"] and "7647270834" in rel["WSW-2026-12-12-R8"]["relation"]
    assert "NOT_FITTED" in rel["WSW-2026-12-12-R8"]["relation"]
    de = proto["dataExaminedBeforeRegistration"]
    by = de["a_r9Cal9Completeness"]["obsMissingByStationAndValidMonth"]
    assert by["8A1"]["total"] == 7040 and by["15M"]["total"] == 3380 and by["9A4"]["total"] == 1135
    assert de["a_r9Cal9Completeness"]["obsMissing"] == 12000 and "No speed value" in de["a_r9Cal9Completeness"]["what"]
    assert "2025-08-13" in de["b_8a1ArchiveBegin"] and set(de["c_metadataRead"]["calPresenceByCandidate"]) == set(R.FROZEN_IDS + R8.R6_PW_IDS)
    assert proto["windows"]["H2"]["role"].startswith("NONE") and proto["windows"]["CAL"]["nightValidDates"] == ["2024-10-07", "2025-03-31"]
    assert proto["windows"]["PW"]["nightValidDates"] == ["2025-10-07", "2026-02-28"]
    assert proto["budget"]["downloadBytesPerWindow"] == R.BUDGET_BYTES and proto["budget"]["projectedStopBytes"] == R.PROJECTED_STOP_BYTES
    with pytest.raises(R.Refused):
        R.load_protocol(R9.PROTOCOL)


def test_changed_protocol_is_refused(tmp_path):
    p = tmp_path / "x.protocol.json"
    p.write_bytes(open(R.PROTOCOL, "rb").read() + b" ")
    with pytest.raises(R.Refused):
        R.load_protocol(str(p))


def test_r6_r8_r9_are_untouched_and_r9s_method_is_reused():
    assert R9.load_protocol()[0]["protocolId"] == "WSW-2026-12-12-R9" and R9.PW_SALT == "WSW-2026-12-12-R9|"
    assert R9.BOOT_SEED == 20261213 and R9.PROTOCOL_ID == "WSW-2026-12-12-R9" and R8.PW3_SALT == "WSW-2026-12-12-R8|"
    assert WSW.PW_SALT == "WSW-2026-11-25-R6|" and WSW.PW_COUNT == 8
    assert R8.PRESENCE_MONTHS == ((2025, 10), (2025, 11), (2025, 12), (2026, 1), (2026, 2))
    assert R.fit_logistic is R9.fit_logistic and R.fit_model is R9.fit_model and R.features is R9.features and R.forecasts is R9.forecasts
    assert R.FEATURES == R9.FEATURES and (R.SMOKE_MIN_STORED, R.FETCH_RETRIES, R.MIN_PW_STATIONS) == (30, 2, 6)


def test_import_stays_offline():
    code = ("import sys; sys.path.insert(0, %r); import wind_strong_night_r10; "
            "assert not {'numpy', 'eccodes', 'sector_wind'} & set(sys.modules)") % os.path.dirname(HERE)
    subprocess.run([sys.executable, "-c", code], check=True)


def test_windows_keys_and_plan():
    assert R.night_pairs("cal") == R9.night_pairs("cal9") and len(R.night_pairs("cal")) == 7040
    assert R.night_pairs("pw") == R9.night_pairs("pw") and len(R.night_pairs("pw")) == 5800
    assert R.FETCH_MONTHS["cal"] == ("2024-10", "2024-11", "2024-12", "2025-01", "2025-02", "2025-03")
    assert R.key_for("select", "cal") == "select:cal" and R.key_for("fit", "cal") == "fit:cal" and R.key_for("fetch", "cal", "2024-10") == "fetch:cal:2024-10"
    for bad in (lambda: R.key_for("fit", "pw"), lambda: R.key_for("fetch", "cal9", "2024-10"), lambda: R.night_pairs("cal9"),
                lambda: R.night_pairs("h2"), lambda: R.month_pairs("cal", "smoke"), lambda: R.key_for("select", "h2")):
        with pytest.raises(R.Refused):
            bad()
    assert R.store_root("/x", "cal") == os.path.join("/x", "cal9", "store") and R.store_root("/x", "pw") == os.path.join("/x", "pw", "store")
    for w in R.WINDOWS:
        p = R.plan(w)
        assert p["window"] == w and p["estimatedBytes"] < R.PROJECTED_STOP_BYTES < p["budgetBytes"]


def test_out_folder_must_be_r10s_own(tmp_path):
    for bad in ("wsw-2026-12-12-r9", "wsw-2026-12-12-r8", "wsw-2026-12-12-r7b", "wsw-2026-12-11-r7", "wsw-2026-11-25-r6"):
        with pytest.raises(R.Refused):
            R.guard_r10_out(str(tmp_path / bad))
        with pytest.raises(R.Refused):
            R.guard_r10_out(str(tmp_path / bad / R.OUT_NAME))
    assert R.guard_r10_out(str(tmp_path / R.OUT_NAME)).endswith(R.OUT_NAME)


# ------------------------------------------------------------------------------------------------------------ CAL selection
def test_cal_selection_keeps_every_candidate_that_passes_every_cal_month(tmp_path, monkeypatch):
    sel = R.select_cal(*_cal_inputs(tmp_path, monkeypatch))
    ids = {s["id"] for s in sel["stations"]}
    assert sel["status"] == "SELECTED" and ids == set(R.FROZEN_IDS + R8.R6_PW_IDS) - CAL_FAIL and sel["stationCount"] == 12
    why = {f["id"]: f["why"] for f in sel["presenceFailed"]}
    assert set(why) == CAL_FAIL and "archive_begin 2025-08-13" in why["8A1"] and why["15M"] == "no GHCNH_ID"
    assert "2024-10 count 700 < 744" in why["9A4"] and why["HDL"] == "IEM online false"
    assert not ids & set(R8.R7_PW2_IDS + R.R9_PW4_IDS)
    snh = next(s for s in sel["stations"] if s["id"] == "SNH")
    assert (snh["lat"], snh["lon"], snh["source"], snh["network"]) == (LAKES["SNH"]["lat"], LAKES["SNH"]["lon"], "frozen 8", "TN_ASOS")
    assert snh["ghcnhCounts"] == {f"{y}-{m:02d}": 900 for y, m in R.CAL_PRESENCE_MONTHS}
    iiy = next(s for s in sel["stations"] if s["id"] == "IIY")
    assert (iiy["lat"], iiy["lon"], iiy["source"]) == (28.6, -84.0, "R6 PW")       # R6's pinned file coordinates
    cfg = R.cal_config({"stations": sel["stations"]})
    assert set(cfg["stations"]) == ids and cfg["lakes"] == {} and cfg["stations"]["SNH"]["network"] == "IEM TN_ASOS"
    assert R8.PRESENCE_MONTHS == ((2025, 10), (2025, 11), (2025, 12), (2026, 1), (2026, 2))   # restored


def test_cal_presence_needs_archive_begin_by_the_first_cal_date_and_the_2024_counts(tmp_path, monkeypatch):
    sel = R.select_cal(*_cal_inputs(tmp_path, monkeypatch, late=("HSV",)))
    why = {f["id"]: f["why"] for f in sel["presenceFailed"]}
    assert "archive_begin 2024-10-08 is not on or before 2024-10-07" in why["HSV"]
    listings, presence, inv, cands = _cal_inputs(tmp_path, monkeypatch)
    inv25 = R8.parse_ghcnh_inventory(_inventory(_networks()), years=(2025, 2026))        # no 2024 rows: every station fails
    assert R.select_cal(listings, presence, inv25, cands)["status"] == "NOT_EVALUABLE"
    sel = R.select_cal(listings, {n: {} for n in presence}, inv, cands)
    assert sel["status"] == "NOT_EVALUABLE" and all(f["why"] == "not in the presence listing" for f in sel["presenceFailed"] if f["id"] != "8A1")
    dup = dict(listings, TN_ASOS=dict(listings["TN_ASOS"], HSV=listings["AL_ASOS"]["HSV"]))
    with pytest.raises(R.Refused):
        R.select_cal(dup, presence, inv, cands)


def test_cal_selection_is_not_evaluable_below_five(tmp_path, monkeypatch):
    drop = ("4A6", "DCU", "HSV", "MSL", "IIY", "HSA", "M08")                         # 12 - 7 = 5 pass: still SELECTED
    assert R.select_cal(*_cal_inputs(tmp_path, monkeypatch, drop=drop))["stationCount"] == 5
    few = R.select_cal(*_cal_inputs(tmp_path, monkeypatch, drop=drop + ("CWV",)))
    assert few["status"] == "NOT_EVALUABLE" and few["stations"] == [] and few["stationCount"] == 0
    assert sorted(few["passedBelowMinimum"]) == ["4A7", "SEM", "SNH", "SXS"] and "(< 5)" in few["why"]
    assert {f["id"] for f in few["presenceFailed"]} >= CAL_FAIL | {"CWV", "HSV"}
    assert next(f for f in few["presenceFailed"] if f["id"] == "HSV")["why"] == "not in the IEM AL/TN/MS/GA listings"
    with pytest.raises(R.Refused):
        R.cal_config({"stations": [{"id": "X", "network": "AL_ASOS", "lat": 1.0, "lon": 1.0}] * 4})


def test_cal_candidates_never_include_r7_pw2_or_r9_pw4(monkeypatch):
    r6 = [{"id": s, "lat": 30.0, "lon": -85.0} for s in R8.R6_PW_IDS]
    assert [c["id"] for c in R.cal_candidates(r6)] == list(R.FROZEN_IDS) + list(R8.R6_PW_IDS)
    with pytest.raises(R.Refused):
        R.cal_candidates(r6[:-1])                                                    # not exactly R6's 8
    for banned in ("RNC", "AGS"):                                                    # an R7 PW2 id, an R9 PW4 id
        monkeypatch.setattr(R8, "R6_PW_IDS", R8.R6_PW_IDS[:-1] + (banned,))
        with pytest.raises(R.Refused) as e:
            R.cal_candidates(r6[:-1] + [{"id": banned, "lat": 30.0, "lon": -85.0}])
        assert "R7 PW2 or R9 PW4" in str(e.value)


# ------------------------------------------------------------------------------------------------------------- PW5 selection
def _pw_inputs(tmp_path, monkeypatch, cal_extra=(), drop=()):
    raw = _raw(_networks(drop))
    r6, r7, r8, r9, csv = _pinned_files(tmp_path, monkeypatch)
    listings, presence, inv = _parsed(raw)
    extra = R8.read_pinned_stations(str(r6), R8.R6_PW_STATIONS_SHA256, R8.R6_PW_IDS, "R6 PW") + \
        R8.read_pinned_stations(str(r7), R8.R7_PW2_STATIONS_SHA256, R8.R7_PW2_IDS, "R7 PW2") + \
        R8.read_pinned_stations(str(r8), R9.R8_PW3_STATIONS_SHA256, R9.R8_PW3_IDS, "R8 PW3") + \
        R8.read_pinned_stations(str(r9), R.R9_PW4_STATIONS_SHA256, R.R9_PW4_IDS, "R9 PW4") + list(cal_extra)
    return listings, presence, inv, WSW.read_w_now_3(str(csv)), extra


def test_pw5_selection_excludes_r9_pw4_r7_pw2_the_cal_stations_and_their_buffers(tmp_path, monkeypatch):
    calx = [{"id": "CALX", "lat": 28.0, "lon": -87.6, "why": "R10 CAL"}]             # 0 km from candidate A01
    sel = R.select_pw5(*_pw_inputs(tmp_path, monkeypatch, cal_extra=calx))
    ids = [s["id"] for s in sel["stations"]]
    assert sel["status"] == "SELECTED" and len(ids) == 8
    assert not set(ids) & set(R8.R6_PW_IDS + R8.R7_PW2_IDS + R9.R8_PW3_IDS + R.R9_PW4_IDS + R.FROZEN_IDS + ("NEAR7", "NEAR8", "NEAR9", "A01"))
    dropped = {d["id"]: d["why"] for d in sel["dropped"]}
    assert all(dropped[i] == "excluded id" for i in R.R9_PW4_IDS + R8.R7_PW2_IDS)
    assert "AGS" in dropped["NEAR9"] and "R9 PW4" in dropped["NEAR9"] and "R7 PW2" in dropped["NEAR7"]
    assert "CALX" in dropped["A01"] and "R10 CAL" in dropped["A01"]
    assert all(s["rankKey"] == R.sha256_bytes((R.PW_SALT + s["id"]).encode()) for s in sel["stations"])
    assert R9.PW_SALT == "WSW-2026-12-12-R9|" and R8.PW3_SALT == "WSW-2026-12-12-R8|" and WSW.PW_COUNT == 8   # restored
    r9_sel = R9.select_pw4(*_pw_inputs(tmp_path, monkeypatch, cal_extra=calx))
    assert [s["id"] for s in r9_sel["stations"]] != ids                             # R10's salt, a different walk
    cfg = R.pw5_config({"stations": sel["stations"]})
    assert cfg["version"] == "WSW-2026-12-12-R10 PW5 stations" and set(cfg["lakes"]) == {f"pw-{i}" for i in ids}


def test_pw5_selection_keeps_seven_and_six_and_is_not_evaluable_below_six(tmp_path, monkeypatch):
    ga_ms = [f"G0{k}" for k in range(1, 7)] + [f"M0{k}" for k in range(2, 7)]
    assert R.select_pw5(*_pw_inputs(tmp_path, monkeypatch, drop=ga_ms))["stationCount"] == 7
    assert R.select_pw5(*_pw_inputs(tmp_path, monkeypatch, drop=ga_ms + ["M01"]))["stationCount"] == 6
    few = R.select_pw5(*_pw_inputs(tmp_path, monkeypatch, drop=ga_ms + ["M01", "T01", "T02", "T03", "T04", "T05"]))
    assert few["status"] == "NOT_EVALUABLE" and few["stations"] == [] and "fewer than 6" in few["why"] and WSW.PW_COUNT == 8


def test_pw5_selection_refuses_a_chosen_excluded_id(tmp_path, monkeypatch):
    listings, presence, inv, w3, extra = _pw_inputs(tmp_path, monkeypatch)
    sel = R.select_pw5(listings, presence, inv, w3, extra)
    real = R9.select_pw4
    monkeypatch.setattr(R9, "select_pw4", lambda *a: dict(sel, stations=sel["stations"][:-1] + [
        dict(sel["stations"][-1], id="AGS", rankKey=R.sha256_bytes((R.PW_SALT + "AGS").encode()))]))
    with pytest.raises(R.Refused):
        R.select_pw5(listings, presence, inv, w3, extra)
    monkeypatch.setattr(R9, "select_pw4", real)


# --------------------------------------------------------------------------------------------------------- CLI: select steps
def test_select_cal_then_select_pw_are_one_shot_result_steps(home, tmp_path, monkeypatch, capsys):
    cal, pw, raw = _cal_args(home, tmp_path, monkeypatch)
    assert R.main(pw) == 3                                                           # select:pw before select:cal
    assert "no counted CAL station selection" in capsys.readouterr().err
    assert R.main(cal[:-2]) == 3                                                     # R6's pinned file is required
    assert R.main(cal) == 0
    led = R._open_ledger()
    e = led.require("select", "select:cal")
    path = home / "cal" / R.CAL_STATIONS_FILE
    doc = json.loads(path.read_text())
    assert e["outputs"]["stations"] == R.sha256_file(str(path)) and e["result"]["status"] == "SELECTED" and e["result"]["stationCount"] == 12
    assert set(e["result"]["presenceFailed"]) == CAL_FAIL
    assert doc["schema"] == R.CAL_STATIONS_SCHEMA and doc["labels"] == R.LABELS and doc["rule"]["minimum"] == 5
    assert doc["metadata"]["ghcnh-inventory.txt"]["sha256"] == R.sha256_bytes(raw["ghcnh-inventory.txt"])
    assert (home / "cal" / "metadata" / "AL_ASOS.geojson").exists() and set(doc["config"]["stations"]) == {s["id"] for s in doc["stations"]}
    R.guard_confirmed(led, "select", "select:cal", "cal")                             # posted and confirmed on the fake #51
    assert R.main(cal) == 3                                                          # one shot
    assert R.main(pw[:-2]) == 3                                                      # every pinned file is required
    capsys.readouterr()
    assert R.main(pw) == 0
    e = R._open_ledger().require("select", "select:pw")
    pdoc = json.loads((home / "pw" / R.STATIONS_FILE).read_text())
    assert e["result"]["status"] == "SELECTED" and len(pdoc["stations"]) == 8 and pdoc["schema"] == R.STATIONS_SCHEMA
    chosen = {s["id"] for s in pdoc["stations"]}
    assert not chosen & ({s["id"] for s in doc["stations"]} | set(R.R9_PW4_IDS) | set(R8.R7_PW2_IDS) | {"NEAR9"})
    src = pdoc["exclusionSources"]
    assert src["r9Pw4Stations"]["sha256"] == R.R9_PW4_STATIONS_SHA256 and src["calStations"]["sha256"] == R.sha256_file(str(path))
    assert sorted(src["calStations"]["ids"]) == sorted(s["id"] for s in doc["stations"])
    assert {"R9 PW4", "R10 CAL"} <= set(pdoc["rule"]["excluded"]) and pdoc["rule"]["salt"] == R.PW_SALT
    assert R.main(pw) == 3


def test_select_pw_refuses_after_a_not_evaluable_cal_selection_and_nothing_is_fetched(home, tmp_path, monkeypatch, capsys):
    cal, pw, _ = _cal_args(home, tmp_path, monkeypatch, drop=("4A6", "DCU", "HSV", "MSL", "IIY", "HSA", "M08", "CWV"))
    assert R.main(cal) == 0
    doc = json.loads((home / "cal" / R.CAL_STATIONS_FILE).read_text())
    assert doc["status"] == "NOT_EVALUABLE" and doc["stations"] == [] and "config" not in doc and len(doc["passedBelowMinimum"]) == 4
    capsys.readouterr()
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
    for cmd in (pw, _fetch("cal", "2024-10", home), ["fit", "--out", str(home)]):
        assert R.main(cmd) == 3
        assert "NOT_EVALUABLE" in capsys.readouterr().err
    assert not any(e["step"] != "select" for e in R._open_ledger().entries() if e["step"])
    with pytest.raises(R.Refused):
        R.read_cal_stations(str(home / "cal" / R.CAL_STATIONS_FILE))               # cal-check refuses it too


def test_a_not_evaluable_pw_selection_stops_every_fetch_and_the_fit(home, tmp_path, monkeypatch, capsys):
    ga_ms = [f"G0{k}" for k in range(1, 7)] + [f"M0{k}" for k in range(1, 7)] + ["T01", "T02", "T03", "T04", "T05"]
    cal, pw, _ = _cal_args(home, tmp_path, monkeypatch, drop=ga_ms)
    assert R.main(cal) == 0 and R.main(pw) == 0
    assert json.loads((home / "pw" / R.STATIONS_FILE).read_text())["status"] == "NOT_EVALUABLE"
    capsys.readouterr()
    for cmd in (_fetch("cal", "2024-10", home), ["fit", "--out", str(home)]):
        assert R.main(cmd) == 3
        assert "select:pw result is NOT_EVALUABLE" in capsys.readouterr().err


def test_select_pw_needs_the_confirmed_cal_result():
    done = [{"step": "select", "key": "select:cal", "status": PRL.COMPLETED}]
    with pytest.raises(R.Refused) as e:
        R.guard_confirmed(T9._Led(done), "select", "select:cal", "cal")
    assert "confirm-result --step select --window cal" in str(e.value)
    full = done + [{"step": s, "key": k, "status": st} for s, k in (("select", "select:pw"), ("fit", "fit:cal"))
                   for st in (PRL.COMPLETED, PRL.RESULT_CONFIRMED)]
    with pytest.raises(R.Refused) as e:
        R.guard_results_confirmed(T9._Led(full))                                      # select:cal is not confirmed
    assert "select:cal" in str(e.value)
    R.guard_results_confirmed(T9._Led(full + [{"step": "select", "key": "select:cal", "status": PRL.RESULT_CONFIRMED}]))


# ------------------------------------------------------------------------------------------------------------ CLI: fetch, fit
def test_cal_fetch_uses_the_counted_cal_stations_and_the_fixed_keys(home, tmp_path, monkeypatch, capsys):
    cal, pw, _ = _cal_args(home, tmp_path, monkeypatch)
    assert R.main(cal) == 0
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
    capsys.readouterr()
    assert R.main(_fetch("cal", "2024-10", home)) == 3                              # before select:pw
    assert "no counted PW5 station selection" in capsys.readouterr().err
    assert R.main(pw) == 0
    seen = {}

    def fake(window, out, pairs, budget, min_free_gb, cfg=None):
        seen.update(window=window, n=len(pairs), stations=set(cfg["stations"]), budget=budget.path)
        return {"window": window, "pairsFetched": len(pairs), "pairsFailed": 0, "storedPairs": len(pairs), "errors": []}
    monkeypatch.setattr(R, "do_fetch", fake)
    assert R.main(_fetch("cal", "2024-10", home)) == 0
    cal_ids = {s["id"] for s in json.loads((home / "cal" / R.CAL_STATIONS_FILE).read_text())["stations"]}
    assert seen["window"] == "cal" and seen["stations"] == cal_ids and seen["n"] == len(R.month_pairs("cal", "2024-10"))
    assert seen["budget"].endswith(f"{R.PROTOCOL_ID}.budget-cal.json")
    assert R._open_ledger().entries()[-1]["key"] == "fetch:cal:2024-10"
    monkeypatch.setattr(R, "_utcnow", lambda: dt.datetime(2026, 12, 13, 10, 41, tzinfo=UTC))
    assert R.main(_fetch("cal", "2024-11", home)) == 3
    assert "busy minutes" in capsys.readouterr().err
    monkeypatch.setattr(R, "_utcnow", lambda: dt.datetime(2026, 12, 13, 11, 5, tzinfo=UTC))
    assert R.main(_fetch("pw", "smoke", home)) == 3                                  # pw needs the counted fit
    assert "no counted fit" in capsys.readouterr().err


def test_do_fetch_runs_r9s_fetch_under_r10s_id(monkeypatch):
    got = {}

    def fake(window, out, pairs, budget, min_free_gb, opener, cfg):
        got.update(window=window, producer=R9.PROTOCOL_ID, cfg=cfg)
        return {"window": window, "pairsFailed": 0}
    monkeypatch.setattr(R9, "do_fetch", fake)
    res = R.do_fetch("cal", "/x", [], None, 0, cfg={"stations": {}})
    assert got == {"window": "cal9", "producer": "WSW-2026-12-12-R10", "cfg": {"stations": {}}} and res["window"] == "cal"
    assert R9.PROTOCOL_ID == "WSW-2026-12-12-R9"                                      # restored
    with pytest.raises(R.Refused):
        R.do_fetch("cal", "/x", [], None, 0)                                         # never R9's default (frozen 8) configuration


def test_cal_failed_pairs_follow_the_retry_rule_and_fit_waits_for_every_month(home, tmp_path, monkeypatch, capsys):
    cal, pw, _ = _cal_args(home, tmp_path, monkeypatch)
    assert R.main(cal) == 0 and R.main(pw) == 0
    failed = {"n": 1}
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: {"window": "cal", "pairsFetched": 3, "pairsFailed": failed["n"], "errors": []})
    for _ in range(R.FETCH_RETRIES):
        assert R.main(_fetch("cal", "2024-10", home)) == 3
    capsys.readouterr()
    assert R.main(["fit", "--out", str(home)]) == 3
    assert "CAL months not completed: 2024-10" in capsys.readouterr().err
    assert R.main(_fetch("cal", "2024-10", home)) == 0
    rec = json.loads((home / "cal" / "fetch-failures-2024-10.json").read_text())
    assert rec["pairsFailed"] == 1 and rec["afterRetries"] == R.FETCH_RETRIES and rec["key"] == "fetch:cal:2024-10"


def test_cal_projection_guard_uses_measured_bytes(home, tmp_path, monkeypatch, capsys):
    cal, pw, _ = _cal_args(home, tmp_path, monkeypatch)
    assert R.main(cal) == 0 and R.main(pw) == 0
    led = R._open_ledger()
    assert R.cal_projection(led, str(home))["basis"] == "plan estimate"
    root = home / "cal9" / "store"
    for t, l in R.night_pairs("cal")[:50]:
        f = root / R9.hrrr_key(t, l)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"{}")
    budget = WSW.Budget(os.path.join(str(led.dir), f"{R.PROTOCOL_ID}.budget-cal.json"))
    budget.add(50 * 14_000_000)
    budget.save()
    p = R.cal_projection(led, str(home))
    assert p["basis"] == "measured" and p["projectedWindowBytes"] == 14_000_000 * 7040 > R.PROJECTED_STOP_BYTES
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
    assert R.main(_fetch("cal", "2024-10", home)) == 3
    assert "CAL is projected at" in capsys.readouterr().err


def _all_cal_months(home, monkeypatch):
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: {"window": "cal", "pairsFetched": 1, "pairsFailed": 0, "errors": []})
    for m in R.FETCH_MONTHS["cal"]:
        assert R.main(_fetch("cal", m, home)) == 0


def test_fit_refuses_a_cal_gap_before_beginning_and_fits_on_the_cal_stations(home, tmp_path, monkeypatch, capsys):
    cal, pw, _ = _cal_args(home, tmp_path, monkeypatch)
    assert R.main(cal) == 0 and R.main(pw) == 0
    _all_cal_months(home, monkeypatch)
    seen = {}
    monkeypatch.setattr(R, "cal_check", lambda out, cfg: (seen.setdefault("cfg", cfg) and "x of y rows without an observation", {}))
    capsys.readouterr()
    assert R.main(["fit", "--out", str(home)]) == 3
    assert "CAL gap" in capsys.readouterr().err and not any(e["step"] == "fit" for e in R._open_ledger().entries())
    cal_ids = {s["id"] for s in json.loads((home / "cal" / R.CAL_STATIONS_FILE).read_text())["stations"]}
    assert set(seen["cfg"]["stations"]) == cal_ids
    monkeypatch.setattr(R, "cal_check", lambda out, cfg: (None, {}))
    for d in ("hrrr", "metar"):
        (home / "cal9" / "store" / d).mkdir(parents=True)
        (home / "cal9" / "store" / d / "x.json.gz").write_bytes(b"SYNTHETIC")
    rows = T9._cal_rows()
    monkeypatch.setattr(R, "build_rows", lambda w, root, cfg: (assert_cal(w, root, cfg, cal_ids), (rows, T9._acc(rows)))[1])
    assert R.main(["fit", "--out", str(home)]) == 0
    e = R._open_ledger().require("fit", "fit:cal")
    fit = json.loads((home / R.FIT_FILE).read_text())
    assert e["outputs"]["fit"] == R.sha256_file(str(home / R.FIT_FILE)) and fit["H-S"]["status"] == "FITTED"
    assert fit["schema"] == "sector-wind-wsw-r10-fit-v1" and fit["calStations"] == sorted(cal_ids) and fit["protocolId"] == R.PROTOCOL_ID
    assert fit["H-S"]["coef"] == R9.fit_from_rows(T9._cal_rows(), T9._acc(T9._cal_rows()))["H-S"]["coef"]     # R9's method
    assert R.main(_fetch("cal", "2024-10", home)) == 3                               # fit has begun: no further CAL fetch


def assert_cal(w, root, cfg, ids):
    assert w == "cal" and root.endswith(os.path.join("cal9", "store")) and set(cfg["stations"]) == ids


def test_cal_check_reads_the_cal_store_at_the_cal_stations(home, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(R, "MIN_CAL_STATIONS", 2)
    doc = {"schema": R.CAL_STATIONS_SCHEMA, "protocolSha256": R.REGISTERED_SHA256, "status": "SELECTED",
           "stations": [{"id": k, "network": "AL_ASOS", "lat": v["lat"], "lon": v["lon"]} for k, v in T9.STN.items()]}
    (home / "cal").mkdir()
    (home / "cal" / R.CAL_STATIONS_FILE).write_text(json.dumps(doc))
    T9._built_store(tmp_path, monkeypatch, window="cal9", n_days=10, root=home / "cal9" / "store")
    assert R.main(["cal-check", "--out", str(home)]) == 0
    out = capsys.readouterr().out
    assert "OK: CAL has no gap" in out and json.loads(out[:out.rindex("}") + 1])["plannedRows"] == 10 * 8 * 5 * 2
    import shutil
    shutil.rmtree(home / "cal9" / "store")
    T9._built_store(tmp_path, monkeypatch, window="cal9", n_days=10, obs_missing_share=0.0625, root=home / "cal9" / "store")
    assert R.main(["cal-check", "--out", str(home)]) == 3
    assert "CAL GAP" in capsys.readouterr().out
    assert not os.path.exists(os.path.join(str(home.parent), "_ledgers", f"{R.PROTOCOL_ID}.jsonl")) or \
        all(e["step"] is None for e in R._open_ledger().entries())                   # no ledger step


# ------------------------------------------------------------------------------------------------------- CLI: pw steps, score
def test_pw_steps_need_confirmed_results_of_both_selects_and_the_fit(home, tmp_path, monkeypatch, capsys):
    cal, pw, _ = _cal_args(home, tmp_path, monkeypatch)
    assert R.main(cal) == 0 and R.main(pw) == 0
    monkeypatch.setattr(R, "guard_fit_sha", lambda led, out, given: ({"H-S": {"status": "FITTED"}}, "f" * 64))
    capsys.readouterr()
    for cmd in (_fetch("pw", "smoke", home, "--fit-sha", "f" * 64), ["rows", "--window", "pw", "--out", str(home), "--fit-sha", "f" * 64],
                ["score", "--window", "pw", "--out", str(home), "--fit-sha", "f" * 64]):
        assert R.main(cmd) == 3
        assert "confirm-result --step fit --window cal" in capsys.readouterr().err
    assert not any(e["step"] in ("rows", "score") or (e["key"] or "").startswith("fetch:pw") for e in R._open_ledger().entries())


def _bypass_pw_guards(monkeypatch):
    for name in ("guard_select", "guard_results_confirmed", "guard_smoke"):
        monkeypatch.setattr(R, name, lambda *a, **k: {})
    monkeypatch.setattr(R, "guard_pw_stations", lambda led, out: ({}, T9._cfg()))
    monkeypatch.setattr(R, "guard_fit_sha", lambda led, out, given: ({"H-S": {"status": "FITTED"}}, "f" * 64))


def test_smoke_and_rows_follow_r9s_rules(home, monkeypatch, capsys):
    _bypass_pw_guards(monkeypatch)
    real_guard_smoke = R9.guard_smoke
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: T9._smoke_res(1, 39))
    smoke = _fetch("pw", "smoke", home, "--fit-sha", "f" * 64)
    for _ in range(R.FETCH_RETRIES):
        assert R.main(smoke) == 3
    assert R.main(smoke) == 0
    doc = json.loads((home / "pw" / R.SMOKE_FILE).read_text())
    assert doc["schema"] == "sector-wind-wsw-r10-smoke-v1" and doc["protocolId"] == R.PROTOCOL_ID and doc["storedPairs"] == 39
    assert real_guard_smoke(R._open_ledger(), str(home))["pairsFailed"] == 1
    rows = ["rows", "--window", "pw", "--out", str(home), "--fit-sha", "f" * 64]
    capsys.readouterr()
    assert R.main(rows) == 3
    assert "fetch:pw:2025-10 has not COMPLETED" in capsys.readouterr().err
    assert R.main(["score", "--window", "pw", "--out", str(home), "--fit-sha", "f" * 64]) == 3
    assert "confirm-result --step rows --window pw" in capsys.readouterr().err
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: T9._smoke_res(11, 29))
    with pytest.raises(R.Refused):
        R.smoke_document([None] * 40, T9._smoke_res(11, 29), "x" * 64)              # R9's 30-pair floor


def test_score_is_r9s_with_the_r10_seed_and_label():
    fit = T9._fit()
    rows = T9._rows(n_days=10, seed=14)
    for r in rows:
        r["obsEvent"] = r["obsSpeed"] >= R.T15
    fc = [R.forecasts(r, fit) for r in rows]
    a = R.bootstrap(rows, fc, n=50)
    assert a["seed"] == 20261214 and a == R9.bootstrap(rows, fc, n=50, seed=20261214) and a != R9.bootstrap(rows, fc, n=50)
    rows = T9._rows(n_days=60, seed=11)
    res = R.score(rows, fit, T9._acc(rows), boot_n=60)
    assert res["windowLabel"] == R.WINDOW_LABEL and "presence-checked CAL stations" in res["windowLabel"]
    assert res["outcome"] in ("SUPPORTED", "NOT_SUPPORTED") and res["bootstrap"]["seed"] == 20261214
    assert R9.bootstrap is R._R9_BOOTSTRAP and R9.WINDOW_LABEL.startswith("HRRR (fit 2024-25 cool season, frozen 8)")   # restored
    r9 = R9.score([dict(r) for r in rows], fit, T9._acc(rows), boot_n=60)
    assert r9["metrics"] == res["metrics"] and r9["bootstrap"]["seed"] == 20261213
