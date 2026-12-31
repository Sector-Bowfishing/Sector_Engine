# Depth in feet from a lake's own images: test plan (DEPTH-OWN-CURVE-1, attempt 3)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine

**Status: draft. Not locked, no counted image read.** The exact rules are in [the protocol file](../../../brains/depth/research/tools/depth_research/records/DEPTH-OWN-CURVE-1.protocol.json). If this page and that file differ, the file wins.

## Earlier attempts

| Attempt | Test | Result |
|---|---|---|
| 1 | DEPTH-SAT-SHARE-1 | FAIL: 24 of 29 points within 0.13 (83%; 90% needed) |
| 2 | DEPTH-DATED-IMAGE-2 | INCONCLUSIVE: 36 of 36 pairs within 0.13, but 1.13 ft against 0.5 ft. The producer's water map passed 8 of 9 (90% needed). Depth beat the typical-lake guess in 84% of lake resamples (95% needed) |

Every further attempt raises the chance of a lucky pass. That is why each attempt uses lakes no earlier one used, and no mark is loosened.

## What changed

The 1.13 ft came from the operator's area table, which turns dry area into feet. At most lakes 1 ft of level is only about 2.6% of the area, so a small area error becomes a large depth error ([diagnosis](../../cortex/sessions/2026-12-30-depth-feet-diagnosis.md)).

The new method does not use that table. It builds each lake's curve from the lake's own Sentinel-2 images on days with a known level: at pool and about 1.5, 6 and 12 ft down.

## What is tested

At 14 lakes never used before, the method reads the depth from images taken about 3, 4.5, 8 and 10 ft down (44 lake-and-depth pairs at most).

- The curve never uses an image from the same calendar year as the image being read.
- The measuring step never receives the level of an image being read. Its output is hashed before the levels are joined.
- Lakes were picked by rule from outlines and stored levels. No image was looked at. 20 lakes are held back for later attempts.

## Pass marks

| Mark | Needed | Against attempt 2 |
|---|---|---|
| C1 | At least 90% of pairs within 0.13 dry share | same |
| C1b | The same on pairs where a share is above 0.13 | same |
| C2 | Share error below "nothing dry" and "typical other lake" | same |
| C3 | Mean depth error at most 0.5 ft | same |
| C4 | Depth error below two no-skill guesses: the nearest calibrated level, and the middle of the gap | new, stricter |

It is a **PASS** only if all five hold and every check does too. The checks are the last test's water rule, a tighter growth limit, no flagged lakes, and beating all guesses in at least 95% of 2,000 lake resamples. **Missing any mark is a FAIL**, also when only the feet miss. Under 20 pairs or 10 lakes is INCONCLUSIVE.

**The producer's own water map is a check on shares only,** the mark it failed last time. On used lakes it reads depth about 1 ft off, so it is not expected to reach 0.5 ft. Its depth error will be reported beside the verdict.

## Can the test decide?

Simulation with the real scoring code, 400 runs each. Error sizes are assumptions based on the used lakes ("large" doubles them).

SIMTABLE

## Practice on used lakes

DEVTABLE

## Limits

- The water-level gauge is the truth here. No bed depth is measured, and nothing says where in a lake it is deep.
- Lakes need a level gauge and clear images at several levels.
- A pass is evidence for readiness box 6 (validated) for a **new** Depth release built on such curves. It says nothing new about the release that is live but hidden today, which uses operator tables. Only Michael can change validation status or approve a new release.

## Download

About 7 to 12 GB from `sentinel-cogs.s3.us-west-2.amazonaws.com`, under Michael's approval of 45 GB for development and three attempts together ([comment](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8244113862)). One byte count covers all of them.
