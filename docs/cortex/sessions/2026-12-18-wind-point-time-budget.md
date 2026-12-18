# Wind lake batches: time cap for point lakes on Cloud Run (2026-12-18, approved-work runner)

Scope: the last "Still open before batch 1" code item in `2026-12-18-wind-batch-off-cleanup.md`. Code only, under the standing owner approvals.
**Every batch stays off; nothing was deployed or switched on.** With no batch on, the write set and the sealed artifact are byte-for-byte what they were
(the goldens from main f913dfaf still pass). Nothing changes on the Mac mini, where there is no cap.

Cortex tooling was not available in this cloud session, so the briefing, `ops-check` and `data-check` were not run.

## What changed

- `lake_batches.PointBudget`: 150 s of point-lake work for the ingest and 150 s for publishing, only inside a Cloud Run job (`CLOUD_RUN_JOB` is set by
  Cloud Run itself). The job's limit is 900 s. The four live lakes took about 200 s in earlier measurements with one new NBM cycle; catching up missed
  cycles takes longer.
- The cap is asked between lakes, and between the forecast hours of a re-read made for point lakes alone. When it is used up, no new point work starts: the
  rest are counted in `pointErrors`, and the run goes on to the live lakes' fleet, registry and health records. Time spent on the live lakes is never counted.
- A lake left out while PUBLISHING is treated like any lake without a state this run, so its old state is removed instead of left looking current. A lake
  left out of the INGEST is still published, from its older archive data (marked stale by the usual rules) or as unavailable.

Choice made: cap the time rather than reorder the writes. The registry and the fleet rows count the point lakes, so writing them first would need a second write of
the same records.

## Limits

- One slow call can still overrun the cap (a download allows 4 tries of 120 s, and one forecast hour needs up to 9); only the next lake or forecast hour is stopped.
- Ingest works one forecast hour at a time for all point lakes, so if the cap is reached before a cycle is written, EVERY point lake misses that cycle.
  NBM and RTMA share the ingest cap, so a slow NBM can leave nothing for RTMA. If cloud use is ever approved, consider a separate RTMA share.
- Publishing takes lakes in a fixed order, so if a batch set is too big for the cap, the same lakes are left out every run.
- 150 s is an estimate, not a measurement: measure it on the first approved cloud run. This is a safeguard, not a way to run all 644 lakes on Google Cloud.

## Review

Round 1 (98f76371): CHANGES NEEDED, 0 HIGH, 2 MEDIUM, 3 LOW; no effect with every batch off. The point-only re-read kept downloading after the cap was
used up; it now stops. The limits above were corrected, and a redundant guard on the NBM re-read was removed.

Round 2 (20f409c1): 0 HIGH, 0 MEDIUM, 2 LOW. The same guard on the RTMA re-read was not redundant: it is restored, with a test. Wording corrected.

## Still open before batch 1

- Owner steps only: the shadow window, the batch OK, the `POINT_STATE` readiness value and the knowledge release.
- The notes on switching from sealed to direct mode and on `assessment/build.py` in `2026-12-18-wind-batch-off-cleanup.md` still stand.
