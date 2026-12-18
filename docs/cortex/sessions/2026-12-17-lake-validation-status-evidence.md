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

CI (`brains/lake/tests/test_validation_evidence.py`) renders both Swift lines from the result file and the approval record and requires an exact match, notes included. The run itself compares only the recorded hashes, because the image does not carry the files. So the pre-registration's "file missing or hash differs" check happens in CI, not at run time.

## What turning it on would do (owner decision)
- **Lake score** (`lake-brain-score-v1`): `PARTIAL` lifts the 5.0 cap and gives the validation dimension 5 of 10.
- **Engine score** (`engine-score-v1`): one of six Brains moves from 0 to 5 in `scientificValidation`, and a higher Lake score also raises `specialistBrainMaturity`.
- **Beta check** (`beta.py`): the `BRAIN_NOT_VALIDATED` warning for the lake slot goes away. Its blockers do not change.
- **Sector Intelligence and the control overview** repeat the status.
- `model_v1.VALIDATION_STATUS` has no `PARTIAL`, so `brain_health` would read it as `UNKNOWN`. The control plane does not pass it that value today.

Steps: commit the result; write the approval record; paste the two lines the test prints; update `testNothingIsCommittedOrApproved` and `testTodaysRunPublishesTheUnchangedNotValidatedValue`; refresh the engineering-status digests; rebuild Lake on Pulse.

## Open questions for that decision
- Operator-truth protocols v3 (#324) and v3b (#323) both expect `INCONCLUSIVE`, so there may be no PASS to publish soon.
- `LAKE_BRAIN_PARTIAL_VALIDATION_DEFINITION.md` proposes a stricter `PARTIAL` and is not adopted.
- The gate does not close with age, when lakes are added, or when a tested lake is rebound to another gauge. Only a new rules version closes it. The result's lake count and date stay visible in the published value.

## Review
A separate agent reviewed `40c8e415`: no HIGH, 2 MEDIUM, 6 LOW; current behaviour confirmed unchanged. The CI check did not compare the notes or tie the approval to the result, so it was rewritten as above. The rest are text fixes here. The gate's refusal reason is not logged by the run.

Score before/after: equal. Not changed: live systems, schedulers, bindings, validation status, rubric, science.
