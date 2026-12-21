# Session record: Lake operator-truth v3, discovery-first (pre-registered; evaluated 2026-12-17, INCONCLUSIVE)

Standards: Rehtac Cortex 3.1.6 @ a785035 (clean), pack sector/engine. Date: 2026-12-16. Host: the Mac mini (`Mac-Mini.local`).
Branch: `research/lake-operator-truth-v3-2026-12-16` off origin/main `b66fcca3`, in the registered worktree
`/Volumes/DevSSD/Developer/Projects/Sector_Engine-wt-truth-v3`. The main checkout was on a sibling session's branch, so this session did not use it.
PR: Sector-Bowfishing/Sector_Engine#324 (evidence only; Michael approved the merge on 2026-12-21, see the last entries below).

## Request and approval
Chat request (2026-12-16, about 22:24Z): "Same approval. Pull the history from sessions 1–3's tables as they land, and run the v3 discovery-first
protocol. Write the protocol and its pass mark before any data is read, and commit it as a draft for Michael's review. The mini runs two jobs at once,
so queue the rest. Keep the 20 GB minimum free. Do not delete anything."
"Same approval" is Sector_Ops #51 comment 7787510262 (Owner approval, Michael, 2026-12-16; read and verified). It allows research and draft PRs on
public read-only sources on the Mac mini. It does not allow publishing, score, rubric or validation-status changes, binding acceptance,
rules/IAM/spend, deletion, or anything on the MacBook Pro.
Sessions 1–3 are the parallel Lake level sessions started at 22:21–22:22Z: USGS (two sessions, a detailed and a short prompt; v3 merges them as `t1`),
other agencies and operators (`t2`), and the 194 no-source lakes (`t3`, outside the frame because they have no Brain value).

## What was done
1. **Protocol first.** `PREREGISTRATION_v3.md` + `.sha256` committed **alone** in `ee5987d5` and pushed (22:30Z), before any table or value was
   read. sha256 `03b551d61358d96feeb2578bb95ea2e170486a2782dbe75da13f46c555bf1286`. The pass mark is v2's, unchanged: per lake n ≥ 14/21,
   ≥ 90 % within 0.5 ft, MedAE ≤ 0.25 ft; fleet V1–V4 on the whole verdict set and on the independent subset.
   The v2 result folder (`operator-truth-v2-2026-11-24`) exists but was **not opened**.
2. **Run ledger anchored** on #51 (comment 7787999926), anchor `6618aeda…`, result step `evaluate`.
3. **Fetch stage** (`08b7ac32`, `01d38d0f`): `run_operator_truth_v3.py` plans the `bound` step offline (254 lakes, 455 series; 35 lakes skipped:
   32 A1-unverified a2w, 3 TVA). It downloads raw readings into a write-once store and computes no comparison. It uses value-blind retries,
   1 s spacing per host, and RFC 9309 robots matching.
4. **Mac mini capacity and disk** (`tools/research/mini_slots.py`, `933fb830`): there are two shared flock slots in `mini-slots/` beside the
   research home, and the rest wait. A 20 GiB floor applies on `/` and on the research volume; below it a job waits, and nothing is deleted.
5. **`bound` fetch DONE** (slot 0, 22:35:51Z–23:09:50Z, attempt 1, 461 requests). 254 lakes, 467 series: 425 OK, 30 NOT_EVALUABLE_ROBOTS
   (all RISE), 10 NOT_EVALUABLE_READER (8 TVA operating guide, 2 HADS daily), 2 A1_UNVERIFIED. CWMS robots.txt parsed and the query form
   allowed; USGS and NWPS robots.txt 404 (allow). Step MANIFEST sha256 `778af0c8…568a`. Registered in the research manifest as item
   `operator-truth-v3-bound-2026-12-16` (sha256-tree-v1 `71dbe9e9…4346`, 468 files, ACTIVE); no comparison computed.
6. **Freeze builder** (`2ac39b4b`): `build_sample_v3.py` (screens D1–D6, §3.3 choice, reachability). No table is admitted yet and no
   `sample_v3.json` exists.

## Findings
- **F1 (decision for Michael): two v3 drafts.** A cloud session opened Sector_Engine#323 at 22:28Z ("DRAFT, not registered") from the same
  approval, under the same protocol id. This session's protocol was anchored first, so the ledger binds `lake-operator-truth-v3` to it.
  Per #323's offline `v3_reachability.py`, the census independence tiers this protocol requires give **about 0 cross-agency lakes**, so this
  protocol's verdict will almost surely be `INCONCLUSIVE`. #323's rules (judged against the series under test, with CWMS ownership
  evidence, and future nights) reach 46–86 against the 45 needed. Recommendation: use #323's design for the verdict, under a new id. Keep this
  registration as the per-lake evidence run and its fetch, slot and disk plumbing. **The evaluation step here is held** until Michael chooses
  (Core: a conflict stops the affected work only). Update 22:43Z: #323 retitled itself **v3b**, so the two ids no longer collide; the
  choice of design for the verdict is still Michael's.
- **F2: the census's robots.txt check is not RFC 9309.** `lake_gauge_census.py` uses `urllib.robotparser`, which applies the *first* matching rule.
  CWMS's robots.txt begins `Allow: /cwms-data/` and then disallows `/cwms-data/catalog/` and `/cwms-data/timeseries/`. Under RFC 9309 longest
  match the catalog is disallowed, but the census treats it as allowed and requests `/cwms-data/catalog`. The query form `/cwms-data/timeseries?…`
  used by the Lake Brain, v2 and v3 is allowed under longest match. v3 has its own longest-match parser with tests. The census was not changed,
  because sibling sessions may be running it. Owner of the fix: the census tool (a separate PR).
- **F3: RISE (`data.usbr.gov`) disallows `/rise/api`.** RISE-primary lakes (28) and RISE truths are not evaluable under v3. v2's runner read RISE on
  2026-11-24; the census recorded the disallow on 2026-12-01.
- **F4: research queue pause flag.** `shared/queue/RESEARCH_PAUSED` (2026-10-26) pauses unattended Claude research agents. This work is attended
  and owner-requested, and its queued jobs are plain scripts, not agents. Recorded, not changed.

## Verification
- `test_operator_truth_v3.py`: 31 passed; `test_operator_truth_v2.py`: 22 passed (research venv; CI runs `jobs/lake-brain/validation`).
- `tools/architecture/tests/test_foundation.py`: 94 passed.
- `run_operator_truth_v3.py verify`: the protocol lock is verified. Ledger `audit()`: anchor confirmed.
- `research-check --repo .`: 85 findings, the same as a near-main worktree (none new after `933fb830`). `research-check` (home): only existing
  wind-brain `HASH_METHOD_UNDECLARED` information. `worktree-check`: the v3 worktree is `KEEP_ACTIVE` (registered, in use). `data-check`: no
  findings in the changed files. Not applicable: `ops-check`, `mission-audit` and `lake-audit` (no Brain runtime, charter or contract changed);
  security checks (no reader, writer, rules or public build changed).

## Independent review
Round 1 of the code against the protocol (separate review agent) was NOT CLEAN, with 3 HIGH, 4 MEDIUM and LOWs, and found no value leak. All were fixed in
`db81b84f`:
- D4 needs a known lake datum (241 of 289 frame lakes have none recorded, so their discovered truths are report-only).
- Unknown robots status is not evaluable.
- Bound truths come only from readable, robots-permitted kinds (Kentucky Lake's TVA operating guide had been chosen as truth).
- robots.txt is fetched through the retry loop.
- Signals abort the ledger attempt.
- The manifest has no per-series reading counts.
- The freeze refuses until bound truths carry their census tier (§3.3 tier 2).
Round 2 found 1 new MEDIUM (the attempt limit held per process, not across runs) plus LOWs, fixed in `1ebf27d4`. Round 3 found 1 MEDIUM (a signal during `begin`), fixed in `d066ca62`. **Round 3 confirmation: CLEAN** (0 HIGH, 0 MEDIUM; 43 v3 tests pass).
**The `bound` fetch that was already running loaded the pre-fix code.** So its manifest records a reading count per series, its robots.txt fetch was
not retried, and a SIGTERM would leave its attempt STARTED (terminal). The freeze reads no manifest; the counts are availability, not values. Its
robots states are in the manifest's `robots` block and are checked before the freeze.

## Not done (and why)
- **t3 admitted, NOT_IN_FRAME.** Session 3's table landed as #325 (head `7ad75eec`, `docs/brains/LAKE_BRAIN_NO_SOURCE_194_2026-12-16.md`,
  sha256 `41a89fe4…0b40`). Its lakes have no runtime binding, so no Brain value to judge (§2): recorded in `ADMISSIONS_v3.json`, nothing fetched.
- **Duplicate USGS sessions resolved (Michael, chat, 23:2xZ): "Gauge inventory one".** "USGS lake-level gauge inventory" finishes the
  USGS table (t1); "Lake level USGS readings" was asked to stand down without deleting anything. Both messages relayed with his words.
  **Then conflicting:** the gauge-inventory session reported that Michael had picked "This session (Recommended)" in the other session's own
  question. The stand-down was withdrawn; the gauge-inventory session is asking Michael directly. t1 comes from whichever he confirms.
  **Settled:** Michael answered in the gauge-inventory session ("This session"), matching his answer here. Branch `cortex/lake-usgs-sites-2026-12-16`
  delivers t1 as a per-series CSV (lake_id, agency_cd, series_id `USGS-<site>:<pcode>`, value_kind, datum and datum_source, robots_status,
  cadence, operator_independence and reason) in a draft PR with its sha256, before 2026-12-21T00:00Z.
- **t1 admitted** (#327, head `9cd5245f`, CSV sha256 `8779689e…5e12`, 2,652 rows). `adapt_tables_v3.py` mapped it offline onto the
  normalized row (`discovered_t1.json`, sha256 `1e4a5dff…9f22`, committed in `b3223653` before any of its values was read): 1,517 rows in
  the frame (241 lakes); census D1 class and D2b tier computed by `lake_gauge_census.py` from census-run-1's stored metadata (289/289
  outlines verified by hash). Preview: **no t1 row is a verdict candidate** (session independence `unclear` and census tier
  `UNCERTAIN`/`INDEPENDENT_SITE` at best); verdict set 5 lakes, independent subset 0, verdict not reachable, as F1 predicted.
  The `t1` fetch (356 report-only series, 136 lakes) was queued at 23:52Z in slot 0.
- **F5: datum constants with large stated uncertainty.** For stage series the protocol's D4 accepts the site's published gauge-datum
  altitude as the constant; NWIS states accuracies up to ±10 ft for some of them, and the protocol sets no accuracy limit. Report-only
  rows are unaffected; a verdict truth with such a constant would fail on the constant, not on the Brain. A successor protocol should
  cap the stated accuracy (for example ≤ 0.1 ft). Recorded, not changed (the protocol is locked).
- **F6: bound CWMS coordinates come from census run 1**, whose CWMS location catalog requests (`/cwms-data/catalog/…`) are disallowed by
  CWMS's robots.txt under RFC 9309 (F2). v3 reuses the stored coordinates and sends no such request; whether to keep using them is
  Michael's call.
- **F7: the Cortex gap id CG-3.1-29 was used twice** (this session and #327's session, both on 2026-12-16). Recorded; renumbering is a
  Cortex-log tidy for whoever merges second.
- **Review round 4** (independent agent, on `b3223653`): MEDIUM 1, the adapter recorded a stage gauge's datum altitude (alt_va, stage →
  site datum) as D4's cross-datum constant, so a NAVD88 stage row on an NGVD29 lake passed D4; MEDIUM 2, a stale test; three LOWs (robots
  parse, a weak uncommitted-mapping test, the plan not requiring the screens to be committed). All fixed in `8c1fd4b1`; `discovered_t1.json`
  revised as r2 (sha256 `8f82c039…70ac`, recorded in the table's `revisions`) before any t1 value was opened. The r1 and r2 mappings plan
  the same 356 series with the same offsets (checked), so the running t1 fetch, which planned from r1, is unaffected; 68 report-only rows
  gain the D4 reason; no status or verdict count changes.
- **t2 admitted** (#328, head `3a48ce7e`, `LAF-2026-12-16.2.table.csv` sha256 `a29f7dd5…c109`, the table the session designates; its
  superseded run .1 is not admitted). Mapping `discovered_t2.json` (sha256 `952f3de0…8c53`) committed in `0c437bd4`. 644 in-frame rows:
  582 EXCLUDED (mostly NWPS = NWS redistribution under the census rule, or not independent by the session's own mark), 44
  NOT_EVALUABLE_ROBOTS, 18 NOT_EVALUABLE_READER (no committed v3 reader for any t2 publisher; the few the session found usable, TWDB and
  Colorado CDSS, are `UNCERTAIN` by its own mark, so a reader could not make them verdict truths). The `t2` fetch step ran with an empty
  plan (DONE, 0 requests). **All three tables are admitted; no discovered row is a verdict candidate.**
- **Review round 5** (independent agent, on `8c1fd4b1` and `0c437bd4`): no HIGH. MEDIUM, t2's `OPERATOR_FEED` label was turned into an
  exclusion, hiding usable operator feeds from the report (now `unclear`, report-only or not-evaluable). LOWs: `equalsBound` now covers
  rise/tva; the census tier is computed only for providers the census rules give an origin (no invented origin); D5 access wording; D4 now
  accepts a constant only when it names exactly the two datums (`datumConstantLinks`; latent, no row has one); the fetch plan requires every
  input module and the rules to be committed; `unittest.main()` moved to the end. `discovered_t2.json` revised as r2 (sha256 `2a421c28…8dc8`);
  t1's mapping is unchanged (`--check`); plans unchanged (t1 356 series, t2 none); verdict set 5, independent 0.
  Verification review of `70d3d609`: **CLEAN** (81 tests, both `--check`s, both plans); its optional nit (carry `datumConstantLinks` into
  the sample) applied.
- **F7 (updated): CG-3.1-29 was used three times** on 2026-12-16 (this session, #327 and #328).
- **`t1` fetch DONE** (slot 0, 2026-12-16T23:52:39Z–2026-12-17T01:20:41Z, attempt 1, 364 requests, all to `waterservices.usgs.gov`,
  robots.txt 404 = allow). 136 lakes, 356 series: 355 OK, 1 FETCH_ERROR; 1,161 plan rows skipped (711 NOT_EVALUABLE_READER, 357 EXCLUDED,
  93 NOT_EVALUABLE_VALUE). Step MANIFEST sha256 `9916fe8c…8c5c`. Registered as research item `operator-truth-v3-t1-2026-12-16`
  (sha256-tree-v1 `712a1534…a466`, 357 files, ACTIVE); the empty `t2` step as `operator-truth-v3-t2-2026-12-16` (`bd5e9a05…bf43`, its
  MANIFEST only). Only statuses and error texts were read; no reading was opened and no comparison computed.
- **F8: a truncated response is not retried.** The one FETCH_ERROR is the Lake Tahoe NV candidate `usgs:10336715:00065`,
  `IncompleteRead` while reading the body. `Transport._once` catches `URLError`, `TimeoutError` and `OSError`, but `http.client.IncompleteRead`
  is an `HTTPException`, so it escaped the value-blind retry. The step completed with outputs recorded, so under §5.2 it is final and
  the series stays FETCH_ERROR (it is report-only, not a verdict candidate, so the verdict set is unaffected). The runner is frozen
  for this protocol; the fix (treat `http.client.HTTPException` as a transport error) is for a successor protocol's runner.
- The freeze waits on the census tier of the bound truths being wired in, and the evaluation waits on F1 (#324 vs #323).
- **CI on #324** (after `6fd3aaf3`): two jobs failed. (a) `python-jobs`: the pinned-read test needed PR #327's commit, which CI's checkout
  does not have. The test now builds its own temporary git repo (read at the commit, wrong hash refused, missing commit refused) and
  `read_pinned` turns a missing commit into a REFUSED message. (b) `foundation / architecture`: invariant 8, the adapter held the tables'
  `docs/brains/…` paths as literals. The pins (pr, commit, path, sha256) are now read from `ADMISSIONS_v3.json`, which already held
  them, so the duplicate is gone. Both `--check`s are unchanged, byte for byte, and 82 operator-truth tests pass.
  Independent review of `c4f94de8`: CLEAN (same spec content, non-ADMITTED and duplicate rows refused, no leftover name). Its three
  LOWs were applied: pins now take precedence over the adapter's metadata and an overlap is refused; a missing pin is a REFUSED message,
  not a KeyError; the test repo commits with `commit.gpgsign=false`.
- **F9 (decision for Michael): `discovered_t1.json` is 2.8 MB**, over invariant 15's 1 MB limit; 2.3 MB even as compact JSON. The
  exception schema allows only `LEGACY_BASELINE` (untrue) or `APPROVED` (Michael's). Shrinking or compressing it would remove a tracked,
  hash-pinned file that the t1 fetch's provenance names, and this run is told not to delete anything. So the check stays red on this
  DO-NOT-MERGE draft. Options: an `APPROVED` exception (research data, generated by `adapt_tables_v3.py t1`, rebuild with `--check`), or
  a gzip copy whose decompressed sha256 equals r2's `8f82c039…70ac`, replacing the JSON.
  CI on `c6b70262`: `python-jobs`, `python-platform` and `lake-geometry` pass. `foundation / architecture` (2 tests) and `registered
  Brains` (P18 architecture gate, baseline drift) fail, all on this one finding.
- **F1 decided (owner, in this session's chat, 2026-12-17): "This one (#324)".** The evaluation uses this protocol, not v3b (#323).
- **Tier 2 wired in.** `adapt_tables_v3.bound_tier_lookup()` gives the census independence (`lake_gauge_census.independence()`, LGC-2026-12-01.1)
  of each bound `CROSS_AGENCY` verdict-eligible truth against the lake's other bound series. It uses stored metadata only: census-run-1 targets
  and CWMS locations, plus the pinned t1 table's USGS coordinates. `build_sample_v3.py` now freezes only with `--census-dir`. Three truths
  are affected: Fern Ridge Reservoir OR `usgsDaily:14168000:62614`, Flathead Lake MT `usgsDaily:12371550:00062` and Lake Milton OH
  `usgsDaily:03091000:62615`. All three are **UNCERTAIN**, because each lake also binds an unlabelled CWMS series (D2(b): any pair with one
  is UNCERTAIN), and some bound gauge locations are unknown. So they stay tier 3 and the independent subset stays 0. The unlabelled-origin
  reason alone gives UNCERTAIN, so F6's coordinate question does not change this result.
  Independent review of `aa4ae937`: CLEAN (every truth-readable bound kind keys onto the census targets; tier 2 cannot be given
  wrongly). Its LOWs were applied: pilot lakes get no tier (the census targets use their hand-written binding, while §3.1 uses the
  generated record); the bound field is `boundCensus`, not `censusTier`; the sample records the census run's sha256; lookup tests were added.
- **Evaluation implemented** (`run_operator_truth_v3.py freeze | evaluate | confirm-result`). `freeze` writes FREEZE_v3.json once. It
  requires the sample to equal the rule's output, every table decided and every pinned file committed; it pins §5.3's files plus the
  modules and rules they import. `evaluate` requires the freeze to be committed, pushed and unchanged, and takes each fetch step's
  COMPLETED attempt from the ledger, with its MANIFEST hashing as recorded. It reads only stored readings, each file checked against its
  manifest hash, and applies the recorded offsets. It uses v2's matching, per-lake class and verdict functions, whose constants are
  asserted equal to the pass mark, with v3's 21 nights. Ledger flow: bind inputs, begin, post and confirm `Run start:` on #51, compute,
  write outputs once, record outputs, complete, post and confirm `Run result:`. Outputs: result JSON, per-candidate CSV (verdict,
  report-only and not run, with tiers and D1–D6 reasons) and a summary, in `operator-truth-v3/result/attempt-<run>/`. 94 tests pass.
- **Review of `6498a331` (independent): not clean; all fixed before the freeze.** HIGH: (1) a kill while waiting for the `Run start:`
  comment left the attempt open for good. SIGTERM/SIGHUP now raise as in `cmd_fetch`, and ledger writes run with signals held. (2) One
  `gh` failure at `complete()` orphaned the result; ledger calls after compute are now retried (`retry_ledger`). MEDIUM: an abort could
  follow compute, which the ledger forbids, so it now aborts only before compute returns. Pending #51 texts are per attempt. Duplicate
  series ids (Indian Lake NY `usgsDaily:01314500:62614`, two statistics) loaded the same file, so a stored file is now used only if its
  recorded `ref` equals the frozen candidate's exactly, and the truth is identified by identity. LOW: rule-skipped candidates (TVA guide,
  HADS, RISE) are listed as not run, not INSUFFICIENT; a preflight before `begin` checks value and truth presence and refuses datum
  constants (none exist). 101 tests pass. Blind check, from plans only: every runnable frozen reference (192 value, 186 bound,
  356 t1) equals the reference its fetch plan stored; the bound plan inputs are unchanged and t1 was planned from r1.
  Verification review of `fb813767`: CLEAN. Its LOWs were applied in `689fff0f`: signals are held from compute to `complete()`, and
  truth membership is checked in the preflight.
- **Freeze** (§5.3): `sample_v3.json` (`5fd7921f`, sha256 `83345d05…08e2`) and `FREEZE_v3.json` (`27f41c9c`, sha256 `d30380fb…7338`)
  were committed and pushed before the evaluation. Stated beforehand: frame 289 lakes, verdict set 5 (a2w 2, cwms 3), independent
  subset 0, V1 not reachable. `sample_v3.json` is 2.2 MB, so F9 now covers two files.
- **Evaluation** (§5.4): run 1, counted (ledger `evaluate/all`: STARTED, START_CONFIRMED, OUTPUTS_RECORDED, COMPLETED with counted
  true, RESULT_CONFIRMED). `Run start:` #51 comment 7796786197 and `Run result:` #51 comment 7796798507 were each posted once. It ran
  detached on the Mac mini at 05:59–06:00Z. **Verdict INCONCLUSIVE**: V1 is not met on the verdict set (5 scored, need 45) or on the
  independent subset (0). All 5 verdict lakes PASS, 105 of 105 lake-nights within 0.5 ft: Catahoula LA, Fern Ridge OR, Flathead MT,
  Kissimmee FL, Lake Milton OH, all tier-3 truths. Report-only, never in the verdict: 525 pairs, 197 PASS, 245 FAIL, 83 INSUFFICIENT. 217 of the 236
  failing t1 pairs carry a D4 datum flag, and most of the other 19 are gage-height series (stage, not elevation), so these failures
  mostly measure reference mismatch, not Brain error. No validation value proposed; nothing published or changed. The result folder is
  registered as research item `operator-truth-v3-result-2026-12-17` (sha256-tree-v1 `f9564aff…bce`); manifest task DONE.
- **F9 decided (owner, 2026-12-18, Sector_Ops #51 comment 7829886722, item 3): a hash-pinned exception for exactly
  `discovered_t1.json` and `sample_v3.json`.** Recorded as `APPROVED` with their sha256 in `tools/architecture/large_file_exceptions.json`
  by the approved-work runner (cloud session; Cortex not available there). The report now flags an `APPROVED` file with no pin or with changed
  bytes. The 1 MB rule is unchanged for every other file, and neither data file was touched. He did not approve merging #324.
  Main was merged in so that the certification record could be re-run. That brings main's robots.txt fix (#329) to
  `tools/research/lake_gauge_census.py`, so this one file no longer equals its `FREEZE_v3.json` pin. The evaluation was already complete;
  the exact frozen code is commit `b16997b9`. Nothing was re-run.
- **2026-12-19: main merged in again to clear the conflicts (approved-work runner, cloud session; Cortex not available there).** Both sides'
  `CORTEX_GAPS.md` rows are kept, and the certification record was re-run for the merged code. No evidence file was touched, and nothing was
  re-evaluated. Main now holds #327 and #325 in later forms than the freeze admitted: the t1 table is a rebuilt `.csv.gz`, and the t3
  document changed (`NOT_IN_FRAME`, never used by v3). The tools read tables at their pinned commits, never from the working tree, and the
  bytes at `9cd5245f` and `7ad75eec` still match their pins. `lake_gauge_census.py` also has main's later census changes, so it is still the one file that differs from its
  freeze pin; the frozen code stays `b16997b9`. #324 is not merged: that is still Michael's decision.
- **2026-12-21: Michael approved merging #324 as evidence only** (Sector_Ops #51 comment 7904478184, item 3): merge main in first, re-run the
  Brain certification, use a merge commit and not squash. The Mac mini helper merged main (`ec8d2266`) in. Only the generated certification
  and engineering-status records conflicted; both were re-run, not hand-edited. No evidence file was touched and nothing was re-evaluated.
  The verdict stays INCONCLUSIVE, and no score or status changes.
- Nothing deleted. No status, score, rubric, binding, accepted list, live setting or database changed. Nothing on the MacBook Pro.

## Closeout
`lake-brain/closeouts/2026-12-16-operator-truth-v3.md` in the research home (written 23:20Z, updated 2026-12-17T01:30Z with the t1 and t2 steps;
research-check --closeout: 0 findings; updated after the evaluation, research-check --closeout: 0 findings; task DONE).

## Cortex gaps
CG-3.1-29 (below, in `CORTEX_GAPS.md`).
