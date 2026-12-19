# Wind lake batches: the two safeguards needed before batch 1 (2026-12-18, approved-work runner)

Scope: the open items 1 and 3 in the addendum of `2026-12-18-wind-lake-batches.md`. Code only, under the standing owner approvals. **Every batch stays
off; nothing was deployed, switched on or deleted.** With no batch on and none published before, the write set and the sealed artifact are byte-for-byte
what they were (the goldens from main f913dfaf still pass).

Cortex tooling was not available in this cloud session, so the briefing, `ops-check` and `data-check` were not run.

## What changed

1. **Old point states are removed.** Any lake that had a point state and gets none in a run loses the old one: its batch was turned off or refused, it
   moved to another batch, it left the directory, or it failed (one failed run is enough; the state returns when it works again). Wind deletes `states/wind`, the fleet slot and the model version; the Publisher
   derives the snapshot copy. The profile, validation, shared `lakeId` and the per-bank archive file stay.
   - Which lakes have one is read from what Wind itself published (`brains/wind` breakdowns.pointState.lakeKeys), so a refused hand-off is retried and
     no extra database read is added.
   - A mistake in the setting also removes the point states until it is fixed. The live lakes are unaffected.
   - The deletes use paths and reasons the Publisher already allows for Wind (`LAKE_LEFT_FLEET`, `EVIDENCE_REMOVED`). No contract, rule or owner changed.
2. **No waves from a history that is too short.** For point lakes only: when the steady-wind duration stops at a missing hour, the surface and exposure
   are withheld with the flag `surfaceWithheldShortWindHistory`; the wind is still published. It applies for up to ~12 h after a batch is turned on, and
   after a later gap. The 4 live lakes keep the frozen rule unchanged.

Choice made: withhold rather than only flag, because a reader that ignores flags would show waves lower than they may be.

Also: CG-3.1-17 closed (registered in Cortex 3.2.0), and the ownership matrix note updated to match.

## Still open before batch 1

- Cloud Run only: write the live lakes' fleet, registry and health records before the point states, or cap the time spent on point lakes.
  **Done:** the time is capped (`2026-12-18-wind-point-time-budget.md`).
- Do not switch from sealed to direct mode and turn a batch off in the same step: direct mode has its own memory and would miss those states.
- `assessment/build.py` describes a withheld state as "no analysis history" and assumes 6 h of steady wind. Only tests and scenarios use it today.
- Owner steps: the batch OK, the `POINT_STATE` readiness value and the knowledge release. Approving a batch now also means accepting that turning it off
  deletes its point states.

## Review

Round 1 (bcac6e4d): CHANGES NEEDED, 0 HIGH, 2 MEDIUM, 7 LOW; no effect with every batch off. The first version remembered batch ids, so a lake that moved
out of a batch that stayed on kept its old state for good. It now remembers the lakes. Tests were added for the runner's own path, a failed delete, a lake
changing batches and the forecast case.

Round 2 (6117b111): CLEAN, 3 LOW. All applied: malformed remembered keys are ignored, a failed delete remembers every lake it was for, and wording.
