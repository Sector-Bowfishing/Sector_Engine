# Depth against dated satellite images: test plan (DEPTH-DATED-IMAGE-2)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

**Status: run once on 2026-12-30. The verdict is INCONCLUSIVE** ([result](../../cortex/sessions/2026-12-30-depth-dated-image-2-result.md)). The rest of this page is the plan as it stood before the run. The exact rules are in [the protocol file](../../../brains/depth/research/tools/depth_research/records/DEPTH-DATED-IMAGE-2.protocol.json). If this page and that file differ, the file wins.

This replaces DEPTH-DATED-IMAGE-1, a draft on Landsat images from two Microsoft hosts. **That draft was never anchored and never run.** Its image addresses needed a signed access token, which Cortex may count as a credential. Sentinel-2 images are in an open bucket that needs none. The pass marks and the 27 counted lakes are the same.

## The question for Michael

May the Mac mini download parts of public Sentinel-2 images for this test, about 10 GB and never more than 20 GB, from one open Amazon bucket, at no cost and with no account?

- `sentinel-cogs.s3.us-west-2.amazonaws.com`

No lake-level download is needed. The level histories are already on the mini.

If yes, this is the comment to post on Sector_Ops #51:

```
## Owner approval (Michael, YYYY-MM-DD)

I approve the DEPTH-DATED-IMAGE-2 download to the Mac mini: parts of public Sentinel-2 L2A images (scene classes, green, short-wave infrared) from sentinel-cogs.s3.us-west-2.amazonaws.com. At most 20 GB in all, at no cost and with no account. It may start only after the host is registered and its terms and robots.txt are recorded.
```

The tool checks only that the comment has that heading, this test's name and the host. It can't tell a yes from a no. **Before any download, a person must read the comment and confirm that it approves this one.** The earlier approval of 20 GB of Sentinel-2 images (#51 comment 8159778894) was for Vegetation's test and does not cover this one.

**If the 20 GB limit is reached, the download stops.** If the counted lakes are not complete by then, the test stays unscored. A higher limit needs Michael's yes and a new protocol id.

## Why

The first satellite test (DEPTH-SAT-SHARE-1) failed: 24 of 29 points were within Depth's own tolerance, 83% against a mark of 90%. It compared Depth with a summary of how often each spot was wet from 1984 to 2021, while most level histories were shorter. So a miss could come from Depth or from the comparison. A dated image on a day with a known lake level removes that mismatch.

## What is tested

When a lake stands about 3 or 6 ft below pool, the share of the pool surface that is dry matches Depth's number within 0.13. Depth must also beat two simple guesses: "nothing is dry" and "the same as a typical other lake".

- **Counted lakes:** 27 lakes and 38 lake-and-depth pairs: 25 at 3 ft, 12 at 6 ft, 1 at 10 ft. None was in the first test. Dates run from 2022-01-01 to 2026-09-30, after the old wetness summary ends.
- **Development lakes:** 6 of the first test's 7 lakes. They run first and are never counted. Buckhorn is out because 55% of its area is shoreline strip; the counted lakes' limit is 30%.
- **How lakes were chosen:** from ratings, lake outlines and stored levels only. `check-selection` rebuilds the same list.
- **Past comparisons:** in October 2026, Depth research compared the old wetness map with operator area change per foot at 11 lakes (commit `4f84041d`). Three of them, Patoka IN, Brookville IN and Cave Run KY, were on this plan's first list, which wrongly said no such comparison existed. All 11 are now left out. For the 27 lakes that remain, the same map has been compared with their outlines, and 5 have stored wetness summaries. I found no comparison with a rating, a level or an area change.

## Rules fixed now

| Rule | Setting |
|---|---|
| Lake level | Stored daily level on the image date. The days before and after must be within 0.25 ft, and the level within 0.5 ft of the depth step |
| Images | Sentinel-2 L2A. One satellite on one date, with every tile the lake needs. Least cloudy first (60% or less), then earliest; one per date, up to 6 at pool and 4 per depth step |
| Scene list | The bucket's own folder list, by tile, year and month. An incomplete list stops the download |
| Several scenes of one tile and date | Only the highest processing baseline. If more than one scene has it, all are joined, highest number first. So a pass delivered in parts adds up, and a repeat changes nothing |
| Tiles | Only the tiles the shoreline needs, joined on one 20 m grid. Each pixel takes all its bands from the first scene that has data there |
| Cloud | Scene classes: no data, defective, cloud, cloud shadow, thin cirrus and snow don't count. At least 95% of the lake outline must be clear, then 90% of the measured pool surface. Images whose always-wet water doesn't look like water are dropped |
| Water | Green brighter than short-wave infrared (MNDWI above 0). The producer's own water class is a check run |
| Very dark values | In these files 0 means no data and 1 means too dark to measure. Open water is often at 1 in short-wave infrared, so 1 or less with green above 1 counts as water. If both bands are at 1 or less, the pixel counts as not seen. Both shares are reported. A short-wave value of 0 with green above 1 also counts as water, although 0 means no data. The only limit on that is the missing-band check: if over 1% of clear land is 0, the image is refused |
| Minimum per lake | 3 good images at pool, 2 at a depth step |
| Minimum for a verdict | 20 pairs from 10 lakes, checked before any Depth number is used |

## Pass marks

| Mark | Needed | Compared with the first test |
|---|---|---|
| C1 | 90% of pairs within 0.13 | Same |
| C1b | The same 90% on pairs where the rated or seen share is above 0.13 | New, stricter |
| C2 | Lower average error than both simple guesses | Same |
| C3 | Average error of 0.5 ft or less, as depth | Same |

- **PASS_ALL:** all four. **PASS_SHARE_ONLY:** all but C3. **FAIL:** C1, C1b or C2 missed. A FAIL is final.
- **INCONCLUSIVE:** no evidence for or against Depth, and not a pass. It applies when there is too little data. It also applies when a PASS doesn't hold up: a check run disagrees, too few pairs could have missed, over 20% of lakes have an uncertain pool surface, or Depth beats the guesses in under 95% of lake resamples. It can never replace a FAIL.

**Other differences from the first test:**
- Depths of 1 and 2 ft are dropped. Their dry shares are so small that almost any Depth would pass, so this makes C1 harder.
- The minimum rises from 5 lakes to 10.
- **Looser: uncertain pool surface.** The first test called its result uncertain if any one lake's pool area was over 25% off. With 27 lakes, one is likely (Keystone's outline is already 43% larger than its rated area). Now a pass must hold without such lakes, and they may be at most 20% of lakes.
- **Looser: how far the pool may grow past its outline.** The limit is 3,000 m, checked at 1,500 and 4,500 m. The first test used 9,900 m, checked at 3,000 and 19,800 m, because its Mississippi outlines cover under half the pool. Most of these outlines are within about 20% of the rated area, and a wider limit could take in rivers. But a tighter limit can cut off real pool, and the narrower checks are easier to survive. The development lakes are measured at 9,900 m and at 3,000, 1,500 and 4,500 m.

## Would the test tell right from wrong?

500 made-up runs per case with the real scoring code. The error sizes are my assumptions, not measurements. "Pass" adds both kinds of pass; the rest are INCONCLUSIVE.

| Depth in the simulation | Small errors: pass / fail | Expected errors: pass / fail | Large errors: pass / fail |
|---|---|---|---|
| Right: every rating exact | 99.8% / 0% | 99% / 0% | 25% / 23% |
| Right: ratings typically 25% off per lake | 70% / 20% | 59% / 19% | 13% / 50% |
| Wrong: ratings belong to other lakes | 0% / 99.8% | 0% / 99.6% | 0% / 99.8% |
| Wrong: true dry share is 0.4 or 0.5 times the rating | 0% / 100% | 0% / 100% | 0% / 100% |
| Wrong: true dry share is twice the rating | 0% / 100% | 0.4% / 96% | 20% / 57% |
| Wrong at 3 lakes in 7 (0.4 times) | 35% / 52% | 10% / 72% | 0.6% / 90% |
| Slightly wrong: 0.75 times everywhere | 49% / 0% | 3% / 10% | 0% / 85% |

- Only 10 of the 38 pairs, at 9 lakes, have a rated dry share above 0.13. The rest can miss only if the lake dries much more than Depth says. C1b and C2 carry the test.
- A badly wrong Depth fails. A Depth that is a quarter off everywhere, or wrong at only some lakes, can pass.
- A right Depth can fail if the satellite errors are large. Trees and plants hide shallow water, and ponds or mud look wet; both make the seen dry share too small.
- Bright dry lakebed can be misread as cloud and left out. That also favours images showing less dry ground, and would make a right Depth look too high.
- **Why the slightly wrong Depth now passes less often.** With small errors it passed 96% of runs on the first list of 30 lakes, and it passes 49% on these 27. The three lakes that were removed (Patoka, Brookville and Cave Run) dry less than a typical lake: 0.05 to 0.11 rated, against 0.09 to 0.17. So even a Depth that is a quarter off beat the "typical lake" guess there by a wide margin. Without them its lead is smaller. It still beats both guesses on average, but often in under 95% of the lake resamples. In a check of 150 runs with small errors, that rule caused every block (80 of 80). The marks did not change.
- PASS_ALL needs small errors. With expected errors even an exact Depth gets PASS_SHARE_ONLY.

## The first test's five misses

The development run looks again at the five missed points (Enid and Grenada at 6 and 10 ft, Sardis at 10 ft). If they disappear at 2 or more of the 3 lakes and stay at none, the old method was mostly to blame. If they stay at 2 or more and disappear at none, it wasn't. Anything else is unclear. This changes neither verdict.

This answer is weaker than it was in the first draft. The first test used Landsat data and this one uses Sentinel-2, so the satellite, the pixel size and the method have all changed. If a miss disappears, the change of satellite could be the reason.

## When the counted run may be stopped

After the development run, the counted run goes ahead as registered unless one of these three faults is found:

1. Fewer than 3 of the 6 development lakes can be measured, at the 9,900 or the 3,000 m limit. The tool decides this without using a rating, and then refuses the counted run.
2. The development run can't finish without a change to the code or the protocol.
3. The code breaks a rule in the protocol. A failing test on made-up data must show it, and a comment on #51 must name the rule before the counted download starts.

The size or direction of any gap between Depth and the images is never a fault. Neither are the five-misses answer, pool-area differences or a difference between the two limits. A fault means this protocol is withdrawn, the reason is posted, and a new one is registered.

## Sources

| Source | Host | Terms and robots.txt | Download |
|---|---|---|---|
| Sentinel-2 L2A: scene classes, short-wave infrared, green | `sentinel-cogs.s3.us-west-2.amazonaws.com` | Copernicus Sentinel data, free and open; credit line "Contains modified Copernicus Sentinel data [Year]". Terms, account and robots.txt (404, so no crawling rules) are recorded in Cortex 3.2.1, `open-data-host-sentinel-cogs-2026-12-29.md`, and the host is in `tools/research/sources.json` (2026-12-29). The tool checks robots.txt again before its first request | Counted lakes about 7.8 GB (up to 314 images); development lakes about 2.2 GB (up to 100); lists and descriptions about 0.2 GB. The tool stops at 20 GB |
| Army Corps daily lake levels (CWMS) | None: files already on the mini, fixed by hash | Registered as `usace-cwms` | 0 |
| Ratings and lake outlines | None: already stored, fixed by hash | As in the first test | 0 |

Sizes are estimates: whole file blocks around each lake, at an assumed compression. Green is read from the file's own half-size copy at 20 m, which saves about 8 GB. If a file has no such copy, the download stops. If the host refuses or redirects, the download stops too. No other host is tried.

The tool counts the body of every reply, across restarts and both sets of lakes. Each request is counted at the most it may bring before it is sent. That is corrected only when the reply arrives whole, so a broken transfer stays counted in full. Headers and network overhead are not counted. Image addresses are built from tile names, never taken from a reply, and the image reader may open GeoTIFF files only. For each image the tool records the address, the retrieval time, the licence and the credit line, with each scene's processing baseline and offset flag. It also lists every date dropped for a missing tile or for cloud.

Each set of lakes is downloaded once under this protocol. The run ledger records the folder at the start and the finished list at the end. A second folder is refused, and only the recorded images can be scored.

**Lakes that need joined tiles:** 5 of the 27 (Bull Shoals, El Dorado, Eufaula, Lanier, Texoma). Tile names were worked out by formula and match the names stored for other lakes. If an orbit covers only part of a lake, it has fewer images or drops out before scoring.

**Lakes where the growth margin is cut short:** a second tile is never added just for the margin, because that would cost dates. On one side the tiles reach less than the 4,500 m limit past the outline at Beaver (2,791 m), Sam Rayburn (2,485 m) and Tuttle Creek (1,120 m), and less than 9,900 m at the development lakes Allatoona (8,717 m) and Okatibbee (4,179 m). Pool surface beyond that is not seen.

At Beaver, Sam Rayburn and Tuttle Creek this cuts the main 3,000 m measurement too, so their dry share can come out too high or too low. The growth checks would not notice. On that side the 3,000 and 4,500 m runs see the same area, and at Tuttle Creek the 1,500 m run does too. These three lakes hold 5 of the 38 pairs.

**Not checked: the offset.** The water rule needs both bands of a scene to carry the same offset. That is an assumption. Six stored Vegetation images from this bucket say the offset was not applied, but their values show it was, so the flag can be wrong.

**Sentinel-2 images already used at these lakes:**
- Vegetation research stored images from 2017 to 2019 at Keystone, Wilson and Allatoona. They are older than the counted dates, and Allatoona is a development lake.
- It planned a seasonal study at Milford and Sam Rayburn, and recorded it as not run.
- The daily water-clarity job reads recent images of the app's lakes. Its outline file holds all 27 counted lakes.
- I found no record that compares any of these images with a rating, a lake level or a dry share.

## Before it can run

1. Michael's yes: the comment above, read and confirmed by a person.
2. A Cortex maintenance session adds this one host to the open-data list. Cortex forbids other `amazonaws.com` hosts (CG-3.2-7 in the gap log).
3. The Copernicus terms and the bucket's robots.txt are recorded, and the host is registered in `tools/research/sources.json` with `openData: true`.
4. Independent review, merge, then the protocol's anchor comment on #51.

Then, from `brains/depth/research/tools` with `PYTHONPATH=.:../../runtime:../../../../tools/research` and `CORTEX_HOME` set:

```
python3 -m depth_research.dated_image fetch --set seen --approval-comment ID --images DIR
python3 -m depth_research.dated_image seen --images DIR --out DIR1
python3 -m depth_research.dated_image fetch --set counted --approval-comment ID --images DIR
python3 -m depth_research.dated_image evaluate --images DIR --out DIR2
```

Nobody looks at counted images or shares before `evaluate`, which runs once. After it, these lakes and dates are no longer fresh, whatever the verdict.

## What a pass would not do

A pass alone does not complete box 6. The test shows how much of a lake goes dry, not where, and never a measured depth. Most pairs are at 3 ft, so it says almost nothing about 10 ft, where three of the five misses were. The frozen field bar still needs measured depths: average error of 0.5 ft or less on 20 pairs from 5 lakes. No verdict here changes Depth's validation status. That is Michael's decision.
