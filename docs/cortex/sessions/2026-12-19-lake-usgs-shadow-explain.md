# Lake: the USGS shadow line says why the two services disagree (2026-12-19, approved-work runner)

Scope: the Lake part of the USGS move (Sector_Ops #51, owner approval 7858644796 item 2: "run Lake in shadow mode on the Mac mini"). Shadow day 1
(7860547542) had 5 disagreements in 75 comparisons and asked an Engine session to look at them. **The default is unchanged (`legacy`); nothing was deployed, and no
served level, verdict rule, binding, score or status changed.**

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing, `ops-check` and `data-check` were not run. No Swift toolchain
either: the Swift build and tests ran in CI only.

## Why not fix the five lakes now
The cause can't be read from the day-1 report, and this session can't reach USGS. What the code says:

| Lake (gauge, parameter) | Day 1 | What could explain it | What would settle it |
|---|---|---|---|
| Conroe (08067600, 62614), Livingston (08066190, 62614) | over 1 % of readings differ, up to 0.04 / 0.17 ft | The legacy reader joins every series at a gauge (last one wins); v1 reads the one marked Primary. Or the two services hold different values, or v1 lacks a series legacy joins | `legacyExplained=m/m` proves the first; less leaves the other two, which need the station page |
| Marion (02169921, 00062) | two series, both Primary: refused | The refusal is on purpose (D1) | which series legacy matches, and each one's start date |
| Buchanan (08148000, 00062), Travis (08154500, 00062) | v1 has no readings | The series ended, was never moved, or is listed under another parameter | the series the site lists, with their end dates |

## What changed
`LAKE_USGS_API=shadow` only: a live lake-elevation `verdict=disagree` line also carries `ogcSeries="..."` (fields in `LAKE_BRAIN_PROVIDERS.md` section 8). One extra
metadata request, only when v1 has no readings. The Primary-pick metadata request also asks for `begin`, a property name seen in the 2026-10-07 recordings.

On the recorded gauge with two Primary series (08048890), legacy matches the series that started first, on all 44 readings. That is also the one the Engine's own rule would pick
(`USGSWaterData.assemble`: Primary, then no sublocation, then earliest start). If Marion shows the same, using that rule in the Lake reader is the candidate fix. One gauge is
not enough to change it now.

## Limits
- Not covered: daily history, site altitude and the gage-height reader.
- An explanation that takes v1 past its 20 s deadline turns `no-readings` into `ogc-timeout`. If legacy also had no readings, that line
  reads `disagree` instead of `legacy-unavailable`. That needs a v1 read that was already slow. Any wait for it also uses the run's 300 s budget.
- The Mac mini's shadow build must be rebuilt from main to log the new field.
- The call in `LakeLevelFeeds.swift` that turns the explanation on has no test of its own; the reviewer checked it by reading.

## Review
Round 1 (594e5a35): no runtime defect; 1 MEDIUM and 5 LOW. Fixed: the documented reading of `legacyExplained` (M1), and wording that overstated three limits. Left as they are: the
500-series page limit on the extra request, and the untested call above.

Round 2 (406d1c83): CLEAN, 1 LOW (one sentence under Limits), fixed. Main was then merged in; only the two generated status files conflicted, and they were rebuilt.
