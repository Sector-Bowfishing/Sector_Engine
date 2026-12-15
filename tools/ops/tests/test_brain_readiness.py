"""brain_readiness (Sector_Ops #51 2026-12-14 item 4): six gates from real evidence; unverified counts 0 and is flagged; read-only."""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import brain_readiness as BR  # noqa: E402

NOW = dt.datetime(2026, 12, 14, 20, 0, tzinfo=dt.timezone.utc)
MANIFEST = {"brains": {
    "water-clarity": {"executionTarget": {"kind": "cloud-run-job", "job": "water-clarity-brain"}},
    "water-temp": {"executionTarget": {"kind": "cloud-run-job", "job": "water-temp-brain"}},
    "sector-intelligence": {"executionTarget": {"kind": "in-process"}},
    "depth": {"executionTarget": {"kind": "none"}},
}}


def ago(h):
    return (NOW - dt.timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")


def full_evidence():
    return {
        "brains": {"water-clarity": {"lastSuccessfulRun": ago(2), "staleAfterHours": 26}, "water-temp": {"lastSuccessfulRun": ago(40)}},
        "jobs": {"water-clarity-brain": {"lastSuccessfulAt": ago(2)}, "water-temp-brain": {"lastSuccessfulAt": ago(1)},
                 "brain-orchestrator": {"lastSuccessfulAt": ago(1)}},
        "scores": {"water-clarity": {"value": 8.0, "basis": "FROZEN", "scoreVersion": "r3.1"}},
        "validation": {"water-clarity": {"status": "VALIDATED"}, "water-temp": {"status": "CALIBRATION"}},
        "control": {
            "orchestratorV1": {"executions": {
                "a": {"brainId": "water-clarity", "startedAt": ago(3), "status": "SUCCEEDED"},
                "b": {"brainId": "water-clarity", "startedAt": ago(5), "status": "SUCCEEDED"},
                "c": {"brainId": "water-temp", "startedAt": ago(3), "status": "FAILED"},
                "d": {"brainId": "water-temp", "startedAt": ago(4), "status": "SUCCEEDED"},
                "old": {"brainId": "water-temp", "startedAt": ago(30), "status": "FAILED"}}},
            "orchestrator": {"publication": {"summary": {"brains": {"water-clarity": {"runs": 1, "published": 1}}}}},
            "conditionsSourcesV1": {"tiles": {
                # the shape conditions_sources.build() writes, under its real TILES keys: sourcePath "<path>:<source>" and coverage
                # counts, no tile-level status/path
                "clarity": {"brainId": "water-clarity", "class": 1, "sourcePath": "brain:sentinel2", "contractOk": True,
                                 "coverage": {"ok": 3, "fallback": 0, "unknown": 0, "total": 3}, "lakes": {}},
                "waterTemp": {"brainId": "water-temp", "class": 2, "sourcePath": "engine:water-temp-model", "contractOk": True,
                                 "coverage": {"ok": 2, "fallback": 1, "unknown": 0, "total": 3}, "lakes": {}}}},
        },
    }


def rows(ev, frozen=None):
    return {r["brainId"]: r for r in BR.assess(BR.read_evidence(ev), NOW, MANIFEST, frozen={} if frozen is None else frozen)}


def test_a_brain_with_every_gate_evidenced_is_100_percent_ready():
    r = rows(full_evidence())["water-clarity"]
    assert r["gates"] == "✓|✓|✓|✓|✓|✓" and r["pct"] == 100 and r["ready"] == "Ready" and r["unverified"] == []
    assert r["strength"] == 8.0 and r["strength_note"].startswith("/scores/water-clarity FROZEN")


def test_mixed_evidence_gives_half_and_cross_marks_like_the_page():
    r = rows(full_evidence())["water-temp"]
    # code live (its job ran) ✓; 1 ok 1 failed in 24 h ½ (the 30 h old failure is out); served+checked ✓; 40 h > 26 h ✗; engine path ✗; CALIBRATION ✗
    assert r["gates"] == "✓|½|✓|✗|✗|✗"
    assert r["pct"] == round(2.5 / 6 * 100) == 42
    assert r["gateDetail"]["runsClean"]["value"] == "1 ok, 1 failed in 24 h"


def test_missing_evidence_counts_zero_and_is_flagged_never_guessed():
    r = rows({})["water-clarity"]
    assert r["pct"] == 0 and set(r["gates"].split("|")) == {"?"}
    assert r["unverified"] == ["codeLive", "runsClean", "realValuesOnly", "customerCopyPublishing", "reachesApp", "validatedAgainstBar"]
    assert r["strength"] is None


def test_a_brain_without_an_executor_is_not_live_and_not_scheduled():
    r = rows(full_evidence())["depth"]
    assert r["gates"].split("|")[:2] == ["✗", "✗"] and "codeLive" not in r["unverified"]


def test_a_failed_contract_check_is_a_cross_not_unverified():
    ev = full_evidence()
    ev["control"]["conditionsSourcesV1"]["tiles"]["clarity"]["contractOk"] = False
    g = rows(ev)["water-clarity"]["gateDetail"]["realValuesOnly"]
    assert g["mark"] == "✗" and not g["unverified"]


def test_strength_falls_back_to_the_scoring_md_frozen_table():
    frozen = BR.frozen_scores()
    assert frozen["water-temp"][0] == 3.0 and frozen["water-clarity"][0] == 8.0 and frozen["wind"][0] == 3.3
    ev = full_evidence()
    ev["scores"] = {}
    assert rows(ev, frozen)["water-clarity"]["strength"] == 8.0


def test_cli_writes_only_its_output_file(tmp_path, capsys):
    snap = tmp_path / "snap.json"
    snap.write_text(json.dumps(full_evidence()))
    out = tmp_path / "out.json"
    assert BR.main(["--evidence", str(snap), "--now", "2026-12-14T20:00:00Z", "--out", str(out)]) == 0
    doc = json.loads(out.read_text())
    assert doc["schema"] == "brain-readiness-gates-v1" and len(doc["gates"]) == 6
    assert {r["brainId"] for r in doc["brains"]} >= {"water-clarity", "wind"}          # every registered Brain of the real manifest
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out.json", "snap.json"]


def test_the_live_reader_has_no_write_method():
    assert not any(hasattr(BR.ReadOnlyRtdb, m) for m in ("update", "put", "patch", "set", "delete", "post"))


def test_production_status_passes_the_validation_gate():
    ev = full_evidence()
    ev["validation"]["water-clarity"]["status"] = "PRODUCTION"
    assert rows(ev)["water-clarity"]["gateDetail"]["validatedAgainstBar"]["mark"] == "✓"


def test_a_brain_tile_with_nothing_covered_does_not_reach_the_app():
    ev = full_evidence()
    ev["control"]["conditionsSourcesV1"]["tiles"]["clarity"]["coverage"] = {"ok": 0, "fallback": 0, "unknown": 3, "total": 3}
    g = rows(ev)["water-clarity"]["gateDetail"]
    # contract-checked and nothing covered is a fact, so both gates fail; neither is "unverified" (2026-12-15, #298 review LOW)
    assert g["reachesApp"]["mark"] == "✗" and g["realValuesOnly"]["mark"] == "✗"
    assert not g["realValuesOnly"]["unverified"] and "no AVAILABLE/ESTIMATE" in g["realValuesOnly"]["value"]


def test_the_fixture_tile_keys_match_what_conditions_sources_writes():
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "jobs", "brain-orchestrator", "conditions_sources.py")).read()
    for key in ('"sourcePath"', '"coverage"', '"contractOk"', '"brainId"'):
        assert key in src


def _conditions_sources():
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "jobs", "brain-orchestrator", "conditions_sources.py")
    spec = importlib.util.spec_from_file_location("conditions_sources_for_readiness_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_fixture_tiles_are_real_tiles_keys_with_their_real_brain():
    tiles = _conditions_sources().TILES
    fixture = full_evidence()["control"]["conditionsSourcesV1"]["tiles"]
    for key, t in fixture.items():
        assert key in tiles, key
        assert tiles[key]["brainId"] == t["brainId"], key


def test_a_contract_checked_tile_with_nothing_covered_fails_real_values_but_an_unchecked_one_is_unverified():
    ev = full_evidence()
    ev["control"]["conditionsSourcesV1"]["tiles"]["clarity"]["coverage"] = {"ok": 0, "fallback": 2, "unknown": 1, "total": 3}
    g = rows(ev)["water-clarity"]["gateDetail"]["realValuesOnly"]
    assert g["mark"] == "✗" and not g["unverified"]
    del ev["control"]["conditionsSourcesV1"]["tiles"]["clarity"]["contractOk"]        # validator absent: contractOk unknown
    g = rows(ev)["water-clarity"]["gateDetail"]["realValuesOnly"]
    assert g["mark"] == "?" and g["unverified"]


def test_with_the_probe_present_a_brain_without_an_app_tile_fails_both_app_gates():
    g = rows(full_evidence())["sector-intelligence"]["gateDetail"]
    assert g["realValuesOnly"]["mark"] == "✗" and g["reachesApp"]["mark"] == "✗"
    assert not g["realValuesOnly"]["unverified"] and not g["reachesApp"]["unverified"]
    g = rows({})["sector-intelligence"]["gateDetail"]                                  # no probe document: still unverified
    assert g["reachesApp"]["mark"] == "?" and g["reachesApp"]["unverified"]


class _FlakyRtdb:
    """A live reader whose GET fails on some nodes."""

    def __init__(self, tree, fail):
        self.tree, self.fail, self.calls = tree, set(fail), []

    def get(self, path):
        self.calls.append(path)
        if path in self.fail:
            raise TimeoutError("read timed out for https://example.invalid/secret?auth=xyz")
        return BR.read_evidence(self.tree)[path]


def test_a_read_error_on_one_node_marks_it_unverified_and_the_run_continues(capsys):
    src = _FlakyRtdb(full_evidence(), fail={"control/orchestratorV1/executions"})
    ev = BR.read_evidence(src)
    assert src.calls == list(BR.NODES)                                               # every node was still read
    assert ev[BR.READ_ERRORS] == {"control/orchestratorV1/executions": "TimeoutError"}
    err = capsys.readouterr().err
    assert "control/orchestratorV1/executions" in err and "secret" not in err and "auth" not in err
    r = {x["brainId"]: x for x in BR.assess(ev, NOW, MANIFEST, frozen={})}["water-clarity"]
    assert r["gateDetail"]["runsClean"]["unverified"] and r["gates"] == "✓|?|✓|✓|✓|✓"


def test_the_cli_reports_read_errors_and_still_writes_its_output(tmp_path, monkeypatch):
    monkeypatch.setattr(BR, "ReadOnlyRtdb", lambda url: _FlakyRtdb(full_evidence(), fail={"brains", "scores"}))
    out = tmp_path / "out.json"
    assert BR.main(["--rtdb", "https://example.invalid", "--now", "2026-12-14T20:00:00Z", "--out", str(out)]) == 0
    doc = json.loads(out.read_text())
    assert doc["readErrors"] == {"brains": "TimeoutError", "scores": "TimeoutError"}
    assert any(r["brainId"] == "water-clarity" for r in doc["brains"])


def test_a_saved_snapshot_never_reports_read_errors(tmp_path):
    snap = tmp_path / "snap.json"
    snap.write_text(json.dumps(full_evidence()))
    out = tmp_path / "out.json"
    assert BR.main(["--evidence", str(snap), "--now", "2026-12-14T20:00:00Z", "--out", str(out)]) == 0
    assert "readErrors" not in json.loads(out.read_text())


# ---------- box 2 ("runs clean") from the Pulse run history and ops-status cycles (Engine afternoon 2026-12-15) ----------
def history(**brains):
    return {"schema": "pulse-run-history-v1", "windowStart": ago(24), "windowEnd": ago(0.5), "brains": {
        b: {"brainId": b, "centralJobs": [f"{b}-central"] if ok is not None else [], "succeeded24h": ok or 0, "failed24h": bad or 0,
            "finished24h": (ok or 0) + (bad or 0)} for b, (ok, bad) in brains.items()}}


def bare(bid):
    """Evidence with no RTDB executions at all."""
    return BR.read_evidence({"jobs": {}, "brains": {}})


def runs_clean(bid, ev=None, hist=None, cycles=None, manifest=None):
    manifest = manifest or MANIFEST
    return BR.gate_runs_clean(bid, manifest["brains"][bid], ev or bare(bid), NOW, hist, cycles)


def test_pulse_central_runs_fill_box_two_for_a_brain_with_no_orchestrator_record():
    g = runs_clean("water-temp", hist=history(**{"water-temp": (2, 0)}))
    assert g["mark"] == "✓" and not g["unverified"] and "Pulse water-temp-central: 2 ok, 0 failed" in g["value"]
    assert runs_clean("water-temp", hist=history(**{"water-temp": (2, 1)}))["mark"] == "½"
    assert runs_clean("water-temp", hist=history(**{"water-temp": (0, 3)}))["mark"] == "✗"


def test_research_and_shadow_jobs_never_count_and_no_central_job_stays_unverified():
    m = {"brains": {"wind": {"executionTarget": {"kind": "cloud-run-job", "job": "wind-hourly"}}}}
    h = history(wind=(None, None))                                    # only wind-bakeoff (research) on Pulse: no central job
    g = runs_clean("wind", hist=h, manifest=m)
    assert g["mark"] == "?" and g["unverified"]
    assert runs_clean("water-temp", hist=history(**{"water-temp": (0, 0)}))["mark"] == "?"      # a central job that never finished


def test_an_old_future_or_foreign_run_history_is_not_used():
    h = history(**{"water-temp": (2, 0)})
    assert BR.usable_run_history(h, NOW)[0] is h
    for change, why in (({"windowEnd": ago(7)}, "more than 6 h"), ({"windowEnd": ago(-1)}, "after the assessment time"),
                        ({"windowEnd": None}, "no windowEnd"), ({"schema": "other"}, "is not pulse-run-history-v1")):
        doc, reason = BR.usable_run_history({**h, **change}, NOW)
        assert doc is None and why in reason


OPS = """2026-12-14T19:23:29.1Z ## brain-orchestrator executions (newest first)
2026-12-14T19:23:29.1Z | execution | kind | created | completed | succeeded | failed | running |
2026-12-14T19:23:29.1Z |---|---|---|---|---|---|---|
2026-12-14T19:23:29.1Z | brain-orchestrator-aaaaa | real | {c1} | {d1} | 1 | 0 | 0 |
| brain-orchestrator-bbbbb | real | {c2} | {d2} | 1 | 0 | 0 |
| brain-orchestrator-ccccc | dry-run | {c2} | {d2} | 0 | 1 | 0 |
| brain-orchestrator-ddddd | manual | {c2} | {d2} | 0 | 1 | 0 |
| brain-orchestrator-eeeee | real | {c3} | - | 0 | 0 | 1 |
| brain-orchestrator-fffff | real | {old} | {old} | 0 | 1 | 0 |
watchdog latch: CLEARED"""


def ops(**kw):
    t = {"c1": ago(1.2), "d1": ago(1.1), "c2": ago(2.2), "d2": ago(2.1), "c3": ago(0.2), "old": ago(30)}
    t.update(kw)
    return OPS.format(**t)


def test_ops_status_cycles_fill_box_two_for_in_process_brains_only():
    cycles = BR.parse_ops_status([ops()])
    assert [c["name"][-5:] for c in cycles] == ["eeeee", "aaaaa", "bbbbb", "ccccc", "ddddd", "fffff"]
    g = runs_clean("sector-intelligence", cycles=cycles)
    assert g["mark"] == "✓" and "orchestrator cycles (ops-status): 2 ok, 0 failed" in g["value"]   # dry-run, manual, running, old: ignored
    assert runs_clean("water-temp", cycles=cycles)["mark"] == "?"          # a job Brain is not credited with the orchestrator's cycles
    failed = BR.parse_ops_status([ops().replace("| brain-orchestrator-bbbbb | real | {0} | {1} | 1 | 0 | 0 |".format(ago(2.2), ago(2.1)),
                                                "| brain-orchestrator-bbbbb | real | {0} | {1} | 0 | 1 | 0 |".format(ago(2.2), ago(2.1)))])
    assert runs_clean("sector-intelligence", cycles=failed)["mark"] == "½"
    only_ignored = [c for c in cycles if c["name"].endswith(("ccccc", "ddddd", "eeeee", "fffff"))]
    assert runs_clean("sector-intelligence", cycles=only_ignored)["mark"] == "?"


def test_several_reports_merge_by_execution_name_and_a_completed_row_wins():
    later = ops().replace(f"| brain-orchestrator-eeeee | real | {ago(0.2)} | - | 0 | 0 | 1 |",
                          f"| brain-orchestrator-eeeee | real | {ago(0.2)} | {ago(0.1)} | 1 | 0 | 0 |")
    cycles = BR.parse_ops_status([ops(), later, ops()])
    assert len(cycles) == 6 and next(c for c in cycles if c["name"].endswith("eeeee"))["completed"] is not None
    assert "3 ok, 0 failed" in runs_clean("sector-intelligence", cycles=cycles)["value"]


def test_every_source_with_evidence_adds_up():
    ev = BR.read_evidence(full_evidence())          # water-temp: orchestrator executions 1 ok, 1 failed
    g = runs_clean("water-temp", ev=ev, hist=history(**{"water-temp": (2, 0)}))
    assert g["mark"] == "½" and "orchestrator executions: 1 ok, 1 failed" in g["value"] and "Pulse" in g["value"]
    assert runs_clean("depth", hist=history(depth=(5, 0)))["mark"] == "✗"         # no executor: never scheduled, whatever else says


def test_cli_takes_the_run_history_and_ops_status_files(tmp_path):
    snap, hist, rep, out = (tmp_path / n for n in ("snap.json", "hist.json", "ops.md", "out.json"))
    snap.write_text(json.dumps({"jobs": {}}))
    hist.write_text(json.dumps(history(**{"water-temp": (2, 0)})))
    rep.write_text(ops())
    assert BR.main(["--evidence", str(snap), "--run-history", str(hist), "--ops-status", str(rep), "--now", NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "--out", str(out)]) == 0
    doc = json.loads(out.read_text())
    src = doc["evidenceSources"]
    assert src["runHistory"]["used"] is True and len(src["runHistory"]["sha256"]) == 64 and src["opsStatus"] == {"files": 1, "cycles": 6}
    by = {r["brainId"]: r for r in doc["brains"]}
    assert by["water-temp"]["gateDetail"]["runsClean"]["mark"] == "✓"
    assert by["sector-intelligence"]["gateDetail"]["runsClean"]["mark"] == "✓"
    stale = tmp_path / "stale.json"
    stale.write_text(json.dumps({**history(**{"water-temp": (2, 0)}), "windowEnd": ago(8)}))
    BR.main(["--evidence", str(snap), "--run-history", str(stale), "--now", NOW.strftime("%Y-%m-%dT%H:%M:%SZ"), "--out", str(out)])
    doc = json.loads(out.read_text())
    assert doc["evidenceSources"]["runHistory"]["used"] is False
    assert {r["brainId"]: r for r in doc["brains"]}["water-temp"]["gateDetail"]["runsClean"]["mark"] == "?"
