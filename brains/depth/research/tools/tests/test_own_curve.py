"""DEPTH-OWN-CURVE-1 on synthetic lakes. No real image is used and nothing leaves this machine."""
import copy
import json
import subprocess
import sys
import os

import pytest

from depth_research import dated_image as D
from depth_research import own_curve as O

sys.path.insert(0, os.path.join(D.REPO, "tools", "research"))
P = O.protocol()
M = P["measure"]


# ---- which images
def test_months_and_years_are_limited_and_images_spread_over_years():
    want = {f"{y}-{m:02d}-{d:02d}": [3, 97.0] for y, m, n in ((2019, 5, 3), (2019, 6, 9), (2020, 1, 5), (2021, 1, 1)) for d in range(1, n + 1)}
    got = O.best_months(want, {"monthsPerYear": 1, "yearsPerStep": 2})
    assert {d[:7] for d in got} == {"2019-06", "2020-01"}
    order = [[3, c, d, d, 97.0, []] for c, d in ((0.0, "2019-06-01"), (0.1, "2019-06-03"), (0.2, "2020-01-01"), (0.3, "2018-01-01"))]
    assert [c[2] for c in O.spread(order)] == ["2019-06-01", "2020-01-01", "2018-01-01", "2019-06-03"]


def test_a_counted_step_needs_calibration_steps_on_both_sides():
    p = {"calibrateFt": [1.5, 6, 12], "testFt": [3, 4.5, 8, 10], "selection": {"minStepDays": 2, "minStepYears": 2}}
    many, one_year = ["2019-01-01", "2020-01-01"], ["2019-01-01", "2019-01-02"]
    days = {0.0: many, 1.5: many, 3.0: many, 4.5: one_year, 6.0: many, 8.0: many, 10.0: many, 12.0: []}
    assert O.usable_steps(days, p) == ([1.5, 6.0], [3.0])
    assert O.usable_steps({**days, 12.0: many}, p) == ([1.5, 6.0, 12.0], [3.0, 8.0, 10.0])
    assert O.usable_steps({**days, 0.0: []}, p) == ([], [])


# ---- measurement
def bowl(down, np, seed=0, rate=0.02, haze=0, n=161):
    """Round lake, radius 60 px, that loses `rate` of its area per ft; open water at 60, mixed shore, bright land."""
    yy, xx = np.mgrid[:n, :n] - n // 2
    wet = yy ** 2 + xx ** 2 <= 3600 * (1 - rate * down)
    rng = np.random.default_rng(seed)
    noise = rng.integers(0, 60, (n, n))
    swir = np.where(wet, 60, 2500) + noise
    if haze:
        swir = swir + np.where(xx > 0, haze, 0)
    return {"green": np.where(wet, 700, 500).astype("uint16") + (haze and 2 * haze), "swir": swir.astype("uint16"), "scl": np.where(wet, 6, 5).astype("uint16")}


def shots(np, tests=((3.2, "2023"),), rate=0.02):
    out = []
    for step, downs in ((0, (0.1, -0.1, 0.0, 0.2)), (1.5, (1.4, 1.7)), (6, (5.8, 6.1)), (12, (11.9, 12.2))):
        out += [dict(bowl(d, np, seed=len(out) + j, rate=rate), id=f"c{step}-{j}", date=f"{2018 + j}-05-01", step=step, level=100 - d, down=d) for j, d in enumerate(downs)]
    return out + [dict(bowl(d, np, seed=90 + j, rate=rate), id=f"t{j}", date=f"{y}-07-01", step=min(P["testFt"], key=lambda s: abs(s - d))) for j, (d, y) in enumerate(tests)]


def disc(np, n=161):
    yy, xx = np.mgrid[:n, :n] - n // 2
    return yy ** 2 + xx ** 2 <= 2000


def test_the_level_of_an_image_is_read_on_the_lakes_own_curve():
    np = pytest.importorskip("numpy")
    m = O.measure_lake(disc(np), shots(np, ((3.2, "2023"), (4.4, "2024"), (8.3, "2023"), (10.1, "2024"))), M, 20)
    assert m["measured"] and not m["dropped"]
    for way in O.WAYS:
        assert [i["readFt"] for i in m["images"][way]] == pytest.approx([3.2, 4.4, 8.3, 10.1], abs=0.2)
        assert [i["dry"] for i in m["images"][way]] == pytest.approx([0.063, 0.087, 0.165, 0.201], abs=0.006)


def test_images_of_the_same_year_never_calibrate():
    np = pytest.importorskip("numpy")
    s = shots(np, ((3.2, "2018"),))
    read = lambda s: [i["readFt"] for i in O.measure_lake(disc(np), s, M, 20)["images"]["primary"]]  # noqa: E731
    before = read(s)
    assert before == pytest.approx([3.2], abs=0.3)                                              # one image per step is left, from 2019
    for i in s:
        if i["date"].startswith("2018") and i["step"] == 1.5:
            i.update(bowl(3.0, np))                                                             # a wrong image of the counted image's own year
    assert read(s) == before                                                                    # changes nothing for 2018
    assert read([dict(i, date="2023-07-01") if i["id"] == "t0" else i for i in s])[0] < 2.9     # it does count for an image of another year
    assert not O.measure_lake(disc(np), s, dict(M, minStepImages=2), 20)["measured"]            # and the number needed per step is obeyed


def test_counted_levels_never_reach_the_measurement():
    np = pytest.importorskip("numpy")
    raw = [{"id": "a", "step": 3, "level": 97.0, "date": "2020-01-01"}, {"id": "b", "step": 6, "level": 94.0, "date": "2020-01-01"}]
    a, b = O.blind(raw, P, 100.0)
    assert "level" not in a and "down" not in a and b["down"] == 6
    s = shots(np)
    assert O.measure_lake(disc(np), s, M, 20)["images"] == O.measure_lake(disc(np), copy.deepcopy(s), M, 20)["images"]
    assert "level" not in json.dumps(O.measure_lake(disc(np), s, M, 20))


def test_an_image_that_reads_two_depths_gets_no_claim_under_any_rule():
    np = pytest.importorskip("numpy")
    s = shots(np, ((3.2, "2023"), (3.3, "2024")))
    plain = O.measure_lake(disc(np), s, M, 20)
    tight = O.measure_lake(disc(np), s, dict(M, maxRampGapFt=-1), 20)                            # every image is over the limit
    assert len(plain["images"]["primary"]) == 2 and not plain["dropped"]
    assert not tight["measured"] and not any(tight["images"].values()) and all("dryness scales" in d[1] for d in tight["dropped"]) and len(tight["dropped"]) == 2
    assert tight["rampGap"] == plain["images"] and not any(plain["rampGap"].values())             # kept aside, to be reported


def test_what_the_ramp_gap_rule_hides_is_reported_beside_the_verdict(monkeypatch):
    monkeypatch.setattr(D, "typical", lambda lake, x: 0.045 * x)
    m, lv, pools = world()
    ref = {k: {"km2": 10.0, "from": "table"} for k in m}
    run = lambda m: O.compare(P, {str(d): m for d in (P["growPadM"], *P["variantPadsM"])}, lv, pools, ref)  # noqa: E731
    a = run(m)
    im = m["L0"]["images"]["primary"]
    m["L0"] = dict(m["L0"], images={w: im[1:] for w in O.WAYS}, rampGap={w: [dict(im[0], readFt=im[0]["readFt"] + (2 if w == "wideRamp" else 0))] for w in O.WAYS})
    b = run(m)
    assert a["withoutRampGapRule"]["primary"]["pairs"] == b["withoutRampGapRule"]["primary"]["pairs"] == 48 and len(b["rows"]) == 47
    assert b["withoutRampGapRule"]["wideRamp"]["maeFt"] == pytest.approx(2 / 4 / 12) and b["primary"]["verdict"] == "PASS"


def test_hazy_images_are_dropped():
    np = pytest.importorskip("numpy")
    s = shots(np, ((3.2, "2023"), (3.3, "2024")))
    s[-1].update(bowl(3.3, np, haze=600))
    m = O.measure_lake(disc(np), s, M, 20)
    assert [d[0] for d in m["dropped"]] == ["t1"] and "uneven" in m["dropped"][0][1] and len(m["images"]["primary"]) == 1


def test_cloud_and_missing_pool_images():
    np = pytest.importorskip("numpy")
    s = shots(np)
    s[-1]["scl"][:80] = 9
    m = O.measure_lake(disc(np), s, M, 20)
    assert not m["measured"] and m["dropped"][0][0] == "t0"
    assert O.measure_lake(disc(np), s[2:], M, 20)["why"] == "2 at-pool images"


def test_a_curve_needs_three_steps():
    np = pytest.importorskip("numpy")
    s = [i for i in shots(np) if i["step"] in (0, 6, 3)]
    assert not O.measure_lake(disc(np), s, M, 20)["measured"] and O.measure_lake(disc(np), s, dict(M, minSteps=2), 20)["measured"]


def test_a_shore_too_steep_to_read_gets_no_claim_under_any_rule():
    np = pytest.importorskip("numpy")
    m = O.measure_lake(disc(np), shots(np), dict(M, minRisePerFt=0.03), 20)                     # this bowl dries about 2% of its surface per foot
    assert not m["measured"] and not any(m["images"].values()) and "too steep" in m["dropped"][0][1]
    assert O.measure_lake(disc(np), shots(np), dict(M, minRisePerFt=0.01), 20)["measured"]


def test_one_smoky_image_marked_clear_does_not_lose_the_lake():
    np = pytest.importorskip("numpy")
    s = shots(np)
    s[0].update(swir=np.full((161, 161), 2200, "uint16"), green=np.full((161, 161), 1400, "uint16"), scl=np.full((161, 161), 5, "uint16"))
    m = O.measure_lake(disc(np), s, M, 20)
    assert m["measured"] and m["dropped"] == [["c0-0", "almost no water seen (cloud or smoke marked clear)"]]


def test_shrink_takes_one_pixel_off_every_side():
    np = pytest.importorskip("numpy")
    a = np.zeros((7, 7), bool)
    a[1:6, 1:6] = True
    assert O.shrink(a).sum() == 9 and O.shrink(np.ones((4, 4), bool)).sum() == 4


def test_the_bracket_starts_at_the_last_step_the_image_is_drier_than():
    assert [O.bracket(r) for r in ([0.05, 0.03, -0.03], [-0.01, -0.03, -0.1], [0.2, 0.15, 0.02], [0.02, 0.0, -0.08])] == [1, 0, 1, 0]


def test_the_bend_never_turns_down_and_depth_follows_it():
    pytest.importorskip("numpy")
    xs = [0, 1.5, 6, 12]
    assert O.bend(xs, [0.1 + 0.01 * x + 0.002 * x * x for x in xs]) == pytest.approx((0.01, 0.002))
    assert O.bend(xs, [0, 0.05, 0.1, 0.12])[1] == 0 and O.bend(xs, [0, 0.0, 0.1, 0.5])[0] == 0
    f = lambda x: 0.01 * x + 0.002 * x * x  # noqa: E731
    assert O.along(1.5, 6, (f(3) - f(1.5)) / (f(6) - f(1.5)), 0.01, 0.002) == pytest.approx(3)
    assert O.along(1.5, 6, 0.5, 0.01, 0) == 3.75 and O.along(1.5, 6, 0, 0.0, 0.0) == 1.5 and O.along(1.5, 6, 1, 0.01, 0.002) == pytest.approx(6)


def test_noise_outside_the_strip_does_not_move_the_depth():
    """Dry-looking specks on open water that no calibrated step ever dried (weed, boats) change the share but not the depth."""
    np = pytest.importorskip("numpy")
    s = shots(np)
    clean = O.measure_lake(disc(np), s, M, 20)["images"]["primary"][0]
    s[-1]["swir"][74:86, 74:86] = 2500
    dirty = O.measure_lake(disc(np), s, M, 20)["images"]["primary"][0]
    assert dirty["dry"] > clean["dry"] + 0.01 and dirty["readFt"] == pytest.approx(clean["readFt"], abs=0.05)


def test_partly_dry_shore_pixels_count_in_part():
    """A steep lake: a foot moves the shore by about a third of a pixel. Whole pixels can't follow that, part-dry pixels can."""
    np = pytest.importorskip("numpy")

    def steep(img, down):
        yy, xx = np.mgrid[:161, :161] - 80
        dry = np.clip(np.sqrt(yy ** 2 + xx ** 2) - (60.37 - 0.3 * down) + 0.5, 0, 1)
        return dict(img, swir=(60 + 1000 * dry).astype("uint16"), green=np.where(dry < 0.5, 1200, 500).astype("uint16"), scl=np.where(dry < 0.5, 6, 5).astype("uint16"))
    s = [steep(i, i.get("down", 3.2)) for i in shots(np)]
    assert O.measure_lake(disc(np), s, M, 20)["images"]["primary"][0]["readFt"] == pytest.approx(3.2, abs=0.3)


# ---- scoring
def world(read=lambda x, i: x, lakes=12, steps=(3.0, 4.5, 8.0, 10.0), seen=lambda x, i: x):
    """Lakes that lose 2.5% per ft; read(x, lake number) is the depth read, seen() the depth whose dry share the image shows."""
    line, ms, lv = [0.0, 1.5, 6.0, 12.0], {}, {}
    curve = [[x, 0.025 * x] for x in line]
    for i in range(lakes):
        k, im = f"L{i}", []
        lv[k] = {}
        for n, s in enumerate(steps):
            x = s + (0.3 if (i + n) % 2 else -0.3)
            d = f"2023-0{n + 1}-01"
            lv[k][d] = 100 - x
            im.append({"date": d, "step": s, "steps": line, "curve": curve, "rel": [0.025 * (seen(x, i) - c) for c in line], "dry": 0.025 * seen(x, i), "readFt": read(x, i)})
        ms[k] = {"measured": True, "images": {w: im for w in O.WAYS}, "poolKm2": 10.0}
    return ms, lv, dict.fromkeys(ms, 100.0)


@pytest.fixture
def judge(monkeypatch):
    monkeypatch.setattr(D, "typical", lambda lake, x: 0.045 * x)

    def go(checks=None, flagged=(), **k):
        m, lv, pools = world(**k)
        rows = O.join(m, lv, pools, "primary")
        return O.decide(rows, {"wideRamp": rows, "greenSwir": rows, "producerMap": rows, "pad1500m": rows, **(checks(rows) if checks else {})}, set(flagged), P["marks"])
    return go


def test_a_good_reading_passes_and_a_bad_one_fails(judge):
    ok = judge(read=lambda x, i: x + (0.3 if i % 2 else -0.3))
    assert ok["verdict"] == "PASS" and ok["feet"]["ft"] == pytest.approx(0.3) and ok["feet"]["wins"] == 1 and ok["pairs"] == 48
    bad = judge(read=lambda x, i: x + 0.51)
    assert bad["verdict"] == "FAIL" and not bad["criteria"]["C3"]


def test_guessing_the_middle_or_the_nearest_step_never_passes(judge):
    mid = judge(read=lambda x, i: 3.75 if x < 6 else 9.0)
    assert mid["verdict"] == "FAIL" and not mid["criteria"]["C4"]
    m, lv, pools = world(steps=(3.0,))
    r = O.join(m, lv, pools, "primary")[0]
    assert r["middleFt"] == 3.75 and r["nearestFt"] == 1.5 and r["x"] == pytest.approx(2.7) and r["predicted"] == pytest.approx(0.0675)


def test_the_share_marks_still_count(judge):
    assert judge(seen=lambda x, i: x + 6)["criteria"]["C1"] is False and judge(seen=lambda x, i: x + 6)["verdict"] == "FAIL"


def test_check_runs_can_only_take_a_pass_away(judge):
    off = lambda rows, by: [dict(r, equivalentFt=r["x"] + by) for r in rows]  # noqa: E731
    for k in O.SHARES_ONLY:                                                                     # judged on shares only, as registered
        assert judge(checks=lambda r: {k: off(r, 2)})["verdict"] == "PASS"
        assert judge(checks=lambda r: {k: [dict(q, observed=q["observed"] + 0.2) for q in r]})["verdict"] == "INCONCLUSIVE"
    for k in ("wideRamp", "pad1500m"):
        assert judge(checks=lambda r: {k: off(r, 2)})["verdict"] == "INCONCLUSIVE"
    assert judge(checks=lambda r: {"greenSwir": off(r, 0)}, read=lambda x, i: x + 2)["verdict"] == "FAIL"
    assert judge(flagged=[f"L{i}" for i in range(3)])["verdict"] == "INCONCLUSIVE"


def test_too_few_lakes_is_inconclusive(judge):
    assert judge(lakes=9)["verdict"] == "INCONCLUSIVE" and judge(steps=(3.0,))["verdict"] == "INCONCLUSIVE"
    m, *_ = world(lakes=9)
    assert O.enough(m, P["marks"]) == ["9 lakes, 10 needed"]


def test_a_step_the_curve_does_not_reach_past_is_not_counted_before_scoring():
    image = lambda step, steps: {"step": step, "steps": steps}  # noqa: E731
    m = {f"L{i}": {"measured": True, "images": {"primary": [image(3, [0, 1.5, 6]), image(8, [0, 1.5, 6])]}} for i in range(20)}
    assert O.enough(m, P["marks"]) == []
    assert O.enough(dict(list(m.items())[:19]), P["marks"]) == ["19 pairs, 20 needed"]          # the 8 ft images get no claim, so they do not help


def test_a_doubtful_pool_surface_flags_a_lake_with_a_table_and_drops_one_without(monkeypatch):
    monkeypatch.setattr(D, "typical", lambda lake, x: 0.045 * x)
    m, lv, pools = world(lakes=14)
    ms = {str(d): m for d in (P["growPadM"], *P["variantPadsM"])}
    area = lambda km2, f: {"km2": km2, "from": f}  # noqa: E731
    ref = {k: area(10.0, "table") for k in m}
    run = lambda **k: O.compare(P, ms, lv, pools, {**ref, **k})  # noqa: E731
    assert run()["primary"]["verdict"] == "PASS" and not run()["noClaimLakes"]
    a = run(L0=area(14.0, "outline"), L1=area(14.0, "table"))
    assert a["noClaimLakes"] == ["L0"] and a["flaggedLakes"] == ["L1"] and a["primary"]["verdict"] == "PASS"
    assert "L0" not in {q["lake"] for rows in (a["rows"], *a["rowsCheckRuns"].values()) for q in rows}
    assert run(**{f"L{i}": area(14.0, "table") for i in range(3)})["primary"]["verdict"] == "INCONCLUSIVE"
    assert run(**{f"L{i}": area(14.0, "outline") for i in range(5)})["primary"] == {"verdict": "INCONCLUSIVE", "why": ["9 lakes, 10 needed"]}


def test_the_pool_area_is_held_against_the_operators_table_where_it_is_sound():
    curve = {"poolFt": 100, "elevFt": [90, 100], "areaAc": [500.0, 1000.0]}                      # 4.05 km2 at pool
    assert O.pool_reference(curve, 5.0) == {"km2": 4.0, "from": "table"}
    assert O.pool_reference(curve, 0.01) == {"km2": 0.0, "from": "outline"} and O.pool_reference(None, 5.0) == {"km2": 5.0, "from": "outline"}


# ---- the download gate and the recorded run
def test_only_the_named_approval_opens_the_download():
    body = {"issue_url": "x/51", "body": "## Owner approval (Michael, x)\n" + P["source"]["hosts"][0]}
    n = P["source"]["approvalComment"]
    O.require_approval(P, str(n), lambda path: json.dumps(body))
    for comment, b in ((n + 1, body), (n, dict(body, body="Owner approval?")), (n, dict(body, issue_url="x/53")), (n, dict(body, body=body["body"][:32]))):
        with pytest.raises(SystemExit):
            O.require_approval(P, str(comment), lambda path, b=b: json.dumps(b))


class FakeIssue:
    def __init__(self):
        self.comments = []

    def post(self, body, *_):
        n = len(self.comments)
        t = f"2000-01-01T00:{n:02d}:00Z"
        self.comments.append({"id": n, "created_at": t, "updated_at": t, "body": body, "user": {"login": "x"}, "html_url": f"https://example.invalid/{n}"})

    def __call__(self, path):
        return json.dumps(self.comments)


def test_the_recorded_run_scores_once(tmp_path, monkeypatch):
    np = pytest.importorskip("numpy")
    import protocol_run_ledger as PRL
    p, issue, names = copy.deepcopy(P), FakeIssue(), [f"L{i}" for i in range(11)]
    p["lakes"] = {k: {"poolFt": 100.0, "poolArea": {"km2": 3.1416 * 3600 * 0.0004, "from": "table"}} for k in names}
    proto, home, images = tmp_path / "p.json", tmp_path / "home", tmp_path / "images"
    proto.write_text(json.dumps(p))
    home.mkdir()
    notes, days = {}, {}
    for k in names:
        base = images / "counted" / k
        base.mkdir(parents=True)
        np.savez(base / "outline.npz", outline=disc(np))
        made = shots(np, ((3.2, "2023"), (8.3, "2024")), rate=0.03)
        days[k] = {i["date"]: 100 - d for i, d in zip(made[-2:], (3.2, 8.3))}
        for i in made:
            i.pop("down", None)
            i.setdefault("level", days[k].get(i["date"]))
            np.savez(base / (i["id"] + ".npz"), **{b: i.pop(b) for b in ("green", "swir", "scl")})
        notes[k] = {"lake": k, "images": made, "sha256": {f.name: PRL.sha256_file(str(f)) for f in base.iterdir()}}
    manifest = images / "counted" / "manifest.json"
    manifest.write_text(json.dumps({"lakes": notes}))
    ledger = lambda out=None: PRL.Ledger(home, p["protocolId"], PRL.sha256_file(str(proto)), [out] if out else [], result_steps={"evaluate"}, gh=issue)  # noqa: E731
    monkeypatch.setattr(O, "PROTOCOL_PATH", str(proto))
    monkeypatch.setattr(O, "open_ledger", ledger)
    monkeypatch.setattr(O, "verified_inputs", lambda p: {"levels:" + k: str(proto) for k in names})
    monkeypatch.setattr(O, "read_levels", lambda path, *w: days["L0"])
    monkeypatch.setattr(D, "typical", lambda lake, x: 0.01 * x)
    monkeypatch.setattr(D.SS, "post", issue.post)
    monkeypatch.setattr(O.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout="", stderr=""))
    issue.post(ledger().post_anchor_text())
    with pytest.raises(SystemExit, match="not the images"):
        O.evaluate(str(images), str(tmp_path / "early"))
    D.close(ledger(), "counted", str(manifest))
    O.evaluate(str(images), str(tmp_path / "one"))
    res = json.loads((tmp_path / "one" / "result.json").read_text())
    assert res["primary"]["verdict"] == "PASS" and res["primary"]["pairs"] == 22 and not res["flaggedLakes"] and res["validationStatusChange"] == "none"
    with pytest.raises(PRL.LedgerRefusal):
        O.evaluate(str(images), str(tmp_path / "two"))
    assert [c["body"].split(":")[0] for c in issue.comments] == ["Run anchor", "Run start", "Run result"]


def test_other_code_is_refused():
    O.check_code(P)
    with pytest.raises(SystemExit, match="code differs"):
        O.check_code(dict(P, code=dict(P["code"], **{"dated_image.py": "0"})))


# ---- the registered plan
def test_the_marks_are_the_earlier_ones_or_stricter():
    old = D.protocol()["marks"]
    assert {k: P["marks"][k] for k in ("toleranceAbs", "minShareWithin", "maxMaeFt", "minPairs", "minLakes", "minBigPairs", "minBigLakes", "flagAreaDiff", "maxFlaggedLakeShare", "minResampleWins", "resamples")} \
        == {k: old[k] for k in ("toleranceAbs", "minShareWithin", "maxMaeFt", "minPairs", "minLakes", "minBigPairs", "minBigLakes", "flagAreaDiff", "maxFlaggedLakeShare", "minResampleWins", "resamples")}


def test_no_counted_lake_was_used_before():
    old = D.protocol()
    used = set(old["sets"]["counted"]["lakes"]) | set(old["sets"]["seen"]["lakes"]) | set(D.SS.protocol()["lakes"]) | set(old["selection"]["earlierSatelliteComparison"]["lakes"])
    assert not used & set(P["lakes"]) and not used & set(P["selection"]["levelFiles"]) and not set(P["lakes"]) & {*P["selection"]["heldBack"], *P["selection"]["movedToPractice"]}
    assert len(P["lakes"]) >= P["marks"]["minLakes"] and sum(len(v["testFt"]) for v in P["lakes"].values()) >= P["marks"]["minPairs"]


def test_the_stored_simulation_is_this_protocols():
    with open(os.path.join(D.HERE, "records", P["simulation"]["record"]), encoding="utf-8") as fh:
        s = json.load(fh)
    assert s["protocol"] == P["protocolId"] and set(s["table"]) == set(P["simulation"]["methods"])
    assert s["table"]["works"]["expected"]["PASS"] >= 0.8 and all(v["expected"]["PASS"] <= 0.05 for k, v in s["table"].items() if k.startswith("wrong"))
