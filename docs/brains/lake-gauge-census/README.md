# Lake gauge census (run 1: LGC-2026-12-01.1; run 2: LGC-2026-12-18.1; run 3: LGC-2026-12-19.1)

> **Run 3 is the current registration: USGS only** (Owner approval, Sector_Ops #51 comment 7858644796, item 3). **Finished 2026-12-19**
> (Sector_Ops #51 comment 7865395734): 17 strong and 8 by-hand lakes. [What they add](../LAKE_BRAIN_BATCH3_DESK_REVIEW_2026-12-19.md).
> Rules: [`LGC-2026-12-19.1.rules.json`](LGC-2026-12-19.1.rules.json), sha256 `b5b495b0f81355f53173efc9246f5d6f3db1e1b00fbbf8defe748efae3bc2c54`,
> run by `tools/research/lake_gauge_census_by_state.py` on the Mac mini ([request](MINI_REQUEST_RUN3.md)). They are run 2's rules with CWMS disabled by rule
> (`ROBOTS_DISALLOWED`, its host never contacted); `changesFromRun2` lists every difference. It looks for gauges for lakes without one. It cannot
> supply the Lake operator-truth v3b test, which stays pinned to run 2's rules and refuses to run.

> **Run 2 is finished without searching any lake** (2026-12-18, Sector_Ops #51 comment 7841412935). Its controls step failed three times: `cwms-data.usace.army.mil`'s
> robots.txt disallows `/cwms-data/catalog/`, so neither CWMS control could be found. Both USGS controls were. This rules id cannot be used again; run 3 (above)
> replaces it. USGS only rules out a v3b PASS or FAIL (its draft, section 1, case E).
>
> Run 2's rules: [`LGC-2026-12-18.1.rules.json`](LGC-2026-12-18.1.rules.json), sha256 `62afe76ae11cf2ed93c18b97c4c547330055592b48405d4c5005f20962148ffc`, run by
> `tools/research/lake_gauge_census_by_state.py` on the Mac mini ([request](MINI_REQUEST_RUN2.md)). Every lake, one state at a time, each
> with its own 3,000-request budget, in one process and one ledger attempt. Everything that decides a verdict is run 1's, word for word;
> `changesFromRun1` in the rules lists what differs. The USGS OGC API is never contacted, so the OGC fallback below does not apply to run 2.
> The rest of this page describes run 1 and the shared method.

Status: tool and pre-registered rules only. Under `.6` only the positive controls ran (2026-12-01, controls-run-1). **Census run 1 spent its request budget after 152 of 648 lakes; run 2 stopped at its controls step and searched no lake.** No binding, accepted list, `LakeSourceBindingsGenerated.swift`,
knowledge release, score or rubric changes here.

## Why

Lake coverage is 294 of 621 directory lakes (47%). The `coverage` dimension of `lake-brain-score-v1` moves from 5 to 7 at 50%, which
needs 311 reviewed lakes (+17). The new lakes must be gauge-grade (`sourceCapability.level` `DIRECT_OPERATOR_POOL` or
`DIRECT_LAKE_GAUGE`), or they lower the `sourceAuthority` share. SWOT is excluded until decision R10.

The same pass also serves the operator-truth validation v3 (discovery-first, after PR #243 found only 7 lakes with independent truth):
for every bound lake it lists series that are **not** the lake's bound primary, fallback or history series, with independence evidence.

## Files

| File | What |
|---|---|
| [`LGC-2026-12-01.1.rules.json`](LGC-2026-12-01.1.rules.json) + `.sha256` (`eaa01f89…`) | **Current** rules: `.6` unchanged except the CWMS query encoding (`cwms.timeseriesQuery`, `fetch.queryEncoding`) and RISE recorded `ROBOTS_DISALLOWED` (`recordedDisabledProviders`; `data.usbr.gov` is never contacted) |
| [`LGC-2026-11-23.6.rules.json`](LGC-2026-11-23.6.rules.json) + `.sha256` (`5c04e319…`) | Sixth registration, kept byte for byte, **superseded after its positive controls failed** ([why](LGC-2026-11-23.6.SUPERSEDED.md)); the tool refuses it. Its text: pre-registered rules (committed alone, before the code that follows them), including the shared run ledger, the #51 trail and origin-evidence binding; hosts and terms, classification cues, stage A selection (S1–S9), independence tiers and the unlabelled-CWMS border rule, stage B binding review (R1–R9, checks (b)–(d), the 15 ft history/live rule), the no-relaxation clause, and `notBefore` 2026-12-01T12:00Z |
| [`LGC-2026-11-23.5.rules.json`](LGC-2026-11-23.5.rules.json) + `.sha256` | Fifth registration, kept byte for byte, **superseded and never used** ([why](LGC-2026-11-23.5.SUPERSEDED.md)); the tool refuses it |
| [`LGC-2026-11-23.4.rules.json`](LGC-2026-11-23.4.rules.json) + `.sha256` | Fourth registration, kept byte for byte, **superseded and never used** ([why](LGC-2026-11-23.4.SUPERSEDED.md)); the tool refuses it |
| [`LGC-2026-11-23.3.rules.json`](LGC-2026-11-23.3.rules.json) + `.sha256` | Third registration, kept byte for byte, **superseded and never used** ([why](LGC-2026-11-23.3.SUPERSEDED.md)); the tool refuses it |
| [`LGC-2026-11-23.2.rules.json`](LGC-2026-11-23.2.rules.json) + `.sha256` | Second registration, kept byte for byte, **superseded and never used** ([why](LGC-2026-11-23.2.SUPERSEDED.md)); the tool refuses it |
| [`LGC-2026-11-23.rules.json`](LGC-2026-11-23.rules.json) + `.sha256` | First registration, kept byte for byte, **superseded and never used** ([why](LGC-2026-11-23.SUPERSEDED.md)); the tool refuses it |
| [`MINI_REQUEST_DRAFT.md`](MINI_REQUEST_DRAFT.md) | Draft Sector_Ops #51 request for the Mac mini (not posted) |
| `tools/research/lake_gauge_census.py` | The census (GET only, metadata only) |
| `tools/research/tests/test_lake_gauge_census.py` + `fixtures/lake_gauge_census/world.json` | Offline tests on a synthetic world (with a synthetic #51 for the ledger trail) (plus `tva_robots.txt`, TVA's `Disallow: /` file) |

## robots.txt correction (2026-12-17)

Run 1 (LGC-2026-12-01.1) read robots.txt with Python's `urllib.robotparser`, which ignores `*`. It therefore recorded
`api.waterdata.usgs.gov` as having no disallowed paths and sent about 9,700 requests to its OGC `items` paths, which that host's
robots.txt disallows (`/ogcapi/*/collections/*/items*`; found in Sector_Engine #327, finding F3). The tool now matches per RFC 9309
(`RobotsRules`; reserved characters compare equal encoded or not), so those paths are refused. While that rule stands, **the OGC fallback described below is unavailable**: a lake whose
WaterServices lookup fails is marked `USGS_SITE_ERROR` and `PROVIDER_FAILED:usgs` (incomplete), never "no candidate". The run 2 rules
must not rely on the fallback.

## How the census works

1. **Targets** (offline, committed files only): the 621 lakes of `brains/moon/runtime/knowledge/lakes-directory.json`; purpose `BINDING`
   for the 327 lakes outside the reviewed set; purpose `INDEPENDENT_TRUTH` for every lake with a binding (294 reviewed + 4 candidate
   rows). Bound series come from `LakeSourceBindingsGenerated.swift` and the five hand-written pilots. The sha256 of every input goes
   into the output.
2. **Outlines**: the public Lake Registry (`sector-lake-registry`, `registry/lakes.v1.json` and each lake's analysis outline). A lake
   with no outline is `POINT_ONLY`: its candidates can never be shortlisted, only sent to hand review (R1 cannot be evaluated).
3. **Positive controls** first: Allegheny Reservoir PA (USGS 03012520 62615, CWMS `Kinzua-Lake…RESOPS`), Bluestone Lake WV (USGS
   03179800 62614, CWMS `Bluestone-Lake…OBS`). The RISE control (Alcova Reservoir WY, RISE 114) is not run while RISE is disabled by rule. A provider whose known series is not rediscovered as a
   pool is disabled for the whole run and reported (this catches an API shape change before it produces a silent zero).
4. **Discovery** per lake, inside the outline's bounding box plus 1.5 km:
   - USGS WaterServices site catalog for parameters 62614, 62615, 00062 (OGC API fallback when WaterServices fails);
   - CWMS Data API location catalog per district office, then the `Elev` time-series catalog (with extents) of each nearby location;
   - RISE: **disabled by rule** under LGC-2026-12-01.1 (`ROBOTS_DISALLOWED`, no request to `data.usbr.gov`); every lake is marked
     `PROVIDER_DISABLED:rise` (incomplete, never "no candidate"). The RISE code stays for a future registration.
5. **Classification** from metadata: `POOL`, `TAILWATER`, `RIVER`, `RULE_CURVE` or `UNKNOWN`, from station names, CWMS
   sub-location / sub-parameter / version, RISE item titles and the position against the outline. Guide, curve, rule, plan, target,
   forecast, conservation, flood, control, inflow, upper, lower, top, bottom in a version, sub-parameter or item title mean a plan
   series (the 2026-11-21 trap), and so does a latest time in the future. A CWMS sub-location Upper/Lower is UNKNOWN.
6. **Freshness and cadence** from catalog extents; for the BINDING pre-shortlist only (USGS POOL rows passing S1–S3 and S6), the
   last 12 h of instantaneous-value **time stamps** (values are dropped at parse time and never written or cached).
7. **Verdicts**: `BINDING` candidates get `SHORTLIST` / `HAND_REVIEW` / `REJECT` with the S-rule reasons; bound lakes' candidates get an
   independence tier (`INDEPENDENT_AGENCY`, `INDEPENDENT_SITE`, `UNCERTAIN`, `NOT_INDEPENDENT`) and `eligibleForV3`.

**Independence is conservative.** A CWMS version that names USGS, USBR (or BOR / Reclamation) or CDEC (or DWR) is a copy of that
agency's gauge (`USGS_COPY`, `USBR_COPY`, `CDEC_COPY`): NOT_INDEPENDENT when the lake already has a bound series of that agency,
UNCERTAIN otherwise. A version that names NWS/NWPS/HADS is a redistribution. Any other CWMS version is `USACE_UNLABELLED`: its origin is
unknown, because districts publish other agencies' gauges under their own version names. **Any pair with an unlabelled CWMS series on
either side is `UNCERTAIN`**, including two unlabelled series (both can derive from one upstream sensor, and CWMS location coordinates
are not sensor coordinates). Two CWMS series with the same base location (`Kinzua-Lake`, `Kinzua-Tailwater`, `Kinzua`) are
`NOT_INDEPENDENT`; a derived version (Best, Rev, Comp, Calc, CCP) is a derivation (NOT_INDEPENDENT at the same base, UNCERTAIN
otherwise). A RISE item is USBR only when its own metadata names Reclamation; otherwise it is `RISE_UNCONFIRMED` (RISE republishes
other agencies' data), which, like an unlabelled CWMS series, is origin-unknown against every family: `UNCERTAIN` in either direction.
Derived versions match by substring (Rev2, Revised, Computed, Calc1), and base locations compare case-insensitively. Only an entry in a reviewed origin-evidence file
(`--origin-evidence`: USACE for a CWMS series, e.g. a USACE sensor id or a documented non-USGS DCP; USBR for a RISE item) changes
that, and only when the file's sha256 is listed in the rules or bound with `register-evidence` (the ledger's `bind_inputs`) before the census begins; the census must then pass the same file. Evidence
for a series whose version already names an agency is refused. None exists yet.

**Run binding.** The run is bound to the shared run ledger `tools/research/protocol_run_ledger.py` (#251), opened with
`Ledger.for_brain("lake-brain", "LGC-2026-12-01.1", <rules sha256>, result_steps={"census"})`. The root is the folder Cortex
`research-path sector/engine lake-brain` returns (a differing `SECTOR_RESEARCH_ROOT` is refused); the ledger is
`<root>/_ledgers/LGC-2026-12-01.1.jsonl`, and the outputs and cache are under `<root>/gauge-census/LGC-2026-12-01.1/`
(`controls-run-<N>/`, `census-run-<N>/`, `cache/`, write-once). There is no `--out` or `--research-folder`. The (step, key) pairs are
fixed: `controls`/`all` (not a result step) and `census`/`all` (the only result step).

The public trail on Sector_Ops #51 is posted by the Mac mini session as research records under standing item 7, never with an
"Owner approval" or "Owner request" header, and nobody edits or deletes them: `Run anchor:` (from `anchor`) before ANY step;
`Run start:` (written by `census` right after it begins; the census waits until it is listed, and "not listed yet" means wait,
never repost); `Run result:` (written after the census completes, then `confirm-result`). Only census run #1 counts. An attempt is
aborted only if it ends before sending any request; an interrupt or error after that leaves it STARTED with no end, which is
terminal: there is no peek-and-retry, and recovery is a new rules id with revised rules that record the #51 human review. The
STARTED entry records every argument, the tool and rules hashes, the input hashes, the registry source and the cache tree hash; the
COMPLETED entry records the output hashes and a result summary (registry index and outline hashes, cache tree hash, request, retry
and cache-hit counts, summary counts). Cache hits are lines in `requests.jsonl`.

**Structural cap for v3.** A bound lake whose binding includes a TVA, NWPS or HADS gauge has no coordinates for that gauge, so every
candidate there is `UNCERTAIN`. From the committed bindings, only **130 of 298** bound lakes (129 of 294 reviewed) can get an
`INDEPENDENT_*` row at all, and the border rule lowers that further for lakes bound to unlabelled CWMS series. The census reports the
live figure (`summary.structuralCap`). Bound RISE items take their coordinates from the RISE locations already fetched.

Safety: GET only; hosts allowlisted (USGS, USACE CDA, the Lake Registry; `data.usbr.gov` is a never-host under LGC-2026-12-01.1); query
parameters percent-encoded (only `,` `:` `$` literal: CWMS rejects a raw `^` or `\` with HTTP 400); `www.tva.com`, NWPS, HADS and SWOT are never
queried; no request before 2026-12-01T12:00Z (in the fetcher, so every subcommand); redirects never followed; robots.txt per RFC 9309
(401/403/429, 5xx, a redirect or no answer = disallow, recorded `ROBOTS_DISALLOWED` per path); `tva.com`, NWPS and HADS are refused by the fetcher even if a rules file listed them (TVA's robots.txt is `Disallow: /`); 1 s between requests per host; every retry counts against a
12,000-request budget; a failed request, chunk or lake is recorded under `errorsByStage` and the run still writes its output
(`budgetExhausted` says when it stopped early). A failed CWMS office catalog is never cached as empty: it is retried for the next lake
(at most 3 failures per office), and every lake discovered while it was down is marked `CWMS_OFFICE_UNAVAILABLE`. **Every discovery failure marks
the lake incomplete**, never "no candidate": `PROVIDER_FAILED`, `PROVIDER_DISABLED` (failed positive control), `USGS_BOX_TOO_LARGE`,
`USGS_TSMETA_UNAVAILABLE`, `CWMS_OFFICE_UNAVAILABLE`, `CWMS_LOCATIONS_TRUNCATED`, `CWMS_TS_UNAVAILABLE`, `CWMS_TS_TRUNCATED`,
`RISE_CATALOG_UNAVAILABLE` / `_PARTIAL` / `_TRUNCATED`, `RISE_DETAIL_UNAVAILABLE`, `RISE_ITEM_UNAVAILABLE`, `GEOMETRY_UNAVAILABLE`,
`USGS_OGC_TRUNCATED`, `USGS_SITE_ERROR` (a WaterServices 404 counts as empty only with no body, which is the real answer, or with the "No sites found" text),
`USGS_SITE_NO_COORDINATES`, `CWMS_LOCATION_NO_COORDINATES`, `RISE_LOCATION_NO_COORDINATES`. A failed or partial RISE
listing is never cached (retried, at most 3 failures). BINDING counts keep `noCandidate` (complete discovery, nothing found) apart
from `incomplete` and `notDiscovered` (budget). Writes only to `--out`.

## After the census

The census output is a shortlist, not a batch. The next binding batch is built after PR #243 has run, by the stage B rules in the
rules file (the same R1–R9 and checks (b)–(d) as batches 1 and 2), with level values read at that point. Any FAIL is held. The
≥ 311 target never changes a rule after values are seen.
