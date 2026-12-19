# Wind's cutover sets the hourly cadence in the same step (2026-12-19, approved-work runner)

Scope: step 3 of the Wind switch-on batch (Sector_Ops #51, comment 7860723380), which Michael asked to have prepared (comment 7860550143). Hourly Wind on the Mac mini is his decision (comment
7860536067). Done under the standing approvals (items 1 to 3). Nothing live changes: no runtime reads the staged file, and Wind is in none of the three policies. Nothing was deployed or switched on.

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing and its standing checks were not run.

## What was missing
`hybrid_stage.py apply` wrote the three policies but not the run cadence. The Orchestrator grants on its hourly tick, and Wind had only `staleAfterHours` 1.5, so a new grant would wait 90 minutes:
at most 12 cycles a day, not 24. A test now runs the real cooldown and grant code over a day of ticks and gets 12 without the setting and 24 with it. That covers the cadence only, not the start limit
(see Limits).

## What changed
| Change | Why |
|---|---|
| A staged fragment may carry `freshness.dueAfterHours`; Wind's has 0.75, the value Lake uses for an hourly run | No policy or manifest file has to be edited by hand at the cutover |
| `apply` rewrites only Wind's `freshness` object, then parses the file and compares it | `control_manifest.json` is hand-formatted |
| `check` fails for a live Brain whose approvalRef is not `owner-approval-<date>/…`, or whose cadence differs from the one its fragment names (only Wind's names one) | A draft cutover with a placeholder approval fails CI |
| Three Wind blockers reworded | The archive is seeded and reads CONTINUOUS, Pulse's `wind-central` passes `--read-rtdb`, and the shadow job exists. What is still open is named |

## Limits
- **Wind must be switched on with `--max-starts-per-cycle 4`.** At the default 2, Lake and Wind are both due every hour, take both starts, and Sector Intelligence is never granted: 0 runs a day
  in the reviewer's simulation, against 4 at a limit of 4. The owner's batch (comment 7860723380, step 6) already uses 4. It is now in the staged blockers and the plan too.
- The cutover PR still needs two hand edits: emptying Wind's `blockers`, and updating the tests that pin which Brains are live and Wind's 90-minute cooldown.
- Sector Ops' internal-operation status uses the same cadence, so it may read Wind as `NOT_VERIFIED` between runs: it allows 1.5 x 0.75 h, and a result is about an hour old when published. Lake has the
  same setting.
- 24 runs a day is exactly the execution control's default `maxRunsPerDay`. A manual run on the same day would cost the last scheduled one. Lake has the same setting.
- An hourly run does not fix the known age problem: a result is published in the cycle after it is made, so Wind may count as stale for part of each hour.
- No retention job for Wind exists in Pulse's catalog yet. The shadow window does not need it (the seed holds no raw weather files), but the archive then grows.
- If a Wind result ever leaves out the part published last, the Publisher refuses it and every Brain stops (`2026-12-19-publisher-split-sections.md`). Close that before Wind is switched on.

## Review
Round 1 (26189937): NOT CLEAN, one medium (the start limit above), five low. All fixed: the placeholder guard matched only the word "PENDING", its advice could not work, and this record overstated what the
guard covers and what stays manual. Two untested safety checks now have tests.
