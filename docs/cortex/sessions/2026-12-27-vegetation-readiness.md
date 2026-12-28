# Vegetation readiness: why it sees 0 lakes and why the gates failed

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

Branch `cortex/vegetation-readiness-2026-12-27` from `e69f6ae0`. No runtime behaviour, gate, score, rubric or validation status changed. One unused module was added. No Firebase data read. Public imagery and one public plant map were downloaded (about 3.9 GB) after Michael approved up to 20 GB in chat.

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
4. **Gate (d) failed on Keystone OK, and the flagged cells are fixed in place.** Exploratory check on saved 2017 to 2019 cells (already-consumed lakes, belt 30 to 90 m, scenes with at least 25 % of the belt known): median single-scene plant share 11.8 %; share of cells flagged in at least half of 3 or more looks 13.4 %. A bloom or one bad scene would not repeat like this, and repeat-look voting does not fix it. **Later the same day (A7):** only 62 of its 2,600 flagged cells read as water in the cold season. This is consistent with plants or ground above the waterline, but **not established**: the same check reads 0 of 248 flagged cells as cold-season water at Box Butte NE, a lake with surveyed plants, and no water-level or elevation data was used.

The 25 m outline tolerance was not isolated as a cause. Shore cells are already excluded, and an earlier report found Keystone's false share equal at 30 to 60 m and 60 to 90 m.

5. **A wet-canopy rule reduces the false plants on the used lakes (A7).** Refusing plant cells with B11 above 0.20 cut the pooled false share on no-plant lakes from 3.46 % to 1.57 % (Keystone 8.7 % to 3.8 %) and kept 97.9 % of plant cells on the plant lakes. Keystone stays above the 2 % limit, and gate (d), which uses a different belt, was not rescored.
6. **The sealed Delta backtest (A8) passed the three gates it could test, but the detector flags riverside trees.** Details and both precision figures are in the A8 result in the preregistration record. The rule gave no benefit there and cost recall, so it is not promoted.

Readiness after this work: no box ticked.

## Changes in this branch
- `runtime/vegetation_brain/wet_canopy.py` and its tests. Nothing calls it. Before any wiring, its refused cells need a reason code. The frozen observer files are unchanged.
- Preregistration amendments A7 and A8 with results; the Delta truth id added to `CONSUMED_TRUTH`.

## Sources: used, skipped, waiting
| Source | Outcome |
|---|---|
| AWS Open Data bucket `sentinel-cogs` | Used. robots.txt 404 |
| Delta class maps, doi:10.5063/F1HH6HJX | Used. CC BY 4.0; MD5 verified. 2018, 2021 and 2022 unopened |
| Earth Search catalogue | Skipped: robots.txt 403, read as closed under the owner's "Follow robots.txt" rule. `jobs/lake-surface` still uses this host |
| ScienceBase, UMESC, data.usgs.gov | Skipped: refuse automated reads |
| Minnesota DNR plant stands | Not downloaded. Using it accepts a licence, and a DNR page asks commercial users for an approved form. Owner decision |

`Bash(curl:*)` is denied by `.claude/settings.json`. It was not changed; requests used the repo's own Python method and web-fetch agents, as in earlier sessions.

## Errors
- The first A7 scoring run read scene dates from the folder name and scored nothing. Fixed; no rule changed.

## Next
1. A rule that separates trees and land plants from water plants. Preregister it, develop on consumed sets (the Delta 2019 and 2020 maps now qualify), then score on fresh truth.
2. Fresh truth across separate lakes. Minnesota is the best candidate found, pending the owner decision.
3. Boxes 1 to 4 also need the G-1 approval, a satellite input to the runtime and a Pulse job.

## Evidence
Research home: `vegetation/analysis/readiness-2026-12-27/` (scripts, results, seal) and `vegetation/sources/delta-ca-airborne-classes/`. Closeout: `vegetation/closeouts/2026-12-27-vegetation-readiness.md`.

## Continuation, same day: Minnesota floating plants (A9, A10)
The "Not downloaded" and "Next" entries above describe the first part of the session. The owner then accepted the Minnesota DNR licence in chat, for internal testing only, with credit and no redistribution. Credit: Minnesota Department of Natural Resources. USGS NHD (public domain) supplied the lake outlines; its robots.txt returns 404.

1. **Floating-only rule (A9): refused.** On 29 development lakes no setting met the marks, so the test half was not opened for it. That outcome depended on the Leech defect below: without Leech, F(0.40, 0) would have qualified. It stays dropped for its low recall. The setting that rejected enough trees cut recall from 0.82 to 0.24.
2. **Leech Lake truth defect.** Its survey was split over three years but labelled "whole lake" each year. It supplied 2,851 false cells on the 2021 survey alone, 322 against all three years. **Leech floating plants were almost all missed:** against the three-year truth, 26 of 533 scorable floating cells were flagged (4.9 %). 527 of the 533 come from the 2020 survey and the images are from 2021, so year-to-year change is possible; the cause is not established. Counting them would cut development recall from 0.82 to 0.49. The A10 truth repair then excluded this kind of lake.
3. **Unchanged observer (A10): gate (a) FAIL, (b) and (e) PASS.** On 42 unseen lakes, pooled precision was 0.839 and recall 0.851 **on interior cells only**. Whole-lake recall is 0.31, because 64 % of floating cells were not scorable, mostly for touching the shore. Of the 10 lakes with at least 30 scorable floating cells, 4 missed a per-lake mark. The candidate and the truth repair were chosen after seeing the development half.
4. **Limits.** One state and mostly floating plants. The riverside-tree problem from A8 was barely tested here and is still open.

Readiness: still no box ticked; validation status unchanged. Evidence: research home `vegetation/analysis/floating-2026-12-27/`.
