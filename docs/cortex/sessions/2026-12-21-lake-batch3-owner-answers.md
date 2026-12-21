# Session record: Lake batch 3 draft, owner answers applied

Standards: Rehtac Cortex tooling not available in this cloud session (`CORTEX_HOME` unset); the repo CLAUDE.md was followed. Date: 2026-12-21. Branch: `cortex/lake-batch3-draft-2026-12-19`, main merged in. Hourly cloud runner.

Approval: Owner approval 7904478184 (Sector_Ops #51), item 2, parts 1 and 2. Part 3 (Pulse's `engineRevision` label) is for the Mac mini.

## Done
- Marked the eight approved lakes as answered in the check file and the draft table.
- Engineering choice, not part of the approval: the four Corps lakes read the checked CWMS series instead of Access2Water. Their live source changes in this unread draft only.
- Added three tests and updated the report.

## Not done
- Draft records for Folsom and Oroville: they need the Mac mini's research files, their check-file outcome, one test and Folsom's series changed.
- A full rebuild (`build_batch3_table.py --check`), which also needs those files.
- Pymatuning's new reading. No acceptance, release, score, Pulse or live change. The PR stays a draft.

## Checks
- Lake bindings, review, validation and ledger suites and `tools/architecture`: pass.
- Independent review agent: code and data correct, table byte-identical to the builder functions' output; 2 MEDIUM and 5 LOW, all wording or test points, fixed. It did not re-read the fixes.
