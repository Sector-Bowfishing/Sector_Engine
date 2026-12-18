# Mac mini request: lake gauge census run 2 (LGC-2026-12-18.1)

> **BLOCKED: do not anchor or run.** Run 1 logged 120 WaterServices 404s as errors (Sector_Engine #327, F4), although its code already accepted a 404 that says
> "No sites found matching all criteria". So the real "nothing here" answer probably reads differently, and under these rules nearly every state would end
> `GAVE_UP`. Needed first: the exact body of one such answer (step 0). Then the marker, the `usgsEmpty` rule, a test with the real body and an
> empty-area control are corrected here, and the rules get a new sha256 before anything is anchored.

0. From run 1's `census-run-1/requests.jsonl`, take one `waterservices.usgs.gov/nwis/site/` URL that answered 404. Fetch it once, with the same user agent, and post the status, the
   `Content-Type` and `Content-Encoding` headers, the first 500 characters of the body, and its size and sha256 next to the ones run 1 logged. It is metadata only, on a path robots.txt allows.

Read-only, metadata only. Approvals: Sector_Ops #51, Owner approvals of 2026-12-16 (comment 7787510262) and 2026-12-17 (comment 7823195955).
Not before 2026-12-18T12:00Z, and only from a commit of main that contains this file.

**Do not change** bindings, accepted lists, the Lake knowledge release, scores, RTDB, buckets, Pulse jobs or schedules. Do not read or judge any
level value. Create no cloud jobs. Never put an "Owner" header on the #51 records, never edit or delete them, never post one twice.

Use a checkout (or worktree) that nobody else will switch or pull during the run, with `CORTEX_HOME` set. Let `T` be
`python3 -u tools/research/lake_gauge_census_by_state.py`.

1. **Check run 1's errors first, before the anchor.** In run 1's `census-run-1/census.json`, list the `errors` by `stage`, and for stage `cwms-locations` by
   `office`. If a CWMS office failed on every try, stop and report it: run 2 marks every lake incomplete while an office is down, so no state
   could end `DONE`, and the rules would need a new id first. The same goes for any other stage that failed on every try. Ignore errors that say `request budget … exhausted`:
   a stage with only those was never tested, so report it as untested.
2. `T verify` must print sha256 `7cb2b43a17fe6d2228cb62019cfdb8a0ff2e29448daab266b211a9c78f1dc2d3`.
3. `T anchor`. Post the printed `Run anchor:` text unchanged on #51.
4. `T controls`, started the way step 5 describes (it can take over an hour, and stopping it finishes this rules id). Exit 0: go on. Exit 3: it tried three times, 30 minutes apart, and a USGS or CWMS control was not found. Report `controls-failed-*.json` and the
   statuses in `controls-requests-*.jsonl`, and stop: this rules id is finished.
5. `T census`, in one process that survives a closed terminal and a sleeping Mac (for example `nohup caffeinate -i ...` with the log in a file). It prints the
   `Run start:` text and waits up to 6 hours: post it unchanged (it is also in `census-run-1-records/run-start.txt`). Nothing is fetched until it is listed.
   - Expected: about 10,000 requests at one per second per host, so several hours. Each pass that leaves a state unfinished is followed by another 30 minutes later.
   - **Do not stop it.** Once `Run start:` is posted, a census that stops for any reason cannot be started again: this rules id is finished. Report the error and `T audit`.
6. Post the printed `Run result:` text unchanged, then `T confirm-result`, then `T audit`: `findings` must be empty.
7. Register `gauge-census/LGC-2026-12-18.1/` and `_ledgers/LGC-2026-12-18.1.*` in the research manifest (`cache/` is DISPOSABLE) and write the closeout.

**Report on #51, under 15 lines:** states by status, and each state that is not `DONE`; lakes in `DONE` states of 648; the BINDING counts; the independence tiers and
v3-eligible lakes; errors by stage and incompleteness codes; requests and passes; sha256 of `combined.summary.json`; links to the three records.

Only rows of `DONE` states are results. `0` v3-eligible lakes is a possible and valid result: do not change a rule and run again.

**After it:** the lakes' second gauges go to the Lake operator-truth v3b steps (its section 9, steps 3 to 5), and the BINDING shortlist to a separate binding review.
Nothing here accepts a binding.
