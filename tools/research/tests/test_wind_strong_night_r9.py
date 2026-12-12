"""Protocol WSW-2026-12-12-R9 runner (night >= 15 mph from HRRR): SYNTHETIC fixtures, offline.
No test reaches GitHub or the network: #51 is a fake issue and every listing, inventory, grid, row and observation below is invented.
Tests that need numpy or eccodes skip without them (the CI foundation job has neither)."""
import datetime as dt
import json
import math
import os
import random
import subprocess
import sys
import threading

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import protocol_run_ledger as PRL  # noqa: E402
import wind_strong_night_r9 as R  # noqa: E402
import wind_strong_night_r8 as R8  # noqa: E402
import wind_strong_wind as WSW  # noqa: E402
import test_wind_strong_night_r8 as T8  # noqa: E402  (R8's synthetic listing helpers, reused)

UTC = dt.timezone.utc


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.delenv(PRL.ENV_ROOT, raising=False)
    monkeypatch.setattr(PRL, "_gh_api", lambda path: (_ for _ in ()).throw(AssertionError(f"real gh reached: {path}")))
    monkeypatch.setattr(R, "_sleep", lambda s: None)
    monkeypatch.setattr(R, "_utcnow", lambda: dt.datetime(2026, 12, 13, 10, 5, tzinfo=UTC))
    monkeypatch.setattr(R, "fetch_metadata", lambda budget, opener=None: (_ for _ in ()).throw(AssertionError("network reached")))
    monkeypatch.setattr(R8, "fetch_metadata", lambda budget, opener=None: (_ for _ in ()).throw(AssertionError("network reached")))
    R._GRID_SHA.clear()
    R._NEAREST.clear()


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
R8_SYNTH = [(sid, 29.5, -88.0 + 0.4 * i, st) for i, (sid, st) in
            enumerate(zip(R.R8_PW3_IDS, ("GA", "AL", "MS", "GA", "GA", "MS", "TN", "TN")))]


def _networks(drop=()):
    """R8's SYNTHETIC listings plus R8's PW3 ids (at about 29.5 N) and NEAR8, a candidate 10 km from R8's RMG."""
    nets = T8._networks()
    for sid, lat, lon, st in R8_SYNTH:
        nets[f"{st}_ASOS"].append(T8._feature(sid, lat, lon))
    nets["AL_ASOS"].append(T8._feature("NEAR8", 29.5, -88.0 + 10.0 / (111.32 * math.cos(math.radians(29.5)))))
    for net in nets:
        nets[net] = [f for f in nets[net] if f["id"] not in drop]
    return nets


def _pinned_files(tmp_path, monkeypatch):
    r6, r7, csv = T8._pinned_files(tmp_path, monkeypatch)
    p = tmp_path / "r8-pw3-stations.json"
    p.write_text(json.dumps({"stations": [{"id": s, "lat": la, "lon": lo, "network": f"{st}_ASOS"} for s, la, lo, st in R8_SYNTH]}))
    monkeypatch.setattr(R, "R8_PW3_STATIONS_SHA256", R.sha256_file(str(p)))
    return r6, r7, p, csv


def _selection_inputs(tmp_path, monkeypatch, drop=()):
    nets = _networks(drop)
    r6, r7, r8, csv = _pinned_files(tmp_path, monkeypatch)
    raw = T8._raw(nets)
    listings = {n: WSW.parse_network_listing(b, n) for n, b in raw.items()}
    presence = {n: R8.parse_presence(raw[n], n) for n in WSW.PW_NETWORKS}
    inv = R8.parse_ghcnh_inventory(T8._inventory(nets))
    extra = R8.read_pinned_stations(str(r6), R8.R6_PW_STATIONS_SHA256, R8.R6_PW_IDS, "R6 PW") + \
        R8.read_pinned_stations(str(r7), R8.R7_PW2_STATIONS_SHA256, R8.R7_PW2_IDS, "R7 PW2") + \
        R8.read_pinned_stations(str(r8), R.R8_PW3_STATIONS_SHA256, R.R8_PW3_IDS, "R8 PW3")
    return listings, presence, inv, WSW.read_w_now_3(str(csv)), extra


def _select_args(home, tmp_path, monkeypatch, drop=()):
    nets = _networks(drop)
    r6, r7, r8, csv = _pinned_files(tmp_path, monkeypatch)
    raw = T8._raw(nets)
    raw["ghcnh-inventory.txt"] = T8._inventory(nets).encode()
    monkeypatch.setattr(R, "fetch_metadata", lambda budget, opener=None: dict(raw))
    return ["select", "--window", "pw", "--out", str(home), "--r6-pw-stations", str(r6), "--r7-pw2-stations", str(r7),
            "--r8-pw3-stations", str(r8), "--w-now-3-stations", str(csv)], raw


def _rows(n_days=60, stations=("S1", "S2"), seed=1, year=2025, month=10, stable_penalty=4.0):
    """SYNTHETIC night rows: on a mixed night (small shear, no inversion) obs = S10 + 2.5; on a decoupled night (80 m wind well above
    10 m, surface inversion TMP 2 m - TMP surface about +3 K) obs = S10 - stable_penalty. The deterministic speeds (HRRR S10 and the
    NBM b0S10) false-alarm on decoupled nights; the shear and the inversion separate them."""
    rng = random.Random(seed)
    out = []
    start = dt.datetime(year, month, 1, tzinfo=UTC)
    for d in range(n_days):
        for st in stations:
            for h in R.NIGHT_HOURS:
                v = start + dt.timedelta(days=d, hours=h)
                for lead in R.LEADS:
                    s10 = rng.uniform(0.0, 10.0)
                    inv = rng.uniform(-3.0, 3.0) > 0
                    s80 = s10 * (1.2 + (1.5 if inv else 0.1)) + rng.uniform(0, 0.5)
                    tsfc = rng.uniform(265, 285)
                    t2m = tsfc + (3.0 if inv else -1.0) + rng.gauss(0, 0.7)
                    obs = max(0.0, s10 + (2.5 if not inv else -stable_penalty) + rng.gauss(0, 0.5))
                    out.append({"station": st, "lead": lead, "init": f"{v - dt.timedelta(hours=lead):%Y-%m-%dT%H:%M:%SZ}",
                                "valid": f"{v:%Y-%m-%dT%H:%M:%SZ}", "obsSpeed": round(obs, 2), "s10": s10, "s80": s80,
                                "t2m": t2m, "tsfc": tsfc, "b0S10": s10 + rng.gauss(0, 0.3)})
    return out


def _acc(rows, **kw):
    return T8._acc(rows, **kw)


def _cal_rows():
    rows = _rows(n_days=70, stations=("S1", "S2"), seed=7, year=2024, month=11)
    for r in rows:
        r["obsEvent"] = r["obsSpeed"] >= R.T15
    return rows


def _fit():
    return R.fit_from_rows(_cal_rows(), _acc(_cal_rows()))


# ------------------------------------------------------------------------------------------------------------------ protocol
def test_protocol_is_pinned_and_matches_runner_constants():
    proto, sha = R.load_protocol()
    side = open(R.PROTOCOL + ".sha256").read().split()
    assert sha == R.REGISTERED_SHA256 == side[0] and side[1] == os.path.basename(R.PROTOCOL)
    assert proto["protocolId"] == R.PROTOCOL_ID == "WSW-2026-12-12-R9" and proto["status"] == "PRE-REGISTERED"
    assert proto["labels"] == R.LABELS == ["INTERNAL_EXPERIMENTAL", "NOT_FOR_CUSTOMERS"]
    rb = proto["runBinding"]
    assert set(rb["resultSteps"]) == R.RESULT_STEPS and rb["keys"] == R.ledger_keys() and "h2" not in json.dumps(rb["keys"])
    assert f"sha256('{R.PW_SALT}' + id)" in proto["pw4Stations"]["selection"]
    assert "exactly 2000 resamples, seed 20261213" in proto["scoring"]["uncertainty"] and (R.BOOT_N, R.BOOT_SEED) == (2000, 20261213)
    assert "0.5th percentile" in proto["scoring"]["multipleComparisons"] and R.LOWER_PCT == 0.5
    h = proto["methods"]["H-S"]
    assert "lambda = 1.0" in h["fit"]["estimator"] and R.RIDGE_LAMBDA == 1.0
    assert "30 halvings" in h["fit"]["estimator"] and "1e-8" in h["fit"]["estimator"] and "100 iterations" in h["fit"]["estimator"]
    assert (R.NEWTON_MAX_ITER, R.NEWTON_TOL, R.MAX_HALVINGS) == (100, 1e-8, 30)
    assert (h["fit"]["minimumRows"], h["fit"]["minimumEventRows"]) == (R.MIN_FIT_ROWS, R.MIN_FIT_EVENTS) == (5000, 30)
    assert "fewer than 8 observed events" in proto["decision"]["precedence"] and R.MIN_EVENTS_PER_LEAD == 8
    assert "more than 1% of planned (init, lead) pairs" in proto["accounting"]["incomplete"] and R.MAX_MISSING_PAIRS == 0.01
    assert proto["budget"]["downloadBytesPerWindow"] == R.BUDGET_BYTES and proto["budget"]["projectedStopBytes"] == R.PROJECTED_STOP_BYTES
    rel = {x["protocolId"]: x["sha256"] for x in proto["relatedProtocols"]}
    assert rel["WSW-2026-11-25-R6"] == WSW.REGISTERED_SHA256 and rel["WSW-2026-12-12-R8"] == R8.REGISTERED_SHA256
    assert proto["supersedes"] == [] and "7647270834" in json.dumps(proto["relatedProtocols"])
    assert R.R8_PW3_STATIONS_SHA256 in json.dumps(proto) and all(i in json.dumps(proto["pw4Stations"]) for i in R.R8_PW3_IDS)
    fields = proto["fieldAvailability"]["hrrrFields"]
    assert fields == [f"{v}:{lv}" for v, lv, _ in R.HRRR_FIELDS]
    assert proto["windows"]["H2"]["role"].startswith("NONE")
    assert "2024-08-15 03Z f06" in json.dumps(proto["dataExaminedBeforeRegistration"])
    assert proto["ownerDirection"].startswith("Michael, 2026-12-11, in chat with the Mac mini session: make Wind genuinely stronger")
    with pytest.raises(R.Refused):
        R.load_protocol(R8.PROTOCOL)


def test_r6_r7_r8_are_untouched():
    p6, _ = WSW.load_protocol()
    p8, s8 = R8.load_protocol()
    assert p6["protocolId"] == "WSW-2026-11-25-R6" and WSW.PW_SALT == "WSW-2026-11-25-R6|"
    assert p8["protocolId"] == "WSW-2026-12-12-R8" and R8.PW3_SALT == "WSW-2026-12-12-R8|" and WSW.PW_COUNT == 8
    assert R8.FEATURES == {"C-S": ("x1", "x2"), "C-W": ("x1",)} and R8.BOOT_SEED == 20261212


def test_changed_protocol_is_refused(tmp_path):
    p = tmp_path / "x.protocol.json"
    p.write_bytes(open(R.PROTOCOL, "rb").read() + b" ")
    with pytest.raises(R.Refused):
        R.load_protocol(str(p))


def test_pairs_are_hourly_night_and_never_reach_h2():
    pw, cal = R.night_pairs("pw"), R.night_pairs("cal9")
    assert len(pw) == 5800 and len(cal) == 176 * 8 * 5 == 7040
    assert pw == R8.night_pairs("pw")                                          # R8's scored window, new stations
    for pairs in (pw, cal):
        assert {R.valid_of(p).hour for p in pairs} == set(R.NIGHT_HOURS) and {l for _, l in pairs} == set(R.LEADS)
        assert {t.hour for t, _ in pairs} == set(range(24))
    assert cal[0][0] == dt.datetime(2024, 10, 6, 7, tzinfo=UTC) and max(R.valid_of(p) for p in cal) == dt.datetime(2025, 3, 31, 8, tzinfo=UTC)
    assert max(t for t, _ in pw + cal) < R.H2_START and max(R.valid_of(p) for p in pw + cal) < R.H2_START
    assert all(sum(1 for _, l in cal if l == lead) == 176 * 8 for lead in R.LEADS)
    smoke = R.month_pairs("pw", "smoke")
    assert len(smoke) == 40 and {R.valid_of(p).date() for p in smoke} == {R.SMOKE_DATE}
    for w in R.WINDOWS:
        months = [m for m in R.FETCH_MONTHS[w] if m != "smoke"]
        assert sorted(p for m in months for p in R.month_pairs(w, m)) == R.night_pairs(w)
    assert R.obs_days("cal9")[0] == dt.date(2024, 10, 7) and R.obs_days("cal9")[-1] == dt.date(2025, 3, 31)
    assert len(R.obs_days("cal9")) == 176 and len(R.obs_days("pw")) == 145
    for bad in (lambda: R.night_pairs("h2"), lambda: R.night_pairs("cal_h1"), lambda: R.key_for("fetch", "h2", "2026-10"),
                lambda: R.month_pairs("cal9", "smoke"), lambda: R.month_pairs("cal9", "2025-04"),
                lambda: R.obs_days("cal9", [(dt.datetime(2025, 4, 1, 0, tzinfo=UTC), 1)])):
        with pytest.raises(R.Refused):
            bad()


def test_import_stays_offline():
    code = ("import sys; sys.path.insert(0, %r); import wind_strong_night_r9; "
            "assert not {'numpy', 'eccodes', 'sector_wind'} & set(sys.modules)") % os.path.dirname(HERE)
    subprocess.run([sys.executable, "-c", code], check=True)


def test_plan_estimates_stay_under_the_stop_and_budget():
    for w in R.WINDOWS:
        p = R.plan(w)
        assert p["estimatedBytes"] < R.PROJECTED_STOP_BYTES < p["budgetBytes"] and p["hrrrMessages"] == 6 * p["initLeadPairs"]
    assert R.plan("pw")["nbmMessages"] == 3 * 5800 and R.plan("cal9")["nbmMessages"] == 0
    assert [f[:2] for f in R.HRRR_FIELDS] == [("UGRD", "10 m above ground"), ("VGRD", "10 m above ground"), ("UGRD", "80 m above ground"),
                                              ("VGRD", "80 m above ground"), ("TMP", "2 m above ground"), ("TMP", "surface")]
    assert R.HRRR_WORKERS == 8 and R.HRRR_URL.startswith("https://noaa-hrrr-bdp-pds.s3.amazonaws.com/hrrr.{d}/conus/hrrr.t")
    assert R.HRRR_HOST not in WSW.ALLOWED_HOSTS                                 # added only inside the fetch


# --------------------------------------------------------------------------------------------------------------- selection
def test_pw4_selection_excludes_r6_r7_r8_buffer_and_presence_failures(tmp_path, monkeypatch):
    sel = R.select_pw4(*_selection_inputs(tmp_path, monkeypatch))
    ids = [s["id"] for s in sel["stations"]]
    assert sel["status"] == "SELECTED" and len(ids) == 8
    assert not set(ids) & set(R8.R6_PW_IDS + R8.R7_PW2_IDS + R.R8_PW3_IDS + ("NEAR7", "NEAR8", "OFF", "END", "NOGH", "LOW"))
    dropped = {d["id"]: d["why"] for d in sel["dropped"]}
    assert "RMG" in dropped["NEAR8"] and "R8 PW3" in dropped["NEAR8"] and "R7 PW2" in dropped["NEAR7"]
    assert all(dropped[i] == "excluded id" for i in R.R8_PW3_IDS)
    assert all(s["rankKey"] == R.sha256_bytes((R.PW_SALT + s["id"]).encode()) for s in sel["stations"])
    eligible = [f"{n}0{k}" for n in "ATMG" for k in range(1, 7)]
    assert sel["eligibleRanking"] == sorted(eligible, key=lambda i: R.sha256_bytes((R.PW_SALT + i).encode()))
    assert R8.PW3_SALT == "WSW-2026-12-12-R8|" and WSW.PW_SALT == "WSW-2026-11-25-R6|" and WSW.PW_COUNT == 8   # restored
    r8_sel = R8.select_pw3(*_selection_inputs(tmp_path, monkeypatch))
    assert [s["id"] for s in r8_sel["stations"]] != ids                       # a different salt, a different walk


def test_pw4_selection_keeps_seven_and_six_and_is_not_evaluable_below_six(tmp_path, monkeypatch):
    ga_ms = [f"G0{k}" for k in range(1, 7)] + [f"M0{k}" for k in range(2, 7)]
    sel = R.select_pw4(*_selection_inputs(tmp_path, monkeypatch, drop=ga_ms))   # AL 3 + TN 3 + MS 1 reachable
    assert sel["status"] == "SELECTED" and sel["stationCount"] == 7 and sel["countUsed"] == 7 and WSW.PW_COUNT == 8
    cfg = R.pw4_config({"stations": sel["stations"]})
    assert len(cfg["stations"]) == 7 and set(cfg["lakes"]) == {f"pw-{s['id']}" for s in sel["stations"]} and WSW.PW_COUNT == 8
    sel6 = R.select_pw4(*_selection_inputs(tmp_path, monkeypatch, drop=ga_ms + ["M01"]))
    assert sel6["status"] == "SELECTED" and sel6["stationCount"] == 6
    few = R.select_pw4(*_selection_inputs(tmp_path, monkeypatch, drop=ga_ms + ["M01", "T01", "T02", "T03", "T04", "T05"]))
    assert few["status"] == "NOT_EVALUABLE" and few["stations"] == [] and "fewer than 6" in few["why"] and WSW.PW_COUNT == 8
    assert {f["id"] for f in few["presenceFailed"]} >= {"OFF", "END", "NOGH", "LOW"} and few["countUsed"] is None   # details kept
    with pytest.raises(R.Refused):
        R.pw4_config({"stations": sel6["stations"][:5]})


def test_select_is_a_one_shot_result_step_and_stores_its_metadata(home, tmp_path, monkeypatch, capsys):
    out = str(home)
    assert R.main(["fit", "--out", out]) == 3
    assert "no counted PW4 station selection" in capsys.readouterr().err
    args, raw = _select_args(home, tmp_path, monkeypatch)
    assert R.main(args[:-2]) == 3                                                 # every pinned file is required
    assert R.main(args) == 0
    led = R._open_ledger()
    path = home / "pw" / R.STATIONS_FILE
    e = led.require("select", "select:pw")
    assert e["outputs"]["stations"] == R.sha256_file(str(path)) and e["result"]["status"] == "SELECTED"
    doc = json.loads(path.read_text())
    assert doc["schema"] == R.STATIONS_SCHEMA and len(doc["stations"]) == 8 and doc["labels"] == R.LABELS
    assert doc["stationCount"] == doc["rule"]["count"] == 8 and doc["rule"]["maximum"] == 8 and e["result"]["stationCount"] == 8
    assert doc["exclusionSources"]["r8Pw3Stations"]["sha256"] == R.R8_PW3_STATIONS_SHA256 and "R8 PW3" in doc["rule"]["excluded"]
    assert doc["metadata"]["ghcnh-inventory.txt"]["sha256"] == R.sha256_bytes(raw["ghcnh-inventory.txt"])
    assert set(doc["config"]["lakes"]) == {f"pw-{s['id']}" for s in doc["stations"]}
    assert R.main(args) == 3                                                       # one shot
    assert R.main(["fetch", "--window", "pw", "--month", "smoke", "--out", out, "--min-free-gb", "0"]) == 3
    assert "no counted fit" in capsys.readouterr().err


def test_not_evaluable_selection_stops_every_fetch_and_the_fit(home, tmp_path, monkeypatch, capsys):
    ga_ms = [f"G0{k}" for k in range(1, 7)] + [f"M0{k}" for k in range(1, 7)] + ["T01", "T02", "T03", "T04", "T05"]
    args, _ = _select_args(home, tmp_path, monkeypatch, drop=ga_ms)
    assert R.main(args) == 0
    doc = json.loads((home / "pw" / R.STATIONS_FILE).read_text())
    assert doc["status"] == "NOT_EVALUABLE" and doc["stations"] == [] and "config" not in doc
    assert doc["stationCount"] == 0 and doc["rule"]["count"] is None and {f["id"] for f in doc["presenceFailed"]} >= {"OFF", "LOW"}
    capsys.readouterr()
    assert R.main(["fetch", "--window", "cal9", "--month", "2024-10", "--out", str(home), "--min-free-gb", "0"]) == 3
    assert "NOT_EVALUABLE" in capsys.readouterr().err
    assert R.main(["fit", "--out", str(home)]) == 3
    assert "NOT_EVALUABLE" in capsys.readouterr().err


def test_fetch_and_out_guards(home, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(R, "_utcnow", lambda: dt.datetime(2026, 12, 13, 10, 41, tzinfo=UTC))
    assert R.main(["fetch", "--window", "cal9", "--month", "2024-10", "--out", str(home), "--min-free-gb", "0"]) == 3
    assert "busy minutes" in capsys.readouterr().err
    for bad in ("wsw-2026-12-12-r8", "wsw-2026-12-11-r7", "wsw-2026-11-25-r6"):
        with pytest.raises(R.Refused):
            R.guard_r9_out(str(tmp_path / bad))
        with pytest.raises(R.Refused):
            R.guard_r9_out(str(tmp_path / bad / R.OUT_NAME))
    assert R.guard_r9_out(str(tmp_path / R.OUT_NAME)).endswith(R.OUT_NAME)


# ------------------------------------------------------------------------------------------------------------- classifier
def test_features_and_missing_inputs():
    f = R.features({"s10": 3.0, "s80": 9.0, "t2m": 271.0, "tsfc": 268.5})
    assert f == {"x1": 3.0, "x2": pytest.approx(math.log(9.5 / 3.5)), "x3": pytest.approx(2.5)}
    assert R.FEATURES == {"H-S": ("x1", "x2", "x3"), "H-W": ("x1",)}
    for k in ("s10", "s80", "t2m", "tsfc"):
        assert R.features({"s10": 3.0, "s80": 9.0, "t2m": 271.0, "tsfc": 268.5, k: None}) is None
        assert R.features({"s10": 3.0, "s80": 9.0, "t2m": 271.0, "tsfc": 268.5, k: float("nan")}) is None


def test_damped_newton_recovers_a_known_model_and_matches_r8_where_r8_converges():
    rng = random.Random(3)
    X, y = [], []
    for _ in range(4000):
        a, b = rng.gauss(0, 1), rng.gauss(0, 1)
        X.append([a, b])
        y.append(int(rng.random() < R8._sigmoid(-1.0 + 2.0 * a - 1.0 * b)))
    fit = R.fit_logistic(X, y, lam=0.0)
    assert fit["converged"] and fit["coef"] == pytest.approx([-1.0, 2.0, -1.0], abs=0.15)
    ridge = R.fit_logistic(X, y, lam=1000.0)
    assert abs(ridge["coef"][1]) < abs(fit["coef"][1])                              # the penalty shrinks the slopes
    r8 = R8.fit_logistic(X, y, lam=1.0)
    r9 = R.fit_logistic(X, y, lam=1.0)
    assert r8["converged"] and r9["converged"] and r9["coef"] == pytest.approx(r8["coef"], abs=1e-7)
    assert not R.fit_logistic(X, y, max_iter=1)["converged"]                        # not converged -> the caller records NOT_FITTED
    with pytest.raises(ValueError):
        R.fit_logistic(X, [0] * len(X))


def _rare_event_set(seed=1, n=47000, events=49):
    """An R8-like CAL set: ~47,000 standardized rows, 49 events (~0.1%), events far out on x1 (strong separation)."""
    rng = random.Random(seed)
    X, y = [], []
    for i in range(n):
        e = i < events
        X.append([rng.gauss(6.0, 0.5) if e else rng.gauss(0.0, 1.0), rng.gauss(0, 1), rng.gauss(0, 1)])
        y.append(int(e))
    cols = list(zip(*X))
    m = [sum(c) / n for c in cols]
    s = [math.sqrt(sum((v - mm) ** 2 for v in c) / n) for c, mm in zip(cols, m)]
    return [[(v - mm) / ss for v, mm, ss in zip(r, m, s)] for r in X], y


def _reference_fit(X, y, lam=1.0):
    """An independent reference: plain Newton from b = 0 (not logit(ybar)) that halves until the gradient NORM falls, stopped when
    max|gradient| < 1e-9. A different start, merit function and stopping rule from the runner's solver."""
    Z = [[1.0] + list(x) for x in X]
    b = [0.0] * len(Z[0])

    def gh(b):
        k1 = len(b)
        g, H = [0.0] * k1, [[0.0] * k1 for _ in range(k1)]
        for zi, yi in zip(Z, y):
            p = R8._sigmoid(sum(a * c for a, c in zip(b, zi)))
            for a in range(k1):
                g[a] += (yi - p) * zi[a]
                for c in range(k1):
                    H[a][c] += p * (1 - p) * zi[a] * zi[c]
        for j in range(1, k1):
            g[j] -= lam * b[j]
            H[j][j] += lam
        return g, H
    for _ in range(200):
        g, H = gh(b)
        if max(abs(x) for x in g) < 1e-9:
            return b
        s, t, m = R8._solve(H, g), 1.0, math.fsum(x * x for x in g)
        while True:
            nb = [a + t * c for a, c in zip(b, s)]
            if math.fsum(x * x for x in gh(nb)[0]) < m or t < 1e-12:
                break
            t /= 2
        b = nb
    raise AssertionError("the reference did not converge")


def test_rare_event_set_where_r8_raises_converges_with_the_r9_solver():
    X, y = _rare_event_set()
    assert len(X) == 47000 and sum(y) == 49
    with pytest.raises((ArithmeticError, OverflowError, ValueError)):
        R8.fit_logistic(X, y)                                                       # R8's undamped Newton: singular system
    r9 = R.fit_logistic(X, y)
    assert r9["converged"] and r9["iterations"] < R.NEWTON_MAX_ITER and r9["maxAbsGradient"] < 1e-6
    ref = _reference_fit(X, y)
    assert r9["coef"] == pytest.approx(ref, abs=1e-6)
    assert r9["coef"][1] > 2.0 and r9["coef"][0] < -10.0                            # strong slope held finite by the ridge


def test_fit_uses_the_stability_signals_and_respects_far_on_cal9():
    rows = _cal_rows()
    acc = _acc(rows)
    with pytest.raises(R.Refused):
        R.fit_from_rows(rows, dict(acc, missingObsDays=["2024-11-01"]))           # a CAL9 gap refuses
    fit = R.fit_from_rows(rows, acc)
    hs, hw = fit["H-S"], fit["H-W"]
    assert fit["status"] == hs["status"] == "FITTED" and hw["status"] == "FITTED"
    assert len(hs["coef"]) == 4 and hs["coef"][1] > 0 and hs["coef"][2] < 0 and hs["coef"][3] < 0   # speed up; shear, inversion down
    assert hs["thresholdRule"] == "everyLead" and hs["calFar"] <= 0.5 and hs["calCsi"] > hw["calCsi"]
    assert hs["solver"] == "damped Newton with backtracking" and hs["maxAbsGradient"] < 1e-6
    assert 0 < hw["impliedS10CutMS"] < 12
    for bad in (dict(rows[0], init="2025-03-31T23:00:00Z", valid="2025-04-01T01:00:00Z", lead=2),
                dict(rows[0], init="2025-03-31T07:00:00Z", valid="2025-04-01T01:00:00Z", lead=18),
                dict(rows[0], init="2026-10-06T23:00:00Z", valid="2026-10-07T01:00:00Z", lead=2)):
        with pytest.raises(R.Refused):
            R.fit_from_rows([bad] + rows[1:], acc)                                  # outside CAL9, never H2


def test_fit_is_not_fitted_with_too_few_events():
    rows = _cal_rows()
    for r in rows:
        r["obsSpeed"], r["obsEvent"] = 1.0, False
    for r in rows[:10]:
        r["obsSpeed"], r["obsEvent"] = 9.0, True
    fit = R.fit_from_rows(rows, _acc(rows))
    assert fit["status"] == "NOT_FITTED" and "event rows" in fit["H-S"]["reason"]
    res = R.score(_rows(n_days=5), fit, _acc(_rows(n_days=5)), boot_n=10)
    assert res["outcome"] == "NOT_FITTED"


# ---------------------------------------------------------------------------------------------------------------- scoring
def test_score_supported_with_gate_for_all_three_methods():
    fit = _fit()
    rows = _rows(n_days=40, seed=11)
    res = R.score(rows, fit, _acc(rows), boot_n=200)
    assert res["outcome"] == "SUPPORTED" and min(res["observedEventsByLead"].values()) >= 8
    assert all(v["lowerBound"] > 0 for v in res["bootstrap"]["csiHsMinusB0"].values())
    assert set(res["bootstrap"]["csiHsMinusHw"]["1"]) == {"p2_5", "median", "p97_5"} and res["bootstrap"]["seed"] == R.BOOT_SEED
    assert set(res["dim1Gate"]) == {"B0", "H-S", "H-W"} and res["metrics"]["B0"]["rubricDim1GatePass"] is False
    assert res["metrics"]["H-S"]["pooled"]["csi"] > res["metrics"]["B0"]["pooled"]["csi"]


def test_score_not_supported_when_the_signal_is_absent():
    fit = _fit()
    rows = _rows(n_days=40, seed=12)
    rng = random.Random(5)
    for r in rows:                                     # on these rows shear and inversion carry no information: obs ~ S10
        r["obsSpeed"] = max(0.0, r["s10"] + rng.gauss(0, 0.5))
        r["b0S10"] = r["s10"]
        r["s80"] = r["s10"] * rng.uniform(1.2, 2.7)
        r["t2m"] = r["tsfc"] + rng.uniform(-1.0, 3.0)
    assert R.score(rows, fit, _acc(rows), boot_n=200)["outcome"] == "NOT_SUPPORTED"


def test_score_incomplete_and_insufficient_events():
    fit = _fit()
    rows = _rows(n_days=40, seed=13)
    gappy = [dict(r, obsSpeed=None) if i % 10 == 0 else r for i, r in enumerate(rows)]
    assert R.score(gappy, fit, _acc(gappy), boot_n=10)["outcome"] == "INCOMPLETE"                     # 10% without obs
    a = _acc(rows, missingPairs=int(0.02 * _acc(rows)["plannedPairs"]))
    assert R.score(rows, fit, a, boot_n=10)["outcome"] == "INCOMPLETE"                              # > 1% pairs missing
    calm = [dict(r, obsSpeed=min(r["obsSpeed"], 6.0)) for r in rows]
    for r in calm[:5]:
        r["obsSpeed"] = 9.0
    res = R.score(calm, fit, _acc(calm), boot_n=10)
    assert res["outcome"] == "INSUFFICIENT_EVENTS" and "bootstrap" not in res
    nf = dict(fit, **{"H-S": dict(fit["H-S"], status="NOT_FITTED", reason="x")})
    assert R.score(gappy, nf, _acc(gappy), boot_n=10)["outcome"] == "NOT_FITTED"                       # precedence


def test_missing_inputs_are_no_event_forecasts():
    fit = _fit()
    r = {"s10": 9.5, "s80": 10.0, "t2m": 270.0, "tsfc": 271.0, "b0S10": 9.5}
    assert R.forecasts(r, fit) == {"B0": True, "H-S": True, "H-W": True}
    for k in ("s80", "t2m", "tsfc"):
        assert R.forecasts(dict(r, **{k: None}), fit) == {"B0": True, "H-S": False, "H-W": True}
    assert R.forecasts(dict(r, s10=None), fit) == {"B0": True, "H-S": False, "H-W": False}
    assert R.forecasts(dict(r, b0S10=None), fit) == {"B0": False, "H-S": True, "H-W": True}


def test_bootstrap_is_r8s_with_the_r9_seed():
    fit = _fit()
    rows = _rows(n_days=10, seed=14)
    for r in rows:
        r["obsEvent"] = r["obsSpeed"] >= R.T15
    fc = [R.forecasts(r, fit) for r in rows]
    a, b = R.bootstrap(rows, fc, n=50), R.bootstrap(rows, fc, n=50)
    assert a == b and a["nBlocks"] == 2 * 10 and a["seed"] == 20261213 and a["blocks"] == "station x UTC valid date"
    r8 = R8.bootstrap(rows, [{"B0": f["B0"], "C-S": f["H-S"], "C-W": f["H-W"]} for f in fc], 50, 20261213)
    assert a["csiHsMinusB0"] == r8["csiCsMinusB0"] and a["csiHsMinusHw"] == r8["csiCsMinusCw"]
    assert R.bootstrap(rows, fc, n=50, seed=1) != a


# ------------------------------------------------------------------------------------------- runtime: synthetic GRIB and store
STN = {"ZZZ": {"lake": "pw-ZZZ", "network": "IEM AL_ASOS", "lat": 33.0, "lon": -87.0, "sensorHeightM": 10.0},
       "YYY": {"lake": "pw-YYY", "network": "IEM AL_ASOS", "lat": 33.05, "lon": -86.93, "sensorHeightM": 10.0}}
NX = NY = 12
GKEY = f"lambert:{NX}x{NY}:32.9:-87.1:3000.0"


def _cfg():
    return {"lakes": {s["lake"]: {"bbox": [s["lon"] - 0.15, s["lat"] - 0.15, s["lon"] + 0.15, s["lat"] + 0.15]} for s in STN.values()},
            "stations": {k: dict(v) for k, v in STN.items()}}


def _install_grid(grib, np):
    """A SYNTHETIC 12 x 12 grid at 0.01 degree spacing from (32.95, -87.05) registered as the decoded grid."""
    lat = np.array([32.95 + 0.01 * r for r in range(NY) for _ in range(NX)])
    lon = np.array([-87.05 + 0.01 * c for _ in range(NY) for c in range(NX)])
    grib._GRIDS[GKEY] = (lat, lon)
    return lat, lon


IDX_FIELDS = [("REFC", "entire atmosphere"), ("UGRD", "80 m above ground"), ("VGRD", "80 m above ground"), ("TMP", "surface"),
              ("TMP", "2 m above ground"), ("UGRD", "10 m above ground"), ("VGRD", "10 m above ground"), ("DSWRF", "surface")]


def _idx(grib, lead, extra=()):
    ent = [grib.IdxEntry(i + 1, 1000 * i, 1000 * i + 999, v, lv, f"{lead} hour fcst", "") for i, (v, lv) in enumerate(IDX_FIELDS)]
    n = len(ent)
    ent += [grib.IdxEntry(n + 1 + j, 1000 * (n + j), 1000 * (n + j) + 999, v, lv, step, "") for j, (v, lv, step) in enumerate(extra)]
    return ent


def _fake_grib(monkeypatch, grib, np, values=None, grid_of=None, lead=6, extra=()):
    """read_idx/fetch/decode on SYNTHETIC messages: the range start picks the field; values are smooth planes."""
    _install_grid(grib, np)
    rr, cc = np.divmod(np.arange(NX * NY), NX)
    base = {"UGRD:80 m above ground": 9.0 + 0.01 * cc, "VGRD:80 m above ground": 12.0 + 0.01 * rr, "TMP:surface": 270.0 + 0.0 * rr,
            "TMP:2 m above ground": 273.0 + 0.01 * rr, "UGRD:10 m above ground": 3.0 + 0.01 * cc, "VGRD:10 m above ground": 4.0 + 0.01 * rr}
    base.update(values or {})
    by_start = {e.start: f"{e.var}:{e.level}" for e in _idx(grib, lead, extra)}
    asked, threads = [], set()

    def fetch(url, rng=None, **kw):
        asked.append(rng)
        threads.add(threading.get_ident())
        return by_start[rng[0]].encode()

    def decode(blob):
        name = blob.decode()
        vals = np.asarray(base.get(name, np.zeros(NX * NY)), dtype=float)
        key = (grid_of or {}).get(name, GKEY)
        return grib.Field(vals, key, name, True, False, -97.5, 38.5, np.isnan(vals))
    monkeypatch.setattr(grib, "read_idx", lambda url: _idx(grib, lead, extra))
    monkeypatch.setattr(grib, "fetch", fetch)
    monkeypatch.setattr(grib, "decode", decode)
    monkeypatch.setattr(R, "HRRR_SHAPE", (NX, NY))
    return asked, threads


def _runtime():
    np = pytest.importorskip("numpy")
    pytest.importorskip("eccodes")
    grib, ingest, interp, store, validate = R8._runtime()
    return np, grib, ingest, store, validate


def test_pick_messages_takes_the_six_instantaneous_fields_only(monkeypatch):
    _, grib, _, _, _ = _runtime()
    decoys = [("UGRD", "10 m above ground", "5-6 hour max fcst"), ("TMP", "2 m above ground", "16 hour fcst"),
              ("VGRD", "80 m above ground", "0-6 hour ave fcst")]
    got = R.pick_messages(_idx(grib, 6, decoys), 6)
    assert {n: (e.var, e.level, e.step) for n, e in got.items()} == {n: (v, lv, "6 hour fcst") for v, lv, n in R.HRRR_FIELDS}
    dup = _idx(grib, 6, [("UGRD", "10 m above ground", "6 hour fcst")])
    with pytest.raises(grib.DecodeError):
        R.pick_messages(dup, 6)                                                     # a duplicate instantaneous message refuses
    with pytest.raises(grib.DecodeError):
        R.pick_messages([e for e in _idx(grib, 6) if e.level != "surface" or e.var != "TMP"], 6)


def test_nearest_points_is_the_great_circle_nearest_grid_point():
    np, grib, _, _, _ = _runtime()
    lat, lon = _install_grid(grib, np)
    got = R.nearest_points(lat, lon, STN)
    for sid, s in STN.items():
        d = [WSW.haversine_km(s["lat"], s["lon"], la, lo) for la, lo in zip(lat, lon)]
        assert got[sid]["index"] == int(np.argmin(d)) and got[sid]["distanceKm"] == pytest.approx(min(d), abs=1e-3)


def test_ingest_hrrr_pair_writes_point_values_and_caches_the_index(tmp_path, monkeypatch):
    np, grib, _, store, _ = _runtime()
    st = store.LocalStore(str(tmp_path / "store"))
    asked, threads = _fake_grib(monkeypatch, grib, np, extra=[("UGRD", "10 m above ground", "5-6 hour max fcst")])
    init = dt.datetime(2024, 11, 1, 1, tzinfo=UTC)
    assert R.ingest_hrrr_pair(st, STN, init, 6) == "complete"
    assert sorted(asked) == [(1000, 1999), (2000, 2999), (3000, 3999), (4000, 4999), (5000, 5999), (6000, 6999)]   # never REFC/DSWRF/max
    obj = st.get_json(R.hrrr_key(init, 6))
    assert obj["status"] == "complete" and obj["validTime"] == "2024-11-01T07:00:00Z" and obj["producer"] == R.PROTOCOL_ID
    lat, lon = grib._GRIDS[GKEY]
    for sid, s in STN.items():
        i = R.nearest_points(lat, lon, {sid: s})[sid]["index"]
        r, c = divmod(i, NX)
        v = obj["stations"][sid]
        assert v["s10"] == pytest.approx(math.hypot(3.0 + 0.01 * c, 4.0 + 0.01 * r), abs=1e-3)
        assert v["s80"] == pytest.approx(math.hypot(9.0 + 0.01 * c, 12.0 + 0.01 * r), abs=1e-3)
        assert v["t2m"] - v["tsfc"] == pytest.approx(3.0 + 0.01 * r, abs=1e-3)
    nearest = st.get_json(obj["nearest"])
    assert nearest["gridSha256"] == obj["gridSha256"] == R.grid_sha256(GKEY) and set(nearest["stations"]) == set(STN)
    assert obj["nearest"] == f"grids/hrrr/nearest-{obj['gridSha256'][:16]}.json"
    R._NEAREST.clear()
    monkeypatch.setattr(R, "nearest_points", lambda *a: (_ for _ in ()).throw(AssertionError("index recomputed")))
    assert R.ingest_hrrr_pair(st, STN, init + dt.timedelta(hours=1), 6) == "complete"     # the cached index (same grid hash) is used
    assert "GRIB" not in json.dumps(st.list("hrrr")) and all(p.endswith(".json.gz") for p in st.list("hrrr"))


def test_ingest_hrrr_pair_refuses_bad_grids_and_implausible_values(tmp_path, monkeypatch):
    np, grib, _, store, _ = _runtime()
    st = store.LocalStore(str(tmp_path / "store"))
    init = dt.datetime(2024, 11, 1, 1, tzinfo=UTC)
    _fake_grib(monkeypatch, grib, np, grid_of={"TMP:surface": "lambert:12x12:0:0:3000.0"})
    assert "different grids" in R.ingest_hrrr_pair(st, STN, init, 6) and not st.exists(R.hrrr_key(init, 6))
    _fake_grib(monkeypatch, grib, np, values={"TMP:surface": np.full(NX * NY, 400.0)})
    assert "plausible temperature" in R.ingest_hrrr_pair(st, STN, init, 6)
    _fake_grib(monkeypatch, grib, np)
    monkeypatch.setattr(R, "HRRR_SHAPE", (1799, 1059))
    assert "not the HRRR CONUS" in R.ingest_hrrr_pair(st, STN, init, 6)
    _fake_grib(monkeypatch, grib, np)
    far = {"FAR": {"lake": "pw-FAR", "lat": 34.0, "lon": -87.0}}
    assert "farther than" in R.ingest_hrrr_pair(st, far, init, 6) and not st.exists(R.hrrr_key(init, 6))
    _fake_grib(monkeypatch, grib, np, values={"UGRD:10 m above ground": np.where((np.arange(NX * NY) // NX) % 2, 0.0, 30.0)})
    assert "self-check" in R.ingest_hrrr_pair(st, STN, init, 6)                      # a scrambled field fails the decoder check
    _fake_grib(monkeypatch, grib, np)
    nan_t = np.full(NX * NY, np.nan)
    _fake_grib(monkeypatch, grib, np, values={"TMP:2 m above ground": nan_t})
    assert R.ingest_hrrr_pair(st, STN, init, 6) == "complete"
    assert all(v["t2m"] is None and v["s10"] is not None for v in st.get_json(R.hrrr_key(init, 6))["stations"].values())


def test_serial_budget_counts_every_concurrent_attempt_and_byte(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    class Op:
        def open(self, req, timeout=None):
            class Resp:
                body = b"x" * 1000

                def __enter__(s):
                    return s

                def __exit__(s, *a):
                    return False

                def read(s, n=-1):
                    b, s.body = s.body, b""
                    return b
            return Resp()
    budget = WSW.Budget(str(tmp_path / "b.json"))
    with R._patched(WSW, ALLOWED_HOSTS=set(WSW.ALLOWED_HOSTS) | {R.HRRR_HOST}):
        fetch = R.serial_budgeted_fetch(budget, RuntimeError, opener=Op())
        with ThreadPoolExecutor(max_workers=R.HRRR_WORKERS) as ex:
            out = list(ex.map(lambda i: fetch("https://noaa-hrrr-bdp-pds.s3.amazonaws.com/x", (0, 999)), range(400)))
    assert len(out) == 400 and budget.bytes == 400_000 and budget.attempts == 400
    with pytest.raises(R.Refused):
        R.serial_budgeted_fetch(budget, RuntimeError, opener=Op())("https://noaa-hrrr-bdp-pds.s3.amazonaws.com/x")   # host not listed


def test_do_fetch_is_budgeted_resumable_and_fetches_nbm_only_in_pw(tmp_path, monkeypatch):
    np, grib, ingest, store, _ = _runtime()
    real = (grib.fetch, ingest.fetch)
    seen = {"hrrr": [], "nbm": [], "days": []}

    def fake_hrrr(st, stations, t, lead, workers=8):
        seen["hrrr"].append((t, lead))
        grib.fetch(R.hrrr_url(t, lead))
        st.put_json(R.hrrr_key(t, lead), {"status": "complete", "stations": {}})
        return "complete"

    def fake_nbm(st, cfg, t, lead):
        seen["nbm"].append((t, lead))
        grib.fetch("https://noaa-nbm-grib2-pds.s3.amazonaws.com/core")
        for lk in cfg["lakes"]:
            st.put_json(R8.pair_key(lk, t, lead), {"status": "complete"})
        return "complete"

    def fake_metar(st, cfg, d):
        seen["days"].append(d.date())
        ingest.fetch("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py")
        st.put_json(f"metar/{d:%Y%m%d}.json.gz", {"observations": []})
        return 0

    class Op:
        def open(self, req, timeout=None):
            class Resp:
                body = b"abc"

                def __enter__(s):
                    return s

                def __exit__(s, *a):
                    return False

                def read(s, n=-1):
                    b, s.body = s.body, b""
                    return b
            return Resp()
    monkeypatch.setattr(R, "ingest_hrrr_pair", fake_hrrr)
    monkeypatch.setattr(R8, "ingest_pair", fake_nbm)
    monkeypatch.setattr(ingest, "ingest_metar_day", fake_metar)
    pairs = R.month_pairs("cal9", "2025-03")[:20]
    res = R.do_fetch("cal9", str(tmp_path), pairs, WSW.Budget(str(tmp_path / "b.json")), 0, opener=Op(), cfg=_cfg())
    assert seen["hrrr"] == pairs and not seen["nbm"] and res["hrrrBytes"] == 3 * len(pairs) and res["nbmBytes"] == 0
    assert seen["days"] == sorted({R.valid_of(p).date() for p in pairs})
    assert (grib.fetch, ingest.fetch) == real and R.HRRR_HOST not in WSW.ALLOWED_HOSTS
    again = R.do_fetch("cal9", str(tmp_path), pairs, WSW.Budget(str(tmp_path / "b.json")), 0, opener=Op(), cfg=_cfg())
    assert again["pairsFetched"] == 0 and again["metarDaysFetched"] == 0                    # resumable: nothing re-downloaded
    smoke = R.month_pairs("pw", "smoke")
    res = R.do_fetch("pw", str(tmp_path), smoke, WSW.Budget(str(tmp_path / "p.json")), 0, opener=Op(), cfg=_cfg())
    assert seen["nbm"] == smoke and res["nbmBytes"] == res["hrrrBytes"] == 3 * 40
    doc = R.smoke_document(smoke, res, "x" * 64)
    assert doc["projectedWindowBytes"] == round(6 * 5800 + 3 * 145) and doc["stopIfProjectedAbove"] == R.PROJECTED_STOP_BYTES
    monkeypatch.setattr(R, "ingest_hrrr_pair", lambda st, s, t, l, workers=8: grib.fetch("https://example.invalid/x"))
    with pytest.raises(R.Refused):                                                          # a host outside the protocol list
        R.do_fetch("cal9", str(tmp_path / "c"), pairs[:1], WSW.Budget(str(tmp_path / "c.json")), 0, opener=Op(), cfg=_cfg())
    assert (grib.fetch, ingest.fetch) == real and R.HRRR_HOST not in WSW.ALLOWED_HOSTS


def _small_pairs(n_days, start):
    out = []
    for d in range(n_days):
        day = start + dt.timedelta(days=d)
        for h in R.NIGHT_HOURS:
            v = dt.datetime(day.year, day.month, day.day, h, tzinfo=UTC)
            out += [(v - dt.timedelta(hours=l), l) for l in R.LEADS]
    return sorted(out)


def _put_obs(st, day, obs, stations=STN):
    st.put_json(f"metar/{day:%Y%m%d}.json.gz", {"observations": [
        {"station": sid, "validTime": f"{v - dt.timedelta(minutes=3):%Y-%m-%dT%H:%M:%SZ}", "speedMS": sp, "dirFromDeg": 200.0, "gustMS": None}
        for v, sp in sorted(obs.items()) if v.date() == day for sid in stations]})


def _nbm_grid(st, lake, s):
    nx = 10
    st.put_json(f"grids/nbm/{lake}.json", {"gridKey": "lc:10x10", "nx": nx, "cells": [r * nx + c for r in range(3) for c in range(3)],
                                           "lat": [s["lat"] - 0.02 + 0.02 * r for r in range(3) for _ in range(3)],
                                           "lon": [s["lon"] - 0.02 + 0.02 * c for _ in range(3) for c in range(3)]})


def _built_store(tmp_path, monkeypatch, window="pw", n_days=5, hrrr_missing=0, nbm_missing=0, obs_missing_share=0.0, root=None):
    np, grib, ingest, store, _ = _runtime()
    root = str(root or tmp_path / "store")
    start = dt.date(2025, 11, 1) if window == "pw" else dt.date(2024, 11, 1)
    pairs = _small_pairs(n_days, start)
    monkeypatch.setattr(R, "night_pairs", lambda w: list(pairs))
    monkeypatch.setattr(R8, "night_pairs", lambda w: list(pairs))
    st = store.LocalStore(root)
    for sid, s in STN.items():
        _nbm_grid(st, s["lake"], s)
    for i, (t, l) in enumerate(pairs):
        if i >= hrrr_missing:
            st.put_json(R.hrrr_key(t, l), {"status": "complete", "stations": {
                sid: {"s10": 8.0 if l == 1 else 4.0, "s80": 10.0, "t2m": 271.0, "tsfc": 270.0 if sid == "ZZZ" else None} for sid in STN}})
        if window == "pw" and i < len(pairs) - nbm_missing:
            for sid, s in STN.items():
                st.put_json(R8.pair_key(s["lake"], t, l), {"grid": f"grids/nbm/{s['lake']}.json", "status": "complete", "modelVersion": "NBM v4.3",
                                                          "step": {"speedMS": [7.0 if l == 3 else 5.0] * 9, "dirFromDeg": [200.0] * 9,
                                                                   "wind80MS": [9.0] * 9}})
    valids = sorted({R.valid_of(p) for p in pairs})
    n_drop = round(obs_missing_share * len(valids))
    obs = {v: 7.5 for v in valids[n_drop:]}
    for d in sorted({v.date() for v in valids}):
        _put_obs(st, d, obs)
    return root, pairs


def test_build_rows_cal9_values_and_accounting(tmp_path, monkeypatch):
    root, pairs = _built_store(tmp_path, monkeypatch, window="cal9", n_days=5)
    rows, acc = R.build_rows("cal9", root, _cfg())
    assert len(rows) == acc["plannedRows"] == 2 * len(pairs) == 400 and acc["missingPairs"] == 0 and not acc["missingObsDays"]
    z1 = next(r for r in rows if r["lead"] == 1 and r["station"] == "ZZZ")
    assert (z1["s10"], z1["s80"], z1["t2m"], z1["tsfc"], z1["obsSpeed"]) == (8.0, 10.0, 271.0, 270.0, 7.5) and "b0S10" not in z1
    assert acc["tsfcMissing"] == acc["featuresMissing"] == 200 and acc["obsMissing"] == 0 and R8.completeness_gap(acc) is None
    for r in rows:
        r["obsEvent"] = r["obsSpeed"] >= R.T15
    R.guard_fit_rows(rows)


def test_build_rows_pw_takes_b0_from_r8s_nbm_rows(tmp_path, monkeypatch):
    root, pairs = _built_store(tmp_path, monkeypatch, window="pw", n_days=5)
    rows, acc = R.build_rows("pw", root, _cfg())
    assert len(rows) == 400 and acc["missingPairs"] == 0 and acc["nbm"]["missingPairs"] == 0 and acc["nbm"]["weightsNotBilinear"] == 0
    r3 = next(r for r in rows if r["lead"] == 3 and r["station"] == "ZZZ")
    assert r3["b0S10"] == pytest.approx(7.0) and r3["s10"] == 4.0 and r3["nbmWeights"] == "bilinear" and r3["nbmVersion"] == "NBM v4.3"
    fit = {"H-S": {"status": "FITTED", "features": ["x1", "x2", "x3"], "mean": [5.0, 0.0, 0.0], "sd": [1.0] * 3, "coef": [0.0, 1.0, 0.0, 0.0],
                   "pStar": 0.5},
           "H-W": {"status": "FITTED", "features": ["x1"], "mean": [5.0], "sd": [1.0], "coef": [0.0, 1.0], "pStar": 0.5}}
    res = R.score(rows, fit, acc, boot_n=20)
    m = res["metrics"]
    assert m["B0"]["byLead"]["3"]["hits"] == 80 and m["B0"]["byLead"]["1"]["misses"] == 80          # NBM 7.0 at lead 3 only
    assert m["H-W"]["byLead"]["1"]["hits"] == 80 and m["H-S"]["byLead"]["1"]["hits"] == 40           # YYY has no TMP surface


def test_missing_pairs_one_percent_rule_counts_hrrr_and_nbm(tmp_path, monkeypatch):
    root, pairs = _built_store(tmp_path / "a", monkeypatch, n_days=5, hrrr_missing=1, nbm_missing=1)   # 2 of 200 = 1.0%: tolerated
    rows, acc = R.build_rows("pw", root, _cfg())
    assert acc["missingPairs"] == 2 and acc["hrrrMissingPairs"] == 1 and acc["nbm"]["missingPairs"] == 1 and len(rows) == 400
    assert R8.completeness_gap(acc) is None
    fit = _fit()
    assert all(not v for r in rows if r.get("hrrrPairMissing") for k, v in R.forecasts(r, fit).items() if k != "B0")
    assert all(not R.forecasts(r, fit)["B0"] for r in rows if r.get("nbmPairMissing"))
    root, _ = _built_store(tmp_path / "b", monkeypatch, n_days=5, hrrr_missing=2, nbm_missing=1)       # 3 of 200 = 1.5%
    rows, acc = R.build_rows("pw", root, _cfg())
    assert "pairs missing" in R8.completeness_gap(acc) and R.score(rows, fit, acc, boot_n=10)["outcome"] == "INCOMPLETE"


def test_obs_missing_above_five_percent_is_incomplete(tmp_path, monkeypatch):
    root, _ = _built_store(tmp_path / "a", monkeypatch, window="cal9", n_days=10, obs_missing_share=0.05)   # 4 of 80 = 5.0%
    rows, acc = R.build_rows("cal9", root, _cfg())
    assert acc["obsMissing"] / acc["plannedRows"] == pytest.approx(0.05) and R8.completeness_gap(acc) is None
    root, _ = _built_store(tmp_path / "b", monkeypatch, window="cal9", n_days=10, obs_missing_share=0.0625)
    rows, acc = R.build_rows("cal9", root, _cfg())
    with pytest.raises(R.Refused):
        R.fit_from_rows(rows, acc)                                                     # the fit refuses on the CAL9 gap


def test_failed_pairs_leave_the_month_resumable_and_fit_waits_for_every_month(home, tmp_path, monkeypatch, capsys):
    out = str(home)
    args, _ = _select_args(home, tmp_path, monkeypatch)
    assert R.main(args) == 0
    failed = {"n": 2}
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: {"window": "cal9", "pairsFetched": 10, "pairsFailed": failed["n"], "errors": []})
    oct_ = ["fetch", "--window", "cal9", "--month", "2024-10", "--out", out, "--min-free-gb", "0"]
    assert R.main(oct_) == 3
    assert "2 pairs failed" in capsys.readouterr().err
    assert R._open_ledger().entries()[-1]["status"] == PRL.ABORTED
    assert R.main(["fit", "--out", out]) == 3                                      # months not completed: no fit begins
    assert "not completed" in capsys.readouterr().err
    assert not any(e["step"] == "fit" for e in R._open_ledger().entries())
    failed["n"] = 0
    assert R.main(oct_) == 0
    failed["n"] = 1
    nov = ["fetch", "--window", "cal9", "--month", "2024-11", "--out", out, "--min-free-gb", "0"]
    for _ in range(R.FETCH_RETRIES):
        assert R.main(nov) == 3
    assert not (home / "cal9" / "fetch-failures-2024-11.json").exists()
    assert R.main(nov) == 0                                                        # after the retries it completes, failures recorded
    rec = json.loads((home / "cal9" / "fetch-failures-2024-11.json").read_text())
    assert rec["pairsFailed"] == 1 and rec["afterRetries"] == R.FETCH_RETRIES


def test_cal9_projection_guard_uses_measured_bytes(home, tmp_path, monkeypatch, capsys):
    out = str(home)
    args, _ = _select_args(home, tmp_path, monkeypatch)
    assert R.main(args) == 0
    led = R._open_ledger()
    p = R.cal9_projection(led, out)
    assert p["basis"] == "plan estimate" and p["projectedWindowBytes"] == R.plan("cal9")["estimatedBytes"]
    root = home / "cal9" / "store"
    for t, l in R.night_pairs("cal9")[:50]:
        f = root / R.hrrr_key(t, l)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"{}")
    budget = WSW.Budget(os.path.join(str(led.dir), f"{R.PROTOCOL_ID}.budget-cal9.json"))
    budget.add(50 * 14_000_000)                                                    # 14 MB per pair -> ~98.6 GB for the window
    budget.save()
    p = R.cal9_projection(led, out)
    assert p["basis"] == "measured" and p["projectedWindowBytes"] == 14_000_000 * 7040 > R.PROJECTED_STOP_BYTES
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
    assert R.main(["fetch", "--window", "cal9", "--month", "2024-10", "--out", out, "--min-free-gb", "0"]) == 3
    assert "projected at" in capsys.readouterr().err


# ------------------------------------------------------------------------------------------------------- review fixes (#288)
class _Led:
    def __init__(self, entries):
        self._e = entries

    def entries(self):
        return list(self._e)


def test_pw_steps_need_confirmed_select_and_fit_results():
    done = [{"step": "select", "key": "select:pw", "status": PRL.COMPLETED}, {"step": "fit", "key": "fit:cal9", "status": PRL.COMPLETED}]
    with pytest.raises(R.Refused) as e:
        R.guard_results_confirmed(_Led(done))
    assert "confirm-result --step select --window pw" in str(e.value)
    conf_sel = done + [{"step": "select", "key": "select:pw", "status": PRL.RESULT_CONFIRMED}]
    with pytest.raises(R.Refused) as e:
        R.guard_results_confirmed(_Led(conf_sel))
    assert "confirm-result --step fit --window cal9" in str(e.value)
    R.guard_results_confirmed(_Led(conf_sel + [{"step": "fit", "key": "fit:cal9", "status": PRL.RESULT_CONFIRMED}]))


def test_select_result_is_confirmed_in_the_ledger_and_rows_refuses_without_confirmed_fit(home, tmp_path, monkeypatch, capsys):
    args, _ = _select_args(home, tmp_path, monkeypatch)
    assert R.main(args) == 0
    led = R._open_ledger()
    R.guard_confirmed(led, "select", "select:pw", "pw")                             # the real RESULT_CONFIRMED entry
    monkeypatch.setattr(R, "guard_fit_sha", lambda led, out, given: ({"H-S": {"status": "FITTED"}}, "f" * 64))
    capsys.readouterr()
    for cmd in (["fetch", "--window", "pw", "--month", "smoke"], ["rows", "--window", "pw"], ["score", "--window", "pw"]):
        assert R.main(cmd + ["--out", str(home), "--fit-sha", "f" * 64, "--min-free-gb", "0"]) == 3
        assert "confirm-result --step fit --window cal9" in capsys.readouterr().err
    assert not any(e["step"] in ("rows", "score") or (e["key"] or "").startswith("fetch:pw") for e in R._open_ledger().entries())


def _bypass_pw_guards(monkeypatch):
    for name in ("guard_select", "guard_results_confirmed", "guard_smoke"):
        monkeypatch.setattr(R, name, lambda *a, **k: {})
    monkeypatch.setattr(R, "guard_pw_stations", lambda led, out: ({}, _cfg()))
    monkeypatch.setattr(R, "guard_fit_sha", lambda led, out, given: ({"H-S": {"status": "FITTED"}}, "f" * 64))


def test_rows_refuses_until_every_pw_fetch_completed_and_none_is_open(home, monkeypatch, capsys):
    _bypass_pw_guards(monkeypatch)
    rows = ["rows", "--window", "pw", "--out", str(home), "--fit-sha", "f" * 64]
    assert R.main(rows) == 3
    assert "fetch:pw:smoke has not COMPLETED" in capsys.readouterr().err
    led = R._open_ledger()
    for m in R.FETCH_MONTHS["pw"][:-1]:
        led.begin("fetch", f"fetch:pw:{m}", {})
        led.complete("fetch", f"fetch:pw:{m}")
    assert R.main(rows) == 3
    assert "fetch:pw:2026-02 has not COMPLETED" in capsys.readouterr().err
    led.begin("fetch", "fetch:pw:2026-02", {})                                     # STARTED, never ended
    assert R.main(rows) == 3
    assert "fetch:pw:2026-02 has an open attempt" in capsys.readouterr().err
    assert not any(e["step"] == "rows" for e in R._open_ledger().entries())       # refused before bind_inputs / begin
    led.abort_before_result("fetch", "fetch:pw:2026-02", "test")
    led.begin("fetch", "fetch:pw:2026-02", {})
    led.complete("fetch", "fetch:pw:2026-02")
    R.guard_pw_fetched(R._open_ledger())                                           # all completed, none open: passes


def _smoke_res(failed, stored):
    return {"window": "pw", "pairsFetched": 40, "pairsFailed": failed, "storedPairs": stored, "errors": [], "metarDaysFetched": 1,
            "hrrrBytes": 390, "nbmBytes": 156, "metarBytes": 3, "budget": {"bytes": 3 + 20 * stored}}


def test_smoke_with_one_permanently_failing_pair_completes_after_the_retries_and_pw_proceeds(home, monkeypatch, capsys):
    real_guard_smoke = R.guard_smoke
    _bypass_pw_guards(monkeypatch)
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: _smoke_res(1, 39))
    smoke = ["fetch", "--window", "pw", "--month", "smoke", "--out", str(home), "--fit-sha", "f" * 64, "--min-free-gb", "0"]
    for i in range(R.FETCH_RETRIES):
        assert R.main(smoke) == 3
        assert f"retry {i + 1} of {R.FETCH_RETRIES}" in capsys.readouterr().err
        assert not (home / "pw" / R.SMOKE_FILE).exists()
    assert R.main(smoke) == 0                                                         # completes, failures recorded
    led = R._open_ledger()
    last = led.entries()[-1]
    assert last["key"] == "fetch:pw:smoke" and last["status"] == PRL.COMPLETED and set(last["outputs"]) == {"smoke", "failures"}
    assert json.loads((home / "pw" / "fetch-failures-smoke.json").read_text())["pairsFailed"] == 1
    doc = json.loads((home / "pw" / R.SMOKE_FILE).read_text())
    assert doc["storedPairs"] == 39 and doc["projectedWindowBytes"] == 20 * 5800 + 3 * 145   # from the 39 stored pairs only
    sm = real_guard_smoke(led, str(home))                                             # the floor and the 95 GB stop both hold
    assert sm["pairsFailed"] == 1
    monkeypatch.setattr(R, "guard_smoke", real_guard_smoke)
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: {"window": "pw", "pairsFetched": 1, "pairsFailed": 0, "storedPairs": 1,
                                                        "errors": []})
    assert R.main(["fetch", "--window", "pw", "--month", "2025-10", "--out", str(home), "--fit-sha", "f" * 64,
                   "--min-free-gb", "0"]) == 0                                       # PW4 months proceed


def test_smoke_below_the_floor_refuses_after_the_retries(home, monkeypatch, capsys):
    _bypass_pw_guards(monkeypatch)
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: _smoke_res(11, 29))
    smoke = ["fetch", "--window", "pw", "--month", "smoke", "--out", str(home), "--fit-sha", "f" * 64, "--min-free-gb", "0"]
    for _ in range(R.FETCH_RETRIES):
        assert R.main(smoke) == 3
    capsys.readouterr()
    assert R.main(smoke) == 3
    assert "only 29 of 40 smoke pairs stored (< 30)" in capsys.readouterr().err
    last = R._open_ledger().entries()[-1]
    assert last["key"] == "fetch:pw:smoke" and last["status"] == PRL.ABORTED
    assert not (home / "pw" / R.SMOKE_FILE).exists() and not (home / "pw" / "fetch-failures-smoke.json").exists()
    with pytest.raises(R.Refused):
        R.smoke_document([None] * 40, _smoke_res(11, 29), "x" * 64)
    assert R.smoke_document([None] * 40, _smoke_res(10, 30), "x" * 64)["storedPairs"] == 30


def test_score_needs_a_confirmed_rows_result(home, monkeypatch, capsys):
    _bypass_pw_guards(monkeypatch)
    assert R.main(["score", "--window", "pw", "--out", str(home), "--fit-sha", "f" * 64]) == 3
    assert "confirm-result --step rows --window pw" in capsys.readouterr().err
    assert not any(e["step"] == "score" for e in R._open_ledger().entries())


def test_malformed_idx_is_a_failed_pair_and_local_write_errors_stop(tmp_path, monkeypatch):
    np, grib, _, store, _ = _runtime()
    st = store.LocalStore(str(tmp_path / "store"))
    init = dt.datetime(2024, 11, 1, 1, tzinfo=UTC)
    _fake_grib(monkeypatch, grib, np)
    monkeypatch.setattr(grib, "read_idx", lambda url: (_ for _ in ()).throw(ValueError("invalid literal for int()")))
    assert R.ingest_hrrr_pair(st, STN, init, 6).startswith(".idx failed (ValueError")
    monkeypatch.setattr(grib, "read_idx", lambda url: [("UGRD", "10 m above ground")])           # entries without fields
    assert R.ingest_hrrr_pair(st, STN, init, 6).startswith(".idx failed (AttributeError")
    _fake_grib(monkeypatch, grib, np)
    monkeypatch.setattr(grib, "fetch", lambda url, rng=None, **kw: (_ for _ in ()).throw(grib.FetchError(f"{url}: timed out")))
    assert "timed out" in R.ingest_hrrr_pair(st, STN, init, 6)                         # network: a failed pair
    assert not st.exists(R.hrrr_key(init, 6))
    _fake_grib(monkeypatch, grib, np)
    R._NEAREST.clear()
    real_put, wrote = st.put_json, []

    def put_json(key, obj, *a, **k):
        if key.startswith("grids/hrrr/nearest-"):
            raise OSError(28, "No space left on device")
        wrote.append(key)
        return real_put(key, obj, *a, **k)
    monkeypatch.setattr(st, "put_json", put_json)
    with pytest.raises(OSError, match="No space left"):
        R.ingest_hrrr_pair(st, STN, init, 6)                                           # the nearest-point cache write: stops
    assert wrote == [] and not st.exists(R.hrrr_key(init, 6))                          # not recorded as a missing pair either


def test_any_decode_error_is_a_failed_pair(tmp_path, monkeypatch):
    np, grib, _, store, _ = _runtime()
    st = store.LocalStore(str(tmp_path / "store"))
    init = dt.datetime(2024, 11, 1, 1, tzinfo=UTC)
    for exc in (ValueError("bad packing"), KeyError("Nx"), RuntimeError("gribapi: wrong message")):
        _fake_grib(monkeypatch, grib, np)
        monkeypatch.setattr(grib, "decode", lambda blob, exc=exc: (_ for _ in ()).throw(exc))
        err = R.ingest_hrrr_pair(st, STN, init, 6)
        assert err.startswith("decode failed (") and type(exc).__name__ in err and not st.exists(R.hrrr_key(init, 6))
    _fake_grib(monkeypatch, grib, np, grid_of={n: "nocolons" for n in ("UGRD:10 m above ground", "VGRD:10 m above ground",
                                                                         "UGRD:80 m above ground", "VGRD:80 m above ground",
                                                                         "TMP:2 m above ground", "TMP:surface")})
    assert "decode failed (IndexError" in R.ingest_hrrr_pair(st, STN, init, 6)       # grid-key parsing
    _fake_grib(monkeypatch, grib, np)
    monkeypatch.setattr(grib, "decode", lambda blob: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        R.ingest_hrrr_pair(st, STN, init, 6)                                          # never swallowed


def test_cal9_check_and_fit_refuse_a_gap_before_beginning(home, tmp_path, monkeypatch, capsys):
    real_build = R.build_rows
    monkeypatch.setattr(R, "build_rows", lambda w, root, cfg=None: real_build(w, root, _cfg()))
    _built_store(tmp_path, monkeypatch, window="cal9", n_days=10, root=home / "cal9" / "store")
    assert R.main(["cal9-check", "--out", str(home)]) == 0
    assert "OK: CAL9 has no gap" in capsys.readouterr().out
    gap_store = home / "cal9" / "store"
    import shutil
    shutil.rmtree(gap_store)
    _built_store(tmp_path, monkeypatch, window="cal9", n_days=10, obs_missing_share=0.0625, root=gap_store)
    assert R.main(["cal9-check", "--out", str(home)]) == 3
    out = capsys.readouterr().out
    assert "CAL9 GAP" in out and "run cal9-check before fit; after a gap, R9 cannot complete" in out
    args, _ = _select_args(home, tmp_path, monkeypatch)
    assert R.main(args) == 0
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: {"window": "cal9", "pairsFetched": 1, "pairsFailed": 0, "errors": []})
    for m in R.FETCH_MONTHS["cal9"]:
        assert R.main(["fetch", "--window", "cal9", "--month", m, "--out", str(home), "--min-free-gb", "0"]) == 0
    capsys.readouterr()
    assert R.main(["fit", "--out", str(home)]) == 3
    assert "run cal9-check before fit; after a gap, R9 cannot complete" in capsys.readouterr().err
    assert not any(e["step"] == "fit" for e in R._open_ledger().entries())        # fit:cal9 never began or bound inputs
