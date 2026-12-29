# Learn, then trim: what each Brain keeps (plan, 2026-12-29)

**Status: PLAN ONLY. Nothing has been deleted, trimmed, moved, uploaded or created.** Michael approves this plan first ([Sector_Ops #51 owner request 8166625227](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8166625227), from his ["Yes 100%"](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8166609463)). No score, rubric, validation status, switch or customer screen changes with this file.

**Sources.** Mac mini and SSD sizes come from the helper's read-only measurement ([8170099911](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8170099911), 2026-12-29 01:11Z). Knowledge release sizes come from each `brains/<brain>/brain.json` and its `knowledge-release.json` on main (`7267ef35`). Job wiring comes from Sector-Pulse `service/sector_pulse/jobs/catalog.json` (main `eb42600`). Bucket prices are Google Cloud list prices as far as I know (Standard, us-central1, about $0.020 per GB a month). They were not checked against the bill.

**Not measured:** anything in Google Cloud today, the size of each sealed test set held off the repo, and whether every raw set has been learned from. Where the plan depends on one of these, it says so.

## The rule this plan uses

A Brain keeps four things, and only the first one is needed to run:

1. **What it learned:** its knowledge release (settings, per-lake corrections, fitted tables). It is pinned by hash, packaged in the Engine image or held in a private bucket. A production Brain reads nothing else of its own.
2. **Summaries:** daily error and bias per lake, publish history. Small, kept forever, and enough to show the Brain getting stronger.
3. **A sealed test set:** a fixed slice it never learns from. Kept forever, never trimmed, never read before its unseal date.
4. **Raw data, for a window only.** It is learned from and summarized, then dropped. Raw data that can't be downloaded again is copied off the Mac first, and is dropped from the Mac only after that copy is checked file by file.

## Per Brain

### Lake level (production)
- **Learned and kept:** `lake-knowledge-2026-11-26.1`, 0.65 MB, in the image. Species presence release in `gs://sector-lake-brain` (presence/latest.json).
- **Summaries:** the prediction ledger (`gs://sector-lake-brain/predictions/…`, one small file a run) and publish records for `gs://sector-brain-history` (planned at under 50 MB a year; that bucket **does not exist yet**, per `docs/architecture/data/DATA_RETENTION_AND_ROLLBACK.md`). Ledger size not measured.
- **Sealed test:** the operator-truth set (`LAKE_BRAIN_OPERATOR_TRUTH_PREREGISTRATION.md`). Size off-repo not measured.
- **Raw window:** keep the **newest** baseline version (0.03 GB for all 285 lakes) plus one version a month. Drop the other daily versions (most of today's 0.80 GB) once each one is in the bucket archive. USGS, USACE and USBR readings can be downloaded again. TVA can't (see Water Temp).
- **Mini/SSD:** job data 1.00 GB → about 0 once the archive lives in the bucket. Research 4.55 GB → about 3.45 GB if the 1.1 GB `analysis/tmp` turns out to be scratch (not checked).

### Water Clarity (production)
- **Learned and kept:** `water-clarity-knowledge-2026-10-20.1`, 14 KB, in the image.
- **Summaries:** publish records, meant for `gs://sector-brain-history` (not created yet). Size not measured; a few KB a publish by design.
- **Sealed test:** none recorded separately. The H1 shadow output (under 0.001 GB) is its evidence so far.
- **Raw window:** none needed. It reads the Engine service, the public `gs://sector-lake-surface` and the Brain database, and keeps nothing on the Mac.
- **Mini/SSD:** job data 0 → 0. Research 0.92 GB, unchanged (public satellite inputs, can be downloaded again; a 90-day window is enough if it grows).

### Water Temp (production)
- **Learned and kept:** `water-temp-knowledge-2026-11-03.1`, 22 KB, in the image.
- **Summaries:** publish records (same bucket, not created yet) and per-lake RMSE checks. Size not measured; small.
- **Sealed test:** the protected-truth sets (`docs/brains/water-temp-protected-truth-v1`…`v8`, protocols in the repo, 60 KB for v8). Their held-out readings off-repo were not measured. Never trimmed.
- **Raw window:** satellite and skin-temperature test inputs (0.02 GB) can be downloaded again: 30 days after each test is scored. **The TVA dam archive (0.07 GB) is kept forever** (see "Can't be downloaded again").
- **Mini/SSD:** 0.09 GB → about 0.07 GB (the TVA archive stays; a copy also goes to the bucket). Research 3.48 GB, unchanged.

### Wind (not production yet)
- **Learned and kept:** `wind-knowledge-2026-10-20.1`, 8 KB, in the image. Live store `gs://sector-wind-candidate/wind/v1`.
- **Summaries:** the bake-off's condensed (`normalized/`) files, 0.44 GB for everything since October. Keep forever.
- **Sealed test:** H2, sealed until 2027-01-01. Copies may sit in the older Wind folders (0.21 GB). **Nothing in those folders is read or trimmed before then.**
- **Raw window: 14 days** (about 3 GB at 0.21 GB a day). A 90-day window would be about 19 GB, more than Wind holds today, so it wouldn't trim anything. Before any raw file older than 14 days is dropped:
  1. a check that `normalized/` holds every point, hour and field the Wind tests read from that raw file. The collector keeps QC-withheld values only in raw, and MADIS raw covers stations the tests don't use;
  2. a create-only copy of the raw files to the existing research-backup bucket (`wind-brain/` prefix), checked by hash.
- **Mini/SSD:** `wind-bakeoff` 13.50 GB → about 3.5 GB. Live job 0.06 GB, unchanged. Older and test runs 0.21 GB: unchanged until H2 is unsealed. Research 3.61 GB, unchanged.

### Sector Intelligence
- **Learned and kept:** `sector-intelligence-knowledge-2026-10-20.1`, 12 KB, in the image. It combines other Brains' outputs and keeps no raw data of its own.
- **Summaries:** SI-NOW score records (posted on #51; KB-sized). **Sealed test:** the SI-NOW registered runs. **Raw window:** none.
- **Mini/SSD:** 0 job data; research 0.05 GB, unchanged.

### Fish
- **Learned and kept:** the biology bundle in `gs://sector-biology-private/biology/v1` (size not measured). Approved 39-lake presence list (in the repo).
- **Summaries and sealed tests:** the frozen, hash-pinned lists (FISH-SPAWN-LIST-1/2, FISH-PRESENCE-LIST-1/2/3), all in the repo; size not measured, KB-sized files.
- **Raw window:** source surveys are public and can be downloaded again; keep the hashed copies the frozen lists point to, drop working copies after 90 days.
- **Mini/SSD:** research 0.62 GB, about unchanged.

### Depth
- **Learned and kept:** `depth-knowledge-candidate-2026-10-20.1`, 1.2 MB, in the image (not approved).
- **Summaries and sealed test:** DEPTH-SAT-SHARE-1 and the wider backtest records (in the repo; size not measured).
- **Raw window:** bathymetry and satellite inputs are public: 90 days after a test is scored.
- **Mini/SSD:** research 1.61 GB, about unchanged.

### Vegetation
- **Learned and kept:** `vegetation-knowledge-candidate-2026-10-20.1`, 0.24 MB, in the image (not approved).
- **Summaries and sealed test:** the per-lake readings with acquisition dates, and the single-use backtests (records on #51; size not measured).
- **Raw window:** Sentinel-2 scenes can be downloaded again: 90 days. The 3.3 GB `analysis/tmp` is dropped after a check that nothing points into it.
- **Mini/SSD:** research 6.62 GB → about 3.3 GB.

### Generation (within Lake)
- **Learned and kept:** `generation-knowledge-candidate-2026-12-27.1`, 0.39 MB, in the image.
- **Summaries and sealed test:** DAM-RELEASE-RETRO-2026-12-28 (in the repo; size not measured).
- **Raw window:** Army Corps release records can be read again; nothing kept on the Mac. **Mini/SSD:** 0 → 0.

## Mac mini and SSD, today versus after (GB)

| Item | Today | After |
|---|---|---|
| Pulse job data on the SSD (all Brains) | 14.9 | about 3.9 |
| Brain research files on the SSD | 21.5 | about 17.1 |
| Old Pulse `job-data` on the internal disk | 14.67 | 0, after the checked off-Mac copy |
| `~/Sector/transfer` on the internal disk | 4.81 | 0, after the checked off-Mac copy |
| **Brain-related total** | **about 55.8** | **about 21** |

Not tied to one Brain, and not in the totals: `sector-now-tests` 51.8 GB (49.7 GB of it a public US water map that can be downloaded again), helper build folders 9.4 GB, Pulse run outputs 3.4 GB (Pulse already keeps 14 days). These are the largest single items, but they are outside this plan's scope; they are listed for Michael to decide.

**Before the internal copies go:** the helper compared names and sizes only, and 79 files differ in size from the SSD copy. The SSD is on the same Mac, so it is not a second copy. The step is: compare contents by hash, upload a create-only copy to the research-backup bucket, check it by hash, and only then delete.

## Can't be downloaded again

| Data | Learned from and summarized? | Before anything is dropped |
|---|---|---|
| **TVA dam readings** (TVA shows only the last ~8 hourly rows) | Read by Lake and Water Temp; never trimmed, so nothing is at risk today | Keep forever. The cloud archive job `water-temp-tva-archive` has been **PAUSED since 2026-10-14**, so the bucket copy likely stops there and **the Mac mini may hold the only copy since then** (not checked). Upload the local archive create-only to `gs://sector-water-temp-archive` |
| **Part of `wind-bakeoff` raw** (sources keep data for a limited time) | Partly: `normalized/` holds the rows, but coverage of everything in raw is not checked | Coverage check, then a checked copy in the research-backup bucket, then the 14-day window |
| **Wind sealed H2 values** | No: sealed until 2027-01-01 | Nothing read or trimmed before then |
| **Wind snapshot 2026-10-15** | Already in the research-backup bucket, checked by SHA-256 (preservation plan §7) | Data after 2026-10-15 14:13Z is not in that snapshot |

## The three production Brains: moving their working data off the Mac

This is about their **data**, per Michael's 2026-12-28 14:17 CT rule, not about where they run.

| Brain | Working data on the Mac today | What moving it needs | Bucket cost a month |
|---|---|---|---|
| Lake level | Its history archive, `{data}/archive` (1.00 GB) | (a) one create-only upload of the archive to `gs://sector-lake-brain`, checked by hash; (b) point `lake-central` at `--archive gs://sector-lake-brain` (the runner already accepts a `gs://` archive; small Pulse catalog change); (c) **a write credential for Pulse on that bucket: IAM, Michael only** | under $0.03 (about 1 GB, less after trimming) |
| Water Clarity | None | Nothing | $0 |
| Water Temp | None in its own job. It shares the TVA archive (0.07 GB), written only on the Mac since 2026-10-14 | (a) one create-only upload of the local TVA archive to `gs://sector-water-temp-archive`; (b) either Pulse writes the archive to the bucket (**needs a write credential: IAM, Michael only**) or the paused cloud job is resumed (**about $1.60 a month, and resuming is Michael's call**) | under $0.01 for storage |

**The moves above need no new bucket:** `gs://sector-lake-brain`, `gs://sector-water-temp-archive` and the research-backup bucket (made under CERT-4 on 2026-10-15) exist. **The summaries' home, `gs://sector-brain-history`, does not exist yet** (`DATA_RETENTION_AND_ROLLBACK.md`); until it is created, the Lake ledger stays in `gs://sector-lake-brain` and the other summaries stay in the repo and on #51. Creating it is decision 7 below. The off-Mac copies of Wind raw (up to 13.5 GB) and the internal duplicates (19.5 GB) would cost about $0.27 and $0.39 a month in Standard storage. **All buckets together, including `sector-brain-history` at under 50 MB a year: under $1 a month** (list prices, not checked against the bill).

## Decisions for Michael (yes or no)

1. Adopt the rule above (learned release + summaries + sealed test kept forever; raw for a window only; non-reloadable raw copied off the Mac and checked first)?
2. Wind raw window of **14 days**, after the coverage check and the checked bucket copy?
3. Upload the internal `job-data` and `~/Sector/transfer` copies to the research-backup bucket (about $0.39 a month), check them by hash, then delete them from the Mac?
4. Lake: give Pulse a write credential on `gs://sector-lake-brain` so its archive lives in the bucket (IAM)?
5. TVA archive: a Pulse write credential on `gs://sector-water-temp-archive` (IAM), or resume the paused cloud job (about $1.60 a month)?
6. Vegetation `analysis/tmp` (3.3 GB) and Lake `analysis/tmp` (1.1 GB): drop after a check that nothing points into them?
7. Create the planned private `gs://sector-brain-history` bucket for publish records and score history (a few cents a month)?

Each yes is carried out by the session it names, with the deletion steps listed on #51 before they run. Nothing in this plan is approved by this file.
