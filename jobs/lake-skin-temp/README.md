# lake-skin-temp (research lane, Mac mini / Sector Pulse)

Collects each lake's **night-time surface ("skin") temperature** from NASA's VIIRS daily 1 km night land-surface-temperature
grids. This is the observation side of the Water Temp satellite plan (owner direction, Sector_Ops #51, 2026-11-20: Brain
values come from real observations, not estimates).

- **Research only.** Writes local files and nothing else: no database write, no upload, no customer path. Wiring a reading
  into the Water Temp Brain is a later Swift change plus a knowledge release, after the pre-registered check WT-SAT-1
  (`docs/brains/WATER_TEMP_SAT_1_PREREGISTRATION_DRAFT.md`) passes.
- **Products:** `VNP21A1N` (Suomi NPP), `VJ121A1N` (NOAA-20), `VJ221A1N` (NOAA-21), collection 002, NASA LP DAAC. Each is one
  satellite's night pass per day, so a clear night can give up to three readings per lake.
- **Per lake:** cells whose whole 1 km footprint lies inside the lake outline (`jobs/lake-surface/polygons.geojson.gz`; no mixed
  shore pixel), mandatory QA `00` and cloud flag `00` only, raw LST below the valid floor (150 K) dropped, cells within `--cloud-buffer-px` (default 2) of a cloudy or not-produced cell dropped,
  then the median of what is left if at least `--min-pixels` (default 3) remain. Readings at or below 273.15 K carry
  `possibleIce: true`.
- **Coverage at 1 km:** 313 of the 599 outlined lakes have at least 3 pure-water cells (Guntersville 53, Hartwell 29); 68 have
  1-2; 218 have none (narrow or small lakes). Those need the 375 m swath product (step 2 below) or Landsat.
- **Latency:** the daily grids land about 6-10 days after the night they describe (VJ121A1N for 2026-11-10 was produced
  2026-11-16 and was the newest tile on 2026-11-20). So this lane builds history and the WT-SAT-1 evidence; it is not a
  tonight reading. The near-real-time path is step 2.

## Credentials

The job gets its own Earthdata bearer token every run, so nothing is renewed by hand.

- Pulse passes Michael's Earthdata Login username and password from the Mac mini Keychain (generic password, service
  `sector-earthdata`, account = the username) as `EARTHDATA_USERNAME` / `EARTHDATA_PASSWORD`.
- The job calls `GET https://urs.earthdata.nasa.gov/api/users/tokens` and reuses a token with at least 2 days left; otherwise
  `POST /api/users/token` creates one (Earthdata tokens last 60 days; an account holds at most 2). Basic auth goes only to
  `urs.earthdata.nasa.gov` over HTTPS, and redirects from it are never followed.
- The token lives in memory for the run only. It is sent only to `*.earthdata.nasa.gov` / `*.earthdatacloud.nasa.gov` over
  HTTPS (download redirects are followed by hand, so it never reaches the signed S3 URL), and is never written, logged or
  printed. Pulse also redacts both values from the run logs.
- `EARTHDATA_TOKEN`, if set, overrides all of this (handy for a one-off run).
- Granule search (NASA CMR) is public and gets no credential.

## Run

```bash
pip install -r requirements.txt   # numpy, h5py (wheels)
export EARTHDATA_USERNAME=... EARTHDATA_PASSWORD=...   # Pulse does this from the Keychain (or EARTHDATA_TOKEN=...)
python3 skin_temp.py --out /tmp/skin/out --archive /tmp/skin/archive --cache /tmp/skin/cache               # catch up the last 14 days
python3 skin_temp.py --out /tmp/skin/out --archive /tmp/skin/archive --cache /tmp/skin/cache --date 2026-11-10
python3 skin_temp.py --out /tmp/skin/out --archive /tmp/skin/archive --cache /tmp/skin/cache --search-only  # count granules, no token needed
python3 skin_temp.py --out /tmp/skin/out --archive /tmp/skin/archive --cache /tmp/skin/cache --start 2018-01-01 --end 2018-12-31 --lakes "..."  # backfill (WT-SAT-1 training)
python -m pytest -q                                                                                     # offline tests
```

Output:
- `{archive}/YYYY/YYYY-MM-DD.json`: one file per night, `schema lake-skin-temp-v1`, every lake reading per product
  (`status OK | CLOUDY_OR_SPARSE | NO_WATER_CELLS`, `skinTempK`, `skinTempF`, `iqrK`, `goodCells`, `waterCells`,
  `goodFraction`, `possibleIce`, `viewTimeLocalSolarH`), plus per product `tilesLoaded` / `tilesNeeded` / `complete`
  (and `searchFailed` when the search itself failed). A night is `complete` when every product loaded every needed tile.
  Re-runs skip complete products (no re-download) and merge per product, keeping whichever result loaded more tiles.
- `{out}/lake-skin-temp.json`: the run summary (lakes, days, granule counts, seconds; `stoppedAt` when
  `--stop-at-minute` ended the run, `scratchRemovedAtStart`).

Interrupted runs: a night's archive file is written only after the whole night ran, to a hidden `.part` that is fsynced and
renamed into place, so a kill, timeout or power loss leaves the old file (or none), never a half-written one, and the night is
redone. Each downloading run removes leftover `.part` files and downloads at its start, and empties the cache at its end
(unless `--keep-downloads`). `--stop-at-minute M` downloads only before minute M of the hour the run started (UTC): a run
started later does nothing, and a run reaching M stops before its next night or download without writing the night it was on.

Backfill progress (`--start`/`--end`): the run summary counts, over the whole range, `nights`, `nightsComplete`,
`nightsWithDownloadsLeft` (never tried, a product not yet searched or whose search failed, or granules not yet loaded: the
done signal, finished at 0) and `nightsNeverCompletable` (a product recorded 0 granules in CMR, e.g. VJ221A1N before
2023-02-10). Never-tried nights run before retries. A product that recorded 0 granules on a night before its first CMR date
(`PRODUCT_FIRST_DATE`: VJ121A1N 2018-01-05, VJ221A1N 2023-02-10) is not searched again; a night where every product's
search succeeded is recorded even with no tile, so it is not "never tried". With `--stop-at-minute`, no download starts in
the last 3 minutes. Night files are flushed with F_FULLFSYNC on macOS.

Documentation clarification (not a rule change): for WT-SAT-1, `complete` (and so the fit's `backfillComplete`) is always
false before 2023-02-10, because VJ221A1N has no granules then; such nights are searched once and not again. A night with
some needed tiles missing still gives readings for the lakes whose tiles loaded, from the cells they have (each WT-SAT-1
training lake lies in one tile, so a lake whose tile is missing has no reading from that product that night).

WT-SAT-1 backfill (Sector Pulse job `wt-sat-1-viirs-backfill`, hourly, `--stop-at-minute 35`): the 5 training lakes need
3 tiles (h10v05, h11v05, h13v04), about 5 MB per product per night (public CMR `granule_size`, sampled 2018-2025), so
about 10 MB a night before 2023-02-10 (VJ221A1N starts then) and about 15 MB after: roughly 35 GB over 2018-2025, deleted
after extraction. A CMR search takes about 0.1 s. Disable the job when the summary's `nightsWithDownloadsLeft` is 0.

## Expected run time (estimate, to be measured in the one-week dry run)

- Lake windows: about 70 s of CPU per run for all 599 outlines.
- Downloads: 17 tiles cover every outlined lake. Up to 3 products x 17 tiles per night, each tile file a few tens of MB
  (estimate), so roughly 0.5-1.5 GB per night, deleted after extraction (`--keep-downloads` keeps them).
- The first run catches up 14 nights, so it is the slowest. Allow 30-60 min; later nights are a few minutes.

## Next steps (not in this version)

1. **GOES hourly** (NOAA GOES-18/19 ABI land-surface temperature on AWS open data, no key) for the ~76 lakes large enough
   for its ~2 km pixels: same-day readings.
2. **Near-real-time 375 m swaths** (LANCE `VJ121IMG_NRT`, about 1-2 h after the pass): tonight's reading, and coverage for
   the narrow lakes the 1 km grid can't see. Needs swath geolocation, not the sinusoidal grid used here.
3. **GLERL GLSEA** for the Great Lakes entries, which have no outline here.
4. Feed WT-SAT-1, then (if it passes) the Water Temp Brain.
