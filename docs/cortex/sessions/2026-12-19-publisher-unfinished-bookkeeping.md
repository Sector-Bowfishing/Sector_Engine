# The Publisher finishes a publication whose bookkeeping a storage error interrupted (2026-12-19, approved-work runner)

Scope: the storage-error limit in `2026-12-19-publisher-split-sections.md`. Done under the standing approvals (items 1 to 3). Nothing was deployed; no score, rubric, validation status, switch,
schedule or customer path changed. It takes effect only with a Publisher deploy, which is the owner's.

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing and its standing checks were not run.

## What was wrong (reproduced on made-up artifacts)
After a verified publish the Publisher stores its record, then moves one baseline head per changed section. If storage fails between those writes, the record already counts as decided, so
nobody tries that artifact again and some heads stay old.

| Next artifact | Before | Now |
|---|---|---|
| Puts a section back to what the old head says | That section is skipped, and the live data stays wrong until it changes again | Published |
| No head had moved, and something changed | `PRECONDITION_FAILED`; the watchdog then halts every Brain | Published |

## What changed (`publisher_live/publisher.py`)
- **`_settle`, before an artifact is judged:** the Publisher reads which publication is live now and, under the apply lock, moves the heads that publication did not get to move. A head is due
  only if it still has the generation that publication's record saw before its publish. It writes heads only, never the database, and never publishes anything again.
- **"Live" is what the `publication` node names.** A rolled-back publication is not, so it is left alone. One whose data was put back under an unchanged node still is (see the limits).
- **If storage still fails,** the artifact ends in `ERROR` with no record, and is tried again on the next pass.
- **If the record itself could not be stored,** later artifacts in the same pass wait (`LOCK_BUSY`, no record). The interrupted artifact is retried on the next pass, as before.
- **Rollback records now also carry `headGenerations`,** so a rollback that could not move its heads is finished too.

No new permission: the job already reads and writes these.

## Cost
Per submitted artifact: one read of the Brain's `publication` node in the database, and in storage one record plus one generation per section that publication changed.

## Limits left
- It runs only when another artifact is submitted. Until then the heads stay old, with no effect.
- A dry run moves no head, so after such an error its report can be judged against the old baseline.
- If one head can never be written, the Brain stalls: every artifact ends in `ERROR`, with no record. The job exits 1. Before, the Brain went on with wrong baselines.
- The customer copy of an interrupted publication is still not written until the next publication.
- If the record could not be stored: an artifact requested earlier still goes first and is refused, and if the publication was undone by hand, its waiting request publishes it again. Both as before.
- `wind_first_publish.py restore` puts data back but leaves the node. The heads then move to the undone publication, as they would have without the error, so a next artifact that
  repeats the undone values is skipped with no alert. Before, it was refused (every Brain halted) or partly published.
- A rollback whose own record could not be stored is not finished: as before, the next artifact is refused or wrongly skipped.
- If the lock cannot be released after the heads were moved, it stays held until `tools/ops/publisher_unlock.py`, and the watchdog halts every Brain after 30 minutes. Every publish already
  had this risk; this adds one more lock and release, only when something is unfinished.
- A killed run still leaves its lock held; `tools/ops/publisher_unlock.py` finishes that.
- Records written without `headGenerations` (older rollbacks) are treated as finished.

## Not known
Whether this ever happened in production: no store or database was read. Tested with in-memory and fake-GCS stores and a fake database only.

## Review
Round 1 (9dc9ed6f): NOT CLEAN, one high, two medium, four low. That version kept the interrupted artifact waiting and published it again, which could put undone data back live, could halt the
watchdog when the retry was refused, and still skipped wrongly if the retry failed early. It was replaced by the design above.

Round 2 (06beaa34): NOT CLEAN, two medium, three low. After two errors in one pass, a later artifact could still be skipped wrongly; fixed and tested. The claim about undone publications was wrong
for `wind_first_publish.py restore`; corrected, tested and listed as a limit, with two more limits.

Round 3 (54272df0): CLEAN, four low notes. One test now also checks that no head moved, and one sentence above was corrected. Still without a test in the repository: the second look at the live
publication under the lock, and a run killed inside `_settle`. The reviewer ran both by hand and they behaved correctly.
