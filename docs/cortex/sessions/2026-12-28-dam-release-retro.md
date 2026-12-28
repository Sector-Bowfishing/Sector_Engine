# Dam releases for Lake: past-data test of permitted sources (2026-12-28)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

- **Direction:** Michael, chat, 2026-12-28 UTC: fold Generation into Lake, and test permitted dam-release sources on past data.
- **Result:** NOT_SUPPORTED. 7 of 12 scorable dams passed (mark 80%). Independent review found a date-label flaw that failed Wappapello; corrected, it is 8 of 12, still under the mark. See `docs/brains/lake/dam-release-retro-2026-12-28/REPORT.md`.
- **Registered before reading:** Sector_Ops #51 comments 8135311206 (plan) and 8135467169 (amendment 1, request format only).
- **Sources read:** USGS WaterServices and its archive host (no robots.txt: HTTP 404), and CWMS `/cwms-data/timeseries` (allowed by its robots.txt). 157 requests, 0 errors in the counted fetch. The first fetch failed on request format and was stopped; its one saved file was reused unopened.
- **Unchanged:** Lake's code, scores, validation status, Firebase and everything users see. LB-09 stays NOT_VALIDATED.
- **Generation:** stays parked. The fold itself (moving ownership and code to Lake) is not done here.
- **Data kept:** research home `lake-brain/research/dam-release-retro-2026-12-28/`; closeout `lake-brain/closeouts/2026-12-28-dam-release-retro.md`.
