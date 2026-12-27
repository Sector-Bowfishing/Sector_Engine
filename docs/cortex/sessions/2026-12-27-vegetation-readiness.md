# Vegetation readiness: why it sees 0 lakes and why the gates failed (in progress)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

Branch `cortex/vegetation-readiness-2026-12-27` from `e69f6ae0`. No runtime code, gate, score, rubric or validation status changed. No Firebase or network data read for the analysis.

## Readiness boxes (box 5 not counted)
| Box | State | Blocked by |
|---|---|---|
| 1. Code live | no | No APPROVED knowledge release (G-1, owner decision); no Pulse job |
| 2. Runs clean | no | Needs box 1 |
| 3. Real values | no | The runtime has no satellite input (finding 1) |
| 4. Publishing | no | No live writer; Publisher registration is SHADOW |
| 6. Validated | no | Findings 2 to 4 |

## Findings
1. **0 lakes is a missing input, not a detection result.** `runtime/run.py` calls `publish` without `observations`. Offline `--dry-run --allow-unapproved-release`: 51 evaluated, 0 observed; reasons are NO_GEOMETRY, TOO_NARROW and NO_SCENE. The 2026-10-14 shadow run, which was given shared lake-surface passes, reported 275 PRESENT / 117 NOT_OBSERVED / 155 UNKNOWN of 547 lakes. Those statuses are unvalidated.
2. **Gates (a) and (e) were NOT_TESTABLE.** The held-out Snohomish lakes have 0 interior positive cells. Fresh co-located truth is needed.
3. **Gate (c) compares different places.** NLA stations are shoreline plots; the observer score uses interior cells. This was declared in amendment A4 before the test.
4. **Gate (d) failed on Keystone OK, and the flagged cells are fixed in place.** Exploratory check on saved 2017 to 2019 cells (already-consumed lakes, belt 30 to 90 m, scenes with at least 25 % of the belt known): median single-scene plant share 11.8 %; share of cells flagged in at least half of 3 or more looks 13.4 %. A bloom or one bad scene would not repeat like this, and repeat-look voting does not fix it. **Not established:** whether these cells are exposed or silted ground inside the lake outline, or real plants the NLA stations missed.

The 25 m outline tolerance was not isolated as a cause. Shore cells are already excluded, and an earlier report found Keystone's false share equal at 30 to 60 m and 60 to 90 m.

## Next
- Hypothesis to pre-register before any new scoring: require a flagged cell to read as open water in the cold season. This needs Sentinel-2 scenes that are not stored locally.
- Fresh truth lead (existence seen in a web search only, not opened): Minnesota DNR "Floating and Emergent Vegetation", GPS-mapped stands. Dates, licence and lake overlap are unchecked.

## Blocker
Shell requests to the public data sites (EDI, ScienceBase, SFWMD, Minnesota Geospatial Commons) were denied in this session. They were not retried. The backtest cannot run without imagery and truth downloads.
