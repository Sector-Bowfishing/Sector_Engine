# 2026-12-23 — Lake USGS comparison: Murray's late newest day (draft, needs the owner's yes)

Session: approved-work runner (cloud). Cortex briefing tooling is not available in this cloud session (`CORTEX_HOME` unset); the repo CLAUDE.md was followed.

## Why
The Mac mini's 05:10Z check ([#51 comment 7980345569](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7980345569)) found that Lake Murray SC (02168500, 00062) disagrees on daily history at every ~05:09Z check (12-21, 12-22, 12-23): the named 1990 series (#385) posts its newest day about a day late, so v1 ends one day before legacy (`ogc-older`, `tsDelta=-86400`). All 20 shared days match exactly. Together with Fern Ridge (#386) this keeps every day from being clean; 7 clean days must start by about 2027-01-04.

## Change (draft)
`LakeUSGSShadow.lateNewestDayAgrees`: a daily read agrees (`ogc-newest-day-late`) only when v1 is exactly one day behind, legacy's newest date is the only date v1 lacks, v1 has no date legacy lacks, there are at least 7 common dates and every common date is within 0.01 ft (all, not 99.5 %). Anything else keeps `ogc-older`. Live, site and gage-height comparisons, every pick, every served value and the `LAKE_USGS_API` switch are unchanged. It applies to every daily read, not only Murray.

This is the Mac mini's recommended option. Its alternative, if Michael says no, is to name Murray's 2024 spillway series instead (shorter record; a full-history read must be checked first).

## Checks
- Swift is not installed in this cloud session; the new unit cases run in CI.
- `collect_certification.py` re-run locally after installing the declared Brain dependencies (`eccodes`): every Brain PASS; only the source digest changed. `build_engineering_status.py --write`, then `--check` OK. Lake knowledge release manifest `--check` OK.

## Why it is a draft
The agreement rule was fixed before any run (`LAKE_BRAIN_PROVIDERS.md` section 8). Changing it is the owner's decision.

## Next
1. Michael: yes (merge this, ideally together with #386) or no (name the 2024 series instead).
2. After a merge: the Mac mini rebuilds the comparison from main.
