Water Temp Level-4 protected truth v7 (PT-L4-2026-12-11-v7): Mac mini command sequence

DRAFT for the Mac mini session. It runs under Owner direction (Michael, 2026-12-11, chat to the Mac mini session), recorded in the
protocol's `stepBAuthority`. That session records the direction on Sector_Ops #51 as a research record before step 1.

Owner direction, verbatim:
> Build a protected truth set that meets or beats the 25-cast minimum on at least 5 lakes across seasons; run the Level-4 comparison against the frozen rule (pass mark 2.5 C RMSE vs private rule v3).
> Do NOT change any score, rubric, or published value, and do not publish anything; results are evidence for Michael to approve.

Rules for this run:
- This is research only. Do not change bindings, temp_sensors.csv, the lake directory, frozen-scores.json, any score or rubric, RTDB, Pulse jobs or schedules.
- Do not create cloud jobs and do not send email.
- Write outputs only under `protected-truth-v7/`. Never write into `protected-truth-v6/`: v6's files are read-only pinned inputs.

Setup:
- Protocol: `docs/brains/water-temp-protected-truth-v7/PT-L4-2026-12-11-v7.protocol.json`. Its sha256 is in the `.sha256` sidecar, and the runner pins it as `REGISTERED_SHA256`.
- Runner: `tools/research/water_temp_protected_truth_v7.py`. It refuses every other protocol file, v6 included.
- Set `CORTEX_HOME` (or pass `--cortex-home`). The ledger is `_ledgers/PT-L4-2026-12-11-v7.jsonl` under the folder Cortex `research-path sector/engine water-temp` returns.
- Result steps: select and compare. Keys: `all` for select, `selection` for fetch-forcing, fetch-results and compare.
- v7 runs no census. select reads v6's counted step-A outputs, each pinned by sha256:
  - census.json `7be5394d…f176`
  - exclusions.json `7d5c23ce…7356`
  - stations.reviewed.csv `06599d92…9b92`
- v6's selection.json is superseded and is never an input.

Public records on #51 work exactly as in v6:
- Research records only, never an Owner header. Nobody edits or deletes them.
- "not listed yet" means wait and retry. Never repost.
- A refusal ("already ran", "REPEAT", "edited", an anchor that is not the earliest) means stop and report. Do not work around it.

```sh
cd <Engine checkout of the merged v7 PR>
export CORTEX_HOME=<Cortex checkout>
R=/Volumes/DevSSD/Research/SectorResearch/water-temperature
V6=$R/protected-truth-v6
O=$R/protected-truth-v7
DIR='Owner direction (Michael, 2026-12-11, chat to the Mac mini session)'
mkdir -p "$O"
RUN="python3 tools/research/water_temp_protected_truth_v7.py"
```

1. Verify. Stop if the id or hash does not match.

   ```sh
   $RUN verify
   ```

2. Anchor. Post it once, then check it until it is listed. No step runs before this.

   ```sh
   $RUN --post anchor --out "$O/anchor.txt"
   $RUN check-anchor
   ```

   The first line reads `Run anchor: PT-L4-2026-12-11-v7 <anchor> compare,select <protocol sha256>`.

3. Select. This is a result step and opens no values.

   ```sh
   $RUN check-anchor
   $RUN --post select --census "$V6/census.json" --exclusions "$V6/exclusions.json" \
        --stations "$V6/stations.reviewed.csv" --out "$O/selection.json"
   ```

   - The runner posts `Run start:` once and waits for it to be confirmed. Only then does it compute.
   - It then posts `Run result:` once and waits for that confirmation. Leave it running until it prints the result.
   - On INSUFFICIENT_TRUTH, stop here. No value is opened. Report the shortfall, the ranked pool and the SEASON_RULE lakes with their season counts.

4. Step B, only if select printed SELECTED. Each command refuses in any of these cases:
   - the select run is not counted, or its Run result is not confirmed
   - the outcome is not SELECTED
   - the station file is not the pinned one
   - `--owner-direction` is not exactly `$DIR`

   ```sh
   $RUN fetch-forcing --selection "$O/selection.json" --stations "$V6/stations.reviewed.csv" \
        --owner-direction "$DIR" --out "$O/forcing"
   $RUN fetch-results --selection "$O/selection.json" --stations "$V6/stations.reviewed.csv" \
        --owner-direction "$DIR" --out "$O/results"
   ```

   If a fetch fails after any value body arrived, the attempt is TERMINAL. Stop and report it. Never retry.

5. Compare. This is a result step: it posts start and result records the same way as select.

   ```sh
   $RUN check-anchor
   $RUN --post compare --selection "$O/selection.json" --stations "$V6/stations.reviewed.csv" \
        --results "$O/results" --forcing "$O/forcing" --owner-direction "$DIR" --out "$O/compare.json"
   ```

Then:
- Register every file in the folder's manifest.json (sha256, source, retention RECONSTRUCTABLE).
- Register the ledger and its head file as ARCHIVAL.
- Run research-check and close out.

Post one short summary on #51 as a research record, not an Owner header. Include:
- the outcome
- the 5 lakes with their casts and season counts, and the total
- the frozen lakes kept or replaced
- the SEASON_RULE lakes
- if compare ran: per-lake RMSE and bias, the pooled equal-lake RMSE, the per-season pooled RMSE and bias, the failures, and PASS or FAIL
- hashes: protocol, selection.json and compare.json; the ledger anchor and head; and the comment ids

The result is evidence for Michael to approve. A PASS changes no score, rubric, constant or published value. Adopting it is a separate owner decision.
