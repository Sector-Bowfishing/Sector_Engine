"""DEPTH-DATED-IMAGE-1 on synthetic lakes. No image, level file or network is used."""
import copy
import json
import os
import subprocess
import sys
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
    for body, issue in (("DEPTH-DATED-IMAGE-1 looks fine", 51), ("## Owner approval (Michael, 2027-01-02)\nsomething else", 51), (ok, 53)):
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
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.body


def web(robots, monkeypatch):
    monkeypatch.setattr(D.time, "sleep", lambda s: None)
    w, sent = D.Web(P), []

    def opener(req, timeout):
        sent.append(req.full_url)
        if isinstance(robots, Exception):
            raise robots
        return Reply(robots)
    w.open = opener
    return w, sent


def test_robots_and_the_host_list_come_first(monkeypatch):
    href = "https://landsateuwest.blob.core.windows.net/landsat-c2/x.TIF"
    w, sent = web(b"User-agent: *\nDisallow: /landsat-c2/", monkeypatch)
    with pytest.raises(SystemExit, match="NOT_RUN"):
        w.signed(href)
    assert sent == ["https://landsateuwest.blob.core.windows.net/robots.txt"]
    for url in ("https://example.com/x.TIF", href.replace("https", "http")):
        with pytest.raises(SystemExit, match="not a registered host"):
            w.check(url)
    for err, allowed in ((urllib.error.HTTPError(href, 404, "", {}, None), True), (urllib.error.HTTPError(href, 403, "", {}, None), False),
                         (urllib.error.HTTPError(href, 503, "", {}, None), False), (OSError("down"), False)):
        w, _ = web(err, monkeypatch)
        if allowed:
            w.check(href)
        else:
            with pytest.raises(SystemExit):
                w.check(href)


SQUARE = {"type": "Polygon", "coordinates": [[[-90.1, 35.0], [-90.0, 35.0], [-90.0, 35.1], [-90.1, 35.1], [-90.1, 35.0]]]}


def item(sid, date, cloud=5, x0=-91.0, zone=32615, **kw):
    ring = [[x0, 34.0], [-89.0, 34.0], [-89.0, 36.0], [x0, 36.0], [x0, 34.0]]
    return {"id": sid, "geometry": {"type": "Polygon", "coordinates": [ring]}, "assets": {},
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

    def read(self, it, band, frame):
        self.bands.append((it["id"], band))
        if it["id"] in self.broken:
            raise OSError("timeout")
        a = self.np.full((frame["rows"], frame["cols"]), 1 << 6, "uint16")
        if it["id"] in self.cloudy:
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
    got = D.fetch_lake(*args, w, str(tmp_path / "two"))
    assert got["refused"][0][:2] == ["a04", 0] and "a04" not in [i["id"] for i in got["images"]]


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
    for name, value in {"protocol": lambda: p, "require_approval": lambda p, c: None, "open_ledger": ledger, "Web": lambda p: FakeWeb(items, np),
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
    outline, imgs = D.load_images(str(top), json.loads((top / "manifest.json").read_text())["lakes"]["X|MS"])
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


def test_a_scene_is_cut_exactly_to_the_lake_frame(tmp_path, monkeypatch):
    np, rasterio = pytest.importorskip("numpy"), pytest.importorskip("rasterio")
    from rasterio.transform import from_origin
    a, path = np.arange(400, dtype="uint16").reshape(20, 20) + 100, str(tmp_path / "s.tif")
    with rasterio.open(path, "w", driver="GTiff", height=20, width=20, count=1, dtype="uint16", crs="EPSG:32615", transform=from_origin(300015, 3900015, 30, 30)) as d:
        d.write(a, 1)
    w = D.Web(P)
    monkeypatch.setattr(w, "signed", lambda href: path)
    it, frame = {"assets": {b: {"href": path} for b in ("green", "qa_pixel")}}, {"epsg": 32615, "west": 300015 + 17 * 30, "north": 3900015 - 60, "cols": 5, "rows": 4}
    got = w.read(it, "green", frame)
    assert (got[:, :3] == a[2:6, 17:20]).all() and (got[:, 3:] == 0).all()
    assert (w.read(it, "qa_pixel", frame)[:, 3:] == 1).all()                                    # outside the scene is fill, never clear
    for bad in ({"west": frame["west"] + 15}, {"epsg": 32616}):
        with pytest.raises(ValueError):
            w.read(it, "green", dict(frame, **bad))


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
        s.update(growPadPx=60, variantPadsPx=[], lakes={k: {"edgesFt": [3, 6]} for k in names})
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
    monkeypatch.setattr(D, "verified_inputs", lambda p, which: {})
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
    assert json.loads((folder / "seen" / "result.json").read_text())["attribution"]["answer"] == "MOSTLY_THE_METHOD"
    go("evaluate", "counted", "first")
    res = json.loads((folder / "first" / "result.json").read_text())
    assert res["primary"]["verdict"] in D.PASSES and res["primary"]["pairs"] == 24 and res["validationStatusChange"] == "none"
    assert "predicted" not in (folder / "first" / "measurements.json").read_text()
    with pytest.raises(LedgerRefusal):
        go("evaluate", "counted", "second")
    assert [c["body"].split(":")[0] for c in issue.comments] == ["Run anchor", "Run start", "Run result", "Run start", "Run result"]


def test_a_changed_image_file_stops_the_run_before_any_value(run):
    go, folder, issue = run
    with open(folder / "images" / "seen" / "L3" / "0-0.npz", "ab") as fh:
        fh.write(b"x")
    with pytest.raises(SystemExit, match="changed since download"):
        go("seen-lakes", "seen", "seen")
    assert not (folder / "seen" / "result.json").exists()


# ---- the frozen files
def test_the_marks_are_the_first_tests_marks_or_stricter():
    old = S.protocol()["criteria"]
    assert all(CRIT[k] == old[k] for k in ("toleranceAbs", "minShareWithin", "maxMaeFt", "minPairs")) and CRIT["minLakes"] >= old["minLakes"]


def test_counted_lakes_are_new_and_enough():
    counted, seen = P["sets"]["counted"], P["sets"]["seen"]
    assert not set(counted["lakes"]) & set(S.protocol()["lakes"]) and set(seen["lakes"]) <= set(S.protocol()["lakes"])
    assert counted["window"][0] > "2021-12-31" and len(counted["lakes"]) == 30 and sum(len(v["edgesFt"]) for v in counted["lakes"].values()) == 41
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
