"""Why /brains/water-clarity/lastSuccessfulRun can be weeks old while Water Clarity publishes every day (Sector_Ops #51, 2026-12-19): the registry section's only
daily change is its own clocks, which are volatile, so the Publisher skips that section and republishes only the lake states. Freshness must therefore come from
the publication record (operational_truth.newest_success), never from this field alone. Synthetic and offline."""
import datetime as dt
import json
from unittest import mock

import clarity_support as S
import run
from sector_brain_platform.publisher import local_shadow_stack

LAKES = {"Guntersville|AL": S.GUNT, "Kentucky Lake|KY": S.KY}


def _artifact(day, prev=None):
    """One real partial run (2 of 3 lakes) on 2026-10-`day`; `prev` = the artifact whose slots are live."""
    at = dt.datetime(2026, 10, day, 6, 30, tzinfo=dt.timezone.utc)

    class Clock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return at
    reads = None
    if prev is not None:
        slots = {m["path"].split("/")[2]: {"slots": {"waterClarity": m["value"]}} for s in prev["sections"] for m in s["mutations"]
                 if m["path"].startswith("/lakeFleet/") and m["path"].endswith("/slots/waterClarity")}
        reads = {"brains/water-clarity/version": S.cb.BRAIN_VERSION, "brains/water-clarity/lastSuccessfulRun": "2026-10-01T06:30:00Z", "lakeFleet": slots}
    engine = {k: {**v, "generatedAt": f"2026-10-{day:02d}T06:29:00Z"} for k, v in LAKES.items()}
    with mock.patch.object(run.dt, "datetime", Clock):
        _, t, rc = S.real_run_updates(engine=lambda lake: engine[lake["id"]], reads=reads, argv=("--artifact-bucket", "b", "--lakes", ",".join(LAKES)))
    assert rc == 0
    return json.loads(t.store.get(next(iter(t.store.list("artifacts/water-clarity/")))))


def test_a_steady_day_republishes_the_lake_states_but_not_the_registry_clock():
    stack, a, plans = local_shadow_stack(), None, []
    for day in (10, 11, 12):                     # day 10 registers the Brain, day 11 sees it registered, day 12 is the steady state
        a = _artifact(day, a)
        res = stack.publisher.evaluate_reference(stack.writer("water-clarity").write(a))
        plans.append((res, set((res.plan.updates if res.plan else {}))))
    res, keys = plans[-1]
    assert {s["artifactSchema"]: s["result"] for s in res.record["sections"]}["clarity-registry-v1"] == "SKIP"
    assert any(k.endswith("/states/waterClarity") for k in keys)                          # the lakes are published
    assert "brains/water-clarity/publication" in keys                                     # and the publication record moves
    assert "brains/water-clarity/lastSuccessfulRun" not in keys                           # the registry's own clock does not
    assert "brains/water-clarity/lastSuccessfulRun" in plans[0][1]
