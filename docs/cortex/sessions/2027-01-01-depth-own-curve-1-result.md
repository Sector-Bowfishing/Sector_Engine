# Depth in feet from a lake's own images: result (DEPTH-OWN-CURVE-1, attempt 3), 2027-01-01

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine

**Result: PASS, in the single counted run.** 17 of the 31 registered lakes could be read, giving 45 lake-and-depth pairs. Depth's validation status is unchanged; only Michael can change it.

| Mark | Needed | Got | |
|---|---|---|---|
| C1: dry share within 0.13 | at least 90% | 100% (45 of 45) | met |
| C1b: the same, on pairs where either share is above 0.13 | at least 90%, on 5 or more pairs at 4 or more lakes | 100% (7 of 7) | met |
| C2: average share error | below both guesses | 0.008; "nothing dry" 0.071, "typical other lake" 0.087 | met |
| C3: average depth error, each lake counting once | 0.5 ft or less | **0.40 ft** | met |
| C4: average depth error | below both no-skill guesses | 0.40 ft; middle of the gap 0.99 ft, nearest known level 1.60 ft | met |
| Lead over all guesses | in 95% of lake resamples | 100% | met |
| Enough data | 10 lakes and 20 pairs | 17 and 45 | met |

| Registered check | Needed | Depth error | Result |
|---|---|---|---|
| Wider dryness scale | every mark | 0.42 ft | held |
| Growth limit 1,500 m | every mark | 0.40 ft | held |
| Without flagged lakes | every mark | 0.40 ft | held; no lake was flagged, so it repeats the main run |
| Green and short-wave images (`greenSwir`) | shares only | 0.62 ft | held on shares; over 0.5 ft |
| The producer's own water map | shares only | 1.32 ft | held on shares; over 0.5 ft |

Earlier attempts: 1 was a FAIL (24 of 29 points, 83%; 90% needed). 2 was INCONCLUSIVE (36 of 36 shares, 1.13 ft). **This is the third attempt, and repeated attempts raise the chance of a lucky pass.** Each used lakes no earlier one had used, and no mark was loosened.

## How firm it is

These figures were worked out after the run and are not registered marks.

- **The 0.5 ft mark is met, but not with certainty for other lakes.** The 95% range is 0.25 to 0.60 ft. The average is 0.5 ft or less in 88% of lake resamples. The registered mark is on the average, not on the range.
- **Two lakes carry most of the error.** Lake Martin AL is off by 1.5 ft and Allegheny PA by 1.2 ft. The other 15 are each under 0.5 ft on average, and the middle lake is at 0.27 ft.
- **38 of 45 pairs are within 0.5 ft** and 42 are within 1 ft.
- **The 1 ft haze limit did not help the pass.** It was added after the last practice check. Without it the error is 0.35 ft over 46 pairs, and the wider scale is at 0.49 ft, still within 0.5 ft. At Lake Martin it removed five images at 4.5 ft that read close to the truth.
- **The doubtful-pool rule removed nothing.** It was the other late rule.
- **C1b rests on 7 pairs,** so 100% there is weaker than it looks.

## The lakes that gave no depth

**14 of 31 lakes (45%) gave none, more than the 25% assumed in the plan.** The pass is about lakes the method can read, and it says so itself when it can't.

| Reason | Lakes |
|---|---|
| Fewer than 3 usable images at pool | Center Hill TN, Cumberland KY |
| Too little always-wet water found | Great Sacandaga NY |
| No image had a usable curve from other years | Broken Bow OK, Canyon Ferry MT, Isabella CA, Jennings Randolph MD, Kerr NC, Ashtabula ND, Pend Oreille ID, Travis TX, Raystown PA, Salamonie IN, Wanaque NJ |

The last reason covers several causes, for example too few good images at pool or at the known levels, or a shore too steep to read. The tool does not record which one applied to each image.

## What it means

- **For a lake with a level gauge and enough clear images, a curve built from its own images turns dry shoreline into feet of water-level drop to about 0.4 ft.** The operator's tables in attempt 2 gave 1.13 ft.
- **It is not a depth map.** The gauge is the truth here. No bed depth was measured, and nothing says where in a lake it is deep.
- **It doesn't validate the release that is live but hidden today.** That one uses operator tables. These curves would be a new Depth knowledge release, which needs Michael's approval.
- It is evidence for readiness box 6 (validated). The box moves only with Michael's yes.

## How it ran

- **Lock:** [anchor 8268508992](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8268508992), posted 2026-12-31 before any counted image was listed or read. Protocol sha256 `0a3cb006…c38d4`.
- **Run:** start 8294848865, result 8294899043, from commit `3d9ef7da`. The ledger audit has no findings and shows one counted run.
- **Download:** 1,116 images kept. 16.7 GB for this test and 31.2 GB in total, of the 45 GB Michael approved (comment 8244113862).
- **Network faults:** 29 read errors. After each one a script outside the tool waited at least 10 minutes and ran the same command again. Images that failed three times were dropped by the registered rule.
- **Reviews before the lock:** two independent reviews. Both first said not to lock; the second confirmed the fixes.

## Limits

- These 31 lakes are used up. A later test on them can't be called fresh.
- Most of the evidence is shallow. 10 of the 17 lakes were scored only at 3 and 4.5 ft; the 8 and 10 ft levels have 13 pairs at 7 lakes.
- A curve needs images at known levels from other years, so the method can't start at a lake without a gauge record.

**Changed here:** one result record, the `DEPTH-VAL-001` evidence list, the plan's status line and this record. No runtime code, knowledge release, tolerance, score, rubric, validation status or live setting.

**Closeout** (in the research home): `depth/closeouts/2027-01-01-depth-own-curve-1.md`.

Contains modified Copernicus Sentinel data 2017–2026.
