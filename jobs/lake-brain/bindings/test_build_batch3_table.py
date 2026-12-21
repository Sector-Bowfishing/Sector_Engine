"""The batch 3 table is a draft: it matches its check file, it is readable by the generator, and nothing live can pick it up."""
import csv
import hashlib
import importlib.util
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_batch3_table as B3  # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
DATA = os.path.join(REPO, "jobs", "lake-brain", "data")
GENERATOR = os.path.join(REPO, "scripts", "generate-lake-bindings.py")


def generator():
    spec = importlib.util.spec_from_file_location("generate_lake_bindings_b3", GENERATOR)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Batch3Draft(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.load(open(os.path.join(DATA, "proposed", "bindings.batch3.draft.v1.json")))
        cls.recs = {r["lakeId"]: r for r in cls.doc["bindings"]}
        cls.checks = {r["lakeId"]: r for r in csv.DictReader(open(os.path.join(DATA, "batch3", "checks_2026-12-19.csv"), newline=""))}

    def test_records_are_exactly_the_passing_lakes(self):
        self.assertEqual(len(self.checks), 21)
        self.assertEqual(set(self.recs), {k for k, c in self.checks.items() if c["outcome"] != "HOLD"})
        self.assertEqual(set(self.doc["counts"]["held"]), {k for k, c in self.checks.items() if c["outcome"] == "HOLD"})

    def test_a_held_lake_names_its_failed_rules_and_a_passing_one_has_none(self):
        for k, c in self.checks.items():
            bad = {r[:-7] for r in c if r.endswith("_detail") and c[r[:-7]] in ("FAIL", "FLAG")}
            if c["outcome"] == "PASS":
                self.assertEqual(bad, set(), k)
            elif c["outcome"] == "PASS_DRAWDOWN":
                accepted = set(filter(None, c["ownerAccepted"].split(";")))
                self.assertTrue(bad <= {"R7", "d"} | accepted and c["D1"] == c["D2"] == "PASS", k)
            else:
                self.assertEqual(set(c["reasons"].split(";")), bad, k)

    def test_it_is_a_draft_nothing_live_reads(self):
        self.assertTrue(self.doc["draft"])
        self.assertFalse(os.path.exists(os.path.join(DATA, "accepted_batch3.json")))
        self.assertNotIn("batch3", open(GENERATOR).read())
        self.assertTrue(all(r["status"] == "MACHINE_VERIFIED" for r in self.recs.values()))

    def test_history_years_are_the_checked_ones(self):
        for k, r in self.recs.items():
            self.assertEqual(str(r["historyCompleteYears"]), self.checks[k]["historyCompleteYears"], k)

    def test_no_lake_or_gauge_is_already_bound(self):
        bound = [r for f in ("bindings.proposed.v1.json", "bindings.batch2.v1.json") for r in json.load(open(os.path.join(DATA, f)))["bindings"]]
        self.assertEqual(set(self.recs) & {r["lakeId"] for r in bound}, set())
        used = {(x["provider"], x["station"], x.get("series")) for r in bound for x in r["live"]}
        for k, r in self.recs.items():
            self.assertNotIn((r["live"][0]["provider"], r["live"][0]["station"], r["live"][0]["series"]), used, k)

    def test_owner_has_answered_for_every_lake(self):
        self.assertEqual({c["awaitingOwner"] for c in self.checks.values()}, {"False"})
        self.assertEqual(self.doc["counts"]["awaitingOwner"], 0)
        self.assertFalse(any(r["verification"]["batch3Check"]["awaitingOwner"] for r in self.recs.values()))

    def test_the_only_accepted_flag_is_series_for_folsom_and_oroville(self):
        """Michael accepted one flag for two lakes (Sector_Ops #51 comment 7904478184). The rule itself still shows FLAG."""
        self.assertEqual({k: c["ownerAccepted"] for k, c in self.checks.items() if c["ownerAccepted"]}, {"Folsom|CA": "series", "Oroville|CA": "series"})
        for k, r in self.recs.items():
            e = r["verification"]["batch3Check"]
            self.assertEqual(e.get("ownerAccepted"), ["series"] if k in ("Folsom|CA", "Oroville|CA") else None, k)
            if e.get("ownerAccepted"):
                self.assertIn("7904478184", e["ownerAcceptedRef"])
                self.assertTrue(e["rules"]["series"].startswith("FLAG"), k)

    def test_folsom_reads_only_the_public_series_and_keeps_no_october_reading(self):
        r, v = self.recs["Folsom|CA"], self.recs["Folsom|CA"]["verification"]
        self.assertEqual([r["series"]] + [x["series"] for x in r["live"]], ["Folsom Lake.Elev.Inst.1Hour.0.Rev-USBR-Combined"] * 2)
        self.assertEqual([h["series"] for h in r["history"]], ["Folsom Lake.Elev.Inst.~1Day.0.Rev-USBR-Combined"])
        self.assertEqual((v["probe"], v["deltaFullPoolFt"], v["checksPassed"]), (None, None, ["R1", "R2", "R3", "R4", "R5"]))

    def test_oroville_reads_the_checked_series(self):
        r = self.recs["Oroville|CA"]
        self.assertEqual([r["series"]] + [x["series"] for x in r["live"]], ["Oroville Dam.Elev.Inst.1Hour.0.Rev-CDEC-Combined"] * 2)
        self.assertEqual([h["series"] for h in r["history"]], ["Oroville Dam.Elev.Inst.~1Day.0.MANUAL"])
        self.assertEqual({k: self.recs[k]["historyFirstYear"] for k in ("Folsom|CA", "Oroville|CA")}, {"Folsom|CA": 2013, "Oroville|CA": 2013})

    def test_no_record_reads_access2water_and_corps_lakes_read_their_checked_cwms_office(self):
        """Access2Water was never contacted by the check, so no record may read a level from it."""
        self.assertEqual([k for k, r in self.recs.items() if any(x["provider"] == "a2w" for x in r["live"])], [])
        for k, office in B3.CWMS_CHECKED.items():
            r, top = self.recs[k], self.recs[k]["live"][0]
            self.assertEqual((top["provider"], top["station"], r["provider"], r["station"], r["series"]), ("cwms", office, "cwms", office, top["series"]), k)
            self.assertEqual((top["cadenceMin"], top["lagMin"]), (1440, 1440) if "~1Day" in top["series"] else (60, 120), k)
            self.assertEqual({h["office"] for h in r["history"] if h["kind"] == "cwmsDaily"}, {office}, k)

    def test_the_table_matches_its_check_file(self):
        sha = hashlib.sha256(open(os.path.join(DATA, "batch3", "checks_2026-12-19.csv"), "rb").read()).hexdigest()
        self.assertEqual(self.doc["inputs"]["checks_2026-12-19.csv"]["sha256"], sha)

    def test_records_have_the_runtime_shape_and_no_confidential_series(self):
        compact = generator().compact
        for k, r in self.recs.items():
            out = compact(r)
            self.assertTrue(out["live"] and out["history"] and out["timeZone"], k)
            self.assertGreaterEqual(out["historyCompleteYears"], 5, k)
            self.assertNotIn("confidential", json.dumps(r["live"] + r["history"]).lower(), k)


if __name__ == "__main__":
    unittest.main()
