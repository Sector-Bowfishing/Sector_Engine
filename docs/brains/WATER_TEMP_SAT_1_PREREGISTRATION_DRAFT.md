# WT-SAT-1 pre-registration (DRAFT, for Michael's sign-off)

**Status: ENDED, 2026-12-22, before its first scored night (2026-12-24). No PASS or FAIL.** Michael ended the test in chat on
2026-12-21 21:35 CT (Owner approval, Sector_Ops #51 comment 7935918239). The one fit (`FITTED`, below) showed that satellite
readings at least 10 days old add nothing to the model, so pass rule 1 could not be met. Nothing is scored, no read-out happens,
and the dates below no longer apply. The recordings, the satellite archive and the fit are kept; the two Pulse jobs that served
only this test (`wt-sat-1-recorder`, `wt-sat-1-viirs-backfill`) were switched off on the Mac mini at 03:36Z. A faster feed
(1-2 h) is untested and needs a new pre-registration. Open for Michael: how the Water Temp score treats a test ended early, and
whether its 15 lakes can be used in other checks. Until he decides, `satelliteCoverage` stays UNKNOWN and those lakes stay out
of scoring runs.

Before it ended: step 1 of 2 committed (lake list, 2026-12-15); step 2 (offset and `tau`) fitted once and final, 2026-12-22. It was to freeze in two steps
(see Dates): the lake list first, then the offset and `tau`. It is frozen only when both are committed here before any scoring
and Michael signs off on Sector_Ops #51.

## Question

Does adding night-time satellite surface temperature (VIIRS, `jobs/lake-skin-temp`) make the Water Temp Brain's nightly value
closer to the real water temperature than the model alone, on lakes it has never been tuned on, forward in time?

Why a new test: WT-NOW-4 (Sector_Ops #51, 2026-11-14) failed when a fixed per-lake offset learned from sparse ~11 am Landsat
daytime readings was applied to other years (coverage 0.737, winter/spring bias about +2 °C). This test uses night readings
(no solar warm layer), one fleet-wide skin-to-water offset, and a recent-observation nudge instead of a fixed per-lake offset.

## Lakes (frozen before scoring)

- **Eligible (rule ABCD):** every continuous surface water-temperature sensor, either a USGS parameter 00010 instantaneous
  series at a site of type LK (lake/reservoir) or a USACE CWMS `Temp-Water` instantaneous series, that reported on at least
  50% of nights (local 00:00-04:00; at least 76 of 151) in the **past** window 2025-12-01 to 2026-04-30 and belongs to exactly
  one directory lake with at least 1 pure-water 1 km cell. A sensor belongs to a lake if it is inside exactly one lake outline
  (the one `jobs/lake-skin-temp` reads), or else within 1 km of exactly one directory lake's outline; either way it must also be
  inside, or within 1 km of, that lake's Lake Registry outline. Eligibility uses only that past window, never the scored months.
- **Where the rule comes from.** As first drafted the rule was USGS sensors only, inside the outline, at least 3 pure-water
  cells and at least 60% of nights. On 2026-12-11 that gave 6 eligible lakes (4 scored), fewer than the 10 that pass rule 1
  needs. Michael chose all four relaxations together (chat, 2026-12-14, recorded on Sector_Ops #51 comment 7712213680); the
  minimum of 10 is the Owner approval of 2026-12-14 (#51 comment 7711238344, item 3).
- **Implementation (part of the rule):** `tools/research/wt_sat_1_eligibility.py run --out <dir>` then
  `tools/research/wt_sat_1_alternatives.py --out <dir>` (rule ABCD; the written choices C1-C15 of the first and the scenario
  choices of the second apply). They read metadata, and sensor values in the past window only to check each one for null (when a
  sensor reported); no temperature is kept, converted or used, and no satellite value is read. The list is
  `<dir>/lakes.canonical.tsv`, and its SHA-256 is the list hash. A freeze run starts from an empty `<dir>`;
  `wt-sat-1-lakes.json` records the hashes of every input and `MANIFEST.sha256` pins the folder.
- **Rule details that are part of it.** The 0.02° box used to shortlist lakes before the 1 km test is at least 1 km wide in
  latitude everywhere and in longitude south of 63.3°N, so it is exact for every directory lake except Alaska lakes north of
  that; no lake on the list is north of 46°N. CWMS series whose names say bottom, tailwater, outflow, outlet, release,
  below, spillway, hypolimnion or penstock are not surface sensors (`CWMS_NON_SURFACE` in `wt_sat_1_alternatives.py`), and
  every CWMS-sourced lake gets a manual look at its sensor's location before sign-off.
- **Excluded:** the 4 lakes protected by earlier tests (as listed in the WT-NOW records).
- **One split rule (training vs scored):** sort the eligible lakes by SHA-256 of their lake id; every third lake (positions
  0, 3, 6, ...) is **training**, all others are **scored**. Training lakes fit the offset and `tau` and are never scored.
- The eligible list, the split and its SHA-256 are committed here first, right after this rule is merged, and in any case
  **before scoring starts** (in a commit dated before the scoring start below): see **Frozen values** below. No
  scoring, and no look at any scored-window satellite or sensor value, before that commit.
- A scored lake whose sensor reports on fewer than 60% of scored nights is dropped from the result and listed as such. The list
  has exactly 10 scored lakes, so if any is dropped, pass rule 1 is reported as missed (Michael accepted this risk, chat
  2026-12-14, recorded on #51 comment 7714624468).

## Frozen values

**Step 1, the lake list (committed 2026-12-15; Michael's sign-off pending).** Run from Sector_Engine main `8dcf91f9` (#292
merged): `wt_sat_1_eligibility.py run`, then `wt_sat_1_alternatives.py`, into a fresh folder; recorded on Sector_Ops #51
comment 7722552548.
- `sha256: 00095502d6a908bc91c472b2738ad863d1c931c10bb70400beda7af26cbf4d10` (of `lakes.canonical.tsv`)
- Folder manifest (`MANIFEST.sha256`) sha256: `0df22c9b756671a6830f1442a34aee37fcbab392d77d21617d6f70ad9b3f02a4`
- Folder: `/Volumes/DevSSD/Research/SectorResearch/water-temperature/wt-sat-1/freeze-2026-12-15-list/` (Mac mini)
- `lakes:` 15 eligible, 5 training and 10 scored; the rows below are `lakes.canonical.tsv` line for line.

| Position | Lake | Split | Sensor series |
|---|---|---|---|
| 0 | Lake Mattamuskeet\|NC | training | `USGS-0208458893` |
| 1 | Caesar Creek Lake\|OH | scored | `cwms:LRL:Wellman.Temp-Water.Inst.15Minutes.0.USGS-raw`, `cwms:LRL:Wellman.Temp-Water.Inst.15Minutes.0.USGS-rev` |
| 2 | Cheney Reservoir\|KS | scored | `USGS-07144790` |
| 3 | Barren River Lake\|KY | training | `cwms:LRL:Finney.Temp-Water.Inst.15Minutes.0.LRGS-raw`, `cwms:LRL:Finney.Temp-Water.Inst.15Minutes.0.LRGS-rev`, `cwms:LRL:Finney.Temp-Water.Inst.15Minutes.0.USGS-raw`, `cwms:LRL:Finney.Temp-Water.Inst.15Minutes.0.USGS-rev` |
| 4 | Falls Lake\|NC | scored | `USGS-02087182` |
| 5 | Walker Lake\|NV | scored | `USGS-384506118433001` |
| 6 | Lake Russell (R.B. Russell)\|GA | training | `USGS-02188100` |
| 7 | Monroe Lake\|IN | scored | `cwms:LRL:Harrodsburg.Temp-Water.Inst.15Minutes.0.USGS-raw`, `cwms:LRL:Harrodsburg.Temp-Water.Inst.15Minutes.0.USGS-rev` |
| 8 | Lake Champlain\|VT | scored | `USGS-04294413` |
| 9 | West Grand Lake\|ME | training | `USGS-01018900` |
| 10 | Storm Lake\|IA | scored | `USGS-05482140` |
| 11 | Assawompset Pond\|MA | scored | `USGS-415026070563603` |
| 12 | Lake Barkley\|KY | training | `cwms:LRN:DOVT1-CumberlandR-DoverTN.Temp-Water.Inst.30Minutes.0.dcp-rev` |
| 13 | Calcasieu Lake\|LA | scored | `USGS-08017095` |
| 14 | Old Hickory Lake\|TN | scored | `cwms:LRN:HNTT1-CumberlandR-HuntersPointTN.Temp-Water.Inst.30Minutes.0.dcp-rev` |

**Step 2, the offset and `tau` (fitted 2026-12-22 00:36Z; the one fit, final; terminal status `FITTED`).** Run with
`wt_sat_1_fit.py` from Sector_Engine main `8dc8f5b4`. The sha256 of `FIT_STARTED.json` was posted on Sector_Ops #51 (comment
7931865097) before any result was read. All minimums were met.
- `offset: -0.62` (°C, satellite minus sensor)
- `tau: 0.5` (days; the lower end of the grid, frozen as found, as the rules say)
- **What this `tau` means.** A reading is at least 10 days old when it may be used, so its weight is at most 2^(-10/0.5) = 2^-20,
  about one millionth. S is therefore M to within about 0.0001 °C, except where the 0 °C floor lifts a negative M. On the training
  nights the best MAE of S (1.838937 °C) equals the MAE of M alone (1.838937 °C), and every larger `tau` was worse (2.40 °C at
  11.5 days, 3.17 °C at 60). Pass rule 1 (S better than M by at least 0.3 °C) can't be met with these values. No rule, bar or
  date changes because of this.
- **The 0 °C floor on S was added after the training inputs were read** (the one approved exception, #51 comment 7829886722).
- `backfillComplete: false`, as expected (see Training): all 2,922 nights are archived, no tile failed. Nights with every tile, per
  product: VJ121A1N 2,907, VNP21A1N 2,873, VJ221A1N 1,050.

| Training lake | Sensor nights | Satellite nights | Pass pairs | Scored-like pairs |
|---|---|---|---|---|
| Barren River Lake\|KY | 2,700 | 1,143 | 1,068 | 2,690 |
| Lake Barkley\|KY | 2,911 | 1,588 | 1,579 | 2,901 |
| Lake Mattamuskeet\|NC | 2,868 | 1,317 | 1,301 | 2,865 |
| Lake Russell (R.B. Russell)\|GA | 2,868 | 1,342 | 1,314 | 2,857 |
| West Grand Lake\|ME | 2,922 | 1,112 | 1,112 | 2,912 |
| All | | | 6,374 | 14,225 |

- MAE of S (°C) at each grid `tau`, from `fit.json`: 0.5 to 60.0 days in steps of 0.5, ten per row, read left to right.

```text
1.838937 1.839079 1.840640 1.845525 1.854795 1.869565 1.889697 1.915112 1.944811 1.977340
2.011752 2.046836 2.082104 2.117313 2.152156 2.186220 2.219705 2.252334 2.283819 2.314164
2.343357 2.371550 2.398704 2.424714 2.449754 2.473810 2.496879 2.519092 2.540455 2.561010
2.580766 2.599749 2.617984 2.635524 2.652428 2.668714 2.684374 2.699467 2.714015 2.728061
2.741629 2.754734 2.767373 2.779583 2.791396 2.802821 2.813860 2.824540 2.834879 2.844892
2.854615 2.864054 2.873216 2.882110 2.890745 2.899131 2.907279 2.915188 2.922869 2.930338
2.937604 2.944681 2.951568 2.958270 2.964802 2.971171 2.977385 2.983442 2.989350 2.995116
3.000747 3.006242 3.011606 3.016851 3.021981 3.027001 3.031909 3.036707 3.041396 3.045985
3.050476 3.054872 3.059180 3.063400 3.067530 3.071576 3.075541 3.079427 3.083233 3.086961
3.090617 3.094203 3.097719 3.101169 3.104552 3.107871 3.111129 3.114327 3.117467 3.120549
3.123576 3.126550 3.129470 3.132339 3.135159 3.137934 3.140663 3.143346 3.145985 3.148577
3.151127 3.153637 3.156106 3.158537 3.160931 3.163287 3.165606 3.167889 3.170137 3.172350
```

- Fit input and output hashes (sha256; the folders as sha256-tree-v1):

| What | sha256 |
|---|---|
| `fit.json` (every value, and the MAE at each grid `tau`) | `9df247880e93c6eab4583679157643a9b2c6a0b5de9f4ff26d17905de6523c71` |
| `FIT_STARTED.json` | `ef87a4c4b40251f93d4877256d745ca7b93f62d7ef8e9522737a9117b2d6c45a` |
| `FIT_FINAL.json` | `1943d20ec14a645f304b439deff1152496edf5b0ece7ae5ca1526f57883cc8b3` |
| Satellite archive snapshot | `e3ebd60b34791d903ac0618c594398f73f1e0bffac7ee8a5a4ed88c7b2d4e810` |
| Sensor truth folder (`inputs-2026-12-16/truth-r3`) | `332749622d47e00b46e585004dacb482d60589d5aac8a1cc36c3bc30331d772c` |
| Forcing folder (`inputs-2026-12-16/forcing`) | `dccdccd62a88798bbd24bfdef6d6964fe3d29e93fd174111bf4a0b1b2bc0bf1f` |
| Fit code (`wt_sat_1_fit.py`) | `64c422468f865e9f2e602765da051eb270e2c4888db01bbb9d0eb03089851c13` |
| M0 code | `a158ba0e52607f61a9ed83373e254b45c381b69d07b047d17888488ec445d7db` |
| This draft, as the fit read it | `569683de8d73eed6737242b7d702cdc939f882990aeeaf435c272254eaf8a837` |

## Arms (fixed now)

- **M:** the current Water Temp model only. In scoring (from 2026-12-24) M is the **Water Temp Brain's own value**: the
  `modelCurrentF` of the scored lake's `lakes/{lakeKey}/states/waterTemp` state produced by a **WaterTempBrainJob dry run**,
  converted to °C (Michael, chat 2026-12-15, #51 research record 7724213844, "Brain job, dry run"; the field `modelCurrentF` was
  confirmed by Michael, #51 comment 7722552548; first decided as the published Brain value, #51 comment 7719534068). The
  published RTDB state is not used: Pulse's `water-temp-central` runs the Brain for the five pilot lakes only, so the scored
  lakes' published states are not refreshed (all dated 2026-10-13 when checked on 2026-12-15). `modelCurrentF` is the model's
  own value. The served `currentTempF` is not used, because on nights when a lake's sensor (or a nearby gauge the Brain's
  resolver uses) is fresh it is that measurement, and S and M must not use the sensor (see Truth). The **recorder**
  (`jobs/wt-sat-1-recorder`, a local Pulse job, Sector_Engine #303 / Sector-Pulse #28) runs
  `brains/water-temperature/runtime/artifact_entry.py` with the WaterTempBrainJob release build Pulse already uses, in dry-run
  artifact mode for the 10 scored lakes, every hour from before 2026-12-24. It publishes nothing, hands nothing off and reads or
  writes no database (no `--read-rtdb`: each lake's state is computed from that run's fresh inputs). It appends each lake's
  `modelCurrentF`, `lakeLocalDate` and state, with the artifact's sha256, the job binary's sha256 and the Engine commit, to
  daily files sealed write-once (sha256 per day and a hash chain). The dry-run artifact carries `lakeLocalDate` in every lake
  state (checked against the Brain's artifact builder). M on night D = `modelCurrentF` of the last recorded run taken between
  00:00 and 04:00 local on D whose `lakeLocalDate` is D. That date filter is a proxy for "the model value for night D": for a
  measured state `lakeLocalDate` is the sensor reading's date, which differs from D only for reads shortly after midnight. With
  no such read, that lake-night has no M: it is not scored for either arm, is listed, and does not count toward the 60% sensor
  rule (choice, for Michael's sign-off at freeze). (The recorder is built, not yet enabled; see Owner decisions.)
- **S:** M nudged toward the newest clear VIIRS night reading **published by night D**: value = M + w(age) x (satellite -
  offset - M), halving every `tau` days (tau fitted on training data, then frozen), i.e. w = 2^(-age/tau) with age = D minus
  the reading's night, in whole nights. Only a reading already available by night D may be used, as a live app would (no
  hindsight; Michael, chat 2026-12-15, #51 comment 7719534068). With no published reading, S = M.
  - **0 °C floor.** S is never below 0 °C: S = max(0, M + w(age) x (satellite - offset - M)), in the fit and in scoring. Over ice
    the satellite sees the ice surface, which can be far below freezing while the water under it stays near 0 °C. M0 already has
    the same floor (`m0_for_date`, 32 °F). The floor acts on S only: the reading, the offset and the pairs are unchanged, and no
    reading is dropped. (Added 2026-12-17 from reading the rules and code only, not from any lake value; reasons: #51 comment
    7816408475. It is an exception to the no-change rule under Training: see there. Approved by Michael, 2026-12-18, #51 comment
    7829886722.)
  - **Published by D (operational rule).** Neither `skin_temp.py`'s archive nor its search keeps a time at which NASA made a
    granule available, and the 2018-2025 granules have been reprocessed since, so their real first-availability times are
    unknown. A reading of night P therefore counts as published from night P + 10, the top of the 6-10 day latency in
    `jobs/lake-skin-temp/README.md` (VJ121A1N for 2026-11-10 produced 2026-11-16). The same rule applies in the fit and in
    scoring, so `tau` is fitted under the latency it is scored with. The fixed 10 days is a proxy (choice, for Michael's
    sign-off at freeze).
  - **Satellite reading.** From `jobs/lake-skin-temp` run with **`--min-pixels 1`** for this test (Michael, #51 comment
    7714624468; matching rule ABCD's 1-cell minimum); every other option at its default (choice, for Michael's sign-off at
    freeze). A product reading with status `OK`, in °C (`skinTempK` - 273.15). Readings flagged `possibleIce` are used like any
    other (choice, for Michael's sign-off at freeze). If more than one product is `OK` for the same night, the reading is the
    one with the latest view time (the newest), and equal view times are averaged (choice, for Michael's sign-off at freeze).
  - **Night of a reading.** `skin_temp.py` files a reading under archive date D = the day in the granule's name
    (`.AYYYYDDD.`, `granule_day`), which is also the UTC day it searches CMR for (`cmr_granules`); its `viewTimeLocalSolarH` is
    the tile's `View_Time` (local solar hours, scaled by 0.1 in `read_granule`), as a median over the lake's good cells. The
    code does not show how NASA's day D relates to local time, so the rule takes D as the local solar date of the pass: the
    reading's civil time = D + `viewTimeLocalSolarH` hours of local solar time, minus the lake's `LakeDirectory` longitude / 15
    hours to UTC, then the lake's time zone (with DST, via zoneinfo); its night is that civil date. This conversion formula is a
    choice, for Michael's sign-off at freeze. For the training lakes the
    civil-minus-solar difference is -0.48 to +1.51 h (West Grand -0.48 h EST / +0.52 h EDT; Mattamuskeet +0.08 / +1.08;
    Russell +0.51 / +1.51; Barren River -0.26 CST / +0.74 CDT; Barkley -0.14 / +0.86), so a pass at solar 00:00-00:29
    can fall on civil date D-1, and the rule files it there. A reading with no view time is filed under night D. Taking D as the
    solar date is an assumption about NASA's product, not shown in code (choice, for Michael's sign-off at freeze).
- **S+G:** S plus GOES hourly readings, scored on tier-A lakes only (reported, not part of the pass/fail).

## Truth

The sensor's median water temperature between 00:00 and 04:00 local time on the scored night. Satellite readings never use
the sensor (sensor lakes are scored only on what S would show without the sensor). Built the same way for scoring and for the
fit:
- **Series (Michael, chat 2026-12-15, #51 comment 7719534068).** The lake's series in the frozen list. Per lake, the revised
  or quality-controlled series are used when present, otherwise the raw ones: a CWMS series whose version (the text after the
  last `.`) ends in `-rev` is revised; any other CWMS series is raw, and raw series are dropped when the lake has a revised one.
  A USGS series is one series per site that USGS revises in place, so it counts as revised.
- **Values.** USGS: every non-null value of the series, Provisional or Approved, in °C as served (parameter 00010);
  qualifiers are not used. CWMS: values requested in SI units (°C), excluding any whose quality code has the MISSING (4) or
  REJECTED (16) bit, as in eligibility.
- **A series' night.** Values timestamped in [00:00, 04:00) local time on night D, in the series' time zone from the frozen
  list. At least 3 values are needed, else the series has no value that night. Its value is the median.
- **The lake's night.** The median across the series that have a value that night (one series: its value).
- **Medians and rounding.** An even count takes the mean of the middle two. Nothing is rounded before the end; reported
  values are rounded to 0.01 °C. The minimum of 3 values, ignoring USGS qualifiers, and treating a CWMS version not ending
  in `-rev` as raw are choices, for Michael's sign-off at freeze.

## Pass (S against M, all must hold)

1. Nightly mean absolute error improves by at least 0.3 °C fleet-wide, over at least 10 lakes (lowered from 15:
   Owner approval, Michael, 2026-12-14, Sector_Ops #51 comment 7711238344, item 3).
2. S's mean bias is within ±1.0 °C in each of: Dec-Feb, Mar-Apr.
3. S is worse than M by more than 0.5 °C mean absolute error on at most 20% of lakes.
4. Reported, not gating: the same numbers for lakes north of 37°N alone, and for ice nights (`possibleIce`).
   Nights before the scoring start are not scored (scoring starts 2026-12-24; see Dates).

A failed bar is a failed test: no re-tuning against the scored months. A fix is a new pre-registration with new months.

## Training (before freezing): the offset and `tau` fit (pre-registered 2026-12-14, completed 2026-12-15)

The fleet-wide skin-to-water offset and `tau` are fitted once, by the rules below, then frozen and recorded here with their
values. Nothing in this section may be changed after any training value has been read.

**One exception, accepted explicitly by Michael (2026-12-18, #51 comment 7829886722): the 0 °C floor on S** (Arms, S; used by
`tau` below), proposed 2026-12-17. By then the
tools had already read and stored the training inputs: satellite (#51 comment 7780880326), forcing (7783993704) and sensor truth
(7788769958). Those records report counts only. No offset, `tau` or error had been computed, and the final archive snapshot was
still to be taken. The lake list, dates, pass bars, minimums and inputs are unchanged. **The final WT-SAT-1 result must state that
the 0 °C floor was added after the inputs were read.** This is the only exception; no other training rule may change.

- **Lakes and nights.** The 5 **training** lakes of the frozen list only (never a scored lake), nights D from 2018-01-01 to
  2025-12-31 (local dates). Nothing on or after the scoring start is read.
- **Satellite.** The job's backfill, with the WT-SAT-1 setting, run as the one-off Sector Pulse job `wt-sat-1-viirs-backfill`
  on the Mac mini with Michael's Earthdata login (Michael, chat 2026-12-15):
  `skin_temp.py --start 2018-01-01 --end 2025-12-31 --lakes "<the 5 training lake ids>" --min-pixels 1 --stop-at-minute 35 --out ... --archive ... --cache ...`
  hourly, downloading only in :00-:35 UTC (`--stop-at-minute` is operational and changes no reading or rule). It redoes only
  nights not yet complete, so it resumes every hour; a run cut short never leaves a half-written night (atomic write). The
  archive is in the job's own folder, used only for WT-SAT-1. Before the fit it is copied read-only into the research folder
  with `wt_sat_1_fit.py snapshot-archive` (sha256 per file, refusing any non-training lake and a source that changed during the
  copy), and the fit reads that snapshot, so an hourly run cannot change the fit's input during the fit. The fit refuses
  any archive file whose `rules` differ from `skin_temp.py`'s defaults in anything but `minPixels` 1 (every rule is checked:
  `qa`, `validRawMin`, `shore`, `cloudBufferPx`, `minPixels`, `statistic`), or whose products are not the default three. A
  reading's night, the choice between products and the published-by-D rule (night P + 10) are exactly as under Arms, S.
- **Truth.** Exactly as under Truth.
- **M (fit only).** The production model M0 as re-implemented for research in `tools/research/discovery.py` (`m0_daily`,
  `m0_for_date`: 45-day window, 7-day seed, k = 0.09), driven by Open-Meteo archive daily forcing (`temperature_2m_mean`,
  `shortwave_radiation_sum`, `wind_speed_10m_mean`, `relative_humidity_2m_mean`, `timezone=auto`) at the lake's
  `LakeDirectory` point; M on night D = `m0_for_date(D)`. The sha256 of that code is recorded with the fit. **`tau` is fitted
  against this M0 hindcast, while scoring uses the Brain's dry-run value** (Arms, M): there is no Brain history for
  2018-2025 (Michael, chat 2026-12-15, #51 comment 7719534068).
- **Offset (fitted first).** Pass pairs = (training lake, night N) with a satellite reading of night N and a truth value on
  night N. The offset is the median over all pass pairs of (satellite - truth), in °C, rounded to 0.01. It describes the reading
  itself (skin against water on the same night), so the publication delay does not apply to it (choice, for Michael's sign-off
  at freeze). The median is the value that minimises the mean absolute error of (satellite - offset) against truth, the test's
  own measure.
- **`tau` (fitted second, with the offset fixed).** Scored-like pairs = (training lake, night D) with truth and M on D and at
  least one satellite reading published by D (its night P <= D - 10) within the fit period. S(D) uses the newest such reading
  (the latest P; ties as under Arms, S), with age = D - P. `tau` is the value in {0.5, 1.0, 1.5, ..., 60.0} days that gives
  the lowest mean absolute error of S (with its 0 °C floor) against truth; a tie takes the smaller `tau`. A `tau` at either end
  of the grid is frozen as found and reported. The grid reaches 60 days because with ages of at least 10 days a short `tau` makes S almost
  equal to M; the grid is a (choice, for Michael's sign-off at freeze).
- **Weighting.** Every MAE here is **pair-weighted**: the mean over all (lake, night) pairs pooled, each pair counting once, so
  lakes with more nights count more. That is how this draft reads pass rule 1's "fleet-wide" nightly MAE, and the scored MAE in
  pass rule 1 is computed the same way; pass rule 3 stays per lake. The reading of "fleet-wide" is a (choice, for Michael's
  sign-off at freeze).
- **Minimum data.** At least 200 pass pairs, from at least 3 training lakes with at least 20 each; and at least 1,000
  scored-like pairs. The counts per lake are recorded. These minimums are a (choice, for Michael's sign-off at freeze).
- **If the fit fails** (a minimum is not met on the scheduled fit (2026-12-22)): that result is final (Michael, #51 comment
  7723525726). Nothing is frozen, WT-SAT-1 is not run, and it is reported as "fit failed: <which minimum>". That ends this
  WT-SAT-1 attempt; any retry is a new pre-registration with new dates. There is no later fit.
- **One fit, final** (Michael, chat 2026-12-15, #51 comment 7722633909): the fit runs exactly once, with
  `tools/research/wt_sat_1_fit.py fit`, on the backfill as it stands on 2026-12-22 (tied to the 2026-12-24 start), and that fit
  is final. It computes the offset and `tau` whatever the backfill's completeness, and records it (`backfillComplete`, and
  night coverage per product and per lake). A second fit is refused, so nobody can refit after seeing training numbers.
  (Documentation clarification, not a rule change.) `backfillComplete` is always false here: VJ221A1N (NOAA-21) has no
  granules before 2023-02-10, so no night before then can have every product complete. The backfill job searches each such
  night once; a product that recorded 0 granules before its first CMR date (VJ221A1N 2023-02-10, VJ121A1N 2018-01-05) is not
  searched again, while other incomplete nights are retried every hour. A night with some needed tiles missing still gives
  readings for the lakes whose tiles loaded (each lake uses the cells it has; each of the 5 training lakes lies in one tile,
  so a lake whose tile is missing has no reading from that product that night). The job's run summary reports
  `nightsWithDownloadsLeft` (the done signal) and `nightsNeverCompletable`.
- **The fit's terminal status** is written once, to `FIT_FINAL.json` in the fixed folder `water-temperature/wt-sat-1/fit/`, and
  each is final: `FITTED` (values frozen), `FIT_FAILED` (a minimum not met, above), or `FIT_CRASHED` (the fit stopped with an
  error after it started, or an input folder changed during the fit). `FIT_CRASHED` ends this attempt like `FIT_FAILED`. A
  kill or power loss after the claim leaves `FIT_STARTED.json` with no `FIT_FINAL.json`; that is treated as `FIT_CRASHED` and is
  terminal too. (`FIT_CRASHED` as terminal: choice, for Michael's sign-off at freeze.)
- **Procedure.** Right before computing, the tool writes `FIT_STARTED.json` to that folder; its sha256 is posted on Sector_Ops
  #51 before any result is read. The tool refuses a second fit while that folder holds anything; deleting it is not prevented by
  the tool, so the posted hash is what makes a deleted or replaced start visible. (Posting the `FIT_STARTED.json` hash on #51:
  choice, for Michael's sign-off at freeze.)
- **Recorded with the values:** offset, `tau`, all pair counts per lake, the MAE at each grid `tau`, and the sha256 of the fit
  code, the M0 code, every forcing, sensor and skin-temp archive file used (one sha256-tree-v1 per input folder).

## Dates (re-dated 2026-12-14)

- **Scoring starts 2026-12-24** (the first scored night is 2026-12-24 00:00-04:00 local), under the slip rule below: the
  offset and `tau` could not be frozen by 2026-12-16 (no fit method yet, and the backfill needs Michael's Earthdata login).
  Michael chose this in chat on 2026-12-14 (recorded on #51 comment 7714624468). It was 2026-12-17, and before that 2026-12-01.
- **Freeze in two steps.** (1) The lake list, split and list SHA-256: committed as soon as this rule is merged. (2) The offset,
  `tau` and the hashes of their inputs and outputs: committed by the deadline.
- **Freeze deadline: 2026-12-23 23:59Z** for everything.
- **Why the first date (2026-12-08 text, kept).** The offset and `tau` must be fitted and frozen before scoring starts, and they
  need the 2018-2025 training backfill. That is 8 years, about 2,900 nights. The README puts a caught-up night at a few minutes
  (up to 17 tiles, 0.5-1.5 GB each, deleted after extraction), so it is roughly 4-8 days of continuous running on the Mac mini,
  less when only the training lakes' tiles are needed. The mini has been down since 2026-12-03 ("STOP: DevSSD not mounted",
  Sector_Ops #51, 2026-12-08 05:54Z). If it is back by 2026-12-09, a backfill started then can finish, with a day left for the
  fit and the freeze, before 2026-12-17. A later date wastes winter nights. The Dec-Feb bias bar needs as many of them as
  possible.
- **Slip rule (fixed now, no peeking).** The slip rule applies only before FIT_STARTED.json exists. Before then, if anything
  required for the freeze is not committed by the deadline, the scoring start moves to the next Thursday (2026-12-31, then
  2027-01-07, ...), and the deadline moves with it; the scheduled fit (2026-12-22) moves with a slip (two days before the new
  start) only if no fit has started. Nothing else changes. The first and final read-outs keep their dates. If the start slips
  past 2027-01-14, the Dec-Feb bar (pass rule 2) is scored on fewer than 7 weeks: that is reported, and the bar still applies.
  Once the fit has started, nothing slips: `FITTED`, `FIT_FAILED` and `FIT_CRASHED` are all final, the fit is never rerun, and
  a failed or crashed fit ends this attempt (any retry is a new pre-registration, Michael, #51 comment 7723525726). The one
  exception is the start date of a `FITTED` fit whose values are committed late (next item).
- **A FITTED fit committed late.** If the fit ends `FITTED` but its values are not committed by the deadline (2026-12-23
  23:59Z), they are committed late, unchanged, and scoring starts on the next Thursday: the first Thursday strictly after the
  commit's UTC date (a commit on a Thursday starts the following Thursday); the fit is not redone (choice, for Michael's
  sign-off at freeze). As under the slip rule, the read-outs keep their dates, and if that start is after 2027-01-14 the
  Dec-Feb bar (pass rule 2) is scored on fewer than 7 weeks: that is reported, and the bar still applies (choice, for
  Michael's sign-off at freeze). "The scheduled fit (2026-12-22)" means the one fit, run on that date unless the
  slip rule moved it before any fit started (choice, for Michael's sign-off at freeze).
- The training backfill must not read any night on or after the scoring start.

## Owner decisions

Made (by Michael; the comments record his words, the first and the last are Owner approvals, the others are research records of his chat
answers):
- 2026-12-14, #51 comment 7711238344 (Owner approval, item 3): pass rule 1 needs at least 10 lakes, not 15.
- 2026-12-14, #51 comment 7712213680: eligibility uses rule ABCD.
- 2026-12-14, #51 comment 7714624468: the start slips to 2026-12-24 with the freeze by 2026-12-23 23:59Z; the satellite job
  runs with `--min-pixels 1` for this test; the 60% scored-night rule stays and a missed minimum is reported as missed.
- 2026-12-15, #51 comment 7719534068: (A) S uses only readings published by night D, in the fit and in scoring; (B) truth
  uses the revised series when present, otherwise raw, with the nightly median across series; (C) scoring uses the published
  Brain value as M (since replaced by the Brain's dry-run value, 7724213844), while the fit uses the M0 hindcast.
- 2026-12-15, #51 comment 7722552548: the published Brain value is `modelCurrentF` (confirmed); the hourly read-only recorder
  runs as a local Pulse/launchd job on the Mac mini.
- 2026-12-15, #51 comment 7722633909: one fit, final, on the backfill as it stands on 2026-12-22, with its completeness
  recorded; a second fit is refused.
- 2026-12-15, #51 comment 7723525726: a fit that misses a minimum on 2026-12-22 is final, reported as "fit failed", and ends
  this WT-SAT-1 attempt; any retry is a new pre-registration with new dates.
- 2026-12-15, #51 research record 7724213844: M is the WaterTempBrainJob dry-run `modelCurrentF` for the scored lakes ("Brain
  job, dry run"), recorded hourly by the recorder; the published RTDB state is not used.
- 2026-12-18, #51 comment 7829886722 (Owner approval, item 1): the 0 °C floor on S, as the one named exception to the no-change
  rule under Training; the final result must state that it was added after the inputs were read.

Still needed:
- Sign-off at freeze on the builder's choices marked "(choice, for Michael's sign-off at freeze)": the 10-day publication
  proxy, NASA day D as the solar date, every other job option at its default, `possibleIce` readings used like any other,
  newest-by-view-time, the truth details (3 values, USGS qualifiers, CWMS versions), the `tau` grid, the pair-weighted reading
  of "fleet-wide", the fit minimums, `FIT_CRASHED` (including a start with no final) as a terminal status, and posting the
  `FIT_STARTED.json` sha256 on #51 before any result is read, a `FITTED` fit committed late moving only the start to the
  first Thursday strictly after the commit (not redone, with the under-7-weeks clause), and "the scheduled fit (2026-12-22)".
- The manual look at the 5 CWMS-sourced lakes (rule details above), pending Michael: Caesar Creek (Wellman), Barren River
  (Finney, 4 series), Monroe (Harrodsburg), Lake Barkley (Cumberland River at Dover TN) and Old Hickory (Cumberland River at
  Hunters Point TN). The last two are river-channel sensors within 1 km of the lake outline, allowed by rule ABCD; Michael to
  confirm they are acceptable as lake truth.
- Enabling the recorder (Sector_Engine #303, Sector-Pulse #28; the Brain dry run, Arms M) so it runs from before 2026-12-24
  05:00Z. The fit tool is `tools/research/wt_sat_1_fit.py` (Sector_Engine #301 and #304, merged).
- Sign-off on the bars above as a whole (only rule 1's minimum has been decided).
- Sign-off on the frozen lake list hash, offset and `tau` on Sector_Ops #51 (see Status at the top).
- Who scores it (a Claude session on the Mac mini). First read-out 2027-02-05 on December-January, final 2027-05-07 on
  December-April.
