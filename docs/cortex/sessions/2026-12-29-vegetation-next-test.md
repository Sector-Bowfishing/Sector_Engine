# Vegetation: plan and scorer for the next sealed test (VEG-AWAY-1), not run

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

Branch `cortex/vegetation-next-test-2026-12-29` from `ee75d97f`. Written by the Mac mini helper (Claude). It prepares step 4 of the [Vegetation status record](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159778482), which waits on two owner answers.

**Nothing was run on a fresh lake.** No fresh image, outline or plant stand was opened, nothing was downloaded, and no protocol was anchored. The survey summary was read for fresh lakes only to count those that meet the rule (35 + 4), as `fresh_count.py` already did. The detector, gates, scores, rubrics, validation status and runtime did not change.

## What was added (under `brains/vegetation/research/tools/`)
| File | What it does |
|---|---|
| `vegetation_research/records/VEGETATION_VALIDATION_PREREGISTRATION.md`, amendment A11 | The plan, with both answers to each question fixed in advance |
| `vegetation_research/records/VEG-AWAY-1.protocol.json` | The numbers that decide the result. The answers are empty, and every step after `status` refuses until they are filled in |
| `vegetation_research/away_test.py` | Selection, outlines, scorer, the development estimate and the single run (run ledger plus seal) |
| `tests/test_away_test.py` | 69 tests on made-up lakes, including the whole single run |
| `requirements.txt` | `rasterio`, `scipy`, `shapely`, `pyproj` for these research tools only, so CI runs the tests. Not in the production image |

## Results
| Check | Result |
|---|---|
| A10 figures with the new scorer (already-used lakes) | All match exactly: pooled, 42 lakes, F1 bound 0.7835, gates, whole-lake recall 0.308 |
| A10 lake list and outlines with the new code (already-used lakes) | Same 45 picked, same 3 dropped, all 42 masks identical |
| Vegetation tests | 293 passed (224 before) |
| Each guard broken on purpose, one at a time, in a private copy (47 cases: the first 38, then 9 after the re-review) | A test fails every time. The hash-pin test was not switched off; instead the pinned hashes were renewed for each break, so that test passed and something else had to catch the break |

**Chance of passing, development only, from 68 used lakes** (details and limits in A11):

| Q1: found mark over all lakes together? | Q2: "water plants"? | PASS |
|---|---|---|
| no | no (default) | about 1 % |
| yes | no | about 16 % (6 % if many 2017 lakes have no image); reviewer's range 1 to 67 % |
| no | yes | about 0 % |
| yes | yes | about 2 to 5 % |

**Finding: "water plants" would probably make this test harder.** Only 32 % of standing-plant spots are marked (reviewer's range 20 to 52 %), so counting them drops the found share from 83 % to 66.6 %, under the 70 % mark. One used lake, Movil, has a large part in that: 137 of the 740 standing-plant spots, 6 marked. Without it the share is 70.4 %. The earlier "yes" recommendation for Q2 on #51 did not account for this.

**Finding: a FAIL is the likely outcome under every answer,** and the run spends the last fresh Minnesota lakes of this kind and size.

## Changes after the independent review of PR 412
The review was clean, with fixes to make before anchoring. No mark changed.

| Fix | What changed |
|---|---|
| Missing tests | 17 new tests, covering the overall "right" mark, the shore limit, the three-year rule, the exact 30-spot, 50 % and 5 % limits, the pinned hashes, the clean-tree and output-folder checks, and the smaller version in the sealed run |
| Scorer not pinned | The protocol holds the hash of `away_test.py`; every run step refuses if it differs |
| Look limits not enforced | The scorer refuses an image beyond 21 days, under 50 % clear or beyond five a lake, and a download over 6 GB or without a byte record |
| "Every other mark is unchanged" | A11 names the two exceptions (low F1 bound on a small sample; false marks hidden on lakes with fewer than 3 plant cells) |
| "The rules were written before the estimate" | Withdrawn. The files and the single commit cannot prove it; A11 says what the record shows |
| Two sister basins of a used lake were on the list | Rule: same first six digits of the DNR lake number as a used lake means not fresh. Both are out, 41 lakes became 39 |
| Movil and the ranges | Added to A11 |

The reviewer counted 738 standing-plant spots; the scorer gives 740. The shares are the same to the whole percent.

The re-review at `72c89ab7` was clean and found three breaks the tests missed. Tests now cover them: the low-plant rule uses all mapped plants and not only floating ones, the "other wording" label in the report, and which scene classes count as clear (cirrus does not). The plan also gained two run rules: after an image refusal that lake's images are all cleared and fetched again, and scoring starts only after every fetch has finished. The scorer, the protocol and the rules hash did not change.

## Downloads the real run needs
| What | Host | Size | Covered? |
|---|---|---|---|
| Sentinel-2 images for up to 39 lakes | `sentinel-cogs.s3.us-west-2.amazonaws.com` (public AWS bucket) | about 1 to 1.6 GB (A10 used 0.95 GB for 42 lakes, A9 1.09 GB for 29); capped at 6 GB | Yes, by Michael's 2026-12-27 19:13 approval (#51 comment 8159778894): free Sentinel-2 images for the Vegetation backtest, 20 GB in total. About 6.7 GB of that is used. That approval was given for the earlier backtest; this reads it as covering the follow-up test |
| Minnesota plant map | none | 0, already on disk | Use covered by the 19:50 approval (comment 8159779325): internal testing, credit, no sharing |
| USGS lake outlines | none | 0, already on disk | Public domain |

## How to run it, once both answers exist
1. Fill in the three `ownerAnswers` values in the protocol file, and nothing else. `away_test status` must still print the rules hash in A11. Review and merge.
2. `python -m vegetation_research.away_test anchor-text`, and post the text on Sector_Ops #51.
3. `away_test select`.
4. Images, into `vegetation/analysis/VEG-AWAY-1/lakes` (`$OUT`): `a9_fetch.py $OUT 1.25 s0 0/4` to `s3 3/4`, and `a9_fetch.py $OUT 1 big big`. Wait until all five have finished. If the scorer later refuses an image, clear all of that lake's images (not its mask or the byte records) and fetch them again; never pick one to delete.
5. `away_test score --out <new folder outside the repository>`. It posts its own start and result on #51.
6. Add the truth id to `CONSUMED_TRUTH`, whatever the result.

## Checks
| Check | Result |
|---|---|
| `ops-check --repo .` | 0 findings |
| `data-check`, `research-check --repo .`, `mission-audit --repo .` | Findings exist; none names a file from this branch |
| Standing memory checks | NOT_APPLICABLE: no runtime, release, deployment or data-access file changed |

## Not verified
* Whether 2017 images exist for the 15 lakes surveyed that year. Checking means contacting the image host for fresh lakes, so it was left for the run.
* The live posts to #51 and the image fetch were not exercised. The ledger was tested against a stand-in for #51.
* The changes made after the re-review (tests, two plan sentences, this record) have not been reviewed.

## Next
Michael's two answers. Closeout: `vegetation/closeouts/2026-12-29-vegetation-next-test.md` in the research home.
