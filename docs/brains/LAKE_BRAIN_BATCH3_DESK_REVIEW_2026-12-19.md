# Lake Brain: what the USGS gauge search really adds, and the batch 3 backlog (desk review, 2026-12-19)

**Status: draft for review. Nothing is bound.** No binding, accepted list, release, score, directory value or customer setting changed.
Written from committed files and Sector_Ops #51 only. **No provider was contacted and no new level was read**, so every level below is dated.

**Authority:** Owner approval 2026-12-16 (Sector_Ops #51 comment 7787510262): draft binding candidates for more lakes, public sources only.

## Short answer

- Census run 3 (comment 7865395734) listed 25 lakes: 17 strong, 8 by hand. It kept no levels, by design.
- **Sixteen of those 25 gauges had already been checked against real levels**, on 11-28 or 12-16. Nine of the 16 are on
  the "strong" list, and all nine failed or were held. So 294 + 17 = 311 will not
  come from these gauges as they stand.
- **There is a better source of lakes.** On 2026-11-22 Michael decided that lakes whose low level is normal seasonal drawdown "go to batch 3"
  (comment 7075462499, item 3). The check that day passed **15** (comment 7075751228, part B). They were never built: none is in the reviewed set today.

| Step | Lakes added | Reviewed lakes if all pass |
|---|---|---|
| Today | | 294 |
| The 11-22 list, without its 6 Reclamation (RISE) lakes | 9 | 303 |
| The five Texas lakes (pack ready since 11-29) | 5 | 308 |
| Pymatuning PA, Lillinonah CT, Great Salt Lake UT (cleared 12-17; Pymatuning needs a fresh reading) | 3 | 311 |
| Four lakes with a known fix (below) | 4 | 315 |
| The 6 Reclamation lakes, once their source question is settled | 6 | 321 |

The census rules put the next coverage step at 324 of 648 lakes. These are upper limits: each lake still has to pass on fresh readings.

## The 25 census lakes

The census report gave lake names, not gauge numbers. The gauges here come from the #327 site table (same USGS service; it covers the census's three parameters and more), so the Mac mini
must confirm them against `combined.summary.json`.

### Ready, or already sent to batch 3 (9)

| Lake | Evidence | What is left |
|---|---|---|
| Belton, Lewisville, Lavon, Ray Hubbard, Somerville TX | R1–R8 pass on 11-28, 24+ years of history. R1 used distance to the lake's centre point: the outline fetch was refused that day, and #327 lists them as point-only | Michael's yes to the [11-29 pack](LAKE_BRAIN_BINDING_PACK_TX5_2026-11-29.md). No explicit answer found on #51; on 11-29 the pack was merged as proposed data only, under Michael's general "I approve and merge everything" (7264347507), with no Lake release |
| Detroit OR, Savage River MD, Tygart WV | On the 11-22 list, on the Corps' own level series. Detroit (−92 ft) and Savage River (−30 ft) failed the plain full-pool rule on their USGS gauges on 11-28, which is the drawdown that list allows for | Build them from the Corps series, not the census gauge. **Detroit may fail:** it is also held for a history/live gap over 15 ft, and the 11-22 check warned of a possible court-ordered deep drawdown. Savage River's Corps datum is LOCAL, so check R8. Savage River and Tygart also have an off-water directory point |
| Pymatuning PA | Cleared 12-17 | The gauge had been silent since 12-15 18:45Z; confirm it reports again |

### A known fix (4)

| Lake | Why it was held | Fix to test |
|---|---|---|
| Upper Klamath OR | Passed the 11-22 re-check on USGS 11505900, parameter 72275, which the Lake Brain cannot read. On 11-28 it was flagged (R8): that series is on a local Reclamation datum with no verified offset | USGS 11507001, parameter 62615: the Lake Brain reads it, its datum is named (NAVD88), daily since 2016-09-30. It is a weighted average of the lake, so check R3 by hand. Check R7 by hand too: the directory full pool (4143.0 ft) is low confidence and names no datum |
| Lake Darling ND | Only the backup gauge failed: NWS DARN8 reads 1.06 ft high | Drop DARN8 and keep the dam series with its CWMS backup. The history series had no values in the last year, so it needs one that continues |
| Blue Marsh PA | Live is on NAVD88, backup and history on NGVD29: a constant −0.74 ft | Record the −0.74 ft offset, as at Beltzville |
| Lake Mattamuskeet NC | Live and history came from different gauges | Use USGS 0208458893, parameter 62615, for both (daily since 2012-09-20). No usable full pool, so Michael would review it by hand |

### Held: needs a fact or a decision (8)

| Lake | Why |
|---|---|
| Bluewater NM, Cedar Bluff KS, Lahontan NV | 25 to 38 ft below full pool on 11-28. On 11-22 they matched their own history but had no published operator target. They are 3 of the 17 "history-only" lakes; holding those was recommended, and no decision is recorded |
| Eagle Nest NM, Georgetown MT | No confirmed full pool (12-17) |
| West Grand ME | The directory full pool (259 ft) looks wrong; the lake reads 296 ft. A directory change needs Michael's yes |
| Grapevine TX | Held by Michael, 11-29 |
| Nolin River KY | Failed on 11-22 on an unexplained 5.7 ft jump in a week, on the Corps series (comment 7074433014). Its USGS elevation series only began 2026-08-18. Gage height since 2009 might serve as history with an offset; not checked |

### Don't bind (4)

| Lake | Why |
|---|---|
| **Washoe NV** | **Possibly the wrong lake.** The only active lake gauge in the #327 table, 10348800, is *Little Washoe Lake*, about 10 km north of our Washoe Lake point. Washoe Lake's own gauge (10348700) ended in 2009. #327 puts 10348800 50 m from our outline, so check whether that outline wrongly takes in the smaller lake |
| Powell UT, Jackson WY, Rye Patch NV | Failed the 11-22 drawdown check: at or near record lows for the date, or below them |

## The 15 lakes from 11-22

| Source | Lakes |
|---|---|
| Corps (a2w, cwms): **9, ready to re-check** | Alamo AZ, Detroit OR, Dworshak ID, Folsom CA, Isabella CA, Lucky Peak ID, Oroville CA, Savage River MD, Tygart WV |
| Reclamation (RISE): **6, wait** | Flaming Gorge UT and WY, Glendo WY, Pathfinder WY, Seminoe WY, Shasta CA |

Why the six wait: two recorded decisions pull apart. On 11-22 Michael allowed Reclamation RISE as an official data service, at most hourly, with the
agency named (comment 7076252747, item 3). On 12-18 he kept today's live readers as they are and said research must follow robots.txt (comment
7829886722), and `data.usbr.gov` disallows the RISE API there. So these six cannot be re-checked for now.

## Request for the Mac mini session (read-only; a draft PR at the end)

This relies on approval 7787510262, which allows draft PRs of binding candidates. #51 has also asked Michael whether a batch 3 PR may be prepared for
Pymatuning, Lillinonah and Great Salt Lake, with no answer found. If he says no to those or to the Texas pack, their rows come out of the draft.

1. Copy the rules unchanged: R1–R9 and checks (b)–(d) as in batch 2, and the 11-22 drawdown rules (`binding-batch2-2026-11-22/drawdown/`).
   Hash them, with the lake and series list, before fetching anything. Compare with the operator target and the history **for the run date**, not late November.
2. Check robots.txt for each host first and skip any path it disallows. For CWMS, take series ids from existing records: its `/catalog/` path
   is disallowed. No robots.txt result is on record for the Access2Water host, which serves 7 of the 9 Corps lakes. Do not contact `data.usbr.gov` or `api.waterdata.usgs.gov`.
3. Re-check on fresh readings: the 9 Corps lakes, the 5 Texas lakes, Pymatuning, Lillinonah, Great Salt Lake and the 4 known-fix lakes (21).
   For Upper Klamath and Mattamuskeet run every rule, because their gauges are new. Directory doubts noted on 11-22: Isabella (2585.5 listed, gross pool
   2605.5) and Alamo (always about 35 ft under its listed full pool). The 11-22 targets for Alamo and Dworshak came only from search
   snippets: find the operator's own page, or hold the lake.
4. Any FAIL or FLAG is held with its reason. No rule changes after a value is seen, and the 324 figure is never a reason to pass a lake.
5. Build the batch 3 table with the batch 2 builder's method, and open a **draft** PR with no `accepted_batch3.json`.

**Not allowed by this request:** accepting a lake, cutting a release, or changing the live Lake job, Pulse, the directory or the customer list.

## Decisions for Michael

1. **Texas pack, Pymatuning, Lillinonah and Great Salt Lake:** may these eight go into the batch 3 draft? *Recommend yes.*
2. **The six Reclamation lakes:** add them under the 11-22 rule, or wait for Reclamation's permission? *Recommend waiting.* A permission request was drafted
   (comment 7830458154); no record says it was sent.
3. **After the Mac mini's draft PR:** accept the lakes that pass. That grows the customer Lake level list, so it needs a Lake release he approves.
