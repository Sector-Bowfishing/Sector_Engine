> **Current state on main (Cortex standardization, 2026-10-20).** The status lines below record the 2026-10-12 ratification
> and are partly stale; the rest of this contract still describes the code. On `main`:
> - The code is merged. `LakeBrainJob` ships in the `brain-jobs` image (`jobs/brain-image-build.sh`) and is deployed as the
>   Cloud Run job `lake-brain` by `brains/lake/deploy/deploy-job.sh` (`--scope pilots`, no scheduler of its own; the Brain
>   Orchestrator may start it when due). A separate Cloud Scheduler job, `lake-brain-ledger-daily` (12:00 UTC), runs it daily
>   for the prospective prediction ledger. That scheduler was created by hand and **no repository script creates it**; it is
>   registered as a `VALIDATION_EXCEPTION` in `control_manifest.json` (`brains.lake-brain.schedule`, `jobs.lake-brain-ledger-daily`).
> - §5.3 cites `docs/research/lake-brain/LAKE_BRAIN_MICHAEL_ACTION_QUEUE.md`. That file is on the research branch
>   `docs/lake-brain-research`, not on `main`.
> - Fallback honesty (Cortex PL-03, 2026-10-20, additive): a LakeState read from a FALLBACK source now carries `sourceFallback`
>   `{usability: DEGRADED_USABLE | STALE_LAST_VALUE, primarySourceId, primaryLastObservationAt, primaryError, selectedSourceId,
>   selectedCapability}`; it is absent when the primary supplied the reading. Everything else is unchanged: readiness keeps the
>   ratified ladder (a fresh fallback can still be `BETA`), `sourceCapability` stays the binding's, the flags `primarySourceStale` /
>   `fallbackSource` / `sourceError:<id>` stay, run health is `WARNING`. `datum` is correct on a fallback: the reading is converted
>   onto the binding's datum (`LevelSeriesRef.datumOffsetFt`).
> - Canonical package (migrated 2026-10-20): `brains/lake/` — runtime `brains/lake/runtime/LakeBrain` + `LakeBrainJob` (SwiftPM targets), operating contract `brains/lake/BRAIN_OPERATING_CONTRACT.md`. The Python tooling (bindings table, history backfill, ledger scorer, review pack, hold-out validation) stays in `jobs/lake-brain/`.

# Lake Brain (`lake-brain`): integration contract

**Status:** RATIFIED by Sector Engine, 2026-10-12 (v1, pilot). It amends Sector_Ops `docs/BRAIN_INTEGRATION_REQUIREMENTS.md` §2 and `docs/SECTOR_BRAIN_RTDB_SCHEMA.md`. Sector Ops adapts to it.

- **Approvals:** all ten decisions in the Lake Brain audit §28 were approved by Michael on 2026-10-12, as recommended.
- **Not merged or deployed.** Branch `sector/lake-brain` stays unmerged until it is reviewed. There is no Cloud Run job or scheduler.
- **Implementation:** `brains/lake/runtime/LakeBrain/` (Swift target `LakeBrain`, moved from `Sources/SectorEngine/LakeBrain/` on 2026-10-20; reuses the production TVA/CWMS parsers without changing them) and the `LakeBrainJob` executable.

**Display name:** **Lake Brain**. Machine ID `lake-brain`; slot `lake`; snapshot field `lakeState`.

## 1. What it owns

| Owns | Does not own |
|---|---|
| **LakeProfile:** pools, operator characteristics, source capability, history coverage, species presence summary | Lake identity. The **Lake Registry stays the Engine directory** (`GET /lakes`, 621 lakes). No new IDs, and directory fields are never copied |
| **LakeState:** current elevation, change, and `levelState` / `trendState` / `historicalState` / `floodPoolState` as **separate** fields, plus freshness | What fish do about the level. That is Sector Intelligence and the Conditions Score (`WaterLevelFactor` is untouched) |
| **Explainable baselines:** operator guide/zone, day-of-year percentiles. No ML | Species knowledge (Biological Brain, `/species/{id}`) |
| **Lake → species presence** (`speciesPresence`) | Presentation (Sector Ops) |

Nothing in the request path imports this module. `/conditions`, `/lakes`, `/hydrology`, the apps and the app RTDBs are unchanged.

## 2. Brain RTDB paths (`sector-brain`)

| Path | Content | Write style |
|---|---|---|
| `/lakes/{k}/brain` | LakeProfile (§3) | whole node (Lake-Brain-owned) |
| `/lakes/{k}/states/lake` | LakeState (§4) | whole node |
| `/lakes/{k}/speciesPresence/{speciesId}` | presence record (§8) | whole `speciesPresence` node (Lake-Brain-owned) |
| `/snapshots/{k}/latest/lakeState` | the same LakeState | **leaf** (plus `lakeId`, `brainVersions/lake-brain`) |
| `/lakeFleet/{k}` | `readiness/lake`, `slots/lake`, `modelVersions/lake`, `riverSystem`, `lakeId` | **leaves only** |
| `/brains/lake-brain` | registry entry (§10) | whole node |
| `/validation/lake-brain` | `status: NOT_VALIDATED` | whole node |
| `/health/brains/lake-brain`, `/health/jobs/lake-brain` | run health | whole node |
| `/sources/{tva-restapi, usace-cwms-pool, usgs-nwis-lake-elevation}` (+ `/health/sources/…`) | source health, separate from brain health | whole node |
| `/activity/{eventId}` | registered / version / readiness / health changes | append |

**Never written:**
- another brain's slot;
- `/schemaVersion`;
- a whole `/lakes/{k}`, `/lakeFleet/{k}` or `/snapshots/{k}/latest` node;
- the shared lake-level fleet fields `stale`, `issueCount`, `hasObservations` and `lastUpdatedAt`. Those stay unwritten until the platform decides how to combine them across brains.

**What a run writes:**
- **Per lake:** one atomic multi-path update.
- **After the lakes:** the registry, validation, health, sources and activity.
- **A `--lake` subset:** writes per-lake nodes only.

**History never goes in RTDB.**

## 3. LakeProfile (`/lakes/{k}/brain`)

Extends the frozen `LakeBrain` shape additively. `Known<T> = {value, source, quality}`, and an unknown value is absent.

```jsonc
{ "lakeId": "Guntersville|AL", "schemaVersion": 1,
  "profileVersion": 1,                    // integer; +1 whenever profileHash changes
  "profileHash": "e94b3e3e1b7bce01", "updatedAt": "…",
  "identity": { "riverSystem": "Tennessee" },               // only when a reviewed source states it
  "hydrology": { "dam": Known<string> },
  "characteristics": { "hydropower": Known<bool>, "floodControl": Known<bool>, "controlled": Known<bool>,
                       "navigation": null, "runOfRiver": null, "naturalLake": null },   // absent = unknown
  "operatingPools": { "normalFullPoolRef": "engine-directory:fullPoolFt (GET /lakes)",
                      "topOfGatesFt": Known<number>, "guideCurve": { "available": true, "source": "…", "ref": "…" },
                      "operatingZoneSource": "TVA BtmOpZone–TopOpZone (daily)", "datum": Known<string> },
  "sourceCapability": { "level": "DIRECT_OPERATOR_POOL", "bindingStatus": "REVIEWED|CANDIDATE",
                        "bindingVersion": "bindings-2026-10-12.1",
                        "primary": { "sourceId": "tva:GVDA1", "provider": "TVA", "capability": "…", "cadenceMin": 60, "lagMin": 60 },
                        "fallbacks": [ … ], "history": [ "…" ], "proxyOnly": false, "reviewedAt": "2026-10-12" },
  "historicalCoverage": { "historyStart": "2025-01-01", "historyEnd": "2026-10-12", "observationCount": 650,
                          "coveragePct": 100, "yearsCovered": 1, "baselineStatus": "INSUFFICIENT", "historicalTier": "NONE",
                          "baselineMethod": "doy15-percentile-v2", "baselineVersion": "…",
                          "historyRef": "gs://sector-lake-brain/history/Guntersville_AL/daily.csv" },
  "speciesPresenceSummary": { "assessedSpecies": 12, "recordCount": <n>, "byState": { "established": <n>, … , "failedEradicated": <n>, "unknown": <n> },   // SYNTHETIC counts
                              "researchVersion": "lake-presence-2026-10-12.1", "ref": "/lakes/Guntersville_AL/speciesPresence" },
  "trustedSources": { "tva_GVDA1": { sourceId, provider, sourceType, station, status, lastObservationAt, authority, brains } },
  "readiness": { "lake": "CALIBRATION" },
  "activeIssues": [ { "id": "primary-source-stale", "severity": "warning", "kind": "source-stale", "title": "…", "lakeId": "…", "brainId": "lake-brain", "since": "…" } ] }
```

- **Directory fields are not duplicated.** Name, states, coordinates, operator, `fullPoolFt`, `poolBasis` and `poolConfidence` come from `GET /lakes`.
- **`trustedSources` keys are slugs** of `sourceId` (RTDB forbids `.` and `/`). Each record carries the real `sourceId`.

## 4. LakeState (`/lakes/{k}/states/lake`, snapshot `lakeState`)

```jsonc
{ "lakeId": "Lake Hartwell|SC", "schemaVersion": 1, "kind": "OBSERVED", "sourceCapability": "DIRECT_OPERATOR_POOL",
  "currentElevationFt": 649.32, "unit": "ft", "datum": "NGVD29",
  "observationTime": "2026-10-12T23:00:00Z", "sourceAgeHours": 0.13,
  "differenceFromNormalPoolFt": -10.68, "normalPoolRef": "engine-directory:fullPoolFt",
  "guideFt": 660, "differenceFromGuideFt": -10.68,
  "operatingZone": { "bottomFt": 656, "topFt": 660, "bottomLabel": "Drought Level 1",
                     "topLabel": "Top of Conservation (guide curve)", "source": "cwms:SAS" },
  "operatorLevels": [ { "name": "Drought Level 2", "ft": 654, "source": "…" }, … ],
  "change": { "h1": -0.03, "h6": -0.11, "h24": -0.08, "d3": 0.41, "d7": 0.16 },
  "levelState": "BELOW_ZONE", "trendState": "STABLE", "historicalState": "UNUSUAL", "floodPoolState": "NORMAL",
  "seasonalPercentile": 8.6, "rateOfChangePercentile": 55, "rapidChangeThresholdFt": 0.25,   // v2: the effective RAPID threshold, max(seasonal p95, 0.25 ft)
  "seasonalBand": { "p02": 643.34, "p10": 649.89, "p50": 655.58, "p90": 660.54, "p98": 661.89,
                    "basisYears": 30, "windowDays": 7, "sampleCount": 450 },
  "baselineStatus": "SUFFICIENT", "historicalTier": "FULL",          // rules v2 R1; baselineStatus keeps its v1 meaning
  "facts": [ "649.32 ft at Oct 12, 7:00 PM EDT (USGS 02187010).", "…" ],   // ordered, factual, no fish wording
  "freshness": { "generatedAt": "…", "sourceObservationAt": "…", "freshUntil": "…", "nextCheckAt": "…",
                 "stale": false, "refreshReason": "scheduled: stable lake, 2 h" },
  "provenance": { "brainId": "lake-brain", "brainVersion": "1.0.0", "modelVersion": "lake-level-rules-v2",
                  "processingVersion": "…", "generatedAt": "…", "sources": [ … ], "inputAgeHours": 0.13,
                  "readiness": "BETA", "qualityFlags": [ "primarySourceStale:…", "fallbackSource:…" ],
                  "validationRef": "/validation/lake-brain" } }
```

**How absent and proxy values behave:**
- Unknown values are absent.
- A `PROXY` state (nearby gage) has `levelState: UNKNOWN` and `historicalState: INSUFFICIENT_HISTORY`, with flag `proxyTrendOnly`.
- A `PROXY` state never carries a pool difference, guide difference, operating zone, percentile or band.

### Engine-owned enums

| Field | Values |
|---|---|
| `kind` | `OBSERVED` · `PROXY` · `UNAVAILABLE` |
| `sourceCapability` | `DIRECT_OPERATOR_POOL` · `DIRECT_LAKE_GAUGE` · `NEARBY_GAUGE_PROXY` · `HISTORICAL_ONLY` · `MODELED` (reserved) · `NO_SOURCE` |
| `bindingStatus` | `REVIEWED` · `CANDIDATE` |
| `levelState` | `BELOW_ZONE` · `IN_ZONE` · `ABOVE_ZONE` · `FLOOD_POOL` · `UNKNOWN` |
| `trendState` | `STABLE` · `RISING` · `FALLING` · `RISING_RAPIDLY` · `FALLING_RAPIDLY` · `UNKNOWN` |
| `historicalState` | `NORMAL` · `UNUSUAL` · `VERY_UNUSUAL` · `INSUFFICIENT_HISTORY` |
| `floodPoolState` | `NORMAL` · `IN_FLOOD_POOL` · `UNKNOWN` |
| `baselineStatus` | `SUFFICIENT` · `LIMITED` · `INSUFFICIENT` · `NONE` |
| `presenceState` | `established` · `reported` · `stocked` · `inRangeUnconfirmed` · `historical` · `failed/eradicated` · `unknown` (research vocabulary, verbatim) |

## 5. Source capability and the reviewed bindings

Production resolves dams and gages at request time by proximity. The Lake Brain **does not**:
- A state is published only from a **reviewed** binding (`LakeSourceBindings.swift`, version `bindings-2026-10-13.1`).
- Every other lake gets a `CANDIDATE` class. A candidate never publishes a state.

### 5.1 Where bindings come from

| Set | Source | Status |
|---|---|---|
| Pilots (5) | hand-written in `LakeSourceBindings.handWritten` (probed by hand 2026-10-12) | `REVIEWED` |
| Generated (196 rows; the 5 pilots among them stay hand-written, so 191 candidates) | `jobs/lake-brain/data/bindings.proposed.v1.json` -> `scripts/generate-lake-bindings.py` -> `LakeSourceBindingsGenerated.swift` | `CANDIDATE`, unless the lake is in `accepted_batch.json` |

`LakeSourceBindings.binding(for:)` returns the hand-written pilot first, then the generated row. `LakeSourceBindings.reviewed` (the only list a run publishes from) holds `REVIEWED` rows only; `LakeSourceBindings.candidates` holds the rest. The runner, the planner and the classifier each require `.reviewed` independently, and a normal run's scope is the reviewed lakes only.

**The version bump.** `bindings-2026-10-12.1` -> `bindings-2026-10-13.1`. The planner compares the published binding version with the current one, so the five pilots **republish once** on the first run after this change (new profile fields: identity pointer, context features, source text). Their states do not change. Accepting a batch adds the suffix `+accepted.<n>.<fingerprint>`, which republishes the lakes again once.

### 5.2 The proposed table (`build_bindings_table.py`)

`jobs/lake-brain/bindings/build_bindings_table.py` is reproducible from the cached research data (no network): it reads `verified_bindings_v2.csv`, `plan_flood_evidence.csv`, `lake_features.csv`, `history_extension.csv` and the bulk probe data (inputs and their sha256 are recorded in the output) and writes the proposed table plus `bindings.proposed.v1.excluded.json`.

**Eligible** = Michael's final decisions: only STRICT rows (waves `w1` and `w2-v1`, status `VERIFIED` or `VERIFIED_CORROBORATED`, `binding-review-v1` as pre-registered); never v1.1 extensions, R7h / `VERIFIED_ENVELOPE` or other post-hoc promotions; Clinton Lake|IL excluded; allow-listed providers only (`tva, cwms, cwms-saw, usgs, a2w, rise, nwps, twdb`; HADS/IEM only as a history source); no lake whose directory coordinate is flagged (`point_flag != ok`); not one of the 57 wave-1 flagged rows (including Red Lake|MN, which the wave-2 audit re-labelled); and not one of the 14 lakes whose research history series differs from the live series by more than 15 ft (rules-v2 hold-out QA: held back "pending datum resolution", no offset guessed).

| | Count |
|---|---|
| Research-bound lakes (rows in `verified_bindings_v2.csv`) | 427 |
| **Proposed (MACHINE_VERIFIED)** | **196**: a2w 75, cwms 42 (incl. 1 `cwms-saw`), usgs 28, nwps 21, rise 19, tva 11 |
| Excluded | 231: post-hoc / not strict 130, coordinate flag 58, flagged 19, history/live mismatch 14, undocumented provider 9, wave-1 flagged 1 (primary reason; every reason is listed per lake) |
| History | 176 SUFFICIENT (>= 5 complete years), 6 LIMITED, 14 NONE |
| Operator plan evidence (strict, verified match) | 125 lakes: 84 with a guide curve or a zone, 111 with a flood-pool bottom |

The five pilots are reproduced (asserted on every build): the four TVA rows exactly; Hartwell with the same station + parameter (`usgs 02187010 00062`, the hand-written fallback; the machine probe found the CWMS pool feed silent) and the same CWMS daily history.

**Time zones.** `timeZone` is the lake's state with a longitude/latitude refinement for states that straddle a boundary (documented in the script; the 5 pilots keep theirs). It sets the lake-local day of the history and the baseline.

**Live fallbacks.** Other series of the same lake that independently passed `binding-review-v1` (R1-R8) in the research candidate table, on an adapter-backed provider, at most two. A fallback is never silent (`primarySourceStale`, `fallbackSource`, `fallbackDatumDisagreement`).

**History.** The series the research history table used: `cwmsDaily`, `usgsDaily` (daily values or instantaneous reduced to a daily median; a gage height only with its datum offset), `riseDaily`, `hadsDaily` (IEM HADS, NWPS gauges), `tvaOperatingGuide`. Composites list the lowest precedence first (the runner's merge lets the last entry win a date). The complete-year counts are the research's (`historyCompleteYears`, `historyClass`); a research extension the Brain cannot read (NWS RVDHUN text, CO-OPS) falls back to the base series, and the count follows.

**Operator plan evidence** appears only where `plan_flood_evidence.csv` has `verifiedMatch` and a strict column (`planStrict`: a seasonal guide curve, or a zone with BOTH a top and a bottom; `floodStrict`: an operator flood-pool bottom). Each level is `{name, value | ref, source}`: constants are embedded (`static`), seasonal levels are read each run (`a2w` from the district listing already fetched for the live value, `cwmsLevel` from `/levels/{id}/timeseries`, `cwmsSeries` for a CWMS `Elev-Guide Curve` series). A guide series that stopped publishing is not claimed. They flow into the state's `operatingZone`, `guideFt`, `operatorLevels` and `floodPoolState` through `LakeGuideSource.operatorLevels`; the pilots are unaffected.

### 5.3 The acceptance gate

1. Michael reviews the proposed table (sampled review, flagged rows first; see `docs/research/lake-brain/LAKE_BRAIN_MICHAEL_ACTION_QUEUE.md`).
2. A work package writes `jobs/lake-brain/data/accepted_batch.json` **only after that review**. Formats: a JSON array of lakeIds, an array of `{"lakeId": ...}`, or `{"lakeIds": [...], "reviewedAt": "YYYY-MM-DD", "reviewedBy": "..."}`. The file does not exist today; a missing file is an empty list.
3. `python3 scripts/generate-lake-bindings.py` embeds the ids. It refuses an id that is not in the proposed table (or was excluded). `LakeGeneratedBindings.make(records:accepted:)` is the only place a status is decided: `.reviewed` iff the lakeId is accepted.
4. Tests prove the gate (`LakeBrainBindingsTests`): with the real (empty) batch no generated binding is reviewed and a candidate triggers no fetch, no plan and no state, even with `force`; a synthetic batch flips exactly its ids.

Nothing in this change publishes to any RTDB or bucket, and nothing is deployed.

### 5.4 Provider adapters

`LevelSeriesRef.Provider` is `tva | cwms | usgs | a2w | rise | nwps` (`LakeLevelFeedsFleet.swift`; provider table, traps and live dry-run results in `docs/brains/LAKE_BRAIN_PROVIDERS.md`). TWDB has no strict lake in the proposed table, so it has no adapter yet.

### 5.5 Candidate dry run

`LakeBrainJob --dry-run DIR --include-candidates [--lake ID]...` evaluates CANDIDATE bindings as if reviewed: local files only (history archive `DIR/_archive`; a `gs://` archive is refused; `--rtdb` is refused; the shared TVA archive is not read), every output marked `dryRunCandidate` (state quality flag, profile note, `bindingStatus` stays `CANDIDATE`). Every run, candidate or not, also flags `historyLiveMismatch:+/-Nft` and records an error when the seeded history of the last 365 days has a median more than 15 ft from the live level (a series/datum mismatch that would give a wrong "unusual" label).

**Pilot probe record (2026-10-12):**

| Lake | Class | Live (best first) | Guide / zone | History |
|---|---|---|---|---|
| Guntersville\|AL | `DIRECT_OPERATOR_POOL` | TVA `GVDA1` | TVA operating guide: guide curve + zone | TVA guide daily midnight 2025-01-01 → today; shared hourly archive since 2026-10-06 |
| Wheeler\|AL | same | TVA `WHLA1` | same | same |
| Wilson\|AL | same | TVA `WLSA1` | zone only (TVA publishes no guide curve for Wilson) | same |
| Pickwick Lake\|TN | same | TVA `PICT1` | guide curve + zone | same |
| Lake Hartwell\|SC | `DIRECT_OPERATOR_POOL` | CWMS SAS `Hartwell.Elev-Pool.Inst.1Hour.0.Raw-SHEF_SAS` → fallback USGS `02187010` `00062` (`DIRECT_LAKE_GAUGE`) | CWMS `Elev-GC` (top of conservation) with zone bottom `Elev-L1` (Drought Level 1); L2/L3 shown | CWMS daily `Elev-Pool…1Day…Raw-SHEF_SAS`, 1961-12-31 → 2026-10-06 (23,656 days) |

**Probe findings:**
- **The audit's TVA IDs were wrong** for three pilots: `WHDA1`, `WLDA1` and `PKDT1` return empty. The TVA `/locations` IDs are `WHLA1`, `WLSA1` and `PICT1`.
- **Caveat C4 is resolved.** The operating-guide `Day` year is a stale template label, so only month and day are used.
  - `CurYrElev` is this calendar year's elevation at 00:00 of that day. Its last non-zero row equals `MidNightElevation` and the 48 h feed's midnight reading on all four dams.
  - `PrevYrElev` is the previous year.
  - A value of 0 means no value.
- **TVA "Midnight" rows** are the hour ending at midnight. `10/10 Midnight` is 10/11 00:00.
  - The Lake Brain parses this correctly.
  - Production `TVAGenerationService.date` places them 24 h early. That is a separate production fix, not made here.
- **Hartwell (C2) explained.** The CWMS hourly pool feed has been silent since 2026-10-08 10:00Z. That is past production's 36 h fresh window, so `/conditions` shows no pool.
  - USGS `02187010` is on the lake and live.
  - It agrees with the CWMS pool within 0.03 ft over 2026-10-01 to 10-08. USGS lists the site altitude in NAVD88; no offset is applied.
  - Every run re-checks the overlap and flags `fallbackDatumDisagreement` above 0.10 ft.
- **Using a fallback is never silent.** It adds `primarySourceStale:<id>@<last>` and `fallbackSource:<id>`, plus an active issue.

## 6. Baselines (`doy15-percentile-v2`)

Rules v2 were **pre-registered** in `LAKE_BRAIN_RULES_V2_PREREGISTRATION.md` before any v2 code or test existed. `doy15-percentile-v2` differs from v1 only in the basis-year cap (below) and the new `historicalTier`. The quantile grid, the ±7-day window, type-7 interpolation, the 329-day complete-year rule and the rate climatology are unchanged.

**Daily history** is one value per lake-local day:
- TVA: the guide's midnight elevation. Each run merges it forward, so history grows past TVA's 2-year window.
- CWMS: the district's published daily value.

**Basis years** (v2): the most recent **30 complete calendar years** for regulated lakes (directory `poolBasis = fullPool`); **all** complete years, capped at 60, for `naturalSurface` lakes. A year is complete when it has ≥ 90 % of its days (329). A lake with no `poolBasis` is treated like a natural surface.

**`baselineStatus`** is unchanged from v1, so the Lake score rubric reads the same facts:

| Status | Rule |
|---|---|
| `SUFFICIENT` | ≥ 5 complete basis years |
| `LIMITED` | 2–4 |
| `INSUFFICIENT` | some history, < 2 |
| `NONE` | no history |

**`historicalTier`** (new, separate field; rules v2 R1) says what the history may be used for:

| Tier | Complete basis years | `historicalState` that may be published |
|---|---|---|
| `NONE` | < 5 | `INSUFFICIENT_HISTORY` only |
| `PROVISIONAL` | 5–9 | `NORMAL` / `UNUSUAL`, with quality flag `historicalProvisional`. Never `VERY_UNUSUAL`: a value outside p02–p98 is reported `UNUSUAL` |
| `STANDARD` | 10–14 | `NORMAL` / `UNUSUAL`. Never `VERY_UNUSUAL` |
| `FULL` | ≥ 15 | `NORMAL` / `UNUSUAL` / `VERY_UNUSUAL` |

Recency weighting is not part of v2.0. Whether the score rubric should demand 10 years instead of 5 is a rubric decision and was not made here. Sensitivity (research score, not a change): a 10-year rubric would lower the fleet research score from about 6.6 to about 6.1.

**Level climatology:**
- For each day of year: every basis-year value within ±7 days, which is 15 days.
- Stored as a quantile grid (0, 2, 5, 10 … 95, 98, 100), type-7 interpolation.
- Built only with ≥ 2 basis years.

**Rate climatology:**
- |Δ24h| between consecutive days, same window, every year in the last 30 (partial years included; the 60-year cap applies to levels only).
- Kept only when the window has ≥ 20 samples. Without it, RAPID uses the 0.25 ft floor alone and the flag is `rateBaselineLimited`.
- Day pairs where either day is a low-resolution archive row (`sourceId` starts with `nws:rvd`, 0.1 ft, non-midnight) are skipped here; those rows still feed the level climatology (`LakeLevelBaseline.lowResolutionSourcePrefix`).
- Days more than 10 ft from the median of their neighbours (±3 days, ≥ 4 present) are recording errors and are left out of both climatologies, listed as `excludedSpikeDays`; the archive is not edited (`LakeLevelBaseline.spikeToleranceFt`, 2026-11-22).
- Days outside the lake's own plausible band (p01–p99 of its history ± max(that range, 50 ft), or outside −300…14,505 ft on any datum) are left out first, so a run of slips cannot hide from the neighbour filter; they are listed in the same `excludedSpikeDays` (`LakeLevelPlausibility`, Lake Tahoe decimal slips, Sector_Ops #51, 2026-11-23).

**Artifacts:** `gs://sector-lake-brain/baselines/{k}/{baselineVersion}.json`, where `baselineVersion = method@historyEnd#fingerprint`. Each is written once, so artifacts are immutable. The method string is part of the version, so the move to `doy15-percentile-v2` writes new artifacts and leaves the v1 ones untouched. (The path scheme itself is unchanged here.)

**Method cross-check (not validation).** For Hartwell on Oct 12, the 30-year band is p10 649.89 / p50 655.58 / p90 660.54. The CWMS-published period-of-record series (1962+) is 649.09 / 655.90 / 660.90. The gap is the expected basis difference.

## 7. Classification rules (`lake-level-rules-v2`)

| Field | Rule |
|---|---|
| `levelState` | **Operator first.** Above the operator's flood-pool bottom (CWMS top of conservation) → `FLOOD_POOL`. Below the operator zone → `BELOW_ZONE`, above it → `ABOVE_ZONE`, inside → `IN_ZONE`. No operator zone → `UNKNOWN`. |
| `historicalState` | Gated by `historicalTier` (§6). Inside p10–p90 → `NORMAL`; outside → `UNUSUAL`; outside p02–p98 → `VERY_UNUSUAL` only at tier `FULL` (otherwise `UNUSUAL`). Tier `NONE` → `INSUFFICIENT_HISTORY`. `PROVISIONAL` adds the flag `historicalProvisional` |
| `trendState` | **RAPID** (`RISING_RAPIDLY` / `FALLING_RAPIDLY`) when \|Δ24h\| > max(this lake's seasonal p95 \|Δ24h\|, 0.25 ft). Otherwise the **72 h mean rate** (Δ72h / 3 days, ±3 h) against a floor: `STABLE` when \|mean72\| ≤ floor, else `RISING` / `FALLING`. Floor: **0.10 ft/day regulated** (`poolBasis = fullPool`), **0.05 ft/day natural**. No 72 h change in the series → the 24 h change is used and the flag is `trend24hFallback`. No rate baseline → the 0.25 ft floor alone, flag `rateBaselineLimited`. The v1 seasonal-p50 term is removed |
| `rapidChangeThresholdFt` | The effective RAPID threshold, max(seasonal p95, 0.25 ft). Absent for a PROXY |
| `floodPoolState` | Only where the operator publishes a flood-pool bottom (CWMS). Otherwise `UNKNOWN` with flag `noOperatorFloodPoolThreshold`. TVA's `TopOfGates` is not a flood pool |
| `differenceFromNormalPoolFt` | Only for directory `poolBasis = fullPool` with confidence med/high. Natural-lake surfaces never get one |
| `change` | Δ over 1 h / 6 h / 24 h / 3 d / 7 d. The tolerances are ±20 / 45 / 90 / 180 / 180 minutes. Absent when no reading falls in the window |

Each classification is its own field; none is folded into another. `differenceFromGuideFt`, `differenceFromNormalPoolFt` and `rateOfChangePercentile` are unchanged. A PROXY gauge still gets a trend and nothing else (RAPID is demoted to RISING / FALLING).

**What changed against v1:**
- `historicalTier` is new. v1 published `VERY_UNUSUAL` for any `SUFFICIENT` baseline (≥ 5 years); v2 needs ≥ 15 years.
- The trend direction comes from the 72 h mean, not the last 24 h; STABLE no longer widens to the seasonal median.
- RAPID has a 0.25 ft floor and no longer needs a rate baseline; v1 never published RAPID without one.
- Natural lakes use a 0.05 ft/day STABLE floor (v1: 0.10 ft for all).
- Natural lakes use all complete years up to 60 (v1: 30 for all).
- **Unchanged:** `baselineStatus` and its thresholds, the score rubric, `NOT_VALIDATED`, the readiness ladder and vocabulary, `levelState`, `floodPoolState`, the freshness envelope.

**Plausibility guard (`LakeLevelPlausibility`, 2026-11-23).** Before any of the rules above read a live series, physically impossible readings are rejected (Lake Tahoe: a USACE manual entry of 6,226,054 ft for ~6,226.05 ft, published as the current level; Sector_Ops #51). Rules, per series: (0) outside −300…14,505 ft, no lake level on any datum; (D) a decade slip: outside the lake's recorded range ±15 % while its ×10 or ÷10 is inside it — applied **only against a real lake reference** (history range or directory full pool), never against a series' own median, so never on a nearby-gauge proxy or a series with no reference (a river can rise 10× in a flood); rejected when the history range or an anchor confirms the slip, only flagged (`levelUnverified`) against a full pool alone; (1) outside the lake's band, p01–p99 of its own daily history (plus the directory full pool when that agrees) ± max(that range, 50 ft), or the full pool ± 50 ft with no history. The band is re-centred (another datum) only when the newest reading is outside it and ≥ 6 readings outside it span ≥ 24 h within one band width. A reading outside the band is still accepted when it continues the accepted series smoothly (≤ 1 ft + 2 ft/h from its accepted neighbour), or when it is within the step limit of the **anchor**, the lake's last published **verified** value (the runner refuses a state whose current value was flagged `levelUnverified`, `implausibleLatestRejected` or `allReadingsImplausible`, so an unverified value never anchors itself; an `implausibleReading` flag about an older rejected reading does not refuse it; ≤ 7 days old, passing rules 0 and D, inside a history band when there is one). The lake is **never blanked** for lack of confirmation; the source is published and flagged `levelUnverified:<sourceId>` (profile issue `level-unverified`) when: no in-band reading and no usable anchor (kept as far as internally consistent); the anchor rejected every reading but ≥ 2 agree within the step rule (a lone reading stays rejected); there is no lake reference at all and < 3 readings; a kept reading is decade-suspect against a full pool alone; or the band was re-centred on the series (with or without history; with history the runner also flags `historyLiveMismatch`) and the accepted readings do not link back to a verified anchor by continuity; a real drawdown walked out of the band from a verified value stays verified run after run, while a wrong-datum or wrong-unit feed (a jump, or no anchor) stays flagged. The guard does not depend on any particular history source (TVA's operating guide may be removed); (2) a step of more than min(10 ft + allowance(gap), 60 ft) from the previous accepted reading, where allowance = 2 ft/h for the first 24 h of a gap and 3 ft/day after that (continuity uses 1 ft instead of 10 ft, same allowance and ceiling; 2 ft/h is a burst rate no reservoir sustains, 3 ft/day is about 3× the largest 30-day range in the bound lakes' probes, 27.3 ft, and the 60 ft ceiling stops a wrong-unit or wrong-datum feed after a long outage from passing as continuous), walking out from the in-band reading nearest the in-band median (or the anchor). Only when some readings are in the band are the out-of-band ones that do not continue them rejected (a slip among good readings; or the first hours of a datum change, which shows the last old-datum reading until the new series has 6 readings over 24 h). A rejected reading is never published or used for a change window. Selection then works as before on what is left: the source's last valid reading within its stale rule, else the next bound source (`sourceFallback`). Published flags (new string values of the existing `qualityFlags`; schema unchanged): `implausibleReading:<sourceId>@<time>` (no raw value; at most 5, then `implausibleReadingsMore:N`), `implausibleLatestRejected:<sourceId>`, `levelUnverified:<sourceId>`, `allReadingsImplausible` (kind `UNAVAILABLE`, never the impossible number); profile `activeIssues` ids `implausible-reading`, `level-unverified`. The raw value and reason are run warnings (`LakeBrainRunResult.warnings`, printed `~`), not errors, so a slip re-read every run while inside the live window never counts toward health. **Known limit:** a digit transposition or one wrong digit (6,226.05 ↔ 6,262.05) is neither a decade nor outside the margin; only the step rule catches it, and only when it is a jump from its neighbours.

**72 h data.** The classifier needs ≥ 72 h of readings. The non-TVA feeds are fetched for 192 h. The TVA observed-data feed carries 48 h only, so TVA lakes get their 72 h change from the shared hourly archive (8 days, merged for the primary source). When the archive is empty, or a fallback source is in use, the 24 h fallback applies and says so.

**Hold-out result.** The pre-registered hold-out (§2 of the pre-registration) ran once: H-A, H-B and H-D passed, **H-C failed** (see `LAKE_BRAIN_RULES_V2_RESULTS.md`). The failure is not re-tuned. Validation stays `NOT_VALIDATED`.

## 8. Lake → species presence

**Path:** `/lakes/{k}/speciesPresence/{speciesId}`. This takes the Biological Brain's §10 shape, replacing the audit's `/species`:

```jsonc
{ "lakeId": "Example Lake|ST", "speciesId": "example_species", "presenceState": "established",      // SYNTHETIC example: real records are private
  "presenceAuthority": "canonical-research", "confidence": "medium", "nativeStatus": "introduced",
  "sourceTier": "T2", "latestRecord": "YYYY", "dataGaps": "…",
  "sourceRef": "gs://sector-lake-brain/presence/releases/<release>/presence.json (private)",
  "researchVersion": "<release>", "discrepancyIds": ["DISC-000"], "updatedAt": "…" }
```

**Rules:**
- **12 species are assessed:** 5 carp, 3 buffalo, 4 gar. Others are not assessed and absent.
- **`unknown` rows are not written.** Absent means unknown or not assessed. `speciesPresenceSummary.byState.unknown` still counts them.
- **Canonical overrides** come from the Biological Brain canonical release; where the release and the matrix differ, the record carries the discrepancy id (the register is private).
- **Discrepancy IDs are attached and never resolved here.** Open discrepancies are decided by Michael in the private register; this public document names none.
- **Which states are "relevant"** is Sector Intelligence's call.

**Interface for Sector Intelligence:** `LakePresenceIndex.resolveLakeSpecies(lakeId)`.

**Data stays private:**
- The bundle is built in the private research repo (`lake_brain/presence/build_presence_bundle.py`) and stored in `gs://sector-lake-brain/presence/`.
- This public repo only validates it: vocabulary, snake_case species IDs, directory lake IDs, no duplicates, and an FNV-1a fingerprint checked against `latest.json`.
- A bad bundle publishes nothing.
- The builder repairs six HTML-escaped matrix lake IDs (`Chain O&apos;Lakes|IL` → `Chain O'Lakes|IL`, …) and reports each one.

## 9. Readiness (`lake-brain-readiness-v1`) and health

| Readiness | Rule |
|---|---|
| `DISCOVERED` | Directory lake, no reviewed binding (profile only) |
| `PROFILED` | Reviewed binding says `NO_SOURCE` |
| `CALIBRATION` | Current level from a reviewed source; history < 5 years or no operator guide |
| `BETA` | `OBSERVED` + operator guide + `SUFFICIENT` baseline (`baselineStatus`, ≥ 5 years): every classification computed, not validated |
| `DEGRADED` | Reviewed source, but the current reading is stale or unavailable (last value kept and flagged) |
| `VALIDATED` / `PRODUCTION` | Not used until classification checks exist |

**Brain status:** `CALIBRATION`. `/validation/lake-brain` reads `NOT_VALIDATED`. Rules v2 do not change the readiness ladder or its vocabulary: readiness still reads `baselineStatus`, not `historicalTier`. A passing hold-out would not by itself change the validation status (`LAKE_BRAIN_PARTIAL_VALIDATION_DEFINITION.md`).

**Health:**

| Health | Rule |
|---|---|
| `FAILED` | Write failed or no lakes |
| `DEGRADED` | > 25 % of reviewed lakes unavailable |
| `WARNING` | Any reviewed lake stale, unavailable or on a fallback |
| `HEALTHY` | Otherwise |

## 10. Freshness and orchestration

**Freshness:**
- `freshUntil` = observation + cadence + lag. TVA is 60 + 60 min; CWMS 60 + 120; USGS 60 + 60.
- **Stale** = more than two cadences past due (`now > observation + lag + 3 × cadence`). The last known value is kept and flagged; no other source is substituted silently.
- `nextCheckAt`:
  - stale lake: now + 1 cadence;
  - rapid change: max(`freshUntil`, now + cadence);
  - stable lake: max(`freshUntil`, now + 2 h).
  - It is never faster than the source cadence.
- **Registry `staleAfterHours`:** 3.

**Orchestration (no Lake-specific cron):**
- `LakeBrainDescriptor.current` is published in the registry as `orchestration`. It lists the inputs, staleness rules and recompute triggers.
- `LakeBrainPlanner.planState()` is pure and returns PUBLISH or SKIP with reasons, like the Biological Brain's `plan()`.
- `LakeBrainSingleFlight` deduplicates concurrent refreshes of one lake in a process. A cross-instance lease belongs to the future Brain Orchestrator.
- Page loads read RTDB and never compute.

## 11. Storage

| Store | Content |
|---|---|
| `gs://sector-lake-brain` | Private: uniform access, public access prevention enforced, versioning on, us-central1. Created 2026-10-12. Holds `history/{k}/daily.csv`, `baselines/{k}/*.json`, `presence/…` and the prospective prediction ledger `predictions/{yyyy}/{MM}/{dd}/{HHmmss}Z-{runId}.jsonl` (immutable; see `LAKE_BRAIN_PREDICTION_LEDGER.md`) |
| `gs://sector-water-temp-archive/water-temp/tva/{loc}/{date}.json` | The Water Temp lane's hourly TVA archive. **Read-only** for the Lake Brain (shared, approved 2026-10-12; no new TVA poller). Covers GVDA1, WHLA1, WLSA1, PICT1 and NKJT1 since 2026-10-06 |
| Brain RTDB | Summaries only |

## 12. Running it

```bash
swift build --product LakeBrainJob
export SECTOR_GCS_ACCESS_TOKEN=$(gcloud auth print-access-token) SECTOR_BRAIN_ACCESS_TOKEN=$(gcloud auth print-access-token)
# dry run: read the live Brain RTDB (GET only), write files locally, history to the bucket
.build/debug/LakeBrainJob --dry-run /tmp/lake-brain --read-rtdb https://sector-brain.firebaseio.com --archive gs://sector-lake-brain
# first-time history: add --backfill; recompute regardless of plan(): add --force
# publish (needs Michael's approval for the first write): --rtdb https://sector-brain.firebaseio.com
```

Other options:
- `--scope fleet` also writes DISCOVERED profiles and presence for all 621 lakes.
- `--lake ID` limits the run to one lake.
- `--include-candidates` (with `--dry-run` only): evaluate the CANDIDATE bindings, see §5.5.

## 13. Known limits (v1 and v2)

- **TVA history** is 2025-01-01 onward (the guide's two years). Pilots stay `INSUFFICIENT` until 2027 and `SUFFICIENT` only in 2030, unless a deeper TVA source is found. That is why `historicalState` is withheld there.
- **No navigation or run-of-river facts.** No reviewed source states them; they stay unknown.
- **Only the 5 pilots are reviewed.** 191 generated bindings (the 196-row table minus the 5 pilots, which stay hand-written) are `CANDIDATE` until `accepted_batch.json` exists (§5.3); the other lakes have no binding (research: unbound, post-hoc only, or held back for a flagged coordinate, an undocumented provider or a history/live series mismatch).
- **A2W gives the latest value and its 24 h change, not a history**: 1 h / 6 h / 3 d / 7 d changes are unknown for A2W-primary lakes.
- **Daily sources** (RISE about 48 h latency; CWMS daily series) are stale after `lag + 3 x cadence`; operator levels from Access2Water are today's value only.
- **HADS history** is rate-limited by IEM (one request per 15 s, 3-year chunks): a first seed of a 15-year NWPS lake takes minutes.
- **The geometry pointer** (`identity.geometry`) names a registry URL another service creates; nothing here reads it.
- **The shared fleet fields** (`stale`, `issueCount`, `hasObservations`) need a cross-brain rule from the platform.
- **A `PROVISIONAL` or `STANDARD` history never says `VERY_UNUSUAL`.** A lake in the `BETA` readiness band with 5–14 years therefore publishes at most `UNUSUAL` (v2). In the hold-out, 17.5 % of `PROVISIONAL` lake-days and 8.7 % of `STANDARD` lake-days sat outside p02–p98, where v1 would have said `VERY_UNUSUAL`.
- **RAPID is rare on quiet lakes.** The 0.25 ft floor held the pooled RAPID rate at 3.5 % in the hold-out, but 59 of 193 lakes fell below the 2 % lower bound (H-C failed on the lake-share part). Treat RAPID as "a large 24 h move", not as a per-lake percentile.
- **Run-of-river and TVA mainstem pools** change daily with operations. Their trend label flips often, and 18 % of their STABLE days sit inside a ≥ 0.5 ft 3-day move (R1 class).
- **Natural lakes are barely tested.** Only 2 natural-surface lakes are in the strict binding set. The natural 0.05 ft floor and the 60-year basis have almost no hold-out evidence.
- **The 72 h trend needs the shared TVA archive** for TVA primaries; without it the label falls back to 24 h and is flagged.
