Standards: Rehtac Cortex 3.1.6 @ a785035, pack sector/engine

# WSW-2026-12-12-R11: design note

Labels: INTERNAL_EXPERIMENTAL, NOT_FOR_CUSTOMERS. Drafted 2026-12-12 by an implementing subagent of the coordinating session.
Nothing has run. No CAL wind value or event count, and no PW5 value of any kind, has been read in building R11.

- Protocol: `WSW-2026-12-12-R11.protocol.json`. Its sha256 is in the `.sha256` sidecar and is pinned in the runner.
- Runner: `tools/research/wind_strong_night_r11.py`. It reuses R9's runner by import (and R8's and R6's through R9), and
  R10's runner for constants and its CAL configuration rule. None of them is modified.
- Tests: `tools/research/tests/test_wind_strong_night_r11.py`.

## 1. This is the third attempt at the same hypothesis

R9, R10 and R11 all test one hypothesis: R9's HRRR classifier (H-S) detects strong-wind nights better than deterministic
NBM. R9 and R10 both stopped before fitting, so the hypothesis is still untested. R11 does not change the method. It
changes how incomplete stations are handled, and it reuses the training data that is already downloaded.

A negative or incomplete R11 result should be reported as one. It should not be followed by a fourth variant chosen
after seeing it.

## 2. Why R9 and R10 stalled

| Run | Where it stopped | Rows missing an observation (of 7040 per station) |
|---|---|---|
| R9 (#51 7651475040) | CAL9 gap check, before the fit | 8A1 7040, 15M 3380, 9A4 1135; the others 15 to 185 |
| R10 (#51 7655225911) | CAL gap check, before the fit | SEM 1450 (20.6%); the others 15 to 185 |

R10 had 56,320 planned rows, 0 missing HRRR pairs and 0 missing features. The only problem was SEM.

The root cause was the same both times:

- **An all-or-nothing completeness rule.** In R8's `completeness_gap`, one station above 15% missing aborts the whole
  protocol. It should only remove that station.
- **Stations chosen from metadata alone.** R10's presence rule used GHCNh counts and archive dates. These do not show
  whether IEM actually has the hourly reports.

## 3. What changes, and what does not

R11 keeps R9's method exactly:

- the features, the damped Newton solver, the ridge penalty and the threshold rule;
- the decision precedence, the leads, the night hours and the windows;
- the budget, the busy-minute, clock and out-folder guards, the retry rule, the smoke floor and the confirmation guards.

The only method setting that changes is the bootstrap seed, now 20261215. There are three changes.

### 3.1 The data-quality drop rule (CAL and PW, identical)

- A station is **dropped** if more than 15% of its planned rows have no observation. The check uses integer arithmetic:
  100 x missing > 15 x planned. Exactly 15% stays: of 7040 rows, 1056 missing is kept and 1057 is dropped.
- The rule uses **presence only**. It reads the per-station counts from R9's `build_rows` accounting and inspects no wind
  value, event or forecast.
- At least **5 stations** must remain. With fewer, the window is **INCOMPLETE**. The step is still counted, and its
  record (per-station counts and the drop list) is written and posted.
- The rule runs **before fitting** (in fit:cal) and **before scoring** (in rows:pw).
  - rows:pw writes only the kept stations' rows.
  - score refuses any row from a dropped station.
- On the stations that remain, R8's other gap conditions still apply unchanged: a missing METAR day, more than 5% of the
  remaining rows without an observation, or more than 1% of (init, lead) pairs missing (HRRR, or NBM in PW).
- A missing HRRR feature stays as R9 treats it. The row is scored as "no event forecast" and left out of the fit rows.
- The drop list and the per-station counts go into `<out>/cal/data-quality.json` and `<out>/pw/data-quality.json`. Both
  files are ledger outputs, and the same data is in the steps' ledger result summaries.

### 3.2 CAL is the union of the R9 and R10 stores, read only and bound by hash

- **Both stores are reused, and nothing is fetched for CAL.** There is no CAL fetch key, no fetch command for CAL and no
  select step.
- **Hashes were frozen in the protocol on 2026-12-12:**

  | Input | Hash (sha256-tree-v1 for stores, sha256 for files) |
  |---|---|
  | `wsw-2026-12-12-r9/cal9/store` | `7b1a813e4ce965dffb93b0059373346cda1033168ecdaf28344fcf11f2908e4d` |
  | `wsw-2026-12-12-r10/cal9/store` | `f2002d7c9439c9b4faec05ef3f1eb552cca1e08c768f20ce2142d31de81cd8c1` |
  | `wsw-2026-12-12-r10/cal/cal-stations.json` | `05f55fa3b5361c9fa4fa50054e05b4faf98e84043deae235de64c8c027436224` |

  - fit:cal and cal-check recompute all three hashes before reading anything, and refuse on a mismatch. fit:cal is then
    not begun.
  - fit:cal binds the inputs in the ledger and re-verifies them after reading.
- **The stores were checked to be compatible.** A structural survey looked at keys, counts, ids and metadata only. Both
  stores have:
  - 7040 complete HRRR objects for the same pairs, covering valid months 2024-10 to 2025-03;
  - the same grid hash and decoder version;
  - the same six fields and the same station keys (s10, s80, t2m, tsfc);
  - 176 METAR day files each.

  For the five stations in both stores, the coordinates and the nearest HRRR grid indices are identical. Both stores
  were written by `R9.ingest_hrrr_pair`. R9's store has nothing that R10's has, so there was nothing to stop and report.
- **Each station is read from exactly one store.**
  - R10's 8 CAL stations come from R10's store.
  - The frozen-8 stations that are not in R10's file (15M, 8A1, 9A4) come from R9's store.
  - That makes 11 stations.
- **Overlap check.** The five overlap stations (4A6, DCU, HSV, MSL, SNH) are also built from R9's store and compared row
  by row. Only the number of disagreeing rows is recorded. Any disagreement makes CAL INCOMPLETE, because the stores
  would not be the same data. cal-check reports this before the counted fit.
- **Pair and day gaps** count over both stores, conservatively.

### 3.3 PW reuses R10's PW5 stations

- The scored stations are R10's counted `pw/pw5-stations.json`: TOI, BHM, VKS, PIM, CKV, STF, AJR, PHT. The file's sha256
  is pinned as `86390de90e74afd97b26f63342299c6f42b463932e42d3aa1cb63146e85b34bd`.
- R10 chose them from metadata only and never fetched them. R10's ledger has no fetch:pw entry.
- The PW fetch, rows and score steps are R11's own, under the new out folder `wsw-2026-12-12-r11`.
- The drop rule is applied in rows:pw. No station is excluded for any other reason.

## 4. The CAL station set is known in advance

The per-station missing counts for both stores were published on #51 before R11 was registered (comments 7651475040
and 7655225911). So the outcome of the drop rule on CAL is known:

- **Dropped:** 8A1 (100%), 15M (48.0%), 9A4 (16.1%) and SEM (20.6%).
- **Kept:** 4A6, DCU, HSV, MSL, SNH, IIY and SXS, which is 7 stations. Expected: 49,280 rows, of which 625 lack an
  observation (1.27%).

This is a data-quality rule on observation presence, fixed without looking at any wind value, event count, HRRR value or
model output. It is not an outcome-based choice. The rule decides, not this expectation: if the counts that fit:cal
computes differ from the published ones, the computed counts decide and the difference is reported.

A consequence: every R9-only station is expected to be dropped, so no kept CAL row is expected to come from R9's store.
R9's store is still bound, read and used for the overlap check.

## 5. Run order

anchor -> cal-check (optional, no ledger, counts only) -> fit:cal -> fetch:pw:smoke -> fetch:pw:2025-10..2026-02 ->
rows:pw -> score:pw.

```
R=tools/research/wind_strong_night_r11.py; O=<research root>/wsw-2026-12-12-r11
python $R verify
python $R anchor                                   # post once on #51
python $R cal-check --out $O                       # exit 0 = fit would proceed; 3 = INCOMPLETE (counts printed)
python $R fit --out $O
python $R fetch --window pw --month smoke --out $O --fit-sha <fit sha>   # then 2025-10 .. 2026-02, :00-:35 UTC
python $R rows  --window pw --out $O --fit-sha <fit sha>
python $R score --window pw --out $O --fit-sha <fit sha>
python $R confirm-result --step <fit|rows|score> --window <cal|pw>
```

## 6. Guards kept from R10

- **Busy minutes.** A fetch may not start at :36 to :59 UTC. Pulse is busy from :40 to :59.
- **Clock.** The system clock may not be earlier than the newest ledger entry.
- **Out folder.** `--out` must end in `wsw-2026-12-12-r11` and lie inside the research path. No r6, r7, r7b, r8, r9 or
  r10 run folder may appear among its path components.
  - The two bound CAL stores and the PW5 file are read at fixed paths inside the r9 and r10 folders.
  - They are never written. `LocalStore` reads only, and the tree hash is re-checked after reading.
- **Confirmation.** Every PW step needs the counted fit (`--fit-sha`), H-S FITTED and the confirmed fit result. rows needs
  every fetch:pw key COMPLETED, and score needs rows confirmed.
- **Smoke floor.** At least 30 of the 40 smoke pairs must be stored, and the 95 GB projection stop applies. These are
  R9's rules.
- **H2.** R11 has no H2 window or key.
  - R9's `night_pairs` refuses any pair on or after 2026-10-07.
  - R9's `build_rows` drops observations on or after that date, and R9's `guard_fit_rows` refuses fit rows outside CAL.
  - R11 also refuses any bound input, store or `--out` that has a path component beginning with `h2-`, `FROZEN_` or
    `history-live-mirror`.

## 7. Implementation choices (reversible, stated here)

- **CAL INCOMPLETE is a counted fit:cal result,** not a refusal before the fit begins. R10 refused before beginning
  because a gap could be re-fetched. R11's stores cannot change, so a refusal could never be cleared.
- **Overlap rows come from R10's store.** If R9's store disagrees, CAL is INCOMPLETE. R11 does not pick a store after
  seeing the data.
- **PW rows.jsonl holds only the kept stations' rows.** The data-quality file holds every station's presence counts.
- **Outputs are written last, and retry-safe.** fit:cal and rows:pw build every output first and write the files back to
  back at the end. The data-quality files (and the PW rows and accounting) carry no run number or time, so an identical
  leftover file from a failed attempt is accepted and a different one refuses. The run ledger's one-shot rule still
  decides whether a retry may run at all: after a public "Run start:" a second attempt is a REPEAT.
- **No symlinks.** A symlink at or under a bound store, R10's station files or the PW store is refused. A tree hash does
  not follow a symlinked folder, but a read would. Station files are read once, and the same bytes are hashed and parsed.
- **No select budget, and no CAL bytes.** Only PW downloads, about 80 GB, under R9's 100 GB budget and its 95 GB
  projection stop.

## 8. Risks

1. **Few CAL events.** The kept CAL has 7 stations. If observed nights at or above 15 mph are rare there, H-S may come
   back NOT_FITTED (fewer than 30 event rows) or with a weak, unstable fit. Either outcome is final for R11.
2. **Few PW events.** INSUFFICIENT_EVENTS (fewer than 8 observed events at a lead) is possible on the kept PW5 stations.
3. **The PW drop.** PW5 was chosen from metadata only, the same weakness that sank R9 and R10's CAL. If 4 or more of the
   8 PW5 stations exceed 15% missing, PW is INCOMPLETE.
4. **Geography and transfer.** The kept CAL stations are mostly Tennessee Valley sites, plus IIY (east Georgia) and SXS
   (south Alabama). PW5 spans AL, MS, GA and TN, so skill may transfer poorly across sites.
5. **A small overlap risk.** IEM data could in principle have been revised between R9's and R10's fetches, a few hours
   apart on 2026-12-12. If so, the overlap check makes CAL INCOMPLETE. cal-check shows this before anything is counted.
