# wt-sat-1-recorder (collector, Mac mini / Sector Pulse)

Every hour, runs the Water Temperature Brain as a dry run for the 10 scored WT-SAT-1 lakes and keeps its value write-once. In WT-SAT-1 scoring (from 2026-12-24), M is the WaterTempBrainJob dry-run `modelCurrentF` (draft, Arms M).

- **Decision:**
  - Michael, chat 2026-12-15, recorded on Sector_Ops #51 research record 7724213844 ("Brain job, dry run").
  - The published RTDB state of these lakes is not refreshed, because `water-temp-central` runs only the five pilot lakes; at the pre-check it was dated 2026-10-13.
  - #51 7722552548: a local Pulse/launchd job on the Mac mini, no cloud job.
- **How:**
  - Each run calls `brains/water-temperature/runtime/artifact_entry.py --job <WaterTempBrainJob> --lake …×10 --artifact-dir WORK/store --emit WORK/brain-artifact.json`. That is the same dry-run artifact mode `water-temp-central` uses, with the same release build (`publication.waterTempJobBinary`).
  - The artifact stays in this run's own folder. It is never handed off (`central_handoff`), published, uploaded or written to a database.
  - The output is deliberately not named `{out}/artifact.json`, so Pulse does not turn it into a candidate.
- **No `--read-rtdb`, no credential:**
  - With `--read-rtdb` the job reads only `brains/water-temp`, the registry entry. That entry decides which `activity/*` events the run emits.
  - Each lake's state, including `modelCurrentF` and `lakeLocalDate`, is computed only from that run's fresh inputs: sensor, nearby gauge, and the surface-energy-balance model on Open-Meteo forcing (`WaterTemperatureBrainRunner.run`, `fetchInputs(for:)`).
  - So the stale 2026-10-13 states have no effect, and the job needs no token.
  - The network reads are the Brain's own public inputs (USGS, USACE CWMS, Open-Meteo).
- **What is recorded:**
  - One JSON line per lake per run in `YYYY/YYYY-MM-DD.jsonl` (UTC day): `modelCurrentF`, `lakeLocalDate`, `lakeTimeZone`, `kind`, the whole state and its sha256.
  - Each line also carries the artifact's sha256, id and `generatedAt`, the job binary's sha256, and the Engine commit (`SECTOR_ENGINE_COMMIT`).
  - A failed run or a missing lake is recorded as a line too.
- **Sealing (resumable):**
  - On the first run of a new UTC day the job seals each finished day. It writes `YYYY-MM-DD.jsonl.sha256` (created exclusively), makes the day file read-only, and appends to `chain.sha256` (date, day sha256, running chain hash).
  - The chain line is the commit point. A crash at any step is finished by the next run, giving the same chain as without the crash: a malformed or cut-short `.sha256` on a day that is not in the chain yet is treated as a crash and rewritten, a matching `.sha256` not yet in the chain is committed, a chain line cut short is dropped and rewritten. A complete `.sha256` that does not match its day file is refused (that is tampering, not a crash).
  - A crash leaves at most one sealed day outside the chain. If `chain.sha256` is missing, cut short, or more than one sealed day is outside it, `record` stops (`REFUSED`, exit 1) so the accident is looked at; run `verify`. This catches accidents only. It does not stop someone who deliberately deletes the chain and several `.sha256` files (or rewrites days and recomputes everything): the next run would seal what is left as if it were new.
  - It never appends to a sealed day. If the clock goes back onto a sealed day the run writes nothing (`CLOCK_BEHIND`, exit 1); earlier within the same day it records, with a warning.
  - After `--until` (default 2027-05-01T12:00:00Z) it still seals finished days but runs nothing more. Run `record` once more after the window (on a later UTC day) so the last days get sealed.
  - A clock wrongly set forward can seal the current day early (it is "finished" by that clock); a correct clock afterwards then gets `CLOCK_BEHIND` until the real date passes the sealed day. The lines' `readAtUtc` shows what happened.
- **Appends:** each run's lines go out in one `os.write` on an `O_APPEND` descriptor. A last line left without a newline by a crash is closed and followed by a `PARTIAL_LINE_BEFORE` flag line (also before sealing), never merged into.
- **Warnings and errors:** an unset `SECTOR_ENGINE_COMMIT` is recorded as a warning on every line. A non-finite `modelCurrentF` is an error line; any other non-finite number in the state is stored as `null` with a warning, so sealed lines stay strict JSON.
- **`verify`** never raises on bad content. It reports: a missing or cut-short chain, malformed chain lines, a chain entry without its day file or `.sha256`, a `.sha256` not in the chain, a link or order break, and any finished day that is not sealed. It prints the chain head (`chainHead`).
- **External anchor (the only control against deliberate rewriting):** the chain head is posted weekly on Sector_Ops #51. The chain only means something if someone compares its head (`verify` prints it) with those posts: a deliberately rewritten history gives a valid-looking chain, and only a head that differs from a posted one exposes it.
- **Locking:** `record` holds a non-blocking exclusive `flock` on `DATA/.record.lock`; a second recorder on the same data gets `LOCKED` (exit 1) and writes nothing. `verify` is read-only and takes no lock.
- **Interrupts:** SIGTERM (Pulse stopping the run) and KeyboardInterrupt unwind through a `finally` that kills `artifact_entry`'s whole process group, so no Swift job is left running.
- **Lakes:**
  - The 10 scored lakes of the frozen list (sha256 `00095502…4d10`) are hard-coded, because the Pulse sandbox cannot read the research folder.
  - A test checks them against the draft's Frozen values table.
- **Run time:** `water-temp-central` takes about 4 s for 5 lakes, so about 10 s is expected for 10. `artifact_entry` is given 240 s, under Pulse's 300 s; it runs in its own process group, which is killed as a whole (the Swift job too) on timeout.

```bash
python3 record.py record --data /tmp/wt-rec --job /path/to/WaterTempBrainJob --work /tmp/wt-rec-run1
python3 record.py verify --data /tmp/wt-rec     # every sealed day against its .sha256 and the chain
python -m pytest -q
```
