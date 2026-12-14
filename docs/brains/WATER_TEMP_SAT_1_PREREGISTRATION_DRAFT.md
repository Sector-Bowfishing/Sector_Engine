# WT-SAT-1 pre-registration (DRAFT, for Michael's sign-off)

**Status: DRAFT. Not frozen.** It freezes in two steps (see Dates): the lake list first, then the offset and `tau`. It is frozen
only when both are committed here before any scoring and Michael signs off on Sector_Ops #51.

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
  choices of the second apply). They read only metadata and the timestamps at which a sensor reported in the past window; no
  temperature and no satellite value. The list is `<dir>/lakes.canonical.tsv`, and its SHA-256 is the list hash. A freeze run
  starts from an empty `<dir>`; `wt-sat-1-lakes.json` records the hashes of every input and `MANIFEST.sha256` pins the folder.
- **Rule details that are part of it.** The 0.02° box used to shortlist lakes before the 1 km test is at least 1 km wide in
  latitude everywhere and in longitude south of 63.3°N, so it is exact for every directory lake except Alaska lakes north of
  that; no lake on the list is north of 46°N. CWMS series whose names say bottom, tailwater, outflow, outlet, release,
  below, spillway, hypolimnion or penstock are not surface sensors (`CWMS_NON_SURFACE` in `wt_sat_1_alternatives.py`), and
  every CWMS-sourced lake gets a manual look at its sensor's location before sign-off.
- **Excluded:** the 4 lakes protected by earlier tests (as listed in the WT-NOW records).
- **One split rule (training vs scored):** sort the eligible lakes by SHA-256 of their lake id; every third lake (positions
  0, 3, 6, ...) is **training**, all others are **scored**. Training lakes fit the offset and `tau` and are never scored.
- The eligible list, the split and its SHA-256 are committed here first, right after this rule is merged, and in any case
  **before scoring starts** (in a commit dated before the scoring start below): `lakes: <to fill>`, `sha256: <to fill>`. No
  scoring, and no look at any scored-window satellite or sensor value, before that commit.
- A scored lake whose sensor reports on fewer than 60% of scored nights is dropped from the result and listed as such. The list
  has exactly 10 scored lakes, so if any is dropped, pass rule 1 is reported as missed (Michael accepted this risk, chat
  2026-12-14, recorded on #51 comment 7714624468).

## Arms (fixed now)

- **M:** the current Water Temp model only.
- **S:** M nudged toward the newest clear VIIRS night reading: value = M + w(age) x (satellite - offset - M), w = 1 on the
  night of the pass, halving every `tau` days (tau fitted on training data, then frozen), i.e. w = 2^(-age/tau) with age in
  whole nights since the pass. The satellite reading comes from `jobs/lake-skin-temp` run with **`--min-pixels 1`** for this
  test (matching rule ABCD's 1-cell minimum; every other option at its default): a product reading with status `OK`, in °C
  (`skinTempK` - 273.15). Readings flagged `possibleIce` are used like any other.
- **S+G:** S plus GOES hourly readings, scored on tier-A lakes only (reported, not part of the pass/fail).

## Truth

The sensor's median water temperature between 00:00 and 04:00 local time on the scored night. Satellite readings never use
the sensor (sensor lakes are scored only on what S would show without the sensor).

## Pass (S against M, all must hold)

1. Nightly mean absolute error improves by at least 0.3 °C fleet-wide, over at least 10 lakes (lowered from 15:
   Owner approval, Michael, 2026-12-14, Sector_Ops #51 comment 7711238344, item 3).
2. S's mean bias is within ±1.0 °C in each of: Dec-Feb, Mar-Apr.
3. S is worse than M by more than 0.5 °C mean absolute error on at most 20% of lakes.
4. Reported, not gating: the same numbers for lakes north of 37°N alone, and for ice nights (`possibleIce`).
   Nights before the scoring start are not scored (scoring starts 2026-12-24; see Dates).

A failed bar is a failed test: no re-tuning against the scored months. A fix is a new pre-registration with new months.

## Training (before freezing): the offset and `tau` fit (pre-registered 2026-12-14)

The fleet-wide skin-to-water offset and `tau` are fitted once, by the rules below, then frozen and recorded here with their
values. Nothing in this section may be changed after any training value has been read.

- **Lakes and nights.** The 5 **training** lakes of the frozen list only (never a scored lake), nights D from 2018-01-01 to
  2025-12-31 (local dates). Nothing on or after the scoring start is read.
- **Satellite.** The job's backfill, with the WT-SAT-1 setting:
  `skin_temp.py --start 2018-01-01 --end 2025-12-31 --lakes "<the 5 training lake ids>" --min-pixels 1 --out ... --archive ... --cache ...`
  (it skips nights already complete, so it can run in pieces), into an archive folder used only for WT-SAT-1; the fit refuses
  any archive file whose `rules.minPixels` is not 1. No change to `skin_temp.py` is needed. The archive file for date D gives
  night D's reading (the night passes are about 01:30 local solar time, inside the local night D). If more than one product is `OK` on a night, the reading
  is the one with the latest view time (the newest); equal view times are averaged.
- **Truth.** Exactly as in Truth below: the sensor's median water temperature 00:00-04:00 local on night D, from the lake's
  sensor series in the frozen list, from the same source (USGS or CWMS) the list names.
- **M.** The production model M0 as re-implemented for research in `tools/research/discovery.py` (`m0_daily`, `m0_for_date`:
  45-day window, 7-day seed, k = 0.09), driven by Open-Meteo archive daily forcing (`temperature_2m_mean`,
  `shortwave_radiation_sum`, `wind_speed_10m_mean`, `relative_humidity_2m_mean`, `timezone=auto`) at the lake's
  `LakeDirectory` point; M on night D = `m0_for_date(D)`. The sha256 of that code is recorded with the fit.
- **Offset (fitted first).** Pass pairs = (training lake, night D) with a satellite reading on D and a truth value on D. The
  offset is the median over all pass pairs, pooled across lakes with equal weight per pair, of (satellite - truth), in °C,
  rounded to 0.01. On a pass night w = 1, so S = satellite - offset, and the median minimises S's mean absolute error there:
  the test's own measure (pass rule 1).
- **`tau` (fitted second, with the offset fixed).** Scored-like pairs = (training lake, night D) with truth and M on D and at
  least one satellite reading on or before D within the fit period. S(D) uses the newest such reading. `tau` is the value in
  {0.5, 1.0, 1.5, ..., 20.0} days that gives the lowest mean absolute error of S against truth over all those pairs; a tie
  takes the smaller `tau`. A `tau` at either end of the grid is frozen as found and reported.
- **Minimum data.** At least 200 pass pairs, from at least 3 training lakes with at least 20 each; and at least 1,000
  scored-like pairs. The counts per lake are recorded.
- **If the fit fails** (a minimum is not met, or the data cannot be read by the freeze deadline): nothing is frozen and the slip
  rule applies; if a minimum is still not met once the backfill is complete, WT-SAT-1 is not run and is reported as "fit
  failed: <which minimum>". A fix is a new pre-registration.
- **Recorded with the values:** offset, `tau`, all pair counts per lake, the MAE at each grid `tau`, and the sha256 of the fit
  code, the M0 code, every forcing, sensor and skin-temp archive file used (one sha256-tree-v1 per input folder).
- **Open, for Michael before the fit runs** (also in Owner decisions): see items A-C there.

## Dates (re-dated 2026-12-14)

- **Scoring starts 2026-12-24** (the first scored night is 2026-12-24 00:00-04:00 local), under the slip rule below: the
  offset and `tau` could not be frozen by 2026-12-16 (no fit method yet, and the backfill needs Michael's Earthdata login).
  Michael chose this in chat on 2026-12-14 (recorded on #51 comment 7714624468). It was 2026-12-17, and before that 2026-12-01.
- **Freeze in two steps.** (1) The lake list, split and list SHA-256: committed as soon as this rule is merged. (2) The offset,
  `tau` and the hashes of their inputs and outputs: committed by the deadline.
- **Freeze deadline: 2026-12-23 23:59Z** for everything.
- **Why the first date (2026-12-08 text, kept).** The offset and `tau` must be fitted and frozen before scoring starts, and
  they need the 2018-2025 training backfill. That is 8 years, about 2,900 nights. The README puts a caught-up night at a few minutes (up to 17 tiles, 0.5-1.5 GB
  each, deleted after extraction), so it is roughly 4-8 days of continuous running on the Mac mini, less when only the training
  lakes' tiles are needed. The mini has been down since 2026-12-03 ("STOP: DevSSD not mounted", Sector_Ops #51, 2026-12-08 05:54Z).
  If it is back by 2026-12-09, a backfill started then can finish, with a day left for the fit and the freeze, before 2026-12-17.
  A later date wastes winter nights. The Dec-Feb bias bar needs as many of them as possible.
- **Slip rule (fixed now, no peeking).** If anything required for the freeze is not committed by the deadline, the scoring start moves
  to the next Thursday (2026-12-31, then 2027-01-07, ...), and the deadline moves with it. Nothing else changes. The first and final
  read-outs keep their dates. If the start slips past 2027-01-14, the Dec-Feb bar (pass rule 2) is scored on fewer than 7 weeks:
  that is reported, and the bar still applies.
- The training backfill must not read any night on or after the scoring start.

## Owner decisions

Made (2026-12-14):
- Pass rule 1 needs at least 10 lakes, not 15 (Owner approval, Sector_Ops #51 comment 7711238344, item 3).
- Eligibility uses rule ABCD (Michael in chat, recorded on #51 comment 7712213680).
- The start slips to 2026-12-24 with the freeze by 2026-12-23 23:59Z; the satellite job runs with `--min-pixels 1` for this
  test; the 60% scored-night rule stays and a missed minimum is reported as missed (Michael in chat, recorded on #51 comment
  7714624468).

Still needed:
- **Before the fit runs** (the fit rules above leave these open; they change what S is, so they are Michael's):
  - A. Satellite latency. The daily VIIRS grids are published about 6-10 days after the night. Does S on night D use only
    readings already published by night D (as the Brain could), or every reading from its pass night on (hindsight)? The same
    answer applies to the fit and to scoring.
  - B. Lakes with more than one truth series (for example a CWMS sensor's raw and revised copies; Barren River has four
    series): which one is the truth, or how are they combined?
  - C. M in scoring. The fit uses the M0 re-implementation above. Is the scored M the same M0 run with the same forcing, or the
    published Brain value?
- Sign-off on the bars above as a whole (only rule 1's minimum has been decided).
- Sign-off on the frozen lake list hash, offset and `tau` on Sector_Ops #51 (see Status at the top).
- Who scores it (a Claude session on the Mac mini). First read-out 2027-02-05 on December-January, final 2027-05-07 on
  December-April.
