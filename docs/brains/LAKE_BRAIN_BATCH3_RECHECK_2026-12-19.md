# Lake Brain: batch 3 re-check of 21 lakes (2026-12-19, draft)

**Status: draft. Nothing is accepted, bound or released.** The live Lake job, Pulse, the directory, scores and the customer list did not change.
It answers "Request for the Mac mini session" in `LAKE_BRAIN_BATCH3_DESK_REVIEW_2026-12-19.md`, under Owner approval 7787510262 (draft PRs of binding candidates).

## Update 2026-12-21: Michael's answers
Michael answered decisions 1 and 2 on 2026-12-21 (Sector_Ops #51 comment 7904478184). No lake is accepted; that still needs a Lake release he approves.
- **The five Texas lakes, Lillinonah, Great Salt Lake and Pymatuning may be in batch 3.** No lake waits on that question now. Pymatuning is still held (see below).
- **The 15 ft flag is accepted for Folsom and Oroville, and both now have a draft record.** The table has **14 records**; accepting all of them would make 308 reviewed lakes. In the check file the rule still says `FLAG`, and a new
  `ownerAccepted` column names the flag he accepted. Folsom reads the public `Rev-USBR-Combined` series, live and history. Its October readings came from the series labelled confidential, so the record leaves them out; only
  R1-R5, which are about the gauge's location, are kept from that row.
- **Pymatuning was read again on 2026-12-21 at 09:11Z and is still held.** Its gauge has sent nothing since 12-15 18:45Z (134 h; the limit is 72 h). Every other rule that was run again passes.

**An engineering choice made the same day, not one of his answers:** Isabella, Lucky Peak, Tygart and Lake Darling now read the CWMS series the check read, not Access2Water.
- The cost: Isabella and Lucky Peak have no backup, and Lake Darling's two sources are both CWMS, so one CWMS outage takes out both. Only Tygart has a backup outside CWMS (USGS 03055500).
- Lucky Peak's daily reading now counts as stale after 96 h, not 74 h: the usual allowance for a daily CWMS series.
- The plans for Tygart, Folsom and Oroville still take one Corps limit (Top of Conservation) from Access2Water.
- Folsom and Oroville also have one live source each and no backup, like Isabella and Lucky Peak.

`build_batch3_table.py --check` passed on the Mac mini on 2026-12-21, before and after the two lakes were added, with every research input matching its recorded hash. Five of those inputs are read from the branch `docs/lake-brain-research`: point `LAKE_BRAIN_RESEARCH` at that branch's `docs/research/lake-brain/data` and `SECTOR_RESEARCH_ROOT` at the research home.

The rest of this page is the 2026-12-19 report, kept as written except where it says "answered" or "done". Its counts (12 pass, 9 held) are from before Michael's answers; it is now 14 and 7.

## Result: 12 pass, 9 held

If Michael accepts all 12, the reviewed set goes from 294 to **306**. Without the seven that wait for his answer (answered 2026-12-21: yes) it goes to **299**. The 324 step is not reached.

| Passed | Newest level, ft (12-19) | Why | Waited on Michael's "may it be in batch 3?" (answered yes 2026-12-21) |
|---|---|---|---|
| Upper Klamath OR | 4140.99 | All rules, on USGS 11507001 (62615, NAVD88). In full-pool range whether the directory's 4143.0 is read as NAVD88 (−2.2) or as the Reclamation datum (−4.2) | no |
| Lake Darling ND | 1595.99 | All rules, with the NWS DARN8 backup dropped and the dam series as history | no |
| Isabella CA | 2555.06 | Drawdown: 5.3 ft under the Corps' December limit (2560.4); 19 of 35 years were lower | no |
| Lucky Peak ID | 2950.37 | Drawdown: 5.4 ft over the Corps' winter pool (about 2,945); 29 of 71 years were lower | no |
| Tygart WV | 1042.10 | Drawdown: 2.7 ft over the Corps' winter level (1039.45); 1 of 8 years was lower, and it is only 0.2 ft above the lowest for this date. **The thinnest pass**; see "Looser than November" | no |
| Belton, Lewisville, Lavon, Ray Hubbard, Somerville TX | 591.90, 517.55, 487.19, 430.93, 235.82 | All rules | **yes** |
| Lillinonah CT | 196.70 | All rules; the datum is cleared on precedent, not named | **yes** |
| Great Salt Lake UT | 4190.70 | All rules, south arm | **yes** |

| Held | Why | What would clear it |
|---|---|---|
| Folsom CA, Oroville CA | The drawdown rules pass. The 15 ft rule as first written fails (+30 and +116 ft), and history is a different series from live. On matching days they agree within 0.5 ft | **Michael's call:** on 11-23 he kept four lakes with this flag, but their history and live were the same series |
| Pymatuning PA | The gauge has sent nothing since 12-15 18:45Z (90 h; the limit is 72 h) | A new reading |
| Blue Marsh PA | The −0.74 ft fix works exactly (1,672 readings). But the NWS backup PLVP1 is on the old datum too, and reads +0.74 ft | The same −0.74 ft on PLVP1, or drop it, then a re-check |
| Savage River MD | 5.4 ft over the Corps' December limit (5 ft allowed), and the Corps datum is LOCAL: the NAVD88 companion series is gone | A lower level and a named datum. NWS and USGS agree with it within 0.04 ft |
| Alamo AZ | 9.1 ft over the Corps' 1,125 ft target and above every December since 2018 | A return to target |
| Detroit OR | The deep drawdown ended 12-16; the lake is at 1427.81 and refilling to 1,450. Below its level for this date in all 42 years | Re-check once it has refilled |
| Dworshak ID | No Corps level found for this December: its rule-curve field is blank, and the 1,558 ft flood limit found is from water year 2022. The lake is inside its own history, 46 ft under that 1,558 ft | A current Corps figure |
| Mattamuskeet NC | No usable full pool, so it always needs a review by hand | Michael's review; every other rule passes |

## How it was checked
- Rules, lakes and series were hashed at 2026-12-19 12:14:33Z, before any request. Rules R1–R9 and b–d are batch 2's; the drawdown rule is 11-22's with its "few feet" fixed at 7.5 ft (5 ft above a limit).
- Operators' levels were read, and their reading fixed, before any lake level was opened. Where two published levels disagreed (Detroit) or none covered this date (Dworshak), the stricter reading was used.
- **Looser than November, set before any level was read:** November's text says the lake must sit *below* a published limit; this check allows 5 ft over it. Tygart passes only
  because of that (it also passed in November, at +4.1 ft). Savage River fails even so.
- A separate review agent recomputed every lake with its own code and confirmed all 12 passes and all 9 holds. It found a scorer bug (it read the first USGS daily series, not the daily mean) and
  unclear wording; these were fixed and the lakes re-scored, with no outcome changed. The live Lake reader already picks the daily mean.
- Weak spots in the passes: Lake Darling's backup is the same reading as its main series, so it proves nothing extra. Lavon's gauge is 1.48 km from the directory point (limit 1.5), and no Texas lake has an outline.
- 80 of 81 data requests worked; the Savage River companion series returned 404. R1–R5 for 19 lakes are earlier recorded results; only Upper Klamath and Mattamuskeet were run again, because their gauges are new.

## Three access notes
- **Four Corps lakes would go live through a service this check did not read (done 2026-12-21: they read CWMS).** As first written, the draft records for Isabella, Lucky Peak, Tygart and Lake Darling use `a2w` (Access2Water, `water.usace.army.mil`) first, as the
  batch 2 builder does. The same series ids were read here from the Corps' CWMS service instead. Access2Water was not contacted and its robots.txt is still unchecked. Isabella and Lucky Peak have no backup. Before
  acceptance, either check Access2Water or make the tested `cwms` series the first source.
- **Corps robots.txt.** It allows `/cwms-data/` and disallows `/cwms-data/timeseries/` (with a final slash). The check used the documented query form `/cwms-data/timeseries?name=…`, which that line does not match. The live job uses the same form. The Corps could have meant both.
- **Folsom.** The series the October table picked is labelled `CDEC-confidential-raw` by the Corps. It was not read. The public `Rev-USBR-Combined` series was used, and any Folsom binding should use that one.

## Files
- `jobs/lake-brain/data/batch3/checks_2026-12-19.csv`: every rule and its evidence, 21 rows.
- `jobs/lake-brain/data/proposed/bindings.batch3.draft.v1.json`: 14 draft records (12 on 2026-12-19) (`build_batch3_table.py`). No generator, release or runtime reads it, and there is no `accepted_batch3.json`.

## Decisions for Michael
1. May the five Texas lakes, Lillinonah and Great Salt Lake be in batch 3? *Recommend yes.* **Answered 2026-12-21: yes, and Pymatuning too.**
2. Folsom and Oroville: accept the 15 ft flag, since history and live agree within 0.5 ft on the same days? *Recommend yes; it is the same seasonal effect as in November.* **Answered 2026-12-21: yes.**
3. **Still open.** After that: accept the passing lakes. This adds them to the customer Lake level list, so it needs a Lake release he approves.
