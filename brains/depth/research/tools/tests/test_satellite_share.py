"""DEPTH-SAT-SHARE-1 arithmetic on synthetic lakes. No satellite or level file is read."""
import datetime as dt
import math

import pytest

from depth_research import satellite_share as S

CRIT = {"toleranceAbs": 0.13, "minShareWithin": 0.9, "maxMaeFt": 0.5, "minPairs": 20, "minLakes": 5}


def curve(pool=100.0, slope=5.0):
    e = [80.0 + i for i in range(31)]
    return {"elevFt": e, "areaAc": [100 + slope * (z - 80) for z in e], "poolFt": pool}


def levels(lo=88.0, hi=102.0, years=4):
    d0, n = dt.date(2000, 1, 1), 365 * years
    return {(d0 + dt.timedelta(i)).isoformat(): lo + (hi - lo) * ((i * 37) % 101) / 100 for i in range(n)}


def perfect_hist(c, lv):
    """A lake that is exactly its rating: the area wet at least v% of the time is A(level exceeded v% of the time)."""
    from depth_brain.rating import _interp
    zs = [80 + i * 0.05 for i in range(601)]
    ex = [S.exceedance(lv, z) for z in zs]
    wet = [_interp(c["elevFt"], c["areaAc"], max([z for z, e in zip(zs, ex) if e >= v], default=80.0)) for v in range(102)]
    return [0.0] + [wet[v] - wet[v + 1] for v in range(1, 100)] + [wet[100]]


def test_exceedance_weights_months_equally():
    lv = {f"2000-{m:02d}-01": 10.0 for m in range(1, 13)}
    lv.update({f"2000-01-{d:02d}": 0.0 for d in range(2, 31)})
    assert S.exceedance(lv, 5) == pytest.approx(100 * (11 + 1 / 30) / 12)
    with pytest.raises(ValueError):
        S.exceedance({"2000-01-01": 1.0}, 0)


def test_edges_need_a_level_record_that_reaches_them():
    rule = {"edgesFt": [1, 3, 30], "minPct": 5, "maxPct": 95, "minGapPct": 5}
    assert sorted(S.eligible_edges(levels(), 100.0, rule)) == [1, 3]
    assert S.eligible_edges(levels(hi=99.0), 100.0, rule) == {}


def test_observed_share():
    h = [0.0] * 101
    h[0], h[30], h[60], h[100] = 999, 10, 20, 70
    assert S.observed_share(h, 20, 50) == pytest.approx(0.10)
    assert S.observed_share(h, 20, 80) == pytest.approx(0.30)
    assert S.observed_share([5.0] + [0.0] * 100, 20, 50) is None


def test_equivalent_depth_inverts_the_rating_and_flags_the_floor():
    c = curve()
    assert S.equivalent_depth(c, 100.0, S.share_bounds(c, 100.0, 3.0)[0])[0] == pytest.approx(3.0, abs=0.011)
    assert S.equivalent_depth(c, 100.0, 0.99) == (20.0, True)
    assert S.equivalent_depth(c, 100.0, 0.0) == (0.0, False)


def world(wrong=1.0):
    curves = {f"L{i}": curve(slope=2.0 + 3 * i) for i in range(6)}
    lv = levels()
    rule = {"edgesFt": [1, 2, 3, 6, 10], "minPct": 5, "maxPct": 95, "minGapPct": 5}
    edges = {k: S.eligible_edges(lv, 100.0, rule) for k in curves}
    truth = {k: curve(slope=(2.0 + 3 * i) * wrong) for i, k in enumerate(curves)}
    return S.score({k: perfect_hist(truth[k], lv) for k in curves}, edges, curves)


def test_a_true_rating_passes_and_a_wrong_one_does_not():
    good = S.summarise(world(), CRIT)
    assert good["verdict"] == "PASS_ALL" and good["maeFt"] < 0.3 and good["lakes"] == 6
    assert S.summarise(world(wrong=0.05), CRIT)["verdict"] == "FAIL"


def test_too_little_data_never_passes():
    assert S.summarise([r for r in world() if r["lake"] in ("L1", "L2")], CRIT)["verdict"] == "INSUFFICIENT_DATA"


def test_protocol_is_internally_consistent():
    p = S.protocol()
    assert sum(len(v["edgesFt"]) for v in p["lakes"].values()) >= p["criteria"]["minPairs"] and len(p["lakes"]) >= p["criteria"]["minLakes"]
    assert set(p["sensitivity"]["longHistoryLakes"]) < set(p["lakes"])
    assert not set(p["excludedBeforeRun"]) & set(p["lakes"])
    assert p["criteria"]["toleranceAbs"] == 0.13 and math.isclose(p["criteria"]["maxMaeFt"], 0.5)


def test_growth_recovers_the_pool_surface_from_a_too_small_outline(tmp_path):
    """A round lake that is exactly its rating, outlined only around its deep middle, with a separate pond that must stay out."""
    np, rasterio = pytest.importorskip("numpy"), pytest.importorskip("rasterio")
    c, lv, n, px = curve(slope=20.0), levels(), 201, 0.00025
    yy, xx = np.mgrid[:n, :n] - 100
    rank = np.argsort(np.argsort((yy ** 2 + xx ** 2).ravel(), kind="stable")).reshape(n, n)
    a, per_acre = np.zeros((n, n), "uint8"), 40.0
    for i in range(600, -1, -1):                                                # from high, rarely wet ground down to the deep middle
        z = 80 + i * 0.05
        a[rank < per_acre * float(np.interp(z, c["elevFt"], c["areaAc"]))] = int(S.exceedance(lv, z))
    a[:3, :3] = 100
    path = str(tmp_path / "occ.tif")
    with rasterio.open(path, "w", driver="GTiff", height=n, width=n, count=1, dtype="uint8", crs="EPSG:4326",
                       transform=rasterio.transform.from_origin(-85, 35, px, px)) as d:
        d.write(a, 1)
    x, y, h = -85 + 100.5 * px, 35 - 100.5 * px, 15 * px
    outline = {"type": "Polygon", "coordinates": [[[x - h, y - h], [x + h, y - h], [x + h, y + h], [x - h, y + h], [x - h, y - h]]]}
    e0, ex = S.exceedance(lv, 100.0), S.exceedance(lv, 94.0)
    hist, km2 = S.pool_hist(path, outline, e0, 150)
    want = S.share_bounds(c, 100.0, 6.0)[0]
    assert S.observed_share(hist, e0, ex) == pytest.approx(want, abs=0.03)
    assert km2 == pytest.approx(500 * per_acre * (px * 111.195) ** 2 * math.cos(math.radians(35)), rel=0.03)
    assert S.observed_share(S.pool_hist(path, outline, 100.0, 150)[0], e0, ex) == pytest.approx(0.0)   # only the deepest part: nothing to see
