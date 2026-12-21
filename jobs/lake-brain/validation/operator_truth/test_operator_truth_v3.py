"""Offline tests for lake-operator-truth-v3's fetch stage and the Mac mini slots (no network, no water-level values)."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "tools", "research"))
import mini_slots  # noqa: E402
import run_operator_truth_v3 as R3  # noqa: E402
CENSUS_DIR = "/Volumes/DevSSD/Research/SectorResearch/lake-brain/gauge-census/LGC-2026-12-01.1"   # local only; tests skip without it

ROBOTS_CWMS = (b"User-agent: *\nAllow: /cwms-data/\nDisallow: /cwms-data/auth/\nDisallow: /cwms-data/catalog/\n"
               b"Disallow: /cwms-data/timeseries/\n")
ROBOTS_USBR = b"User-agent: *\nDisallow: /rise/api\n"


class FakeNet:
    def __init__(self, responses):
        self.responses = responses          # url-prefix -> list of (status, body) served in order (last one repeats)
        self.calls = []

    def __call__(self, url, accept):
        self.calls.append(url)
        for prefix, seq in self.responses.items():
            if url.startswith(prefix):
                return seq.pop(0) if len(seq) > 1 else seq[0]
        return 404, b""


def transport(net):
    t = [0.0]
    slept = []

    def sleep(s):
        slept.append(s)
        t[0] += s
    tr = R3.Transport(raw_get=net, sleep=sleep, clock=lambda: t[0])
    return tr, slept


class TestProtocolConstants(unittest.TestCase):
    def test_lock_verifies(self):
        self.assertEqual(R3.verify_lock(), [])

    def test_lock_refuses_a_changed_protocol(self):
        with tempfile.TemporaryDirectory() as d:
            p, lk = os.path.join(d, "p.md"), os.path.join(d, "p.sha256")
            open(p, "w").write("x")
            open(lk, "w").write("0" * 64 + "  p.md\n")
            self.assertTrue(R3.verify_lock(p, lk))

    def test_window_is_the_registered_one(self):
        self.assertEqual((R3.NIGHTS[0], R3.NIGHTS[-1], len(R3.NIGHTS)), (dt.date(2026, 11, 25), dt.date(2026, 12, 15), 21))
        b, e = R3.fetch_range("America/Chicago")
        self.assertEqual((b.date(), e.date()), (dt.date(2026, 11, 19), dt.date(2026, 12, 16)))

    def test_result_steps_and_keys(self):
        self.assertEqual(R3.RESULT_STEPS, frozenset({"evaluate"}))
        self.assertEqual(R3.FETCH_KEYS, ("bound", "t1", "t2"))


class TestPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = R3.load_plan("bound")

    def test_no_same_series_and_value_first(self):
        for lake in self.plan["lakes"]:
            self.assertEqual(lake["series"][0]["role"], "value")
            for s in lake["series"][1:]:
                self.assertNotEqual(s["ref"].get("independence"), "SAME_SERIES")

    def test_frame_is_the_accepted_set(self):
        import build_sample_v2 as BS2
        n = len(self.plan["lakes"]) + len(self.plan["skipped"])
        self.assertEqual(n, len(BS2.load_accepted()))

    def test_unreadable_kinds_are_skipped_not_fetched(self):
        for lake in self.plan["lakes"]:
            for s in lake["series"]:
                if s["ref"]["kind"] not in R3.READABLE:
                    self.assertEqual(s.get("skip"), "NOT_EVALUABLE_READER")

    def test_unknown_key_refused(self):
        with self.assertRaises(SystemExit):
            R3.load_plan("t9")


class TestTransport(unittest.TestCase):
    def test_robots_disallow_means_no_request(self):
        net = FakeNet({"https://data.usbr.gov/robots.txt": [(200, ROBOTS_USBR)]})
        tr, _ = transport(net)
        with self.assertRaises(R3.RobotsDisallowed):
            tr.get("https://data.usbr.gov/rise/api/result?itemId=1")
        self.assertEqual(net.calls, ["https://data.usbr.gov/robots.txt"])

    def test_cwms_query_form_is_allowed_by_rfc9309_matching(self):
        net = FakeNet({"https://cwms-data.usace.army.mil/robots.txt": [(200, ROBOTS_CWMS)],
                       "https://cwms-data.usace.army.mil/cwms-data/timeseries?": [(200, b"{}")]})
        tr, _ = transport(net)
        self.assertEqual(tr.get("https://cwms-data.usace.army.mil/cwms-data/timeseries?office=LRH&name=x")[0], 200)
        with self.assertRaises(R3.RobotsDisallowed):
            tr.get("https://cwms-data.usace.army.mil/cwms-data/catalog/TIMESERIES?office=LRH")

    def test_unreachable_robots_disallows(self):
        net = FakeNet({"https://h.example/robots.txt": [(503, b"")]})
        tr, _ = transport(net)
        with self.assertRaises(R3.RobotsDisallowed):
            tr.get("https://h.example/x")

    def test_value_blind_retries(self):
        net = FakeNet({"https://w.example/robots.txt": [(404, b"")], "https://w.example/d": [(503, b""), (429, b""), (200, b"ok")]})
        tr, slept = transport(net)
        self.assertEqual(tr.get("https://w.example/d"), (200, b"ok"))
        self.assertIn(5, slept)
        self.assertIn(30, slept)
        self.assertEqual([x["attempt"] for x in tr.log if x["url"].endswith("/d")], [1, 2, 3])

    def test_gives_up_after_three_attempts(self):
        net = FakeNet({"https://w.example/robots.txt": [(404, b"")], "https://w.example/d": [(500, b"")]})
        tr, _ = transport(net)
        self.assertEqual(tr.get("https://w.example/d")[0], 500)
        self.assertEqual(len([c for c in net.calls if c.endswith("/d")]), R3.MAX_ATTEMPTS)

    def test_no_retry_on_404(self):
        net = FakeNet({"https://w.example/robots.txt": [(404, b"")], "https://w.example/d": [(404, b"")]})
        tr, _ = transport(net)
        self.assertEqual(tr.get("https://w.example/d")[0], 404)
        self.assertEqual(len([c for c in net.calls if c.endswith("/d")]), 1)

    def test_host_spacing(self):
        net = FakeNet({"https://w.example/robots.txt": [(404, b"")], "https://w.example/": [(200, b"x")]})
        tr, slept = transport(net)
        tr.get("https://w.example/a")
        tr.get("https://w.example/b")
        self.assertTrue(any(abs(s - R3.HOST_SPACING_S) < 1e-9 for s in slept))


class TestRobots(unittest.TestCase):
    def test_cwms_longest_match(self):
        r = R3.Robots(ROBOTS_CWMS.decode())
        self.assertTrue(r.can_fetch("https://cwms-data.usace.army.mil/cwms-data/timeseries?office=LRH&name=x"))
        self.assertFalse(r.can_fetch("https://cwms-data.usace.army.mil/cwms-data/timeseries/group?x=1"))
        self.assertFalse(r.can_fetch("https://cwms-data.usace.army.mil/cwms-data/catalog/TIMESERIES?office=LRH"))
        self.assertTrue(r.can_fetch("https://cwms-data.usace.army.mil/cwms-data/locations?office=LRH"))

    def test_usbr_rise_api_disallowed(self):
        self.assertFalse(R3.Robots(ROBOTS_USBR.decode()).can_fetch("https://data.usbr.gov/rise/api/result?itemId=1"))

    def test_wildcards_ties_and_agent_groups(self):
        r = R3.Robots("User-agent: other\nDisallow: /\n\nUser-agent: *\nDisallow: /*.json$\nAllow: /a\nDisallow: /a\n")
        self.assertFalse(r.can_fetch("https://h/x/y.json"))
        self.assertTrue(r.can_fetch("https://h/x/y.json?z=1"))
        self.assertTrue(r.can_fetch("https://h/a/b"))                 # Allow wins a tie
        mine = R3.Robots("User-agent: SectorLakeOperatorTruth\nDisallow: /p\n\nUser-agent: *\nDisallow: /\n")
        self.assertTrue(mine.can_fetch("https://h/q"))
        self.assertFalse(mine.can_fetch("https://h/p/1"))

    def test_403_robots_disallows_all(self):
        net = FakeNet({"https://h.example/robots.txt": [(403, b"")]})
        tr, _ = transport(net)
        with self.assertRaises(R3.RobotsDisallowed):
            tr.get("https://h.example/x")


class TestStore(unittest.TestCase):
    def test_write_once_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a", "b.json")
            R3.write_once(p, {"x": 1})
            with self.assertRaises(FileExistsError):
                R3.write_once(p, {"x": 2})
            self.assertEqual(json.load(open(p)), {"x": 1})

    def test_run_fetch_stores_raw_readings_without_offset_and_no_comparison(self):
        body = json.dumps({"value": {"timeSeries": [{"values": [{"value": [
            {"value": "100.00", "dateTime": "2026-11-26T05:45:00.000-00:00"}]}]}]}}).encode()
        net = FakeNet({"https://waterservices.usgs.gov/robots.txt": [(404, b"")], "https://waterservices.usgs.gov/nwis/iv/": [(200, body)],
                       "https://data.usbr.gov/robots.txt": [(200, ROBOTS_USBR)]})
        tr, _ = transport(net)
        plan = {"key": "bound", "skipped": [], "inputs": {}, "lakes": [{"lakeId": "Test Lake|XX", "timeZone": "America/Chicago", "series": [
            {"role": "value", "ref": {"kind": "usgs", "key": ["01", "62614"], "station": "01", "series": "62614", "offsetFt": 2.5}},
            {"role": "candidate", "ref": {"kind": "rise", "key": ["9"], "station": "9", "offsetFt": 0.0}},
            {"role": "candidate", "ref": {"kind": "tvaOperatingGuide", "key": ["K"]}, "skip": "NOT_EVALUABLE_READER"}]}]}
        with tempfile.TemporaryDirectory() as d:
            m = R3.run_fetch(plan, d, tr, [d])
            self.assertEqual(m["statusCounts"], {"OK": 1, "NOT_EVALUABLE_ROBOTS": 1, "NOT_EVALUABLE_READER": 1})
            rec = json.load(open(os.path.join(d, m["files"][0]["path"])))
            self.assertEqual(rec["readings"], [["2026-11-26T05:45:00Z", 100.0]])      # offset NOT applied
            self.assertEqual(rec["ref"]["offsetFt"], 2.5)                               # recorded for the evaluation
            for f in m["files"]:                                                        # the manifest holds no comparison or metric
                self.assertEqual(set(f), {"lakeId", "role", "series", "status", "path", "sha256"})


class TestMiniSlots(unittest.TestCase):
    def test_two_slots_then_queue(self):
        with tempfile.TemporaryDirectory() as d:
            a = mini_slots.try_slot("a", d)
            b = mini_slots.try_slot("b", d)
            self.assertIsNotNone(a)
            self.assertIsNotNone(b)
            self.assertIsNone(mini_slots.try_slot("c", d))
            self.assertEqual(sorted(h["job"] for h in mini_slots.holders(d)), ["a", "b"])
            with self.assertRaises(mini_slots.SlotTimeout):
                with mini_slots.slot("c", d, poll_s=0.01, timeout_s=0.05):
                    pass
            mini_slots.release(a[1])
            with mini_slots.slot("c", d, poll_s=0.01, timeout_s=1) as idx:
                self.assertEqual(idx, a[0])
            mini_slots.release(b[1])
            self.assertEqual(mini_slots.holders(d), [None, None])

    def test_disk_floor(self):
        with tempfile.TemporaryDirectory() as d:
            ok, free = mini_slots.disk_ok([d], floor=1)
            self.assertTrue(ok)
            ok, _ = mini_slots.disk_ok([d], floor=free[d] + 1)
            self.assertFalse(ok)
            past = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=1)
            with self.assertRaises(TimeoutError):
                mini_slots.wait_for_disk([d], floor=free[d] * 10 + 1, recheck_s=0, deadline=past)



class TestAdapterT1(unittest.TestCase):
    """adapt_tables_v3: datum parsing (D4), series refs (D5) and the t1 fetch plan; offline, synthetic rows only."""

    def setUp(self):
        import adapt_tables_v3 as A
        self.A = A

    def test_datum_stage_altitude_is_not_a_cross_datum_constant(self):
        d = self.A.datum_of("00065", "local gage datum = 660 ft above NAVD88, +/-4.6 ft")
        self.assertEqual((d["datum"], d["stageDatumAltitudeFt"], d["stageDatumAccuracyFt"], d["datumConstantFt"]), ("NAVD88", 660.0, 4.6, None))

    def test_datum_zero_gauge(self):
        d = self.A.datum_of("30207", "gage datum 0 ft above NGVD29, +/-0.01 ft (reads as NGVD29)")
        self.assertEqual((d["datum"], d["stageDatumAltitudeFt"], d["datumConstantFt"]), ("NGVD29", 0.0, None))

    def test_navd88_stage_on_ngvd29_lake_fails_d4(self):
        import build_sample_v3 as BS3
        row = {"lakeId": "L|XX", "ref": {"kind": "usgs", "key": ["1", "00065"]}, "sessionOnLake": "ON_LAKE", "sessionIndependence": "independent",
               "censusClass": "POOL", "censusTier": "INDEPENDENT_AGENCY", "equalsBound": False, "cadence": "SUB_DAILY", "historyCovers": True,
               "robotsOk": True, "readerAvailable": True, **self.A.datum_of("00065", "local gage datum = 660 ft above NAVD88, +/-0.01 ft")}
        st, why = BS3.screen(row, "NGVD29", True, "CWMS")
        self.assertEqual(st, "REPORT_ONLY")
        self.assertTrue(any(w.startswith("D4 datum NAVD88 vs value NGVD29") for w in why))
        self.assertEqual(BS3.screen(row, "NAVD88", True, "CWMS")[0], "VERDICT_CANDIDATE")

    def test_robots_status_parsing(self):
        ok = self.A.robots_ok
        self.assertTrue(ok("waterservices.usgs.gov robots.txt HTTP_404_ALLOW_ALL at 2026-12-16T23:15:09+00:00: /nwis/site/ allowed"))
        self.assertFalse(ok("waterservices.usgs.gov robots.txt PARSED: /nwis/site/ disallowed"))
        self.assertIsNone(ok("waterservices.usgs.gov robots.txt PARSED: /nwis/site/ allowed"))   # site path only: iv/dv unknown
        self.assertIsNone(ok(""))

    def test_datum_00062_reads_in_site_datum_without_constant(self):
        d = self.A.datum_of("00062", "local gage datum = 1400 ft above NGVD29, +/-10 ft")
        self.assertEqual((d["datum"], d["datumConstantFt"]), ("NGVD29", None))

    def test_datum_parameter_definition_and_unknown(self):
        self.assertEqual(self.A.datum_of("62614", "NGVD29 (parameter definition)")["datum"], "NGVD29")
        self.assertIsNone(self.A.datum_of("00065", "local gage datum; datum elevation not published in NWIS")["datum"])
        self.assertIsNone(self.A.datum_of("00065", "")["datum"])

    def test_refs_by_cadence(self):
        base = {"usgs_site_no": "0234296910", "param_cd": "00065"}
        r, ok = self.A.ref_of(dict(base, cadence="SUB_DAILY"))
        self.assertEqual((r["kind"], r["station"], r["series"], ok), ("usgs", "0234296910", "00065", True))
        r, ok = self.A.ref_of(dict(base, cadence="DAILY"))
        self.assertEqual((r["kind"], r["site"], r["param"], r["stat"], ok), ("usgsDaily", "0234296910", "00065", "dv", True))
        r, ok = self.A.ref_of(dict(base, cadence="OTHER"))
        self.assertEqual((r["kind"], ok), ("other", False))

    def test_pinned_table_read_at_its_commit_and_refused_on_hash_mismatch_or_missing_commit(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            git = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)
            git("init", "-q")
            os.makedirs(os.path.join(d, "tbl"))
            open(os.path.join(d, "tbl", "t.csv"), "wb").write(b"a,b\n1,2\n")
            git("add", "tbl/t.csv")
            git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "t")
            head = git("rev-parse", "HEAD").stdout.decode().strip()
            open(os.path.join(d, "tbl", "t.csv"), "wb").write(b"changed\n")          # the working tree is never read
            spec = {"commit": head, "path": "tbl/t.csv", "sha256": hashlib.sha256(b"a,b\n1,2\n").hexdigest()}
            self.assertEqual(self.A.read_pinned(spec, repo=d), b"a,b\n1,2\n")
            with self.assertRaises(SystemExit):
                self.A.read_pinned(dict(spec, sha256="0" * 64), repo=d)
            with self.assertRaises(SystemExit):
                self.A.read_pinned(dict(spec, commit="f" * 40), repo=d)

    def test_table_pins_come_from_the_admissions_record(self):
        adm = json.load(open(self.A.ADMISSIONS, encoding="utf-8"))
        for key in ("t1", "t2"):
            row = [t for t in adm["tables"] if t["key"] == key][0]
            spec = self.A.table_spec(key)
            self.assertEqual({k: spec[k] for k in self.A.PIN_KEYS}, {k: row[k] for k in self.A.PIN_KEYS})
            self.assertIn("catalogTime", spec)
        with self.assertRaises(SystemExit):
            self.A.table_spec("t3")                                                  # NOT_IN_FRAME, not ADMITTED
        with tempfile.TemporaryDirectory() as d:
            bad = os.path.join(d, "adm.json")
            row = dict([t for t in adm["tables"] if t["key"] == "t1"][0])
            del row["sha256"]
            json.dump({"tables": [row]}, open(bad, "w"))
            with self.assertRaises(SystemExit):
                self.A.table_spec("t1", admissions=bad)                              # a missing pin is refused, not a KeyError

    def test_plan_refuses_uncommitted_mapping(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            git = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True)
            git("init", "-q")
            p = os.path.join(d, "discovered_t9.json")
            open(p, "w").write("{}")
            orig = R3.REPO
            R3.REPO = d
            try:
                self.assertFalse(R3.discovered_committed(p))                       # untracked
                git("add", p)
                self.assertFalse(R3.discovered_committed(p))                       # staged, not committed
                git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "m")
                self.assertTrue(R3.discovered_committed(p))                        # committed and clean
                open(p, "w").write("{\"x\": 1}")
                self.assertFalse(R3.discovered_committed(p))                       # tracked, modified
            finally:
                R3.REPO = orig

    def test_plan_reads_only_report_or_verdict_rows(self):
        import build_sample_v3 as BS3
        fake = {"lakes": [{"lakeId": "L|XX", "timeZone": "UTC", "primaryProvider": "cwms", "candidates": [
            {"source": "t1", "status": "REPORT_ONLY", "series": "usgs:1:00065", "ref": {"kind": "usgs", "key": ["1", "00065"]}},
            {"source": "t1", "status": "EXCLUDED", "series": "usgs:2:00065", "ref": {"kind": "usgs", "key": ["2", "00065"]}},
            {"source": "t1", "status": "NOT_EVALUABLE_READER", "series": "other:3:00065", "ref": {"kind": "other", "key": ["3", "00065"]}},
            {"source": "bound", "status": "VERDICT_CANDIDATE", "series": "cwms:X:Y", "ref": {"kind": "cwms", "key": ["X", "Y"]}}]}]}
        orig_build, orig_sha = BS3.build, R3.sha256_file
        BS3.build = lambda *a, **k: fake
        R3.sha256_file = lambda p: "0" * 64
        try:
            plan = R3.plan_discovered("t1", {"rows": [], "source": {"sha256": "1" * 64}}, {}, [], {})
        finally:
            BS3.build, R3.sha256_file = orig_build, orig_sha
        self.assertEqual([s["ref"]["key"] for l in plan["lakes"] for s in l["series"]], [["1", "00065"]])
        self.assertEqual(sorted(s["reason"] for s in plan["skipped"]), ["EXCLUDED", "NOT_EVALUABLE_READER"])



class TestAdapterT2(unittest.TestCase):
    def setUp(self):
        import adapt_tables_v3 as A
        self.A = A

    def test_identity_mapping(self):
        f = self.A.t2_on_lake
        self.assertEqual(f({"seriesClass": "LAKE_LEVEL", "identity": "IN_LAKE"}), "ON_LAKE")
        self.assertEqual(f({"seriesClass": "LAKE_LEVEL", "identity": "ON_SHORE"}), "ON_LAKE")
        self.assertEqual(f({"seriesClass": "TAILWATER", "identity": "ON_SHORE"}), "NOT_ON_LAKE")
        self.assertIsNone(f({"seriesClass": "STAGE", "identity": "IN_LAKE"}))          # river stage: unconfirmed
        self.assertIsNone(f({"seriesClass": "LAKE_LEVEL", "identity": "NEAR_POINT"}))  # point-only match: unconfirmed

    def test_independence_and_access_maps_are_strict(self):
        self.assertEqual(self.A.T2_INDEPENDENCE["OPERATOR_FEED"], "unclear")
        self.assertEqual(self.A.T2_INDEPENDENCE["COPY_OF_USGS"], "not independent")
        self.assertEqual(self.A.T2_INDEPENDENCE["NO_OPERATOR_FEED"], "unclear")
        self.assertIsNone(self.A.T2_ROBOTS.get("HOLD"))
        self.assertFalse(self.A.T2_ROBOTS["PROVIDER_DISABLED"])
        self.assertEqual(self.A.T2_PROVIDER_ORIGIN["nwps"], "NWS_REDISTRIBUTION")


class TestFreezeScreens(unittest.TestCase):
    """build_sample_v3 screens D1-D6 and the section 3.3 choice, on synthetic rows (no values)."""

    @staticmethod
    def row(**kw):  # noqa: N805
        base = {"lakeId": "L", "ref": {"kind": "usgs", "key": ["0999", "62614"], "station": "0999", "series": "62614"},
                "sessionOnLake": "ON_LAKE", "sessionIndependence": "independent", "censusClass": "POOL", "censusTier": "INDEPENDENT_AGENCY",
                "equalsBound": False, "datum": "NGVD29", "datumConstantFt": None, "cadence": "SUB_DAILY", "historyCovers": True,
                "robotsOk": True, "readerAvailable": True}
        base.update(kw)
        return base

    def s(self, **kw):
        import build_sample_v3 as B3
        return B3.screen(self.row(**kw), "NGVD29", True, "CWMS")[0]

    def test_clean_row_is_a_verdict_candidate(self):
        self.assertEqual(self.s(), "VERDICT_CANDIDATE")

    def test_exclusions(self):
        self.assertEqual(self.s(sessionIndependence="not independent"), "EXCLUDED")
        self.assertEqual(self.s(censusTier="NOT_INDEPENDENT"), "EXCLUDED")
        self.assertEqual(self.s(censusClass="TAILWATER", sessionOnLake=None), "EXCLUDED")
        self.assertEqual(self.s(censusClass="TAILWATER", sessionOnLake="NOT_ON_LAKE"), "EXCLUDED")
        self.assertEqual(self.s(equalsBound=True), "EXCLUDED")

    def test_report_only_on_any_doubt(self):
        for kw in ({"sessionIndependence": "unclear"}, {"censusTier": "UNCERTAIN"}, {"censusTier": None}, {"datum": None},
                   {"datum": "NAVD88"}, {"historyCovers": None}, {"sessionOnLake": None}, {"censusClass": "UNKNOWN"}, {"cadence": None}):
            self.assertEqual(self.s(**kw), "REPORT_ONLY", kw)

    def test_published_datum_constant_allows_a_different_datum(self):
        self.assertEqual(self.s(datum="LOCAL", datumConstantFt=500.0, datumConstantLinks=["LOCAL", "NGVD29"]), "VERDICT_CANDIDATE")

    def test_datum_constant_must_name_the_two_datums(self):
        self.assertEqual(self.s(datum="LOCAL", datumConstantFt=500.0), "REPORT_ONLY")
        self.assertEqual(self.s(datum="NAVD88", datumConstantFt=500.0, datumConstantLinks=["LOCAL", "NGVD29"]), "REPORT_ONLY")

    def test_not_evaluable(self):
        self.assertEqual(self.s(robotsOk=False), "NOT_EVALUABLE_ROBOTS")
        self.assertEqual(self.s(readerAvailable=False), "NOT_EVALUABLE_READER")

    def test_nwps_primary_is_report_only(self):
        import build_sample_v3 as B3
        self.assertEqual(B3.screen(self.row(), "NGVD29", True, "NWS")[0], "REPORT_ONLY")

    def test_build_on_real_frame_with_no_tables_matches_bound_only_counts(self):
        import build_sample_v2 as BS2
        import build_sample_v3 as B3
        s = B3.build(BS2.load_generated(), BS2.load_accepted(), BS2.load_reviewed(), {})
        self.assertEqual(s["frameCount"], len(BS2.load_accepted()))
        self.assertFalse(s["verdictReachable"])
        self.assertEqual(s["independentSubset"]["lakes"], 0)           # no census tier computed for bound truths: none independent

    def test_discovered_tier1_wins_and_rows_outside_the_frame_are_recorded(self):
        import build_sample_v2 as BS2
        import build_sample_v3 as B3
        acc = BS2.load_accepted()
        gen, rev = BS2.load_generated(), BS2.load_reviewed()
        def ok(l):
            a = BS2.assign(gen[l], rev)
            return (a["valueDatum"] and a["primary"]["family"] != "NWS" and a["primary"]["kind"] not in ("rise", "tva")
                    and a["status"] not in ("EXCLUDED_A1_UNVERIFIED", "EXCLUDED_BRAIN_VALUE_NOT_RECONSTRUCTIBLE"))
        lake = next(l for l in acc if ok(l))
        vd = BS2.assign(gen[lake], rev)["valueDatum"]
        s = B3.build(gen, acc, rev, {"t1": [self.row(lakeId=lake, datum=vd), self.row(lakeId="Nowhere|ZZ")]})
        l = next(x for x in s["lakes"] if x["lakeId"] == lake)
        self.assertEqual((l["status"], l["truth"]["source"], l["truth"]["tier"], l["independent"]), ("VERDICT", "t1", 1, True))
        self.assertEqual(s["notInFrame"][0]["lakeId"], "Nowhere|ZZ")


class TestReviewFixes(unittest.TestCase):
    def test_repeated_star_groups_are_merged(self):
        r = R3.Robots("User-agent: *\nAllow: /\n\nUser-agent: other\nDisallow: /x\n\nUser-agent: *\nDisallow: /secret\n")
        self.assertFalse(r.can_fetch("https://h/secret/a"))
        self.assertTrue(r.can_fetch("https://h/x"))

    def test_robots_fetch_is_retried(self):
        net = FakeNet({"https://h.example/robots.txt": [(503, b""), (200, b"User-agent: *\nDisallow:\n")], "https://h.example/d": [(200, b"ok")]})
        tr, _ = transport(net)
        self.assertEqual(tr.get("https://h.example/d"), (200, b"ok"))

    def test_network_error_text_is_logged_after_exhaustion(self):
        def boom(url, accept):
            if url.endswith("robots.txt"):
                return 404, b""
            raise OSError("connection refused")
        tr, _ = transport(boom)
        self.assertEqual(tr.get("https://h.example/d")[0], 599)
        self.assertIn("connection refused", tr.log[-1]["error"])

    def test_unknown_robots_and_unknown_value_datum_are_not_verdict(self):
        import build_sample_v3 as B3
        row = TestFreezeScreens.row(robotsOk=None)
        self.assertEqual(B3.screen(row, "NGVD29", True, "CWMS")[0], "NOT_EVALUABLE_ROBOTS")
        self.assertEqual(B3.screen(TestFreezeScreens.row(), None, True, "CWMS")[0], "REPORT_ONLY")

    def test_disagreeing_identity_is_report_only(self):
        import build_sample_v3 as B3
        self.assertEqual(B3.screen(TestFreezeScreens.row(censusClass="TAILWATER"), "NGVD29", True, "CWMS")[0], "REPORT_ONLY")

    def test_tva_guide_is_never_a_verdict_truth(self):
        import build_sample_v2 as BS2
        import build_sample_v3 as B3
        s = B3.build(BS2.load_generated(), BS2.load_accepted(), BS2.load_reviewed(), {})
        for l in s["lakes"]:
            if l["truth"]:
                self.assertIn(l["truth"]["ref"]["kind"], B3.TRUTH_READABLE, l["lakeId"])

    def test_freeze_refused_without_census_tier_of_bound(self):
        import build_sample_v3 as B3
        self.assertEqual(B3.main([]), 2)

    def test_bound_cross_agency_truth_takes_tier_2_only_when_the_census_says_independent_agency(self):
        import build_sample_v2 as BS2
        import build_sample_v3 as B3
        args = (BS2.load_generated(), BS2.load_accepted(), BS2.load_reviewed(), {})
        seen = []

        def lookup(tier):
            def f(a, c):
                seen.append((a["lakeId"], c["independence"]))
                return {"tier": tier, "reasons": ["test"]}
            return f
        indep = B3.build(*args, census_tier_of_bound=lookup("INDEPENDENT_AGENCY"))
        self.assertTrue(seen and all(cls == "CROSS_AGENCY" for _, cls in seen))      # asked only for bound CROSS_AGENCY truths
        bound2 = [l for l in indep["lakes"] if l["truth"] and l["truth"]["source"] == "bound" and l["truth"]["tier"] == 2]
        self.assertTrue(bound2)
        for l in bound2:
            self.assertTrue(l["independent"])
            self.assertEqual(l["truth"]["boundCensus"]["tier"], "INDEPENDENT_AGENCY")
        for tier in ("INDEPENDENT_SITE", "UNCERTAIN", None):
            s = B3.build(*args, census_tier_of_bound=lookup(tier))
            self.assertFalse(any(c["tier"] == 2 for l in s["lakes"] for c in l["candidates"]), tier)
        none = B3.build(*args)                                                      # preview without a lookup: tier 3, censusTier None
        self.assertFalse(any(c["tier"] == 2 or c.get("boundCensus") for l in none["lakes"] for c in l["candidates"]))

    def test_bound_key_matches_the_census_bound_refs(self):
        import adapt_tables_v3 as A
        self.assertEqual(A.bound_key({"kind": "usgsDaily", "key": ["1", "62614"], "site": "1", "param": "62614"}), ("usgs", "1", "62614"))
        self.assertEqual(A.bound_key({"kind": "usgs", "key": ["1", "00062"], "station": "1", "series": "00062"}), ("usgs", "1", "00062"))
        self.assertEqual(A.bound_key({"kind": "cwmsDaily", "key": ["LRP", "X.Elev"], "office": "LRP", "series": "X.Elev"}), ("cwms", "LRP", "X.Elev"))
        self.assertEqual(A.bound_key({"kind": "a2w", "key": ["NWDP", "S"], "station": "NWP:FRN", "series": "S"}), ("a2w", "NWP:FRN", "S"))
        self.assertIsNone(A.bound_key({"kind": "tvaOperatingGuide"}))

    def test_bound_key_finds_every_truth_readable_bound_candidate_in_the_census_targets(self):
        import adapt_tables_v3 as A
        import build_sample_v2 as BS2
        import build_sample_v3 as B3
        import lake_gauge_census as LGC
        gen, rev = BS2.load_generated(), BS2.load_reviewed()
        bound = {r["lakeId"]: {(b["provider"], b.get("station"), b.get("series")) for b in LGC.bound_refs(r)}
                 for r in LGC.generated_bindings()}
        checked = 0
        for lake_id in BS2.load_accepted():
            if lake_id in LGC.PILOTS:
                continue
            for c in BS2.assign(gen[lake_id], rev)["candidates"]:
                if c["kind"] in B3.TRUTH_READABLE:
                    self.assertIn(A.bound_key(c), bound[lake_id], (lake_id, c["kind"], c["key"]))
                    checked += 1
        self.assertGreater(checked, 100)

    @unittest.skipUnless(os.path.isdir(CENSUS_DIR), "census run not on this machine")
    def test_bound_tier_lookup_on_the_census_run(self):
        import adapt_tables_v3 as A
        import build_sample_v2 as BS2
        import lake_gauge_census as LGC
        f = A.bound_tier_lookup(CENSUS_DIR)
        self.assertEqual(f.census["rulesId"], LGC.RULES_ID)
        a = BS2.assign(BS2.load_generated()["Fern Ridge Reservoir|OR"], BS2.load_reviewed())
        c = [c for c in a["candidates"] if c["kind"] == "usgsDaily" and c["key"][0] == "14168000"][0]
        r = f(a, c)
        self.assertEqual(r["tier"], "UNCERTAIN")                                     # an unlabelled CWMS series is bound (D2b)
        self.assertIsNone(f(dict(a, lakeId="Nowhere|ZZ"), c)["tier"])
        self.assertIsNone(f(a, {"kind": "tvaOperatingGuide"})["tier"])
        self.assertIsNone(f(a, dict(c, site="00000000", key=["00000000", "62614"]))["tier"])   # not among the lake's bound series
        pilot = sorted(LGC.PILOTS)[0]
        self.assertIsNone(f(dict(a, lakeId=pilot), c)["tier"])

    def test_manifest_has_no_reading_counts(self):
        net = FakeNet({"https://waterservices.usgs.gov/robots.txt": [(404, b"")], "https://waterservices.usgs.gov/": [(404, b"")]})
        tr, _ = transport(net)
        plan = {"key": "bound", "skipped": [], "inputs": {}, "lakes": [{"lakeId": "T|XX", "timeZone": "UTC", "series": [
            {"role": "value", "ref": {"kind": "usgs", "key": ["1", "62614"], "station": "1", "series": "62614"}}]}]}
        with tempfile.TemporaryDirectory() as d:
            m = R3.run_fetch(plan, d, tr, [d])
            self.assertNotIn("n", m["files"][0])


class TestReviewRound2(unittest.TestCase):
    def test_attempt_limit_counts_across_runs(self):
        ents = [{"step": "fetch", "key": "bound", "status": "STARTED"}, {"step": "fetch", "key": "bound", "status": "ABORTED_BEFORE_RESULT"},
                {"step": "fetch", "key": "bound", "status": "STARTED"}, {"step": "fetch", "key": "t1", "status": "STARTED"}]
        self.assertEqual(R3.attempts_used(ents, "bound"), 2)

    def test_other_records_do_not_end_an_agent_list(self):
        r = R3.Robots("User-agent: a\nCrawl-delay: 5\nUser-agent: *\nDisallow: /x\n")
        self.assertFalse(r.can_fetch("https://h/x"))

    def test_unknown_kind_is_not_readable(self):
        import build_sample_v3 as B3
        row = TestFreezeScreens.row(ref={"kind": "other", "key": ["state-feed"]})
        self.assertEqual(B3.screen(row, "NGVD29", True, "CWMS")[0], "NOT_EVALUABLE_READER")

    def test_signals_blocked_restores_mask(self):
        import signal
        before = signal.pthread_sigmask(signal.SIG_BLOCK, set())
        with R3.signals_blocked():
            self.assertIn(signal.SIGTERM, signal.pthread_sigmask(signal.SIG_BLOCK, set()))
        self.assertEqual(signal.pthread_sigmask(signal.SIG_BLOCK, set()), before)



class TestAdapterT2Rows(unittest.TestCase):
    """adapt_t2 on synthetic rows: bound-series match per provider, no invented census origin, operator feed kept visible."""

    def run_rows(self, rows, bound):
        import csv as _csv, io as _io
        import adapt_tables_v3 as A
        import lake_gauge_census as LGC
        cols = ["lakeId", "name", "state", "operator", "operatorFamily", "bindingStatus", "boundFamilies", "family", "provider", "stationId",
                "stationName", "lat", "lon", "basis", "identity", "distanceToOutlineM", "distanceToPointM", "shefCode", "seriesClass", "nameMatch",
                "shared", "lastObservedUtc", "activity", "origin", "originEvidence", "independence", "access", "accessEvidence", "endpoint", "note"]
        buf = _io.StringIO()
        w = _csv.DictWriter(buf, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in cols})
        targets = [{"lakeId": "L|XX", "lat": 35.0, "lon": -100.0, "bound": bound}]
        rules, _ = LGC.load_rules()
        res = A.adapt_t2(buf.getvalue().encode(), A.table_spec("t2"), targets, {"L|XX"}, rules, {"geometry": {"outlines": {}}, "lakes": []}, "/nonexistent")
        return res["rows"]

    def test_bound_rise_item_equals_bound(self):
        out = self.run_rows([{"lakeId": "L|XX", "provider": "rise", "stationId": "114", "access": "PROVIDER_DISABLED"}],
                            [{"provider": "rise", "station": "114", "series": "114", "role": "primary"}])
        self.assertTrue(out[0]["equalsBound"])

    def test_unknown_provider_gets_no_census_tier(self):
        out = self.run_rows([{"lakeId": "L|XX", "provider": "tx-twdb", "stationId": "X1", "lat": "35.01", "lon": "-100.0",
                              "seriesClass": "LAKE_LEVEL", "identity": "IN_LAKE", "independence": "INDEPENDENT_AGENCY", "access": "USABLE"}],
                            [{"provider": "cwms", "station": "SWF", "series": "X.Elev.Inst.1Hour.0.Raw", "role": "primary"}])
        self.assertIsNone(out[0]["censusTier"])
        self.assertFalse(out[0]["equalsBound"])

    def test_operator_feed_is_unclear_not_excluded(self):
        out = self.run_rows([{"lakeId": "L|XX", "provider": "usbr-lc-accumweb", "stationId": "H", "independence": "OPERATOR_FEED", "access": "USABLE"}], [])
        self.assertEqual(out[0]["sessionIndependence"], "unclear")



class TestEvaluation(unittest.TestCase):
    """The v3 evaluation on synthetic stored readings (no real reading is opened)."""
    TZ = "America/Chicago"

    def lake(self, **kw):
        lake = {"lakeId": "T|XX", "timeZone": self.TZ, "primaryProvider": "cwms", "valueDatum": "NGVD29", "independent": False,
                "status": "VERDICT", "primary": {"kind": "cwms", "key": ["SWT", "T.Elev"], "offsetFt": 0.0, "lagMin": 60, "cadenceMin": 60}}
        lake.update(kw)
        return lake

    def cand(self, **kw):
        c = {"source": "t1", "series": "usgs:1:62614", "ref": {"kind": "usgs", "key": ["1", "62614"], "offsetFt": 0.0}, "class": "INDEPENDENT_SITE",
             "tier": 3, "status": "VERDICT_CANDIDATE", "cadence": "SUB_DAILY", "reasons": []}
        c.update(kw)
        return c

    def hourly(self, level, offset=0.0, every=60):
        from zoneinfo import ZoneInfo
        begin, end = R3.fetch_range(self.TZ)
        t, out = begin, []
        while t <= end:
            out.append((t.astimezone(dt.timezone.utc), level + offset))
            t += dt.timedelta(minutes=every)
        return out

    def test_identical_series_pass_and_offsets_are_added(self):
        r = R3.evaluate_pair(self.lake(), self.cand(ref={"kind": "usgs", "key": ["1", "62614"], "offsetFt": 600.0}),
                             self.hourly(612.3), None, self.hourly(12.3), None, True)
        self.assertEqual((r["result"], r["n"], r["medAE"], r["within"]), ("PASS", 21, 0.0, 21))
        self.assertEqual(r["set"], "verdict")

    def test_a_one_foot_bias_fails(self):
        r = R3.evaluate_pair(self.lake(), self.cand(), self.hourly(612.3), None, self.hourly(611.3), None, True)
        self.assertEqual((r["result"], r["medAE"], r["within"]), ("FAIL", 1.0, 0))

    def test_missing_truth_is_insufficient_by_fetch(self):
        r = R3.evaluate_pair(self.lake(), self.cand(), self.hourly(612.3), None, [], "fetch status FETCH_ERROR", False)
        self.assertEqual((r["result"], r["insufficientReason"], r["set"], r["independent"]), ("INSUFFICIENT", "fetch", "reportOnly", False))

    def test_stale_value_nights_are_not_scored(self):
        three_hours_early = [(t - dt.timedelta(hours=3), v) for t, v in self.hourly(612.3, every=60 * 24)]   # 21:00 local: age 180 min
        r = R3.evaluate_pair(self.lake(), self.cand(), three_hours_early, None, self.hourly(612.3), None, True)
        self.assertEqual((r["n"], r["staleBrainValue"], r["result"]), (0, 21, "INSUFFICIENT"))   # 180 > lag 60 + cadence 60

    def store(self, d, files):
        index = {}
        for n, (lake_id, sid, role, status, readings, *ref) in enumerate(files):
            rel = f"{R3.safe(lake_id)}/{n:02d}-{role}-{R3.safe(sid)}.json"
            kind, *key = sid.split(":")
            sha = R3.write_once(os.path.join(d, rel), {"ref": ref[0] if ref else {"kind": kind, "key": key},
                                                       "readings": [[R2_z(t), v] for t, v in readings]})
            index.setdefault((lake_id, sid), []).append({"lakeId": lake_id, "series": sid, "role": role, "status": status, "path": rel,
                                                         "sha256": sha})
        return {"dir": d, "manifest": None, "index": index}

    def test_load_series_checks_hash_status_and_role(self):
        with tempfile.TemporaryDirectory() as d:
            st = self.store(d, [("T|XX", "cwms:SWT:T.Elev", "value", "OK", self.hourly(1.0)),
                                ("T|XX", "cwms:SWT:T.Elev", "candidate", "FETCH_ERROR", []),
                                ("T|XX", "usgs:1:62614", "candidate", "NOT_EVALUABLE_ROBOTS", [])])
            v_ref, u_ref = {"kind": "cwms", "key": ["SWT", "T.Elev"]}, {"kind": "usgs", "key": ["1", "62614"]}
            obs, err = R3.load_series(st, "T|XX", "cwms:SWT:T.Elev", v_ref)
            self.assertIsNone(err)
            self.assertEqual(len(obs), len(self.hourly(1.0)))
            self.assertEqual(R3.load_series(st, "T|XX", "usgs:1:62614", u_ref)[1], "fetch status NOT_EVALUABLE_ROBOTS")
            self.assertEqual(R3.load_series(st, "T|XX", "usgs:9:62614", u_ref)[1], "not fetched")
            self.assertEqual(R3.load_series(st, "T|XX", "usgs:1:62614", dict(u_ref, offsetFt=1.0))[1],
                             "no stored file carries this exact reference")
            self.assertEqual(R3.load_series(None, "T|XX", "x", u_ref)[1], "no fetch step for this source")
            f = st["index"][("T|XX", "cwms:SWT:T.Elev")][0]
            path = os.path.join(d, f["path"])
            os.chmod(path, 0o644)
            open(path, "a").write(" ")
            self.assertEqual(R3.load_series(st, "T|XX", "cwms:SWT:T.Elev", v_ref)[1], "stored file does not hash as its manifest recorded")

    def test_evaluate_all_puts_only_the_truth_in_the_verdict(self):
        truth = self.cand()
        truth = self.cand(ref={"kind": "usgs", "key": ["1", "62614"]})
        other = self.cand(source="bound", series="cwms:SWT:T2.Elev", ref={"kind": "cwms", "key": ["SWT", "T2.Elev"]}, status="REPORT_ONLY", tier=None)
        excluded = self.cand(series="usgs:2:62614", status="NOT_EVALUABLE_READER", tier=None, reasons=["D5 access"])
        lake = self.lake(truth=truth, candidates=[truth, other, excluded])
        lake["primary"] = {"kind": "cwms", "key": ["SWT", "T.Elev"]} | {k: v for k, v in lake["primary"].items() if k not in ("kind", "key")}
        gone = self.lake(lakeId="G|XX", status="EXCLUDED_VALUE_ROBOTS", truth=None, candidates=[self.cand()])
        with tempfile.TemporaryDirectory() as d:
            stores = {"bound": self.store(os.path.join(d, "b"), [("T|XX", "cwms:SWT:T.Elev", "value", "OK", self.hourly(5.0), lake["primary"]),
                                                                 ("T|XX", "cwms:SWT:T2.Elev", "candidate", "OK", self.hourly(5.0))]),
                      "t1": self.store(os.path.join(d, "t"), [("T|XX", "usgs:1:62614", "candidate", "OK", self.hourly(5.0))])}
            res = R3.evaluate_all({"lakes": [lake, gone]}, stores)
        self.assertEqual([(x["lakeId"], x["truthSeries"], x["result"]) for x in res["lakes"]], [("T|XX", "usgs:1:62614", "PASS")])
        self.assertEqual([x["truthSeries"] for x in res["reportOnly"]["lakes"]], ["cwms:SWT:T2.Elev"])
        self.assertEqual(sorted((x["lakeId"], x["candidateStatus"]) for x in res["notRun"]),
                         [("G|XX", "VERDICT_CANDIDATE"), ("T|XX", "NOT_EVALUABLE_READER")])
        self.assertEqual(res["verdict"]["verdict"], "INCONCLUSIVE")                  # one lake: V1 cannot hold
        self.assertIsNone(R3.validation_node_proposal(dict(res, preregSha256="0" * 64, runnerSha256="0" * 64, runAt="2026-12-17T00:00:00Z")))

    def test_duplicate_series_ids_load_the_candidate_with_the_same_reference(self):
        a = {"kind": "usgsDaily", "key": ["7", "62614"], "stat": "30800", "offsetFt": -0.01}
        b = {"kind": "usgsDaily", "key": ["7", "62614"], "stat": "00003", "offsetFt": 0.0}
        with tempfile.TemporaryDirectory() as d:
            st = self.store(d, [("T|XX", "usgsDaily:7:62614", "candidate", "OK", self.hourly(1.0), a),
                                ("T|XX", "usgsDaily:7:62614", "candidate", "OK", self.hourly(2.0), b)])
            self.assertEqual(R3.load_series(st, "T|XX", "usgsDaily:7:62614", a)[0][0][1], 1.0)
            self.assertEqual(R3.load_series(st, "T|XX", "usgsDaily:7:62614", b)[0][0][1], 2.0)

    def test_rule_skipped_candidates_are_listed_not_scored(self):
        guide = self.cand(source="bound", series="tvaOperatingGuide:X", ref={"kind": "tvaOperatingGuide", "key": ["X"]}, status="REPORT_ONLY",
                          tier=None)
        lake = self.lake(status="REPORT_ONLY", truth=None, candidates=[guide])
        lake["primary"] = {"kind": "cwms", "key": ["SWT", "T.Elev"], "lagMin": 60, "cadenceMin": 60}
        with tempfile.TemporaryDirectory() as d:
            stores = {"bound": self.store(d, [("T|XX", "cwms:SWT:T.Elev", "value", "OK", self.hourly(5.0), lake["primary"]),
                                              ("T|XX", "tvaOperatingGuide:X", "candidate", "NOT_EVALUABLE_READER", [])])}
            res = R3.evaluate_all({"lakes": [lake]}, stores)
        self.assertEqual(res["reportOnly"]["lakes"], [])
        self.assertIn("not run: fetch status NOT_EVALUABLE_READER", res["notRun"][0]["reasons"])

    def test_preflight_needs_value_and_truth_in_the_stores_and_no_datum_constant(self):
        truth = self.cand()
        lake = self.lake(truth=truth, candidates=[truth])
        stores = {"bound": {"index": {}}, "t1": {"index": {}}}
        self.assertEqual(len(R3.preflight({"lakes": [lake]}, stores)), 2)
        stores = {"bound": {"index": {("T|XX", "cwms:SWT:T.Elev"): [{}]}}, "t1": {"index": {("T|XX", "usgs:1:62614"): [{}]}}}
        self.assertEqual(R3.preflight({"lakes": [lake]}, stores), [])
        c = self.cand(datumConstantFt=1.2)
        self.assertEqual(len(R3.preflight({"lakes": [self.lake(truth=c, candidates=[c])]}, stores)), 1)

    def test_evaluate_refuses_without_a_freeze(self):
        if os.path.exists(R3.FREEZE_PATH):
            self.skipTest("frozen")
        with self.assertRaises(SystemExit):
            R3.check_freeze()

    def test_freeze_pins_every_imported_module(self):
        names = set(R3.freeze_files())
        self.assertTrue({"protocol", "admissions", "adapter", "discovered_t1", "discovered_t2", "sample", "builder", "runner"} <= names)
        for p in R3.freeze_files().values():
            self.assertTrue(os.path.isabs(p) and p.startswith(R3.REPO), p)



class FakeLedger:
    def __init__(self, fail=None):
        self.calls, self.fail = [], dict(fail or {})

    def _do(self, name, ret=None):
        self.calls.append(name)
        n = self.fail.get(name, 0)
        if n:
            self.fail[name] = n - 1
            from protocol_run_ledger import LedgerRefusal
            raise LedgerRefusal(f"{name} failed (gh)")
        return ret

    def bind_inputs(self, *a): return self._do("bind_inputs")
    def begin(self, *a, **k): return self._do("begin", 1)
    def start_text(self, *a): return "Run start: x"
    def confirm_started(self, *a): return self._do("confirm_started")
    def record_outputs(self, *a): return self._do("record_outputs")
    def complete(self, *a, **k): return self._do("complete")
    def result_text(self, *a): return "Run result: x"
    def confirm_result(self, *a): return self._do("confirm_result")
    def abort_before_result(self, *a): return self._do("abort_before_result")


class TestResultStep(unittest.TestCase):
    RESULT = {"summary": {k: 0 for k in ("lakes", "scored", "pass", "fail", "insufficient", "lakeNights", "lakeNightsWithin")},
              "independentSummary": {k: 0 for k in ("lakes", "scored", "pass", "fail", "insufficient")},
              "reportOnly": {"summary": {k: 0 for k in ("lakes", "scored", "pass", "fail", "insufficient")}},
              "verdict": {"verdict": "INCONCLUSIVE", "criteria": {"V1": {"pass": False}}, "independentCriteria": {"V1": {"pass": False}}}}

    def go(self, led, compute=None, write=None):
        with tempfile.TemporaryDirectory() as d:
            return R3.result_step(led, d, {}, compute or (lambda run: self.RESULT), write or (lambda r, run: {"x": "p"}),
                                  sleep=lambda s: None)

    def test_order_and_complete_retried_after_a_gh_failure(self):
        led = FakeLedger(fail={"complete": 2})
        self.go(led)
        self.assertEqual(led.calls, ["bind_inputs", "begin", "confirm_started", "record_outputs", "complete", "complete", "complete",
                                     "confirm_result"])

    def test_failure_before_compute_aborts(self):
        led = FakeLedger()
        def boom(run):
            raise RuntimeError("x")
        with self.assertRaises(RuntimeError):
            self.go(led, compute=boom)
        self.assertEqual(led.calls[-1], "abort_before_result")

    def test_failure_after_compute_never_aborts(self):
        led = FakeLedger()
        def bad_write(r, run):
            raise OSError("disk full")
        with self.assertRaises(OSError):
            self.go(led, write=bad_write)
        self.assertNotIn("abort_before_result", led.calls)

    def test_pending_texts_are_per_attempt(self):
        with tempfile.TemporaryDirectory() as d:
            a = R3.publish(d, "start", "one", 1)
            b = R3.publish(d, "start", "two", 2)
            self.assertNotEqual(a, b)
            with self.assertRaises(SystemExit):
                R3.publish(d, "start", "changed", 1)


def R2_z(t):
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

if __name__ == "__main__":
    unittest.main()
