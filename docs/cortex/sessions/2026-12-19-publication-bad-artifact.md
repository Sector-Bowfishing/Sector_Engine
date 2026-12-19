# One malformed artifact no longer stops the publication step (2026-12-19, approved-work runner)

Scope: the older bug noted in Sector_Ops #51 comment 7859939609 ("an output with an invalid reference stops the whole publication step"). Done under the standing approvals (items 1 to 3).
Nothing was deployed; no score, rubric, validation status, run decision, schedule or customer path changed.

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing and its standing checks were not run.

## What was wrong
`publication_stage.run_stage` promises that a single bad artifact becomes a ledger record. These cases raised instead. The Orchestrator catches that and marks the whole stage FAILED, so no Brain's
outputs are handed to the Publisher in that cycle, and the same artifact fails every later cycle too.

| Stored artifact | Raised in | Now |
|---|---|---|
| Reference fails `ArtifactRef.validate()` (malformed id or schema, wrong location) | `collect()`: `v.code` on a `Violation`, which is a dict | Recorded `INVALID`, publication reason `ARTIFACT_REFERENCE_INVALID` |
| Lineage without `artifactId` or `artifactSchema` | `reconcile()`: `KeyError` | Same `INVALID` record |
| Lineage, or the whole document, is not a JSON object | `reconcile()`: `AttributeError` | Passed over, like an artifact that is not JSON. Its run is recorded as MISSING |
| `lineage.generatedAt` absent, null or not text | `output_change()`: `TypeError` comparing it with text, every cycle that collected another artifact of that Brain | Sorts oldest. The artifact itself is still the Publisher's to judge |
| `lineage.executionId` is a list, object or number | `run_stage()`: used as a dictionary key | Recorded `INVALID` under the run it matched |
| NaN, Infinity, a lone surrogate, or nesting too deep to read | `collect()` / `reconcile()` | `INVALID` (`NOT_CANONICAL`), or passed over if it can't be parsed |

An `artifactId` that isn't text is recorded as null. The Orchestrator copies it into `control/orchestrator`, where an object or NaN would fail that whole write.

A failed read of the store itself still fails the stage, on purpose: it may be temporary, so it must not become a permanent INVALID record.

An invalid artifact is never shadow-checked, never handed to the Publisher and never counted as published. Valid artifacts are treated exactly as before.

A test added with #353 pinned the `AttributeError` for a non-object lineage, to show that change kept the old behaviour. It is replaced by tests of the new behaviour.

## Not known
Whether this has ever happened in production: no artifact store was read. The fix is tested on made-up artifacts only.

## Left alone
- If a malformed artifact and a good one claim the same run, the first in storage order is the one recorded, so the good one can be left out. Before this change the whole stage failed instead.
- An artifact that can't be read at all is not named anywhere. Only the run it belonged to shows, as MISSING.
- `import_publisher_history` reads only records the Publisher itself writes, and still assumes they are JSON objects.
- The stage still downloads every stored artifact each cycle.
- With a file ledger (`--publication-ledger`, local use only), a lineage field other than the id nested about 990 levels deep still fails the stage. The stored ledger is not affected.

## Review
Round 1 (29c4eb0e): NOT CLEAN. It ran 21 malformed inputs through `run_stage` and found the last three rows of the table still raising. All fixed, and the tests now go through `run_stage`.
Round 2 (6b8c719c): NOT CLEAN. All round 1 findings resolved; one new problem, an `artifactId` that isn't text breaking the `control/orchestrator` write. Fixed, with a test that writes the summary.
Round 3 (6c31b756): NOT CLEAN. The round 2 fix cleaned the id in the record but not in the "already known" check, so a bad artifact could hide another run's MISSING record. The id is now cleaned once, when it is read.
