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

**How a depth is read.** The image is placed between two known levels. Only the strip of shore that dries between those two levels is used, and each pixel counts by how dry it looks (0 to 1). How far the strip has dried is turned into feet along the bend of the lake's own curve.

**When no depth is given.** These rules use only the images with known levels, never the answer:

- under three known levels (a bend cannot be found from two)
- under 0.5% of the lake's surface drying per foot (too steep: normal image noise is then worth a foot or more)
- an image with almost no visible water, haze, or too much cloud

So the claim is limited to lakes that show at least 0.5% of their surface drying per foot.

## What is tested

At 23 lakes never used before, the method reads the depth from images taken about 3, 4.5, 8 and 10 ft down (74 lake-and-depth pairs at most).

- The curve never uses an image from the same calendar year as the image being read.
- The measuring step never receives the level of an image being read. Its output is hashed before the levels are joined.
- Lakes were picked by rule from outlines and stored levels. No image of a counted lake was looked at.
- **Every lake that meets the rule is counted, so none is held back.** With 14 lakes, too few would often be left to decide. If this attempt fails, the next one needs lakes with newly gathered levels.

## Pass marks

| Mark | Needed | Against attempt 2 |
|---|---|---|
| C1 | At least 90% of pairs within 0.13 dry share | same |
| C1b | The same on pairs where a share is above 0.13 | same |
| C2 | Share error below "nothing dry" and "typical other lake" | same |
| C3 | Mean depth error at most 0.5 ft | same |
| C4 | Depth error below two no-skill guesses: the nearest calibrated level, and the middle of the gap | new, stricter |

It is a **PASS** only if all five hold and every check does too. **Missing any mark is a FAIL**, also when only the feet miss. Under 20 pairs or 10 lakes is INCONCLUSIVE.

| Check | Must reach |
|---|---|
| A wider dryness scale | C1 to C3 |
| A tighter growth limit for the pool surface (1,500 m) | C1 to C3 |
| Without lakes whose pool surface looks doubtful | C1 to C3 |
| The last test's main water rule (green against short-wave infrared) | the share marks |
| The producer's own water map | the share marks |
| 2,000 resamples of the lakes | beats every guess in at least 95% |

**The last two water rules are judged on shares only,** as every check was in attempt 2. They mark a pixel only wet or dry, so they read depth less well (0.43 and 0.73 ft on used lakes). The producer's map failed the share mark last time. Their depth errors will be reported beside the verdict.

## Can the test decide?

Simulation with the real scoring code, 400 runs each. Error sizes come from the used lakes and are set so that the simulated depth error (0.34 ft) is worse than the measured one (0.27 ft).

| Simulated case | PASS | FAIL | INCONCLUSIVE |
|---|---|---|---|
| Works, errors as measured on used lakes | 95.5% | 1.3% | 3.3% |
| Works, errors twice as large | 20.7% | 63.5% | 15.8% |
| Image says nothing about its level | 0% | 99.8% | 0.3% |
| Curve belongs to another lake | 0% | 100% | 0% |
| Images show 1.4 times the dry share | 0% | 99.8% | 0.3% |

An earlier version of this check gave 83% for 14 lakes. That was too hopeful, because it gave every lake a gentle shore. Steepness is now drawn from the 21 used lakes that were measured, and a quarter of the lakes are assumed lost.

## Practice on used lakes

Four versions were checked on used or never-countable lakes that had no part in shaping that version. **The first three missed, and each miss changed the method.**

| Version | Lakes it was checked on | Depth error | What the miss showed |
|---|---|---|---|
| 1. Straight lines, whole pixels | 7 | 0.82 ft | Dry area grows faster the lower a lake falls |
| 2. Strip and bend (chosen among 24 combinations) | 5 | 0.53 ft | A curve from two known levels has no bend |
| 3. With the three-level rule | 4 | 1.08 ft | Two lakes were too steep to read (0.1% and 0.3% per foot) |
| 4. With the steepness rule (this plan) | CLEANROW | | |

Over all 19 used lakes that version 4 can read, the error is 0.27 ft (95% range 0.21 to 0.34), against 0.76 ft for the middle of the gap. That figure flatters the method, because the rules were found on those lakes. The steepness limit gives the same result anywhere from 0.3% to 0.6%.

## Limits

- The water-level gauge is the truth here. No bed depth is measured, and nothing says where in a lake it is deep.
- Lakes need a level gauge and clear images at several levels.
- A pass is evidence for readiness box 6 (validated) for a **new** Depth release built on such curves. It says nothing new about the release that is live but hidden today, which uses operator tables. Only Michael can change validation status or approve a new release.

## Download

About 7 to 12 GB from `sentinel-cogs.s3.us-west-2.amazonaws.com`, under Michael's approval of 45 GB for development and three attempts together ([comment](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8244113862)). One byte count covers all of them.
