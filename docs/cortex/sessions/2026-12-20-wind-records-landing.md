# Wind: landing the 12-19 bank research, and a search for near-bank wave records — Session Record

```text
Standards: NOT LOADED. Cortex is not available in this cloud session (CORTEX_HOME unset), so the repository CLAUDE.md was followed. Pin 12f9635.
Branch: research/wind-records-landing-2026-12-20 (from 73b149bd, main 63ecbfa8 merged in) · Host: cloud session (approved-work runner) · Date: 2026-12-20
```
- **Why:** three finished studies, including the failed real-water check, existed only on unmerged branches. Standing approvals 1, 2, 3, 11 and 13 cover this.
- **Landed unchanged, except one test file (next line):** every file from `research/wind-real-water-2026-12-19` and `research/wind-shelter-robustness-2026-12-19`. Merge commit, not squash, so the commits that show plans came before results survive.
- **Test fix:** `test_wind_real_water.py` now skips when numpy is missing. The CI job for `tools/research` installs only pytest, so the file stopped the whole suite. **CI therefore skips its 21 tests;** they pass locally with numpy.
- **Added:** `docs/brains/wind/BANK_ANSWERS_RESEARCH_INDEX.md`, `docs/brains/wind/near-bank-waves-2026-12-20/CANDIDATES.md`, this record.
- **Research limits kept:** dataset and publication pages only. No data file opened, no wind or wave value read, H2 untouched. Nothing to anchor yet.
- **Not done:** the research home and its manifest are on the Mac mini, so `research-path`, `research-check` and the manifest update were not run. The Mac mini session should register the candidate sources there.
- **Local tests (as root):** 3 failures, in `test_campaign.py`, `test_discovery.py` and `test_wt_sat_1_fit.py`, all files identical to main. They test read-only files, which root can write. The independent reviewer ran the suite as a non-root user: no failures.
- **Not changed:** runtime, physics, score, rubric, GAPS, switches, releases, live settings. WIND-VAL-001 stays open.
