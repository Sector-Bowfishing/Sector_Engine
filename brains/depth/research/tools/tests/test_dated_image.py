"""DEPTH-DATED-IMAGE-1 on synthetic lakes. No image, level file or network is used."""
import copy
import http.server
import json
import os
import re
import subprocess
import sys
import threading
import urllib.error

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
    qa = np.where(wet, 1 << 7, 0) | (1 << 6)
    if cloud:
        qa[:cloud] = 1 << 3
        swir[:cloud] = 20000
    return {"green": green.astype("uint16"), "swir": swir.astype("uint16"), "qa": qa.astype("uint16")}


def scenes(np, low=94.0, **bad):
    out = [dict(bowl(100.0, np, seed=i), id=f"p{i}", date="2024-05-01", level=100.0, step=0) for i in range(4)]
    out += [dict(bowl(low, np, seed=9 + i), id=f"s{i}", date="2024-12-01", level=low, step=6) for i in range(3)]
    return out + ([dict(bowl(low, np, seed=99, **bad), id="bad", date="2024-12-09", level=low, step=6)] if bad else [])


@pytest.mark.parametrize("how", ["mndwi", "qa"])
def test_measurement_finds_the_true_dry_share_from_a_too_small_outline(how):
    np = pytest.importorskip("numpy")
    outline = np.zeros((121, 121), bool)
    outline[50:71, 50:71] = True
    m = D.measure_lake(outline, scenes(np), P["measure"], how, 60)
    assert m["measured"] and m["steps"]["6"]["dry"] == pytest.approx(0.12, abs=0.01) and m["steps"]["6"]["leafOffImages"] == 3
    assert m["poolKm2"] == pytest.approx(3.1416 * 2500 * 0.0009, rel=0.02)                      # the pond is not part of the lake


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
    assert D.decide(good, {"qaWater": bad}, set(), CRIT)["verdict"] == "INCONCLUSIVE"
    assert D.decide(good, {}, {"L0", "L1", "L2"}, CRIT)["verdict"] == "INCONCLUSIVE"
    assert D.decide(bad, {"qaWater": good}, {"L0", "L1", "L2"}, CRIT)["verdict"] == "FAIL"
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
    assert D.decide(rows_where(), {"qaWater": rows_where(equivalentFt=6.6)}, set(), CRIT)["verdict"] == "PASS_SHARE_ONLY"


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


# ---- the download gate and scene choice (fake network)
def comment(body, issue=51):
    return lambda path: json.dumps({"issue_url": f"https://api.example.invalid/issues/{issue}", "body": body})


def test_nothing_is_downloaded_without_michaels_yes_and_registered_hosts(tmp_path, monkeypatch):
    ok = "## Owner approval (Michael, 2027-01-02)\nDEPTH-DATED-IMAGE-1: " + " and ".join(P["source"]["hosts"])
    host_a, host_b = P["source"]["hosts"]
    for body, issue in (("DEPTH-DATED-IMAGE-1 looks fine", 51), (ok.replace("## Owner approval (Michael", "## Question for Michael ("), 51),
                        (ok.replace(host_a, "a host"), 51), (ok.replace(host_b, "a host"), 51), (ok.replace("DEPTH-DATED-IMAGE-1", "the test"), 51), ("## Owner approval (Michael, 2027-01-02)\nsomething else", 51), (ok, 53)):
        with pytest.raises(SystemExit, match="not an owner approval"):
            D.require_approval(P, "1", comment(body, issue))
    reg = tmp_path / "sources.json"
    monkeypatch.setattr(D, "REGISTRY", str(reg))
    reg.write_text(json.dumps({"sources": [{"status": "ACTIVE", "hosts": P["source"]["hosts"][:1]}]}))
    with pytest.raises(SystemExit, match="Register them first"):
        D.require_approval(P, "1", comment(ok))
    reg.write_text(json.dumps({"sources": [{"status": "ACTIVE", "hosts": P["source"]["hosts"]}]}))
    D.require_approval(P, "1", comment(ok))


class Reply:
    status, headers = 200, {}

    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        return self.body[:n] if n >= 0 else self.body


def meter(tmp_path, ceiling=10 ** 9):
    return D.Meter(str(tmp_path / "bytes.json"), ceiling)


def web(robots, monkeypatch, tmp_path):
    monkeypatch.setattr(D.time, "sleep", lambda s: None)
    w, sent = D.Web(P, meter(tmp_path)), []

    def opener(req, timeout):
        sent.append(req.full_url)
        if isinstance(robots, Exception):
            raise robots
        return Reply(robots(req.full_url) if callable(robots) else robots)
    w.open = opener
    return w, sent


def test_robots_and_the_host_list_come_first(monkeypatch, tmp_path):
    href = "https://landsateuwest.blob.core.windows.net/landsat-c2/x.TIF"
    w, sent = web(b"User-agent: *\nDisallow: /landsat-c2/", monkeypatch, tmp_path)
    with pytest.raises(SystemExit, match="NOT_RUN"):
        w.signed(href)
    assert sent == ["https://landsateuwest.blob.core.windows.net/robots.txt"]
    for url in ("https://example.com/x.TIF", href.replace("https", "http")):
        with pytest.raises(SystemExit, match="not a registered host"):
            w.check(url)
    w.meter.lock.close()
    for err, allowed in ((urllib.error.HTTPError(href, 404, "", {}, None), True), (urllib.error.HTTPError(href, 403, "", {}, None), False),
                         (urllib.error.HTTPError(href, 503, "", {}, None), False), (OSError("down"), False)):
        w, _ = web(err, monkeypatch, tmp_path)
        if allowed:
            w.check(href)
        else:
            with pytest.raises(SystemExit):
                w.check(href)
        w.meter.lock.close()


def test_an_error_page_instead_of_a_token_stops_the_run_and_blames_no_scene(monkeypatch, tmp_path):
    np = pytest.importorskip("numpy")
    href = "https://landsateuwest.blob.core.windows.net/x.TIF"
    for page in (b"<html>Service unavailable</html>", b"[]", b"{}", b"\xff\xfe"):
        w, _ = web(lambda url, page=page: page if "/token/" in url else b"", monkeypatch, tmp_path)
        with pytest.raises(SystemExit, match="nothing was skipped"):
            w.signed(href)
        w.search = lambda box, a, b: [item("b", "2024-07-05", href=href)] if a == "2024-07-01" else []
        monkeypatch.setattr(D, "frame_of", lambda g, e, pad: ({"epsg": e, "rows": 9, "cols": 9}, np.ones((9, 9), bool)))
        for _ in range(4):                                                                     # more often than a broken scene is retried
            with pytest.raises(SystemExit, match="nothing was skipped"):
                D.fetch_lake("X", SQUARE, LEVELS, 100.0, {"edgesFt": [3]}, 0, ("2024-04-01", "2024-09-30"), P, w, str(tmp_path / "lake"))
        g = json.loads((tmp_path / "lake" / "progress.json").read_text())
        assert g["done"] == {} and g["faults"] == {}
        w.meter.lock.close()


@pytest.fixture
def server(monkeypatch):
    """Two loopback servers: `files` serves bytes by range or redirects to `other`, which records every request that reaches it."""
    monkeypatch.setattr(D.time, "sleep", lambda s: None)
    files, hits, made = {}, [], []

    def start(redirect_to=None):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                name = self.path.split("?")[0]
                if redirect_to is None:
                    hits.append(self.path)
                elif "redirect" in name or files.get("redirect_from", 1 << 62) <= int(re.match(r"bytes=(\d+)", self.headers.get("Range", "bytes=0"))[1]):
                    self.send_response(302)
                    self.send_header("Location", redirect_to() + self.path)
                    self.end_headers()
                    return
                body, span = files.get(name, b"x" * 100), re.match(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))
                part = body[int(span[1]):int(span[2]) + 1] if span else body
                self.send_response(206 if span else 200)
                if span:
                    self.send_header("Content-Range", f"bytes {span[1]}-{int(span[1]) + len(part) - 1}/{len(body)}")
                self.send_header("Content-Length", str(len(part)))
                self.end_headers()
                self.wfile.write(part)

            def log_message(self, *a):
                pass
        made.append(http.server.ThreadingHTTPServer(("127.0.0.1", 0), H))
        threading.Thread(target=made[-1].serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{made[-1].server_port}"
    other = start()
    first = start(lambda: other)
    yield first, files, hits
    for s in made:
        s.shutdown()
        s.server_close()


def test_a_redirect_is_never_followed_on_any_request(server, tmp_path):
    base, _, hits = server
    w = D.Web(P, meter(tmp_path))
    for kw in ({}, {"span": (0, 10)}, {"robots": True}):
        with pytest.raises(SystemExit, match="redirect"):
            w._send(base + "/redirect.tif?sig=SECRET", **kw)
    assert hits == [] and w.meter.used == 0
    assert w._send(base + "/plain.tif", span=(0, 10)) == (b"x" * 10, 100) and w.meter.used == 10


def test_a_redirect_part_way_through_a_file_is_not_followed_either(server, tmp_path):
    base, files, hits = server
    files["/big"], files["redirect_from"] = bytes(300_000), 65536
    remote = D.Pieces(D.Web(P, meter(tmp_path)), base + "/big")
    f = D.Cursor(remote)
    assert len(f.read(1000)) == 1000
    f.seek(200_000)
    assert f.read(1000) == b"" and isinstance(remote.fault, SystemExit) and "redirect" in str(remote.fault) and hits == []


def test_pieces_reads_like_a_file_and_never_asks_twice(server, tmp_path):
    base, files, _ = server
    files["/big"] = data = bytes(range(256)) * 1200
    w = D.Web(P, meter(tmp_path))
    remote = D.Pieces(w, base + "/big")
    f = D.Cursor(remote)
    for at, n in ((0, 10), (60_000, 150_000), (307_100, 500), (60_000, 150_000), (5, 0)):
        f.seek(at)
        assert f.read(n) == data[at:at + n]
    assert w.meter.used == len(data) and remote.fault is None


def test_the_byte_count_survives_restarts_and_stops_at_the_ceiling(server, tmp_path):
    base, _, _ = server
    for run in range(3):                                                                        # three separate runs share one count
        w = D.Web(P, meter(tmp_path, 250))
        if run < 2:
            w._send(base + "/f", span=(0, 100))
            assert w.meter.used == 100 * (run + 1)
        else:
            with pytest.raises(SystemExit, match="ceiling"):
                w._send(base + "/f", span=(0, 100))
            assert w.meter.used == 200
        with pytest.raises(SystemExit, match="another download"):
            meter(tmp_path)
        w.meter.lock.close()


def test_a_crash_can_only_make_the_byte_count_too_high(tmp_path):
    m = meter(tmp_path, 1000)
    m.take(600)                                                                                 # the process dies here, before the reply is counted
    m.lock.close()
    with pytest.raises(SystemExit, match="ceiling"):
        meter(tmp_path, 1000).take(600)


SQUARE = {"type": "Polygon", "coordinates": [[[-90.1, 35.0], [-90.0, 35.0], [-90.0, 35.1], [-90.1, 35.1], [-90.1, 35.0]]]}


def item(sid, date, cloud=5, x0=-91.0, zone=32615, href=None, **kw):
    ring = [[x0, 34.0], [-89.0, 34.0], [-89.0, 36.0], [x0, 36.0], [x0, 34.0]]
    return {"id": sid, "geometry": {"type": "Polygon", "coordinates": [ring]}, "assets": {b: {"href": href or f"https://images.invalid/{sid}/{b}.TIF"} for b in P["source"]["bands"]},
            "properties": {"datetime": date + "T16:30:00Z", "platform": "landsat-8", "landsat:collection_category": "T1", "eo:cloud_cover": cloud, "proj:epsg": zone, **kw}}


LEVELS = {f"2024-05-{d:02d}": 100.0 for d in range(1, 32)} | {f"2024-07-{d:02d}": 97.0 for d in range(1, 32)}


def test_scene_order_and_rules():
    items = [item("late", "2024-05-20"), item("early", "2024-05-04"), item("cloudier", "2024-05-02", 20), item("low", "2024-07-05"), item("low", "2024-07-05"),
             item("too-cloudy", "2024-05-06", 61), item("no-level", "2024-06-15"), item("cut", "2024-05-08", x0=-90.05), item("old", "2024-05-09", platform="landsat-7"),
             item("tier2", "2024-05-10", **{"landsat:collection_category": "T2"}), item("other-zone", "2024-05-11", zone=32616)]
    order, zone = D.ranked(items, SQUARE, LEVELS, 100.0, [3], P)
    assert zone == 32615 and [(c[0], c[3]) for c in order] == [(0, "early"), (0, "late"), (0, "cloudier"), (3, "low")]
    assert D.quarters("2022-01-01", "2022-08-15") == [("2022-01-01", "2022-03-31"), ("2022-04-01", "2022-06-30"), ("2022-07-01", "2022-08-15")]


class FakeWeb:
    def __init__(self, items, np, cloudy=(), broken=()):
        self.items, self.np, self.cloudy, self.broken, self.bands = items, np, cloudy, broken, []

    def search(self, box, start, end):
        return [i for i in self.items if start <= i["properties"]["datetime"][:10] <= end]

    def read(self, href, band, frame):
        sid = href.split("/")[3]
        self.bands.append((sid, band))
        if sid in self.broken:
            raise OSError("timeout")
        a = self.np.full((frame["rows"], frame["cols"]), 1 << 6, "uint16")
        if sid in self.cloudy:
            a[:] = 1 << 3
        return a


def test_fetch_keeps_the_first_clear_scenes_and_stops_on_a_network_fault(tmp_path, monkeypatch):
    np = pytest.importorskip("numpy")
    monkeypatch.setattr(D, "frame_of", lambda g, e, pad: ({"epsg": e, "rows": 9, "cols": 9}, np.ones((9, 9), bool)))
    items = [item(f"a{d:02d}", f"2024-05-{d:02d}", cloud=d) for d in range(2, 20)] + [item("b", "2024-07-05")]
    args = ("X", SQUARE, LEVELS, 100.0, {"edgesFt": [3]}, 0, ("2024-04-01", "2024-09-30"), P)
    w = FakeWeb(items, np, cloudy=("a03",))
    got = D.fetch_lake(*args, w, str(tmp_path / "one"))
    assert [i["id"] for i in got["images"]] == ["a02", "a04", "a05", "a06", "a07", "a08", "b"] and got["refused"] == [["a03", 0, 0.0]]
    assert ("a03", "green") not in w.bands                                                      # the water bands of a refused scene are never read
    w = FakeWeb(items, np, broken=("a04",))
    for _ in range(3):
        with pytest.raises(SystemExit, match="nothing was skipped"):
            D.fetch_lake(*args, w, str(tmp_path / "two"))
    assert [b for b in w.bands if b[0] == "a02"] == [("a02", b) for b in P["source"]["bands"]]  # the saved scene was read once, not once per run
    got = D.fetch_lake(*args, w, str(tmp_path / "two"))
    assert got["refused"][0][:2] == ["a04", 0] and "a04" not in [i["id"] for i in got["images"]]


def test_a_restart_keeps_the_scene_list_and_every_saved_scene(tmp_path, monkeypatch):
    np = pytest.importorskip("numpy")
    monkeypatch.setattr(D, "frame_of", lambda g, e, pad: ({"epsg": e, "rows": 9, "cols": 9}, np.ones((9, 9), bool)))
    items = [item(f"a{d:02d}", f"2024-05-{d:02d}", cloud=d) for d in range(2, 9)]
    args = ("X", SQUARE, LEVELS, 100.0, {"edgesFt": [3]}, 0, ("2024-04-01", "2024-09-30"), P)
    whole = D.fetch_lake(*args, FakeWeb(items, np, cloudy=("a03",)), str(tmp_path / "whole"))
    with pytest.raises(SystemExit):
        D.fetch_lake(*args, FakeWeb(items, np, cloudy=("a03",), broken=("a06",)), str(tmp_path / "cut"))
    w = FakeWeb([], np)                                                                         # a changed catalogue must not change the choice
    again = D.fetch_lake(*args, w, str(tmp_path / "cut"))
    assert {b[0] for b in w.bands} == {"a06", "a07", "a08"}
    plain = lambda got: ([{k: v for k, v in i.items() if k != "retrievedAt"} for i in got["images"]], got["refused"], got["sha256"])  # noqa: E731
    assert plain(again) == plain(whole)
    with open(tmp_path / "cut" / "a02.npz", "ab") as fh:
        fh.write(b"x")
    with pytest.raises(SystemExit, match="changed since download"):
        D.fetch_lake(*args, w, str(tmp_path / "cut"))


def test_the_whole_download_with_a_fake_network_feeds_the_measurement(tmp_path, monkeypatch, capsys):
    np = pytest.importorskip("numpy")
    import protocol_run_ledger as PRL
    p = copy.deepcopy(P)
    for s in p["sets"].values():
        s["lakes"] = {"X|MS": {"edgesFt": [3]}}
    issue, home = FakeIssue(), tmp_path / "home"
    home.mkdir()
    ledger = lambda out=None: PRL.Ledger(home, p["protocolId"], "0" * 64, [out] if out else [], result_steps=D.RESULT_STEPS, gh=issue)  # noqa: E731
    items = [item(f"a{d:02d}", f"2024-05-{d:02d}", cloud=d) for d in range(2, 9)] + [item("b", "2024-07-05"), item("c", "2024-07-06")]
    items[0]["assets"]["green"]["href"] += "?sig=SECRET"
    for name, value in {"protocol": lambda: p, "require_approval": lambda p, c: None, "open_ledger": ledger, "Web": lambda p, m: FakeWeb(items, np),
                        "verified_inputs": lambda p, w: {"polygons": "", "levels:X|MS": ""}, "load_curves": lambda: {"X|MS": curve()},
                        "polygons": lambda path, lakes: {"X|MS": SQUARE}, "read_levels": lambda path, a, b: LEVELS,
                        "frame_of": lambda g, e, pad: ({"epsg": e, "rows": 9, "cols": 9}, np.ones((9, 9), bool))}.items():
        monkeypatch.setattr(D, name, value)
    with pytest.raises(PRL.LedgerRefusal):
        D.fetch("seen", str(tmp_path / "img"), "1")                                             # not anchored on #51 yet
    issue.post(ledger().post_anchor_text())
    D.fetch("seen", str(tmp_path / "img"), "1")
    assert capsys.readouterr().out.strip() == "X|MS {0: 6, 3: 2}"                              # counts only, never a share
    top = tmp_path / "img" / "seen"
    note = json.loads((top / "manifest.json").read_text())
    first = note["lakes"]["X|MS"]["images"][0]
    assert note["licence"] == P["source"]["licence"] and note["collection"] == "landsat-c2-l2" and re.match(r"20\d\d-\d\d-\d\dT", first["retrievedAt"])
    assert first["urls"] == {b: f"https://images.invalid/a02/{b}.TIF" for b in P["source"]["bands"]} and "SECRET" not in (top / "manifest.json").read_text()
    assert (home / "_ledgers" / "DEPTH-DATED-IMAGE-1.bytes.json.lock").exists()                 # the byte count sits beside the ledger, not in --images
    outline, imgs = D.load_images(str(top), note["lakes"]["X|MS"])
    assert outline.all() and len(imgs) == 8 and imgs[0]["qa"].shape == (9, 9)
    with pytest.raises(SystemExit, match="never fetched twice"):
        D.fetch("seen", str(tmp_path / "img"), "1")
    with pytest.raises(PRL.LedgerRefusal):
        D.fetch("counted", str(tmp_path / "img"), "1")                                          # the development run comes first


def test_the_frame_follows_the_landsat_grid():
    np = pytest.importorskip("numpy")
    pytest.importorskip("rasterio")
    f, mask = D.frame_of(SQUARE, 32615, 10)
    assert f["west"] % 30 == 15 and f["north"] % 30 == 15 and mask.shape == (f["rows"], f["cols"])
    assert not mask[:9].any() and mask.sum() * 0.0009 == pytest.approx(D.outline_size(SQUARE)[0], rel=0.01) and np.flatnonzero(mask.any(0))[0] >= 9


def test_a_scene_is_cut_exactly_to_the_lake_frame_through_our_own_connection(tmp_path, monkeypatch, server):
    np, rasterio = pytest.importorskip("numpy"), pytest.importorskip("rasterio")
    from rasterio.transform import from_origin
    base, files, hits = server
    a, path = np.random.default_rng(1).integers(100, 60000, (900, 900), dtype="uint16"), str(tmp_path / "s.tif")
    with rasterio.open(path, "w", driver="GTiff", height=900, width=900, count=1, dtype="uint16", crs="EPSG:32615", transform=from_origin(300015, 3900015, 30, 30),
                       tiled=True, blockxsize=256, blockysize=256) as d:
        d.write(a, 1)
    with open(path, "rb") as fh:
        files["/s.tif"] = fh.read()
    w = D.Web(P, meter(tmp_path))
    monkeypatch.setattr(w, "signed", lambda href: base + href + "?sig=SECRET")
    frame = {"epsg": 32615, "west": 300015 + 897 * 30, "north": 3900015 - 60, "cols": 5, "rows": 4}
    got = w.read("/s.tif", "green", frame)
    assert (got[:, :3] == a[2:6, 897:]).all() and (got[:, 3:] == 0).all()
    assert w.meter.used < len(files["/s.tif"]) / 3                                              # only the pieces that were needed
    assert (w.read("/s.tif", "qa_pixel", frame)[:, 3:] == 1).all()                              # outside the scene is fill, never clear
    for bad in ({"west": frame["west"] + 15}, {"epsg": 32616}):
        with pytest.raises(D.SceneMismatch):
            w.read("/s.tif", "green", dict(frame, **bad))
    for name, limit in (("/redirect.tif", 1 << 62), ("/s.tif", 65536)):                         # at the first request, then in the middle of the file
        files["redirect_from"] = limit
        with pytest.raises(SystemExit, match="redirect"):
            w.read(name, "green", dict(frame, north=3900015 - 600 * 30))
    assert hits == []
    files["/page.tif"] = b"<html>Service unavailable</html>"
    with pytest.raises(OSError):
        w.read("/page.tif", "green", frame)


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
                np.savez(base / (i["id"] + ".npz"), **{b: i.pop(b) for b in ("green", "swir", "qa")})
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
    monkeypatch.setattr(D, "rated_km2", lambda c: 3.1416 * 2500 * 0.0009)
    monkeypatch.setattr(D.SS, "post", issue.post)
    monkeypatch.setattr(D.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="", stderr=""))
    issue.post(ledger().post_anchor_text())
    return lambda step, which, out: D.run_step(step, which, str(images), str(tmp_path / out)), tmp_path, issue


def test_the_counted_run_needs_the_seen_lakes_first_and_runs_once(run, monkeypatch):
    from protocol_run_ledger import LedgerRefusal
    go, folder, issue = run
    with pytest.raises(LedgerRefusal):
        go("evaluate", "counted", "early")
    go("seen-lakes", "seen", "seen")
    seen = json.loads((folder / "seen" / "result.json").read_text())
    assert seen["attribution"]["answer"] == "MOSTLY_THE_METHOD" and seen["countedRun"] == "GO"
    assert set(seen["rowsCheckRuns"]) == {"qaWater", "pad100px", "pad50px", "pad150px"}         # the counted run's own limits are exercised too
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
    for name, how, pad in (("qaWater", "qa", 100), ("pad50px", "mndwi", 50), ("pad150px", "mndwi", 150)):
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
    m = {k: {"L0": lake(right * 1.24), "L1": lake(right * 1.26), "L2": lake(right * 0.74)} for k in ("primary", "qaWater", "pad50px", "pad150px")}
    assert D.compare(p, "counted", m, curves)["flaggedLakes"] == ["L1", "L2"]


def test_uncommitted_changes_stop_every_scored_step(run, monkeypatch):
    go, folder, _ = run
    monkeypatch.setattr(D.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=" M dated_image.py\n", stderr=""))
    with pytest.raises(SystemExit, match="not clean"):
        go("seen-lakes", "seen", "seen")


def test_the_blind_gate_comes_before_any_rating(run, monkeypatch):
    go, folder, _ = run
    p, curves = D.protocol(), D.load_curves()
    one = {"measured": True, "poolKm2": 7.0, "poolLevelFt": 100.0, "steps": {"6": {"levelFt": 92.0, "dry": 0.9, "images": 2}}}
    m = {k: dict.fromkeys(list(curves)[:9], one) for k in ("primary", "qaWater", "pad50px", "pad150px")}
    monkeypatch.setattr(D, "decide", lambda *a: pytest.fail("scored although the blind gate had failed"))
    got = D.compare(p, "counted", m, curves)["primary"]
    assert got == {"verdict": "INCONCLUSIVE", "why": ["9 pairs, 20 needed", "9 lakes, 10 needed"]}


def test_a_development_fault_is_counted_not_judged_and_stops_the_counted_run(run, monkeypatch):
    ok = {f"L{i}": {"measured": i < 3, "steps": {}} for i in range(6)}
    few = {f"L{i}": {"measured": i < 2, "steps": {}} for i in range(6)}
    assert D.faults({"primary": ok, "pad100px": ok}, P) == []
    assert D.faults({"primary": few, "pad100px": ok}, P) and D.faults({"primary": ok, "pad100px": few}, P)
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
