"""ops_status: execution classification, the deploy-engine cycle gate, leak-free output, read-only transport. Offline (fake fetch)."""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import ops_status as S  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
NOW = dt.datetime(2026, 11, 10, 7, 0, tzinfo=dt.timezone.utc)


def ex(name, created, ok=True, dry=False, done=True, args=True, failed=0):
    c = {"image": "x"}
    if args:
        c["args"] = ["--publish-health"] + (["--dry-run"] if dry else [])
    return {"name": f"projects/p/locations/r/jobs/brain-orchestrator/executions/{name}", "createTime": created,
            "completionTime": created if done else None, "succeededCount": 1 if (ok and done) else 0,
            "failedCount": failed if failed else (0 if ok else 1), "runningCount": 0 if done else 1, "template": {"containers": [c]}}


def rows(*e):
    return [S.classify(x) for x in e]


def test_pinned_constants_match_the_platform():
    sys.path.insert(0, os.path.join(ROOT, "jobs", "brain_platform"))
    from sector_brain_platform import cycle_watchdog as WD, execution_control as EC
    assert S.LATCH_KEY == WD.LATCH_KEY
    assert S.CONTROL_NODE == EC.NODE


def test_classify_kinds():
    assert S.classify(ex("a", "2026-11-10T05:50:00Z"))["kind"] == "real"
    assert S.classify(ex("b", "2026-11-10T05:50:00Z", dry=True))["kind"] == "dry-run"
    assert S.classify(ex("c", "2026-11-10T05:50:00Z", args=False))["kind"] == "unknown"
    assert S.classify({"name": "d"})["kind"] == "unknown"
    # no --dry-run visible but not started at the :50 schedule minute: never the real cycle (fails closed if overrides are hidden)
    assert S.classify(ex("m", "2026-11-10T05:37:00Z"))["kind"] == "manual"
    assert S.classify(ex("a", "2026-11-10T05:50:00Z"))["name"] == "a"


def test_gate_passes_on_a_recent_successful_real_cycle_with_no_latch():
    ok, why = S.gate(rows(ex("real1", "2026-11-10T05:50:00Z")), "none", NOW, 3)
    assert ok and why == []
    assert S.gate(rows(ex("real1", "2026-11-10T05:50:00Z")), "CLEARED", NOW, 3)[0]


def test_gate_skips_newer_dry_runs_and_a_running_cycle():
    r = rows(ex("dry", "2026-11-10T06:30:00Z", dry=True), ex("running", "2026-11-10T06:50:00Z", done=False),
             ex("real1", "2026-11-10T05:50:00Z"))
    assert S.gate(r, "none", NOW, 3)[0]


def test_gate_ignores_manual_runs_and_refuses_when_only_manual_runs_exist():
    assert S.gate(rows(ex("man", "2026-11-10T06:37:00Z"), ex("real1", "2026-11-10T05:50:00Z")), "none", NOW, 3)[0]
    ok, why = S.gate(rows(ex("man", "2026-11-10T06:37:00Z")), "none", NOW, 3)
    assert not ok and "no completed real" in why[0]


def test_gate_refuses_a_cancelled_cycle():
    e = ex("c1", "2026-11-10T05:50:00Z")
    e["cancelledCount"] = 1
    assert not S.gate(rows(e), "none", NOW, 3)[0]


def test_gate_refuses_halted_or_unreadable_latch():
    r = rows(ex("real1", "2026-11-10T05:50:00Z"))
    for latch in ("HALTED", "unreadable", "unrecognised"):
        ok, why = S.gate(r, latch, NOW, 3)
        assert not ok and any("latch" in w for w in why)


def test_gate_refuses_failed_stale_missing_or_unknown():
    assert not S.gate(rows(ex("bad", "2026-11-10T05:50:00Z", ok=False)), "none", NOW, 3)[0]
    assert not S.gate(rows(ex("old", "2026-11-10T02:50:00Z")), "none", NOW, 3)[0]
    assert not S.gate(rows(ex("dry", "2026-11-10T05:50:00Z", dry=True)), "none", NOW, 3)[0]
    assert not S.gate([], "none", NOW, 3)[0]
    # an execution whose args are not visible is never assumed real, even if an older real one succeeded
    ok, why = S.gate(rows(ex("unk", "2026-11-10T06:50:00Z", args=False), ex("real1", "2026-11-10T05:50:00Z")), "none", NOW, 3)
    assert not ok and "cannot tell" in why[0]
    # a newer FAILED real cycle wins over an older success
    assert not S.gate(rows(ex("bad", "2026-11-10T06:50:00Z", ok=False), ex("real1", "2026-11-10T05:50:00Z")), "none", NOW, 3)[0]


def test_remote_config_lines_are_filtered_to_the_known_shape():
    entries = [{"timestamp": "2026-11-10T06:00:00.123Z", "textPayload": "x [remote-config] refresh outcome=ok status=200 parameters=2 conditions_tiles_v1=present"},
               {"timestamp": "2026-11-10T05:00:00Z", "textPayload": "unrelated user@example.com line"},
               {"timestamp": "2026-11-10T04:00:00Z", "textPayload": "[remote-config] refresh outcome=http-error status=403 secret=ya29.AAAA/BBB"}]
    out = S.remote_config_lines(entries)
    assert out[0] == "2026-11-10T06:00:00Z [remote-config] refresh outcome=ok status=200 parameters=2 conditions_tiles_v1=present"
    assert len(out) == 2 and out[1].endswith("outcome=http-error status=403")
    assert "ya29" not in " ".join(out) and "example.com" not in " ".join(out)


class Fake:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, url, body=None):
        self.calls.append((url, body))
        for frag, (status, doc) in self.routes.items():
            if frag in url:
                return status, (json.dumps(doc).encode() if doc is not None else b"")
        return 404, b""


def routes(execs, latch=(404, None)):
    return {"/jobs/brain-orchestrator/executions": (200, {"executions": execs}), "/o/exports%2Forchestrator%2Fwatchdog%2Fhalt.json": latch,
            "cloudscheduler": (200, {"state": "ENABLED", "schedule": "50 * * * *", "lastAttemptTime": "2026-11-10T06:50:00Z"}),
            "/services/sector-engine/revisions/": (200, {"labels": {"commit": "9bb11233abcd"}}),
            "/services/sector-engine": (200, {"trafficStatuses": [{"revision": "sector-engine-00056-9s2", "percent": 100}]}),
            "entries:list": (200, {"entries": [{"timestamp": "2026-11-10T06:00:00Z", "textPayload": "[remote-config] refresh outcome=ok status=200"}]}),
            "firebaseio.com": (200, {"state": "ENABLED", "approvalRef": "ref-1", "brains": {"wind": {"enabled": True}, "lake": {"enabled": False}}})}


def run(argv, fake):
    lines = []
    code = S.main(argv, fetch=fake, now=NOW, out=lines.append)
    return code, "\n".join(lines)


def test_gate_cli_pass_and_refuse():
    code, text = run(["gate"], Fake(routes([ex("real1", "2026-11-10T05:50:00Z")])))
    assert code == 0 and "GATE PASSED" in text and "watchdog latch: none" in text
    code, text = run(["gate"], Fake(routes([ex("real1", "2026-11-10T05:50:00Z")], latch=(200, {"state": "HALTED", "at": "x"}))))
    assert code == 1 and "GATE REFUSED: watchdog latch is HALTED" in text
    code, text = run(["gate"], Fake(routes([ex("real1", "2026-11-10T05:50:00Z")], latch=(403, None))))
    assert code == 1 and "HTTP 403" in text


def test_gate_cli_refuses_when_executions_are_unreadable():
    r = routes([])
    r["/jobs/brain-orchestrator/executions"] = (403, None)
    code, text = run(["gate"], Fake(r))
    assert code == 1 and "executions not readable (HTTP 403)" in text


def test_report_reads_only_and_prints_no_identity():
    fake = Fake(routes([ex("real1", "2026-11-10T05:50:00Z"), ex("dry1", "2026-11-10T05:40:00Z", dry=True)]))
    code, text = run(["report", "--remote-config-log", "--rtdb"], fake)
    assert code == 0
    assert "| real1 | real |" in text and "| dry1 | dry-run |" in text
    assert "ENABLED 50 * * * *" in text and "sector-engine-00056-9s2 (100% traffic, commit label 9bb11233abcd)" in text
    assert "enabled Brains wind" in text and "[remote-config] refresh outcome=ok status=200" in text
    assert "gserviceaccount" not in text and "@" not in text
    # read-only: every call is a GET except the Logging entries:list query
    assert all(body is None or url.endswith("entries:list") for url, body in fake.calls)


def test_report_without_rtdb_does_not_touch_the_database():
    fake = Fake(routes([ex("real1", "2026-11-10T05:50:00Z")]))
    code, text = run(["report"], fake)
    assert code == 0 and "execution control: not read" in text
    assert not any("firebaseio.com" in url for url, _ in fake.calls)
    logs = [body["filter"] for url, body in fake.calls if "entries:list" in url]         # only the Publisher's own platform log
    assert len(logs) == 1 and 'job_name="brain-publisher"' in logs[0] and "varlog%2Fsystem" in logs[0] and 'timestamp>="2026-11-09T07:00:00Z"' in logs[0]


def test_missing_token_refuses(monkeypatch):
    monkeypatch.delenv("OPS_STATUS_ACCESS_TOKEN", raising=False)
    lines = []
    assert S.main(["gate"], out=lines.append) == 1 and "refused" in lines[0]


def phase(name, **n):
    return "[cycle-profile] phase " + json.dumps({"phase": name, "seconds": 1.5, **n})


def failed_routes(status_doc, texts, **kw):
    """One failed and one good cycle; log entries come back newest first, as orderBy asks."""
    r = {"/executions/bad1/tasks": (200, {"tasks": []}), "/executions/bad1": (200, status_doc)}
    r.update(routes([ex("bad1", "2026-11-10T06:50:00Z", ok=False), ex("good1", "2026-11-10T05:50:00Z")], **kw))
    r["entries:list"] = (200, {"entries": [{"textPayload": t, "logName": f"projects/p/logs/run.googleapis.com%2F{'varlog%2Fsystem' if 'emory limit' in t else 'stdout'}"} for t in reversed(texts)]})
    return r


def test_report_says_a_failed_cycle_was_killed_for_memory_and_where():
    doc = {"conditions": [{"type": "Completed", "state": "CONDITION_FAILED", "message": "Task x failed for a@b.com: The container was terminated on signal 9."}]}
    fake = Fake(failed_routes(doc, [phase("jobsSync", cgroupPeakMiB=300.5), phase("plan", cgroupPeakMiB=1010),
                                    "Memory limit of 1024 MiB exceeded with 1031 MiB used. Consider raising it."]))
    code, text = run(["report"], fake)
    assert code == 0
    assert "bad1 (real) failed: container terminated on signal 9; memory limit of 1024 MiB exceeded with 1031 MiB used" in text
    assert text.index("jobsSync seconds=1.5 cgroupPeakMiB=300.5") < text.index("plan seconds=1.5 cgroupPeakMiB=1010")
    assert "good1 (real) succeeded, for comparison" in text
    assert "@" not in text and "Consider" not in text
    assert all(body is None or url.endswith("entries:list") for url, body in fake.calls)


def test_log_reasons_name_the_exception_in_one_entry_or_many_and_never_its_message():
    tb = ['Traceback (most recent call last):', '  File "/app/orchestrate.py", line 1189, in <module>', '    sys.exit(main(token="ya29.SECRET"))',
          '  File "/app/sector_brain_platform/rtdb.py", line 120, in __call__', "sector_brain_platform.rtdb.BrainRtdbError: GET https://x?access_token=ya29.SECRET"]
    want = ["exception BrainRtdbError at rtdb.py:120 in __call__ (last one logged; it may have been handled)"]
    later = ["SecretTokenError leaked", "JohnSmithException: hi", "OtherError: handled echo"]        # message lines / later log lines: never searched
    for texts in (tb, ["\n".join(tb)], tb + later, ["\n".join(tb + later)]):
        assert S.log_reasons(own(*texts)) == want
    assert S.log_reasons(own(*tb[:-1], "something odd", "SecretTokenError: x"))[0].startswith("exception (class not recognised) at rtdb.py:120")


def own(*texts):
    return [(t, False) for t in texts]


def test_a_failed_brains_output_is_never_the_cycles_cause():
    tail = own("✗ clarity-brain [SCHEDULE] e_tile user@example.com terminated on signal 9", "Memory limit of 512 MiB exceeded with 520 MiB used",
               "The child was terminated on signal 9", S.TRACEBACK, '  File "/app/run.py", line 77, in main', "ValueError: bad tile")
    assert S.log_reasons(tail) == ["Brain clarity-brain [SCHEDULE] failed"]
    after = own(phase("execute"), S.TRACEBACK, '  File "/app/orchestrate.py", line 9, in main', "KeyError: 'x'")
    assert S.log_reasons(tail + after)[1].startswith("exception KeyError at orchestrate.py:9 in main")
    assert S.log_reasons(own("✗ user@example.com did something")) == []


def test_malformed_answers_never_stop_the_report():
    deep = "[cycle-profile] phase {" + '"a":[' * 100000 + "}"
    bad_log = [{"entries": [None]}, {"entries": 4}, [1], {"entries": {"a": 1}},
               {"entries": [{"textPayload": t} for t in (deep, phase("plan", selfPeakMiB=10 ** 400), '[cycle-profile] phase {"phase":5}', '[cycle-profile] phase {"phase":null}')]}]
    bad_status = [[1], "x", {"conditions": ["x"]}, {"conditions": 5}, {"lastAttemptResult": [1]}]
    bad_tasks = [[1], {"tasks": [None]}, {"tasks": 3}, {"tasks": [{"lastAttemptResult": {"status": "x"}}]}]
    for frag, docs in (("entries:list", bad_log), ("/executions/bad1", bad_status), ("/executions/bad1/tasks", bad_tasks)):
        for doc in docs:
            r = failed_routes({}, [])
            r[frag] = (200, doc)
            code, text = run(["report"], Fake(r))
            assert code == 0 and "Engine serving revision: sector-engine-00056-9s2" in text and ("bad1 (real) failed" in text or "bad1: explanation failed" in text)

    class Reset(Fake):
        def __call__(self, url, body=None):
            if "/executions/bad1" in url:
                raise ConnectionResetError("secret detail")
            return super().__call__(url, body)
    code, text = run(["report"], Reset(failed_routes({}, [])))
    assert code == 0 and "bad1: explanation failed (ConnectionResetError)" in text and "secret" not in text


def test_status_reasons_and_profile_rows_drop_anything_unrecognised():
    assert S.status_reasons(["failed with exit code 1 and token ya29.X", "some new wording", None]) == ["container exit code 1"]
    assert S.status_reasons(["terminated on signal 9, exit code 0"]) == ["container terminated on signal 9"]
    rows_ = S.profile_rows([phase("plan", cgroupPeakMiB=5, note="user@example.com", selfPeakMiB="x"), phase("a@b.com"), "[cycle-profile] phase {bad}", "other"])
    assert rows_ == ["plan seconds=1.5 cgroupPeakMiB=5"]


def test_unreadable_reasons_never_break_the_report_and_the_gate_reads_none():
    r = failed_routes({}, [])
    r["/executions/bad1"] = (403, None)
    r["entries:list"] = (403, None)
    code, text = run(["report"], Fake(r))
    assert code == 0 and "bad1 (real) failed: status not readable (HTTP 403); log not readable (HTTP 403)" in text
    assert "scheduler brain-orchestrator: ENABLED" in text
    fake = Fake(failed_routes({}, []))
    assert run(["gate"], fake)[0] == 1
    assert not any("entries:list" in u or "/executions/bad1" in u for u, _ in fake.calls)
    assert "no recognised reason" in run(["report"], Fake(failed_routes({}, [])))[1]


def end(name, at, text="Container called exit(0)."):
    return {"timestamp": at, "textPayload": text, "labels": {"run.googleapis.com/execution_name": name}}


def publisher(*pages, cycles=(), args=()):
    """The report's Publisher part for these log pages (each a whole answer)."""
    class Paged(Fake):
        def __call__(self, url, body=None):
            if "entries:list" not in url:
                return super().__call__(url, body)
            self.calls.append((url, body))
            return pages[min(sum("entries:list" in u for u, _ in self.calls), len(pages)) - 1]
    fake = Paged(routes(list(cycles) or [ex("real1", "2026-11-10T05:50:00Z")]))
    code, text = run(["report", *args], fake)
    assert code == 0 and "execution control: not read" in text                              # the report always goes on
    return text[text.index("brain-publisher: "):text.index("execution control")].rstrip().split("\n"), fake


def page(*entries, token=None):
    return 200, json.dumps({"entries": list(entries), **({"nextPageToken": token} if token else {})}).encode()


def test_publisher_job_name_matches_the_orchestrator():
    with open(os.path.join(ROOT, "jobs", "brain-orchestrator", "orchestrate.py"), encoding="utf-8") as fh:
        assert f'PUBLISHER_JOB = "{S.PUBLISHER_JOB}"' in fh.read()


def test_report_names_failed_publisher_runs_and_the_streak():
    lines, fake = publisher(page(end("p4", "2026-11-10T06:56:00.123456789Z", "Container called exit(1)."),
                                 end("p3", "2026-11-10T05:56:01Z", "Container terminated on signal 9."),
                                 end("p3", "2026-11-10T05:56:00Z", "Memory limit of 1024 MiB exceeded with 1031 MiB used. Consider a@b.com"),
                                 end("p2", "2026-11-10T04:56:00Z"), end("p1", "2026-11-10T03:56:00Z", "Container called exit(1).")))
    assert lines == ["brain-publisher: 4 runs in the last 24 h of its log: 1 exited 0, 3 failed, 0 unclear; the newest 2 failed in a row (2026-11-10T06:56:00Z)."
                     " Exit 0 does not prove that anything was published",
                     "  p4 failed at 2026-11-10T06:56:00Z: exit code 1",
                     "  p3 failed at 2026-11-10T05:56:01Z: container terminated on signal 9; memory limit of 1024 MiB exceeded with 1031 MiB used",
                     "  p1 failed at 2026-11-10T03:56:00Z: exit code 1"]
    body = next(b for u, b in fake.calls if "entries:list" in u)
    assert body["orderBy"] == "timestamp desc" and 'resource.type="cloud_run_job"' in body["filter"]


def test_only_five_failed_publisher_runs_are_listed():
    lines, _ = publisher(page(*(end(f"p{i}", f"2026-11-10T0{i}:00:00Z", "Container called exit(1).") for i in range(7))))
    assert len(lines) == 7 and lines[1].startswith("  p6 ") and lines[-1] == "  2 older failed runs not listed"


def test_a_failure_line_is_never_undone_by_an_exit_0():
    bad, good = end("p1", "2026-11-10T06:56:00Z", "Terminating task because it has reached the maximum timeout of 1200 seconds."), end("p1", "2026-11-10T06:57:00Z")
    for order in ((bad, good), (good, bad)):
        lines = publisher(page(*order))[0]
        assert "0 exited 0, 1 failed" in lines[0] and lines[1].endswith(": timeout")


def test_a_newer_unrecognised_run_is_not_hidden_by_an_older_exit_0():
    for text in ("Container failed to start", "Container called exit(-1)."):
        line = publisher(page(end("p2", "2026-11-10T06:56:00Z", text), end("p1", "2026-11-10T05:56:00Z")))[0][0]
        assert "1 exited 0, 0 failed, 1 unclear; the newest has no end this check recognises" in line
    line = publisher(page(end("p1", "2026-11-10T05:56:00Z")))[0][0]
    assert "the newest exited 0" in line and "succeeded" not in line


def test_an_empty_unreadable_or_odd_publisher_log_is_never_a_success():
    for answer in (page(), page(end("a@b.com", "2026-11-10T06:56:00Z"), end("p1", "bad time"), {})):
        assert publisher(answer)[0] == ["brain-publisher: no run found in the last 24 h of its log (this does not prove that none ran)"]
    assert publisher((403, b""))[0] == ["brain-publisher: log not readable (HTTP 403)"]
    for doc in ([1], {"entries": 4}, {"entries": [None]}, {"entries": [{"labels": "x"}]}):
        assert publisher((200, json.dumps(doc).encode()))[0][0].startswith("brain-publisher: log not understood (")


def test_publisher_log_pages_are_followed_and_a_cut_is_said():
    lines, fake = publisher(page(token="t1"), page(end("p1", "2026-11-10T06:56:00Z")))
    assert "the newest exited 0 (2026-11-10T06:56:00Z)" in lines[0]
    assert [b.get("pageToken") for u, b in fake.calls if "entries:list" in u] == [None, "t1"]
    lines, fake = publisher(page(token="more"))
    assert "does not prove" in lines[0] and "not read to its end" in lines[0]
    assert sum("entries:list" in u for u, _ in fake.calls) == S.LOG_PAGES


def test_the_gate_never_reads_the_publisher_log():
    fake = Fake(routes([ex("real1", "2026-11-10T05:50:00Z")]))
    code, text = run(["gate"], fake)
    assert code == 0 and "brain-publisher" not in text and not any("entries:list" in u for u, _ in fake.calls)


def hourly(*hours, **kw):
    return [ex(f"c{h}", f"2026-11-10T0{h}:50:00Z", **kw) for h in sorted(hours, reverse=True)]


def test_report_warns_when_successful_cycles_stop_starting_the_publisher():
    seen = page(end("p1", "2026-11-10T02:01:49Z"))                                           # started by the 01:50 cycle, which is not counted
    lines, fake = publisher(seen, cycles=hourly(1, 2, 3, 4, 5, 6))
    assert lines[-1].startswith("WARNING: no brain-publisher run since 2026-11-10T02:01:49Z, but at least 5 real cycles succeeded") and len(lines) == 2
    assert any("pageSize=10" in u for u, _ in fake.calls)
    lines, _ = publisher(seen, cycles=hourly(1, 2, 3, 4, 5, 6), args=["--executions", "1"])  # a short list does not switch the warning off
    assert "at least 5 real cycles" in lines[-1]
    assert publisher(seen, cycles=hourly(2, 3, 4))[0][-1].startswith("WARNING")              # exactly QUIET_CYCLES
    assert len(publisher(seen, cycles=hourly(1, 2, 3))[0]) == 1                              # one fewer


def test_only_real_successful_cycles_count_towards_the_publisher_warning():
    seen = page(end("p1", "2026-11-10T02:01:49Z"))
    for other in (hourly(4, dry=True), hourly(4, ok=False), hourly(4, done=False), hourly(4, args=False), [ex("m", "2026-11-10T04:37:00Z")],
                  [{**ex("c", "2026-11-10T04:50:00Z"), "cancelledCount": 1}]):
        assert not any("WARNING" in line for line in publisher(seen, cycles=hourly(2, 3) + other)[0])


def test_a_failed_or_unclear_publisher_run_still_counts_as_started():
    for text in ("Container called exit(1).", "Container failed to start"):
        assert not any("WARNING" in line for line in publisher(page(end("p1", "2026-11-10T06:56:00Z", text)), cycles=hourly(2, 3, 4, 5, 6))[0])


def test_no_publisher_run_at_all_warns_only_when_the_log_was_read_to_its_end():
    cycles = hourly(3, 4, 5, 6)
    assert publisher(page(), cycles=cycles)[0][-1].startswith("WARNING: no brain-publisher run in the last 24 h, but at least 4 real cycles")
    old = [ex(f"o{h}", f"2026-11-09T0{h}:50:00Z") for h in (3, 4, 5, 6)]                      # before the 24 h that were read
    assert not any("WARNING" in line for line in publisher(page(), cycles=old)[0])
    for answer in (page(token="more"), (403, b"")):
        assert not any("WARNING" in line for line in publisher(answer, cycles=cycles)[0])
