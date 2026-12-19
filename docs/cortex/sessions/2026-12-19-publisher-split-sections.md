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
| The next artifact leaves section X out altogether | The same | Published |
| Something put an OLDER publication record back, and the next artifact changes only a section that record covers | Published over it | `PRECONDITION_FAILED` |

## What changed
The expected record is the newest live head over all the Brain's sections (`publishes/{brain}/_heads/`).

| Choice | Why |
|---|---|
| List the heads from the store, not only the new artifact's sections | A Brain may leave a section out. The Publisher already lists `publishes/{brain}/` on every pass, so it needs no new access |
| Two publications in the same second are ordered by when their artifacts were generated, then by id | Head times have whole seconds and ids are random. With all heads counted, a tie could otherwise pick the wrong one |
| A section's first publication is compared with the newest head when the Brain already has one, not with what its acknowledgement saw | That was already the rule when another changed section had a head. The acknowledgement itself is still required (`BASELINE_UNRECONCILED` without it) |

`publisher_unlock.py` is unchanged: it runs the deployed Publisher's own code. One of its tests used this bug as its example of a failing publish; it now uses a bad read-back.

## Not known
Whether this ever happened in production: no store or database was read. Tested with in-memory and fake-GCS stores and a fake database only.

## Cost
One more list and one small read per section for each publication, not for a skip.
