# Wind lake batches: time cap for point lakes on Cloud Run (2026-12-18, approved-work runner)

Scope: the last "Still open before batch 1" code item in `2026-12-18-wind-batch-off-cleanup.md`. Code only, under the standing owner approvals.
**Every batch stays off; nothing was deployed or switched on.** With no batch on, the write set and the sealed artifact are byte-for-byte what they were
(the goldens from main f913dfaf still pass). Nothing changes on the Mac mini, where there is no cap.

Cortex tooling was not available in this cloud session, so the briefing, `ops-check` and `data-check` were not run.

## What changed

- `lake_batches.PointBudget`: 150 s of point-lake work for the ingest and 150 s for publishing, only inside a Cloud Run job (`CLOUD_RUN_JOB` is set by
  Cloud Run itself). The job's limit is 900 s and the four live lakes take about 200 s.
- The cap is asked between lakes. When it is used up, no new point lake starts: the rest are counted in `pointErrors`, and the run goes on to the live lakes'
  fleet, registry and health records. Time spent on the live lakes is never counted.
- A lake left out is treated like any lake without a state this run, so its old state is removed instead of left looking current.

Choice made: cap the time rather than reorder the writes. The registry and the fleet rows count the point lakes, so writing them first would need a second write of
the same records.

## Limits

- One call that hangs can still overrun the cap; only the next lake is stopped. The same holds for the one point-only NBM re-read (about 3 minutes), which
  starts only while time is left and only when the live lakes needed no NBM download of their own for that cycle.
- Lakes are taken in a fixed order, so if a batch set is too big for the cap, the same lakes are left out every run. 150 s is an estimate, not a
  measurement: measure it on the first approved cloud run. This is a safeguard, not a way to run all 644 lakes on Google Cloud.

## Still open before batch 1

- Owner steps only: the shadow window, the batch OK, the `POINT_STATE` readiness value and the knowledge release.
- The notes on switching from sealed to direct mode and on `assessment/build.py` in `2026-12-18-wind-batch-off-cleanup.md` still stand.
