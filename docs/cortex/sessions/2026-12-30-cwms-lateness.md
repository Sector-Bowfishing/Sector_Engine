# Army Corps dam-release lateness check (2026-12-30)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine

- **Direction:** Michael, chat, 2026-12-30 20:02Z: run the check from this session; post the plan and pass marks first; nothing goes to Firebase. Recorded on Sector_Ops #51, comment 8233104889.
- **Result:** NOT_SUPPORTED for hourly (2 of 19) and daily (5 of 10) records. After scoring, re-entered values were found to hide the true arrival time of many records. That can't change the hourly verdict; it might have changed the daily one. See `docs/brains/lake/cwms-lateness-2026-12-30/REPORT.md`.
- **Registered before reading:** Sector_Ops #51 comment 8233105344, with file hashes. Plan and tool unchanged since. Scored once.
- **Source read:** CWMS `/cwms-data/timeseries` only (allowed by its robots.txt). 150 requests, 0 errors.
- **Added after scoring:** `tools/research/cwms_lateness_after.py`, exploratory and offline.
- **Unchanged:** Lake's code, scores, validation status, Firebase and everything users see. LB-09 stays NOT_VALIDATED. Generation stays parked.
- **Data kept:** research home `lake-brain/research/cwms-lateness-2026-12-30/`; closeout `lake-brain/closeouts/2026-12-30-cwms-lateness.md`.
