Standards: Rehtac Cortex 3.1.6 @ a785035, pack sector/engine

# WSW-2026-12-14-R12: design note

Labels: INTERNAL_EXPERIMENTAL, NOT_FOR_CUSTOMERS. Drafted 2026-12-14 by an implementing subagent of the coordinating session.
Nothing has run. No CAL+H1 wind value, direction error, bias or event count, and no PW2 value of any kind, was read in building R12.

- Protocol: `WSW-2026-12-14-R12.protocol.json`. Its sha256 is in the `.sha256` sidecar and is pinned in the runner.
- Runner: `tools/research/wind_gust_direction_flag_r12.py`. It reuses R7's runner by import (and R6's through R7), and
  R7b's runner for its pins, smoke guard and cycle check. None of them is modified.
- Tests: `tools/research/tests/test_wind_gust_direction_flag_r12.py`.

## 1. Why R12 exists

R7 and R7b test the same three parts: gust detection (G-QM), direction (D-BC) and the confidence-lowering pW15 flag (F).
Neither reached a result.

| Run | Where it stopped |
|---|---|
| R7 | fit:cal_h1 refused on one transient incomplete cycle (init 2026-09-29 12Z). R7 can never fit. |
| R7b (#51 7712245855) | adopt:r7 counted, then the repair fetch completed with 0 incomplete cycles. The counted fit:cal_h1 then refused after its Run start was public: "2338 CAL+H1 direction pairs < 5000; D-BC not fitted". |

R7b is terminal under the ledger's one-shot rule: a retry of its fit would be a REPEAT. R7b never fetched or read PW2.

R7's fit had two faults that R12 fixes:

- **The 5000 minimum was copied from the wrong kind of method.** R7 took it from R6's quantile mapping, which needs many
  rows for its extreme knots. D-BC estimates a single circular mean.
- **All or nothing.** One method below its minimum refused the whole fit, so the gust method and the flag were blocked too.

## 2. What changes

R12 is R7's protocol word for word except the changes below. The protocol's `changesFromR7` lists every changed field, and
the tests check that every other section equals R7's.

### 2.1 D-BC's minimum is 1000 direction pairs (G-QM keeps 5000)

**Justification.** D-BC estimates one parameter, the circular mean `b` of the signed direction errors. Its standard error
is about `sqrt((1 - R2) / (2 n R^2))` radians, and at most `1 / (R sqrt(2n))`.

- `R` is the mean resultant length of the errors and `R2` is that of the doubled angles.
- `R` is not known. No direction error or bias was read in building R12, so the table uses assumed values of `R`.

| n | R = 0.5 | R = 0.2 |
|---|---|---|
| 1000 | 2.6 deg | 6.4 deg |
| 2338 | 1.7 deg | 4.2 deg |

All of these are small next to the 22.5 deg tolerance the method is scored on.

The lower minimum cannot make a pass easier to reach by chance. A noisier `b` only makes D-BC less likely to beat D0 on
PW. The PW decision rule (the bootstrap lower bound above 0) is unchanged.

**Disclosure.** The count 2338 was known before registration, because R7b's fit published it on #51 (comment 7712245855).

- This is a data-quantity rule: how many pairs a one-parameter estimate needs.
- It is not an outcome-based choice. No direction error, bias, D-BC value or PW2 value was seen or used.
- The protocol records this in `dataExaminedBeforeRegistration.knownBeforeRegistration` and `knownInAdvance`.

**Independence.** Each method is fitted on its own count.

- Below its minimum, a method is **NOT_FITTED**. fit:cal_h1 still completes and is counted, and the fit file records the
  status, the count and the minimum.
- On PW, that method's part is NOT_FITTED. This comes first in the decision precedence, because it is decided before any
  PW value exists.
- The other method, G0, D0 and Part F are always scored.
- The rule works in both directions:
  - fewer than 1000 direction pairs: D-BC is NOT_FITTED and G-QM still proceeds;
  - fewer than 5000 gust pairs: G-QM is NOT_FITTED and D-BC still proceeds.
- R7's zero-gap rule still refuses the whole fit, because it concerns the data, not one method.

**Implementation.** R7's `score()` runs unchanged on a neutral placeholder for a NOT_FITTED method: identity QM, or bias 0.
That method's metrics, gates, credits and bootstrap comparison are then replaced by NOT_FITTED.

- The shared resamples depend only on the blocks and the seed.
- So G, D0 and F come out the same whether or not the other method was fitted. A test checks this.

### 2.2 CAL+H1 is R7b's repaired store, read only and bound by hash

Hashes were frozen on 2026-12-14, before registration:

| Input | Hash |
|---|---|
| `wsw-2026-12-12-r7b/cal_h1/store` (sha256-tree-v1, whole store) | `76a18fce131b4f21706c6d507a1bf3d5ce625d37f73420f45184778bc7e70e62` |
| `wsw-2026-12-12-r7b/pw/pw2-stations.json` (sha256) | `3c5361cd348ed2e89fce5a9cba67715a2dd93c8b9943df16570729976e24c3bf` |

Cross-checks against the subtree hashes:

- nbm/ `2ceba616…` and metar/ `93d0ae18…` equal the inputs R7b's fit bound (ledger seq 11).
- grids/ `6fc1dfb8…` equals R7b's counted adopt output.
- The PW2 file is byte-identical to R7's counted select:pw output.

How fit:cal_h1 uses the bound inputs:

- **Before reading.** fit recomputes both hashes and refuses on a mismatch. It is then not begun.
- **R7b's ledger.** fit reads R7b's ledger, read only (hash chain and head file). It refuses if the ledger holds a fit
  result or any pw fetch, rows or score entry.
- **Zero-gap pre-check.** fit runs R7's accounting of the store and refuses, without spending the key, on any gap.
- **Binding.** fit then binds the inputs.
- **After reading.** fit hashes both inputs again after reading the rows.
- **Symlinks.** A symlink anywhere at or under a bound input, or under the PW store, is refused.
- **Single read.** The PW2 file is read once, and the same bytes are hashed and parsed.

R12 has no CAL fetch, no adopt step and no select step. A `fetch --window cal_h1` is refused before anything happens.

**Structural check at registration (counts only):**

- 3074 planned pairs and 24592 planned and built rows;
- 2464 planned cycles, with 0 missing and 0 incomplete;
- 0 missing observation days, 0 non-bilinear weights and no truth gap;
- the 8 frozen station ids;
- 2338 direction pairs, equal to the published count, and gust pairs at or above 5000, as published.

No wind value was printed or recorded.

### 2.3 PW is R7's PW2 stations, with R12's own fetch, rows and score

The stations are RNC, BHC, 0A9, PVE, 48A, DBN, AUB, NJW. They were chosen by R7's counted select:pw from metadata only and
were never fetched.

R12 has its own keys, `fetch:pw:smoke` and `fetch:pw:2025-01..05`, writing to `wsw-2026-12-14-r12/pw/store`.

**The retry rule is R7b's.** It applies to the PW months, not to smoke:

- A run that ends with cycles still not complete aborts with exactly `<n> cycles failed; re-run`.
- Only aborts with that reason count as retries. The runner matches it with a regex anchored at the start.
- An exception exit, such as a network error, Ctrl-C or a guard refusal, aborts with its own reason and never counts.
- After 2 counted re-runs, the next run with failed cycles completes with a write-once `pw/fetch-failures-<month>.json`.
- Under R7's rules, rows and score then charge the gaps as INCOMPLETE.

### 2.4 Retry-safe outputs (R11's pattern)

- fit:cal_h1 and rows:pw build every output first, then write the files back to back at the end.
- The fit file, `rows.jsonl` and `accounting.json` carry no run number or time. Those are recorded in the ledger and in the
  Run result.
- An identical leftover from a failed attempt is accepted, and a different one refuses.
- The one-shot rule still decides whether a retry may run at all.

### 2.5 Guards kept; seed 20261216

- **Busy minute.** A fetch may not start at :36 to :59 UTC.
- **Clock.** The system clock may not be earlier than the newest ledger entry.
- **Out folder.** `--out` must end in `wsw-2026-12-14-r12`, and no R6, R7, R7b, R8, R9, R10 or R11 folder may appear among
  its path components.
- **H2 seal.**
  - There is no H2 window or key.
  - Path components beginning `h2-`, `FROZEN_` or `history-live-mirror` are refused.
  - R7's pairs and fit-row guard stop before 2026-10-07.
- **Smoke stop.** The 55 GB projection stop applies, and a missing projection also refuses.
- **Confirmation.** Every PW step needs the confirmed Run result of fit. score needs the confirmed rows result. rows needs
  every fetch:pw key COMPLETED.
- **Seed.** The bootstrap seed is 20261216. It was 20261211 in R7 and R7b, and 20261215 in R11.

## 3. Run order (Mac mini)

Nothing below has been run. Each step is for the operator once this PR is merged and the anchor is posted.

```
P=tools/research/wind_gust_direction_flag_r12.py; O=<research root>/wsw-2026-12-14-r12
python $P verify
python $P anchor                                     # post once on #51
python $P fit --out $O                               # post Run start / Run result; post the fit sha256 on #51
python $P fetch --window pw --month smoke --out $O --fit-sha <fit>      # :00-:35 UTC
python $P fetch --window pw --month 2025-01 --out $O --fit-sha <fit>    # ... 2025-05, one per run, R7b retry rule
python $P rows  --window pw --out $O --fit-sha <fit>
python $P score --window pw --out $O --fit-sha <fit>
python $P confirm-result --step <fit|rows|score> --window <cal_h1|pw>
python $P audit
```

**Operator note:** any failure after a step's Run start is public is terminal for that key (a retry is a REPEAT), and a
SIGKILL or reboot during a fetch leaves a STARTED entry with no end, which is also terminal for that key; so run steps only
when nothing is expected to interrupt them.

## 4. Implementation choices (reversible, stated here)
- **Every deterministic refusal comes before `begin`** (review of #299). fit runs R7's zero-gap rule, the fit-row guard,
  G-QM's quantile fit and D-BC's circular mean once before binding and discards the result (nothing is written or reported
  before the Run start), and refuses a leftover fit file. rows refuses a missing PW store or leftover rows/accounting files.
  score refuses a leftover result, rows or accounting that do not parse, or a fit without method statuses; the score itself
  is computed only after the Run start. fetch refuses a symlink at or under `<out>/pw` and a store that resolves outside
  `--out` before `begin`.
- **The fit file records the code identity** (runner, R7, R7b and R6 runners, ledger module, sector_wind runtime tree hash,
  git commit and dirty flag), so a runtime change between fit and rows (which binds the runtime tree) is visible.

- **A new protocol, not a recovery.** R12 changes a rule, so it needs no human review that records it as a revision of R7b.
  `anchor` takes no review id.
- **PW steps run whatever the methods' fit status.** They also run if both methods are NOT_FITTED, because Part F, G0 and
  D0 need no fit.
- **The whole store tree is bound,** including `ledger/ingest.jsonl`, rather than only nbm/ and metar/. Nothing under it may
  change.
- **The PW2 file is read from R7b's copy,** so R12 never reads R7's folder.
- **The R7b ledger check pins no tail.** R7b is terminal, but its tail is not pinned. R12 only requires that R7b's ledger
  holds no fit result and no PW entry.

## 5. Risks

1. **Transfer.** The version, season and site caveats are unchanged from R7. G-QM is fitted on v5.0 gust and applied to
   v4.2.
2. **Few PW events.** INSUFFICIENT_EVENTS (G, F) or INSUFFICIENT_DATA (D, fewer than 1000 PW rows) is possible.
3. **qmd thresholds.** If NBM v4.2 does not serve bracketing thresholds, Part F is NOT_EVALUABLE. The smoke step shows
   this before the months are fetched.
4. **The minimum was chosen knowing the count.** A reader must weigh changesFromR7 item 1. The rule is about the precision
   of a one-parameter estimate, and the PW test is unchanged.
