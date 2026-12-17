# Lake level: public sources for the 194 lakes with no level source (draft, 2026-12-16)

> **Score tables re-run 2026-12-17** after the independent review (`docs/cortex/sessions/2026-12-17-review-lake-no-source-194.md`,
> findings 1–3). The figures below now use the history measured in the batch 3 draft (Chicot 12, Lillinonah 9, Lake Thompson 5,
> West Grand 15 complete years; Dillon 4) and no operator plan at Mansfield Hollow or Marion (Marion keeps a flood pool: its Top of
> Conservation is a flood-pool bottom, as at Beltzville). Re-run files: `SectorResearch/lake-brain/research/no-source-194-rerun-2026-12-17/`
> (pre-registered and hashed before the run; without the corrections the re-run script gives the first run's numbers). Per-lake
> groups: `docs/brains/LAKE_BRAIN_NO_SOURCE_194_GROUPS_2026-12-17.csv`. Today's published 5.0 is unaffected.
> **Findings 4–10 and the LOW items** were answered in the text on 2026-12-17 (session record, part 5). Only the gap renumbering is left, for merge.

**Status: DRAFT research, evidence only.** Nothing here binds a lake, changes the accepted lists, `LakeSourceBindingsGenerated.swift`, a knowledge release, a score, a rubric or the validation status. Labels: `INTERNAL_EXPERIMENTAL`, `NOT_FOR_CUSTOMERS`.

**Authority:** Owner approval (Michael, 2026-12-16 ~22:15Z), Sector_Ops #51 comment 7787510262: all-lakes Lake level research, public no-permission read-only sources only, draft PRs. Michael's request in the session chat (2026-12-16): take the 194 lakes with no level source, look for any public source (satellite altimetry such as SWOT, or local agencies), and report which could be covered and which would lower the Lake score under the current rule.

**The 194:** part 2 of the batch-2 research (`SectorResearch/lake-brain/research/binding-batch2-2026-11-22/batch2_per_lake.csv`, Sector_Ops #51 comment 7074433014): 44 YES, 37 PARTIAL, 113 NO on 2026-11-22. All 194 are still outside the reviewed set today (0 of 294 in `customer_lake_level_eligible.json`).

**Evidence:** `SectorResearch/lake-brain/research/no-source-194-2026-12-16/` (per-lake table `analysis/per_lake.csv`, score runs `analysis/score_effect.json` and `analysis/sensitivity.txt`, the search results with every URL in `searches/`, code in `code/`).

## 1. Answer in short

| Best public source found | Lakes | Could be covered? |
|---|---|---|
| **Gauge grade**: live public-agency lake or pool elevation, machine-readable | **23** | Yes, after the binding review (R1–R9, checks b–d). 10 need a new reader (DEOS ×7, CO DWR, NH DES, OR WRD); Riffe needs an access decision; NH DES terms are unconfirmed |
| **Gauge, needs work**: stage only, relative level, operator HTML page, terms unconfirmed, weekly, or value not yet seen | **26** | Only after the work or an owner decision per lake; 9 need the operator's permission (below) |
| **Satellite only** (SWOT detectable by size; 11 also have a nadir-altimetry series) | **140** | **Not under the current Lake contract** (§3). 46 of these also have a partial local reading (monthly, manual, percent full, outlet river, history only) |
| Nothing found, too small or no outline | **5** | No |

Under the current rule (`lake-brain-score-v1`, `scoring.score_lake`):

- **Published value: unchanged at 5.0 in every realistic case.** Lake is held at the 5.0 validation cap (`NOT_VALIDATED`); the estimated uncapped value is **6.3**.
- **Per lake: 188 of the 189 lakes that could be added would lower the uncapped score.** Only **Marion Reservoir KS** raises it (+0.5 × 1000), through its Corps flood pool. Neither Marion nor Mansfield Hollow CT has an operator plan as documented (no zone bottom was found), and Mansfield Hollow publishes no flood-pool bottom either, so it lowers it (−1.2). The reason is the rule itself: the quality dimensions are fleet averages, and today's 294 lakes average 53.5 of the 65 quality points, which a natural lake without an operator plan or flood pool cannot match.
- **In aggregate, gauge lakes help:** adding the 23 gauge-grade lakes alone lowers the exact uncapped value 6.349 → 6.257 (317 lakes, 48.9 %, just short of the 50 % coverage step). That still rounds to 6.3 only while at most one of today's states is not `OBSERVED` (≥ 99.7 %); from two (99.3 %), or if Riffe has no readable history, it is 6.2. Adding all 49 gauge lakes crosses 50 % and gives **6.5**.
- **Satellite-only lakes pull the uncapped value down to the cap:** adding the 140 satellite-only lakes gives 5.0; adding everything (189) gives 4.987, which still publishes 5.0 down to 93 % of today's states `OBSERVED`; from about 92.5 % (22 of 294 not observed) the published value falls to **4.9** (the scorer rounds each dimension, so the exact value alone does not give the threshold). Once validation is no longer `NOT_VALIDATED`, the same additions would show: 7.1 today vs 5.7 with every lake added.

**Terms remove some of the 26.** The agency-feed census ([#328](https://github.com/Sector-Bowfishing/Sector_Engine/pull/328), `SOURCES.md`) lists the terms of Brookfield, Dominion, NIPSCO and CWLP as forbidding this use. Those four supply 9 of the 26 "needs work" lakes by this report's count (Brookfield 6, of which #328 confirmed only two on the operator's SafeWaters site; Lake Anna; Lake Freeman; Lake Springfield), so they need the operator's permission, not only an owner decision. Without them scenario B would profile 334 lakes (51.5 %), still past the 50 % step; its score was not re-run.

## 2. What was searched

| Search | Lakes | Method |
|---|---|---|
| Local agencies, five regions | 150 (the NO and PARTIAL lakes) | Web search and page reads (GET only, no login, no terms accepted, no forms), for what the November search could have missed: state telemetry portals, lake associations, hydro licensees, utilities, county flood-warning systems, USGS lake-type sites including discrete-only ones |
| Satellite altimetry | all 194 | SWOT LakeSP facts and access, Hydrocron test queries, PLD access, NASA Global Water Monitor (G-REALM) tables, Hydroweb, DAHITI, Copernicus, ICESat-2 |
| The 44 November YES lakes | 44 | Not re-searched; their November evidence re-judged against the current binding rules |

Direct `curl` from the Mac mini was refused by the session's permission settings, so no API was queried by script; every reading came through the web tools and is cited in `searches/`. The web-search quota ran short for four Central lakes (Gull MI, Rice IL, Otter Tail MN, Sherman NE).

### New finds since 2026-11-22

| Lake | Find | Class |
|---|---|---|
| Pymatuning Reservoir PA | USGS 03100500 at the dam, reservoir elevation every 15 min since 2008 (latest seen 1006.63 ft, 2026-12-15 13:45 EST). The new USGS site page wrongly shows it inactive, which is likely why it was missed. New to the binding research only: the repository already had its full pool (`docs/data/full_pool.csv`) | Gauge grade |
| Bantam Lake CT | Lake association LI-COR Cloud dashboard, relative level (0.00 ≈ 893.25 ft by the association's own rough estimate); values did not load | Needs work |
| Wilson Lake / Kaelepulu Pond HI | USGS 16249250 Kaelepulu Canal near mouth, gage height every 5 min since 2026-06; tidal when the sand berm is open | Needs work |
| Lake Freeman IN | NIPSCO hydro page, Oakdale lake level 610.39 ft at 2026-12-16 17:34; current value only (NIPSCO failed the provider rule in batch 1) | Needs work |
| Lake Wawasee IN | Conservancy-district station (eciwaterdata.com) "Water Level (ft MSL)", hourly per the page; value not seen | Needs work |
| Lake Arthur PA | USGS 03106280, continuous lake elevation since 2007, silent since 2026-10-06 | Partial (gauge grade if it reports again) |
| Burt Lake MI | USGS 04129950 Mullett Lake at outlet (the next lake down, same Cheboygan dam). It is already Mullett Lake's bound primary gauge, so R5 (unique) applies | Partial (proxy), not bindable to Burt as it stands |
| Mono Lake CA | LADWP daily report carries a Mono Lake elevation line, but the reading is taken every 1–2 weeks | Partial |
| Lake Clark, Naknek AK | NPS Southwest Alaska Network hourly outlet loggers, downloaded months later | Partial |
| Yellow Creek PA, Cranberry NY, Ruby NV, Lake Bomoseen VT | USGS field visits, yearly-published daily values, or history only | Partial / history |

Corrections to the November notes: Chickahominy Lake's USGS 02042720 is a 1983–1991 water-quality site, not a gauge; the 53 Conowingo USGS sites are sediment and water-quality points.

## 3. Satellite altimetry

**SWOT (L2_HR_LakeSP)** is the only satellite source that reaches lakes of this size.

- Requirement: lake height within 10 cm (1σ) for lakes over 1 km², 25 cm for 0.0625–1 km²; ice-covered water excluded ([SRD Rev B](https://swot.jpl.nasa.gov/system/documents/files/2176_2176_D-61923_SRD_Rev_B_20181113.pdf)). Preliminary lake validation shows larger unfiltered errors (15 cm and 33 cm 1σ columns, [SWOT ST 2025](https://swotst.aviso.altimetry.fr/fileadmin/user_upload/ST2025/Presentations/ST2025HS0_05_PottierFjortoft_LakeProductVal.pdf)).
- Science orbit since 21 July 2023, 21-day repeat, about 2–4 passes per cycle at mid-latitudes and more than 6 at high latitudes ([AVISO](https://www.aviso.altimetry.fr/en/missions/current-missions/swot/orbit/science-orbit.html), [eoPortal](https://www.eoportal.org/satellite-missions/swot)).
- Latency about 3–5 days from overpass (Hydrocron `ingest_time` on the documentation's test lake).
- Access: [Hydrocron](https://podaac.github.io/hydrocron/timeseries) needs no login (`feature=PriorLake&feature_id=<PLD id>`); three anonymous test queries returned HTTP 200. The blocker is the lake ID: the Prior Lake Database has no HydroLAKES or NID key, so each lake needs a point-in-polygon match, and the PLD download needs an account (Hydroweb.next API key or Earthdata). **No SWOT series was read for any US lake.** Creating either account is Michael's call.

By outline area, 165 of the 194 lakes are over 1 km² (Iliamna counted by its known size; its outline is missing) and 21 are 0.0625–1 km²; one is below the SWOT limit (Lake Waiau HI) and seven others have no outline.

**Nadir altimetry** (Jason, Sentinel-3/6) covers only large lakes. The NASA Global Water Monitor tables list series for 12 of the 194 (11 of the 140 satellite-only lakes, plus Salton Sea, which is gauge grade), matched by name only: Aleknagik, Becharof, Kenai, Lake Clark, Naknek, Skilak, Teshekpuk, Tustumena, Yellowstone, Salton Sea (high or medium confidence) and Kvichak/Ugashik, Lake Murray OK (low). Revisit is 10 or 27 days. DAHITI forbids commercial use; Hydroweb and Copernicus need registration; ICESat-2 (91-day repeat) is not operational.

**Why satellite-only lakes cannot be bound today.** `LevelSourceCapability` has no satellite value (`MODELED` is reserved, and this is a measurement, not a model), and `LakeStateKind.observed` is defined as "an operator pool or an on-lake surface-elevation gauge" (`brains/lake/runtime/LakeBrain/LakeBrainContract.swift:42-60`). The Lake capability contract also forbids representing a proxy as observed elevation (LC-06). Adding a satellite class, or counting a satellite reading as observed, changes a published contract's meaning: that is Michael's decision, not a research step. And a satellite record can never count as history under the current baseline rule: a complete year needs 329 days with data (`LakeLevelBaseline.swift:36`), and SWOT gives a few passes per cycle.

## 4. The Lake score under the current rule

`lake-brain-score-v1` (`docs/brains/scoring/SCORING.md`, `jobs/brain_platform/sector_brain_platform/scoring.py:66`): six quality dimensions are shares over the profiled lakes (source authority 15, operator plan 10, history 15, baseline 10, trend 10, flood context 5), validation is fleet-wide (15), coverage is a ladder on profiled ÷ directory (20; 50 % → 7, 75 % → 9). Caps: `NOT_VALIDATED` → 5.0.

**Baseline.** The published score is 5.0, `COMPUTED lake-brain-score-v1` (readiness report on Sector_Ops #51, comment 7759074809, checked 2026-12-16). The uncapped value is not published; rebuilt from the committed bindings of the 294 reviewed lakes it is **6.3** (exact 6.349):

| Dimension | Value | From |
|---|---|---|
| sourceAuthority | 10.0 | 294 of 294 on `DIRECT_*` |
| operatorPlan | 3.7 | 110 with a strict guide curve or zone |
| historyQuality | 8.8 | 260 SUFFICIENT |
| seasonalBaseline | 9.0 | 266 SUFFICIENT or LIMITED |
| trendQuality | 10.0 | **assumed** 100 % `OBSERVED` (not verifiable without a production read) |
| floodDroughtContext | 4.9 | 143 with an operator flood-pool bottom |
| validation | 0 | `NOT_VALIDATED` |
| coverage | 5 | 294 / 648 = 45.4 % |

The tool calls the Engine's own `score_lake` on these facts; it does not re-implement the rule.

**Per lake.** One added lake changes a share by (its value − the fleet share) ÷ (n + 1). Today's fleet averages 53.5 of 65 quality points, so a lake only raises the average if it has a direct source, ≥ 5 complete years, an observed state **and** an operator plan or flood pool.

| Class | Lakes | Effect of adding one (uncapped, × 1000) |
|---|---|---|
| Gauge grade, ≥ 5 years history, Corps flood pool, no operator plan | 1: Marion KS | **raises** +0.5 |
| Gauge grade, ≥ 5 years, no plan or flood pool | 13: Chicot AR, Eagle Nest NM, Georgetown MT, Great East NH, Great Salt Lake UT, Lake Lillinonah CT, Lake Thompson SD, Lake Union WA, Mansfield Hollow CT, Pymatuning PA, Riffe WA, Salton Sea CA, West Grand ME | lowers −1.2 |
| Gauge grade, 4 years (LIMITED) | 1: Dillon CO | lowers −6.3 |
| Gauge grade, no readable history at onboarding | 8: the seven DEOS ponds DE, Wallowa OR (1 year) | lowers −9.7 |
| Needs work (simulated as if bound) | 26 (Whitefish MT −6.3 with 4 years of logger history; the rest −9.7) | lowers |
| Satellite only (not a direct source, no history, not `OBSERVED`) | 140 | lowers −18.1 |
| Nothing | 5 | not profiled, no effect |

History "at onboarding" is what the engine could read on day one, as measured in the batch 3 draft. Riffe's series was not fetched there; it stays at ≥ 5 years (NWD forebay hourly from 2008), and USGS 14234800 (daily from 1973, silent since 2026-08-24) is a second lead.

**Scenarios** (directory 648; `no-source-194-rerun-2026-12-17/score_effect.json`):

| Add | Profiled | Coverage | Uncapped | Published | If validation were PARTIAL |
|---|---|---|---|---|---|
| nothing (today) | 294 | 45.4 % | 6.3 | 5.0 | 7.1 |
| A: 23 gauge grade | 317 | 48.9 % | 6.3 (exact 6.257; 6.2 if Riffe has no history) | 5.0 | 7.0 |
| B: A + 26 needs work | 343 | 52.9 % | 6.5 | 5.0 | 7.2 |
| C: B + 140 satellite only | 483 | 74.5 % | 5.0 (exact 4.987) | 5.0 | 5.7 |
| C, satellite counted as observed (needs a contract change) | 483 | 74.5 % | 5.3 | 5.0 | 6.0 |
| D: 140 satellite only, alone | 434 | 67.0 % | 5.0 (exact 5.023) | 5.0 | 5.8 |

Coverage needs 324 lakes for the 50 % step (30 more) and 486 for 75 % (192 more). C stops at 74.5 %, so the 75 % step (+0.4) is not reached even with every source found here.

**Sensitivity** (`no-source-194-rerun-2026-12-17/sensitivity.txt`, and per state in `sweep_by_state.txt`): the one assumed fact is the share of today's 294 states that are `OBSERVED`. C still publishes 5.0 with up to 21 states not observed (92.9 %, exact 4.9435); from 22 (92.5 %, exact 4.9414) it publishes **4.9** (exact 4.927 at 90 %). D publishes 5.0 down to 90 % (exact 4.956). A and B never move the published value; A's uncapped value is 6.2 from two states not observed (99.3 %).

## 5. Decisions for Michael (nothing here is done)

1. **Binding review for the 23 gauge-grade lakes** (stage B, R1–R9, checks b–d) as a batch-3 draft. Reader work first for DEOS, CO DWR, NH DES and OR WRD (Riffe needs no new reader: the CWMS reader already reads the NWDP office, e.g. Lake Washington); Riffe's NWD series is marked PRIVATE in the catalog though it answers anonymously (access decision). USGS 14234800 is a separate public lead, not yet checked against R1–R9; its last value is 2026-08-24, so it would fail R6 today. NH DES terms are unconfirmed, which the review protocol (§1) treats as a hold.
2. **Satellite source class**: whether Lake may carry a SWOT reading at all, and how (a new `LevelSourceCapability` value and state kind, trend-only like a proxy, or not at all). Without it, the 140 satellite-only lakes stay unbound. If yes, the PLD lookup needs a Hydroweb.next or Earthdata account.
3. **Score rule**: under `lake-brain-score-v1` every lake without an operator plan or flood pool lowers the quality average, so honest wider coverage costs score once validation lifts the cap. This is the existing open gap CG-2.8-4 ("make Lake quality shares fleet-weighted so wider profiling is not penalised"); it needs a new rubric version, which is Michael's call.
4. **Access and terms** for the operator pages. Operator permission needed, because #328 reads the terms as forbidding this use: Brookfield SafeWaters (6 lakes), Dominion, CWLP, NIPSCO. Still an access or terms decision: ARWA, NJWSA, Denver Water, the Hawaii reservoir viewer (terms click-through not accepted), Onota Lake's shared login, Bantam Lake's LI-COR dashboard, Whitefish Lake Institute.
5. **Directory data** that looks wrong (November findings, plus two from section 7): Lake Thompson SD full pool 42 ft above the live reading, Becks Pond DE live above full pool, Great East Lake NH about 16 ft apart (datum), Marion Reservoir KS wrong NID dam (and the research outline is Marion County Lake; section 7. The Vegetation knowledge file `brains/vegetation/runtime/knowledge/fleet.json` carries the same wrong area, 0.564 km²; that needs its own reviewed Vegetation knowledge update), West Grand Lake ME full pool 37 ft below the reading (section 7).

## 6. Not done

No binding, accepted list, generated bindings, knowledge release, score, rubric, validation status, Firebase read or write, production read, account creation, terms acceptance or customer change. The uncapped baseline is an estimate from committed bindings, not a production read. No SWOT series was read for a US lake. The other 160 unreviewed directory lakes (the remaining part-1 exclusions and the lakes added to the directory on 2026-11-25) are outside this request.

## 7. Later the same day: batch 3 draft check of the 23 gauge lakes

`LAKE_BRAIN_BATCH3_BINDING_DRAFT_2026-12-16.md` ran R1–R9 on the 23 gauge lakes with live data. Three corrections to this report:
- **Marion Reservoir KS:** the outline behind its 0.565 km² area is Marion County Lake. The reservoir is about 25 km², so its satellite class is LIKELY, not MARGINAL. No scenario count changes, because Marion is counted as a gauge lake.
- **Mansfield Hollow CT and Marion KS:** corrected 2026-12-17 (review finding 1). Neither has an operator plan as documented; Marion has a flood pool (Top of Conservation), Mansfield Hollow does not. Mansfield Hollow's levels are all published as pool stage (location elevation 195.01 ft), and its seasonal Bottom of Normal (210.01 ft Nov–Apr, 213.51 in May, 211.51 Jun–Oct) is above or equal to the constant Top of Normal (211.51) from May to October, so it is a zone only from November to April. Counted as a plan anyway it would raise the uncapped value +2.2 × 1000 (variant `no-source-194-rerun-2026-12-17/score_effect_variant_mhd_plan.json`). Section 4 uses the registered correction.
- **West Grand Lake ME:** the directory full pool is wrong as well (259 ft against a 296 ft reading); it is now in item 5 of section 5.
