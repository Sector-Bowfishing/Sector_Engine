# R7b mini request (draft): WSW-2026-12-12-R7b, recovery of WSW-2026-12-11-R7

Protocol: `docs/brains/wind-strong-wind/WSW-2026-12-12-R7b.protocol.json`
sha256 `7f1476b87edcd61681d1fe8bead5f3377ceaf6f90b0931d137e6baf932ced67a`. Runner: `tools/research/wind_gust_direction_flag_r7b.py`
(it imports R7's runner, which stays unchanged). Labels: INTERNAL_EXPERIMENTAL, NOT_FOR_CUSTOMERS. No H2 step.

Why: R7's fit:cal_h1 refused (ABORTED_BEFORE_RESULT, #51 start comment 7643352624) because init 2026-09-29 12Z was incomplete
at four lakes. Its fit inputs are bound and its Sep fetch is COMPLETED, so R7 can never fit. No result exists and no PW2 value was read.

Precondition: a #51 human review records R7b (this sha256) as R7's revised protocol (oneShot rule), before the anchor. Its comment id
(`HR`, digits) is required by `anchor` and `adopt` (`--human-review-comment-id $HR`); adopt records it in adopt.json and its ledger args.

On the Mac mini (`R=/Volumes/DevSSD/Research/SectorResearch/wind-brain`, `OUT=$R/wsw-2026-12-12-r7b`;
`P=tools/research/wind_gust_direction_flag_r7b.py`). Start every fetch between :00 and :35 UTC.

1. `python $P verify`
2. `python $P anchor --human-review-comment-id $HR`. Post the pending anchor text once on Sector_Ops #51.
3. `python $P adopt --out $OUT --human-review-comment-id $HR`. This is a result step: post its Run start, then its Run result, once each. It checks R7's ledger
   (whole hash chain and head file, ends at the pinned seq 26 entry 21526b27… so it has not grown, the counted select:pw entry,
   all six CAL months COMPLETED, no fit/rows/score result, no pw fetch), checks the pins on
   pw2-stations.json and on R7's nbm/ and metar/ trees, and copies both into $OUT. R7's files are never written.
4. `python $P fetch --window cal_h1 --month repair --out $OUT`. Before the first run the copied store must still equal adopt's recorded trees. Re-downloads only missing or incomplete cycles
   and observation days.
   If cycles still fail, the run aborts so it can be resumed: re-run the same command (at most 2 re-runs). The third run completes and
   writes `cal_h1/fetch-failures-repair.json` once.
5. `python $P fit --out $OUT`. It refuses before binding unless adopt is counted and the repair is COMPLETED. It also computes R7's accounting
   of the store first and refuses, without spending the fit key, if any cycle is missing or incomplete or a truth gap exists. Post the Run start and Run result, and post the fit sha256 on #51.
6. `python $P fetch --window pw --month smoke --out $OUT --fit-sha <fit>`. It stops if the projection is over 55 GB.
7. `python $P fetch --window pw --month 2025-01 ... 2025-05 --out $OUT --fit-sha <fit>`, one month per run. Each month follows the
   same retry rule as step 4.
8. `python $P rows --window pw --out $OUT --fit-sha <fit>`, then `python $P score --window pw --out $OUT --fit-sha <fit>`.
   Post each Run start and Run result once. Use `confirm-result --step S --window W` if a confirmation is late.
9. `python $P audit`.

Nothing is admitted to any score. Any change to a score or to evidence goes through refresh_wind_score.py (HELD) and Michael.
