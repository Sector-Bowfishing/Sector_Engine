# Vegetation: tree fix on used areas, and why no sealed test was run

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine

Branch `claude/vegetation-tree-fix-research-c3a81b` from `d8f44dab`. Research session started for Michael's request in [Sector_Ops comment 8243854019](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8243854019).

**No sealed test was run and no fresh lake was opened.** No runtime, score, rubric, gate, validation status, switch or deployment changed.

## Results
Figures and limits are in amendment A12 of the [test plan](../../../brains/vegetation/research/tools/vegetation_research/records/VEGETATION_VALIDATION_PREREGISTRATION.md).

1. **Trees:** the "water first" rule cuts mapped trees marked as plants on Mississippi Pool 5 from 100 % to 1.6 % and keeps 92 % of floating plants. In the Delta it hides most real plants too. Almost half of the cells still marked on Pool 5 fall in no scored class, mostly submersed plants (A12).
2. **A10:** trees were not the cause. The best detector found gets 12 of 15 used judged lakes through, against 10 of 15.
3. **Chance of passing on the last fresh Minnesota lakes:** about 4 to 8 % under the existing marks. Not worth spending them.
4. **Red-edge and green bands:** no help.

## What was added
| File | What it does |
|---|---|
| `vegetation_research/water_first.py` | The rule, research only |
| `tests/test_water_first.py` | 7 tests, one of which checks that the runtime does not use it |
| Preregistration, amendment A12 | Development record |

Working scripts and tables: `vegetation/analysis/preseason-2026-12-30/` in the research home (`holdcheck.txt`, `chance.txt`, `chance2.txt`).

## Sources
| Source | Used? | Why |
|---|---|---|
| `sentinel-cogs.s3.us-west-2.amazonaws.com` | Yes, about 6.9 GB | Registered; Michael's 2026-12-27 19:13 approval (20 GB). Total so far about 13.5 GB |
| ScienceBase, UMESC | No | Refuse automated reads (as the 12-27 session found) |
| `elevation.nationalmap.gov`, `tnmaccess.nationalmap.gov` | No | robots.txt answers 403. A reading agent had already opened the elevation service's description page in the same batch |
| National Wetlands Inventory download, NOAA C-CAP | No | robots.txt 403; terms bar algorithm testing |
| Other states' plant maps | None usable found | New Jersey has no plant-type field and may include underwater plants; Connecticut needs an email from the owner; Oklahoma was not verified |

The search summaries mentioned plant amounts for Caddo Lake, the St. Louis River estuary and Lake Okeechobee, so those three should stay out of any sealed test.

Three `curl` calls for robots.txt files were refused by the repository's own permission rule. Terms were read with the web reading agent instead, and images were fetched with the Python method earlier sessions used.

## Not verified
* The tree rule on any held-out area: the limit was chosen after all three areas were seen.
* Whether the 2020 river map gives enough separate pools for a test.

## Changes after the independent review of PR 428
The reviewer reproduced every detector figure and asked for changes: the engineering status record was stale (CI red), the Pool 5 precision did not say how many marked cells were left out, the looks used differed from the text, the tests missed three kinds of break, and the download total was too low. All are fixed here.

## Checks
| Check | Result |
|---|---|
| Research-tool tests | 93 passed |
| Five deliberate breaks of the rule | A test fails every time |
| Certification kit re-run, engineering status rebuilt | Outcomes unchanged; `--check` OK |
| `ops-check --repo .` | 0 findings |
| `data-check`, `research-check --repo .`, `mission-audit --repo .` | Findings exist; none names a file from this branch |
| Rule code against the development table | Same cells kept |
| Standing memory checks | NOT_APPLICABLE: no runtime, release, deployment or data-access file changed |

Closeout: `vegetation/closeouts/2026-12-30-vegetation-tree-fix.md` in the research home. Worktree: kept while the pull request is open.
