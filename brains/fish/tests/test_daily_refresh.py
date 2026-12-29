"""Fish's daily refresh (Sector_Ops #51 comment 8166719060): with unchanged knowledge the plan asks for one publish a day, never more often, and the
run re-verifies the whole release first. Synthetic bundle and a FAKE database only: no network, no credential."""
import contextlib
import datetime as dt
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import biological_brain as bb
import brain_platform as bp
import orchestration as orch
import run
from test_biological_brain import not_assessed, synthetic_profile, write_bundle

REG = f"brains/{bb.BRAIN_ID}"


class FakeRtdb:
    def __init__(self, tree):
        self.tree, self.updates, self.writes, self.bytes_written = tree, [], 0, 0

    def get(self, path, shallow=False):
        return self.tree.get(path)

    def update(self, updates):
        self.updates.append(updates)
        self.writes += 1

    def consumed(self):
        return []


class PlanAgeTests(unittest.TestCase):
    P = {"researchVersion": "v2", "manifestSha256": "abc"}
    PUB = {"researchVersion": "v2", "manifestSha256": "abc", "version": "b1", "health": "HEALTHY"}

    def test_due_at_the_threshold_and_not_before(self):
        self.assertEqual(orch.plan(self.PUB, self.P, "b1", orch.REFRESH_AFTER_HOURS - 0.01)["action"], "SKIP")
        self.assertEqual(orch.plan(self.PUB, self.P, "b1", orch.REFRESH_AFTER_HOURS)["action"], "PUBLISH")

    def test_about_once_a_day_never_several_times(self):
        self.assertGreaterEqual(orch.REFRESH_AFTER_HOURS, 20)

    def test_an_unknown_age_never_triggers_it(self):
        self.assertEqual(orch.plan(self.PUB, self.P, "b1", None)["action"], "SKIP")

    def test_the_reason_changes_with_age_so_a_failed_refresh_can_be_retried(self):
        a, b = (orch.plan(self.PUB, self.P, "b1", h)["reasons"] for h in (24.5, 25.5))
        self.assertNotEqual(a, b)

    def test_the_same_age_on_another_day_gives_a_new_reason(self):
        a, b = (orch.plan({**self.PUB, "lastSuccessfulRun": t}, self.P, "b1", 22.0)["reasons"] for t in ("2026-12-28T00:50:09Z", "2026-12-28T22:50:09Z"))
        self.assertNotEqual(a, b)

    def test_hourly_checks_leave_no_gap_of_a_day_even_when_each_run_ends_late(self):
        # 60 days of hourly checks; the run stamps its time 5, 60 or 600 s after the check
        for late in (5, 60, 600):
            check, last, gaps = dt.datetime(2026, 1, 1, 0, 50, tzinfo=dt.timezone.utc), None, []
            for _ in range(60 * 24):
                age = None if last is None else bp.age_hours(last.strftime("%Y-%m-%dT%H:%M:%SZ"), check)
                if last is None or orch.plan(self.PUB, self.P, "b1", age)["action"] == "PUBLISH":
                    done = check + dt.timedelta(seconds=late)
                    gaps += [] if last is None else [(done - last).total_seconds() / 3600]
                    last = done
                check += dt.timedelta(hours=1)
            self.assertLess(max(gaps), 24)
            self.assertGreaterEqual(min(gaps), orch.REFRESH_AFTER_HOURS)


class RunTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        write_bundle(self.dir, [synthetic_profile(), not_assessed()])

    def published(self, hours):
        b = bb.load_bundle(run.local_reader(self.dir))
        last = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
        return {"researchVersion": b.research_version, "manifestSha256": b.pointer["manifestSha256"], "version": bb.BRAIN_VERSION, "health": "HEALTHY",
                "lastSuccessfulRun": last.strftime("%Y-%m-%dT%H:%M:%SZ")}

    def job(self, hours, *args):
        db = FakeRtdb({REG: self.published(hours), "species": {}})
        out = io.StringIO()
        with mock.patch.object(bp, "BrainRtdb", lambda *a, **k: db), mock.patch.object(bp, "check_schema", lambda r: None), \
                contextlib.redirect_stdout(out):
            code = run.main([*args, "--bundle", self.dir])
        return code, json.loads(out.getvalue()), db

    def test_plan_reads_the_published_age(self):
        self.assertEqual(self.job(2, "--plan")[1]["action"], "SKIP")
        code, plan, db = self.job(30, "--plan")
        self.assertEqual((code, plan["action"], db.writes), (0, "PUBLISH", 0))
        self.assertIn("daily refresh", plan["reasons"][0])

    def test_a_due_refresh_publishes_the_same_knowledge_once_and_logs_no_activity(self):
        code, summary, db = self.job(30, "--write")
        self.assertEqual((code, summary["published"], db.writes), (0, True, 1))
        up = db.updates[0]
        self.assertEqual(up["/" + REG]["researchVersion"], self.published(0)["researchVersion"])
        self.assertNotIn("activity", {p.split("/")[1] for p in up})

    def test_a_recent_publish_is_skipped(self):
        code, summary, db = self.job(2, "--write")
        self.assertEqual((code, summary["published"], db.writes), (0, False, 0))

    def test_a_tampered_release_is_refused_and_nothing_is_written(self):
        pointer = json.load(open(os.path.join(self.dir, "latest.json")))
        man = os.path.join(self.dir, pointer["manifest"])
        victim = os.path.join(os.path.dirname(man), json.load(open(man))["files"][0]["path"])
        db = FakeRtdb({REG: self.published(30), "species": {}})
        with open(victim, "a") as fh:
            fh.write(" ")
        with mock.patch.object(bp, "BrainRtdb", lambda *a, **k: db), mock.patch.object(bp, "check_schema", lambda r: None), \
                self.assertRaises(bb.BundleError):
            run.main(["--write", "--bundle", self.dir])
        self.assertEqual(db.writes, 0)


if __name__ == "__main__":
    unittest.main()
