# WSW-2026-12-12-R10: design note

Labels: INTERNAL_EXPERIMENTAL, NOT_FOR_CUSTOMERS. Drafted 2026-12-12 by an implementing subagent of the Mac mini session.
Nothing has run. No HRRR value in either window, and no observation at any PW5 candidate, has been read.

- Protocol: `WSW-2026-12-12-R10.protocol.json`. Its sha256 is in the `.sha256` sidecar and is pinned in the runner.
- Runner: `tools/research/wind_strong_night_r10.py`. It reuses R9's runner by import, and R8's and R6's through R9. None
  of the three is modified.
- Tests: `tools/research/tests/test_wind_strong_night_r10.py`.

## 1. Why R10 exists

R9 stalled before its fit (Sector_Ops #51 comment 7651475040):

- R9 was anchored and select:pw was counted (PW4 = AGS, JAN, ALX, CKM, RVJ, 2J5, MGM, PRN).
- All six CAL9 months completed.
- cal9-check then found 21.3% of the CAL9 rows with no observation:

| Station | Rows missing (of 7040) | Where |
|---|---|---|
| 8A1 | 7040 | all six months; IEM archive_begin is 2025-08-13 |
| 15M | 3380 | December 2024 to February 2025 |
| 9A4 | 1135 | mostly October 2024 |
| the other five | 15 to 185 each | scattered |

The fit never began, so R9 has no outcome and no PW4 value was read. The root cause is that R9's training stations (the
frozen 8) were never put through the presence rule. R8 applied that rule only to scored stations.

R10 is a **new protocol, not a recovery of R9**. R9's PW4 stations stay unread and unused. R8's NOT_FITTED
(#51 7647270834) stands.

## 2. What changes, and what does not

R10 is R9's method unchanged:

- the same features, damped Newton solver, ridge penalty and threshold rule;
- the same decision precedence, leads, night hours and windows;
- the same budget, guards, retry rule, smoke floor, cal-check and confirmation guards.

The bootstrap seed is new (20261214). Everything above is called from R9's code (`R9.fit_model`, `R9.fit_from_rows`,
`R9.score`, `R9.do_fetch`, `R9.build_rows`, `R9.smoke_document`, `R9.guard_smoke`, `R9.guard_pw_fetched`, ...).

There are two changes.

### 2.1 select:cal: presence-checked training stations

This is a counted, metadata-only result step. It runs after the anchor and before select:pw and any fetch.

- **Candidates:** the frozen 8 (lakes.json coordinates) and R6's 8 PW stations (coordinates from R6's sha256-pinned
  `pw-stations.json`).
  - R6 already read those stations' 2025-01..05 observations. R10 uses them only for training, on 2024-10..2025-03,
    and never scores them.
  - R7's PW2 stations are never candidates, because R7b may still score them. R9's PW4 stations are never candidates
    either. A candidate list holding one of them is refused.
- **Presence rule:** R8's rule in EVERY CAL month 2024-10..2025-03. A candidate passes only if:
  - its id is in exactly one of the IEM AL/TN/MS/GA_ASOS listings;
  - IEM archive_begin is on or before 2024-10-07;
  - it is online, with archive_end null;
  - it has the METAR_RESET_MINUTE and GHCNH_ID attributes;
  - its GHCNh count is at least 24 x the days in each month.
- **Selection:** keep every candidate that passes, with no ranking and no cap.
  - Fewer than 5 is NOT_EVALUABLE: the result is counted and posted, and nothing is fetched.
  - Every failure is recorded with its reason.
- **Output:** `cal/cal-stations.json`. Its sha256 is the counted output.
  - The fetch and rows configuration contains stations only. CAL has no NBM, so there is no carrier box.

### 2.2 select:pw: fresh scored stations (PW5)

select:pw runs after select:cal, and only when select:cal is SELECTED and its "Run result:" is confirmed.

- It uses R9's select (`R9.select_pw4`: R8's presence rule and R6's ranking walk 8 -> 7 -> 6) with R10's salt.
- Its exclusions are everything R9 excluded, plus:
  - R9's PW4 stations, from R9's counted `pw4-stations.json` pinned by sha256;
  - the R10 CAL stations.

  Each exclusion carries the 25 km buffer.
- The runner re-checks every chosen station against the R10 salt and every excluded id. Fewer than 6 stations is
  NOT_EVALUABLE.
- **Output:** `pw/pw5-stations.json`.

## 3. Run order

anchor -> select:cal -> select:pw -> fetch:cal:2024-10..2025-03 -> cal-check (no ledger) -> fit:cal ->
fetch:pw:smoke -> fetch:pw:2025-10..2026-02 -> rows:pw -> score:pw.

- Every fetch, fit, rows and score needs both selects counted SELECTED.
- Every pw step also needs:
  - the confirmed results of select:cal, select:pw and fit:cal;
  - `--fit-sha` equal to the counted fit.
- fit refuses before it begins (no bind, no ledger entry) if:
  - any of the six CAL months is not COMPLETED; or
  - the CAL completeness check finds a gap.
- rows needs every fetch:pw key COMPLETED and none open. score needs rows:pw confirmed.
- `--out` must end in `wsw-2026-12-12-r10`, and no r6/r7/r7b/r8/r9 run folder may appear among its path components.

CLI (CORTEX_HOME set, from the Engine checkout):

```
R=tools/research/wind_strong_night_r10.py; O=<research root>/wsw-2026-12-12-r10
python $R verify
python $R anchor                                   # post once on #51
python $R select --window cal --out $O --r6-pw-stations <r6>/pw/pw-stations.json
python $R select --window pw  --out $O --r6-pw-stations <r6>/pw/pw-stations.json --r7-pw2-stations <r7>/pw/pw2-stations.json \
                 --r8-pw3-stations <r8>/pw/pw3-stations.json --r9-pw4-stations <r9>/pw/pw4-stations.json \
                 --w-now-3-stations <w-now-3>/out/stations.csv
python $R fetch --window cal --month 2024-10 --out $O        # ... through 2025-03, one month at a time, :00-:35 UTC
python $R cal-check --out $O                                 # exit 0 = no gap; 3 = gap (stop and report)
python $R fit --out $O
python $R fetch --window pw --month smoke --out $O --fit-sha <fit sha>   # then 2025-10 .. 2026-02
python $R rows  --window pw --out $O --fit-sha <fit sha>
python $R score --window pw --out $O --fit-sha <fit sha>
python $R confirm-result --step <step> --window <cal|pw>     # when a result is posted but not yet confirmed
```

## 4. Implementation choices (reversible, stated here)

- **Folder names.** The CAL store is `<out>/cal9/store`. R9's `do_fetch`, reused unchanged, names the store after R9's
  window id for the same pairs. Every other CAL file is under `<out>/cal/`.
- **Running R9 code under R10's names.** R9's code reads a few module names when it is called. R10 sets them only for
  the duration of each call, then restores them; this is R8's own pattern for reusing R6.
  - `R9.PROTOCOL_ID` during fetch, so stored objects carry producer R10.
  - `R9.PW_SALT` during select:pw.
  - `R9.bootstrap` (R10's seed) and `R9.WINDOW_LABEL` during score.
  - `R8.PRESENCE_MONTHS` (the CAL months) during select:cal.

  Tests check that each one is restored.
- **Separate select budgets.** Each select step fetches its own metadata (about 93 MB for the GHCNh inventory). Each has
  its own 200 MB budget file.
- **No inventory-lag check for CAL.** Its months are long past, and a missing inventory row fails the station.
- **No data reuse from R9.** R9's CAL9 HRRR store holds point values at the frozen 8 only, under another protocol. R10
  fetches CAL itself, about 69 GB.

## 5. Data examined before registration (also recorded in the protocol)

- **R9's CAL9 completeness, per station and valid month.** These are observation presence counts from R9's CAL9 store,
  read only. No speed value was examined.
- **IEM metadata for 8A1:** archive_begin 2025-08-13, with no METAR_RESET_MINUTE and no GHCNH_ID.
- **R9's stored select metadata.** I applied the R10 CAL presence rule to the 16 candidates, read only, to confirm the
  rule can reach 5.
  - 8 pass: 4A6, DCU, HSV, MSL, SNH, IIY, SEM, SXS.
  - 8 fail: 15M, 8A1, 9A4, HDL, HSA, M08, CWV, 4A7.
  - I also ran the R10 select:pw rule on the same metadata. It reaches 8 stations, and only that count was printed.
  - The counted steps fetch fresh metadata and decide.

## 6. Open doubts

1. **SEM is marginal.** Its GHCNh 2024-10 count was 772, against 744 needed. A fresh inventory could move it either way.
   The rule decides at select:cal.
2. **IEM versus GHCNh presence.** The presence rule uses GHCNh counts as a proxy for IEM report availability. A
   station can pass and still miss IEM reports. cal-check before fit is the backstop, and after a gap R10 cannot complete.
3. **A wider training geography.** IIY (east Georgia), SEM and SXS (central and south Alabama) widen the training
   geography beyond the Tennessee Valley lakes. This helps transfer to PW5, but the fit no longer describes the home
   lakes alone.
4. **R7b's never-read tripwire.** R7b's audit text says that any other study found reading AL/TN/MS/GA ASOS/AWOS values in
   2025-01-02..05-28 stops its run. R10's CAL METAR fetch covers 2025-01..03, but only at the CAL stations. Their values
   in that period were already read: R6's PW stations by R6's scored run (score:pw posted on #51, 2026-12-12T02:12Z), and
   the frozen 8 by R9's cal9 fetch and earlier research. Every CAL station is 25 km or more from every R7 PW2 station
   (the PW2 selection buffer), and no PW2 value is fetched. So R10 reads nothing in R7b's scored data, and R7b's
   operator should read the tripwire as being about PW2 values, not about any ASOS value in the region.
