# The Publisher finishes a publication whose bookkeeping a storage error interrupted (2026-12-19, approved-work runner)

Scope: the storage-error limit in `2026-12-19-publisher-split-sections.md`. Done under the standing approvals (items 1 to 3). Nothing was deployed; no score, rubric, validation status, switch,
schedule or customer path changed. It takes effect only with a Publisher deploy, which is the owner's.

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing and its standing checks were not run.

## What was wrong (reproduced on made-up artifacts)
After a verified publish the Publisher stores its record, then moves one baseline head per changed section. If storage fails in between, the record already counts as "decided", so nobody tries
that artifact again and the heads stay old. Then, depending on which head was missed:

| Next artifact | Before | Now |
|---|---|---|
| Puts a section back to what the old head says | That section is skipped, and the live data stays wrong until it changes again | Published |
| No head had moved, and something changed | `PRECONDITION_FAILED`; the watchdog then halts every Brain | Published |
| Requested earlier than the interrupted one, made earlier, arrives late | Could replace the newer section | Refused, as any older artifact |

## What changed
- `publication_requests.pending()` keeps the last publication waiting while a head still has the generation its record saw before the publish (`headGenerations`), and puts it first. The existing
  recovery path then finishes it on the next pass (`RECOVERED`) with no second data write. If it was refused since, it stays decided.
- `LivePublisher`: after a commit raises, the same pass answers `LOCK_BUSY`, with no record, for any other artifact of that Brain. It waits for the next pass.

No new permission: the job already reads and lists `publishes/`.

## Cost
One small read per section the last publication changed, per Brain and pass.

## Limits left
- If the record itself could not be stored, the artifact was already retried, but by request time: one requested earlier still goes first, and is refused or halts as before.
- If the retry is refused (for example after a new knowledge release), the heads stay old and the next artifact behaves as before this change.
- A storage error while finishing a ROLLBACK is not covered; nor is a killed run, whose lock stays held (`tools/ops/publisher_unlock.py` finishes the latter).
- Only the Brain's last publication is checked. Records written without `headGenerations` count as finished.

## Not known
Whether this ever happened in production: no store or database was read. Tested with in-memory and fake-GCS stores and a fake database only.
