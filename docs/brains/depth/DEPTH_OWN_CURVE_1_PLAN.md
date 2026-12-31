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

**When no depth is given.** These rules use only the images with known levels and the image itself, never the answer:

- under three known levels (a bend cannot be found from two)
- under 0.5% of the lake's surface drying per foot (too steep: normal image noise is then worth a foot or more)
- an image with almost no visible water, haze, or too much cloud
- an image whose depth changes by over 1 ft when a wider dryness scale is used (haze has moved one of the two)
- a lake without an operator's area table whose pool area in the images is over 25% off its map outline

One clear image is enough for a level below pool, because many levels only ever have one. The pool itself needs three.

One more rule does use the true level, and it is a limit on the claim: a level is only scored if the lake's curve reaches past it. If a lake has no good image at 12 ft, its 8 and 10 ft levels are not scored. On used lakes this removed 6 of 57 pairs, all at 8 or 10 ft, which the method had read as about 6 ft.

So the claim is limited to lakes that show at least 0.5% of their surface drying per foot, and to levels inside the range of the lake's own known levels.

## What is tested

At 31 lakes never used before, the method reads the depth from images taken about 3, 4.5, 8 and 10 ft down (94 lake-and-depth pairs at most).

- The curve never uses an image from the same calendar year as the image being read.
- The measuring step never receives the level of an image being read. Its output is hashed before the levels are joined.
- Lakes were picked by rule from outlines and stored levels. No image of a counted lake was looked at.
- **Every lake that meets the rule is counted.** If this attempt fails, the next one needs lakes with newly gathered levels.
- The first draft had 23 lakes, all with an approved live gauge link. Eight more meet the same rule without one, and were added from levels and outlines alone.
- Four counted lakes (Berlin, Ashtabula, Pend Oreille, Stockton) were named as practice lakes for some hours, then taken back. No image of them was read. Only Berlin's list of images was fetched.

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
| Without flagged lakes (pool area over 25% off the operator's table); at most 20% may be flagged | C1 to C3 |
| The last test's main water rule (green against short-wave infrared) | the share marks |
| The producer's own water map | the share marks |
| 2,000 resamples of the lakes | beats every guess in at least 95% |

**The last two water rules are judged on shares only,** as every check was in attempt 2. They mark a pixel only wet or dry, so they read depth less well (0.53 and 1.17 ft on used lakes). The producer's map failed the share mark last time. Their depth errors will be reported beside the verdict.

## Can the test decide?

Simulation with the real scoring code, 400 runs each. The assumptions are a little worse than what was measured on used lakes.

| Assumption | Measured on used lakes | Simulated |
|---|---|---|
| Depth error | 0.34 ft | 0.36 ft |
| Lakes lost to ice, cloud or poor water (steep ones come on top) | 4 of 21 (19%) | 25% |
| Single levels lost at a readable lake | 5 of 44 (11%) | 15% |
| Pool area doubtful, lake with a sound table | 2 of 21 (10%) | 12% |
| Pool area doubtful, lake with only an outline | 4 of 9 (44%) | 45% |

| Simulated case | PASS | FAIL | INCONCLUSIVE |
|---|---|---|---|
| Works, errors as above | 87.3% | 2.0% | 10.7% |
| Works, errors twice as large, more lakes lost | 3.3% | 64.5% | 32.3% |
| Image says nothing about its level | 0% | 100% | 0% |
| Curve belongs to another lake | 0% | 100% | 0% |
| Images show 1.4 times the dry share | 0% | 100% | 0% |

Three earlier versions of this check (83%, 95.5%, 91%) were too hopeful. They left out steep shores, lost too few lakes, and left out doubtful pool areas.

## Practice on used lakes

Each version was checked on used or never-countable lakes. **Three checks missed, three were undecided and the last one met its bar.** Most of them changed the method.

| Check | Lakes read | Depth error | What it showed |
|---|---|---|---|
| 1. Straight lines, whole pixels | 7 | 0.82 ft | Miss. Dry area grows faster the lower a lake falls |
| 2. Strip and bend (chosen among 24 combinations) | 5 | 0.53 ft | Miss. A curve from two known levels has no bend (seen at Milton) |
| 3. With the three-level rule | 4 | 1.08 ft | Miss. Two lakes were too steep to read (0.1% and 0.3% per foot) |
| 4. With the steepness rule | 1 of 4 | 0.23 ft | Undecided. Too few good images at three lakes |
| 4b. More images per level | 1 of 6 | 0.55 ft | Undecided. Two lakes only ever have one image at 1.5 ft |
| 5. One image is enough at a level below pool | 3 of 6 | 0.23 ft | Undecided. Milton had shaped the method and its result was already known |
| 6. The same method on eight lakes never read before | 7 of 8 | **0.27 ft** (0.17 to 0.40), 18 pairs | **Bar met:** at least 3 lakes and 5 pairs, at most 0.40 ft |

For check 6 the lakes, the settings and the bar were written down before any of its images was fetched.

**One rule was added after check 6 and has not been checked on new lakes:** the 1 ft limit between the two dryness scales. In check 6 the wider scale read 0.47 ft, close to its 0.5 ft limit, because of haze. With the rule it reads 0.28 ft and the main reading goes from 0.27 to 0.31 ft. So the rule makes that check easier to meet, but does not improve the main score.

Over all 31 used lakes this plan can read (69 pairs, including those it was shaped on) the error is **0.34 ft** (0.28 to 0.41), against 0.76 ft for the middle of the gap.

## Limits

- The water-level gauge is the truth here. No bed depth is measured, and nothing says where in a lake it is deep.
- Lakes need a level gauge and clear images at several levels.
- A pass is evidence for readiness box 6 (validated) for a **new** Depth release built on such curves. It says nothing new about the release that is live but hidden today, which uses operator tables. Only Michael can change validation status or approve a new release.

## Download

About 15 to 25 GB (14.5 GB is already used) from `sentinel-cogs.s3.us-west-2.amazonaws.com`, under Michael's approval of 45 GB for development and three attempts together ([comment](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8244113862)). One byte count covers all of them.
