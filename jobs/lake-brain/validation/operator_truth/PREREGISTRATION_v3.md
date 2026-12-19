# Lake Brain: operator-truth validation v3, discovery-first (`lake-operator-truth-v3`): pre-registration

**DRAFT for Michael's review.** Committed **alone, before any discovery table is read and before any water-level value is fetched** for this test.
It follows v2 (`lake-operator-truth-v2`, `PREREGISTRATION_v2.md`), which stated before data that a fleet verdict was not reachable because only 7
of 289 lakes had a usable bound truth, and named the way forward (v2 §9): discover unbound truth first, identity-check it without reading values,
freeze the list, then run. Approval: Sector_Ops #51, comment 7787510262 (Owner approval, Michael, 2026-12-16: research and drafts only; public
read-only sources; Mac mini). The run of v2 (2026-11-24) has an output folder in the research home; **its results were not opened while this
document was written** and play no part in it.

Anything not written here may not be used to decide pass or fail. Thresholds are fixed; they are not lowered, widened or reinterpreted after any
value is seen. A failed criterion is reported as failed. A harness bug found after the evaluation is fixed and the evaluation repeated once on the same
frozen set and the same stored readings, with the bug and both results reported (RS-30). `/validation/lake-brain` stays `NOT_VALIDATED`: this
document, its code and its result change no status, score, rubric, binding, accepted list or live build.

## 1. What is validated (unchanged from v2)

The accuracy of the Lake Brain's **fresh** current observed level (LB-04) at night, against an operator or other-agency record. Not validated:
history bands, trend labels, operating zones, flood state, outlooks. The rubric (`lake-brain-score-v1`) reads only `/validation/lake-brain.status`
and defines no truth source, sample, metric or pass mark; they are defined here, as in v1 and v2.

## 2. Frame and the Brain's value (v2 §3.1, unchanged except the window)

- **Frame:** the accepted lakes (`jobs/lake-brain/data/accepted_batch*.json`, 289 at this commit) with their runtime binding records
  (`brains/lake/runtime/LakeBrain/LakeSourceBindingsGenerated.swift`, sha256 `c26df536…` at this commit) and the reviewed contract's datum, as
  read at the freeze commit (§5). Lakes without a runtime binding (for example the 194 lakes with no level source, discovery session 3) have no
  Brain value and are **not in the frame**; their discovery rows are recorded as `NOT_IN_FRAME` and no value is fetched for them under v3.
- **The Brain's value** is `live[0]`, reconstructed from its public record as the Brain reads it, exactly as v2 §3.1 and `run_operator_truth_v2.py`
  (selection window `lagMin + 3 × cadenceMin`, `datumOffsetFt` added, 0.01 ft rounding, freshness gate age ≤ `cadenceMin + lagMin`, stale nights
  counted `STALE_BRAIN_VALUE`). a2w only with its CWMS office evidenced in committed metadata (A1, v2 §3.1); TVA-primary lakes excluded (48 h feed).
- **NWPS-primary lakes are report-only** (v2 §3.2: the NWS redistributes another agency's sensor, so no truth for such a lake can be shown independent).

## 3. Truth candidates

### 3.1 Bound candidates
The lake's other bound series, classed and screened by v2 §3.2–3.3 (`build_sample_v2.assign`, unchanged). A v2 verdict-eligible bound truth
keeps that status.

### 3.2 Discovered candidates (the discovery-first part)
Rows of the **discovery tables** produced by the parallel Lake level sessions started on 2026-12-16 under the same approval:

| Key | Session | Table |
|---|---|---|
| `t1` | USGS lake-level readings (both USGS sessions; rows merged by series identity) | USGS reservoir elevation, lake stage and on-lake gauges, identity and operator independence |
| `t2` | Reclamation RISE, NWS, state agencies, TVA and other operator or agency feeds | the same columns for non-USGS publishers |
| `t3` | The 194 lakes with no level source | recorded `NOT_IN_FRAME` (no Brain value) |

A table is admitted when its draft PR has pushed it with a sha256 **by 2026-12-21T00:00Z**; a later or missing table is not part of v3 and is
listed as such. Each admitted table is pinned by its commit and sha256. An adapter maps its columns onto the fields below; the adapter only maps
fields and never changes a session's judgement, and it is written and committed before any value of that table's series is fetched. A field a row
does not carry fails the criterion that needs it (never guessed).

A discovered row is a **verdict candidate** only when all of D1–D6 hold, evaluated from metadata only:

- **D1 Identity.** The session marks the series as on this lake (pool or lake stage; inside or on the lake outline, or at the dam forebay) with
  evidence, **and** the classification of the gauge census rules `LGC-2026-12-01.1` (station names, CWMS sub-location/parameter/version, position
  against the outline) is `POOL`. Tailwater, river, downstream, inflow and rule-curve/guide/plan/forecast series are never truth. A disagreement
  between the two makes the row report-only.
- **D2 Independence.** Two screens, both from metadata:
  (a) the session's mark: `independent`, `unclear` or `not independent`, with its reason;
  (b) the census independence tier (`LGC-2026-12-01.1` `independence`, computed by `tools/research/lake_gauge_census.independence()` against every
  bound live, fallback and history series of the lake): `INDEPENDENT_AGENCY`, `INDEPENDENT_SITE`, `UNCERTAIN` or `NOT_INDEPENDENT`. Under that rule
  any pair with an unlabelled CWMS series or an unconfirmed RISE item on either side is `UNCERTAIN`.
  `not independent` or `NOT_INDEPENDENT` excludes the row. A verdict candidate needs (a) `independent` and (b) `INDEPENDENT_AGENCY` or
  `INDEPENDENT_SITE`; anything else is report-only.
- **D3 Not already bound.** A row equal to a bound series (census `boundSeriesExcluded`) is that bound candidate (§3.1), not a new one.
- **D4 Datum.** The truth's vertical datum is known from metadata and equals the value series' datum, or is related to it by a constant the publishing
  agency states in its own metadata for that site (for example a USGS gauge datum with a stated altitude). No fitted offset, no datum
  transformation model (NGVD29 vs NAVD88 without a site-published constant is a mismatch). Unknown datum or a mismatch: report-only.
- **D5 Readable history.** The series is readable by a public, no-login HTTPS GET whose robots.txt permits the path, holds history covering the
  fetch range (§4) according to its catalog or period of record, and has a reader in the runner committed before the freeze. USGS (WaterServices
  `iv`/`dv`, or the USGS Water Data OGC API with the same parameter and statistic) and the CWMS Data API qualify. Another publisher qualifies only
  with such a reader. Otherwise `NOT_EVALUABLE_READER` or `NOT_EVALUABLE_ROBOTS`, listed.
- **D6 Value series readable.** The lake's value series is reconstructible (§2) and its host's robots.txt permits the path.

### 3.3 Truth choice, sets and independence
Per lake, among verdict candidates (bound v2 verdict-eligible ones and discovered ones), in this order: tier 1 discovered `INDEPENDENT_AGENCY`;
tier 2 bound `CROSS_AGENCY` whose census tier against the lake's other bound series is `INDEPENDENT_AGENCY`; tier 3 every other verdict candidate
(discovered `INDEPENDENT_SITE`, bound `CROSS_AGENCY` of another census tier, bound `OPERATOR_OTHER_SERIES` / `AGENCY_OTHER_SERIES`). Within a tier:
sub-daily before daily; bound before discovered; then ascending `sha256("sector-lake-operator-truth-v3|" + lakeId + "|" + seriesId)`.

- A lake with a verdict candidate is in the **verdict set**; its truth is **independent** when it is tier 1 or tier 2.
- Every other candidate of every frame lake except `SAME_SERIES` and excluded rows (the remaining verdict candidates of verdict lakes, and all
  report-only candidates) is run **report-only**, with no cap. Report-only results never enter the verdict.
- The choice is made from metadata at the freeze, before any value is evaluated.

## 4. Window

21 nights: `M` = 00:00 lake-local (binding `timeZone`) on **2026-11-25 through 2026-12-15**. This window starts after v2's (2026-11-03..23) and
after the dry-run check (b) readings of 2026-11-21/22. Fetch range per series: 2026-11-19 (6 days before the first `M`) to 2026-12-16 (1 day after
the last). Values as published at fetch time; fetch times are recorded. Fetching must finish by **2026-12-31T23:59Z**; a series not fetched by then
is `INSUFFICIENT` (fetch). NWPS keeps about 30 days, so report-only NWPS lakes fetched late can be lost; that is recorded, not repaired.

## 5. Order of work and integrity

1. **This document** is committed and pushed alone; `PREREGISTRATION_v3.sha256` holds its sha256. The protocol's run ledger
   (`tools/research/protocol_run_ledger.py`, `Ledger.for_brain("lake-brain", "lake-operator-truth-v3", <this sha256>, result_steps={"evaluate"})`)
   is opened and its `Run anchor:` posted on Sector_Ops #51 before any step.
2. **Fetch steps** (non-result ledger steps, keys `bound`, `t1`, `t2`; `t3` is recorded only): `bound` fetches the value series and the bound candidates of every frame lake
   and may start as soon as the anchor is confirmed. Each `t*` step starts after its table is admitted, pinned and its adapter committed. A fetch
   step only downloads readings into a write-once store, records each file's sha256 and computes **no** comparison; nobody opens or summarizes
   stored readings before the evaluation. Transport retries are value-blind (up to 3 attempts on timeout, 408, 429 and 5xx, 5/30/120 s apart). A
   fetch step that fails before recording outputs is aborted and retried (at most twice); one that dies after recording outputs is terminal and its
   unfetched series are `INSUFFICIENT` (fetch).
3. **Freeze.** After the table deadline (§3.2), or once all three tables are admitted, `build_sample_v3.py` builds `sample_v3.json` from committed
   metadata, the pinned tables and metadata-only lookups (catalogs, site and location services, robots.txt). `FREEZE_v3.json` pins the sha256 of
   this document, the tables, the adapters, `sample_v3.json`, `build_sample_v3.py` and `run_operator_truth_v3.py`, and states before any evaluation
   how many lakes are in the verdict set and the independent subset and whether criterion V1 (§6) is reachable. It is committed and pushed
   before the evaluation. Series a late admission added are fetched before the evaluation; series fetched but not in the frozen set are not used.
4. **Evaluation** (the only result step, key `all`): offline, from the stored readings only, on the frozen set; `Run start:` and `Run result:` are
   posted on #51 as the ledger requires. Only its first counted run counts.

**Mac mini capacity.** At most two fetch or evaluation jobs of this protocol run at once; each holds one of two shared slot locks on the Mac mini
(`/Volumes/DevSSD/Research/mini-slots/`), and the rest wait in the queue. At most one request at a time per job and at least 1 s between requests
to one host. **Disk floor:** before a job starts and before each lake, free space on `/` and on the research volume must be at least
**20 GiB**; below it the job waits (rechecked every 10 minutes) and stays queued. Nothing is deleted to make room.

## 6. Matching, per-lake metric and fleet verdict (unchanged from v2 §6–§7)

- Truth reading nearest to `t_B` (earlier on a tie) within 90 min (sub-daily) or 13 h (daily; USGS `dv` at 12:00 lake-local of its date).
  `e = B − T`. Per lake: `n` scored nights, MedAE, share `|e| ≤ 0.50 ft`, mean `e`, max `|e|`, median and max age.
- **Per lake:** **PASS** `n ≥ 14` and share ≥ **0.90** and MedAE ≤ **0.25 ft**; **FAIL** `n ≥ 14` and not PASS; **INSUFFICIENT** `n < 14` (reason
  recorded).
- **Fleet** (strata = primary provider):
  - **V1** ≥ **45** scored lakes, and ≥ 3 strata with ≥ 5 scored lakes;
  - **V2** ≥ **90 %** of scored lakes PASS;
  - **V3** ≥ **95 %** of scored lake-nights within 0.5 ft;
  - **V4** every stratum with ≥ 5 scored lakes has ≥ **75 %** PASS.
- Evaluated **twice: on the whole verdict set, and on the independent subset on its own. `PASS` needs all eight. If V1 fails on either, the
  verdict is `INCONCLUSIVE`; otherwise `FAIL`.**
- The census reports that a lake whose binding includes a gauge with unknown coordinates (TVA, NWPS, HADS) can never get an `INDEPENDENT_*` row,
  and the unlabelled-CWMS rule lowers that further; whether the independent subset can reach 45 is not known before the freeze, and the freeze
  states it (§5.3).

## 7. Reporting and publication (as v2 §8)

The evaluation writes a result JSON, a per-lake CSV (verdict and report-only, every candidate, its tiers and its D1–D6 status) and a summary into
the Lake research folder (`lake-brain/validation/operator-truth-v3/`), with this document's, the runner's and the frozen set's sha256, the commit
and the Python version, and adds them to the folder's manifest with a closeout. Every FAIL lake is listed with its numbers. Only on `PASS` does it
print the **proposed** `/validation/lake-brain` value (`status: "PARTIAL"`, scope: fresh current level vs operator or other-agency truth), in
`LakeBrainRunner.ValidationSummary`'s shape. **Nothing is published.** Whether an operator-truth PASS may set `PARTIAL` is Michael's decision;
publishing then needs his approval, the result committed as Lake runtime evidence, `validationSummary` changed to read it (fails closed), and the
Lake Brain rebuilt on Pulse.

## 8. Limitations

- Discovery tables are other sessions' metadata judgements. v3 adds the census rule (D1, D2b) on top and takes the stricter answer, but it cannot
  prove that two publishers do not share one sensor upstream; the independent subset is the stronger evidence, and both are reported.
- Another publisher's site on the same lake can legitimately differ (wind set-up, seiche, a gauge far from the dam); that shows as error, which is
  conservative.
- The spike filter (`LakeLevelValidity`) is not reproduced (conservative). Neighbouring nights and lakes on one river are correlated.
- Robots.txt is honoured: a publisher that disallows automated reads (the census recorded `data.usbr.gov` and TVA as disallowing) cannot supply
  truth or a value series here.
- The 32 a2w lakes without A1 evidence stay excluded; recording their CWMS office in the bindings is separate work.
