# Wind risky-night flag: 30-day live log scored (2027-01-01)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine. Mac mini helper run.

- **Direction:** owner approval 2026-11-14 (Sector_Ops #51, comment 6882501008), step 2: a 30-day live shadow of the flag against NBM v5.0, to confirm that 0.15 carries over.
- **Result:** PASS on all three marks. The flag (NBM's chance of 15 mph or more is at least 0.15 while NBM says under 15 mph, at night) caught 35.6% of the windy rows NBM missed (mark 30%), flagged rows were windy 13.7 times as often as unflagged ones (mark 3), and it flagged 3.9% of rows (mark at most 20%).
- **How firm:** 393 windy rows at 85 stations, from 124 forecast cycles between 2026-11-15 and 2026-12-19 (16 of 140 were lost to a Mac mini outage). 93.5% of the night rows had a wind report. Resampling whole nights gives a 95% interval of 27% to 44% caught, so the true rate could be under the mark. One windy hour can count at up to three lead times (6, 12 and 18 h): the 393 rows are 247 distinct station-hours.
- **Limits:** 86% of flagged rows were not windy. Airport sensors, not wind on the water. One late autumn, at the same stations as the November test, and weaker than that test's result on NBM v5.0 (46.3% caught, 32.7 times). Why was not investigated.
- **Registered before reading:** plan `WIND-PW15-LIVE-2026-12-20`, sha256 `0f0a01ac9b344ba933ca0fe20a7d637c66fd3b9815d425c270198e10d4bfb28e`, recorded in #51 comment 7879564363 on 2026-12-20. Scored once (the first download attempt timed out before any result and was resumed), after the H2 seal ended at 2027-01-01T00:00Z. Anchor 8269798256, start 8269931839, result 8269939684. The ledger audit has no findings, and a separate recount gives the same counts.
- **Source read:** IEM ASOS/AWOS airport reports (public). The runner was unmodified; a launcher replaced its User-Agent header with a generic one.
- **Unchanged:** code, settings, scores, validation status, Firebase and everything users see. The flag stays off. Its only runtime code here is the recorder (`brains/wind/runtime/sector_wind/pw15.py`), behind `WIND_PW15_SHADOW`.
- **Data kept:** research home `wind-brain/research/pw15-live-shadow-2026-12-20/`; closeout `wind-brain/closeouts/2027-01-01-pw15-live-shadow-result.md`.
- **Owner decisions:** whether to build and switch on the flag (customer-visible), and whether the H2 seal covered every station or only the 8 home-lake stations (open since 2026-12-20).
