# The owner tool that unlocks a Brain after a failed publish (2026-12-19, approved-work runner)

Scope: the gap recorded in `2026-12-19-wind-first-publish-tool.md`: no owner command lifted a Publisher quarantine or a stuck lock, for any Brain, while either one makes the watchdog halt all of
them. Done under the standing approvals (items 1 to 3). Nothing was run, switched on or deployed; no score, rubric, validation status, schedule or customer path changed, and no image code changed.

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing and its standing checks were not run.

## What it is
`tools/ops/publisher_unlock.py`, for the owner in Cloud Shell: `show` (read-only), `unlock` (go forward) and `rollback` (go back, the existing `LivePublisher.rollback`).

## Choices, and why
| Choice | Why |
|---|---|
| Before offering either way, the real Publisher runs against the real data with every write kept in memory | Lifting a marker when the next publish would fail only halts every Brain again. A rehearsal answers that with the Publisher's own rules instead of a second copy of them |
| `unlock` is refused unless the rehearsed next pass publishes, recovers, skips or asks for a first-publish review | Fail closed |
| With nothing waiting there is no publish to rehearse, so the live publication must match the Publisher's newest record | A stuck lock would otherwise be impossible to lift while cycles are halted |
| `rollback` says which artifact is taken next | An artifact whose publish never completed stays in the queue, so it is published again after a rollback. That is how the Publisher already works; the tool only says it |
| Markers are replaced only if unchanged since they were read, and the old document is kept inside | No overwriting another run; the evidence stays |
| Scheduler paused, nothing running, lock older than the watchdog's limit, typed confirmation, checks repeated after the prompt | The lock exists to stop two publishes at once |
| Only the tool's own two files may differ from the Publisher's deployed commit | The rehearsal needs the deployed code, and the deployed commit may be older than the tool |

## Not known
Tested with the real Publisher code, in-memory and fake-GCS stores and a fake database. Not tried against Google Cloud. How long a rehearsal takes for a 648-lake Brain is not measured.
