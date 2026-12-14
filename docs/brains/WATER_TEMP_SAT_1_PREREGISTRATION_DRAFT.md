# WT-SAT-1 pre-registration (DRAFT, for Michael's sign-off)

**Status: DRAFT. Not frozen.** It is frozen only when Michael signs off on Sector_Ops #51 and the lake-list hash below is filled
in and committed before any scoring.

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
  temperature and no satellite value. The list is `<dir>/lakes.canonical.tsv`, and its SHA-256 is the list hash.
- **Excluded:** the 4 lakes protected by earlier tests (as listed in the WT-NOW records).
- **One split rule (training vs scored):** sort the eligible lakes by SHA-256 of their lake id; every third lake (positions
  0, 3, 6, ...) is **training**, all others are **scored**. Training lakes fit the offset and `tau` and are never scored.
- The eligible list, the split and its SHA-256 are committed here **before scoring starts** (in a commit dated before the scoring
  start below): `lakes: <to fill>`, `sha256: <to fill>`. No scoring, and no look at any scored-window satellite or sensor value, before that commit.
- A scored lake whose sensor reports on fewer than 60% of scored nights is dropped from the result and listed as such.

## Arms (fixed now)

- **M:** the current Water Temp model only.
- **S:** M nudged toward the newest clear VIIRS night reading: value = M + w(age) x (satellite - offset - M), w = 1 on the
  night of the pass, halving every `tau` days (tau fitted on training data, then frozen).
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
   Nights before the scoring start are not scored (scoring starts 2026-12-17; see Dates).

A failed bar is a failed test: no re-tuning against the scored months. A fix is a new pre-registration with new months.

## Training (before freezing)

- The fleet-wide skin-to-water offset and `tau` are fitted on 2018-2025 VIIRS night readings against the **training** lakes
  only, then frozen and recorded here with their values.
- The 2018-2025 readings come from the job's backfill mode:
  `skin_temp.py --start 2018-01-01 --end 2025-12-31 --lakes <training lakes> ...` (it skips nights already complete, so it
  can run in pieces).

## Dates (re-dated 2026-12-08)

- **Scoring starts 2026-12-17** (the first scored night is 2026-12-17 00:00-04:00 local). It was 2026-12-01.
- **Why this date.** The offset and `tau` must be fitted and frozen before scoring starts, and they need the 2018-2025 training
  backfill. That is 8 years, about 2,900 nights. The README puts a caught-up night at a few minutes (up to 17 tiles, 0.5-1.5 GB
  each, deleted after extraction), so it is roughly 4-8 days of continuous running on the Mac mini, less when only the training
  lakes' tiles are needed. The mini has been down since 2026-12-03 ("STOP: DevSSD not mounted", Sector_Ops #51, 2026-12-08 05:54Z).
  If it is back by 2026-12-09, a backfill started then can finish, with a day left for the fit and the freeze, before 2026-12-17.
  A later date wastes winter nights. The Dec-Feb bias bar needs as many of them as possible.
- **Freeze deadline: 2026-12-16 23:59Z.** The lake list, split, SHA-256, offset and `tau` are committed by then.
- **Slip rule (fixed now, no peeking).** If anything required for the freeze is not committed by the deadline, the scoring start moves
  to the next Thursday (2026-12-24, then 2026-12-31, ...), and the deadline moves with it. Nothing else changes. The first and final
  read-outs keep their dates. If the start slips past 2027-01-14, the Dec-Feb bar (pass rule 2) is scored on fewer than 7 weeks:
  that is reported, and the bar still applies.
- The training backfill must not read any night on or after the scoring start.

## Owner decisions

Made (2026-12-14):
- Pass rule 1 needs at least 10 lakes, not 15; freeze by 2026-12-16 23:59Z, scoring starts 2026-12-17 (Owner approval,
  Sector_Ops #51 comment 7711238344, item 3).
- Eligibility uses rule ABCD (Michael in chat, recorded on #51 comment 7712213680).

Still needed:
- Sign-off on the bars above as a whole (only rule 1's minimum has been decided).
- Sign-off on the frozen lake list hash, offset and `tau` on Sector_Ops #51 (see Status at the top).
- Who scores it (a Claude session on the Mac mini). First read-out 2027-02-05 on December-January, final 2027-05-07 on
  December-April.
