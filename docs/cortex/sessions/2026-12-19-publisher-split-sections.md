# The Publisher accepts consecutive publications that change different sections (2026-12-19, approved-work runner)

Scope: the gap recorded in `2026-12-19-publisher-unlock-tool.md`. Done under the standing approvals (items 1 to 3). Nothing was deployed; no score, rubric, validation status, switch, schedule or
customer path changed. It takes effect only with a Publisher deploy, which is the owner's.

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing and its standing checks were not run.

## What was wrong
Before it writes, the Publisher checks that the live `publication` record is the one it last put there. `LivePublisher._expected_previous` worked that out from the heads of the sections that changed
in the new artifact. The live record names the last publication, whichever section that one changed, so the check was wrong both ways:

| Case (reproduced on made-up artifacts) | Before | Now |
|---|---|---|
| One artifact changes only section X, the next only section Y | `PRECONDITION_FAILED`; the watchdog then halts every Brain | Published |
| Something put an OLDER publication record back, and the next artifact changes only a section that record covers | Published over it | `PRECONDITION_FAILED` |

## What changed
When a changed section already has a live head, the expected record is the newest live head over all the sections in the artifact, changed or not.

| Choice | Why |
|---|---|
| Only the new artifact's sections count, so one that leaves out the last published section is still refused, as before | Accepting it would let a later rollback restore an older publication than the one just before it (review round 1) |
| If any of the artifact's heads moved since it was evaluated, checked again under the lock, the Publisher answers `LOCK_BUSY` and writes nothing | Another run published meanwhile, so what is changed or older was judged on an old baseline (review rounds 1 and 2). No record is written, so nothing halts on that pass. On the next one, an artifact that is now older than the baseline is refused for good and the watchdog halts, as for any older artifact. This also closes a case already on main, where the older artifact replaced the newer one |
| Two publications in the same second are ordered by when their artifacts were generated, then by id. A record's `previousPublishId`, which a rollback uses, follows the same order | Head times have whole seconds and ids are random. With more heads counted, a tie could otherwise pick the wrong one |
| The acknowledgement rule for a section's first publication is unchanged | It is the owner's review of what was live |

`publisher_unlock.py` is unchanged: its rehearsal runs the deployed Publisher's own code. Its last check keeps its own ordering, without the same-second rule, so for such a pair it may refuse an unlock. One of its tests used this bug as its example of a failing publish; it now uses a bad read-back.

## Not known
Whether this ever happened in production: no store or database was read. Tested with in-memory and fake-GCS stores and a fake database only.

## Cost
One small read for each unchanged section and one more for every section under the lock, per publication; none for a skip.

## Limits left (found in review)
- An artifact that leaves out the last published section is still refused, and the watchdog then halts every Brain. The Wind, Clarity, Fish and flat builders leave a section out when it has nothing to write.
- If the Publisher's clock goes back by more than the gap between two publications, a rarely changing section can stay "newest" and later publications are refused. Before, only a Brain whose
  changed sections included that one was affected.
- Already on main: if a head write fails with a storage error after a verified publish, nothing is quarantined and a later publish can skip a section wrongly.
  New here: after such a failure an older artifact can also replace the newer section, where the old check refused. It takes a storage error and an out-of-order artifact.
- If two artifacts are published in the same second and the second was generated earlier, the next one can still be refused.

## Review
Round 1 (878b8c6e): NOT CLEAN, two medium, five low. That version listed every head of the Brain, later in the run. It was narrowed as described above.

Round 2 (ca174578): NOT CLEAN, two medium, two low. An overlapping run that changed only a section held unchanged here could still be overwritten, and this record said otherwise. Fixed with the
`LOCK_BUSY` rule above; the rollback target now uses the same order too.

Round 3 (a84b9023): the code had nothing blocking; one sentence here was false ("nothing halts") and is corrected. The check under the lock and the test of the rollback order were added from its
low findings.

Round 4 (bf52064f): CLEAN. Its note on the head-write limit was applied here.
