# Depth against dated satellite images: test plan (DEPTH-DATED-IMAGE-1)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

**Status: draft, 2026-12-29. Nothing has been downloaded or scored.** The exact rules are in [the protocol file](../../../brains/depth/research/tools/depth_research/records/DEPTH-DATED-IMAGE-1.protocol.json). If this page and that file differ, the file wins.

## The question for Michael

May the Mac mini download parts of public Landsat images for this test, about 4 GB and never more than 10 GB, from these two Microsoft hosts, at no cost and with no account?

- `planetarycomputer.microsoft.com` (image search and access token)
- `landsateuwest.blob.core.windows.net` (the image files)

No lake-level download is needed. The level histories are already on the mini.

If yes, this is the comment to post on Sector_Ops #51:

```
## Owner approval (Michael, YYYY-MM-DD)

I approve the DEPTH-DATED-IMAGE-1 download to the Mac mini: parts of public Landsat images (landsat-c2-l2: cloud flags, green, short-wave infrared) from planetarycomputer.microsoft.com and landsateuwest.blob.core.windows.net. At most 10 GB in all, at no cost and with no account. It may start only after Microsoft's terms and both robots.txt files are checked and both hosts are registered.
```

The tool checks only that the comment has that heading, this test's name and both hosts. It can't tell a yes from a no. **Before any download, a person must read the comment and confirm that it approves this one.**

## Why

The first satellite test (DEPTH-SAT-SHARE-1) failed: 24 of 29 points were within Depth's own tolerance, 83% against a mark of 90%. It compared Depth with a summary of how often each spot was wet from 1984 to 2021, while most level histories were shorter. So a miss could come from Depth or from the comparison. A dated image on a day with a known lake level removes that mismatch.

## What is tested

When a lake stands about 3 or 6 ft below pool, the share of the pool surface that is dry matches Depth's number within 0.13. Depth must also beat two simple guesses: "nothing is dry" and "the same as a typical other lake".

- **Counted lakes:** 27 lakes and 38 lake-and-depth pairs: 25 at 3 ft, 12 at 6 ft, 1 at 10 ft. None was in the first test. Dates run from 2022-01-01 to 2026-09-30, after the old wetness summary ends.
- **Development lakes:** 6 of the first test's 7 lakes. They run first and are never counted. Buckhorn has too few low-water days.
- **How lakes were chosen:** from ratings, lake outlines and stored levels only. `check-selection` rebuilds the same list.
- **Past comparisons:** in October 2026, Depth research compared the old wetness map with operator area change per foot at 11 lakes (commit `4f84041d`). Three of them, Patoka IN, Brookville IN and Cave Run KY, were on this plan's first list, which wrongly said no such comparison existed. All 11 are now left out. For the 27 lakes that remain, the same map has been compared with their outlines, and 5 have stored wetness summaries. I found no comparison with a rating, a level or an area change.

## Rules fixed now

| Rule | Setting |
|---|---|
| Lake level | Stored daily level on the image date. The days before and after must be within 0.25 ft, and the level within 0.5 ft of the depth step |
| Images | Landsat 8 and 9, best quality tier, whole lake in one scene, scene cloud 60% or less. Least cloudy first, then earliest; up to 6 at pool and 4 per depth step |
| Cloud | At least 95% of the lake outline clear, then 90% of the measured pool surface. Images whose always-wet water doesn't look like water are dropped |
| Water | Green brighter than short-wave infrared (MNDWI above 0). The USGS water flag is a check run |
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
- **Looser: how far the pool may grow past its outline.** The limit is 100 pixels (3 km), checked at 50 and 150. The first test used 330, checked at 100 and 660, because its Mississippi outlines cover under half the pool. Most of these outlines are within about 20% of the rated area, and a wider limit could take in rivers. But a tighter limit can cut off real pool, and the narrower checks are easier to survive. The development lakes are measured at 330 and at 100, 50 and 150.

## Would the test tell right from wrong?

500 made-up runs per case with the real scoring code. The error sizes are my assumptions, not measurements. "Pass" adds both kinds of pass; the rest are INCONCLUSIVE.

| Depth in the simulation | Small errors: pass / fail | Expected errors: pass / fail | Large errors: pass / fail |
|---|---|---|---|
| Right: every rating exact | 100% / 0% | 99.6% / 0% | 24% / 22% |
| Right: ratings typically 25% off per lake | 66% / 22% | 54% / 21% | 11% / 54% |
| Wrong: ratings belong to other lakes | 0% / 99.6% | 0% / 99% | 0% / 99% |
| Wrong: true dry share is 0.4 or 0.5 times the rating | 0% / 100% | 0% / 100% | 0% / 99% or more |
| Wrong: true dry share is twice the rating | 0% / 100% | 0.2% / 94% | 24% / 49% |
| Wrong at 3 lakes in 7 (0.4 times) | 32% / 56% | 12% / 73% | 0.4% / 88% |
| Slightly wrong: 0.75 times everywhere | 42% / 0% | 2% / 14% | 0% / 84% |

- Only 10 of the 38 pairs, at 9 lakes, have a rated dry share above 0.13. The rest can miss only if the lake dries much more than Depth says. C1b and C2 carry the test.
- A badly wrong Depth fails. A Depth that is a quarter off everywhere, or wrong at only some lakes, can pass.
- A right Depth can fail if the satellite errors are large. Trees and plants hide shallow water, and ponds or mud look wet; both make the seen dry share too small.
- PASS_ALL needs small errors. With expected errors even an exact Depth gets PASS_SHARE_ONLY.

## The first test's five misses

The development run looks again at the five missed points (Enid and Grenada at 6 and 10 ft, Sardis at 10 ft). If they disappear at 2 or more of the 3 lakes and stay at none, the old method was mostly to blame. If they stay at 2 or more and disappear at none, it wasn't. Anything else is unclear. This changes neither verdict.

## When the counted run may be stopped

After the development run, the counted run goes ahead as registered unless one of these three faults is found:

1. Fewer than 3 of the 6 development lakes can be measured, at the 330 or the 100 pixel limit. The tool decides this without using a rating, and then refuses the counted run.
2. The development run can't finish without a change to the code or the protocol.
3. The code breaks a rule in the protocol. A failing test on made-up data must show it, and a comment on #51 must name the rule before the counted download starts.

The size or direction of any gap between Depth and the images is never a fault. Neither are the five-misses answer, pool-area differences or a difference between the two limits. A fault means this protocol is withdrawn, the reason is posted, and a new one is registered.

## Sources

| Source | Host | Terms and robots.txt | Download |
|---|---|---|---|
| Landsat Collection 2 Level-2 (`landsat-c2-l2`): cloud flags, green, short-wave infrared | The two Microsoft hosts above | USGS data, US public domain. **Microsoft's terms and robots.txt are not recorded in this repo, and neither host is in `tools/research/sources.json`** | Counted lakes about 2.6 GB (up to 314 images); development lakes about 0.9 GB (up to 100); image search about 0.1 GB. The tool stops at 10 GB |
| Army Corps daily lake levels (CWMS) | None: files already on the mini, fixed by hash | Registered as `usace-cwms` | 0 |
| Ratings and lake outlines | None: already stored, fixed by hash | As in the first test | 0 |

Sizes are estimates from lake outlines and assumed compression. Other Landsat hosts were ruled out: the USGS and NASA download sites need an account, and the Amazon copy charges the reader. If a Microsoft host refuses or redirects, the download stops. No other host is tried.

The tool counts every byte it receives, across restarts and both sets of lakes. A restart reuses saved images. For each image it records the address (without the access token), the retrieval time and the licence.

## Before it can run

1. Michael's yes: the comment above, read and confirmed by a person.
2. A check of Microsoft's terms and both robots.txt files.
3. Both hosts registered. Cortex forbids `blob.core.windows.net` hosts, and says storage that needs credentials never qualifies for its open-data exception. These images need a short-lived access token, which Microsoft gives out without an account. So Cortex must decide first (CG-3.2-7 in the gap log). If it says no, this test can't run as planned.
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
