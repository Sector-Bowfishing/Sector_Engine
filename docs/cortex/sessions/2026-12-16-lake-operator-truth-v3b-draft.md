# Session record: Lake operator-truth v3b, draft protocol (not registered, nothing run)

Standards: the Cortex briefing tooling was not available in this cloud session (`CORTEX_HOME` unset), so the repo `CLAUDE.md` (pin a785035) was followed and the pack files were not read. Date: 2026-12-16. Branch: `cortex/lake-operator-truth-v3-draft-2026-12-16` off main 53e5b225. Approved-work runner.

Approval: Owner approval 2026-12-16 (Sector_Ops #51 comment 7787510262): research and drafts only, operator-truth v3 (discovery-first) protocol named.

## Done
- `jobs/lake-brain/validation/operator_truth/PREREGISTRATION_v3b.DRAFT.md`: the draft. No lock file, no frozen list, no runner.
- `v3b_reachability.py` + `test_v3b_reachability.py`: offline upper bounds from committed files; the test keeps the draft's table equal to the script.

## Finding
Under the census's own independence tiers at most 42 of 294 reviewed lakes could ever qualify, all USGS-primary and none cross-agency, so v3b could not reach its 45-lake, 3-strata minimum whatever census run 2 finds. Judging against the value series and adding origin evidence for CWMS gauges raises the ceiling to 93 (86 cross-agency), or 50 (46 cross-agency) if no missing datum or fallback source can be shown. 45 cross-agency are needed, so `INCONCLUSIVE` is the likely result. v3b applies evidence when it freezes its list, so census run 2 does not wait for v3b.

## Review
Independent review, round 1 (7646b949): NOT CLEAN, 5 MEDIUM, 7 LOW. Round 2 (ebc8e829): NOT CLEAN, 1 HIGH, 3 MEDIUM, 7 LOW. Round 3 (b6f51b75): NOT CLEAN, 1 MEDIUM, 3 LOW. Every finding was addressed in the next commit; later rounds are on the PR.

Round 4 (e224365a): CLEAN. Afterwards the id and files were renamed to v3b, because Sector_Engine #324 had anchored `lake-operator-truth-v3` first, and round 4's two LOW wording points were fixed.

## Not done
No level value or census metadata was fetched; no census rules, binding, accepted list, score, rubric, status or published value changed. Not started: origin-evidence file, census run 2 registration and its ledger binding, v3b runner.

## Gaps
Research closeout on the research home: not possible here (no research folder in the cloud). No research data was produced.
