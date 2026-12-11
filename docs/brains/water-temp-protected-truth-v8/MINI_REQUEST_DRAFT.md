Water Temp Level-4 protected truth v8 (PT-L4-2026-12-12-v8): Mac mini command sequence

DRAFT for the Mac mini session. v8 is a recovery protocol for v7's compare, which is terminal. It runs under the same Owner direction
(Michael, 2026-12-11, chat to the Mac mini session), recorded in the protocol's `stepBAuthority`, and needs a human review on #51 first.

Why v8:
- v7 compare began (STARTED, START_CONFIRMED on #51) and refused: `reading 21GAEPD_WQX-A00382025@1.0 appears twice in the step-B results`.
- The refusal came before pairing. No RMSE, bias or model comparison was computed, and no value has been viewed.
- A blind count (no values printed) found 16 reading ids that appear twice: 6 are byte-identical rows and 10 are replicates (same row except ResultMeasureValue).
- v8 changes only the duplicate handling (`truthUnit.duplicateReadings`). The lakes, pass mark, metrics and season reporting are v7's.

Duplicate rule, as registered:
1. Rows of one reading id that are byte-identical in every whitelisted column collapse to one reading.
2. Otherwise the distinct rows are replicates. Each is converted to deg C with the existing `to_c`.
   - Any missing, unparseable or non-finite value, or a unit `to_c` does not recognise: truth reject `replicate: no value`.
   - max - min of the replicates > 1.0 deg C: truth reject `replicate spread > 1.0 C`.
   - Otherwise the reading's value is the mean of the replicates.
3. The range check (-0.5 to 40 deg C) applies to that value (the single value or the mean).
4. compare.json `duplicateReadings` lists every decision (cast, reading id, rows, distinct rows, kind, outcome) without values; `duplicateSummary` gives counts.

Before step 1: the human review (required)
- A human, not the session that runs the step, posts a comment on Sector_Ops #51 that names the v8 protocol sha256 (the value in the
  `.sha256` sidecar) and agrees that v8 compare may run.
- Note that comment's numeric id. compare refuses without `--human-review-comment-id`. The runner records the id; it does not check the
  comment's content. The #51 comment is the control.

Rules for this run:
- This is research only. Do not change bindings, temp_sensors.csv, the lake directory, frozen-scores.json, any score or rubric, RTDB, Pulse jobs or schedules.
- Do not create cloud jobs and do not send email.
- v8 runs no select and no fetch. Never write into `protected-truth-v6/` or `protected-truth-v7/`; they are read-only pinned inputs.
- Write outputs only under `protected-truth-v8/`.
- The v7 ledger is only read. Do not run any v7 command.

Setup:
- Protocol: `docs/brains/water-temp-protected-truth-v8/PT-L4-2026-12-12-v8.protocol.json`. Its sha256 is in the `.sha256` sidecar, and the runner pins it as `REGISTERED_SHA256`.
- Runner: `tools/research/water_temp_protected_truth_v8.py`. It refuses every other protocol file, v7 included.
- Set `CORTEX_HOME` (or pass `--cortex-home`). The ledger is `_ledgers/PT-L4-2026-12-12-v8.jsonl` under the folder Cortex `research-path sector/engine water-temp` returns. The v7 ledger lives in the same folder.
- Result step: compare only, key `selection`.
- Before reading any value, compare refuses unless all of these hold:
  - the v7 ledger chain verifies, has exactly 548 entries with head `0529a406…5f0e`, and v7 compare has no COMPLETED entry
  - v7's own step-B gate passes over the v7 ledger (counted, confirmed SELECTED selection; pinned station file; owner direction)
  - selection.json is `bda7d538…ca6b`
  - the v7 fetch steps recorded the pinned provenance: forcing `4734b609…e901`, results `2659f133…febb`
  - the folder trees (sha256-tree-v1) are forcing `af46d334…04cf` and results `5f5c6ffa…36b5`
  - every file matches its INPUTS_BOUND hash in the v7 ledger and the fetch provenance, one to one
  - the input map equals the one on v7 compare's STARTED entry

Public records on #51 work exactly as in v6 and v7:
- Research records only, never an Owner header. Nobody edits or deletes them.
- "not listed yet" means wait and retry. Never repost.
- A refusal ("already ran", "REPEAT", "edited", an anchor that is not the earliest, any input check) means stop and report. Do not work around it.

```sh
cd <Engine checkout of the merged v8 PR>
export CORTEX_HOME=<Cortex checkout>
R=/Volumes/DevSSD/Research/SectorResearch/water-temperature
V6=$R/protected-truth-v6
V7=$R/protected-truth-v7
O=$R/protected-truth-v8
DIR='Owner direction (Michael, 2026-12-11, chat to the Mac mini session)'
REVIEW=<numeric id of the #51 human review comment>
mkdir -p "$O"
RUN="python3 tools/research/water_temp_protected_truth_v8.py"
```

1. Verify. Stop if the id or hash does not match.

   ```sh
   $RUN verify
   ```

2. Anchor. Post it once, then check it until it is listed. compare does not run before this.

   ```sh
   $RUN --post anchor --out "$O/anchor.txt"
   $RUN check-anchor
   ```

   The first line reads `Run anchor: PT-L4-2026-12-12-v8 <anchor> compare <protocol sha256>`.

3. Compare. This is a result step: it posts `Run start:` once, waits for it to be confirmed, computes, then posts `Run result:` once.
   Leave it running until it prints the result.

   ```sh
   $RUN check-anchor
   $RUN --post compare --selection "$V7/selection.json" --stations "$V6/stations.reviewed.csv" \
        --results "$V7/results" --forcing "$V7/forcing" --owner-direction "$DIR" \
        --human-review-comment-id "$REVIEW" --out "$O/compare.json"
   ```

Then:
- Register compare.json and the anchor/start/result texts in the folder's manifest.json (sha256, source, retention RECONSTRUCTABLE).
- Register the v8 ledger and its head file as ARCHIVAL.
- Run research-check and close out.

Post one short summary on #51 as a research record, not an Owner header. Include:
- the outcome, PASS or FAIL
- per-lake RMSE and bias, the pooled equal-lake RMSE, the per-season pooled RMSE and bias, and the failures
- the duplicate summary: collapsed, replicate means and truth rejects by reason
- hashes: the v8 protocol and compare.json, the v7 ledger head, the v8 ledger anchor and head, and the comment ids, including the human review

The result is evidence for Michael to approve. A PASS changes no score, rubric, constant or published value. Adopting it is a separate owner decision.
