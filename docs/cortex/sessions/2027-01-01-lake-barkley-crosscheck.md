# Lake Barkley: 30-day level log scored (2027-01-01)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine. Mac mini helper run.

- **Direction:** owner approval 2026-11-11 (Sector_Ops #51, comment 6809866530), decision 4: a 30-day log of Barkley's live level next to the Army Corps' gauge. `jobs/lake-level-crosscheck` recorded it until 2026-12-12T00:00Z. No result had been posted.
- **Question:** `WaterLevelService.reservoirs` shows the Kentucky Lake pool (NWPS `KYDK2`) for Lake Barkley. Does it match Barkley Dam's own gauge (USACE `BAHK2`)?
- **Result:** AGREES. All 29 matched days (2026-11-11 to 2026-12-11) were within 0.25 ft; the mark is 95%. Kentucky read 0.10 ft lower on average, and the largest daily difference was 0.185 ft.
- **Limits:** one late autumn. The LK-NOW-1 bar asks for 365 days, and the 365 days to 2026-11-10 (362 matched) gave 93.4%, a narrow miss with July the weak month. Barkley therefore stays UNVERIFIED. The Army Corps gauge had no readings on 2026-12-04 and 12-05.
- **Registered before reading:** protocol `LAKE-BARKLEY-XC-2027-01-01`, sha256 `3708faa0142dae971568d1818a12c1ddd7c960f4358cd7c126b28085a2a81e43`. From this log, only the number of readings per day had been looked at before it was written. The protocol lists what was already known: the earlier 365-day result, and single readings from 2026-11-22. It also added a minimum of 25 matched days, which is not in LK-NOW-1 and had no effect. Scored once: anchor 8275654741, start 8275657749, result 8275660508. The ledger audit has no findings, and a separate recount gives the same numbers.
- **Scope:** this is about the older `WaterLevelService` route. The Lake Brain already reads Barkley's own gauge (`reviewed-lake-bindings-v1.json`).
- **Unchanged:** code, settings, scores, validation status, Firebase and everything users see.
- **Data kept:** research home `lake-brain/research/barkley-crosscheck-2027-01-01/`; closeout `lake-brain/closeouts/2027-01-01-barkley-crosscheck.md` (closeout check: 0 findings). The home-wide `research-check` exits 4 on older items; none names this one.
- **Owner decision:** whether `WaterLevelService` should show Barkley's own gauge instead of Kentucky's (possibly customer-visible).
