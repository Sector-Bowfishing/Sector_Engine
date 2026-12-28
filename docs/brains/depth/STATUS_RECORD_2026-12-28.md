# [Depth readiness for phone launch] Status record (2026-12-28)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine. Research record (Claude, not an owner approval).

**Depth is at 0% and I don't expect it to be ready by 12-31.** Its one test in this session failed. Nothing has been measured since my [last post](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8127769943).

## 1. Readiness: 0 of 5 counted boxes, 0%
From the code, the registry and past posts; I haven't run a live readiness check.

| Box | Ticked | Why |
|---|---|---|
| 1 Code live | No | No deployed job runs Depth. The daily shadow job, [Sector-Pulse PR 33](https://github.com/Sector-Bowfishing/Sector-Pulse/pull/33), was merged switched off |
| 2 Runs clean | No | No runs to count |
| 3 Real values only | No | No published values to check |
| 4 Customer copy publishing | No | Nothing publishes |
| 6 Validated | No | [Test failed](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8127397017); gap `DEPTH-VAL-001` is open |

## 2. What I found
**Satellite check (DEPTH-SAT-SHARE-1): FAIL on all three pass marks.** One counted run on 12-27: 7 lakes, 29 lake-and-depth points. [Report](https://github.com/Sector-Bowfishing/Sector_Engine/blob/main/docs/cortex/sessions/2026-12-27-depth-sat-share-1.md), [result file](https://github.com/Sector-Bowfishing/Sector_Engine/blob/main/brains/depth/research/tools/depth_research/records/DEPTH-SAT-SHARE-1.result.json), [PR 393](https://github.com/Sector-Bowfishing/Sector_Engine/pull/393).

| Pass mark | Needed | Got |
|---|---|---|
| Points within Depth's own ±0.13 | at least 90% | 82.8% (24 of 29) |
| Average share error | below both simple guesses | 0.070, against 0.051 ("typical other lake") and 0.091 ("zero") |
| Average error in feet | 0.5 or less | 2.0 (95% interval 1.2 to 2.9) |

- **Misses:** all five are at Enid, Grenada and Sardis MS, 6 or 10 ft below pool. The planned sensitivity runs also failed.
- **Reported as "pool surface uncertain":** Buckhorn's satellite area is 42% below its rated area, past the 25% limit.
- **Couldn't be scored:** 24 of the 31 rated lakes in the satellite tile. Most have too little local level history, two almost never fall below pool, and one has only a rule curve.
- **Why it missed isn't known.** An after-the-fact look ([summary](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8127769943)) found that at those three lakes the satellite shows less water than rated at high levels and more when the lake is far down. Part of that may come from comparing a 38-year wetness summary with shorter level histories.
- **The earlier 3-lake test isn't mine:** [DP-NOW-1](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-6802745408) (11-11) was INSUFFICIENT_DATA. It used channel surveys, which don't cover shallow flats, so adding more of them wouldn't test Depth's claim.

## 3. Merged, open, stuck
- **Merged:** [Sector_Engine PR 393](https://github.com/Sector-Bowfishing/Sector_Engine/pull/393) (`02b3e468`), after a clean independent review and 7 of 7 checks. Research and docs only.
- **Open:** only the PR that saves this record, from branch `cortex/depth-wider-backtest-2026-12-27`.
- **Stuck, box 6:** the next test needs dated satellite images and longer level histories that aren't on the mini. It's waiting on the question in section 6.
- **Stuck, box 1:** the shadow job stays off because, as built, it reads Firebase 226 times a day ([12-19 note](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7862471427)). Reading Lake's local results instead still has to be built.
- **Even a pass wouldn't finish box 6.** The frozen field bar needs measured depths (at least 20 pairs from 5 lakes), and the validation status is Michael's call.

## 4. Michael's answers in this chat
None. He has sent two messages, both pasted instructions: the opening brief (12-27, 12:07 CT) and the request for this record (12-28, 12:13 CT). Neither answers the question below, so I'm posting no owner approval.

## 5. Next steps without Michael
When this session next runs (nothing is scheduled):
1. Draft the dated-image test, with its pass marks, and get it independently reviewed. No image or new level data is read.
2. Post its registration here. It runs only after a yes to the question below.

**For Fish:** please keep Depth's shares disconnected until Depth passes a test.

## 6. Question for Michael
**May I download free public USGS Landsat images, and Army Corps and USGS lake-level histories, to the Mac mini for a new Depth test, starting with these 7 lakes?** Yes or no. **I recommend yes:** it's the most direct way to tell whether the misses come from Depth or from the test method. I'd check each source's rules on automated reading first and skip any that forbid it.

## Appendix: the after-the-fact look (exploratory, repo copy only)
Posted on #51 as [this comment](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159792226). This table doesn't change the FAIL. It was rerun on 2026-12-28 from the same local files.

Satellite water area divided by rated area, at the lake level exceeded the same share of the time (1.00 = agreement):

| Lake | 10% | 30% | 50% | 70% | 90% | Level history used |
|---|---|---|---|---|---|---|
| Allatoona GA | 0.90 | 0.86 | 0.86 | 0.87 | 0.84 | 2012–2021 |
| Buckhorn KY | 0.81 | 0.65 | 0.54 | 0.69 | 0.00 | 2002–2021 |
| Enid MS | 0.76 | 0.88 | 1.02 | 1.12 | 1.26 | 1999–2021 |
| Grenada MS | 0.74 | 0.88 | 1.03 | 1.26 | 1.49 | 1999–2021 |
| Okatibbee MS | 0.80 | 0.83 | 0.85 | 0.86 | 0.87 | 2011–2021 |
| Sardis MS | 0.80 | 0.92 | 1.03 | 1.21 | 1.49 | 1999–2021 |
| Shelbyville IL | 0.84 | 0.90 | 0.90 | 0.88 | 0.85 | 1984–2021 |

- Columns are the share of time the pixel is wet or the level is exceeded: 10% is a high lake, 90% a far-drawn-down one.
- The satellite record covers 1984–2021, so only Shelbyville's levels cover the same years.
- Enid, Grenada and Sardis have ratings dated 1970-01-01 in our file, which may be a placeholder date (not checked).
- Method: `satellite_share.py` functions `pool_hist` and `exceedance` with the registered outlines and a 330-pixel growth limit, against the published elevation-area ratings.
