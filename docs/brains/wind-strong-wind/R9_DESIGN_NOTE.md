# WSW-2026-12-12-R9: design note

Labels: INTERNAL_EXPERIMENTAL, NOT_FOR_CUSTOMERS. Drafted 2026-12-12 by an implementing subagent of the Mac mini session.
Nothing has run. No HRRR value in either window and no observation at any PW4 candidate was read.

- Protocol: `WSW-2026-12-12-R9.protocol.json`. Its sha256 is in the `.sha256` sidecar and is pinned in the runner.
- Runner: `tools/research/wind_strong_night_r9.py`.
- Tests: `tools/research/tests/test_wind_strong_night_r9.py`.

## 1. Why R9 exists

R8's counted fit came back NOT_FITTED (Sector_Ops #51 comment 7647270834), for two reasons:

1. **Solver.** R8's Newton-Raphson (`fit_logistic`) has no step control, and its intercept is unpenalized. With 49 events in
   47,176 rows, every fitted p rounded to 0 by iteration 7 and the Hessian became singular.
2. **No signal in NBM shear.** NBM's 80 m wind is the 10 m wind times about 1.25 (5-95% range 1.22-1.28), so
   `ln((S80+0.5)/(S10+0.5))` carries no information. NBM's `TMP:surface` is a sea surface temperature, so NBM has no
   inversion proxy either.

R9 is a **new protocol, not a recovery of R8**. It changes the source (HRRR), the method (three features and a new solver),
the training window (CAL9) and the scored stations (PW4). R8's NOT_FITTED stands.

## 2. What R9 tests

The question is Wind dimension 1: night valid hours 01-08 UTC with an observed METAR wind >= 15 mph (6.7056 m/s). The
gate is POD >= 0.5 and FAR <= 0.5 at every lead 1/3/6/12/18.

| Method | What it is | Role |
|---|---|---|
| B0 | NBM v4.3 deterministic WIND 10 m >= T15. R8's B0, NBM fetch, bilinear interpolation and carrier rule, imported. Built only in PW4. | reference |
| H-S | Ridge logistic classifier on standardized HRRR features x1 = S10, x2 = ln((S80+0.5)/(S10+0.5)), x3 = TMP 2 m - TMP surface (K, positive = surface inversion) | primary |
| H-W | The same model on x1 only | descriptive |

- **Fit:** ridge lambda = 1 on the slopes, intercept unpenalized and started at logit(ybar). Fitted on CAL9 only.
  - Minimums are R8's: at least 5000 fit rows and 30 event rows, else NOT_FITTED.
- **Threshold:** R8's `choose_threshold`, imported.
- **Missing values:** a row with any feature missing is "no event forecast". It is kept in the scoring, not dropped.
- **Decision:** identical to R8. The precedence is NOT_FITTED, then INCOMPLETE, then INSUFFICIENT_EVENTS (fewer than 8
  events at a lead). After that, H-S is SUPPORTED iff the Bonferroni block-bootstrap lower bound of CSI(H-S) - CSI(B0) is
  > 0 at every lead.
  - Bonferroni over 1 method x 5 leads, so the bound is the 0.5th percentile.
  - 2000 resamples, blocks are station x UTC valid date, seed 20261213.
- **Dimension 1 gate:** reported for B0, H-S and H-W. SUPPORTED does not mean the gate passes.

### The new solver

R9 uses damped Newton with backtracking:

- Each iteration solves `(X'WX + lambda I_slopes) step = gradient`.
- It has converged when max|step| < 1e-8. This is checked before the line search, within 100 iterations.
- Otherwise the step is tried at t = 1, 1/2, 1/4, ..., up to 30 halvings. The first t at which the penalized
  log-likelihood improves is accepted.
- It is NOT_FITTED if no t improves, if the system is singular, or if 100 iterations pass without convergence.

The improvement is computed as a row-by-row difference summed with `math.fsum`. Near the optimum, a real gain of about
1e-13 would be lost to rounding if two totals of about 300 were subtracted, and the line search would stop early.

The penalized likelihood is strictly concave and has a finite maximizer whenever both classes occur, so a damped Newton
that accepts only improving steps converges from logit(ybar).

`test_rare_event_set_where_r8_raises_converges_with_the_r9_solver` builds an R8-like set: 47,000 standardized rows, 49
events (about 0.1%), and events at about +6 sd on x1.

- R8's `fit_logistic` raises "singular system" on it.
- R9's solver converges in about 11 iterations, with max|gradient| < 1e-6.
- It matches an independent reference within 1e-6. The reference is plain Newton from b = 0, halving on the gradient norm.

Another test shows that R9 agrees with R8 to 1e-7 where R8 converges.

## 3. HRRR source and point values

- **Files:** `https://noaa-hrrr-bdp-pds.s3.amazonaws.com/hrrr.YYYYMMDD/conus/hrrr.tHHz.wrfsfcfFF.grib2` and its `.idx`.
- **Messages:** exactly six instantaneous messages, matched on variable, level, step `N hour fcst` and an empty tail.
  Exactly one of each is required. The `max` and `ave` messages and other leads are never used.
  - UGRD:10 m above ground
  - VGRD:10 m above ground
  - UGRD:80 m above ground
  - VGRD:80 m above ground
  - TMP:2 m above ground
  - TMP:surface
- **Size:** 9.27-9.84 MB per (init, lead), from five .idx files across both windows.
- **Fetch:** concurrent byte ranges with a ThreadPoolExecutor of at most 8 workers.
  - It uses Python urllib through R6's `budgeted_fetch`, so the host and budget are checked before every attempt, every
    byte is counted and redirects are refused.
  - A small lock wrapper makes the shared Budget thread-safe.
  - The HRRR host is added to R6's host list only inside the R9 fetch.
- **Decode:** `sector_wind.grib` (ecCodes). All six fields must share one grid, the grid must be 1799 x 1059, the 10 m
  speed must pass the row/column self-check, and every value must be plausible.
- **Point value:** the nearest grid point to the station by great-circle distance, on the ecCodes latitudes and
  longitudes.
  - The index is computed once per grid and cached in the store, with the grid's sha256.
  - A station farther than 3 km from every point fails the pair.
- **Storage:** only the point values are stored, in one object per (init, lead) for all stations. The GRIB bytes are
  discarded.
- **Speeds:** `hypot(u, v)`. HRRR u/v are grid-relative, but a rotation does not change the speed.

One HRRR file serves every station, so the cost does not grow with the number of stations.

## 4. Windows and stations

| Window | Valid dates (night hours 01-08 UTC) | Pairs | Stations | Use |
|---|---|---|---|---|
| CAL9 | 2024-10-07..2025-03-31 | 7040 | frozen 8 (R8's station config) | fit only |
| PW4 | 2025-10-07..2026-02-28 | 5800 (= R8's pw pairs) | up to 8 fresh | scored once |

Training and scoring are on different winters on purpose, so that no synoptic events are shared. There is no H2 step,
and no init or valid time on or after 2026-10-07 is planned. The paths R8 lists as sealed H2 are never read.

**PW4 selection.** R8's select logic (`R8.select_pw3`, imported) is used with salt `WSW-2026-12-12-R9|`.

- R8's presence rule applies, on R8's presence months.
- R8's PW3 stations (`--r8-pw3-stations`, sha256 pinned) are added to the exclusions, with the 25 km buffer:
  RMG, GZH, HEZ, WDR, AYS, LMS, MRC, MMI.
- The selection takes up to 8 stations. If fewer than 8 remain, it keeps the 7 or 6 it reaches. Fewer than 6 is
  NOT_EVALUABLE: the result is posted and nothing is fetched (no CAL9 fetch and no fit either).

## 5. Run order and guards

The ledger steps run in this order:

1. anchor
2. select:pw
3. fetch:cal9:2024-10 .. fetch:cal9:2025-03
4. fit:cal9. The fit sha is posted. If the result is NOT_FITTED, the run stops here.
5. fetch:pw:smoke
6. fetch:pw:2025-10 .. fetch:pw:2026-02
7. rows:pw
8. score:pw

These guards are kept from R8 and adapted:

- Every pw fetch, rows and score needs `--fit-sha`.
- Fit refuses unless all six CAL9 months are COMPLETED.
- Fetch retries: a month with failed pairs exits Refused and can be re-run up to 2 times. After that it completes with a
  write-once `fetch-failures-<month>.json`.
- `--out` must be `wsw-2026-12-12-r9`, with no r6, r7, r7b or r8 run folder among its parents.
- No fetch starts between :36 and :59 UTC.
- The clock may not be earlier than the newest ledger entry. Outputs are write-once, and audit and confirm-result are kept.

**Budget.** The budget is 100 GB per window, with a 95 GB projected-bytes stop.

- Estimates: CAL9 is about 69 GB, PW4 about 80 GB (HRRR plus NBM for B0), and METAR is under 1 GB.
- R6's 60 GB per window does not fit these totals.
- PW4 is projected from the smoke step, using only the smoke pairs that were stored. Smoke follows R8's retry rule: after
  FETCH_RETRIES it completes with a write-once `fetch-failures-smoke.json`, if at least 30 of the 40 pairs are stored.
  Below 30 it refuses. Smoke pairs still missing are left to the 2025-10 month's own retries and to the 1% rule at rows.
- CAL9 has no smoke step. Before each month, it is projected from the measured bytes per stored pair, or from the plan
  estimate until 40 pairs are stored.

## 6. Open doubts

1. **Few CAL9 events.** The 2024-25 cool season at the frozen 8 should have more strong-wind nights than R8's warm-season
   CAL+H1. The count is not known, and the fit may still be NOT_FITTED by the 30-event minimum.
2. **Site transfer.** The classifier is pooled over the frozen 8 and applied at fresh inland stations. A failure can be a
   site artifact.
3. **Nearest point.** The HRRR value is not interpolated. HRRR's 3 km spacing keeps the nearest point within about
   2.1 km of the station, while B0 keeps R8's bilinear NBM blend.
4. **B0 is NBM, the classifier is HRRR.** The comparison is paired on the same rows, but it is a comparison of sources as
   well as of methods. H-W shows how much comes from HRRR's 10 m speed alone.
5. **Lakeside TMP:surface (transfer caveat).** HRRR's TMP:surface is the skin temperature of the grid cell's surface type.
   At a cell that HRRR treats as water, it is the water surface temperature, not a land skin temperature.
   - The frozen 8 CAL9 stations sit beside lakes. Their nearest HRRR point can be a water cell, or a cell whose skin
     temperature is shaped by the lake.
   - At such a point, x3 = TMP 2 m - TMP surface measures the air-water contrast rather than a land surface inversion. In
     the cool season, water is often warmer than the night air, so x3 can be negative even under a land inversion.
   - The PW4 stations are inland ASOS sites, where x3 is the land inversion proxy the method intends.
   - So the x3 coefficient learned at the frozen 8 may not transfer to PW4. A NOT_SUPPORTED can be this artifact, and
     H-S - H-W helps to tell it apart.
   - The protocol is registered and is not changed for this. The nearest-point cache records each station's grid point,
     so the land or water type of those points can be checked after the run without reading any PW4 value.
