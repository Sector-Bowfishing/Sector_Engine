# Depth in feet from a lake's own images: test plan (DEPTH-OWN-CURVE-1, attempt 3)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine

**Status: locked on 2026-12-31 and run once on 2027-01-01. The verdict is PASS** ([result](../../cortex/sessions/2027-01-01-depth-own-curve-1-result.md)). The rest of this page is the plan as it stood before the run. The exact rules are in [the protocol file](../../../brains/depth/research/tools/depth_research/records/DEPTH-OWN-CURVE-1.protocol.json). If this page and that file differ, the file wins.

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
- an image whose depth changes by over 1 ft when a wider dryness scale is used (probably haze)
- a lake without an operator's area table whose pool area in the images is over 25% off its map outline

One clear image is enough for a level below pool, because many levels only ever have one. The pool itself needs three.

One more rule does use the true level, and it is a limit on the claim: a level is only scored if the lake's curve reaches past it. If a lake has no good image at 12 ft, its 8 and 10 ft levels are not scored. On used lakes this removed 7 of 76 pairs, all at 8 or 10 ft, which the method had read as about 6 ft.

So the claim is limited to lakes that show at least 0.5% of their surface drying per foot, and to levels inside the range of the lake's own known levels.

## What is tested

At 31 lakes never used before, the method reads the depth from images taken about 3, 4.5, 8 and 10 ft down (94 lake-and-depth pairs at most).

- The curve never uses an image from the same calendar year as the image being read. The outline of the pool and of open water does use images of all years.
- The measuring step never receives the level of an image being read. Its output is hashed before the levels are joined.
- Lakes were picked by rule from outlines and stored levels. No image of a counted lake was looked at.
- **None is held back.** 13 more lakes would meet the size, outline and datum rules, but their level files are left out: 11 come from data.usbr.gov, which forbids automated reads, and 2 are planned rule curves, not measured levels. A next attempt needs newly gathered levels.
- The first draft had 23 lakes. Eight more were added on 2026-12-31, from levels and outlines alone. Seven were not in the list of lakes that first search used. Lake Martin was, but the search had matched it to another reservoir's level file.
- Some lakes will probably drop out: Ashtabula's low levels fall in winter ice, and Pend Oreille is probably too steep.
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

**The last two water rules are judged on shares only,** as every check was in attempt 2. They mark a pixel only wet or dry, so they read depth less well (0.54 and 1.10 ft on used lakes). The producer's map failed the share mark last time. Their depth errors will be reported beside the verdict.

## Can the test decide?

Simulation with the real scoring code, 400 runs each. The assumptions are as measured on used lakes or a little worse.

| Assumption | Measured on used lakes | Simulated |
|---|---|---|
| Depth error | 0.35 ft | 0.36 ft |
| Lakes lost to ice, cloud or poor water (steep ones come on top) | 4 of 21 (19%) | 25% |
| Single levels lost at a readable lake | 5 of 44 (11%) | 15% |
| Pool area doubtful, lake with a sound table | 1 of 20 (5%) | 12% |
| Pool area doubtful, lake with only an outline or no sound table | 5 of 11 (45%) | 45% |

| Simulated case | PASS | FAIL | INCONCLUSIVE |
|---|---|---|---|
| Works, errors as above | 87.3% | 2.0% | 10.7% |
| Works, errors twice as large, more lakes lost | 3.3% | 64.5% | 32.3% |
| Image says nothing about its level | 0% | 100% | 0% |
| Curve belongs to another lake | 0% | 100% | 0% |
| Images show 1.4 times the dry share | 0% | 100% | 0% |

If 35% of lakes are lost instead of 25%, the chance of a pass is about 76 to 81%. Three earlier versions of this check (83%, 95.5%, 91%) were too hopeful. They left out steep shores, lost too few lakes, and left out doubtful pool areas.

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
| 6. The method as it then was, on eight lakes never read before | 7 of 8 | **0.27 ft** (0.17 to 0.40), 18 pairs | **Bar met:** at least 3 lakes and 5 pairs, at most 0.40 ft |

For check 6 the lakes, the settings and the bar were written down before any of its images was fetched.

**Two rules were added after check 6, and neither has been checked on new lakes:** the doubtful-pool rule for lakes without a sound table, and the 1 ft limit between the two dryness scales. This is what they do to check 6:

| Check 6 scored with | Lakes / pairs | Main reading | Wider scale (limit 0.5 ft) |
|---|---|---|---|
| The rules as they were | 7 / 18 | 0.27 ft (0.17 to 0.40) | 0.47 ft |
| Plus the doubtful-pool rule | 6 / 14 | 0.30 ft (0.19 to 0.43) | **0.53 ft, a miss** |
| Plus both rules (this plan) | 6 / 14 | **0.35 ft** (0.21 to 0.50) | 0.31 ft |

**So the plan as locked meets the practice bar at 0.35 ft, but it needs the 1 ft limit to do so.** Both rules are decided without the level of the image being read. The 1 ft limit makes the wider-scale check easier to meet; it makes the main reading slightly worse, not better. The result will show the scores without that limit beside the verdict.

Over all 26 used lakes this plan can read (55 pairs, including those it was shaped on) the error is **0.35 ft** (0.28 to 0.43), against 0.76 ft for the middle of the gap.

## Limits

- The water-level gauge is the truth here. No bed depth is measured, and nothing says where in a lake it is deep.
- Lakes need a level gauge and clear images at several levels.
- A pass is evidence for readiness box 6 (validated) for a **new** Depth release built on such curves. It says nothing new about the release that is live but hidden today, which uses operator tables. Only Michael can change validation status or approve a new release.

## Download

About 20 to 30 GB (14.5 of 45 GB is already used, so it may come close to the limit) from `sentinel-cogs.s3.us-west-2.amazonaws.com`, under Michael's approval of 45 GB for development and three attempts together ([comment](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8244113862)). One byte count covers all of them.
