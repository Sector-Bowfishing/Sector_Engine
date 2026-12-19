# The Publisher accepts an artifact that leaves out the last published section (2026-12-19, approved-work runner)

Scope: the first limit in `2026-12-19-publisher-split-sections.md`, wanted before Wind goes on. Done under the standing approvals (items 1 to 3). Nothing was deployed; no score, rubric,
validation status, switch, schedule or customer path changed. It takes effect only with a Publisher deploy, which is the owner's.

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing and its standing checks were not run.

## What was wrong (reproduced on made-up artifacts)
| Case | Before | Now |
|---|---|---|
| The last publication changed section X; the next artifact leaves X out (the Wind, Clarity, Fish and flat builders do that when there is nothing to write) | `PRECONDITION_FAILED`; the watchdog then halts every Brain | Published |
| Rollback of a publication that changed section X, when the publication before it does not hold X | Reported `ROLLED_BACK`, and **deleted X's live data** | Refused (`NoRollbackTarget`), nothing written. The message names X's publication before that, if any |

The second case was already on main. It had to be closed here, because accepting the first case makes it more likely.

## What changed
- `PublishHistory.heads(brain)` lists every section baseline of a Brain. The expected live record, and a record's `previousPublishId` (the rollback target), now use the newest of them all.
- A run also waits (`LOCK_BUSY`, nothing written) when another run published a section this artifact leaves out while it was being prepared.
- No new permission: the Publisher job already lists `publishes/{brain}/` on every pass (`publication_requests.py`).

## Limits left
- A refused rollback leaves the Brain as it was, quarantine included. `tools/ops/publisher_unlock.py` is the other way out.
- The rollback guard works per section, not per path. If the previous artifact holds the section but not every lake in it, a rollback still deletes the missing lakes (already on main).
- A rollback leaves a first-published section's baseline behind (already on main). A later rollback of that section can then be refused although nothing would have been lost.
- A section's FIRST live publication is still refused, and every Brain halts, if another section was published alone after the owner acknowledged it and the artifact leaves that section out. The
  acknowledgement rule was left alone on purpose: it is the owner's review of what was live.
- The Publisher-clock, storage-error and same-second limits in the earlier record still apply. The clock and same-second limits are wider now: the newest baseline can be in any section of the Brain.

## Not known
Whether either case ever happened in production: no store or database was read. Tested with in-memory and fake-GCS stores and a fake database only.

## Review
Round 1 (ea79db1a): NOT CLEAN, one medium, five low. The rollback guard let through a section's first live publication, so a rollback that main refused would have deleted its data. The guard now
covers every changed section. Two redundant overrides were removed, two tests added, and the limits above corrected. The reviewer also ran 1,500 random publish and rollback sequences: none was
refused at publish, and every accepted rollback restored the state before it (main: 2,917 refusals, 736 wrong rollbacks).
