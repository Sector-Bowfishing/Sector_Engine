# 2026-12-29 — Lake USGS comparison: a late legacy service counts as agreeing

Session: approved-work runner (cloud). Cortex briefing tooling is not available in this cloud session (`CORTEX_HOME` unset); the repo CLAUDE.md was followed.

## Why
The Mac mini's 12-29 full run ([#51 comment 8169264792](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8169264792)) failed four lakes (Crater Lake OR, Fern Ridge OR, Higgins Lake MI, Long Pond MA) only because the old USGS service was 2 h 10 min to 3 h behind the new one. Every shared reading was identical. Michael approved counting that as agreeing from the next full run on ([Owner approval, 2026-12-28 22:08 CT, item 4](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8173827447)).

## Change
`LakeUSGSShadow.legacyLateAgrees`: when v1 is more than 2 h ahead, a live read agrees (`legacy-late-over-2h`) only if there is at least one shared reading, every shared reading is identical (no tolerance), and legacy's newest reading is one of them. Otherwise it stays `ogc-newer-over-2h`. Daily, site and the ≤ 2 h live rules, every pick, every served value and the `LAKE_USGS_API` switch are unchanged. Because the gage-height reader uses the same comparison, it applies there too.

## Checks
- Swift is not installed in this cloud session; the new unit cases run in CI.
- `collect_certification.py` re-run after installing the declared Brain dependencies: every Brain PASS; only the source digest changed. `build_engineering_status.py --write`, then `--check` OK.

## Next
After the merge, the Mac mini rebuilds the comparison from main before the 12-30 00:09Z full run. Past days stay as recorded.
