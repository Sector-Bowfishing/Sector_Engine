# Wind lake batches: the two safeguards needed before batch 1 (2026-12-18, approved-work runner)

Scope: the open items 1 and 3 in the addendum of `2026-12-18-wind-lake-batches.md`. Code only, under the standing owner approvals. **Every batch stays
off; nothing was deployed, switched on or deleted.** With no batch on and none published before, the write set and the sealed artifact are byte-for-byte
what they were (the goldens from main f913dfaf still pass).

Cortex tooling was not available in this cloud session, so the briefing, `ops-check` and `data-check` were not run.

## What changed

1. **Old point states are removed.** When a batch that was live is turned off, the next run deletes what Wind wrote for its lakes
   (`states/wind`, the fleet slot and model version; the Publisher derives the snapshot copy). A lake of an enabled batch that gets no state in a run
   loses its old one the same way. The profile, validation and shared `lakeId` are never touched.
   - Which batches are live is read from what Wind itself published (`brains/wind` breakdowns.pointState), so a refused hand-off is retried and no
     extra database read is added.
   - If the batch's lakes cannot be read, nothing is deleted; the batch is kept as `pendingRemoval` and the reason is in `latestError`.
   - The deletes use paths and reasons the Publisher already allows for Wind (`LAKE_LEFT_FLEET`, `EVIDENCE_REMOVED`). No contract, rule or owner changed.
2. **No waves from a history that is too short.** For point lakes only: when the steady-wind duration stops at a missing hour, the surface and exposure
   are withheld with the flag `surfaceWithheldShortWindHistory`; the wind is still published. It applies for up to ~12 h after a batch is turned on, and
   after a later gap. The 4 live lakes keep the frozen rule unchanged.

Choice made: withhold rather than only flag, because a reader that ignores flags would show waves lower than they may be.

Also: CG-3.1-17 closed (registered in Cortex 3.2.0), and the ownership matrix note updated to match.

## Still open before batch 1

- Cloud Run only: write the live lakes' fleet, registry and health records before the point states, or cap the time spent on point lakes.
- Owner steps: the batch OK, the `POINT_STATE` readiness value and the knowledge release. Approving a batch now also means accepting that turning it off
  deletes its point states.
