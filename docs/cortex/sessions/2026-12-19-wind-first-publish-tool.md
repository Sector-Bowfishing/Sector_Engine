# Wind's watched first publish: the owner tool (2026-12-19, approved-work runner)

Scope: the missing piece of the Wind switch-on batch (Sector_Ops #51, comment 7860723380, step 6: "Don't start this until the first-publish script is posted here"). Michael asked for that batch
to be prepared in comment 7860550143. Done under the standing approvals (items 1 to 3). Nothing was run, switched on or deployed; no score, rubric, validation status, schedule or customer path changed.

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing and its standing checks were not run.

## What it is
`tools/ops/wind_first_publish.py`, for the owner in Cloud Shell. `check` is read-only. `publish` runs the same checks, pauses the scheduler, shows the difference against live, asks for `ACK`, saves
the undo data, runs one Publisher pass for one artifact, reads every path back and resumes. `restore` is the undo. It refuses to run until a commit carrying Wind's approved cutover is merged and
deployed to both jobs, so on today's main it stops at the first check.

It follows the reviewed Water Temp script (comment 6890543318). In the repo instead of a comment, so it has tests and runs at the deployed commit.

## What differs from the Water Temp script, and why
| Change | Why |
|---|---|
| Several waiting artifacts are allowed; the oldest is published | Wind makes one an hour. The Water Temp rule (exactly one) would have to be met within the hour |
| Nothing to fill in | The approval reference and commit are read from the checkout and compared with both deployed jobs |
| Undo data is saved before the acknowledgement | A failed save then leaves nothing written |
| The acknowledgement is refused if live data moved after the difference was shown | So `ACK` means what was on the screen, and the undo data is right. Every planned path's value is compared again |
| It stops if the scheduler was already paused | It must not resume a pause somebody else made |
| It lists any section not covered yet | Wind normally seals every section each run, so this should be empty. One that arrives later stops Wind with `BASELINE_UNRECONCILED` until this is run again |
| `restore` needs neither the deployed commit nor the current cutover | An undo must work after a rollback |
| It keeps its own log, and reads the real state when it stops | Ctrl-C kills `tee`, and with it the recovery instructions. A dead Publisher may have written without recording |

## Not known
Tested with the real Publisher code, a sealed artifact from the real Wind code, an in-memory store, a fake database and a fake `gcloud`. Not tried against Google Cloud.

## Still needed before Wind's first publish
The 7-day shadow (not started; needs Michael's yes), the cutover PR (including the hourly setting), its deploy, and the Wind switch. Each is Michael's.

## Review
Round 1 (0da08ccc): NOT CLEAN, one high, four medium, four low. All fixed:
- Ctrl-C under `| tee` printed no recovery text (high). The tool now writes its own `run.log` and survives a dead terminal.
- A Publisher killed after writing but before recording: the output hid the change and the undo refused. It now reports what is live, and the undo accepts the live publication node as proof.
- A value changed at the `ACK` prompt was missed, because the difference's hash covers path names only.
- The undo was blocked from a rolled-back checkout.
- A failed publish also trips the watchdog, which the resume steps left out.
- The scheduler state was assumed, an earlier record could be taken for this run's, "run this again" was wrong while paused, and the docs described sections wrongly.

Round 2 (ff3baf47): NOT CLEAN, one medium, three low. All fixed:
- After a read-back mismatch or a killed Publisher, the printed resume steps would have halted every Brain again: clearing the watchdog does not lift the Publisher's quarantine or lock. The tool now
  reads both and says not to resume.
- A full disk hid the recovery text; a publish landing after Ctrl-C had no undo line; a long read came before the urgent lines.

## Gap found
No owner command lifts a Publisher quarantine or a stuck lock (`clear_quarantine` and `break_lock` are called only from the Publisher and tests). This affects every Brain, not only Wind.
