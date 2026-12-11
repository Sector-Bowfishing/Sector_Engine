"""Protocol WSW-2026-12-11-R7 runner (gust, direction, pW15 flag): SYNTHETIC fixtures, offline.
No test reaches GitHub or the network: #51 is a fake issue and every listing, store and observation below is invented."""
import datetime as dt
import json
import math
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import protocol_run_ledger as PRL  # noqa: E402
import wind_gust_direction_flag as R  # noqa: E402
import wind_strong_wind as WSW  # noqa: E402

UTC = dt.timezone.utc
ISSUE_PATH = "repos/Sector-Bowfishing/Sector_Ops/issues/51/comments?per_page=100"
NO_QM = {"knots": [[0.0, 0.0], [30.0, 0.0]]}
UP3 = {"knots": [[0.0, 3.0], [30.0, 3.0]]}
SERVED = {"qmdProbServed": True}
CURRENT = {}


class Issue:
    """A fake Sector_Ops #51 behind `gh api --paginate`."""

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
    monkeypatch.setattr(R, "_sleep", lambda s: None)
    monkeypatch.setattr(R, "_utcnow", lambda: dt.datetime(2026, 12, 12, 10, 5, tzinfo=UTC))


@pytest.fixture
def home(tmp_path, monkeypatch):
    root = tmp_path / "Sector Research" / "wind-brain"
    out = root / "wsw-2026-12-11-r7"
    out.mkdir(parents=True)
    issue = Issue()
    monkeypatch.setattr(R, "_open_ledger", lambda forbid_under=(): PRL.Ledger(root, R.PROTOCOL_ID, R.REGISTERED_SHA256, forbid_under,
                                                                          result_steps=R.RESULT_STEPS, gh=issue))
    monkeypatch.setattr(R, "publish", lambda led, key, kind, text: issue.post(text) or "posted")
    assert R.main(["anchor"]) == 0
    CURRENT["issue"] = issue
    return out


# --------------------------------------------------------------------------------------------------------------- fixtures
def _feature(sid, lat, lon, ab="2010-01-01"):
    return {"type": "Feature", "id": sid, "properties": {"sid": sid, "sname": f"SYNTHETIC {sid}", "archive_begin": ab},
            "geometry": {"type": "Point", "coordinates": [lon, lat]}}


def _networks():
    """SYNTHETIC listings: candidates offshore (about 28 N), R6's ids among them (one per state at the R6 file's coordinates), one
    candidate 10 km from an R6 station, and the iem-wind ids so R6's `exclusions` finds them."""
    nets = {"AL_ASOS": [_feature(f"A0{i}", 28.0, -88.0 + 0.4 * i) for i in range(1, 6)] + [_feature("HSV", 34.6404, -86.7861)],
            "TN_ASOS": [_feature(f"T0{i}", 28.3, -88.0 + 0.4 * i) for i in range(1, 6)] + [_feature("BNA", 36.1245, -86.6782), _feature("MEM", 35.0564, -89.9864)],
            "MS_ASOS": [_feature(f"M0{i}", 27.7, -88.0 + 0.4 * i) for i in range(1, 6)],
            "GA_ASOS": [_feature(f"G0{i}", 28.6, -88.0 + 0.4 * i) for i in range(1, 6)],
            "OK_ASOS": [_feature("TUL", 36.1984, -95.8881)], "MO_ASOS": [_feature("STL", 38.7487, -90.3700)], "AR_ASOS": [_feature("FSM", 35.3366, -94.3674)]}
    return nets


R6_SYNTH = [("HDL", 28.0, -84.0, "AL"), ("IIY", 28.6, -84.0, "GA"), ("HSA", 27.7, -84.0, "MS"), ("M08", 28.3, -84.0, "TN"),
            ("CWV", 28.6, -83.6, "GA"), ("4A7", 28.6, -83.2, "GA"), ("SEM", 28.0, -83.6, "AL"), ("SXS", 28.0, -83.2, "AL")]


def _with_r6(nets):
    """Put R6's 8 ids in the candidate listings, plus NEAR, a candidate 10 km from R6's HDL."""
    nets = {k: list(v) for k, v in nets.items()}
    for sid, lat, lon, st in R6_SYNTH:
        nets[f"{st}_ASOS"].append(_feature(sid, lat, lon))
    nets["AL_ASOS"].append(_feature("NEAR", 28.0, -84.0 + 10.0 / (111.32 * math.cos(math.radians(28.0)))))
    return nets


def _listing_bytes(nets):
    return {net: json.dumps({"type": "FeatureCollection", "features": feats}).encode() for net, feats in nets.items()}


def _r6_files(tmp_path, monkeypatch, nets):
    """A SYNTHETIC R6 counted selection folder: pw-stations.json (ids, coordinates, listing sha256) and metadata/<NET>.geojson."""
    d = tmp_path / "r6" / "pw"
    (d / "metadata").mkdir(parents=True)
    raw = _listing_bytes(nets)
    shas = {}
    for net, b in raw.items():
        (d / "metadata" / f"{net}.geojson").write_bytes(b)
        shas[net] = R.sha256_bytes(b)
    doc = {"schema": "sector-wind-wsw-pw-stations-v1", "listings": {n: {"sha256": s} for n, s in shas.items()},
           "stations": [{"id": sid, "lat": lat, "lon": lon, "network": f"{st}_ASOS"} for sid, lat, lon, st in R6_SYNTH]}
    (d / "pw-stations.json").write_text(json.dumps(doc))
    monkeypatch.setattr(R, "R6_PW_STATIONS_SHA256", R.sha256_file(str(d / "pw-stations.json")))
    monkeypatch.setattr(R, "R6_LISTING_SHA256", shas)
    csv = tmp_path / "w-now-3-stations.csv"
    csv.write_text("station,lat,lon,nLakes\n2A0,35.4817,-84.9322,1\n")
    monkeypatch.setattr(WSW, "W_NOW_3_STATIONS_SHA256", R.sha256_file(str(csv)))
    return d / "pw-stations.json", csv


def _row(station="S1", day=1, lead=1, hour=3, obs_speed=5.0, obs_dir=180.0, obs_gust=None, fc_speed=5.0, fc_dir=180.0, fc_gust=5.0,
         pw15=None, night=True):
    v = dt.datetime(2025, 1, day, hour, tzinfo=UTC)
    return {"station": station, "lead": lead, "init": f"{v - dt.timedelta(hours=lead):%Y-%m-%dT%H:%M:%SZ}", "valid": f"{v:%Y-%m-%dT%H:%M:%SZ}",
            "obsSpeed": obs_speed, "obsDir": obs_dir, "obsGust": obs_gust, "fcSpeed": fc_speed, "fcDir": fc_dir, "fcGust": fc_gust,
            "pW15": pw15, "localNight": night}


def _acc(rows, **kw):
    stations = sorted({r["station"] for r in rows})
    per = len(rows) // max(len(stations), 1)
    a = {"plannedPairs": per, "plannedRows": len(rows), "plannedRowsPerStation": per, "plannedCycles": 1, "missingCycles": 0, "incompleteCycles": 0,
         "rowsBuilt": len(rows), "obsMissing": sum(r["obsSpeed"] is None for r in rows), "missingObsDays": [],
         "obsMissingByStation": {s: sum(r["obsSpeed"] is None for r in rows if r["station"] == s) for s in stations}}
    a.update(kw)
    return a


def _fit(gqm=NO_QM, bias=0.0):
    return {"gqm": gqm, "dbc": {"biasDeg": bias}}


# ------------------------------------------------------------------------------------------------------------------ protocol
def test_protocol_is_pinned_and_matches_runner_constants():
    proto, sha = R.load_protocol()
    side = open(R.PROTOCOL + ".sha256").read().split()
    assert sha == R.REGISTERED_SHA256 == side[0] and side[1] == os.path.basename(R.PROTOCOL)
    assert proto["protocolId"] == R.PROTOCOL_ID and proto["preRegisteredAt"] == "2026-12-11"
    assert proto["preRegisteredBy"] == "Claude (Mac mini session) under Owner direction 2026-12-11"
    rb = proto["runBinding"]
    assert set(rb["resultSteps"]) == R.RESULT_STEPS and rb["keys"] == R.ledger_keys()
    assert "h2" not in json.dumps(rb["keys"]) and R.WINDOWS == ("cal_h1", "pw")
    assert proto["pw2Stations"]["listingSha256"] == R.R6_LISTING_SHA256
    assert proto["pw2Stations"]["r6PwStations"]["sha256"] == R.R6_PW_STATIONS_SHA256
    assert tuple(proto["pw2Stations"]["r6PwStations"]["ids"]) == R.R6_PW_IDS
    assert f"sha256('{R.PW2_SALT}' + id)" in proto["pw2Stations"]["selection"]
    assert "2000 resamples, seed 20261211" in proto["scoring"]["uncertainty"] and (R.BOOT_N, R.BOOT_SEED) == (2000, 20261211)
    assert proto["budget"]["downloadBytesPerWindow"] == WSW.BUDGET_BYTES and proto["budget"]["wallClockHoursPerWindow"] * 3600 == WSW.BUDGET_SECONDS
    assert proto["methods"]["partG"]["G-QM"]["fit"]["levels"] == list(WSW.LEVELS)
    assert proto["labels"] == R.LABELS and "neverReadAudit" in proto and "PW2" in proto["dataExaminedBeforeRegistration"]
    with pytest.raises(R.Refused):
        R.load_protocol(WSW.PROTOCOL)                                   # R6's file is not R7


def test_r6_runner_and_protocol_are_untouched():
    proto, sha = WSW.load_protocol()                                      # R6 still verifies against its own pin
    assert proto["protocolId"] == "WSW-2026-11-25-R6" and WSW.PW_SALT == "WSW-2026-11-25-R6|"


def test_changed_protocol_is_refused(tmp_path):
    p = tmp_path / "x.protocol.json"
    p.write_bytes(open(R.PROTOCOL, "rb").read() + b" ")
    with pytest.raises(R.Refused):
        R.load_protocol(str(p))


def test_pairs_are_synoptic_all_hours_and_cal_h1_never_reaches_h2():
    pw, cal = R.all_pairs("pw"), R.all_pairs("cal_h1")
    assert len(pw) == 2900 and len(cal) == 3074
    assert {t.hour for t, _ in pw + cal} == set(R.SYNOPTIC) and {l for _, l in pw} == set(R.LEADS)
    assert {(t + dt.timedelta(hours=l)).hour for t, l in pw} == {(h + l) % 24 for h in R.SYNOPTIC for l in R.LEADS}   # all valid hours
    assert max(t + dt.timedelta(hours=l) for t, l in cal) < R.H2_START
    assert pw[0][0] == dt.datetime(2025, 1, 2, tzinfo=UTC) and pw[-1][0] == dt.datetime(2025, 5, 26, 18, tzinfo=UTC)
    assert R.month_pairs("pw", "smoke") == [(dt.datetime(2025, 1, 2, tzinfo=UTC), l) for l in R.LEADS]
    assert sum(len(R.month_pairs("pw", m)) for m in R.FETCH_MONTHS["pw"][1:]) == len(pw)
    with pytest.raises(R.Refused):
        R.all_pairs("h2")
    with pytest.raises(R.Refused):
        R.key_for("fetch", "h2", "2026-10")
    with pytest.raises(SystemExit):
        R.main(["fetch", "--window", "h2", "--month", "2026-10", "--out", "x"])   # no h2 window at all


def test_import_stays_offline():
    code = ("import sys; sys.path.insert(0, %r); import wind_gust_direction_flag; "
            "assert not {'numpy', 'eccodes', 'sector_wind'} & set(sys.modules)") % os.path.dirname(HERE)
    subprocess.run([sys.executable, "-c", code], check=True)


def test_definitions_match_the_wind_runtime():
    pytest.importorskip("numpy")
    pytest.importorskip("eccodes")
    _, _, _, pw15, _, _ = R._runtime()
    from sector_wind import sample, validate
    assert R.T15 == pytest.approx(pw15.T15) and R.P_STAR == pw15.P_STAR and R.LEADS == pw15.LEADS
    assert R.T20KT == pytest.approx(20 * validate.KT)
    for a, b in ((359.0, 1.0), (1.0, 359.0), (10.0, 200.0), (180.0, 0.0)):
        assert R.circ_err(a, b) == pytest.approx(sample.circular_error(a, b))


# ------------------------------------------------------------------------------------------------------------ PW2 selection
def test_pw2_selection_excludes_r6_stations_and_their_buffer(tmp_path, monkeypatch):
    nets = _with_r6(_networks())
    r6_path, csv = _r6_files(tmp_path, monkeypatch, nets)
    r6_pw, lsha = R.read_r6_pw_stations(str(r6_path))
    listings, _ = R.load_listings(str(r6_path.parent / "metadata"), lsha)
    w3 = WSW.read_w_now_3(str(csv))
    sel = R.select_pw2(listings, w3, r6_pw)
    ids = [s["id"] for s in sel["stations"]]
    assert len(ids) == 8 and not set(ids) & set(R.R6_PW_IDS) and "NEAR" not in ids
    dropped = {d["id"]: d["why"] for d in sel["dropped"]}
    assert set(R.R6_PW_IDS) <= set(dropped) and "R6 PW" in dropped["NEAR"] and "HDL" in dropped["NEAR"]
    assert all(s["rankKey"] == R.sha256_bytes(("WSW-2026-12-11-R7|" + s["id"]).encode()) for s in sel["stations"])
    assert all(v <= 3 for v in sel["perState"].values())
    eligible = [i for n in ("AL", "TN", "MS", "GA") for i in (f"{n[0]}0{k}" for k in range(1, 6))]
    assert sel["eligibleRanking"] == sorted(eligible, key=lambda i: R.sha256_bytes(("WSW-2026-12-11-R7|" + i).encode()))
    assert WSW.PW_SALT == "WSW-2026-11-25-R6|"                            # R6's salt restored
    assert R.select_pw2(listings, w3, r6_pw)["eligibleRanking"] == sel["eligibleRanking"]   # deterministic
    r6_sel = WSW.select_pw_stations(listings, WSW.exclusions(listings, w3))                  # R6's rule alone keeps the R6 ids eligible
    assert set(R.R6_PW_IDS) & set(r6_sel["eligibleRanking"])


def test_select_inputs_are_pinned_and_fail_closed(tmp_path, monkeypatch):
    nets = _with_r6(_networks())
    r6_path, _ = _r6_files(tmp_path, monkeypatch, nets)
    _, lsha = R.read_r6_pw_stations(str(r6_path))
    meta = r6_path.parent / "metadata"
    (meta / "GA_ASOS.geojson").write_bytes(b'{"type": "FeatureCollection", "features": []}')
    with pytest.raises(R.Refused):
        R.load_listings(str(meta), lsha)                                  # a listing that is not R6's
    os.remove(meta / "GA_ASOS.geojson")
    with pytest.raises(R.Refused):
        R.load_listings(str(meta), lsha)                                  # missing: select makes no network request
    r6_path.write_text(r6_path.read_text() + " ")
    with pytest.raises(R.Refused):
        R.read_r6_pw_stations(str(r6_path))                               # not the pinned R6 file


def test_select_is_a_one_shot_result_step_before_fit_and_fetch(home, tmp_path, monkeypatch, capsys):
    out = str(home)
    assert R.main(["fit", "--out", out]) == 3
    assert "no counted PW2 station selection" in capsys.readouterr().err
    assert R.main(["fetch", "--window", "cal_h1", "--month", "2026-05", "--out", out, "--min-free-gb", "0"]) == 3
    r6_path, csv = _r6_files(tmp_path, monkeypatch, _with_r6(_networks()))
    args = ["select", "--window", "pw", "--out", out, "--r6-pw-stations", str(r6_path), "--w-now-3-stations", str(csv)]
    assert R.main(args) == 0
    assert any(c["body"].startswith(f"Run result: {R.PROTOCOL_ID} select select:pw") for c in CURRENT["issue"].comments)
    led = R._open_ledger()
    path = home / "pw" / R.STATIONS_FILE
    assert led.require("select", "select:pw")["outputs"]["stations"] == R.sha256_file(str(path))
    doc = json.loads(path.read_text())
    assert doc["schema"] == R.STATIONS_SCHEMA and len(doc["stations"]) == 8 and doc["labels"] == R.LABELS
    assert not {s["id"] for s in doc["stations"]} & set(R.R6_PW_IDS)
    assert set(doc["config"]["lakes"]) == {f"pw-{s['id']}" for s in doc["stations"]}
    assert R.main(args) == 3                                              # one shot
    # pw fetches need the counted fit; months need the smoke step
    assert R.main(["fetch", "--window", "pw", "--month", "smoke", "--out", out, "--min-free-gb", "0"]) == 3
    assert "no counted fit" in capsys.readouterr().err


def test_fetch_start_is_refused_in_busy_minutes(home, monkeypatch, capsys):
    monkeypatch.setattr(R, "_utcnow", lambda: dt.datetime(2026, 12, 12, 10, 41, tzinfo=UTC))
    assert R.main(["fetch", "--window", "cal_h1", "--month", "2026-05", "--out", str(home), "--min-free-gb", "0"]) == 3
    assert "busy minutes" in capsys.readouterr().err


def test_monthly_pw_fetch_needs_the_completed_smoke(home, tmp_path, monkeypatch, capsys):
    r6_path, csv = _r6_files(tmp_path, monkeypatch, _with_r6(_networks()))
    assert R.main(["select", "--window", "pw", "--out", str(home), "--r6-pw-stations", str(r6_path), "--w-now-3-stations", str(csv)]) == 0
    led = R._open_ledger()

    def compute(run):
        (home / R.FIT_FILE).write_text(json.dumps({"protocolSha256": R.REGISTERED_SHA256, **_fit()}))
        return {"fit": home / R.FIT_FILE}, {"runNumber": run}
    entry, _ = R.result_step(led, "fit", "fit:cal_h1", {"synthetic": True}, {}, compute)
    fsha = entry["outputs"]["fit"]
    capsys.readouterr()
    assert R.main(["fetch", "--window", "pw", "--month", "2025-01", "--out", str(home), "--fit-sha", fsha, "--min-free-gb", "0"]) == 3
    assert "fetch:pw:smoke has not completed" in capsys.readouterr().err
    seen = {}

    def fake_fetch(window, out, pairs, budget, with_pw15, min_free_gb=0, opener=None, cfg=None):
        seen.update(pairs=pairs, with_pw15=with_pw15, cfg=cfg)
        return {"nbmBytes": 0, "metarBytes": 0, "metarDaysFetched": 0, "budget": {"bytes": 0}}
    monkeypatch.setattr(R, "do_fetch", fake_fetch)
    monkeypatch.setattr(R, "smoke_document", lambda st_root, cfg, pairs, res, psha: {"qmdProbServed": False, "pw15FieldsPerLead": {},
                                                                                       "projectedWindowBytes": 30_000_000_000})
    assert R.main(["fetch", "--window", "pw", "--month", "smoke", "--out", str(home), "--fit-sha", fsha, "--min-free-gb", "0"]) == 0
    assert seen["with_pw15"] is True and len(seen["pairs"]) == 5 and len(seen["cfg"]["stations"]) == 8
    assert R.main(["fetch", "--window", "pw", "--month", "smoke", "--out", str(home), "--fit-sha", fsha, "--min-free-gb", "0"]) == 3   # one shot
    assert R.main(["fetch", "--window", "pw", "--month", "2025-01", "--out", str(home), "--fit-sha", fsha, "--min-free-gb", "0"]) == 0
    assert seen["with_pw15"] is False                                     # qmd absent at smoke: months skip the qmd requests
    (home / "pw" / R.SMOKE_FILE).write_text(json.dumps({"qmdProbServed": True}))
    assert R.main(["fetch", "--window", "pw", "--month", "2025-02", "--out", str(home), "--fit-sha", fsha, "--min-free-gb", "0"]) == 3
    assert "differs from the completed smoke" in capsys.readouterr().err


# ------------------------------------------------------------------------------------------------------- quantile mapping
def test_gust_quantile_mapping_is_fitted_on_cal_h1_rows():
    rows = []
    for i in range(6000):
        v = dt.datetime(2026, 6, 1, tzinfo=UTC) + dt.timedelta(hours=i % 2000)
        f = 3.0 + 9.0 * (i % 100) / 100                                  # forecast 3..12 m/s
        rows.append({"station": "S1", "init": f"{v - dt.timedelta(hours=1):%Y-%m-%dT%H:%M:%SZ}", "valid": f"{v:%Y-%m-%dT%H:%M:%SZ}", "lead": 1,
                     "fcGust": f, "obsSpeed": 4.0, "obsGust": f * 1.2 if i % 2 else None, "fcSpeed": 4.0, "fcDir": 90.0, "obsDir": 80.0})
    fit = R.fit_from_rows(rows, _acc(rows, plannedRowsPerStation=6000))
    g = fit["gqm"]
    assert g["n"] == 6000 and g["levels"] == list(WSW.LEVELS)
    assert WSW.apply_qm(g, 11.5) > 11.5                                   # upper tail mapped up
    xs = [WSW.apply_qm(g, x / 10) for x in range(0, 200)]
    assert all(b >= a - 1e-9 for a, b in zip(xs, xs[1:]))
    assert fit["dbc"]["biasDeg"] == pytest.approx(10.0) and fit["dbc"]["n"] == 6000
    with pytest.raises(R.Refused):
        R.fit_from_rows(rows[:4000], _acc(rows[:4000]))                   # < 5000 rows
    with pytest.raises(R.Refused):
        R.fit_from_rows(rows, _acc(rows, missingCycles=1))
    with pytest.raises(R.Refused):
        R.fit_from_rows(rows, _acc(rows, obsMissing=400))                 # truth gap > 5%
    bad = rows + [dict(rows[0], valid="2026-10-07T01:00:00Z")]
    with pytest.raises(R.Refused):
        R.fit_from_rows(bad, _acc(bad))                                   # a valid time in H2


# ----------------------------------------------------------------------------------------------------------- circular math
def test_circular_bias_and_within_22_5_across_0_and_360():
    assert R.wrap180(350.0) == -10.0 and R.wrap180(-190.0) == 170.0 and R.wrap180(180.0) == -180.0
    assert R.circ_err(359.0, 1.0) == 2.0 and R.circ_err(5.0, 340.0) == 25.0
    b, rlen = R.circular_mean_bias([(5.0, 355.0), (15.0, 5.0), (0.0, 350.0)])  # all +10 across north
    assert b == pytest.approx(10.0) and rlen == pytest.approx(1.0)
    b, _ = R.circular_mean_bias([(355.0, 5.0), (350.0, 0.0)])
    assert b == pytest.approx(-10.0)
    assert R.apply_dbc(5.0, 10.0) == pytest.approx(355.0) and R.apply_dbc(355.0, -10.0) == pytest.approx(5.0)
    e0, ebc, miss = R.d_errors(_row(obs_dir=350.0, fc_dir=15.0), 10.0)    # D0 25 deg off across north; D-BC 15 deg
    assert (e0, ebc, miss) == (pytest.approx(25.0), pytest.approx(15.0), False)
    assert R.d_errors(_row(obs_speed=2.5), 0.0) is None                   # observed speed < 2.6
    assert R.d_errors(_row(fc_speed=2.0), 0.0) is None                    # forecast speed < 2.6
    assert R.d_errors(_row(obs_dir=None), 0.0) is None                    # calm / variable
    assert R.d_errors(_row(fc_speed=None, fc_dir=None), 0.0) == (180.0, 180.0, True)   # unknown counts against
    rows = [_row(obs_dir=350.0, fc_dir=15.0), _row(obs_dir=5.0, fc_dir=20.0), _row(obs_dir=0.0, fc_dir=0.0, fc_speed=None)]
    m = R.d_metrics(rows, 10.0)
    assert m["D0"]["pooled"] == {"n": 3, "within22_5": round(1 / 3, 4), "circularMae": round((25 + 15 + 180) / 3, 3), "forecastMissing": 1}
    assert m["D-BC"]["pooled"]["within22_5"] == round(2 / 3, 4)


# ------------------------------------------------------------------------------------------------------------- gust truth
def test_gust_truth_without_a_gust_group():
    no_group = _row(obs_speed=11.0, obs_gust=None)                        # sustained 21 kt, no gust group
    assert R.gust_event(no_group) is False and R.gust_truth(no_group) == 11.0
    assert R.gust_event(_row(obs_gust=10.29)) is True                     # 20 kt -> 10.29 m/s (ingest rounding)
    assert R.gust_event(_row(obs_gust=9.77)) is False                     # 19 kt
    res = R.score([no_group, _row(obs_gust=12.0)], _fit(), _acc([no_group, _row()]), SERVED, boot_n=10)
    assert res["accounting"]["sustainedGe20ktNoGustGroup"] == 1
    g0 = res["G"]["metrics"]["G0"]["byLead"]["1"]
    assert g0["obsEvents"] == 1 and g0["condGustN"] == 1                  # conditional bias only over reports with a gust group


def test_missing_forecast_gust_is_a_miss_and_qm_is_applied():
    fc = R.part_g_forecasts(_row(fc_gust=None), UP3)
    assert fc["G0"] is False and fc["G-QM"] is False
    fc = R.part_g_forecasts(_row(fc_gust=8.0), UP3)
    assert fc["G0"] is False and fc["G-QM"] is True and fc["_val"]["G-QM"] == pytest.approx(11.0)


def _g_rows(n_days=30, stations=("S1", "S2")):
    """Per lead and station-day: one gust event G0 misses but G-QM (+3 m/s) hits, and one quiet hour both leave alone."""
    rows = []
    for s in stations:
        for d in range(1, n_days + 1):
            for l in R.LEADS:
                rows.append(_row(station=s, day=d, lead=l, hour=1, obs_gust=12.0, fc_gust=8.0))
                rows.append(_row(station=s, day=d, lead=l, hour=2, obs_gust=None, fc_gust=4.0))
    return rows


def test_part_g_supported_insufficient_and_incomplete():
    rows = _g_rows()
    res = R.score(rows, _fit(UP3), _acc(rows), SERVED, boot_n=200)
    assert res["G"]["outcome"] == "SUPPORTED" and res["bootstrap"]["G"]["lowerPercentile"] == 0.5
    m = res["G"]["metrics"]
    assert m["G-QM"]["rubricDim3Gate"] is True and m["G0"]["rubricDim3Gate"] is False and m["G0"]["rubricDim3Credit"] == 0.0
    assert m["G-QM"]["byLead"]["1"]["pod"] == 1.0 and m["G0"]["byLead"]["1"]["pod"] == 0.0
    res = R.score(rows, _fit(NO_QM), _acc(rows), SERVED, boot_n=200)
    assert res["G"]["outcome"] == "NOT_SUPPORTED"
    few = _g_rows(n_days=10)                                             # 20 events per lead < 25
    assert R.score(few, _fit(UP3), _acc(few), SERVED, boot_n=50)["G"]["outcome"] == "INSUFFICIENT_EVENTS"
    for kw in ({"missingCycles": 1}, {"obsMissing": len(rows)}, {"missingObsDays": ["2025-01-01"]}):
        res = R.score(rows, _fit(UP3), _acc(rows, **kw), SERVED, boot_n=50)
        assert res["G"]["outcome"] == res["D"]["outcome"] == res["F"]["outcome"] == "INCOMPLETE"


def test_part_d_supported_and_insufficient():
    rows = []
    for s in ("S1", "S2", "S3"):
        for d in range(1, 31):
            for h in range(12):
                rows.append(_row(station=s, day=d, hour=h, obs_dir=(355.0 + 7 * h) % 360, fc_dir=(25.0 + 7 * h) % 360))   # +30 deg
    res = R.score(rows, _fit(bias=30.0), _acc(rows), SERVED, boot_n=100)
    assert res["D"]["outcome"] == "SUPPORTED"
    assert res["D"]["metrics"]["D0"]["pooled"]["within22_5"] == 0.0 and res["D"]["metrics"]["D-BC"]["pooled"]["within22_5"] == 1.0
    assert res["D"]["metrics"]["D-BC"]["rubricDim2Credit"] == 1.0 and res["D"]["metrics"]["D0"]["rubricDim2Credit"] == 0.0
    assert R.score(rows, _fit(bias=0.0), _acc(rows), SERVED, boot_n=50)["D"]["outcome"] == "NOT_SUPPORTED"
    assert R.score(rows[:900], _fit(bias=30.0), _acc(rows[:900]), SERVED, boot_n=50)["D"]["outcome"] == "INSUFFICIENT_DATA"


# --------------------------------------------------------------------------------------------------------------- Part F flag
def _f_rows(events=20, hits=10, false_flags=5, quiet=200, pw15_missing=0):
    rows, k = [], 0

    def add(**kw):
        nonlocal k
        k += 1
        rows.append(_row(station=f"S{k % 4}", day=1 + k % 28, hour=1 + k % 2, fc_speed=5.0, **kw))
    for i in range(events):
        add(obs_speed=8.0, pw15=0.4 if i < hits else 0.05)
    for _ in range(false_flags):
        add(obs_speed=4.0, pw15=0.2)
    for i in range(quiet):
        add(obs_speed=4.0, pw15=None if i < pw15_missing else 0.02)
    rows.append(_row(fc_speed=7.0, obs_speed=8.0, pw15=0.9))               # NBM >= 15 mph: not an F row
    rows.append(_row(night=False, obs_speed=8.0, pw15=0.9))                # not local night: not an F row
    return rows


def test_part_f_metrics_and_supported():
    rows = _f_rows()
    res = R.score(rows, _fit(), _acc(rows), SERVED, boot_n=300)
    p = res["F"]["metrics"]["pooled"]
    n = 20 + 5 + 200
    assert p["rows"] == n and p["missedEvents"] == 20 and p["flags"] == 15 and p["flagHits"] == 10
    assert p["baseRate"] == pytest.approx(20 / n) and p["capture"] == pytest.approx(0.5) and p["precision"] == pytest.approx(10 / 15)
    assert p["flagRate"] == pytest.approx(15 / n) and p["pw15Coverage"] == 1.0
    assert res["F"]["outcome"] == "SUPPORTED" and res["outcome"]["F"]["capture"] == pytest.approx(0.5)
    assert "cannot raise rubric dimension 1" in res["F"]["effect"]
    low = _f_rows(hits=4)                                                 # capture 0.2 < 0.30
    assert R.score(low, _fit(), _acc(low), SERVED, boot_n=100)["F"]["outcome"] == "NOT_SUPPORTED"
    noisy = _f_rows(false_flags=150)                                      # precision near the base rate
    assert R.score(noisy, _fit(), _acc(noisy), SERVED, boot_n=100)["F"]["outcome"] == "NOT_SUPPORTED"


def test_part_f_not_evaluable_and_insufficient():
    rows = _f_rows()
    res = R.score(rows, _fit(), _acc(rows), {"qmdProbServed": False}, boot_n=50)
    assert res["F"]["outcome"] == "NOT_EVALUABLE" and "smoke" in res["F"]["why"]
    gappy = _f_rows(pw15_missing=60)                                     # coverage (225-60)/225 < 0.80
    assert R.score(gappy, _fit(), _acc(gappy), SERVED, boot_n=50)["F"]["outcome"] == "NOT_EVALUABLE"
    few = _f_rows(events=14, hits=10)
    assert R.score(few, _fit(), _acc(few), SERVED, boot_n=50)["F"]["outcome"] == "INSUFFICIENT_EVENTS"
    assert R.f_flag(_row(pw15=0.15)) is True and R.f_flag(_row(pw15=0.1499)) is False and R.f_flag(_row(pw15=None)) is False


# ----------------------------------------------------------------------------------------------------------------- bootstrap
def test_bootstrap_is_deterministic_with_the_seed():
    pytest.importorskip("numpy")
    rows = _g_rows(n_days=8) + _f_rows()
    c = R.contributions(rows, _fit(UP3))
    t1, b1 = R.resample_totals(c, 50, R.BOOT_SEED)
    t2, b2 = R.resample_totals(list(reversed(c)), 50, R.BOOT_SEED)        # input order does not matter (blocks sorted)
    t3, _ = R.resample_totals(c, 50, R.BOOT_SEED + 1)
    assert b1 == b2 == len({(r["station"], r["valid"][:10]) for r in rows})
    assert (t1 == t2).all() and not (t1 == t3).all()
    a = R.bootstrap(rows, _fit(UP3), 80)
    assert a == R.bootstrap(rows, _fit(UP3), 80) and a["seed"] == 20261211 and a["blocks"] == "station x UTC valid date"
    big = _g_rows()
    r1 = R.score(big, _fit(UP3), _acc(big), SERVED, boot_n=100)
    assert r1 == R.score(big, _fit(UP3), _acc(big), SERVED, boot_n=100)


# ------------------------------------------------------------------------------------------------------- rows from a store
def _store(tmp_path, init, leads, with_pw15=True, status="complete", thr=(3.6011, 5.6588, 8.7456, 11.3177), probs=(90.0, 40.0, 10.0, 2.0)):
    _, ingest, _, _, store, _ = R._runtime()
    cfg = ingest.load_config(WSW.LAKES_JSON)
    st = store.LocalStore(str(tmp_path / "store"))
    s = cfg["stations"]["HSV"]
    nx = 10
    cells = [r * nx + c for r in range(3) for c in range(3)]
    st.put_json("grids/nbm/wheeler.json", {"cells": cells, "nx": nx,
                                           "lat": [s["lat"] - 0.02 + 0.02 * r for r in range(3) for _ in range(3)],
                                           "lon": [s["lon"] - 0.02 + 0.02 * c for _ in range(3) for c in range(3)]})
    steps = []
    for l in leads:
        stp = {"leadHours": l, "validTime": f"{init + dt.timedelta(hours=l):%Y-%m-%dT%H:%M:%SZ}", "speedMS": [5.0] * 9,
               "dirFromDeg": [350.0] * 9, "gustMS": [9.0] * 9}
        if with_pw15:
            stp.update({"pw15ThrMS": list(thr), "pw15ProbPct": [[p] * 9 for p in probs],
                        "pw15LevelMS": {"50": [5.0] * 9, "75": [6.5] * 9, "90": [8.0] * 9}})
        steps.append(stp)
    st.put_json(f"nbm/wheeler/{init:%Y%m%d%H}.json.gz", {"grid": "grids/nbm/wheeler.json", "status": status, "modelVersion": "NBM pre-v4.3",
                                                         "steps": steps})
    st.put_json(f"metar/{init:%Y%m%d}.json.gz", {"observations": [
        {"station": "HSV", "validTime": f"{init + dt.timedelta(hours=1):%Y-%m-%dT%H:%M:%SZ}", "speedMS": 7.2, "dirFromDeg": 10.0, "gustMS": None},
        {"station": "HSV", "validTime": f"{init + dt.timedelta(hours=3, minutes=-4):%Y-%m-%dT%H:%M:%SZ}", "speedMS": 6.0, "dirFromDeg": 340.0, "gustMS": 10.8}]})
    return str(tmp_path / "store"), cfg


def test_rows_carry_gust_direction_pw15_and_local_night(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    pytest.importorskip("eccodes")
    _, _, _, pw15, _, _ = R._runtime()
    init = dt.datetime(2025, 1, 2, 0, tzinfo=UTC)
    monkeypatch.setitem(WSW.WINDOWS, "pw", (init, init))
    root, cfg = _store(tmp_path, init, R.LEADS)
    rows, acc = R.build_rows("pw", root)
    by = {(r["station"], r["lead"]): r for r in rows}
    r1, r3 = by[("HSV", 1)], by[("HSV", 3)]
    assert r1["obsSpeed"] == 7.2 and r1["obsGust"] is None and r3["obsGust"] == 10.8 and r3["obsDir"] == 340.0
    assert r1["fcGust"] == pytest.approx(9.0) and r1["fcSpeed"] == pytest.approx(5.0) and r1["fcDir"] == pytest.approx(350.0)
    curve = [(3.6011, 0.10), (5.6588, 0.60), (8.7456, 0.90), (11.3177, 0.98), (5.0, 0.5), (6.5, 0.75), (8.0, 0.9)]
    assert r1["pW15"] == pytest.approx(pw15.exceed(curve, R.T15))
    assert r1["localNight"] == pw15.local_night(init + dt.timedelta(hours=1), cfg["stations"]["HSV"]["lon"])
    assert by[("HSV", 6)]["obsSpeed"] is None
    assert acc["plannedPairs"] == 5 and acc["missingCycles"] == len(cfg["lakes"]) - 1
    assert acc["pw15Missing"] == acc["weightsNotBilinear"] == acc["gustMissing"] and by[("HSV", 1)]["weights"] == "bilinear"
    root2, _ = _store(tmp_path / "b", init, (1, 3), with_pw15=False, status="partial")
    rows2, acc2 = R.build_rows("pw", root2)
    assert acc2["pw15Missing"] == acc2["rowsBuilt"] > 0 and "nbm/wheeler/2025010200.json.gz" in acc2["incompleteCycleKeys"]


# -------------------------------------------------------------------------------------------------------------------- fetch
class _Resp:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        b, self.body = self.body, b""
        return b


class _Opener:
    def __init__(self, n):
        self.urls, self.n = [], n

    def open(self, req, timeout=None):
        self.urls.append(req.full_url)
        return _Resp(b"abc")


def test_fetch_is_budgeted_host_checked_and_never_requests_h2_days(tmp_path, monkeypatch):
    """No network: the cycle and METAR ingests are stubbed; the budgeted fetch installed by do_fetch serves core, qmd and IEM."""
    pytest.importorskip("numpy")
    pytest.importorskip("eccodes")
    grib, ingest, _, pw15, _, _ = R._runtime()
    real = (grib.fetch, ingest.fetch, pw15.fetch)
    days, cycles = [], []

    def fake_cycle(st, cfg, t, leads, with_pw15):
        cycles.append((t, tuple(leads), with_pw15))
        grib.fetch("https://noaa-nbm-grib2-pds.s3.amazonaws.com/core")
        if with_pw15:
            pw15.fetch("https://noaa-nbm-grib2-pds.s3.amazonaws.com/qmd")
        return {"_qmd": {}, **{k: "complete" for k in cfg["lakes"]}}

    def fake_metar(st, cfg, d):
        days.append(d.date())
        ingest.fetch("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py")
        st.put_json(f"metar/{d:%Y%m%d}.json.gz", {"observations": []})
        return 0
    monkeypatch.setattr(R, "ingest_cycle", fake_cycle)
    monkeypatch.setattr(ingest, "ingest_metar_day", fake_metar)
    budget = WSW.Budget(str(tmp_path / "budget-cal_h1.json"))
    op = _Opener(0)
    res = R.do_fetch("cal_h1", str(tmp_path), R.month_pairs("cal_h1", "2026-10"), budget, False, 0, opener=op)
    assert max(days) == dt.date(2026, 10, 6) and max(t + dt.timedelta(hours=max(l)) for t, l, _ in cycles) < R.H2_START
    assert {l for _, l, _ in cycles} >= {R.LEADS} and not any(q for _, _, q in cycles)
    assert res["budget"]["bytes"] == 3 * (len(days) + len(cycles)) == res["nbmBytes"] + res["metarBytes"]
    assert (grib.fetch, ingest.fetch, pw15.fetch) == real
    monkeypatch.setattr(R, "ingest_cycle", lambda st, cfg, t, leads, q: grib.fetch("https://example.invalid/x"))
    with pytest.raises(R.Refused):                                         # a host outside the protocol list
        R.do_fetch("cal_h1", str(tmp_path / "b"), R.month_pairs("cal_h1", "2026-09")[:1], WSW.Budget(str(tmp_path / "b.json")), False, 0, opener=op)
    assert (grib.fetch, ingest.fetch, pw15.fetch) == real


def test_smoke_document_records_whether_qmd_probabilities_were_served(tmp_path):
    pytest.importorskip("numpy")
    pytest.importorskip("eccodes")
    init = dt.datetime(2025, 1, 2, 0, tzinfo=UTC)
    pairs = R.month_pairs("pw", "smoke")
    res = {"nbmBytes": 5_000_000, "metarBytes": 400_000, "metarDaysFetched": 4}
    root, cfg = _store(tmp_path / "a", init, R.LEADS)
    one = {"lakes": {"wheeler": cfg["lakes"]["wheeler"]}}
    doc = R.smoke_document(root, one, pairs, res, R.REGISTERED_SHA256)
    assert doc["qmdProbServed"] is True and doc["pw15FieldsPerLead"] == {str(l): True for l in R.LEADS}
    assert doc["projectedWindowBytes"] == round(1_000_000 * 2900 + 100_000 * 148) and doc["labels"] == R.LABELS
    root, _ = _store(tmp_path / "b", init, R.LEADS, with_pw15=False)
    assert R.smoke_document(root, one, pairs, res, R.REGISTERED_SHA256)["qmdProbServed"] is False
    root, _ = _store(tmp_path / "c", init, (1, 3, 6, 12))                  # a lead missing: not served
    assert R.smoke_document(root, one, pairs, res, R.REGISTERED_SHA256)["pw15FieldsPerLead"]["18"] is False


# ------------------------------------------------------------------------------------------------ Part F qmd thresholds
def test_thresholds_need_four_bracketing_15_mph_not_expect_thr():
    assert R.thresholds_ok([3.6011, 5.6588, 8.7456, 11.3177])               # the v5.0 thresholds
    assert R.thresholds_ok([2.0, 4.5, 6.7056, 9.0])                         # v4.2-like, different from EXPECT_THR, bracketing (inclusive)
    assert R.thresholds_ok([6.7056, 8.0, 9.0, 12.0])
    assert not R.thresholds_ok([1.0, 2.0, 3.0, 4.0, 5.0])                  # all below 15 mph
    assert not R.thresholds_ok([7.0, 8.0, 9.0, 10.0])                      # all above
    assert not R.thresholds_ok([3.0, 6.0, 9.0])                            # fewer than 4
    assert not R.thresholds_ok(None) and not R.thresholds_ok([])


def test_rows_accept_differing_bracketing_thresholds_and_drop_non_bracketing(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    pytest.importorskip("eccodes")
    _, _, _, pw15, _, _ = R._runtime()
    init = dt.datetime(2025, 1, 2, 0, tzinfo=UTC)
    monkeypatch.setitem(WSW.WINDOWS, "pw", (init, init))
    thr = (2.5, 4.4, 6.0, 7.6, 10.3)                                        # not EXPECT_THR, five of them, bracketing
    root, _ = _store(tmp_path / "a", init, R.LEADS, thr=thr, probs=(95.0, 70.0, 30.0, 12.0, 3.0))
    rows, acc = R.build_rows("pw", root)
    r1 = next(r for r in rows if r["station"] == "HSV" and r["lead"] == 1)
    curve = [(t, 1 - p / 100) for t, p in zip(thr, (95.0, 70.0, 30.0, 12.0, 3.0))] + [(5.0, 0.5), (6.5, 0.75), (8.0, 0.9)]
    assert r1["pW15"] == pytest.approx(pw15.exceed(curve, R.T15)) and acc["pw15Missing"] == acc["weightsNotBilinear"]
    root, _ = _store(tmp_path / "b", init, R.LEADS, thr=(1.0, 2.0, 3.0, 4.0), probs=(90.0, 60.0, 30.0, 10.0))
    rows, acc = R.build_rows("pw", root)
    assert all(r["pW15"] is None for r in rows) and acc["pw15Missing"] == acc["rowsBuilt"]   # missing: counts toward coverage
    pts = [_row(pw15=None, obs_speed=8.0)] * 30 + [_row(pw15=0.3, obs_speed=8.0)] * 5
    assert R.score(pts, _fit(), _acc(pts), SERVED, boot_n=20)["F"]["outcome"] == "NOT_EVALUABLE"


class _Idx:
    def __init__(self, var, tail, start, step="1 hour fcst"):
        self.var, self.level, self.step, self.tail, self.start, self.end = var, "10 m above ground", step, tail, start, start + 9


def test_qmd_fields_accept_carried_thresholds_and_refuse_before_download(monkeypatch):
    pytest.importorskip("numpy")
    pytest.importorskip("eccodes")
    grib, _, _, pw15, _, _ = R._runtime()
    fetched = []
    monkeypatch.setattr(pw15, "fetch", lambda url, rng=None: fetched.append(rng) or b"x")
    monkeypatch.setattr(pw15, "decode", lambda blob: "FIELD")

    def idx(thrs):
        e = [_Idx("WIND", f"prob >{t}", 100 * i) for i, t in enumerate(thrs)]
        e += [_Idx("WIND", f"{l}% level", 1000 + l) for l in (50, 75, 90)]
        monkeypatch.setattr(grib, "read_idx", lambda url: e)
    idx([8.1, 2.2, 5.0, 11.9, 6.8])                                         # unsorted, not EXPECT_THR, bracketing
    probs, lv, thr = R.qmd_fields("https://noaa-nbm-grib2-pds.s3.amazonaws.com/q", 1)
    assert thr == [2.2, 5.0, 6.8, 8.1, 11.9] and [t for t, _ in probs] == thr and set(lv) == {50, 75, 90} and len(fetched) == 8
    fetched.clear()
    idx([1.0, 2.0, 3.0, 4.0])                                               # does not bracket 15 mph
    with pytest.raises(grib.DecodeError) as e:
        R.qmd_fields("https://noaa-nbm-grib2-pds.s3.amazonaws.com/q", 1)
    assert fetched == [] and R._idx_thresholds(str(e.value)) == [1.0, 2.0, 3.0, 4.0]
    idx([3.0, 9.0, 12.0])                                                   # fewer than 4
    with pytest.raises(grib.DecodeError):
        R.qmd_fields("https://noaa-nbm-grib2-pds.s3.amazonaws.com/q", 1)


def test_smoke_records_the_thresholds_found(tmp_path):
    pytest.importorskip("numpy")
    pytest.importorskip("eccodes")
    init = dt.datetime(2025, 1, 2, 0, tzinfo=UTC)
    pairs = R.month_pairs("pw", "smoke")
    res = {"nbmBytes": 0, "metarBytes": 0, "metarDaysFetched": 0}
    root, cfg = _store(tmp_path / "a", init, R.LEADS, thr=(2.5, 4.4, 7.6, 10.3), probs=(95.0, 70.0, 12.0, 3.0))
    one = {"lakes": {"wheeler": cfg["lakes"]["wheeler"]}}
    doc = R.smoke_document(root, one, pairs, res, R.REGISTERED_SHA256)
    assert doc["qmdProbServed"] is True and doc["thresholdsFoundMS"]["1"] == [2.5, 4.4, 7.6, 10.3]
    root, _ = _store(tmp_path / "b", init, R.LEADS, thr=(1.0, 2.0, 3.0, 4.0), probs=(90.0, 60.0, 30.0, 10.0))
    doc = R.smoke_document(root, one, pairs, res, R.REGISTERED_SHA256)
    assert doc["qmdProbServed"] is False and doc["thresholdsFoundMS"]["18"] == [1.0, 2.0, 3.0, 4.0]


def test_out_folder_must_be_r7s_own(tmp_path):
    import pytest
    with pytest.raises(R.Refused):
        R.guard_r7_out(str(tmp_path / "wsw-2026-11-25-r6"))
    assert R.guard_r7_out(str(tmp_path / "wsw-2026-12-11-r7")).endswith("wsw-2026-12-11-r7")


def test_monthly_fetch_refuses_above_smoke_projection():
    import pytest
    R.guard_projection({"projectedWindowBytes": R.SMOKE_STOP_BYTES})
    for bad in ({"projectedWindowBytes": R.SMOKE_STOP_BYTES + 1}, {}):
        with pytest.raises(R.Refused):
            R.guard_projection(bad)
