# One malformed artifact no longer stops the publication step (2026-12-19, approved-work runner)

Scope: the older bug noted in Sector_Ops #51 comment 7859939609 ("an output with an invalid reference stops the whole publication step"). Done under the standing approvals (items 1 to 3).
Nothing was deployed; no score, rubric, validation status, run decision, schedule or customer path changed.

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing and its standing checks were not run.

## What was wrong
`publication_stage.run_stage` promises that a single bad artifact becomes a ledger record. Three cases raised instead. The Orchestrator catches that and marks the whole stage FAILED, so no Brain's
outputs are handed to the Publisher in that cycle, and the same artifact fails every later cycle too.

| Stored artifact | Raised in | Now |
|---|---|---|
| Reference fails `ArtifactRef.validate()` (malformed id or schema, wrong location) | `collect()`: `v.code` on a `Violation`, which is a dict | Recorded `INVALID`, publication reason `ARTIFACT_REFERENCE_INVALID` |
| Lineage without `artifactId` or `artifactSchema` | `reconcile()`: `KeyError` | Same `INVALID` record |
| Lineage, or the whole document, is not a JSON object | `reconcile()`: `AttributeError` | Passed over, like an artifact that is not JSON. Its run is recorded as MISSING |

An invalid artifact is never shadow-checked, never handed to the Publisher and never counted as published. Valid artifacts are treated exactly as before.

A test added with #353 pinned the `AttributeError` for a non-object lineage, to show that change kept the old behaviour. It is replaced by tests of the new behaviour.

## Not known
Whether this has ever happened in production: no artifact store was read. The fix is tested on made-up artifacts only.

## Left alone
- `import_publisher_history` reads only records the Publisher itself writes, and still assumes they are JSON objects.
- The stage still downloads every stored artifact each cycle.
