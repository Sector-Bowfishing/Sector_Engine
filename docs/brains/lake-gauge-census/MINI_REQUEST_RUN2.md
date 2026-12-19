# Mac mini request: lake gauge census run 2 (LGC-2026-12-18.1)

> **Finished: do not run.** `controls` exited 3 on 2026-12-18 and this rules id is closed (Sector_Ops #51 comment 7841412935).

> Steps 0 and 1 were done on 2026-12-18 ([result](https://github.com/Sector-Bowfishing/Sector_Engine/pull/334#issuecomment-7830229118)). Start at step 2.

Read-only, metadata only. Approvals: Sector_Ops #51, Owner approvals of 2026-12-16 (comment 7787510262) and 2026-12-17 (comment 7823195955).
Not before 2026-12-18T12:00Z, and only from a commit of main that contains this file.

**Do not change** bindings, accepted lists, the Lake knowledge release, scores, RTDB, buckets, Pulse jobs or schedules. Do not read or judge any
level value. Create no cloud jobs. Never put an "Owner" header on the #51 records, never edit or delete them, never post one twice.

Use a checkout (or worktree) that nobody else will switch or pull during the run, with `CORTEX_HOME` set. Let `T` be
`python3 -u tools/research/lake_gauge_census_by_state.py`.

1. Done. USGS's empty answer is a 404 with no body: the rules and the tool now say so, and `controls` checks it. No CWMS office and no other stage
   failed on every try in run 1. The `usgs-iv` and `bound-usgs-coords` requests were never sent in run 1; `controls` tries them too.
2. `T verify` must print sha256 `62afe76ae11cf2ed93c18b97c4c547330055592b48405d4c5005f20962148ffc`.
3. `T anchor`. Post the printed `Run anchor:` text unchanged on #51.
4. `T controls`, started the way step 5 describes (it can take over an hour, and stopping it finishes this rules id). Exit 0: go on. Exit 3: it tried three times, 30 minutes apart, and a USGS or CWMS control was not found, or one of the USGS request checks failed. Report `controls-failed-*.json` and the
   statuses in `controls-requests-*.jsonl`, and stop: this rules id is finished.
5. `T census`, in one process that survives a closed terminal and a sleeping Mac (for example `nohup caffeinate -i ...` with the log in a file). It prints the
   `Run start:` text and waits up to 6 hours: post it unchanged (it is also in `census-run-1-records/run-start.txt`). Nothing is fetched until it is listed.
   - Expected: about 10,000 requests at one per second per host, so several hours. Each pass that leaves a state unfinished is followed by another 30 minutes later.
   - **Do not stop it.** Once `Run start:` is posted, a census that stops for any reason cannot be started again: this rules id is finished. Report the error and `T audit`.
6. Post the printed `Run result:` text unchanged, then `T confirm-result`, then `T audit`: `findings` must be empty.
7. Register `gauge-census/LGC-2026-12-18.1/` and `_ledgers/LGC-2026-12-18.1.*` in the research manifest (`cache/` is DISPOSABLE) and write the closeout.

**Report on #51, under 15 lines:** states by status, and each state that is not `DONE`; lakes in `DONE` states of 648; the BINDING counts; the independence tiers and
v3-eligible lakes; errors by stage and incompleteness codes; requests and passes; sha256 of `combined.summary.json`; links to the three records; and how many lakes have no USGS candidate here but an ON_LAKE gauge in the #327 table (a USGS fault during the run could look like "no gauge").

Only rows of `DONE` states are results. `0` v3-eligible lakes is a possible and valid result: do not change a rule and run again.

**After it:** the lakes' second gauges go to the Lake operator-truth v3b steps (its section 9, steps 3 to 5), and the BINDING shortlist to a separate binding review.
Nothing here accepts a binding.
