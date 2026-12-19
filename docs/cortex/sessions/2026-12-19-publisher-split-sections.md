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
| The heads are read at the same point as before | Reading them later let an older artifact replace a newer one when two Publisher runs overlap (review round 1) |
| Two publications in the same second are ordered by when their artifacts were generated, then by id | Head times have whole seconds and ids are random. With more heads counted, a tie could otherwise pick the wrong one |
| The acknowledgement rule for a section's first publication is unchanged | It is the owner's review of what was live |

`publisher_unlock.py` is unchanged: its rehearsal runs the deployed Publisher's own code. Its last check keeps its own ordering, without the same-second rule, so for such a pair it may refuse an unlock. One of its tests used this bug as its example of a failing publish; it now uses a bad read-back.

## Not known
Whether this ever happened in production: no store or database was read. Tested with in-memory and fake-GCS stores and a fake database only.

## Cost
One small read for each unchanged section, per publication; none for a skip.

## Limits left (found in review)
- An artifact that leaves out the last published section is still refused, and the watchdog then halts every Brain. The Wind, Clarity and flat builders leave a section out when it has nothing to write.
- If the Publisher's clock goes back by more than the gap between two publications, a rarely changing section can stay "newest" and later publications are refused. Before, only a Brain whose
  changed sections included that one was affected.
- Already on main: if a head write fails with a storage error after a verified publish, nothing is quarantined and a later publish can skip a section wrongly. In one case (the next artifact
  changes only other sections) the old check happened to refuse; now it publishes.
- Already on main: a run that finishes between this one's evaluation and its head read can be overwritten by older data. The window is unchanged.

## Review
Round 1 (878b8c6e): NOT CLEAN, two medium, five low. That version listed every head of the Brain, later in the run. It was narrowed as described above.
