# Wind: would a wider risky-night flag work? (2027-01-01)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine. Mac mini helper run.

- **Direction:** owner request 2027-01-01 (Sector_Ops #51, comment 8275940703), row 7. Start note: comment 8284026239.
- **Scope:** a comparison on data already scored, plus a draft test plan. It validates nothing.
- **Question:** does the forecast's own chance of 15 mph (flag at 5% or more) beat a plain forecast-speed cut-off that flags the same share of hours? Whole nights were resampled.
- **Result:** in last autumn's live log (NBM v5.0, Nov 15-Dec 19) no difference was found: +0.2 points of capture (95% interval -2.4 to +3.6). In the other data it did better: +2.8 (2.1 to 3.5) in older cold seasons (pooled), +7.6 (5.7 to 9.6) in older warm seasons (pooled) and +11.1 (8.2 to 14.1) in May-October 2026 on v5.0.
- **Live log, capture and share flagged (counting only night forecasts under 15 mph, one per station, run and lead):** current rule (15%) 36% and 4%; 5% rule 82% and 14%; forecast of 10 mph or more 82% and 13%. About 9 in 100 hours flagged by either wider rule turned out windy.
- **Correction:** the start note said the simple rule did just as well in the cold season. That holds for the live log only.
- **Blocked:** the fresh-station test did not run. The Iowa State archive answered 403 to the station-listing request, and the session's permissions denied the follow-up check. The cause of the 403 is unknown. No station was chosen, and no test forecast or wind report was fetched. The plan is a draft, not locked.
- **Review:** a separate agent wrote its own version: every point figure matched and no bug changes a result. It found faults in the draft plan (seven used stations not excluded, nights already read, too few nights to separate the two flags, gaps in the recommendation rule). The draft now covers them, and the test is moved to March 2027 with 75 nights. A second review found three wording faults, now fixed as it asked.
- **Unchanged:** code, settings, scores, rubrics, validation status, readiness boxes, Firebase and everything users see. The comparison used no home-lake (H2) data. The reviewer opened the already exposed H2 summary for Dec 21-28 while checking which nights had been read; no figure was used or repeated.
- **Data kept (private):** research home `wind-brain/research/wider-flag-2027-01-01/`; closeout `wind-brain/closeouts/2027-01-01-wider-flag-dev.md`.
- **Waiting on Michael:** access to `mesonet.agron.iastate.edu` for the helper's scheduled session.
