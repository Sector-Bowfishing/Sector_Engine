"""earlyRefresh (checklist nw4, redesigned 2026-12-08): Water Temp keeps its 6 h cadence and may start sooner only on a Weather CHANGE signal,
at most maxPerDay times, minIntervalMinutes apart, and only in start slots no other Brain needs."""
import datetime as dt

from sector_brain_platform import orchestration as O

NOW = dt.datetime(2026, 12, 8, 12, 0, tzinfo=dt.timezone.utc)
M = O.load_manifest()
WT = M["brains"]["water-temp"]


def weather(sig="abc123", change=2, watch=5):
    return {"weatherChange": {"changeLakeCount": change, "watchLakeCount": watch, "steadyLakeCount": 0, "signature": sig}}


def early(n, hour=1):
    return [{"brainId": "water-temp", "trigger": "DEPENDENCY_CHANGED", "startedAt": f"2026-12-08T{hour + i:02d}:00:00Z", "earlySignature": f"s{i}"}
            for i in range(n)]


def gate(**kw):
    args = dict(upstream_state=weather(), ledger_today=[], last_start=NOW - dt.timedelta(hours=3), now=NOW, last_early_signature=None)
    args.update(kw)
    return O.early_refresh_gate(WT, **args)


def test_manifest_keeps_the_6h_cadence_and_declares_bounded_early_starts():
    assert "dueAfterHours" not in WT["freshness"] and WT["freshness"]["staleAfterHours"] == 6
    assert O.due_after_hours(WT) == 6                                   # SCHEDULE: about 4 starts a day, as before nw4
    p = O.early_refresh_policy(WT)
    assert p["trigger"] == "DEPENDENCY_CHANGED" and p["from"] == "weather" and p["maxPerDay"] == 4 and p["minIntervalMinutes"] == 120
    assert p["yieldsStartSlots"] is True
    assert "DEPENDENCY_CHANGED" in WT["allowedTriggers"]
    edge = next(d for d in WT["dependencies"] if d["id"] == "weather")
    assert edge["requirement"] == "OPTIONAL" and edge["deferIfUpstreamStarted"] is False


def test_worst_case_day_stays_far_below_the_execution_control_default():
    p = O.early_refresh_policy(WT)
    assert 24 / O.due_after_hours(WT) + p["maxPerDay"] <= 8 < 24      # maxRunsPerDay default 24 (execution_control.DEFAULT_LIMITS)


def test_a_new_change_signature_starts_early_and_is_recorded():
    ok, why, sig = gate()
    assert ok and sig == "abc123" and "2 CHANGE lake" in why


def test_watch_or_steady_only_never_starts_early():
    for st in (weather(change=0, watch=9), weather(change=0, watch=0), {}, None, {"weatherChange": "x"}):
        ok, why, sig = gate(upstream_state=st)
        assert not ok and sig is None and "no CHANGE lake" in why


def test_the_same_signature_is_acted_on_once():
    ok, why, _ = gate(last_early_signature="abc123")
    assert not ok and "already acted on" in why


def test_max_per_day_caps_early_starts_but_not_scheduled_ones():
    ok, why, _ = gate(ledger_today=early(4))
    assert not ok and "maxPerDay 4" in why
    sched = [{"brainId": "water-temp", "trigger": "SCHEDULE", "startedAt": f"2026-12-08T0{h}:00:00Z"} for h in (0, 6)]
    ok, _, _ = gate(ledger_today=early(3) + sched)                     # scheduled starts do not use the early budget
    assert ok


def test_min_interval_since_the_last_start():
    ok, why, _ = gate(last_start=NOW - dt.timedelta(minutes=90))
    assert not ok and "minIntervalMinutes 120" in why
    assert gate(last_start=NOW - dt.timedelta(minutes=120))[0]
    assert gate(last_start=None)[0]


def test_early_starts_go_after_every_other_brain():
    order = ["lake-brain", "water-temp", "wind", "zeta"]
    trig = {"lake-brain": "SCHEDULE", "water-temp": "DEPENDENCY_CHANGED", "wind": "SCHEDULE"}
    assert O.early_last(order, trig, M) == ["lake-brain", "wind", "zeta", "water-temp"]
    trig["water-temp"] = "SCHEDULE"                                     # a scheduled Water Temp start keeps its place
    assert O.early_last(order, trig, M) == order


def test_brains_without_early_refresh_are_unchanged():
    for bid, b in M["brains"].items():
        if bid != "water-temp":
            assert O.early_refresh_policy(b) is None and not O.is_early_start(b, "DEPENDENCY_CHANGED"), bid
