# Session record: Lake operator-truth v3b, owner answers and the evidence search procedure (nothing registered, nothing run)

Standards: the Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the repo `CLAUDE.md` (pin a785035) was followed and the pack files were not read. Date: 2026-12-17. Branch: `cortex/lake-operator-truth-v3-draft-2026-12-16` (Sector_Engine #323), main merged in at db743325. Approved-work runner.

Approval: Owner approval 2026-12-17 (Sector_Ops #51 comment 7823195955), which answers the draft's section 10 and names its section 9 as the next step.

## Done
- `PREREGISTRATION_v3b.DRAFT.md`: the four answers recorded, and the #324 result named, as the draft requires. No pass threshold or window changed. One rule is stricter, added after his answers and marked so in section 10: in 4.6, a gauge relayed by a fallback must be at least 1,000 m from the candidate, not 300 m, when their owners are the same or unknown.
- `ORIGIN_EVIDENCE_PROCEDURE_v3b.md` + `.sha256`: the fixed search for who owns a CWMS gauge and which gauge an NWS fallback relays, committed before census run 2. A test keeps the lock.

## Choices made
- Three search results per query, two queries per series, USACE hosts only; every step is done even after a find, so nobody can stop early.
- The NWS HADS platform file is the only relay source. NWPS and `tva.com` are never read.

## Not done
No manual, gauge page, level or census metadata was read. Still open from section 9: census run 2 (rules id, per-state budget, ledger binding), the freeze script, the evidence pass, the runner. No census rule, binding, list, score, rubric, status or published value changed.

## Review
Independent review, round 1 (20953c50): NOT CLEAN, 1 HIGH (evidence was not tied to the series' own gauge), 4 MEDIUM, 7 LOW. All addressed in the next commit. Round 2 (371a068a): NOT CLEAN, 1 MEDIUM (round 1's fix had dropped the bar on a candidate the platform record names), 4 LOW. All addressed in the next commit. Later rounds are on the PR.
