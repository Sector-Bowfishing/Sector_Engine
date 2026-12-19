# The owner tool that unlocks a Brain after a failed publish (2026-12-19, approved-work runner)

Scope: the gap recorded in `2026-12-19-wind-first-publish-tool.md`: no owner command lifted a Publisher quarantine or a stuck lock, for any Brain, while either one makes the watchdog halt all of
them. Done under the standing approvals (items 1 to 3). Nothing was run, switched on or deployed; no score, rubric, validation status, schedule or customer path changed, and no image code changed.

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing and its standing checks were not run.

## What it is
`tools/ops/publisher_unlock.py`, for the owner in Cloud Shell: `show` (read-only) and `unlock`. It writes only under `publishes/` in the artifact store (the two markers and, after a run that died
late, the baseline heads). It cannot write the Brain database.

## Choices, and why
| Choice | Why |
|---|---|
| First the real Publisher runs against the real data with every write kept in memory | Lifting a marker when the next publish would fail only halts every Brain again. A rehearsal answers that with the Publisher's own rules, not a second copy of them |
| Every waiting artifact is rehearsed, in order. `unlock` is refused if any of them would fail, or if live would not match the Publisher's newest record at the end | One pass takes several artifacts, and a skip compares with the records only, never with live |
| Rehearsed publishes are one second apart | The Publisher orders its records by whole seconds; a fast rehearsal would tie |
| A run that died after publishing but before its bookkeeping is completed first, by the Publisher's own recovery (`RECOVERED`) | Left half done, the next publish is refused, or a section is wrongly skipped. The tool still offers this if an unlock was interrupted |
| An artifact refused for good does not block the way out; the tool warns of one more watchdog halt | The Publisher records it once and moves on |
| A marker is replaced only if unchanged since it was read, and the old document is kept inside the new one (when bookkeeping is completed, the Publisher then replaces the lock document; `before.json` and the store's older version still hold it) | No overwriting another run; the evidence stays |
| Scheduler paused, nothing running, lock older than the watchdog's limit, typed confirmation, then the first two checked again | The lock exists to stop two publishes at once |
| Only the tool's own two files may differ from the Publisher's deployed commit | The rehearsal needs the deployed code, and the deployed commit may be older than the tool |
| No `rollback` command | The first version had one. Review round 1 showed that an interrupted one could leave a Brain stuck, and that after a stuck lock it could undo a good publication |

## Not known
Tested with the real Publisher code, in-memory and fake-GCS stores and a fake database. Not tried against Google Cloud. How long a rehearsal takes for a 648-lake Brain is not measured.

## Still refused, by design
When live was changed by something other than the Publisher; when a new knowledge release was deployed while the Brain was locked, so the waiting artifact is refused and live still holds the failed publish; or when the only way out is an older publication. `LivePublisher.rollback` exists for that last case but has no general owner command.

## Review
Round 1 (e89966db): NOT CLEAN, two high, four medium, five low. The two high and one medium came from `rollback`, which was removed. The rest are fixed: half-moved baseline heads, artifacts refused for good,
old requests with another approval, one unreadable Brain hiding the others, lock age and running jobs in `show`, quoting, this record, and the missing tests.

Round 2 (d9a773f0): NOT CLEAN, two medium, three low. Fixed: a skip no longer counts as proof that live is right; every waiting artifact is rehearsed, not only the first; the release case is stated;
the evidence claim above; more tests.

Round 3 (31c1eaed): NOT CLEAN, one medium, two low. Fixed: the rehearsal goes on past an artifact that still needs its first-publish review, as the real pass does, and says what to do about it; the
release wording. Left: the rehearsal's cost grows with the square of the number of paths (the reviewer's estimate: 27 s per artifact at 12,000 paths).

Round 4 (d5eb14b8): the logic is right; one printed instruction could not be followed (the first-publish tool needs the scheduler on) and was reworded.

## Gap found (on main, not changed here)
`LivePublisher._expected_previous` looks only at the heads of the sections that changed. If one artifact changes only section X and the next changes only section Y, the second is refused with
`PRECONDITION_FAILED`, and the watchdog halts every Brain. Reproduced on made-up artifacts; a Brain whose main section changes on every run mostly avoids it.

Fixed later the same day: `2026-12-19-publisher-split-sections.md`.
