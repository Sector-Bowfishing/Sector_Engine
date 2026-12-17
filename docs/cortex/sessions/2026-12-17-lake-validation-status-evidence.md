# Session record: Lake validation status reads a committed, approved result (draft)

Standards: the Cortex briefing tooling is not available in this cloud session; the repository `CLAUDE.md` was followed.

**Approval:** Owner approval 2026-12-16 (Sector_Ops #51 comment 7787510262): "a draft code change for the validation status". Draft PR only. Whether an operator-truth PASS may set `PARTIAL` is still Michael's decision.

## What changed
- `LakeValidationEvidence.swift` (new): a gate that returns a committed result only if every check holds. `LakeBrainRunner.validationSummary` uses it.
- Nothing is committed or approved (`committed` and `approval` are nil), so `/validation/lake-brain` keeps its current value: `NOT_VALIDATED`, same notes, same fields.

## When a result would be published
All of these, otherwise `NOT_VALIDATED`:
1. The result is committed, and the approval names the same sha256.
2. The verdict is `PASS` and both sides say `PARTIAL`. `VALIDATED` can never be published from here.
3. It was run for this Brain and the **current** rules version. New rules close the gate.
4. It has a scored sample and a run time that is not in the future.

CI (`brains/lake/tests/test_validation_evidence.py`) hashes the real files and compares the recorded fields with them. The run itself compares only the recorded hashes, because the image does not carry the result file.

## What turning it on would do (owner decision)
- `lake-brain-score-v1`: `PARTIAL` lifts the 5.0 cap and gives the validation dimension 5 of 10. No rubric changed here.
- It needs a Lake rebuild on Pulse. Steps: commit the result, write the approval record, fill in the two constants, update `testNothingIsCommittedOrApproved`.

## Open questions for that decision
- Operator-truth protocols v3 (#324) and v3b (#323) both expect `INCONCLUSIVE`, so there may be no PASS to publish soon.
- `LAKE_BRAIN_PARTIAL_VALIDATION_DEFINITION.md` proposes a stricter `PARTIAL` and is not adopted.
- The gate does not expire with age or when lakes are added later. The result's lake count and date stay visible in the published value.

Score before/after: equal. Not changed: live systems, schedulers, bindings, validation status, rubric, science.
