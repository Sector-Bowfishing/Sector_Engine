# Mac mini request: lake gauge census run 3, USGS only (LGC-2026-12-19.1)

Read-only, metadata only. Approvals: Sector_Ops #51, Owner approvals of 2026-12-16 (comment 7787510262) and 2026-12-19 (comment 7858644796, item 3).
Not before 2026-12-19T06:00Z, and only from a commit of main that contains this file.

**Do not change** bindings, accepted lists, the Lake knowledge release, scores, RTDB, buckets, Pulse jobs or schedules. Do not read or judge any
level value. Create no cloud jobs. Never put an "Owner" header on the #51 records, never edit or delete them, never post one twice.

Hosts contacted: `waterservices.usgs.gov` and Sector's own public Lake Registry (`storage.googleapis.com`). CWMS, RISE and the new USGS service
(`api.waterdata.usgs.gov`) are never contacted, robots.txt included.

Use a checkout (or worktree) that nobody else will switch or pull during the run, with `CORTEX_HOME` set. Let `T` be
`python3 -u tools/research/lake_gauge_census_by_state.py`.

1. `T verify` must print sha256 `b5b495b0f81355f53173efc9246f5d6f3db1e1b00fbbf8defe748efae3bc2c54`.
2. `T anchor`. Post the printed `Run anchor:` text unchanged on #51.
3. `T controls`, started the way step 4 describes (stopping it finishes this rules id). Exit 0: go on. Exit 3: it tried three times, 30 minutes apart, and a USGS control or
   one of the USGS request checks failed. Report `controls-failed-*.json` and the statuses in `controls-requests-*.jsonl`, and stop: this rules id is finished.
4. `T census`, in one process that survives a closed terminal and a sleeping Mac (for example `nohup caffeinate -i ...` with the log in a file). It prints the
   `Run start:` text and waits up to 6 hours: post it unchanged (it is also in `census-run-1-records/run-start.txt`). Nothing is fetched until it is listed.
   - Expected: about 1,500 requests at one per second per host, so under an hour if USGS is healthy. Each pass that leaves a state unfinished is followed by another 30
     minutes later. If USGS never answers for some state, the run keeps retrying for one to three days and then reports that state as not done. A long wait is not a hang.
   - **Do not stop it.** Once `Run start:` is posted, a census that stops for any reason cannot be started again: this rules id is finished. Report the error and `T audit`.
5. Post the printed `Run result:` text unchanged, then `T confirm-result`, then `T audit`: `findings` must be empty.
6. Register `gauge-census/LGC-2026-12-19.1/` and `_ledgers/LGC-2026-12-19.1.*` in the research manifest (`cache/` is DISPOSABLE) and write the closeout.

**Report on #51, under 15 lines:** states by status, and each state that is not `DONE`; lakes in `DONE` states of 648; the BINDING counts; the independence tiers;
errors by stage and incompleteness codes; requests and passes; sha256 of `combined.summary.json`; links to the three records; and how many lakes have no USGS
candidate here but an ON_LAKE gauge in the #327 table (a USGS fault during the run could look like "no gauge").

Only rows of `DONE` states are results. Every lake carries `PROVIDER_DISABLED` (CWMS and RISE), so `noCandidate` is always 0: read `incomplete` as "USGS searched, nothing
shortlisted; other agencies not searched", never as "no gauge exists". Do not change a rule and run again.

**After it:** the BINDING shortlist goes to a separate binding review. Nothing here accepts a binding, and nothing here feeds the Lake operator-truth v3b steps.
