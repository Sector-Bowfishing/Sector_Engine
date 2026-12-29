# 2026-12-29: Overnight run — archive copies, Mac mini trim, Wind's first turns

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine
Request: Michael, chat, 2026-12-29 ~00:43 CT. Approvals: Sector_Ops #51 comments 8173827447 (items 1, 2, 5, 6), 8175806592, 8177025633. Start note: 8177089375.
Nothing was deployed, no switch was changed, and no IAM, score, rubric, validation status or knowledge release changed.

## Merged
#409 was merged at 06:22Z by the Mac mini helper, just before this run started. This run merged the other three.

| PR | What | State after merge |
|---|---|---|
| #409 (`ee75d97f`) | Fish once a day in the hourly cloud job; Fish on the watchdog list | Off until the owner deploys and switches it on |
| #413 (`bda45939`) | `/conditions` can carry `sectorIntelligence` and `fish` | Both switches off; no writer exists, so even on they'd add nothing |
| #412 (`ce498af2`) | Vegetation test plan VEG-AWAY-1 and scorer | Not run |
| #414 (`562cd0d6`) | Depth test plan DEPTH-DATED-IMAGE-2, downloader and scorer | Not run, nothing downloaded |

## Learn-then-trim (approval item 5)
- **Copied to `gs://sector-research-backup`, create-only, and matched by name, size and MD5:** 44,837 files, 0 missing, 0 different.
  - `shared/mac-mini-internal-2026-12-29/transfer`: 7,218 files, 4,798,047,287 bytes
  - `shared/mac-mini-internal-2026-12-29/job-data`: 24,745 files, 1,014,936,561 bytes
  - `wind-brain/pulse-wind-bakeoff-2026-12-29/internal`: 12,874 files, 13,350,493,332 bytes
- **Then removed from the internal disk:** the same files. Each was hashed (SHA-256) again just before its own removal and had to equal the verified list. Free space went from 48.7 to 66.6 GiB.
- **Not copied, hashed or removed:** internal `job-data/wind-hourly` (8,796 files) and `job-data/wind-shadow` (4,164 files), and their SSD copies. They may hold sealed H2 forecasts. Not before 2027-01-01.
- **Wind raw station readings (MADIS) on the SSD:** 3,560 files, 7,045,089,084 bytes, dated 2026-10-12 to 12-14, removed the same way. Each had a matching verified copy in the bucket.
  - **Coverage check:** 309,708 tracked wind values in raw. 9,863 had no exact match in the collector's `observations/` files: 3,092 are repeats of a report that was kept, 248 have another value kept for the same station and time, and 6,523 are absent.
  - **Three days kept raw** because nearly all the absent values are there: 10-23, 11-08 and 12-08.
  - **Not in `observations/`:** 15.1 million wind values from 1,266 stations no test tracks, and non-wind readings, counted over all 3,728 raw files. For the 3,560 removed files these are now only in the bucket.
- **Not trimmed:** Wind's older forecast raw (`noaa`, `open-meteo`, `rrfs`, early date folders, about 3.5 GB). Checking its coverage would open sealed forecasts.
- **This was one trim.** Nothing repeats the 14-day window yet.
- **Records:** hash lists, coverage results and removal logs are in `/Volumes/DevSSD/Research/helper-state/trim-2026-12-29/`. The bucket has copies under `shared/mac-mini-internal-2026-12-29/_records/`, except the two TVA lists.

## TVA archive (approval item 6)
15,083 local files were copied to `gs://sector-water-temp-archive/water-temp` without overwriting: 1,720 objects before, 16,803 after, all 15,083 matched by MD5. The five daily files for 2026-12-29 were still growing and were left out.

Pulse's write access is an owner step, on Sector_Ops #51. Access alone changes nothing: the Pulse jobs need a catalog change before they write there.

## Wind is on but has not run
- **What happened:** Wind was due in the 06:50Z, 07:50Z, 08:50Z and 09:50Z cycles. Each time the Orchestrator could not write Wind's lease, so Wind never ran. No lease, run or artifact exists.
- **Cause and fix:** a missing cloud permission. The details and the owner's command are on Sector_Ops #51.
- **Effect:** none on other Brains. Each failed turn leaves one small grant record. These count toward Wind's daily run limit and loosen the watchdog's "more artifacts than grants" check by the same number, so the fix should not wait for days.
- **Wind was left on.** The owner did not give this session an identity for the execution control.
- **Wind's saved archive on the Mac mini** was last topped up at 03:07Z. The first run after the fix starts with that gap.

## Lake is slow
`lake-central` took 5 to 11 minutes until 2026-12-29 00:55Z, then 16 to 60. It timed out at 60 minutes at 05:55Z and 08:55Z. **Correction (same day):** this section first blamed `hadsDaily` and its waits after a 429, and said the process had no open connection. Both were wrong: `lsof` could not see the job's connections. A connection trace of a live run showed no traffic to the HADS archive. It showed requests to the USACE CWMS API going unanswered: one of its addresses closed the connection after 2-3 s with no data, the other stayed silent until the 20 s timeout. A CWMS request is tried three times (about 66 s), a run makes about 190 to 320 of them, and nothing limited the total. See `2026-12-29-lake-cwms-outage.md`. A timeout is retried up to four times and does not count toward Pulse's hand-off stop. Lake levels refresh every few hours instead of hourly while this lasts. Nothing was changed.
