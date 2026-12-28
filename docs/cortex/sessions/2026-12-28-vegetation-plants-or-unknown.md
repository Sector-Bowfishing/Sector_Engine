# Vegetation: the "plants or unknown" output and its local satellite input

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

Branch `cortex/vegetation-plants-or-unknown-2026-12-28` from `b086f9e6`. Written by the Mac mini helper (Claude). It picks up the step the Vegetation session listed as not needing the owner ([Sector_Ops #51](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159778482)), after that session's files had been idle for more than 3 hours. The owner's recorded direction is a smaller version: floating plants away from shore, everything else unknown.

**Nothing is switched on.** No detector threshold, gate, score, rubric, validation status, knowledge release or published contract changed. No Firebase read or write, no download, no schedule.

## What was added
| File (under `brains/vegetation/`) | What it does |
|---|---|
| `runtime/vegetation_brain/plants_or_unknown.py` | Turns the unchanged detector's result into PRESENT or UNKNOWN. Any lake that was looked at but has no plant claim is UNKNOWN with one reason (`ABSENCE_NOT_CLAIMED`), and no cell says "no plant" |
| `runtime/vegetation_brain/scene_input.py` | Reads a local folder of downloaded looks. Checks every file's SHA-256, date, grid and reflectance offset. A bad input refuses the run |
| `runtime/run.py` | `--scene-input DIR`, off by default, only with `--dry-run`. It doesn't stand in for the release approval |
| `research/tools/vegetation_research/build_scene_input.py` | Writes the index for a folder of saved looks |

## Results
| Check | Result |
|---|---|
| Default dry run against main (clock removed) | Identical, 964,339 bytes |
| Real looks: 71 already-used Minnesota lakes, 330 looks | Same plant cells as the unchanged detector on all 71. 56 PRESENT; the 15 it called "not observed" are now UNKNOWN |
| Vegetation tests | 224 passed (180 before) |

The real-look check opened no plant survey and scored nothing, so it says nothing about accuracy.

**Found on real data:** the first version checked every look's pixels for a leftover reflectance offset, and refused three genuine hazy looks (water at 809 to 1,105 digital numbers). Their metadata says the offset was already removed. The input now checks pixels only when the metadata doesn't settle it. That agrees with the A9 and A10 scorers' rule on all 330 looks, and is stricter where metadata is missing. No limit was changed.

**Independent review (round 1): NOT CLEAN, all seven findings fixed with tests.** The two blocking ones: a published note could be read as "no result means no plants", and a "confirmed" offset let wrongly labelled `sentinel-2-c1-l2a` looks through as false plants. The others: damaged files crashed instead of refusing, one look could be listed three times, an empty `--scene-input` value was ignored, the reason passed on the detector's "none seen", and the offset rule's description was overstated.

## What it does not do
- **It doesn't say "floating".** The detector can't separate floating from emergent plants, so the type stays `NOT_CLASSIFIED`. The final wording is the owner's (question 2 on #51).
- **It isn't validated.** This detector failed gate (a) in A10. Riverside trees are still flagged; the tree-rule attempt of 2026-12-28 failed its marks (#51 comment 8159780325).
- **It doesn't fetch images.** Someone has to supply the folder. A live feed needs an approved source and a Pulse job.
- **It gives an area and a cell count, not map positions.** The looks' coordinates aren't carried into the output.

Readiness: still 0 of 5 boxes. Box 3 (real values) stays unticked, because no approved run uses this input.

## Standing memory checks
| # | Status | Evidence |
|---|---|---|
| 1 Knowledge ownership and storage | PASS | Unchanged; release declared in `brain.json` |
| 2 Developer-machine paths | PASS | None in the new files; the folder is an explicit argument |
| 3 Release loading and versioning | PASS | `K.load()` still runs first; `build_release_manifest.py --check` OK |
| 4 Memory unavailable | PASS | Existing refusal tests pass; the new flag still needs `--allow-unapproved-release` |
| 5 Separation | PASS | Looks are observations, held apart from the release; the runtime imports no research code |
| 6 Pulse independence | NOT_APPLICABLE | No production job |

`ops-check`: 0 findings. `data-check` and `research-check --repo`: none of their findings name the new files.

## Next
1. Owner answers on #51: the pooled 70 % mark, and "water plants" wording.
2. Lock and post the next sealed test's rules, then run it once on fresh lakes through this input.
