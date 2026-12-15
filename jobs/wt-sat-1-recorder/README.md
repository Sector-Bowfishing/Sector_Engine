# wt-sat-1-recorder (collector, Mac mini / Sector Pulse)

Keeps an hourly copy of the published Water Temp state of the 10 scored WT-SAT-1 lakes. In WT-SAT-1 scoring (from 2026-12-24), M is the published `modelCurrentF` of `lakes/{lakeKey}/states/waterTemp` (draft, Arms M). The RTDB keeps only the latest state, so without this copy there is no M history to score.

- **Approval:**
  - Michael, chat 2026-12-15, recorded on Sector_Ops #51 comment 7722552548: a local Pulse/launchd job on the Mac mini, read-only, no cloud job.
  - `modelCurrentF` is confirmed in the same comment.
- **Access:**
  - One read-only GET per lake per run, using the Brain database READ token Pulse already mints and passes as `BRAIN_ACCESS_TOKEN` (Keychain `brain-rtdb-read-token`).
  - It writes nothing to the database, a bucket or the cloud, and needs no new credential, IAM, rule or cloud resource.
- **Lakes:**
  - The 10 scored lakes of the frozen list (sha256 `00095502…4d10`), hard-coded, because the Pulse sandbox cannot read the research folder.
  - A test checks them against the draft's Frozen values table.
- **Files under `--data`:**
  - `YYYY/YYYY-MM-DD.jsonl`, one line per lake per read (UTC day). Each line holds the read time, the HTTP status or error, `modelCurrentF`, `lakeLocalDate`, `lakeTimeZone`, `kind`, the raw state and its sha256. A failed read is recorded too.
  - On the first run of a new UTC day, the job seals each finished day. It writes `YYYY-MM-DD.jsonl.sha256` (created exclusively), makes the day file read-only, and appends to `chain.sha256` (date, day sha256, running chain hash). It never appends to a sealed day.
  - After `--until` (default 2027-05-01T12:00:00Z) the job still seals finished days but reads nothing more.

```bash
BRAIN_ACCESS_TOKEN=... python3 record.py record --data /tmp/wt-rec
python3 record.py verify --data /tmp/wt-rec     # every sealed day against its .sha256 and the chain
python -m pytest -q
```
