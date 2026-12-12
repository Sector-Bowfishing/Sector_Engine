"""Protocol WSW-2026-12-12-R8 runner (night >= 15 mph with a stability signal): SYNTHETIC fixtures, offline.
No test reaches GitHub or the network: #51 is a fake issue and every listing, inventory, row and observation below is invented."""
import datetime as dt
import json
import math
import os
import random
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import protocol_run_ledger as PRL  # noqa: E402
import wind_strong_night_r8 as R  # noqa: E402
import wind_strong_wind as WSW  # noqa: E402

UTC = dt.timezone.utc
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
        pages = [self.comments[i:i + 3] for i in range(0, len(self.comments), 3)] or [[]]
        return "".join(json.dumps(p) for p in pages)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.delenv(PRL.ENV_ROOT, raising=False)
    monkeypatch.setattr(PRL, "_gh_api", lambda path: (_ for _ in ()).throw(AssertionError(f"real gh reached: {path}")))
    monkeypatch.setattr(R, "_sleep", lambda s: None)
    monkeypatch.setattr(R, "_utcnow", lambda: dt.datetime(2026, 12, 13, 10, 5, tzinfo=UTC))
    monkeypatch.setattr(R, "fetch_metadata", lambda budget, opener=None: (_ for _ in ()).throw(AssertionError("network reached")))


@pytest.fixture
def home(tmp_path, monkeypatch):
    root = tmp_path / "Sector Research" / "wind-brain"
    out = root / R.OUT_NAME
    out.mkdir(parents=True)
    issue = Issue()
    monkeypatch.setattr(R, "_open_ledger", lambda forbid_under=(): PRL.Ledger(root, R.PROTOCOL_ID, R.REGISTERED_SHA256, forbid_under,
                                                                          result_steps=R.RESULT_STEPS, gh=issue))
    monkeypatch.setattr(R, "publish", lambda led, key, kind, text: issue.post(text) or "posted")
    assert R.main(["anchor"]) == 0
    CURRENT["issue"] = issue
    return out


# --------------------------------------------------------------------------------------------------------------- fixtures
def _feature(sid, lat, lon, ab="2010-01-01", online=True, end=None, attrs=None):
    a = {"METAR_RESET_MINUTE": "55", "GHCNH_ID": f"USW{sid:0>8}"} if attrs is None else attrs
    return {"type": "Feature", "id": sid, "properties": {"sid": sid, "sname": f"SYNTHETIC {sid}", "archive_begin": ab,
                                                         "archive_end": end, "online": online, "attributes": a},
            "geometry": {"type": "Point", "coordinates": [lon, lat]}}


R6_SYNTH = [("HDL", 28.0, -84.0, "AL"), ("IIY", 28.6, -84.0, "GA"), ("HSA", 27.7, -84.0, "MS"), ("M08", 28.3, -84.0, "TN"),
            ("CWV", 28.6, -83.6, "GA"), ("4A7", 28.6, -83.2, "GA"), ("SEM", 28.0, -83.6, "AL"), ("SXS", 28.0, -83.2, "AL")]
R7_SYNTH = [("RNC", 28.3, -83.6, "TN"), ("BHC", 28.6, -82.8, "GA"), ("0A9", 28.3, -83.2, "TN"), ("PVE", 28.3, -82.8, "TN"),
            ("48A", 28.6, -82.4, "GA"), ("DBN", 28.6, -82.0, "GA"), ("AUB", 28.0, -82.8, "AL"), ("NJW", 27.7, -83.6, "MS")]


def _networks():
    """SYNTHETIC listings: 6 candidates per state offshore (about 28 N); R6's and R7's ids at their file coordinates; NEAR7, a
    candidate 10 km from R7's RNC; four candidates that fail the presence rule; the iem-wind ids for R6's `exclusions`."""
    nets = {"AL_ASOS": [_feature(f"A0{i}", 28.0, -88.0 + 0.4 * i) for i in range(1, 7)] + [_feature("HSV", 34.6404, -86.7861)],
            "TN_ASOS": [_feature(f"T0{i}", 28.3, -88.0 + 0.4 * i) for i in range(1, 7)] + [_feature("BNA", 36.1245, -86.6782),
                                                                                            _feature("MEM", 35.0564, -89.9864)],
            "MS_ASOS": [_feature(f"M0{i}", 27.7, -88.0 + 0.4 * i) for i in range(1, 7)],
            "GA_ASOS": [_feature(f"G0{i}", 28.6, -88.0 + 0.4 * i) for i in range(1, 7)],
            "OK_ASOS": [_feature("TUL", 36.1984, -95.8881)], "MO_ASOS": [_feature("STL", 38.7487, -90.3700)],
            "AR_ASOS": [_feature("FSM", 35.3366, -94.3674)]}
    for sid, lat, lon, st in R6_SYNTH + R7_SYNTH:
        nets[f"{st}_ASOS"].append(_feature(sid, lat, lon))
    nets["TN_ASOS"].append(_feature("NEAR7", 28.3, -83.6 + 10.0 / (111.32 * math.cos(math.radians(28.3)))))
    nets["AL_ASOS"] += [_feature("OFF", 27.4, -87.0, online=False), _feature("END", 27.4, -86.6, end="2025-04-07"),
                        _feature("NOGH", 27.4, -86.2, attrs={"METAR_RESET_MINUTE": "55"}), _feature("LOW", 27.4, -85.8)]
    return nets


def _raw(nets):
    return {net: json.dumps({"type": "FeatureCollection", "features": feats}).encode() for net, feats in nets.items()}


def _inventory(nets, low=("LOW",), extra_us=0):
    lines = ["GHCNh_ID    YEAR    JAN   FEB   MAR   APR   MAY   JUN   JUL   AUG   SEP   OCT   NOV   DEC"]
    for feats in nets.values():
        for f in feats:
            g = (f["properties"]["attributes"] or {}).get("GHCNH_ID")
            if not g:
                continue
            c = 300 if f["id"] in low else 900
            lines.append(f"{g} 2025 " + " ".join([str(c)] * 12))
            lines.append(f"{g} 2026 " + " ".join([str(c), str(c)] + ["0"] * 10))
    for i in range(extra_us):
        lines.append(f"USX{i:08d} 2026 900 0 0 0 0 0 0 0 0 0 0 0")
    return "\n".join(lines) + "\n"


def _pinned_files(tmp_path, monkeypatch):
    files = {}
    for name, synth, attr in (("r6", R6_SYNTH, "R6_PW_STATIONS_SHA256"), ("r7", R7_SYNTH, "R7_PW2_STATIONS_SHA256")):
        p = tmp_path / f"{name}-stations.json"
        p.write_text(json.dumps({"stations": [{"id": s, "lat": la, "lon": lo, "network": f"{st}_ASOS"} for s, la, lo, st in synth]}))
        monkeypatch.setattr(R, attr, R.sha256_file(str(p)))
        files[name] = p
    csv = tmp_path / "w-now-3-stations.csv"
    csv.write_text("station,lat,lon,nLakes\n2A0,35.4817,-84.9322,1\n")
    monkeypatch.setattr(WSW, "W_NOW_3_STATIONS_SHA256", R.sha256_file(str(csv)))
    return files["r6"], files["r7"], csv


def _rows(n_days=60, stations=("S1", "S2"), seed=1, year=2025, month=10, stable_penalty=4.0):
    """SYNTHETIC night rows: on a mixed night (shear small) obs = S10 + 2.5, on a decoupled night (80 m wind well above 10 m) obs =
    S10 - stable_penalty, plus noise. The deterministic S10 therefore false-alarms on decoupled nights; the shear separates them."""
    rng = random.Random(seed)
    out = []
    start = dt.datetime(year, month, 1, tzinfo=UTC)
    for d in range(n_days):
        for st in stations:
            for h in R.NIGHT_HOURS:
                v = start + dt.timedelta(days=d, hours=h)
                for lead in R.LEADS:
                    s10 = rng.uniform(0.0, 10.0)
                    inv = rng.uniform(-3.0, 3.0)
                    s80 = s10 * (1.2 + (1.5 if inv > 0 else 0.1)) + rng.uniform(0, 0.5)
                    obs = max(0.0, s10 + (2.5 if inv <= 0 else -stable_penalty) + rng.gauss(0, 0.5))
                    out.append({"station": st, "lead": lead, "init": f"{v - dt.timedelta(hours=lead):%Y-%m-%dT%H:%M:%SZ}",
                                "valid": f"{v:%Y-%m-%dT%H:%M:%SZ}", "obsSpeed": round(obs, 2), "s10": s10, "s80": s80})
    return out


def _acc(rows, **kw):
    stations = sorted({r["station"] for r in rows})
    per = len(rows) // max(len(stations), 1)
    a = {"plannedPairs": per, "plannedRows": len(rows), "plannedRowsPerStation": per, "missingPairs": 0, "rowsBuilt": len(rows),
         "obsMissing": sum(r["obsSpeed"] is None for r in rows), "missingObsDays": [],
         "obsMissingByStation": {s: sum(r["obsSpeed"] is None for r in rows if r["station"] == s) for s in stations}}
    a.update(kw)
    return a


def _cal_rows():
    rows = _rows(n_days=70, stations=("S1", "S2"), seed=7, year=2026, month=6)
    for r in rows:
        r["obsEvent"] = r["obsSpeed"] >= R.T15
    return rows


# ------------------------------------------------------------------------------------------------------------------ protocol
def test_protocol_is_pinned_and_matches_runner_constants():
    proto, sha = R.load_protocol()
    side = open(R.PROTOCOL + ".sha256").read().split()
    assert sha == R.REGISTERED_SHA256 == side[0] and side[1] == os.path.basename(R.PROTOCOL)
    assert proto["protocolId"] == R.PROTOCOL_ID and proto["status"] == "PRE-REGISTERED"
    rb = proto["runBinding"]
    assert set(rb["resultSteps"]) == R.RESULT_STEPS and rb["keys"] == R.ledger_keys() and "h2" not in json.dumps(rb["keys"])
    assert f"sha256('{R.PW3_SALT}' + id)" in proto["pw3Stations"]["selection"]
    assert "exactly 2000 resamples, seed 20261212" in proto["scoring"]["uncertainty"] and (R.BOOT_N, R.BOOT_SEED) == (2000, 20261212)
    assert "0.5th percentile" in proto["scoring"]["multipleComparisons"] and R.LOWER_PCT == 0.5
    c = proto["methods"]["C-S"]
    assert "lambda = 1.0" in c["fit"]["estimator"] and R.RIDGE_LAMBDA == 1.0
    assert (c["fit"]["minimumRows"], c["fit"]["minimumEventRows"]) == (R.MIN_FIT_ROWS, R.MIN_FIT_EVENTS)
    assert "0.01, 0.02, ..., 0.99" in c["threshold"]["grid"] and R.P_GRID[0] == 0.01 and R.P_GRID[-1] == 0.99 and len(R.P_GRID) == 99
    assert "fewer than 8 observed events" in proto["decision"]["precedence"] and R.MIN_EVENTS_PER_LEAD == 8
    assert "more than 1% of planned (init, lead) pairs" in proto["accounting"]["incomplete"] and R.MAX_MISSING_PAIRS == 0.01
    assert proto["budget"]["downloadBytesPerWindow"] == WSW.BUDGET_BYTES and proto["budget"]["selectBytes"] == R.SELECT_BUDGET_BYTES
    rel = {x["protocolId"]: x["sha256"] for x in proto["relatedProtocols"]}
    assert rel["WSW-2026-11-25-R6"] == WSW.REGISTERED_SHA256
    assert R.R7_PW2_STATIONS_SHA256 in json.dumps(proto) and R.R6_PW_STATIONS_SHA256 in json.dumps(proto)
    assert all(f"{y}-{m:02d}" in json.dumps(proto["pw3Stations"]["presenceRule"]) for y, m in R.PRESENCE_MONTHS)
    with pytest.raises(R.Refused):
        R.load_protocol(WSW.PROTOCOL)


def test_r6_and_r7_are_untouched():
    proto, _ = WSW.load_protocol()
    assert proto["protocolId"] == "WSW-2026-11-25-R6" and WSW.PW_SALT == "WSW-2026-11-25-R6|"
    import wind_gust_direction_flag as R7
    p7, s7 = R7.load_protocol()
    rel = {x["protocolId"]: x["sha256"] for x in R.load_protocol()[0]["relatedProtocols"]}
    assert p7["protocolId"] == "WSW-2026-12-11-R7" and rel["WSW-2026-12-11-R7"] == s7


def test_changed_protocol_is_refused(tmp_path):
    p = tmp_path / "x.protocol.json"
    p.write_bytes(open(R.PROTOCOL, "rb").read() + b" ")
    with pytest.raises(R.Refused):
        R.load_protocol(str(p))


def test_pairs_are_hourly_night_and_never_reach_h2():
    pw, cal = R.night_pairs("pw"), R.night_pairs("cal_h1")
    assert len(pw) == 5800 and len(cal) == 6137
    for pairs in (pw, cal):
        assert {R.valid_of(p).hour for p in pairs} == set(R.NIGHT_HOURS) and {l for _, l in pairs} == set(R.LEADS)
        assert {t.hour for t, _ in pairs} == set(range(24))                       # hourly inits, not synoptic only
    assert pw[0][0] == dt.datetime(2025, 10, 6, 7, tzinfo=UTC) and pw[-1][0] == dt.datetime(2026, 2, 28, 7, tzinfo=UTC)
    assert all(sum(1 for _, l in pw if l == lead) == 145 * 8 for lead in R.LEADS)
    assert max(R.valid_of(p) for p in cal) < R.H2_START and min(t for t, _ in cal) == R.CAL_INITS[0]
    assert max(t for t, _ in pw + cal) < R.H2_START and max(t for t, _ in pw) < dt.datetime(2026, 5, 5, tzinfo=UTC)   # v4.3 only
    smoke = R.month_pairs("pw", "smoke")
    assert len(smoke) == 40 and {R.valid_of(p).date() for p in smoke} == {R.SMOKE_DATE}
    for w in R.WINDOWS:
        months = [m for m in R.FETCH_MONTHS[w] if m != "smoke"]
        assert sorted(p for m in months for p in R.month_pairs(w, m)) == R.night_pairs(w)
    assert R.obs_days("pw")[0] == dt.date(2025, 10, 7) and R.obs_days("pw")[-1] == dt.date(2026, 2, 28) and len(R.obs_days("pw")) == 145
    assert R.obs_days("cal_h1")[-1] == dt.date(2026, 10, 6)
    with pytest.raises(R.Refused):
        R.night_pairs("h2")
    with pytest.raises(R.Refused):
        R.key_for("fetch", "h2", "2026-10")
    with pytest.raises(R.Refused):
        R.month_pairs("cal_h1", "smoke")


def test_import_stays_offline():
    code = ("import sys; sys.path.insert(0, %r); import wind_strong_night_r8; "
            "assert not {'numpy', 'eccodes', 'sector_wind'} & set(sys.modules)") % os.path.dirname(HERE)
    subprocess.run([sys.executable, "-c", code], check=True)


def test_plan_estimates_stay_under_the_budget():
    for w in R.WINDOWS:
        p = R.plan(w)
        assert p["estimatedBytes"] < R.SMOKE_STOP_BYTES < p["budgetBytes"] and p["nbmMessages"] == 3 * p["initLeadPairs"]
    assert [f[:2] for f in R.NBM_FIELDS] == [("WIND", "10 m above ground"), ("WDIR", "10 m above ground"), ("WIND", "80 m above ground")]
    assert "TMP" not in json.dumps(R.load_protocol()[0]["fieldAvailability"]["nbmCoreFields"])   # TMP:surface is NBM's SST


# --------------------------------------------------------------------------------------------------------------- presence
def test_presence_rule_conditions():
    nets = _networks()
    inv = R.parse_ghcnh_inventory(_inventory(nets))
    pres = {n: R.parse_presence(b, n) for n, b in _raw(nets).items()}
    al = pres["AL_ASOS"]
    assert R.presence_ok(al["A01"], inv) == (True, "pass")
    assert R.presence_ok(al["OFF"], inv)[1] == "IEM online false"
    assert "archive_end" in R.presence_ok(al["END"], inv)[1]
    assert R.presence_ok(al["NOGH"], inv)[1] == "no GHCNH_ID"
    assert "count 300 < 744" in R.presence_ok(al["LOW"], inv)[1]                  # 2025-10: 31 days x 24
    assert R.presence_ok(None, inv)[0] is False
    no_metar = dict(al["A01"], metarResetMinute=None)
    assert R.presence_ok(no_metar, inv)[1] == "no METAR_RESET_MINUTE"
    feb_short = dict(inv)
    feb_short[(al["A01"]["ghcnhId"], 2026)] = [900, 600] + [0] * 10              # 600 < 28 x 24 = 672
    assert "2026-02" in R.presence_ok(al["A01"], feb_short)[1]


def test_inventory_parsing_and_lag_check():
    text = "GHCNh_ID    YEAR    JAN   FEB   MAR   APR   MAY   JUN   JUL   AUG   SEP   OCT   NOV   DEC\n" \
           "USW00000001 2026   900   800     0     0     0     0     0     0     0     0     0     0\n" \
           "USW00000002 2026   900     0     0     0     0     0     0     0     0     0     0     0\n" \
           "USW00000003 2019   900   900   900   900   900   900   900   900   900   900   900   900\n"
    inv = R.parse_ghcnh_inventory(text)
    assert set(inv) == {("USW00000001", 2026), ("USW00000002", 2026)}
    assert R.inventory_lag_ok(inv) == (False, 0.5)
    with pytest.raises(R.Refused):
        R.parse_ghcnh_inventory("station year\n")
    with pytest.raises(R.Refused):
        R.parse_presence(json.dumps({"features": [{"id": "X", "properties": {"sid": "X"}}]}).encode(), "AL_ASOS")


def test_pw3_selection_excludes_r6_r7_buffer_and_presence_failures(tmp_path, monkeypatch):
    nets = _networks()
    r6, r7, csv = _pinned_files(tmp_path, monkeypatch)
    raw = _raw(nets)
    listings = {n: WSW.parse_network_listing(b, n) for n, b in raw.items()}
    presence = {n: R.parse_presence(raw[n], n) for n in WSW.PW_NETWORKS}
    inv = R.parse_ghcnh_inventory(_inventory(nets))
    extra = R.read_pinned_stations(str(r6), R.R6_PW_STATIONS_SHA256, R.R6_PW_IDS, "R6 PW") + \
        R.read_pinned_stations(str(r7), R.R7_PW2_STATIONS_SHA256, R.R7_PW2_IDS, "R7 PW2")
    sel = R.select_pw3(listings, presence, inv, WSW.read_w_now_3(str(csv)), extra)
    ids = [s["id"] for s in sel["stations"]]
    assert len(ids) == 8 and not set(ids) & set(R.R6_PW_IDS + R.R7_PW2_IDS + ("NEAR7", "OFF", "END", "NOGH", "LOW"))
    assert {f["id"] for f in sel["presenceFailed"]} >= {"OFF", "END", "NOGH", "LOW"}
    dropped = {d["id"]: d["why"] for d in sel["dropped"]}
    assert "RNC" in dropped["NEAR7"] and "R7 PW2" in dropped["NEAR7"]
    assert all(s["rankKey"] == R.sha256_bytes((R.PW3_SALT + s["id"]).encode()) for s in sel["stations"])
    assert all(v <= 3 for v in sel["perState"].values()) and WSW.PW_SALT == "WSW-2026-11-25-R6|"
    eligible = [f"{n}0{k}" for n in "ATMG" for k in range(1, 7)]
    assert sel["eligibleRanking"] == sorted(eligible, key=lambda i: R.sha256_bytes((R.PW3_SALT + i).encode()))
    (tmp_path / "r7-stations.json").write_text((tmp_path / "r7-stations.json").read_text() + " ")
    with pytest.raises(R.Refused):
        R.read_pinned_stations(str(r7), R.R7_PW2_STATIONS_SHA256, R.R7_PW2_IDS, "R7 PW2")


def test_select_is_a_one_shot_result_step_and_stores_its_metadata(home, tmp_path, monkeypatch, capsys):
    out = str(home)
    assert R.main(["fit", "--out", out]) == 3
    assert "no counted PW3 station selection" in capsys.readouterr().err
    nets = _networks()
    r6, r7, csv = _pinned_files(tmp_path, monkeypatch)
    raw = _raw(nets)
    raw["ghcnh-inventory.txt"] = _inventory(nets).encode()
    monkeypatch.setattr(R, "fetch_metadata", lambda budget, opener=None: dict(raw))
    args = ["select", "--window", "pw", "--out", out, "--r6-pw-stations", str(r6), "--r7-pw2-stations", str(r7), "--w-now-3-stations", str(csv)]
    assert R.main(args) == 0
    led = R._open_ledger()
    path = home / "pw" / R.STATIONS_FILE
    assert led.require("select", "select:pw")["outputs"]["stations"] == R.sha256_file(str(path))
    doc = json.loads(path.read_text())
    assert doc["schema"] == R.STATIONS_SCHEMA and len(doc["stations"]) == 8 and doc["labels"] == R.LABELS
    assert doc["metadata"]["ghcnh-inventory.txt"]["sha256"] == R.sha256_bytes(raw["ghcnh-inventory.txt"])
    assert (home / "pw" / "metadata" / "GA_ASOS.geojson").read_bytes() == raw["GA_ASOS"]
    assert set(doc["config"]["lakes"]) == {f"pw-{s['id']}" for s in doc["stations"]}
    assert R.main(args) == 3                                                       # one shot
    assert R.main(["fetch", "--window", "pw", "--month", "smoke", "--out", out, "--min-free-gb", "0"]) == 3
    assert "no counted fit" in capsys.readouterr().err


def test_select_refuses_a_lagging_inventory(home, tmp_path, monkeypatch, capsys):
    nets = _networks()
    r6, r7, csv = _pinned_files(tmp_path, monkeypatch)
    raw = _raw(nets)
    raw["ghcnh-inventory.txt"] = _inventory(nets, extra_us=200).encode()           # 200 US stations with no 2026-02 count
    monkeypatch.setattr(R, "fetch_metadata", lambda budget, opener=None: dict(raw))
    args = ["select", "--window", "pw", "--out", str(home), "--r6-pw-stations", str(r6), "--r7-pw2-stations", str(r7),
            "--w-now-3-stations", str(csv)]
    assert R.main(args) == 3
    assert "covers 2026-02 for only" in capsys.readouterr().err
    assert not (home / "pw" / R.STATIONS_FILE).exists()


def test_fetch_guards(home, monkeypatch, capsys):
    monkeypatch.setattr(R, "_utcnow", lambda: dt.datetime(2026, 12, 13, 10, 41, tzinfo=UTC))
    assert R.main(["fetch", "--window", "cal_h1", "--month", "2026-05", "--out", str(home), "--min-free-gb", "0"]) == 3
    assert "busy minutes" in capsys.readouterr().err


def test_out_folder_must_be_r8s_own(tmp_path):
    with pytest.raises(R.Refused):
        R.guard_r8_out(str(tmp_path / "wsw-2026-12-11-r7"))
    assert R.guard_r8_out(str(tmp_path / R.OUT_NAME)).endswith(R.OUT_NAME)


# ------------------------------------------------------------------------------------------------------------- classifier
def test_features_and_missing_inputs():
    f = R.features({"s10": 3.0, "s80": 9.0})
    assert f == {"x1": 3.0, "x2": pytest.approx(math.log(9.5 / 3.5))} and R.FEATURES["C-S"] == ("x1", "x2")
    for k in ("s10", "s80"):
        assert R.features({"s10": 3.0, "s80": 9.0, k: None}) is None
    assert R.features({"s10": 3.0, "s80": float("nan")}) is None


def test_logistic_fit_recovers_a_known_model():
    rng = random.Random(3)
    X, y = [], []
    for _ in range(4000):
        a, b = rng.gauss(0, 1), rng.gauss(0, 1)
        X.append([a, b])
        y.append(int(rng.random() < R._sigmoid(-1.0 + 2.0 * a - 1.0 * b)))
    fit = R.fit_logistic(X, y, lam=0.0)
    assert fit["converged"] and fit["coef"] == pytest.approx([-1.0, 2.0, -1.0], abs=0.15)
    ridge = R.fit_logistic(X, y, lam=1000.0)
    assert abs(ridge["coef"][1]) < abs(fit["coef"][1])                             # the penalty shrinks the slopes


def test_fit_uses_the_stability_signal_and_respects_far_on_cal():
    rows = _cal_rows()
    acc = _acc(rows)
    with pytest.raises(R.Refused):
        R.fit_from_rows(rows, dict(acc, missingObsDays=["2026-06-01"]))         # a CAL+H1 gap refuses
    fit = R.fit_from_rows(rows, acc)
    cs, cw = fit["C-S"], fit["C-W"]
    assert fit["status"] == cs["status"] == "FITTED" and cw["status"] == "FITTED"
    assert cs["coef"][2] < 0 < cs["coef"][1] and len(cs["coef"]) == 3            # shear lowers, speed raises the probability
    assert cs["thresholdRule"] == "everyLead" and cs["calFar"] <= 0.5 and cs["calCsi"] > cw["calCsi"]
    assert 0 < cw["impliedS10CutMS"] < 12
    bad = [dict(r, init="2026-10-06T23:00:00Z", valid="2026-10-07T01:00:00Z") for r in rows[:1]] + rows[1:]
    with pytest.raises(R.Refused):
        R.fit_from_rows(bad, acc)                                                 # never a valid time in H2


def test_fit_is_not_fitted_with_too_few_events():
    rows = _cal_rows()
    for r in rows:
        r["obsSpeed"] = 1.0
        r["obsEvent"] = False
    for r in rows[:10]:
        r["obsSpeed"], r["obsEvent"] = 9.0, True
    fit = R.fit_from_rows(rows, _acc(rows))
    assert fit["status"] == "NOT_FITTED" and "event rows" in fit["C-S"]["reason"]
    res = R.score(_rows(n_days=5), fit, _acc(_rows(n_days=5)), boot_n=10)
    assert res["outcome"] == "NOT_FITTED"


def test_threshold_falls_back_and_can_be_infeasible():
    rows = [{"lead": 1, "obsEvent": i % 2 == 0} for i in range(100)]
    th = R.choose_threshold(rows, [0.5] * 100)                                     # every row forecast: FAR 0.5 is feasible
    assert th["pStar"] == 0.5 and th["thresholdRule"] == "everyLead"
    th = R.choose_threshold([{"lead": 1, "obsEvent": i < 10} for i in range(100)], [0.9] * 100)   # FAR 0.9 everywhere
    assert th == {"pStar": None, "thresholdRule": "NO_FEASIBLE_THRESHOLD"}


# ---------------------------------------------------------------------------------------------------------------- scoring
def test_score_supported_with_gate_and_descriptive_cw():
    fit = R.fit_from_rows(_cal_rows(), _acc(_cal_rows()))
    rows = _rows(n_days=40, seed=11)
    res = R.score(rows, fit, _acc(rows), boot_n=200)
    assert res["outcome"] == "SUPPORTED" and min(res["observedEventsByLead"].values()) >= 8
    assert all(v["lowerBound"] > 0 for v in res["bootstrap"]["csiCsMinusB0"].values())
    assert set(res["bootstrap"]["csiCsMinusCw"]["1"]) == {"p2_5", "median", "p97_5"}
    assert set(res["dim1Gate"]) == {"B0", "C-S"} and res["metrics"]["B0"]["rubricDim1GatePass"] is False
    assert res["metrics"]["C-S"]["pooled"]["csi"] > res["metrics"]["B0"]["pooled"]["csi"]


def test_score_not_supported_when_the_signal_is_absent():
    fit = R.fit_from_rows(_cal_rows(), _acc(_cal_rows()))
    rows = _rows(n_days=40, seed=12)
    rng = random.Random(5)
    for r in rows:                                     # on these PW3 rows the shear carries no information: obs ~ S10
        r["obsSpeed"] = max(0.0, r["s10"] + rng.gauss(0, 0.5))
        r["s80"] = r["s10"] * rng.uniform(1.2, 2.7)
    res = R.score(rows, fit, _acc(rows), boot_n=200)
    assert res["outcome"] == "NOT_SUPPORTED"


def test_score_incomplete_and_insufficient_events():
    fit = R.fit_from_rows(_cal_rows(), _acc(_cal_rows()))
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


def test_missing_inputs_are_no_event_forecasts():
    fit = R.fit_from_rows(_cal_rows(), _acc(_cal_rows()))
    r = {"s10": 9.5, "s80": 12.0}
    assert R.forecasts(r, fit) == {"B0": True, "C-S": True, "C-W": True}
    assert R.forecasts(dict(r, s80=None), fit) == {"B0": True, "C-S": False, "C-W": True}
    assert R.forecasts(dict(r, s10=None), fit) == {"B0": False, "C-S": False, "C-W": False}


def test_bootstrap_is_deterministic_with_the_seed():
    fit = R.fit_from_rows(_cal_rows(), _acc(_cal_rows()))
    rows = _rows(n_days=10, seed=14)
    for r in rows:
        r["obsEvent"] = r["obsSpeed"] >= R.T15
    fc = [R.forecasts(r, fit) for r in rows]
    a, b = R.bootstrap(rows, fc, n=50), R.bootstrap(rows, fc, n=50)
    assert a == b and a["nBlocks"] == 2 * 10 and a["seed"] == R.BOOT_SEED
    assert R.bootstrap(rows, fc, n=50, seed=1) != a


# ------------------------------------------------------------------------------------------- runtime: synthetic GRIB and store
STN = {"id": "ZZZ", "lat": 33.0, "lon": -87.0}


def _cfg():
    s = STN
    return {"lakes": {"pw-ZZZ": {"bbox": [s["lon"] - 0.15, s["lat"] - 0.15, s["lon"] + 0.15, s["lat"] + 0.15]}},
            "stations": {"ZZZ": {"lake": "pw-ZZZ", "network": "IEM AL_ASOS", "lat": s["lat"], "lon": s["lon"], "sensorHeightM": 10.0}}}


def _grid(st, lake="pw-ZZZ"):
    """A SYNTHETIC 3 x 3 carrier around the station (bilinear weights at the station point)."""
    nx = 10
    st.put_json(f"grids/nbm/{lake}.json", {"gridKey": "lc:10x10", "nx": nx, "cells": [r * nx + c for r in range(3) for c in range(3)],
                                           "lat": [STN["lat"] - 0.02 + 0.02 * r for r in range(3) for _ in range(3)],
                                           "lon": [STN["lon"] - 0.02 + 0.02 * c for _ in range(3) for c in range(3)]})


def _put_pair(st, init, lead, s10=8.0, s80=9.0, status="complete", lake="pw-ZZZ"):
    st.put_json(R.pair_key(lake, init, lead), {"grid": f"grids/nbm/{lake}.json", "status": status, "modelVersion": "NBM v4.3",
                                               "initTime": f"{init:%Y-%m-%dT%H:%M:%SZ}", "leadHours": lead,
                                               "step": {"speedMS": [s10] * 9, "dirFromDeg": [200.0] * 9, "wind80MS": [s80] * 9}})


def _put_obs(st, day, obs):
    """obs: {valid datetime: speed m/s}; one report 3 minutes before each valid hour (inside the 10-minute pairing window)."""
    st.put_json(f"metar/{day:%Y%m%d}.json.gz", {"observations": [
        {"station": "ZZZ", "validTime": f"{v - dt.timedelta(minutes=3):%Y-%m-%dT%H:%M:%SZ}", "speedMS": sp, "dirFromDeg": 200.0, "gustMS": None}
        for v, sp in sorted(obs.items()) if v.date() == day]})


def _small_pairs(n_days, start=dt.date(2025, 11, 1)):
    out = []
    for d in range(n_days):
        day = start + dt.timedelta(days=d)
        for h in R.NIGHT_HOURS:
            v = dt.datetime(day.year, day.month, day.day, h, tzinfo=UTC)
            out += [(v - dt.timedelta(hours=l), l) for l in R.LEADS]
    return sorted(out)


def _built_store(tmp_path, monkeypatch, n_days=5, missing_pairs=0, obs_missing_share=0.0):
    pytest.importorskip("numpy")
    pytest.importorskip("eccodes")
    _, _, _, store, _ = R._runtime()
    pairs = _small_pairs(n_days)
    monkeypatch.setattr(R, "night_pairs", lambda w: list(pairs))
    st = store.LocalStore(str(tmp_path / "store"))
    _grid(st)
    for i, (t, l) in enumerate(pairs):
        if i >= missing_pairs:
            _put_pair(st, t, l, s10=8.0 if l == 1 else 4.0)
    valids = sorted({R.valid_of(p) for p in pairs})
    n_drop = round(obs_missing_share * len(valids))
    obs = {v: 7.5 for v in valids[n_drop:]}
    for d in sorted({v.date() for v in valids}):
        _put_obs(st, d, obs)
    return str(tmp_path / "store"), pairs


def test_ingest_pair_writes_three_fields_per_carrier_and_records_failures(tmp_path, monkeypatch):
    np = pytest.importorskip("numpy")
    pytest.importorskip("eccodes")
    grib, ingest, _, store, _ = R._runtime()
    st = store.LocalStore(str(tmp_path / "store"))
    cfg = _cfg()
    idx = {"ok": [grib.IdxEntry(1, 0, 99, "WIND", "10 m above ground", "6 hour fcst", ""),
                  grib.IdxEntry(2, 100, 199, "WIND", "10 m above ground", "6 hour fcst", "ens std dev"),
                  grib.IdxEntry(3, 200, 299, "WDIR", "10 m above ground", "6 hour fcst", ""),
                  grib.IdxEntry(4, 300, 399, "WIND", "80 m above ground", "6 hour fcst", ""),
                  grib.IdxEntry(5, 400, 499, "TMP", "surface", "6 hour fcst", "")]}
    vals = {0: np.full(100, 0.3), 200: np.full(100, 250.0), 300: np.full(100, 9.0)}
    keys = {"grid": "lc:10x10"}
    asked = []

    def fake_fetch(url, rng=None, **kw):
        asked.append(rng)
        return rng[0]

    def fake_decode(start):
        return type("F", (), {"values": vals[start], "missing": np.zeros(100, bool), "grid_key": keys["grid"]})()
    monkeypatch.setattr(grib, "read_idx", lambda url: idx["ok"])
    monkeypatch.setattr(grib, "fetch", fake_fetch)
    monkeypatch.setattr(grib, "decode", fake_decode)
    monkeypatch.setattr(grib, "cells_in_bbox", lambda key, bbox: np.arange(9))
    monkeypatch.setattr(grib, "row_scramble_ratio", lambda v, cells, nx: 1.0)
    monkeypatch.setattr(ingest, "_ensure_grid_manifest", lambda s, p, lake, bbox, key, km: _grid(s, lake) or np.arange(9))
    init = dt.datetime(2025, 11, 1, 1, tzinfo=UTC)
    assert R.ingest_pair(st, cfg, init, 6) == "complete"
    assert asked == [(0, 99), (200, 299), (300, 399)]                       # deterministic 10 m wind, WDIR, 80 m wind; never TMP
    obj = st.get_json(R.pair_key("pw-ZZZ", init, 6))
    assert obj["status"] == "complete" and obj["validTime"] == "2025-11-01T07:00:00Z" and obj["producer"] == R.PROTOCOL_ID
    assert obj["step"]["wind80MS"] == [9.0] * 9 and obj["step"]["speedMS"] == [0.3] * 9
    assert all(x is None or (isinstance(x, float) and math.isnan(x)) for x in obj["step"]["dirFromDeg"])   # calm: no direction
    idx["ok"] = [e for e in idx["ok"] if e.level != "80 m above ground"]
    err = R.ingest_pair(st, cfg, init + dt.timedelta(hours=1), 6)
    assert "80 m above ground" in err and not st.exists(R.pair_key("pw-ZZZ", init + dt.timedelta(hours=1), 6))
    monkeypatch.setattr(grib, "row_scramble_ratio", lambda v, cells, nx: 5.0)
    idx["ok"] = idx["ok"] + [grib.IdxEntry(9, 300, 399, "WIND", "80 m above ground", "6 hour fcst", "")]
    assert "self-check" in R.ingest_pair(st, cfg, init + dt.timedelta(hours=2), 6)


def test_ingest_pair_refuses_fields_on_different_grids(tmp_path, monkeypatch):
    np = pytest.importorskip("numpy")
    pytest.importorskip("eccodes")
    grib, ingest, _, store, _ = R._runtime()
    st = store.LocalStore(str(tmp_path / "store"))
    ent = [grib.IdxEntry(i + 1, 100 * i, 100 * i + 99, v, lv, "1 hour fcst", "") for i, (v, lv, _) in enumerate(R.NBM_FIELDS)]
    monkeypatch.setattr(grib, "read_idx", lambda url: ent)
    monkeypatch.setattr(grib, "fetch", lambda url, rng=None, **kw: rng[0])
    monkeypatch.setattr(grib, "decode", lambda start: type("F", (), {"values": np.ones(100), "missing": np.zeros(100, bool),
                                                                     "grid_key": "lc:10x10" if start < 200 else "lc:11x11"})())
    err = R.ingest_pair(st, _cfg(), dt.datetime(2025, 11, 1, 0, tzinfo=UTC), 1)
    assert "different grids" in err and not st.exists(R.pair_key("pw-ZZZ", dt.datetime(2025, 11, 1, 0, tzinfo=UTC), 1))


def test_do_fetch_is_budgeted_resumable_and_cal_h1_stops_before_2026_10_07(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    pytest.importorskip("eccodes")
    grib, ingest, _, store, _ = R._runtime()
    real = (grib.fetch, ingest.fetch)
    pairs_seen, days = [], []

    def fake_pair(st, cfg, t, lead):
        pairs_seen.append((t, lead))
        grib.fetch("https://noaa-nbm-grib2-pds.s3.amazonaws.com/core")
        for lk in cfg["lakes"]:
            st.put_json(R.pair_key(lk, t, lead), {"status": "complete"})
        return "complete"

    def fake_metar(st, cfg, d):
        days.append(d.date())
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
    monkeypatch.setattr(R, "ingest_pair", fake_pair)
    monkeypatch.setattr(ingest, "ingest_metar_day", fake_metar)
    pairs = R.month_pairs("cal_h1", "2026-10")
    budget = WSW.Budget(str(tmp_path / "b.json"))
    res = R.do_fetch("cal_h1", str(tmp_path), pairs, budget, 0, opener=Op())
    assert pairs_seen == pairs and max(R.valid_of(p) for p in pairs_seen) < R.H2_START
    assert max(days) == dt.date(2026, 10, 6) and min(days) == dt.date(2026, 10, 1)
    assert res["budget"]["bytes"] == 3 * (len(pairs) + len(days)) == res["nbmBytes"] + res["metarBytes"]
    assert (grib.fetch, ingest.fetch) == real
    again = R.do_fetch("cal_h1", str(tmp_path), pairs, WSW.Budget(str(tmp_path / "b.json")), 0, opener=Op())
    assert again["pairsFetched"] == 0 and again["metarDaysFetched"] == 0                  # resumable: nothing re-downloaded
    monkeypatch.setattr(R, "ingest_pair", lambda st, cfg, t, l: grib.fetch("https://example.invalid/x"))
    with pytest.raises(R.Refused):                                                          # a host outside the protocol list
        R.do_fetch("cal_h1", str(tmp_path / "c"), pairs[:1], WSW.Budget(str(tmp_path / "c.json")), 0, opener=Op())
    assert (grib.fetch, ingest.fetch) == real


def test_build_rows_values_and_complete_accounting(tmp_path, monkeypatch):
    root, pairs = _built_store(tmp_path, monkeypatch, n_days=5)
    rows, acc = R.build_rows("pw", root, _cfg())
    assert len(rows) == acc["plannedRows"] == len(pairs) == 200 and acc["missingPairs"] == 0 and not acc["missingObsDays"]
    r1 = next(r for r in rows if r["lead"] == 1)
    assert r1["s10"] == pytest.approx(8.0) and r1["s80"] == pytest.approx(9.0) and r1["weights"] == "bilinear" and r1["obsSpeed"] == 7.5
    assert acc["obsMissing"] == 0 and R.completeness_gap(acc) is None
    fit = {"C-S": {"status": "FITTED", "features": ["x1", "x2"], "mean": [5.0, 0.0], "sd": [1.0, 1.0], "coef": [0.0, 1.0, 0.0], "pStar": 0.5},
           "C-W": {"status": "FITTED", "features": ["x1"], "mean": [5.0], "sd": [1.0], "coef": [0.0, 1.0], "pStar": 0.5}}
    res = R.score(rows, fit, acc, boot_n=20)
    assert res["metrics"]["B0"]["byLead"]["1"]["hits"] == 40 and res["metrics"]["B0"]["byLead"]["3"]["misses"] == 40


def test_missing_pairs_one_percent_rule(tmp_path, monkeypatch):
    root, pairs = _built_store(tmp_path / "a", monkeypatch, n_days=5, missing_pairs=2)       # 2 of 200 = 1.0%: tolerated
    rows, acc = R.build_rows("pw", root, _cfg())
    assert acc["missingPairs"] == 2 and acc["rowsNotBuilt"] == 2 and acc["s10Missing"] == 2 and len(rows) == 200
    assert sum(1 for r in rows if r.get("pairMissing")) == 2 and R.completeness_gap(acc) is None
    fit = {m: {"status": "FITTED", "features": f, "mean": [5.0] * len(f), "sd": [1.0] * len(f), "coef": [0.0] + [1.0] * len(f), "pStar": 0.5}
           for m, f in (("C-S", ["x1", "x2"]), ("C-W", ["x1"]))}
    scored = R.score(rows, fit, acc, boot_n=10)
    assert scored["outcome"] != "INCOMPLETE"
    missed = [r for r in rows if r.get("pairMissing")]
    assert all(not v for r in missed for v in R.forecasts(r, fit).values())                  # missing pair = no event, every method
    root, _ = _built_store(tmp_path / "b", monkeypatch, n_days=5, missing_pairs=3)           # 1.5%: INCOMPLETE
    rows, acc = R.build_rows("pw", root, _cfg())
    assert "pairs missing" in R.completeness_gap(acc) and R.score(rows, fit, acc, boot_n=10)["outcome"] == "INCOMPLETE"


def test_obs_missing_above_five_percent_is_incomplete(tmp_path, monkeypatch):
    fit = {m: {"status": "FITTED", "features": f, "mean": [5.0] * len(f), "sd": [1.0] * len(f), "coef": [0.0] + [1.0] * len(f), "pStar": 0.5}
           for m, f in (("C-S", ["x1", "x2"]), ("C-W", ["x1"]))}
    root, _ = _built_store(tmp_path / "a", monkeypatch, n_days=10, obs_missing_share=0.05)    # 4 of 80 valid hours = 5.0%: allowed
    rows, acc = R.build_rows("pw", root, _cfg())
    assert acc["obsMissing"] / acc["plannedRows"] == pytest.approx(0.05) and R.completeness_gap(acc) is None
    root, _ = _built_store(tmp_path / "b", monkeypatch, n_days=10, obs_missing_share=0.0625)  # 5 of 80 = 6.25%
    rows, acc = R.build_rows("pw", root, _cfg())
    res = R.score(rows, fit, acc, boot_n=10)
    assert res["outcome"] == "INCOMPLETE" and "no observation" in res["why"]


def test_build_rows_cal_h1_never_loads_observations_from_2026_10_07(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    pytest.importorskip("eccodes")
    _, _, _, store, _ = R._runtime()
    pairs = [p for p in R.night_pairs("cal_h1") if R.valid_of(p).date() >= dt.date(2026, 10, 6)]
    monkeypatch.setattr(R, "night_pairs", lambda w: list(pairs))
    st = store.LocalStore(str(tmp_path / "store"))
    _grid(st)
    for t, l in pairs:
        _put_pair(st, t, l)
    for day in (dt.date(2026, 10, 6), dt.date(2026, 10, 7)):
        _put_obs(st, day, {dt.datetime(day.year, day.month, day.day, h, tzinfo=UTC): 9.0 for h in R.NIGHT_HOURS})
    rows, acc = R.build_rows("cal_h1", str(tmp_path / "store"), _cfg())
    assert {r["valid"][:10] for r in rows} == {"2026-10-06"} and acc["plannedObsDays"] == 1
    assert max(dt.datetime.strptime(r["valid"], "%Y-%m-%dT%H:%M:%SZ") for r in rows) < R.H2_START.replace(tzinfo=None)
    assert all(r["obsSpeed"] == 9.0 for r in rows)
    R.guard_fit_rows(rows)                                                                   # all inside CAL+H1 night rows


def test_failed_pairs_leave_the_month_resumable_and_fit_waits_for_every_month(home, tmp_path, monkeypatch, capsys):
    out = str(home)
    nets = _networks()
    r6, r7, csv = _pinned_files(tmp_path, monkeypatch)
    raw = _raw(nets)
    raw["ghcnh-inventory.txt"] = _inventory(nets).encode()
    monkeypatch.setattr(R, "fetch_metadata", lambda budget, opener=None: dict(raw))
    assert R.main(["select", "--window", "pw", "--out", out, "--r6-pw-stations", str(r6), "--r7-pw2-stations", str(r7),
                   "--w-now-3-stations", str(csv)]) == 0
    monkeypatch.setattr(R, "_utcnow", lambda: dt.datetime(2026, 12, 13, 10, 5, tzinfo=UTC))
    failed = {"n": 2}
    monkeypatch.setattr(R, "do_fetch", lambda *a, **k: {"window": "cal_h1", "pairsFetched": 10, "pairsFailed": failed["n"], "errors": []})
    args = ["fetch", "--window", "cal_h1", "--month", "2026-05", "--out", out, "--min-free-gb", "0"]
    assert R.main(args) == 3
    assert "2 pairs failed" in capsys.readouterr().err
    led = R._open_ledger()
    assert led.entries()[-1]["status"] == PRL.ABORTED and led.entries()[-1]["key"] == "fetch:cal_h1:2026-05"
    assert R.main(["fit", "--out", out]) == 3                                      # months not completed: no fit begins
    assert "not completed" in capsys.readouterr().err
    assert not any(e["step"] == "fit" for e in R._open_ledger().entries())
    failed["n"] = 0
    assert R.main(args) == 0                                                       # the re-run completes the month
    assert R._open_ledger().entries()[-1]["status"] == PRL.COMPLETED
    failed["n"] = 1                                                                # a pair that fails every time
    june = ["fetch", "--window", "cal_h1", "--month", "2026-06", "--out", out, "--min-free-gb", "0"]
    for _ in range(R.FETCH_RETRIES):
        assert R.main(june) == 3
    assert not (home / "cal_h1" / "fetch-failures-2026-06.json").exists()
    assert R.main(june) == 0                                                       # after the retries it completes, failures recorded
    last = R._open_ledger().entries()[-1]
    assert last["status"] == PRL.COMPLETED and last["key"] == "fetch:cal_h1:2026-06"
    rec = json.loads((home / "cal_h1" / "fetch-failures-2026-06.json").read_text())
    assert rec["pairsFailed"] == 1 and rec["afterRetries"] == R.FETCH_RETRIES


def test_out_guard_refuses_folders_nested_in_other_runs(tmp_path):
    with pytest.raises(R.Refused):
        R.guard_r8_out(str(tmp_path / "wsw-2026-11-25-r6" / R.OUT_NAME))
    with pytest.raises(R.Refused):
        R.guard_r8_out(str(tmp_path / "wsw-2026-11-25-r6"))


def test_presence_accepts_a_reset_minute_of_zero():
    nets = _networks()
    inv = R.parse_ghcnh_inventory(_inventory(nets))
    al = {n: R.parse_presence(b, n) for n, b in _raw(nets).items()}["AL_ASOS"]
    assert R.presence_ok(dict(al["A01"], metarResetMinute=0), inv) == (True, "pass")
