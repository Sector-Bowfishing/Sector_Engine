# WSW-2026-12-12-R8: design and feasibility note

Labels: INTERNAL_EXPERIMENTAL, NOT_FOR_CUSTOMERS. Drafted 2026-12-11 by a drafting subagent of the Mac mini session.
Nothing has run. No forecast or observation value was read.

- Protocol: `WSW-2026-12-12-R8.protocol.json`. Its sha256 is in the `.sha256` sidecar and is pinned in the runner.
- Runner: `tools/research/wind_strong_night_r8.py`.
- Tests: `tools/research/tests/test_wind_strong_night_r8.py`.

## 1. What R8 tests and why

R6 showed that re-thresholding the deterministic 10 m speed (P90, quantile mapping) only trades FAR for POD. On R6's PW
window the CSI went from 0.22 to 0.23-0.24. R8 adds information instead: a near-surface stability signal taken from the same
NBM core file.

- **C-S (primary):** a ridge logistic classifier on two features:
  - `S10`
  - `ln((S80+0.5)/(S10+0.5))`, the shear between 80 m and 10 m (a decoupling signal)

  The draft also used `T2m - TMP:surface` as an inversion proxy. That term was dropped before registration: MDL documents
  NBM's `TMP:surface` as the marine element "sst", a sea surface temperature. It is not a land skin temperature (section 2a).

  It is fitted on CAL+H1 only (v5.0, inits 2026-05-06..10-06, the 8 frozen stations, night valid hours, valid time before
  2026-10-07). The threshold is also chosen on CAL+H1: the largest pooled CSI with FAR <= 0.5 at every lead.
- **C-W (secondary, descriptive only):** the same classifier on `S10` alone. This is exactly the re-thresholding R6 tested.
  `C-S - C-W` shows what the stability terms add.
- **Decision:** C-S is SUPPORTED iff the block-bootstrap lower bound of `CSI(C-S) - CSI(B0)` is > 0 at every lead.
  - Bonferroni over 1 method x 5 leads, so the bound is the 0.5th percentile.
  - Blocks are station x UTC valid date, 2000 resamples, seed 20261212.
  - Every lead needs >= 8 observed events.
- **Precedence:** NOT_FITTED, then INCOMPLETE, then INSUFFICIENT_EVENTS.
- **Dimension 1 gate:** POD >= 0.5 and FAR <= 0.5 at every lead, reported separately for B0 and C-S. SUPPORTED does not
  mean the gate passes.

HRRR (option b) was not chosen:

- It needs a second archive, host, grid and decoder.
- HRRR is already a member of the NBM blend.
- A station-specific calibration can only be fitted at the frozen 8, which have no never-read window before H2.

HRRR fields are available in both periods if a later protocol wants them (section 2).

## 2. Field availability (checked 2026-12-11 with .idx files and S3 listings only)

| Check | CAL+H1 (NBM v5.0) | PW3 (NBM v4.3) |
|---|---|---|
| WIND 10 m, WDIR 10 m, WIND 80 m (deterministic) in 30 random night (init, lead) .idx files, all leads (TMP 2 m / surface also present, not used) | 30/30 | 30/30 |
| All 24 hourly cycle folders on every day (S3 listing of `blend.YYYYMMDD/`) | 2026-05-06..10-06: yes | 2025-10-06..2026-03-31: yes |
| Bytes per pair (3 messages) | about 4.8-5.1 MB | about 3.9-4.1 MB |

- The same fields are present in v4.2 (2025-01-15 03Z f001).
- MIXHT, WIND 30 m, GUST and the "surface - 610 m" wind are also present in every checked file but are not used.
- HRRR `wrfsfc` .idx files (2025-11-15 07Z f18 and 2026-07-15 03Z f06) carry UGRD/VGRD at 10 m and 80 m, HPBL, TMP surface
  and TMP 2 m, and GUST.

## 2a. What NBM's TMP:surface is (coordinator review, 2026-12-11)

The MDL documentation settles it:

- MDL "NBM v4.3 GRIB2 All Sections" (https://vlab.noaa.gov/web/mdl/nbm-v4.3-grib2-all-sections) has exactly one TMP section
  (parameter 0/0/0) on first fixed surface type 1 ("Ground or Water Surface"). That section is named `sst`, with a
  companion `sst_cdf-50p`.
- MDL "NBM Weather Elements" (https://vlab.noaa.gov/web/mdl/nbm-weather-elements) lists SST, "Top of the hour Sea Surface
  Temperature", in its marine elements table.

So `TMP:surface` is a sea surface temperature. It is not a land skin or ground temperature, and T2m minus it is not an
inversion proxy at inland stations.

The NBM core file has no other near-surface temperature level. The .idx files show only TMP 2 m, with no 925 or 850 mb
temperature, in both v4.3 and v5.0.

For v5.0, the name, level and position in the .idx are the same. However, the MDL v5.0 section 4 page is a selection page
that did not render, so v5.0's meaning was not confirmed from a document.

The term was dropped, and R8 fetches 3 fields per pair instead of 5.

## 3. Windows

- **PW3 (scored):**
  - Night valid hours 01..08 UTC on the valid dates 2025-10-07..2026-02-28.
  - Hourly inits from 2025-10-06T07Z to 2026-02-28T07Z.
  - 5800 (init, lead) pairs (1160 per lead) and 46400 planned rows.
  - NBM v4.3 throughout.
  - Never used by R6 or R7. Entirely before v5.0 and the H2 seal: no init on or after 2026-10-07 is requested anywhere.
  - It ends at 2026-02 because the GHCNh count inventory had counts through 2026-02 on 2026-12-11.
- **CAL+H1 (fit only):** 6137 pairs (49096 rows).

Inits are hourly rather than synoptic for three reasons:

- The rubric corpus scores every archived cycle (`validate.collect`).
- No qmd field is needed.
- Every lead gets 8 night valid hours per date.

## 4. Station rule (PW3) and presence evidence

**Candidates.** As in R6/R7: AL/TN/MS/GA IEM ASOS networks with `archive_begin` <= 2024-01-01.

**Exclusions.** Each by id and with a 25 km buffer:

- the frozen 8
- the 134 W-NOW-3 stations
- the points.json stations
- the iem-wind stations
- R6's PW stations (pinned file)
- R7's PW2 stations (pinned file `pw2-stations.json`, sha256 3c5361cd...)

**New presence rule.** Metadata only, no values. A station must have:

- IEM `online` true
- IEM `archive_end` null
- `attributes.METAR_RESET_MINUTE` present
- `attributes.GHCNH_ID` present
- a NCEI GHCNh monthly record count of at least 24 x days for each of 2025-10..2026-02

**Selection.** Rank by `sha256('WSW-2026-12-12-R8|' + id)`, at most 3 per state, take 8.

**Metadata-only count source.**

- The IEM API has no endpoint that returns report counts without values. Its OpenAPI document lists `asos_interval_summary`,
  `daily`, `obhistory` and `currents`, and all of them return values.
- NCEI's `ghcnh-inventory.txt` does provide counts without values: monthly record counts per station, 93 MB, sha256 11197a48...,
  Last-Modified 2026-12-02.
- The IEM `GHCNH_ID` attribute links each station to its inventory row.

**Evidence on R6's stations.** This is a retrospective check over R6's months 2025-01..05:

| R6 station | IEM today | GHCNh counts 2025-01..05 | Rule |
|---|---|---|---|
| HDL | online false, archive_end 2025-04-07, no GHCNH_ID | none | fail |
| 4A7 | online false, archive_end 2016-10-10, no GHCNH_ID | none | fail |
| M08 | online | 0, 0, 1828, 1771, 2195 | fail (Jan, Feb) |
| HSA | online | 422-456 per month | fail (< 1 per hour) |
| IIY, CWV, SEM, SXS | online | 1374-2232 per month | pass |

The four failures fit R6's 43.9% of rows with no observation. HDL and 4A7 are the two stations R6 found with zero routine
METARs.

**Feasibility.** Using the IEM listings of 2026-12-11 and the inventory of 2026-12-02:

- 249 stations listed
- 7 fail `archive_begin`
- 44 excluded by id
- 27 excluded by the buffer
- 17 offline or with `archive_end` set
- 7 with no GHCNH_ID
- 16 below the count threshold
- 131 pass: AL 22, TN 24, MS 27, GA 58

The R8 rank keys were not computed, and which 8 stations will be chosen is not known.

**Limits of the rule.**

- GHCNh is NCEI's archive, not IEM's, and its counts include SPECI reports. The rule is evidence that a station was
  reporting, not a guarantee that IEM has a report within 10 minutes of each hour.
- The INCOMPLETE rule still applies: more than 5% of observations missing overall, more than 15% at any station, or any
  observation day missing.

## 5. Download estimate (from .idx byte offsets)

| Step | Requests | Bytes |
|---|---|---|
| select | 7 IEM listings + GHCNh inventory | about 0.1 GB |
| CAL+H1 fetch | 6137 pairs x (1 idx + 3 ranges) | about 30 GB |
| PW3 fetch | 5800 pairs x (1 idx + 3 ranges) | about 23 GB |
| METAR | about 300 station-days x 8 stations | well under 1 GB |

- Each window has a budget of 60 GB and 48 h. The smoke step (the 40 pairs of 2025-10-07) gives a projection, and the run
  stops above 55 GB.
- CAL+H1 has no smoke step. The operator stops if the 2026-05 month projects above 55 GB for the window.
- In total there are about 48000 requests.

## 6. Runner status

The runner, `tools/research/wind_strong_night_r8.py`, implements the full key set: verify, anchor, plan, select, fetch,
fit, rows, score, confirm-result and audit.

- It reuses R6's code by import: exclusions, ranking, Budget, budgeted_fetch, host checks, truth_gap, table, the
  dimension 1 gate and WI4 credit.
- It follows R7's ledger, one-shot and #51 sequence.

The 30 offline tests cover:

- the protocol pin
- the pair and window arithmetic
- the presence rule, the inventory parser and the lag check
- the PW3 selection with R6 and R7 exclusions
- select as a one-shot result step that stores its metadata
- the busy-minute guard and the out-folder guard
- the logistic fit, ridge shrinkage and threshold fallback
- NOT_FITTED, SUPPORTED, NOT_SUPPORTED, INCOMPLETE and INSUFFICIENT_EVENTS
- missing inputs counted as "no event"
- bootstrap determinism

Seven of them exercise the fetch and row-building code on a synthetic GRIB layer and store (mocked the way R7's tests do):

- `ingest_pair` writes 3 fields per carrier and never requests TMP.
- `ingest_pair` refuses a missing field, fields on different grids, and a failed self-check, and writes no object in those
  cases.
- `do_fetch` is budgeted, host-checked and resumable, and CAL+H1 stops at valid times before 2026-10-07 (last observation day
  2026-10-06).
- `build_rows` produces the expected values and accounting.
- The 1% missing-pair rule: 2 of 200 pairs is tolerated and scored as "no event"; 3 of 200 is INCOMPLETE.
- The 5% observation rule: 5.0% missing is allowed; 6.25% is INCOMPLETE.
- CAL+H1 never loads observations from 2026-10-07.

`pytest tools/research` passes: 551 tests.

## 7. Open doubts

1. **CAL+H1 has few events.** GAPS.json records 49 observed >= 15 mph night events at the frozen 8. The fit needs 30 event
   rows. The coefficients and the CAL+H1 threshold rest on few independent events, and NOT_FITTED is possible.
2. **Version and season transfer.** The fit is v5.0 warm season; the score is v4.3 cool season. v5.0 re-calibrated 10 m
   wind. Nothing is re-standardized on v4.3. Both the caveat and the NOT_FITTED rule are recorded in openDetailsDecided.
3. **Presence is NCEI-based, not IEM-based.** See section 4.
4. **New missing-pair tolerance.** Up to 1% of planned (init, lead) pairs may be missing; they are scored as "no event" for
   every method. This departs from R6's zero-tolerance rule because R8 plans about 24 times as many cycles.
5. **CAL+H1 download.** It is about 30 GB, now that the two temperature fields are dropped.
6. **Repeated valid hours.** Each night valid hour appears at up to 5 leads, so the leads are correlated. The bootstrap
   resamples whole station-dates, which keeps this inside each block.
