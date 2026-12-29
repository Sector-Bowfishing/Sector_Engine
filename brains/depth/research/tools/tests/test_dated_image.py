"""DEPTH-DATED-IMAGE-2 on synthetic lakes. No real image or level file is used, and nothing leaves this machine: the web tests talk to a server on it."""
import copy
import http.client
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request

import pytest

from depth_research import dated_image as D
from depth_research import dated_image_sim as SIM
from depth_research import satellite_share as S

sys.path.insert(0, os.path.join(D.REPO, "tools", "research"))
P = D.protocol()
CRIT = P["marks"]


def curve(slope=5.0, pool=100.0):
    e = [80.0 + i for i in range(31)]
    return {"elevFt": e, "areaAc": [100 + slope * (z - 80) for z in e], "poolFt": pool}


# ---- levels and selection
def test_a_day_counts_only_when_the_level_is_steady_and_near_a_step():
    lv = {"2024-01-01": 97.0, "2024-01-02": 97.2, "2024-01-03": 97.1, "2024-01-04": 98.0, "2024-01-06": 97.0}
    assert D.steady(lv, 0.25) == {"2024-01-02": 97.2}
    assert [D.step_of(100.0, z, [0, 3, 6], 0.5) for z in (100.4, 97.5, 96.4, 93.5, 90.0)] == [0, 3, None, 6, None]


def test_outline_size_counts_shoreline_pixels():
    d = 3 / 111.195
    km2, edge = D.outline_size({"type": "Polygon", "coordinates": [[[0, 0], [d, 0], [d, d], [0, d], [0, 0]]]})
    assert km2 == pytest.approx(9, rel=0.01) and edge == pytest.approx(12 * 0.03 / 9, rel=0.01)


def test_only_observed_series_of_the_ratings_own_dam_are_used(tmp_path):
    for f in ("cwms_SWT_KEYS.Elev.Inst.1Hour.0.Rev.csv.gz", "cwms_SWT_KEYS.Elev.Inst.1Day.0.RUL.csv.gz", "cwms_SWT_OTHER.Elev.Inst.1Hour.0.Rev.csv.gz",
              "cwms_SWL_KEYS.Elev.Inst.1Hour.0.Rev.csv.gz"):
        (tmp_path / f).write_bytes(b"")
    got = D.series_files(str(tmp_path), {"office": "SWT", "seriesLocation": "KEYS", "ratingId": "KEYS.Elev;Area.x"}, dict(P["selection"], folders=["."]))
    assert got == ["./cwms_SWT_KEYS.Elev.Inst.1Hour.0.Rev.csv.gz"]


def test_selection_leaves_out_every_lake_an_earlier_satellite_comparison_used(tmp_path, monkeypatch):
    import datetime as dt
    import gzip
    names = ["Patoka Lake|IN", "New Lake|XX", next(iter(S.protocol()["lakes"]))]
    curves = {k: dict(curve(), office="SWT", seriesLocation=D.slug(k), ratingId="X.Elev;Area") for k in names}
    days = [(dt.date(2022, 1, 1) + dt.timedelta(i)).isoformat() for i in range(1700)]
    for k in names:
        with gzip.open(tmp_path / f"cwms_SWT_{D.slug(k)}.Elev.Inst.1Day.0.Obs.csv.gz", "wt") as fh:
            fh.writelines(f"{d},{100.0 if i < 1000 else 97.0}\n" for i, d in enumerate(days))
    (tmp_path / "c.json").write_text(json.dumps({"candidates": [{"lakeId": k, "referenceZones": {"kind": "stage-area-rating"}} for k in names]}))
    monkeypatch.setattr(D, "CANDIDATES", str(tmp_path / "c.json"))
    monkeypatch.setattr(D, "polygons", lambda path, lakes: {k: SQUARE for k in lakes})
    p = dict(P, selection=dict(P["selection"], folders=["."]))
    got = D.select(p, str(tmp_path), curves)
    assert list(got) == ["New Lake|XX"] and got["New Lake|XX"]["edgesFt"] == [3]


# ---- measurement
def bowl(level_ft, np, n=121, seed=0, cloud=None, haze=False):
    """Round lake whose dry share is 2% per ft below pool, with a pond outside it. Pool radius 50 px."""
    yy, xx = np.mgrid[:n, :n] - n // 2
    r2 = yy ** 2 + xx ** 2
    wet = r2 <= 2500 * (1 - 0.02 * (100 - level_ft))
    wet[:4, :4] = True
    rng = np.random.default_rng(seed)
    noise = rng.integers(-300, 300, (n, n))
    green, swir = np.where(wet, 9000, 9500) + noise // 4, np.where(wet, 7500, 14000) + noise
    if haze:
        swir = swir + 6000
    scl = np.where(wet, 6, 5)
    if cloud:
        scl[:cloud] = 9
        swir[:cloud] = 20000
    return {"green": green.astype("uint16"), "swir": swir.astype("uint16"), "scl": scl.astype("uint16")}


def scenes(np, low=94.0, **bad):
    out = [dict(bowl(100.0, np, seed=i), id=f"p{i}", date="2024-05-01", level=100.0, step=0) for i in range(4)]
    out += [dict(bowl(low, np, seed=9 + i), id=f"s{i}", date="2024-12-01", level=low, step=6) for i in range(3)]
    return out + ([dict(bowl(low, np, seed=99, **bad), id="bad", date="2024-12-09", level=low, step=6)] if bad else [])


@pytest.mark.parametrize("how", ["mndwi", "scl"])
def test_measurement_finds_the_true_dry_share_from_a_too_small_outline(how):
    np = pytest.importorskip("numpy")
    outline = np.zeros((121, 121), bool)
    outline[50:71, 50:71] = True
    m = D.measure_lake(outline, scenes(np), P["measure"], how, 60)
    assert m["measured"] and m["steps"]["6"]["dry"] == pytest.approx(0.12, abs=0.01) and m["steps"]["6"]["leafOffImages"] == 3
    assert m["poolKm2"] == pytest.approx(3.1416 * 2500 * 0.0004, rel=0.02)                      # the pond is not part of the lake


@pytest.mark.parametrize("bad", [{"cloud": 60}, {"haze": True}])
def test_cloudy_or_hazy_images_are_dropped_not_counted_as_dry_ground(bad):
    np = pytest.importorskip("numpy")
    outline = np.ones((121, 121), bool)
    m = D.measure_lake(outline, scenes(np, **bad), P["measure"], "mndwi", 60)
    assert [d[0] for d in m["dropped"]] == ["bad"] and m["steps"]["6"]["images"] == 3


def test_a_rarely_seen_low_level_is_not_mistaken_for_a_bad_image():
    """Many at-pool images and two low ones: the ground that is dry only in those two must not count as an always-wet core."""
    np = pytest.importorskip("numpy")
    s = [dict(bowl(z, np, seed=j), id=f"{x}-{j}", date="2024-05-01", level=z, step=x) for x, z, n in ((0, 100.0, 6), (3, 97.0, 4), (6, 88.0, 2)) for j in range(n)]
    m = D.measure_lake(np.ones((121, 121), bool), s, P["measure"], "mndwi", 60)
    assert not m["dropped"] and m["steps"]["6"]["dry"] == pytest.approx(0.24, abs=0.01)


def test_images_dropped_for_quality_count_against_the_minimums():
    np = pytest.importorskip("numpy")
    outline = np.ones((121, 121), bool)
    s = scenes(np)
    for i in (0, 1):
        s[i] = dict(s[i], **bowl(100.0, np, cloud=60))
    m = D.measure_lake(outline, s, P["measure"], "mndwi", 60)
    assert not m["measured"] and m["why"] == "2 good at-pool images"
    s = scenes(np)
    for i in (4, 5):
        s[i] = dict(s[i], **bowl(94.0, np, cloud=60))
    m = D.measure_lake(outline, s, P["measure"], "mndwi", 60)
    assert not m["measured"] and m["steps"] == {}                                              # one good image is not enough for a step


def test_too_few_or_disagreeing_pool_images_drop_the_lake():
    np = pytest.importorskip("numpy")
    outline = np.ones((121, 121), bool)
    s = scenes(np)
    assert not D.measure_lake(outline, s[2:], P["measure"], "mndwi", 60)["measured"]
    s[0] = dict(s[0], **bowl(94.0, np))                                        # a wide dry rim on one at-pool image only
    assert "disagree" in D.measure_lake(outline, s, P["measure"], "mndwi", 60)["why"]


@pytest.mark.parametrize("cls,seen", [(0, 0), (1, 0), (2, 1), (3, 0), (4, 1), (5, 1), (6, 1), (7, 1), (8, 0), (9, 0), (10, 0), (11, 0)])
def test_each_scene_class_is_clear_or_not(cls, seen):
    """No data, defective, cloud shadow, both cloud classes, thin cirrus and snow are masked. Nothing else is."""
    np = pytest.importorskip("numpy")
    assert bool(D.clear(np.array([cls]))[0]) is bool(seen)


@pytest.mark.parametrize("cls", [0, 1, 3, 8, 9, 10, 11])
def test_a_masked_patch_never_changes_the_dry_share(cls):
    """A patch of the lake that looks dry but carries a masked class must not count, in either kind of image."""
    np = pytest.importorskip("numpy")
    s = scenes(np)
    for i in s:
        i["scl"][55:62, 55:62], i["swir"][55:62, 55:62] = cls, 20000 if i["step"] else i["swir"][55:62, 55:62]
        i["scl"][55:62, 55:62] = cls if i["step"] else 6
    m = D.measure_lake(np.ones((121, 121), bool), s, P["measure"], "mndwi", 60)
    assert not m["dropped"] and m["steps"]["6"]["dry"] == pytest.approx(0.12, abs=0.01)


def test_water_is_green_strictly_above_short_wave_infrared():
    np = pytest.importorskip("numpy")
    img = {"green": np.array([100, 101, 99, 2, 1], "uint16"), "swir": np.array([100, 100, 100, 1, 1], "uint16")}
    assert D.water(img, "mndwi").tolist() == [False, True, False, True, False]


def test_the_floor_is_one_and_zero_is_no_data():
    np = pytest.importorskip("numpy")
    img = {"scl": np.full(7, 6), "green": np.array([1, 1, 0, 0, 2, 1, 300]), "swir": np.array([1, 0, 1, 0, 1, 2, 1])}
    assert D.usable(img).tolist() == [False, False, False, False, True, True, True]             # both at the floor or below: not seen
    assert D.FLOOR == P["measure"]["floorValue"] == 1


@pytest.mark.parametrize("low", [0, 1])
def test_very_dark_water_is_water_and_is_reported(low):
    np = pytest.importorskip("numpy")
    s = scenes(np)
    for i in s:
        i["swir"][i["scl"] == 6] = low
    m = D.measure_lake(np.ones((121, 121), bool), s, P["measure"], "mndwi", 60)
    assert m["steps"]["6"]["dry"] == pytest.approx(0.12, abs=0.01) and not m["dropped"] and m["swirFloorShare"] > 0.8 and m["bothFloorShare"] == 0


@pytest.mark.parametrize("low", [0, 1])
def test_water_dark_in_both_bands_is_not_seen_and_never_counts_as_dry(low):
    """The third review's case: with both bands at the floor, 1 > 1 is false, and water used to count as dry ground."""
    np = pytest.importorskip("numpy")
    s, outline = scenes(np), np.zeros((121, 121), bool)
    outline[40:81, 40:81] = True
    for i in s:
        if i["step"]:
            i["green"][55:75, 55:75] = i["swir"][55:75, 55:75] = low                            # 400 px, 5% of the lake, at the low level only
    m = D.measure_lake(outline, s, P["measure"], "mndwi", 60)
    assert not m["dropped"] and m["steps"]["6"]["dry"] == pytest.approx(0.12, abs=0.012)
    assert m["bothFloorShare"] == pytest.approx(3 * 400 / (7 * 41 * 41), abs=1e-6)              # over the outline's clear pixels only, all seven images
    for i in s:
        if i["step"]:
            i["green"][40:90, 40:90] = i["swir"][40:90, 40:90] = low                            # a third of the lake: too little is seen
    m = D.measure_lake(outline, s, P["measure"], "mndwi", 60)
    assert not m["measured"] and [d[0] for d in m["dropped"]] == ["s0", "s1", "s2"]


# ---- scoring
def world(true=lambda i, s: s, lakes=12, steps=(3, 6, 10)):
    """Measurements of `lakes` lakes whose real dry share is true(i, rated share)."""
    curves = {f"L{i}": curve(slope=3.0 + 2 * i) for i in range(lakes)}
    m = {k: {"measured": True, "poolLevelFt": 100.2, "steps": {str(x): {"levelFt": 99.9 - x, "images": 3,
             "dry": true(i, S.share_bounds(c, 100.2, x + 0.3)[0])} for x in steps}} for i, (k, c) in enumerate(curves.items())}
    return m, curves


@pytest.fixture
def rows(monkeypatch):
    def make(*a, **k):
        m, curves = world(*a, **k)
        monkeypatch.setattr(D, "typical", lambda lake, x: S.generic_share(curves, lake, x))
        return D.join(m, curves)
    return make


def test_equivalent_depth_is_the_first_tests_number():
    c = curve()
    for share in (0.0, 0.011, 0.2, 0.37, 0.99):
        assert D.equivalent_ft(c, 100.0, share) == pytest.approx(S.equivalent_depth(c, 100.0, share)[0], abs=1e-9)


def test_the_rating_is_read_at_the_levels_the_images_had(rows):
    r = rows()
    assert all(q["x"] == pytest.approx(q["edgeFt"] + 0.3) and q["predicted"] == pytest.approx(q["observed"]) for q in r)


def test_right_passes_wrong_fails(rows):
    good = D.decide(rows(), {"again": rows()}, set(), CRIT)
    assert good["verdict"] == "PASS_ALL" and good["maeFt"] < 0.05
    for wrong in (lambda i, s: 0.4 * s, lambda i, s: 0.0, lambda i, s: min(0.95, 2 * s)):
        assert D.decide(rows(wrong), {}, set(), CRIT)["verdict"] == "FAIL"


def test_easy_pairs_cannot_hide_misses_on_the_pairs_that_can_miss(rows):
    """Shares of a percent or two always sit within 0.13. C1 alone would pass here."""
    easy = [{"lake": f"E{i}", "edgeFt": 3.0, "x": 3.0, "predicted": 0.02, "observed": 0.02, "generic": 0.05, "equivalentFt": 3.0} for i in range(60)]
    hard = [{"lake": f"H{i}", "edgeFt": 6.0, "x": 6.0, "predicted": 0.30, "observed": 0.30 if i else 0.10, "generic": 0.1, "equivalentFt": 6.0} for i in range(6)]
    a = D.assess(easy + hard, CRIT)
    assert a["criteria"]["C1"] and a["criteria"]["C1b"] is False and a["verdict"] == "FAIL"


def test_inconclusive_can_block_a_pass_but_never_rescue_a_fail(rows):
    good, bad = rows(), rows(lambda i, s: 0.4 * s)
    assert D.decide(good, {"sceneWater": bad}, set(), CRIT)["verdict"] == "INCONCLUSIVE"
    assert D.decide(good, {}, {"L0", "L1", "L2"}, CRIT)["verdict"] == "INCONCLUSIVE"
    assert D.decide(bad, {"sceneWater": good}, {"L0", "L1", "L2"}, CRIT)["verdict"] == "FAIL"
    assert D.decide([r for r in good if r["lake"] in ("L1", "L2")], {}, set(), CRIT)["verdict"] == "INCONCLUSIVE"


def rows_where(n=12, **gaps):
    """n lakes with one pair each at a rated share of 0.30; gaps: {field: value or f(i)} on top of a perfect result."""
    base = {"edgeFt": 6.0, "x": 6.0, "predicted": 0.30, "observed": 0.30, "generic": 0.10, "equivalentFt": 6.0}
    return [dict(base, lake=f"R{i}", edgeFt=float(e), **{k: v(i) if callable(v) else v for k, v in gaps.items()}) for i in range(n) for e in (3, 6)]


def test_c1_alone_can_fail_it():
    """Rating off by 0.2 at 2 lakes in 12: 83% within tolerance, and still better than both guesses."""
    a = D.assess(rows_where(observed=lambda i: 0.5 if i < 2 else 0.3), CRIT)
    assert a["criteria"] == {"C1": False, "C1b": False, "C2": True, "C3": True} and a["verdict"] == "FAIL"


def test_c1_fails_it_even_when_too_few_pairs_could_miss():
    r = rows_where(12, predicted=0.05, observed=lambda i: 0.05 if i > 1 else 0.3, generic=0.6, equivalentFt=6.0)[:23]
    a = D.assess(r, CRIT)
    assert a["criteria"]["C1"] is False and a["criteria"]["C1b"] is None and a["verdict"] == "FAIL"


def test_both_minimums_are_needed():
    assert D.assess(rows_where(12)[:19], CRIT)["verdict"] == "INCONCLUSIVE"                     # 10 lakes, 19 pairs
    assert D.assess(rows_where(9) + rows_where(9), CRIT)["verdict"] == "INCONCLUSIVE"           # 36 pairs, 9 lakes
    assert D.assess(rows_where(10), CRIT)["verdict"] == "PASS_ALL"


def test_c2_alone_can_fail_it():
    """Every pair within 0.13, but 'a typical other lake' is closer."""
    a = D.assess(rows_where(observed=0.25, generic=0.24), CRIT)
    assert a["criteria"] == {"C1": True, "C1b": True, "C2": False, "C3": True} and a["verdict"] == "FAIL"
    a = D.assess(rows_where(predicted=0.12, observed=0.05, generic=0.5) , CRIT)
    assert a["criteria"]["C2"] is False and a["verdict"] == "FAIL"                              # here 'nothing is dry' is closer


def test_c3_alone_separates_the_two_passes():
    a = D.assess(rows_where(equivalentFt=6.6), CRIT)
    assert a["criteria"] == {"C1": True, "C1b": True, "C2": True, "C3": False} and a["verdict"] == "PASS_SHARE_ONLY"
    assert D.decide(rows_where(equivalentFt=6.6), {}, set(), CRIT)["verdict"] == "PASS_SHARE_ONLY"
    assert D.decide(rows_where(), {}, set(), CRIT)["verdict"] == "PASS_ALL"
    assert D.decide(rows_where(), {"sceneWater": rows_where(equivalentFt=6.6)}, set(), CRIT)["verdict"] == "PASS_SHARE_ONLY"


def test_too_many_flagged_lakes_block_a_pass_even_when_the_rest_pass():
    good = rows_where(20)
    assert D.decide(good, {}, {f"R{i}" for i in range(4)}, CRIT)["verdict"] == "PASS_ALL"       # exactly 20%
    d = D.decide(good, {}, {f"R{i}" for i in range(5)}, CRIT)
    assert d["verdict"] == "INCONCLUSIVE" and d["why"] == ["pool surface uncertain at too many lakes"]


def test_a_pass_that_rests_on_flagged_lakes_is_blocked():
    """20 lakes, 4 flagged and perfect (allowed). Without them 2 of 16 lakes miss, which is under 90%."""
    r = rows_where(20, observed=lambda i: 0.5 if i >= 18 else 0.3)
    assert D.assess(r, CRIT)["verdict"] == "PASS_ALL"
    d = D.decide(r, {}, {f"R{i}" for i in range(4)}, CRIT)
    assert d["verdict"] == "INCONCLUSIVE" and d["why"] == ["withoutFlaggedLakes: FAIL"]


def test_a_narrow_win_over_the_guesses_is_blocked():
    """All within tolerance and a lower average error, but only because of a few lakes."""
    r = rows_where(12, observed=lambda i: 0.30 if i < 3 else 0.22, generic=lambda i: 0.10 if i < 3 else 0.16)
    a = D.assess(r, CRIT)
    assert a["verdict"].startswith("PASS")
    d = D.decide(r, {}, set(), CRIT)
    assert d["verdict"] == "INCONCLUSIVE" and len(d["why"]) == 1 and "resamples" in d["why"][0]


def test_too_few_pairs_that_could_miss_block_a_pass():
    r = rows_where(12, predicted=lambda i: 0.3 if i < 3 else 0.1, observed=lambda i: 0.3 if i < 3 else 0.1, generic=0.2)
    d = D.decide(r, {}, set(), CRIT)
    assert d["verdict"] == "INCONCLUSIVE" and d["why"] == ["too few pairs where a miss is possible"]


def test_the_blind_gate_reads_counts_only():
    m, _ = world(lakes=9)
    assert D.enough(m, CRIT) == ["9 lakes, 10 needed"]
    assert D.enough(world(lakes=12)[0], CRIT) == []


def test_attribution():
    points = [{"lake": k, "edgeFt": 6, "oldGap": 0.2} for k in "ABC"]
    row = lambda k, gap: {"lake": k, "edgeFt": 6.0, "predicted": 0.3, "observed": 0.3 - gap}  # noqa: E731
    ask = lambda *g: D.attribute([row(k, x) for k, x in zip("ABC", g)], points, 0.13)["answer"]  # noqa: E731
    assert [ask(0.02, 0.05, 0.12), ask(0.2, 0.18, 0.12), ask(0.02, 0.05, 0.2), ask(0.02)] == ["MOSTLY_THE_METHOD", "NOT_THE_METHOD", "UNCLEAR", "UNCLEAR"]


# ---- the download gate (loopback server only)
HOST = P["source"]["hosts"][0]


def comment(body, issue=51):
    return lambda path: json.dumps({"issue_url": f"https://api.example.invalid/issues/{issue}", "body": body})


def test_nothing_is_downloaded_without_michaels_yes_and_a_registered_host(tmp_path, monkeypatch):
    ok = f"## Owner approval (Michael, 2027-01-02)\n{P['protocolId']}: {HOST}"
    for body, issue in ((f"{P['protocolId']} looks fine", 51), (ok.replace("## Owner approval (Michael", "## Question for Michael ("), 51), (ok.replace(HOST, "a host"), 51),
                        (ok.replace(P["protocolId"], "DEPTH-DATED-IMAGE-1"), 51), (ok, 53)):
        with pytest.raises(SystemExit, match="not an owner approval"):
            D.require_approval(P, "1", comment(body, issue))
    reg = tmp_path / "sources.json"
    monkeypatch.setattr(D, "REGISTRY", str(reg))
    for entry in ({"status": "ACTIVE", "hosts": ["example.org"]}, {"status": "RETIRED", "hosts": [HOST]}):
        reg.write_text(json.dumps({"sources": [entry]}))
        with pytest.raises(SystemExit, match="Register them first"):
            D.require_approval(P, "1", comment(ok))
    reg.write_text(json.dumps({"sources": [{"status": "ACTIVE", "hosts": [HOST]}]}))
    D.require_approval(P, "1", comment(ok))


def meter(tmp_path, ceiling=10 ** 9):
    return D.Meter(str(tmp_path / "bytes.json"), ceiling)


class Shop:
    """Two loopback servers. The first answers from `files` {path: bytes, or f(handler)}; anything that reaches the second is in `elsewhere`.
    `web()` is the real Web with the registered host's name; only the last step, the connection, goes to the first server instead."""

    def __init__(self, tmp_path):
        self.files, self.asked, self.elsewhere, self.tmp = {"/robots.txt": b""}, [], [], tmp_path
        self.servers = [self._start(self._answer), self._start(lambda h: (self.elsewhere.append(h.path), self.say(h, b"stolen")))]
        self.base, self.other = (f"http://127.0.0.1:{s.server_port}" for s in self.servers)

    @staticmethod
    def _start(answer):
        class H(http.server.BaseHTTPRequestHandler):
            do_GET = lambda self: answer(self)  # noqa: E731

            def log_message(self, *a):
                pass
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        return s

    @staticmethod
    def say(h, body, status=200, length=None, **headers):
        h.send_response(status)
        for k, v in headers.items():
            h.send_header(k.replace("_", "-"), v)
        h.send_header("Content-Length", str(len(body) if length is None else length))
        h.end_headers()
        h.wfile.write(body)
        h.close_connection = True

    @staticmethod
    def span(h):
        m = re.match(r"bytes=(\d+)-(\d+)", h.headers.get("Range", ""))
        return (int(m[1]), int(m[2]) + 1) if m else None

    def _answer(self, h):
        self.asked.append(h.path)
        got, span = self.files.get(h.path, self.files.get(h.path.split("?")[0])), self.span(h)
        if got is None:
            self.say(h, b"<Error/>", 404)
        elif callable(got):
            got(h)
        elif span:
            part = got[span[0]:span[1]]
            self.say(h, part, 206, Content_Range=f"bytes {span[0]}-{span[0] + len(part) - 1}/{len(got)}")
        else:
            self.say(h, got)

    def web(self, ceiling=10 ** 9):
        w = D.Web(P, meter(self.tmp, ceiling))
        real = w.open
        w.open = lambda req, timeout: real(urllib.request.Request(req.full_url.replace("https://" + HOST, self.base), headers=dict(req.header_items())), timeout=timeout)
        return w


@pytest.fixture
def shop(tmp_path, monkeypatch):
    monkeypatch.setattr(D.time, "sleep", lambda s: None)
    s = Shop(tmp_path)
    yield s
    for x in s.servers:
        x.shutdown()
        x.server_close()


URL = f"https://{HOST}/x.tif"
CALLS = {"list": lambda w: w.scenes("16SFC", "2024-05"), "description": lambda w: w.info("16SFC", "2024-05-02", "S2A_16SFC_20240502_0_L2A"),
         "image": lambda w: w.read(URL, "SCL", {"epsg": 32616, "west": 0, "north": 0, "rows": 1, "cols": 1})}


@pytest.mark.parametrize("kind", list(CALLS))
def test_every_kind_of_request_checks_the_host_list_and_robots_first(kind, shop, monkeypatch):
    shop.files["/robots.txt"] = b"User-agent: *\nDisallow: /"
    w = shop.web()
    with pytest.raises(SystemExit, match="NOT_RUN"):
        CALLS[kind](w)
    assert shop.asked == ["/robots.txt"]
    w.p = dict(w.p, hosts=[HOST])
    monkeypatch.setattr(w, "address", lambda *a: "https://example.com/x")
    for url in ("https://example.com/x.tif", URL.replace("https", "http")):
        with pytest.raises(SystemExit, match="not a registered host"):
            w.read(url, "SCL", {})
    if kind == "description":
        with pytest.raises(SystemExit, match="not a registered host"):
            CALLS[kind](w)
    assert shop.asked == ["/robots.txt"]


def test_a_missing_robots_file_allows_and_a_refused_or_broken_one_does_not(shop):
    for code, allowed in ((404, True), (401, False), (403, False), (429, False), (503, False)):
        shop.files["/robots.txt"] = lambda h, code=code: shop.say(h, b"", code)
        w = shop.web()
        if allowed:
            w.check(URL)
        else:
            with pytest.raises(SystemExit, match="NOT_RUN"):
                w.check(URL)
        w.meter.lock.close()
    shop.files["/robots.txt"] = lambda h: shop.say(h, b"User-agent: *\nDisa", length=500)       # cut off: the rules are not known
    with pytest.raises(SystemExit, match="NOT_RUN"):
        shop.web().check(URL)


def test_a_redirect_is_never_followed_on_any_request(shop):
    shop.files["/x.tif"] = lambda h: shop.say(h, b"", 302, Location=shop.other + h.path)
    w = shop.web()
    for kw in ({}, {"span": (0, 10)}, {"robots": True}):
        with pytest.raises(SystemExit, match="redirect"):
            w._send(URL, **kw)
    assert shop.elsewhere == []


def test_a_redirect_part_way_through_a_file_is_not_followed_either(shop):
    data = bytes(300_000)
    shop.files["/x.tif"] = lambda h: (shop.say(h, data[:65536], 206, Content_Range="bytes 0-65535/300000") if shop.span(h)[0] == 0
                                      else shop.say(h, b"", 302, Location=shop.other + h.path))
    remote = D.Pieces(shop.web(), URL)
    f = D.Cursor(remote)
    assert len(f.read(1000)) == 1000
    f.seek(200_000)
    assert f.read(1000) == b"" and isinstance(remote.fault, SystemExit) and "redirect" in str(remote.fault) and shop.elsewhere == []


def test_pieces_reads_like_a_file_and_never_asks_twice(shop):
    shop.files["/x.tif"] = data = bytes(range(256)) * 1200
    w = shop.web()
    remote = D.Pieces(w, URL)
    f = D.Cursor(remote)
    for at, n in ((0, 10), (60_000, 150_000), (307_100, 500), (60_000, 150_000), (5, 0)):
        f.seek(at)
        assert f.read(n) == data[at:at + n]
    assert w.meter.used == len(data) and remote.fault is None


@pytest.mark.parametrize("code", [401, 403, 429])
def test_a_refusal_stops_the_run_at_once(shop, code):
    shop.files["/x.tif"] = lambda h: shop.say(h, b"no", code)
    with pytest.raises(SystemExit, match=f"refused \\({code}\\)"):
        shop.web()._send(URL, span=(0, 10))


def test_a_server_that_ignores_the_range_stops_the_run(shop):
    shop.files["/x.tif"] = lambda h: shop.say(h, b"x" * 10)                                    # status 200: the start of the whole file, not the piece
    w = shop.web()
    with pytest.raises(SystemExit, match="parts of a file"):
        w._send(URL, span=(50, 10))
    assert w.meter.used == 10


def test_a_reply_longer_than_asked_stops_the_run(shop):
    shop.files["/x.tif"] = lambda h: shop.say(h, b"x" * 500, 206, Content_Range="bytes 0-499/900")
    w = shop.web()
    with pytest.raises(SystemExit, match="more than was asked"):
        w._send(URL, span=(0, 100))
    assert w.meter.used > 100


def test_a_short_or_wrong_piece_is_a_fault_not_data(shop):
    w = shop.web()
    for body, span in ((b"x" * 60, "bytes 0-59/900"), (b"x" * 100, "bytes 100-199/900"), (b"x" * 100, "nonsense")):
        shop.files["/x.tif"] = lambda h, body=body, span=span: shop.say(h, body, 206, Content_Range=span)
        with pytest.raises(OSError):
            w._send(URL, span=(0, 100))
    shop.files["/x.tif"] = b"y" * 60                                                            # a short last piece of a short file is whole
    assert w._send(URL, span=(0, 100)) == (b"y" * 60, 60)


def test_a_reply_that_never_says_its_length_is_not_trusted(shop):
    """Without a length or chunks, a reply that ends early looks the same as a whole one."""
    def silent(h):
        h.send_response(206)
        h.send_header("Content-Range", "bytes 0-99/900")
        h.end_headers()
        h.wfile.write(b"x" * 100)
        h.close_connection = True
    shop.files["/x.tif"], w = silent, shop.web()
    with pytest.raises(OSError):
        w._send(URL, span=(0, 100))
    assert w.meter.used == 100


# ---- the byte count
def test_the_byte_count_survives_restarts_and_stops_at_the_ceiling(shop, tmp_path):
    shop.files["/x.tif"] = b"x" * 900
    for run in range(3):                                                                        # three separate runs share one count
        w = shop.web(250)
        if run < 2:
            w._send(URL, span=(0, 100))
            assert w.meter.used == 100 * (run + 1)
        else:
            asked = len(shop.asked)
            with pytest.raises(SystemExit, match="nothing is scored.*new protocol id"):
                w._send(URL, span=(0, 100))
            assert w.meter.used == 200 and len(shop.asked) == asked
        with pytest.raises(SystemExit, match="another download"):
            meter(tmp_path)
        w.meter.lock.close()


def test_a_crash_can_only_make_the_byte_count_too_high(tmp_path):
    m = meter(tmp_path, 1000)
    m.take(600)                                                                                 # the process dies here, before the reply is counted
    m.lock.close()
    with pytest.raises(SystemExit, match="ceiling"):
        meter(tmp_path, 1000).take(600)


def test_a_reply_that_dies_part_way_stays_counted_in_full(shop):
    """What had arrived before the cut is not known, so the whole request stays on the count."""
    w, used = shop.web(), 0
    for sent in (0, 40_000, 65_535):
        shop.files["/x.tif"] = lambda h, sent=sent: shop.say(h, b"x" * sent, 206, length=65_536, Content_Range="bytes 0-65535/900000")
        with pytest.raises(OSError):
            w._send(URL, span=(0, 65_536))
        used += 65_536
        assert w.meter.used == used

    def chunked(h):
        h.protocol_version = "HTTP/1.1"
        h.send_response(200)
        h.send_header("Transfer-Encoding", "chunked")
        h.end_headers()
        h.wfile.write(b"64\r\n" + b"x" * 100 + b"\r\n" + (b"0\r\n\r\n" if whole else b""))
        h.close_connection = True
    shop.files["/x.tif"], whole = chunked, True
    assert w._send(URL) == b"x" * 100 and w.meter.used == used + 100
    whole = False
    with pytest.raises(OSError):
        w._send(URL)
    assert w.meter.used == used + 100 + P["source"]["replyLimitBytes"]


def test_a_read_that_raises_keeps_the_full_reservation(tmp_path, monkeypatch):
    class Dying:
        status, headers, url = 206, {"Content-Length": "65536", "Content-Range": "bytes 0-65535/900000"}, URL
        __enter__ = lambda self: self  # noqa: E731
        __exit__ = lambda self, *a: False  # noqa: E731

        def read(self, n):
            raise fault
    monkeypatch.setattr(D.time, "sleep", lambda s: None)
    w = D.Web(P, meter(tmp_path))
    w.open = lambda req, timeout: Dying()
    for n, fault in enumerate((TimeoutError("timed out"), ConnectionResetError(), http.client.IncompleteRead(b"x" * 9)), 1):
        with pytest.raises(OSError):
            w._send(URL, span=(0, 65_536))
        assert w.meter.used == n * 65_536


def test_error_pages_are_counted_too(shop):
    w = shop.web()
    shop.files["/x.tif"] = lambda h: shop.say(h, b"e" * 700, 500)
    with pytest.raises(urllib.error.HTTPError):
        w._send(URL)
    assert w.meter.used == 700
    shop.files["/x.tif"] = lambda h: shop.say(h, b"e" * 700, 500, length=900)
    with pytest.raises(urllib.error.HTTPError):
        w._send(URL)
    assert w.meter.used == 700 + P["source"]["replyLimitBytes"]


# ---- the bucket's lists and descriptions
MAY = "sentinel-s2-l2a-cogs/16/S/FC/2024/5/"


def page(names, prefix=MAY, more="false", root="ListBucketResult"):
    rows = "".join(f"<CommonPrefixes><Prefix>{prefix}{n}/</Prefix></CommonPrefixes>" for n in names)
    return f'<?xml version="1.0"?><{root} xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><Prefix>{prefix}</Prefix><IsTruncated>{more}</IsTruncated>{rows}</{root}>'.encode()


def test_the_scene_list_comes_from_the_bucket_and_must_be_complete(shop):
    w, names = shop.web(), ["S2A_16SFC_20240502_0_L2A", "S2B_16SFC_20240507_1_L2A"]
    shop.files["/"] = page(names)
    assert w.scenes("16SFC", "2024-05") == names and shop.asked[-1].endswith("prefix=" + MAY) and "delimiter=/" in shop.asked[-1]
    shop.files["/"] = page([])
    assert w.scenes("16SFC", "2024-05") == []
    shop.files["/"] = page([f"S2A_16SFC_20240502_{i}_L2A" for i in range(P["source"]["pageLimit"])])
    with pytest.raises(SystemExit, match="not complete"):
        w.scenes("16SFC", "2024-05")
    shop.files["/"] = page(names, more="true")
    with pytest.raises(SystemExit, match="not complete"):
        w.scenes("16SFC", "2024-05")
    for bad in (b"<html>busy</html>", b"not xml", page(names, prefix="other/"), page(names, root="Error"), lambda h: shop.say(h, b"", 503)):
        shop.files["/"] = bad
        with pytest.raises(SystemExit, match="nothing was skipped"):
            w.scenes("16SFC", "2024-05")


def test_a_scene_description_is_read_or_missing_and_never_guessed(shop):
    w, name = shop.web(), "S2A_16SFC_20240502_0_L2A"
    at = f"/{MAY}{name}/{name}.json"
    ask = lambda: w.info("16SFC", "2024-05-02", name)  # noqa: E731
    shop.files[at] = json.dumps({"properties": {"eo:cloud_cover": 12.5, "s2:processing_baseline": "05.10", "earthsearch:boa_offset_applied": True}}).encode()
    assert ask() == [12.5, "05.10", True]
    shop.files[at] = json.dumps({"properties": {"eo:cloud_cover": 0, "sentinel:processing_baseline": "02.08", "sentinel:boa_offset_applied": False}}).encode()
    assert ask() == [0.0, "02.08", False]
    shop.files[at] = json.dumps({"properties": {"eo:cloud_cover": 1}}).encode()
    assert ask() == [1.0, "0", None]                                                            # not said is recorded as not said
    shop.files[at] = json.dumps({"properties": {}}).encode()
    assert ask() is None
    del shop.files[at]
    assert ask() is None                                                                        # 404: this scene has no description
    for bad in (b"<html>", b"[]", lambda h: shop.say(h, b"", 500), lambda h: shop.say(h, b"{", length=50)):
        shop.files[at] = bad
        with pytest.raises(SystemExit, match="nothing was skipped"):
            ask()


# ---- tiles, image choice and joining
SQUARE = {"type": "Polygon", "coordinates": [[[-90.1, 35.0], [-90.0, 35.0], [-90.0, 35.1], [-90.1, 35.1], [-90.1, 35.0]]]}
LEVELS = {f"2024-05-{d:02d}": 100.0 for d in range(1, 32)} | {f"2024-07-{d:02d}": 97.0 for d in range(1, 32)}
ONE, TWO = {"edgesFt": [3], "zone": 15, "tiles": [["15SYV"]]}, {"edgesFt": [3], "zone": 15, "tiles": [["15SYV"], ["15SYU", "15RYU"]]}


def test_map_metres_and_tile_names():
    for lon, lat, zone, want in ((-86.2, 34.4, 16, (573531.0509, 3806798.665)), (-98.5, 38.9, 14, (543356.8718, 4305798.3708)), (-84.0, 34.2, 17, (223560.6149, 3788402.0561))):
        assert D.utm(lon, lat, zone) == pytest.approx(want, abs=0.001)
    assert [D.tile_name(16, e, k)[0] for e, k in ((5, 37), (6, 37), (5, 38), (6, 38))] == ["16SEC", "16SFC", "16SED", "16SFD"]     # Guntersville's four
    assert D.tile_name(10, 6, 42) == ["10SFH"]
    assert D.tile_name(16, 3, 35) == ["16RCA", "16SCA"]                                         # on the 32 degree line: both letters are looked for


def box(w, s, e, n):
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


def test_only_the_tiles_the_shoreline_needs():
    assert D.tiles_for(box(-86.3, 34.0, -86.2, 34.1), 3000) == {"zone": 16, "tiles": [["16SEC"]], "marginM": 3000}
    assert D.tiles_for(box(-86.3, 34.0, -85.6, 34.1), 3000)["tiles"] == [["16SEC"], ["16SFC"]]
    assert D.tiles_for(box(-86.3, 34.0, -86.2, 34.6), 3000)["tiles"] == [["16SED"], ["16SEC"]]
    near = D.tiles_for(box(-86.3, 34.0, -85.83, 34.1), 3000)                                    # ends about 1.8 km inside 16SEC's east edge
    assert near["tiles"] == [["16SEC"]] and 1000 < near["marginM"] < 3000                       # the margin alone never asks for a second tile
    assert D.tiles_for(box(-85.88, 34.0, -85.83, 34.1), 3000) == {"zone": 16, "tiles": [["16SFC"]], "marginM": 3000}     # both hold it: the one with more margin
    ell = {"type": "Polygon", "coordinates": [[[-86.3, 34.0], [-85.6, 34.0], [-85.6, 34.05], [-86.25, 34.05], [-86.25, 34.6], [-86.3, 34.6], [-86.3, 34.0]]]}
    assert D.tiles_for(ell, 3000)["tiles"] == [["16SED"], ["16SEC"], ["16SFC"]]                 # nothing of the lake is in the fourth
    many = {k: len(v["tiles"]) for s in P["sets"].values() for k, v in s["lakes"].items() if len(v["tiles"]) > 1}
    assert len(many) == 5 and set(many.values()) == {2}


def test_the_download_covers_the_widest_growth_check(lake, monkeypatch, tmp_path):
    assert [D.widest(P["sets"][s]) for s in ("counted", "seen")] == [4500, 9900]
    np, get = lake
    pads = []
    monkeypatch.setattr(D, "frame_of", lambda g, z, pad: (pads.append(pad), ({"epsg": 32600 + z, "west": 0, "north": 0, "rows": 9, "cols": 9}, []))[1])
    assert D.fetch_lake("X", SQUARE, LEVELS, 100.0, ONE, D.widest(P["sets"]["counted"]), P, FakeWeb([scene("0502")], np), str(tmp_path / "w"))["images"]
    assert pads == [4500]


def test_image_order_and_rules():
    rule, want = P["images"], D.wanted(LEVELS, 100.0, [3], P)
    assert min(want) == "2024-05-02" and max(want) == "2024-07-30" and want["2024-07-05"] == [3, 97.0]
    s = lambda sat, d, n=0, t="15SYV": f"S2{sat}_{t}_2024{d}_{n}_L2A"  # noqa: E731
    listed = {"15SYV": {s("A", "0520"): [5, "05.10", True], s("B", "0504"): [5, "05.10", True], s("A", "0502"): [20, "05.10", True], s("A", "0705"): [1, "05.10", True], s("A", "0506"): [61, "05.10", True],
                        s("A", "0705", 1): [1, "05.10", True]}}
    got, dropped = D.ranked(listed, want, ONE["tiles"], rule)
    assert [(c[0], c[3]) for c in got] == [(0, "S2B_20240504"), (0, "S2A_20240520"), (0, "S2A_20240502"), (3, "S2A_20240705")]
    assert dropped == [["2024-05-06", "S2A_20240506", "scene cloud 61.0%"]]


def test_one_version_per_tile_and_every_tile_from_one_satellite():
    want, s = D.wanted(LEVELS, 100.0, [3], P), lambda sat, d, n, t: f"S2{sat}_{t}_2024{d}_{n}_L2A"
    first = {s("A", "0504", 0, "15SYV"): [10, "05.10", True], s("A", "0504", 1, "15SYV"): [30, "04.00", True], s("A", "0504", 2, "15SYV"): [20, "05.10", True],
             s("A", "0509", 0, "15SYV"): [0, "05.10", True], s("A", "0514", 0, "15SYV"): [0, "05.10", True]}
    listed = {"15SYV": first, "15SYU": {s("A", "0504", 0, "15SYU"): [40, "05.10", True], s("B", "0509", 0, "15SYU"): [0, "05.10", True]}, "15RYU": {s("A", "0504", 0, "15RYU"): [0, "05.11", True]}}
    got, dropped = D.ranked(listed, want, TWO["tiles"], P["images"])
    # 4 May: the highest baseline in each place, all its scenes, highest number first. 9 May: two satellites, never mixed. 14 May: a tile is missing.
    assert [(c[3], c[1]) for c in got] == [("S2A_20240504", 7.5)]
    assert got[0][5] == [["15SYV", s("A", "0504", 2, "15SYV"), "05.10", True], ["15SYV", s("A", "0504", 0, "15SYV"), "05.10", True], ["15RYU", s("A", "0504", 0, "15RYU"), "05.11", True]]
    assert dropped == [["2024-05-09", "S2A_20240509", "no usable scene for tile 15SYU/15RYU"], ["2024-05-09", "S2B_20240509", "no usable scene for tile 15SYV"],
                       ["2024-05-14", "S2A_20240514", "no usable scene for tile 15SYU/15RYU"]]


def test_version_numbers_are_compared_as_numbers():
    want, s = D.wanted(LEVELS, 100.0, [3], P), lambda n: f"S2A_15SYV_20240504_{n}_L2A"
    order = lambda listed: [q[1] for q in D.ranked({"15SYV": listed}, want, ONE["tiles"], P["images"])[0][0][5]]  # noqa: E731
    assert order({s(n): [5, "05.10", True] for n in (9, 10, 2)}) == [s(10), s(9), s(2)]
    assert order({s(0): [5, "5.9", True], s(1): [5, "5.10", True]}) == [s(1)]


class FakeWeb:
    """cloudy, broken: dates (mmdd). read() gives scene class 5 (land) with both bands at 100, or class 9 (cloud)."""
    p, address = P["source"], D.Web.address

    def __init__(self, names, np, cloudy=(), broken=(), cloud=None):
        self.names, self.np, self.cloudy, self.broken, self.cloud, self.bands, self.lists, self.asked = names, np, cloudy, broken, cloud or {}, [], [], []

    def scenes(self, tile, month):
        self.lists.append((tile, month))
        return [n for n in self.names if f"_{tile}_{month.replace('-', '')}" in n]

    def info(self, tile, date, name):
        self.asked.append(name)
        return [self.cloud.get(name, int(date[8:])), "05.10", True]

    def read(self, url, band, frame):
        sid = url.split("/")[-2]
        day = sid.split("_")[2][4:]
        self.bands.append((sid, band))
        if day in self.broken:
            raise OSError("timeout")
        return self.np.full((frame["rows"], frame["cols"]), 100 if band != "SCL" else 9 if day in self.cloudy else 5, "uint16")


def scene(day, sat="A", tile="15SYV"):
    return f"S2{sat}_{tile}_2024{day}_0_L2A"


@pytest.fixture
def lake(monkeypatch, tmp_path):
    np = pytest.importorskip("numpy")
    monkeypatch.setattr(D, "outline_mask", lambda g, f: np.ones((f["rows"], f["cols"]), bool))
    monkeypatch.setattr(D, "frame_of", lambda g, z, pad: ({"epsg": 32600 + z, "west": 0, "north": 0, "rows": 9, "cols": 9}, []))
    return np, lambda w, folder, lake=ONE: D.fetch_lake("X", SQUARE, LEVELS, 100.0, lake, 0, P, w, str(tmp_path / folder))


def test_fetch_keeps_the_first_clear_images_and_stops_on_a_network_fault(lake):
    np, get = lake
    names = [scene(f"05{d:02d}") for d in range(2, 20)] + [scene("0705"), scene("0615")]
    w = FakeWeb(names, np, cloudy=("0503",))
    got = get(w, "one")
    assert [i["date"][5:] for i in got["images"]] == ["05-02", "05-04", "05-05", "05-06", "05-07", "05-08", "07-05"] and got["refused"] == [["S2A_20240503", 0, 0.0]]
    assert (scene("0503"), "B11") not in w.bands                                                # the water bands of a refused image are never read
    assert w.lists == [("15SYV", "2024-05"), ("15SYV", "2024-07")] and scene("0615") not in w.asked     # only months and days with a usable level
    w = FakeWeb(names, np, broken=("0504",))
    for _ in range(3):
        with pytest.raises(SystemExit, match="nothing was skipped"):
            get(w, "two")
    assert [b for b in w.bands if b[0] == scene("0502")] == [(scene("0502"), b) for b in ("SCL", "B11", "B03")]     # read once, not once per run
    assert len(w.lists) == 2                                                                    # so were the lists
    got = get(w, "two")
    assert got["refused"][0][:2] == ["S2A_20240504", 0] and "S2A_20240504" not in [i["id"] for i in got["images"]]


def test_two_satellites_on_one_date_give_one_image(lake):
    np, get = lake
    names = [scene("0502"), scene("0502", "C"), scene("0503", "B"), scene("0503", "C")]
    w = FakeWeb(names, np, cloud={scene("0503", "B"): 40})
    got = get(w, "one")
    assert [i["id"] for i in got["images"]] == ["S2A_20240502", "S2C_20240503"]                 # least cloud, then id; the second one is never read
    assert {b[0] for b in w.bands} == {scene("0502"), scene("0503", "C")}
    got = get(FakeWeb(names, np, cloudy=("0502",)), "two")
    assert [r[0] for r in got["refused"]] == ["S2A_20240502", "S2C_20240502"]                   # a refused one leaves the date open


def test_no_more_than_three_tries_per_wanted_image(lake):
    np, get = lake
    days = [f"05{d:02d}" for d in range(2, 31)] + [f"07{d:02d}" for d in range(2, 31)]
    w = FakeWeb([scene(d) for d in days], np, cloudy=days)
    got = get(w, "one")
    assert not got["images"] and [sum(r[1] == s for r in got["refused"]) for s in (0, 3)] == [18, 12] and len(w.bands) == 30


def test_scenes_that_cannot_be_used_are_recorded(lake, monkeypatch):
    np, get = lake
    stray = [scene("0508", tile="15SYU"), "S2A_15SYV_20240602_0_L2A"]                           # another tile, another month: listed where they don't belong
    w = FakeWeb([scene("0502"), scene("0504"), "S2A_15SYV_20240506_0_L2A_old", scene("0705"), scene("0709")], np, cloud={scene("0709"): 77})
    real = w.scenes
    monkeypatch.setattr(w, "scenes", lambda t, m: real(t, m) + (stray if m == "2024-05" else []))
    monkeypatch.setattr(w, "info", lambda t, d, n: None if n == scene("0504") else [w.cloud.get(n, 1.0), "05.10", True])
    got = get(w, "one")
    assert got["droppedDates"] == [["2024-07-09", "S2A_20240709", "scene cloud 77.0%"]]
    assert got["unusable"] == [scene("0504"), "S2A_15SYV_20240506_0_L2A_old", *stray] and [i["id"] for i in got["images"]] == ["S2A_20240502", "S2A_20240705"]


def test_a_restart_keeps_the_lists_and_every_saved_image(lake, tmp_path):
    np, get = lake
    names = [scene(f"05{d:02d}") for d in range(2, 9)]
    whole = get(FakeWeb(names, np, cloudy=("0503",)), "whole")
    with pytest.raises(SystemExit):
        get(FakeWeb(names, np, cloudy=("0503",), broken=("0506",)), "cut")
    w = FakeWeb([], np)                                                                         # a changed bucket must not change the choice
    again = get(w, "cut")
    assert {b[0] for b in w.bands} == {scene("0506"), scene("0507"), scene("0508")}
    plain = lambda got: ([{k: v for k, v in i.items() if k != "retrievedAt"} for i in got["images"]], got["refused"], got["sha256"])  # noqa: E731
    assert plain(again) == plain(whole)
    with open(tmp_path / "cut" / "S2A_20240502.npz", "ab") as fh:
        fh.write(b"x")
    with pytest.raises(SystemExit, match="changed since download"):
        get(w, "cut")


def test_a_stop_while_listing_goes_on_where_it_stopped(lake, monkeypatch):
    np, get = lake
    w = FakeWeb([scene("0502"), scene("0705")], np)
    real = w.scenes

    def flaky(tile, month):
        if month == "2024-07" and not flaky.up:
            raise SystemExit("no usable scene list; nothing was skipped")
        return real(tile, month)
    flaky.up = False
    monkeypatch.setattr(w, "scenes", flaky)
    with pytest.raises(SystemExit):
        get(w, "one")
    assert w.bands == []                                                                        # no image is chosen from half a list
    flaky.up = True
    assert len(get(w, "one")["images"]) == 2 and w.lists == [("15SYV", "2024-05"), ("15SYV", "2024-07")]


def test_two_tiles_are_joined_pixel_by_pixel(tmp_path):
    """Left tile has data in columns 0-5, right tile in 4-9: the overlap comes from the first, all three bands from the same tile."""
    np = pytest.importorskip("numpy")

    class Half(FakeWeb):
        def read(self, url, band, frame):
            west = "15SYV" in url
            a = np.full((4, 10), {"SCL": 6, "B11": 50, "B03": 900}[band] + (0 if west else {"SCL": -2, "B11": 2000, "B03": 0}[band]), "uint16")
            a[:, 6:] = 0 if west else a[:, 6:]
            a[:, :4] = a[:, :4] if west else 0
            return a
    parts, path = [["15SYV", scene("0504"), "05.10", True], ["15SYU", scene("0504", tile="15SYU"), "05.10", True]], str(tmp_path / "x.npz")
    got = D.one_image(Half([], np), "2024-05-04", parts, {}, np.ones((4, 10), bool), P["images"], path)
    with np.load(path) as z:
        assert z["scl"][0].tolist() == [6] * 6 + [4] * 4 and z["swir"][0].tolist() == [50] * 6 + [2050] * 4 and (z["green"] == 900).all()
    assert "sha256" in got
    assert D.one_image(Half([], np), "2024-05-04", parts[:1], {}, np.ones((4, 10), bool), P["images"], path) == {"refused": 0.6}


def test_two_parts_of_one_scene_add_up_and_a_repeat_changes_nothing(tmp_path):
    """One pass can arrive as two scenes of the same tile and date, each with part of the lake. A full repeat adds no pixel and only its classes are read."""
    np = pytest.importorskip("numpy")

    class Parts(FakeWeb):
        def read(self, url, band, frame):
            sid = url.split("/")[-2]
            self.bands.append((sid, band))
            a = np.full((4, 10), {"SCL": 5, "B11": 3000, "B03": 900}[band] + int(sid.split("_")[3]), "uint16")
            if band == "SCL":
                a[:] = 5
            a[:, slice(0, 6) if "_1_L2A" in sid else slice(6, 10) if "_0_L2A" in sid and split else slice(0, 0)] = 0
            return a
    name, path = lambda n: f"S2A_15SYV_20240504_{n}_L2A", str(tmp_path / "x.npz")  # noqa: E731
    parts = [["15SYV", name(n), "05.10", True] for n in (1, 0)]
    split, w = True, Parts([], np)
    got = D.one_image(w, "2024-05-04", parts, {}, np.ones((4, 10), bool), P["images"], path)
    with np.load(path) as z:
        assert (z["scl"] == 5).all() and z["swir"][0].tolist() == [3000] * 6 + [3001] * 4 and z["green"][0].tolist() == [900] * 6 + [901] * 4
    assert got["used"] == [name(1), name(0)]
    assert D.one_image(w, "2024-05-04", parts[:1], {}, np.ones((4, 10), bool), P["images"], path) == {"refused": 0.4}      # one part alone would be lost
    split, w = False, Parts([], np)
    got = D.one_image(w, "2024-05-04", [["15SYV", name(n), "05.10", True] for n in (3, 2)], {}, np.ones((4, 10), bool), P["images"], path)
    assert got["used"] == [name(3)] and [b for b in w.bands if b[0] == name(2)] == [(name(2), "SCL")]


def test_an_image_without_short_wave_infrared_is_refused_but_dark_water_is_not(tmp_path):
    np = pytest.importorskip("numpy")

    class Dark(FakeWeb):
        def read(self, url, band, frame):
            a = np.full((10, 100), {"SCL": 6, "B11": 0, "B03": 800}[band], "uint16")
            if band == "SCL":
                a[5:] = 5
            if band == "B11":
                a[5:, land:] = 3000
            return a
    args = ("2024-05-04", [["15SYV", scene("0504"), "05.10", True]], {}, np.ones((10, 100), bool), P["images"], str(tmp_path / "x.npz"))
    land = 0
    assert "sha256" in D.one_image(Dark([], np), *args)
    for land in (2, 100):                                                                       # 2% and all of the clear land at 0
        assert D.one_image(Dark([], np), *args) == {"refused": "short-wave infrared missing"}
    assert not D.no_swir({"scl": np.full((2, 2), 5), "swir": np.ones((2, 2))}, 0.01)            # 1 is a dark value, not a missing one
    assert D.no_swir({"scl": np.full((2, 2), 6), "swir": np.zeros((2, 2))}, 0.01)                # no clear land to judge by: refused


def test_the_whole_download_with_a_fake_network_feeds_the_measurement(tmp_path, monkeypatch, capsys, lake):
    np, _ = lake
    import protocol_run_ledger as PRL
    p = copy.deepcopy(P)
    for s in p["sets"].values():
        s["lakes"] = {"X|MS": ONE}
    issue, home = FakeIssue(), tmp_path / "home"
    home.mkdir()
    ledger = lambda out=None: PRL.Ledger(home, p["protocolId"], "0" * 64, [out] if out else [], result_steps=D.RESULT_STEPS, gh=issue)  # noqa: E731
    names = [scene(f"05{d:02d}") for d in range(2, 9)] + [scene("0705"), scene("0706")]
    for name, value in {"protocol": lambda: p, "require_approval": lambda p, c: None, "open_ledger": ledger, "Web": lambda p, m: FakeWeb(names, np),
                        "verified_inputs": lambda p, w: {"polygons": "", "levels:X|MS": ""}, "load_curves": lambda: {"X|MS": curve()},
                        "polygons": lambda path, lakes: {"X|MS": SQUARE}, "read_levels": lambda path, a, b: LEVELS}.items():
        monkeypatch.setattr(D, name, value)
    with pytest.raises(PRL.LedgerRefusal):
        D.fetch("seen", str(tmp_path / "img"), "1")                                             # not anchored on #51 yet
    issue.post(ledger().post_anchor_text())
    (tmp_path / "used" / "seen").mkdir(parents=True)
    with pytest.raises(SystemExit, match="must be new"):
        D.fetch("seen", str(tmp_path / "used"), "1")                                            # files of unknown origin could be taken for this download's
    assert not [e for e in ledger().entries() if e["step"] == D.FETCH["seen"]]                  # and the refusal claims nothing
    real, stops = D.fetch_lake, [SystemExit("the line went down")]
    monkeypatch.setattr(D, "fetch_lake", lambda *a: (_ for _ in ()).throw(stops.pop()) if stops else real(*a))
    with pytest.raises(SystemExit, match="line went down"):
        D.fetch("seen", str(tmp_path / "img"), "1")
    with pytest.raises(SystemExit, match="another folder"):
        D.fetch("seen", str(tmp_path / "second"), "1")                                          # begun once: no second choice of images elsewhere
    shutil.copytree(tmp_path / "img", tmp_path / "copy")
    with pytest.raises(SystemExit, match="another folder"):
        D.fetch("seen", str(tmp_path / "copy"), "1")                                            # nor in a copy, which could go its own way
    (tmp_path / "img").rename(tmp_path / "aside")
    with pytest.raises(SystemExit, match="emptied"):
        D.fetch("seen", str(tmp_path / "img"), "1")
    (tmp_path / "aside").rename(tmp_path / "img")
    D.fetch("seen", str(tmp_path / "img"), "1")                                                 # it goes on where it stopped
    assert capsys.readouterr().out.strip() == "X|MS {0: 6, 3: 2}"                              # counts only, never a share
    top = tmp_path / "img" / "seen"
    note = json.loads((top / "manifest.json").read_text())
    first = note["lakes"]["X|MS"]["images"][0]
    assert note["licence"] == P["source"]["licence"] and "Copernicus" in note["credit"] and re.match(r"20\d\d-\d\d-\d\dT", first["retrievedAt"])
    assert first["scenes"] == [{"folder": f"https://{HOST}/sentinel-s2-l2a-cogs/15/S/YV/2024/5/{scene('0502')}", "baseline": "05.10", "offsetApplied": True, "used": True}]
    assert (home / "_ledgers" / f"{P['protocolId']}.bytes.json.lock").exists()                  # the byte count sits beside the ledger, not in --images
    outline, imgs = D.load_images(str(top), note["lakes"]["X|MS"])
    assert outline.all() and len(imgs) == 8 and imgs[0]["scl"].shape == (9, 9)
    for folder in ("img", "another"):                                                           # per protocol, whatever the folder
        with pytest.raises(SystemExit, match="never fetched twice"):
            D.fetch("seen", str(tmp_path / folder), "1")
    with pytest.raises(PRL.LedgerRefusal):
        D.fetch("counted", str(tmp_path / "img"), "1")                                          # the development run comes first


# ---- reading image files
def test_a_failed_read_that_the_image_library_hides_is_never_returned_as_data(shop, monkeypatch):
    """A stand-in for rasterio whose read() swallows the failure and hands back zeros, as GDAL can."""
    np = pytest.importorskip("numpy")
    import types

    class Crs:
        to_epsg = staticmethod(lambda: 32615)

    class Src:
        crs, res, width, height, transform = Crs, (20, 20), 50, 50, types.SimpleNamespace(c=0, f=1000)
        __enter__ = lambda self: self  # noqa: E731
        __exit__ = lambda self, *a: False  # noqa: E731

        def __init__(self, opener):
            self.file = opener("scene.tif")

        def read(self, band, window):
            self.file.seek(200_000)
            self.file.read(10)
            return np.zeros((5, 5), "uint16")
    fake = types.ModuleType("rasterio")
    fake.open, fake.Env = lambda name, driver, opener, **kw: Src(opener if driver == "GTiff" else pytest.fail("any format may be opened")), lambda **kw: Src(lambda n: None)
    errors, windows = types.ModuleType("rasterio.errors"), types.ModuleType("rasterio.windows")
    errors.RasterioError, windows.Window = type("RasterioError", (Exception,), {}), lambda *a: a
    for name, m in (("rasterio", fake), ("rasterio.errors", errors), ("rasterio.windows", windows)):
        monkeypatch.setitem(sys.modules, name, m)
    frame, body = {"epsg": 32615, "west": 0, "north": 1000, "rows": 5, "cols": 5}, bytes(300_000)
    shop.files["/x.tif"] = body
    w = shop.web()
    assert w.read(URL, "SCL", frame).shape == (5, 5)
    for size in ((10, 10), (20, 10), (60, 60)):                                                 # a file on another pixel size is refused, not stretched
        monkeypatch.setattr(Src, "res", size)
        with pytest.raises(D.SceneMismatch):
            w.read(URL, "SCL", frame)
    monkeypatch.setattr(Src, "res", (20, 20))
    shop.files["/x.tif"] = lambda h: (shop.say(h, body[:65536], 206, Content_Range="bytes 0-65535/300000") if shop.span(h)[0] == 0 else shop.say(h, b"", 503))
    with pytest.raises(OSError):
        w.read(URL, "SCL", frame)


def tif(path, np, rasterio, size, metres, west=300000, north=3900000, copies=(), epsg=32615):
    from rasterio.transform import from_origin
    a = np.random.default_rng(1).integers(100, 60000, (size, size), dtype="uint16")
    with rasterio.open(path, "w", driver="GTiff", height=size, width=size, count=1, dtype="uint16", crs=f"EPSG:{epsg}", transform=from_origin(west, north, metres, metres),
                       tiled=True, blockxsize=256, blockysize=256) as d:
        d.write(a, 1)
        if copies:
            d.build_overviews(list(copies), rasterio.enums.Resampling.average)
    with open(path, "rb") as fh:
        return a, fh.read()


def test_the_frame_follows_the_20_m_grid():
    np = pytest.importorskip("numpy")
    f, pts = D.frame_of(SQUARE, 15, 200)
    assert f["west"] % 20 == 0 and f["north"] % 20 == 0 and len(pts) == 5
    pytest.importorskip("rasterio")
    mask = D.outline_mask(SQUARE, f)
    assert mask.shape == (f["rows"], f["cols"]) and not mask[:9].any() and np.flatnonzero(mask.any(0))[0] >= 9
    assert mask.sum() * 0.0004 == pytest.approx(D.outline_size(SQUARE)[0], rel=0.01)


def test_a_scene_is_cut_exactly_to_the_lake_frame_through_our_own_connection(tmp_path, shop):
    np, rasterio = pytest.importorskip("numpy"), pytest.importorskip("rasterio")
    a, shop.files["/x.tif"] = tif(str(tmp_path / "s.tif"), np, rasterio, 900, 20)
    w = shop.web()
    frame = {"epsg": 32615, "west": 300000 + 897 * 20, "north": 3900000 - 40, "cols": 5, "rows": 4}
    got = w.read(URL, "SCL", frame)
    assert (got[:, :3] == a[2:6, 897:]).all() and (got[:, 3:] == 0).all()                       # outside the tile is no data
    assert w.meter.used < len(shop.files["/x.tif"]) / 3                                         # only the pieces that were needed
    got = w.read(URL, "B11", dict(frame, west=300000 - 40, north=3900000 + 20))
    assert (got[1:, 2:] == a[:3, :3]).all() and not got[0].any() and not got[:, :2].any()
    assert not w.read(URL, "B11", dict(frame, west=100000)).any()                               # a tile that does not touch the frame
    for bad in ({"west": frame["west"] + 10}, {"epsg": 32616}):
        with pytest.raises(D.SceneMismatch):
            w.read(URL, "B11", dict(frame, **bad))
    whole = shop.files["/x.tif"]
    shop.files["/x.tif"] = lambda h: (shop.say(h, whole[:65536], 206, Content_Range=f"bytes 0-65535/{len(whole)}") if shop.span(h)[0] == 0
                                      else shop.say(h, b"", 302, Location=shop.other + "/x.tif"))
    with pytest.raises(SystemExit, match="redirect"):
        w.read(URL, "B11", dict(frame, north=3900000 - 600 * 20))
    shop.files["/x.tif"] = b"<html>Service unavailable</html>"
    with pytest.raises(OSError):
        w.read(URL, "B11", frame)
    assert shop.elsewhere == []


def test_green_is_read_from_the_files_own_half_size_copy(tmp_path, shop):
    np, rasterio = pytest.importorskip("numpy"), pytest.importorskip("rasterio")
    import rasterio.enums  # noqa: F401
    a, shop.files["/x.tif"] = tif(str(tmp_path / "g.tif"), np, rasterio, 1024, 10, copies=(2, 4))
    half = a.reshape(512, 2, 512, 2).mean((1, 3))
    frame = {"epsg": 32615, "west": 300000 + 100 * 20, "north": 3900000 - 200 * 20, "cols": 30, "rows": 20}
    w = shop.web()
    assert abs(w.read(URL, "B03", frame).astype(float) - half[200:220, 100:130]).max() <= 1
    _, shop.files["/x.tif"] = tif(str(tmp_path / "h.tif"), np, rasterio, 1024, 10)
    with pytest.raises(SystemExit, match="no half-size copy"):
        w.read(URL, "B03", frame)


def test_a_file_that_points_at_another_host_cannot_be_opened(tmp_path, shop):
    """A VRT is a small text file that tells GDAL to read other files, here on the second server."""
    np, rasterio = pytest.importorskip("numpy"), pytest.importorskip("rasterio")
    tif(str(tmp_path / "s.tif"), np, rasterio, 300, 20)
    shop.files["/x.tif"] = f"""<VRTDataset rasterXSize="300" rasterYSize="300"><SRS>EPSG:32615</SRS><GeoTransform>300000,20,0,3900000,0,-20</GeoTransform>
<VRTRasterBand dataType="UInt16" band="1"><SimpleSource><SourceFilename relativeToVRT="0">/vsicurl/{shop.other}/s.tif</SourceFilename><SourceBand>1</SourceBand>
</SimpleSource></VRTRasterBand></VRTDataset>""".encode()
    w = shop.web()
    for band in ("SCL", "B03"):
        with pytest.raises(OSError):
            w.read(URL, band, {"epsg": 32615, "west": 300000, "north": 3900000, "cols": 5, "rows": 4})
    assert shop.elsewhere == []


# ---- the recorded run, start to finish, on a fake lake set and a fake #51
class FakeIssue:
    def __init__(self):
        self.comments = []

    def post(self, body, *_):
        n = len(self.comments)
        t = f"2000-01-01T00:{n:02d}:00Z"
        self.comments.append({"id": n, "created_at": t, "updated_at": t, "body": body, "user": {"login": "x"}, "html_url": f"https://example.invalid/{n}"})

    def __call__(self, path):
        return json.dumps(self.comments)


@pytest.fixture
def run(tmp_path, monkeypatch):
    np = pytest.importorskip("numpy")
    import protocol_run_ledger as PRL
    p, issue = copy.deepcopy(P), FakeIssue()
    names = [f"L{i}" for i in range(12)]
    for s in p["sets"].values():
        s.update(lakes={k: {"edgesFt": [3, 6]} for k in names})
    p["sets"]["seen"]["missedPoints"] = [{"lake": k, "edgeFt": 6, "oldGap": 0.2} for k in names[:3]]
    area = [100 * (1 - 0.02 * (30 - i)) for i in range(41)]                                     # the bowl's own rating: 2% of the pool surface per ft
    curves = {k: {"elevFt": [70.0 + i for i in range(41)], "areaAc": area, "poolFt": 100.0} for k in names}
    proto, home, images = tmp_path / "p.json", tmp_path / "home", tmp_path / "images"
    proto.write_text(json.dumps(p))
    home.mkdir()
    for which in p["sets"]:
        lakes = {}
        for k in names:
            base = images / which / D.slug(k)
            base.mkdir(parents=True)
            np.savez(base / "outline.npz", outline=np.ones((121, 121), bool))
            made = [dict(bowl(z, np, seed=j), id=f"{st}-{j}", date="2024-05-01", level=z, step=st) for st, z, n in ((0, 100.0, 3), (3, 97.0, 2), (6, 92.0, 2)) for j in range(n)]
            for i in made:
                np.savez(base / (i["id"] + ".npz"), **{b: i.pop(b) for b in ("green", "swir", "scl")})
            lakes[k] = {"lake": k, "images": made, "sha256": {f.name: PRL.sha256_file(str(f)) for f in base.iterdir()}}
        (images / which / "manifest.json").write_text(json.dumps({"lakes": lakes}))
    ledger = lambda out=None: PRL.Ledger(home, p["protocolId"], PRL.sha256_file(str(proto)), [out] if out else [], result_steps=D.RESULT_STEPS, gh=issue)  # noqa: E731
    monkeypatch.setattr(D, "PROTOCOL_PATH", str(proto))
    monkeypatch.setattr(D, "open_ledger", ledger)
    monkeypatch.setattr(D, "load_curves", lambda: curves)
    monkeypatch.setattr(D, "typical", lambda lake, x: 0.3)
    level = tmp_path / "levels.csv"
    level.write_text("the registered input")
    monkeypatch.setattr(D, "input_files", lambda p, which: {"levels": (str(level), PRL.sha256_bytes(b"the registered input"))})
    monkeypatch.setattr(D, "rated_km2", lambda c: 3.1416 * 2500 * 0.0004)
    monkeypatch.setattr(D.SS, "post", issue.post)
    monkeypatch.setattr(D.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="", stderr=""))
    issue.post(ledger().post_anchor_text())
    for which in p["sets"]:
        D.close(ledger(), which, str(images / which / "manifest.json"))                         # as the download records it
    return lambda step, which, out: D.run_step(step, which, str(images), str(tmp_path / out)), tmp_path, issue


def test_the_counted_run_needs_the_seen_lakes_first_and_runs_once(run, monkeypatch):
    from protocol_run_ledger import LedgerRefusal
    go, folder, issue = run
    with pytest.raises(LedgerRefusal):
        go("evaluate", "counted", "early")
    go("seen-lakes", "seen", "seen")
    seen = json.loads((folder / "seen" / "result.json").read_text())
    assert seen["attribution"]["answer"] == "MOSTLY_THE_METHOD" and seen["countedRun"] == "GO"
    assert set(seen["rowsCheckRuns"]) == {"sceneWater", "pad3000m", "pad1500m", "pad4500m"}         # the counted run's own limits are exercised too
    go("evaluate", "counted", "first")
    res = json.loads((folder / "first" / "result.json").read_text())
    assert res["primary"]["verdict"] in D.PASSES and res["primary"]["pairs"] == 24 and res["validationStatusChange"] == "none"
    assert "predicted" not in (folder / "first" / "measurements.json").read_text()
    with pytest.raises(LedgerRefusal):
        go("evaluate", "counted", "second")
    assert [c["body"].split(":")[0] for c in issue.comments] == ["Run anchor", "Run start", "Run result", "Run start", "Run result"]


def test_every_registered_check_run_reaches_the_verdict(run, monkeypatch):
    """Spoil one re-measurement at a time: the pass must turn INCONCLUSIVE and name it."""
    go, folder, _ = run
    go("seen-lakes", "seen", "seen")
    p, curves, real = D.protocol(), D.load_curves(), D.measure_lake
    with open(folder / "images" / "counted" / "manifest.json", encoding="utf-8") as fh:
        note = json.load(fh)
    top = str(folder / "images" / "counted")
    for name, how, pad in (("sceneWater", "scl", 150), ("pad1500m", "mndwi", 75), ("pad4500m", "mndwi", 225)):
        def spoiled(outline, imgs, m, h, d, how=how, pad=pad):
            out = real(outline, imgs, m, h, d)
            if (h, d) == (how, pad):
                for s in out["steps"].values():
                    s["dry"] = 0.0
            return out
        monkeypatch.setattr(D, "measure_lake", spoiled)
        got = D.compare(p, "counted", D.measure_all(p, "counted", top, note), curves)["primary"]
        assert got["verdict"] == "INCONCLUSIVE" and [w.split(":")[0] for w in got["why"]] == [name]


def test_a_lake_whose_pool_area_is_far_off_the_rating_is_flagged(run, monkeypatch):
    go, folder, _ = run
    p, curves = D.protocol(), D.load_curves()
    lake = lambda km2: {"measured": True, "poolKm2": km2, "poolLevelFt": 100.0, "steps": {"6": {"levelFt": 92.0, "dry": 0.16, "images": 2}}}  # noqa: E731
    right = D.rated_km2(None)
    m = {k: {"L0": lake(right * 1.24), "L1": lake(right * 1.26), "L2": lake(right * 0.74)} for k in ("primary", "sceneWater", "pad1500m", "pad4500m")}
    assert D.compare(p, "counted", m, curves)["flaggedLakes"] == ["L1", "L2"]


def test_uncommitted_changes_stop_every_scored_step(run, monkeypatch):
    go, folder, _ = run
    monkeypatch.setattr(D.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=" M dated_image.py\n", stderr=""))
    with pytest.raises(SystemExit, match="not clean"):
        go("seen-lakes", "seen", "seen")


def test_only_the_images_this_protocol_downloaded_are_scored(run):
    go, folder, issue = run
    note = folder / "images" / "seen" / "manifest.json"
    note.write_text(note.read_text() + " ")
    with pytest.raises(SystemExit, match="not the images"):
        go("seen-lakes", "seen", "seen")
    assert len(issue.comments) == 1 and not (folder / "seen").exists()


def test_results_are_never_written_inside_the_repository(run, monkeypatch, tmp_path):
    go, folder, _ = run
    with pytest.raises(SystemExit, match="outside the repository"):
        D.run_step("seen-lakes", "seen", str(folder / "images"), os.path.join(D.REPO, "brains", "depth", "out"))
    (tmp_path / "link").symlink_to(D.REPO)
    with pytest.raises(SystemExit, match="outside the repository"):
        D.run_step("seen-lakes", "seen", str(folder / "images"), str(tmp_path / "link" / "out"))


def test_the_blind_gate_comes_before_any_rating(run, monkeypatch):
    go, folder, _ = run
    p, curves = D.protocol(), D.load_curves()
    one = {"measured": True, "poolKm2": 7.0, "poolLevelFt": 100.0, "steps": {"6": {"levelFt": 92.0, "dry": 0.9, "images": 2}}}
    m = {k: dict.fromkeys(list(curves)[:9], one) for k in ("primary", "sceneWater", "pad1500m", "pad4500m")}
    monkeypatch.setattr(D, "decide", lambda *a: pytest.fail("scored although the blind gate had failed"))
    got = D.compare(p, "counted", m, curves)["primary"]
    assert got == {"verdict": "INCONCLUSIVE", "why": ["9 pairs, 20 needed", "9 lakes, 10 needed"]}


def test_a_development_fault_is_counted_not_judged_and_stops_the_counted_run(run, monkeypatch):
    ok = {f"L{i}": {"measured": i < 3, "steps": {}} for i in range(6)}
    few = {f"L{i}": {"measured": i < 2, "steps": {}} for i in range(6)}
    assert D.faults({"primary": ok, "pad3000m": ok}, P) == []
    assert D.faults({"primary": few, "pad3000m": ok}, P) and D.faults({"primary": ok, "pad3000m": few}, P)
    go, folder, _ = run
    monkeypatch.setattr(D, "faults", lambda m, p: ["primary: 2 lakes measured, 3 needed"])
    go("seen-lakes", "seen", "seen")
    assert json.loads((folder / "seen" / "result.json").read_text())["countedRun"] == "STOP"
    with pytest.raises(SystemExit, match="new id"):
        go("evaluate", "counted", "first")
    monkeypatch.setattr(D, "require_approval", lambda p, c: None)
    with pytest.raises(SystemExit, match="new id"):
        D.fetch("counted", str(folder / "elsewhere"), "1")


def test_changed_code_cannot_run_the_counted_step(run, monkeypatch):
    go, folder, _ = run
    go("seen-lakes", "seen", "seen")
    changed = folder / "dated_image.py"
    with open(D.__file__, encoding="utf-8") as fh:
        changed.write_text(fh.read() + "\n# one more line\n")
    monkeypatch.setattr(D, "__file__", str(changed))
    with pytest.raises(SystemExit, match="the code changed"):
        go("evaluate", "counted", "first")
    assert not (folder / "first").exists()


def test_a_changed_input_file_stops_every_step(run, monkeypatch):
    go, folder, _ = run
    (folder / "levels.csv").write_text("something else")
    with pytest.raises(SystemExit, match="input hash differs"):
        go("seen-lakes", "seen", "seen")
    monkeypatch.setattr(D, "require_approval", lambda p, c: None)
    with pytest.raises(SystemExit, match="input hash differs"):
        D.fetch("seen", str(folder / "elsewhere"), "1")


def test_a_changed_image_file_stops_the_run_before_any_value(run):
    go, folder, issue = run
    with open(folder / "images" / "seen" / "L3" / "0-0.npz", "ab") as fh:
        fh.write(b"x")
    with pytest.raises(SystemExit, match="changed since download"):
        go("seen-lakes", "seen", "seen")
    assert not (folder / "seen" / "result.json").exists()


# ---- the frozen files
def test_the_approval_text_in_the_plan_is_what_the_tool_accepts(tmp_path, monkeypatch):
    with open(os.path.join(D.REPO, P["plan"]), encoding="utf-8") as fh:
        text = re.search(r"```\n(## Owner approval .*?)```", fh.read(), re.S)[1]
    (tmp_path / "s.json").write_text(json.dumps({"sources": [{"status": "ACTIVE", "hosts": P["source"]["hosts"]}]}))
    monkeypatch.setattr(D, "REGISTRY", str(tmp_path / "s.json"))
    D.require_approval(P, "1", comment(text))
    assert f"At most {P['source']['ceilingGB']} GB" in text


def test_the_marks_are_the_first_tests_marks_or_stricter():
    old = S.protocol()["criteria"]
    assert all(CRIT[k] == old[k] for k in ("toleranceAbs", "minShareWithin", "maxMaeFt", "minPairs")) and CRIT["minLakes"] >= old["minLakes"]


def test_counted_lakes_are_new_and_enough():
    counted, seen = P["sets"]["counted"], P["sets"]["seen"]
    assert not set(counted["lakes"]) & set(S.protocol()["lakes"]) and set(seen["lakes"]) <= set(S.protocol()["lakes"])
    past = P["selection"]["earlierSatelliteComparison"]["lakes"]
    assert len(past) == 11 and not set(counted["lakes"]) & set(past) and {"Patoka Lake|IN", "Brookville Lake|IN", "Cave Run Lake|KY"} <= set(past)
    assert counted["window"][0] > "2021-12-31" and len(counted["lakes"]) == 27 and sum(len(v["edgesFt"]) for v in counted["lakes"].values()) == 38
    assert set(counted["lakes"]) <= set(S.load_curves())


def test_the_stored_simulation_is_this_protocols():
    with open(os.path.join(os.path.dirname(D.PROTOCOL_PATH), P["simulation"]["record"]), encoding="utf-8") as fh:
        rec = json.load(fh)
    assert rec["protocol"] == P["protocolId"] and rec["runs"] == 500 and list(rec["table"]) == list(P["simulation"]["depths"])
    few = copy.deepcopy(P)
    few["simulation"]["errors"] = {"expected": P["simulation"]["errors"]["expected"]}
    few["simulation"]["depths"] = {k: v for k, v in P["simulation"]["depths"].items() if v["how"] == "swap" or v.get("by") in (1.0, 0.4) and "share" not in v}
    t = SIM.table(few, 15)["table"]
    passed = [t[k]["expected"]["PASS_ALL"] + t[k]["expected"]["PASS_SHARE_ONLY"] for k in t]
    assert len(passed) == 3 and passed[0] >= 0.8 and passed[1] == passed[2] == 0.0
