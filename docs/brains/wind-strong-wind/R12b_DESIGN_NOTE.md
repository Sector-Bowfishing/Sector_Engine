Standards: Rehtac Cortex 3.1.6 @ a785035, pack sector/engine

# WSW-2026-12-14-R12b: design note

Labels: INTERNAL_EXPERIMENTAL, NOT_FOR_CUSTOMERS. Drafted 2026-12-14 by an implementing subagent of the coordinating session.
Nothing has run. No CAL+H1 wind value, direction error, bias or event count, and no PW2 value of any kind, was read in building
R12b. R12 never computed a fit, so nothing about any outcome was learned between R12 and R12b.

- Protocol: `WSW-2026-12-14-R12b.protocol.json`. Its sha256 is in the `.sha256` sidecar and is pinned in the runner.
- Runner: `tools/research/wind_gust_direction_flag_r12b.py`. It is a copy of R12's runner with the changes below. R12's, R7's,
  R7b's and R6's runners are not modified.
- Tests: `tools/research/tests/test_wind_gust_direction_flag_r12b.py`. These are R12's tests ported to R12b, plus tests for
  the recovery changes.

## 1. What happened to R12

R12's ledger (`_ledgers/WSW-2026-12-14-R12.jsonl`, read only) and the coordinator's record on #51 (comment 7713779471)
show this sequence:

| Seq | Entry | What happened |
|---|---|---|
| 1 | LEDGER_OPENED | The anchor (243b117c…) was posted. |
| 2-3 | INPUTS_BOUND, then STARTED run 1 (0faff054…) | The runner wrote run 1's `Run start:` text to `WSW-2026-12-14-R12.pending/fit_cal_h1.start.md`. |
| 4 | ABORTED_BEFORE_RESULT run 1 | `confirm_started` read #51 and gh failed with GitHub's "No server is currently available" (HTTP 503). R12 aborted at once. Its start text was still in the pending folder. |
| - | (outside the ledger) | On the retry, the coordinator's external posting helper posted run 1's stale text as #51 comment 7713751056. |
| 5-6 | STARTED run 2 (d42a5f90…), then ABORTED_BEFORE_RESULT | Run 2 refused with "a different pending start text for fit:cal_h1 already exists". |

#51 now lists a start hash that belongs to an aborted attempt. Any new attempt has a different hash, so it is a REPEAT that
cannot count. R12 is terminal before fitting. The ledger allows only one recovery: a new protocol id, with a revised protocol
recorded in a #51 human review.

**The fault.** The bug was in the posting helper, which is outside this repository. It posted a pending text after the attempt
that wrote it had been aborted. The runner itself never posts.

R12's runner had two gaps that let this transient error become fatal:

1. **It aborted on the first transient read error.** It did not wait out the 503, even though its start text might be posted at
   any moment.
2. **It left the aborted attempt's start text in the pending folder.** Anything that posts pending texts could still post it.

On the retry, the runner refused the stale text instead of explaining it. That was the right choice: it was not the runner's
place to decide whether the text was public. The refusal message, however, gave the operator no next step.

## 2. What R12b keeps

R12's rules hold word for word:

- the methods, with D-BC at 1000 direction pairs and G-QM at 5000, each fitted on its own
- the frozen CAL+H1 store tree (76a18fce…) and the PW2 file (3c5361cd…), verified before and after reading
- no CAL fetch, and R7b's retry rule for the PW months
- retry-safe outputs
- every guard and every check that runs before `begin`

The protocol document is R12's document with the following edits:

- The identity values are substituted.
- `supersedes`, `relatedProtocols`, `status`, `preRegistered*` and `runnerChangesNeeded` are replaced.
- New sections are added: `recovery`, `changesFromR12`, `readingRule`, and the four new `runBinding` entries.

The `readingRule` section lists every difference. A test undoes the substitutions and checks that each kept section equals
R12's.

## 3. What changes

### 3.1 Identity

| | R12 | R12b |
|---|---|---|
| Protocol id | WSW-2026-12-14-R12 | WSW-2026-12-14-R12b |
| Bootstrap seed | 20261216 | 20261217 |
| `--out` folder | `wsw-2026-12-14-r12` | `wsw-2026-12-14-r12b` |

R12's folder is added to the refused run folders. It was never created, but it is guarded anyway. The output schemas and file
names say `r12b`. R12b keeps its pending texts in its own folder, `WSW-2026-12-14-R12b.pending`, and never touches R12's.

### 3.2 R12's ledger is checked, read only

Before binding inputs or beginning, `fit` verifies R12's ledger as R12 verified R7b's. It checks:

- canonical lines
- the hash chain
- the protocol id and the sha256 d60215c7…
- the head file

It refuses if the ledger is missing, or if it holds a fit result (COMPLETED, OUTPUTS_RECORDED or RESULT_CONFIRMED). It also
refuses on any PW entry: a `fetch:pw` key, or a fetch, rows or score step.

R7b's check is kept. Both summaries are recorded in fit's ledger arguments. Against the real ledgers, the check passes: R12
has 6 entries, ending at 052c9cf5…, and R7b has 14.

### 3.3 Human review (as R7b)

A Sector_Ops #51 human review by Michael must exist before the anchor. It must name R12b's sha256 as the recovery of R12.

- `anchor` and `fit` refuse without `--human-review-comment-id <digits>`.
- `fit` records the id in its STARTED entry's arguments, in the fit file and in the Run result summary.
- The runner does not read the comment. The comment and the human review are the control.

### 3.4 Stale pending start text

`check_start_slot` runs before `begin` of every result step. In fit and rows it also runs once as a read-only pre-check before
`bind_inputs`, so a refusal or a #51 failure leaves no INPUTS_BOUND entry (score binds nothing). Nothing is spent if it refuses.

1. **It reads #51.** It uses the ledger's own listing, with its edit screening. If #51 lists any
   `Run start: WSW-2026-12-14-R12b <step> <key>`, it refuses: the step is terminal. The message says so, and says that nothing
   was begun. Without this check, R12's situation would have produced a pointless STARTED entry and then a REPEAT. It also
   refuses when any comment quotes that Run start line anywhere in its body (in backticks, a quote or a code block, with other
   text around it), or carries the start hash of any attempt of this step, so a reformatted post is treated as public too.
2. **It replaces a stale pending start text only when every condition holds:**
   - its first line names this protocol, step and key;
   - its hash is the STARTED entry of an attempt in this ledger;
   - that attempt is ABORTED_BEFORE_RESULT;
   - that attempt has no START_CONFIRMED, REPEAT_DETECTED, OUTPUTS_RECORDED or COMPLETED entry.

   Step 1 has already established that the hash is not on #51. Any other pending text refuses.
3. **It records the replacement in the ledger.** The record goes in the new attempt's STARTED entry as `args.stalePendingStart`.
   It holds the aborted run, its start hash, the sha256 of the old text and the check that was made. Because it uses `begin`'s
   arguments, no new ledger status or private append is needed, and the record sits inside the hash chain.
4. **It sets the old text aside.** After `begin`, the old text moves to `<pending>/set-aside/<name>.run<N>`. It is never deleted,
   and it is no longer a `*.md` text to post.
5. **It does the same on every abort.** After any abort, the runner sets that attempt's own start text aside, so a closed
   attempt's start can no longer be posted. This closes R12's second gap.

This works within `protocol_run_ledger`'s model. `abort_before_result` already allows a retry when the aborted attempt's start
never became public. The pending file is a runner artifact, not ledger state.

Two limits remain:

- The #51 read and the new start are not atomic. If a helper posts the old text after the check, the ledger's own
  `confirm_started` sees two hashes and records a REPEAT. That outcome is terminal but honest.
- `check_start_slot` uses two of the ledger's private methods, `_comments` and `_starts`, so it applies the same matching and
  edit screening as `confirm_started`.

### 3.5 Transient GitHub errors

The runner never posts. It writes pending texts, and it reads #51 with `gh api` (GET). Retries are applied only to those reads
and to the calls that wrap them.

| Where | What | Why it is safe under the one-shot rule |
|---|---|---|
| Every ledger call that reads #51 (`begin`, `confirm_*`, `complete`, `audit`) and the start-slot read (`with_transient_retry`) | 3 tries, waiting 20 s and then 40 s (about 60 s), on HTTP 5xx or a network error (timeout, connection reset or refused, DNS, unexpected EOF, TLS). 4xx, auth errors, a missing gh and output that is not JSON are not retried. | A read has no side effect. `begin`, `confirm_started`, `complete`, `confirm_result` and `audit` all read #51 before they append, so a failed read appends nothing. The whole call is retried, so the waits happen outside the ledger lock. |
| `await_listed` (`confirm_started`, `confirm_result`) | Transient errors are treated like "not listed yet": keep waiting, within the existing 6-hour limit. | The attempt stays open, so it is not aborted while its start text may be posted. This is the exact path that killed R12. |
| `complete_after_compute` | `complete()` is retried on transient errors, within the same limit. | Once compute has run, the attempt may not be aborted, and an attempt left open is terminal. `complete` reads before it appends. |

Posting is not retried by the runner, because the runner does not post. The operator posts each text once. A post that fails
must not be retried blindly: list #51 first, because a 5xx response can still have created the comment.

Transient errors are recognized by matching the text of the refusal that `protocol_run_ledger._gh_api` raises. A test checks
this classification against that real refusal text.

## 4. Run order (Mac mini)

Nothing below has been run. Before the anchor, Michael posts the #51 human review naming R12b's sha256.

```
P=tools/research/wind_gust_direction_flag_r12b.py; O=<research root>/wsw-2026-12-14-r12b; HR=<#51 review comment id>
python $P verify
python $P anchor --human-review-comment-id $HR       # post once on #51
python $P fit --out $O --human-review-comment-id $HR # post Run start / Run result; post the fit sha256 on #51
python $P fetch --window pw --month smoke --out $O --fit-sha <fit>      # :00-:35 UTC
python $P fetch --window pw --month 2025-01 --out $O --fit-sha <fit>    # ... 2025-05, one per run, R7b retry rule
python $P rows  --window pw --out $O --fit-sha <fit>
python $P score --window pw --out $O --fit-sha <fit>
python $P confirm-result --step <fit|rows|score> --window <cal_h1|pw>
python $P audit
```

**Operator and helper rules:**

- Post a pending text only while the runner that wrote it is waiting for it, and post it once.
- Never post anything from `set-aside/`.
- Never post anything from R12's pending folder.
- Any failure after a step's Run start is public is still terminal for that key.
- A SIGKILL or reboot during a step leaves a STARTED entry with no end, which is also terminal.

The posting helper itself is outside this repository and is not changed here. It should apply these rules.

## 5. Implementation choices (reversible, stated here)

- **Copy rather than import R12's runner.** R12's functions read their module's globals (the protocol id, out folder, file
  names and seed). Patching them from outside would be fragile. A test checks that every frozen rule constant equals R12's.
- **Refuse, rather than wait, when #51 lists a start.** That situation cannot recover, so the runner refuses before
  `begin` and spends nothing.
- **The R12 ledger check requires the ledger to exist.** R12 was anchored, so a missing ledger means the wrong root.

## 6. Risks

1. **The risks of R12 and R7 are unchanged.** They are transfer, few PW events, qmd thresholds, and a minimum chosen knowing
   the count.
2. **A helper that ignores the rules can still end a step.** The runner can detect a stale post, set its own texts aside
   and refuse cleanly. It cannot stop an outside process from posting a file it has already read.
