# 2026-12-23 — Lake USGS comparison: Fern Ridge's off-grid readings (draft, needs the owner's yes)

Session: approved-work runner (cloud). Cortex briefing tooling is not available in this cloud session (`CORTEX_HOME` unset); the repo CLAUDE.md was followed.

## Why
The Mac mini's 12-23 run ([#51 comment 7973431681](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7973431681)) showed why Fern Ridge OR (14168000, 62614) fails the live check on some runs: 13 of legacy's 767 readings, all off the quarter-hour (07:50Z, 22:40Z, ...), are not in v1; the other 754 are identical. It fails only when legacy's newest reading is one of the 13. No clean day has been recorded, and 7 are needed before 2027-01-11.

## Change (draft)
`LakeUSGSShadow.offGridLatestAgrees`: a live read whose newest legacy reading is missing in v1 agrees (`legacy-latest-off-grid`) only when every missing reading is off the quarter-hour, all common readings match within 0.01 ft, there is at least one, and a v1 reading within 15 min equals legacy's newest within 0.01 ft. Anything else keeps `legacy-latest-missing-in-ogc`. Daily, site and gage-height comparisons are unchanged; no pick, served value or switch changes.

## Why it is a draft
The agreement rule was fixed before any run (`LAKE_BRAIN_PROVIDERS.md` section 8). Changing it is the owner's decision. The alternative is to leave Fern Ridge out of the clean-day count.

## Next
1. Michael: yes (merge this) or no (leave Fern Ridge out, or keep the rule).
2. After a merge: the Mac mini rebuilds the comparison from main.
