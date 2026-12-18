# Fish: why 17% and 5.1, what turning it on takes, and a product-first bar (DRAFT, 2026-12-17)

Status: **proposal for Michael. It replaces no bar.** FISH-NOW-1 (Sector_Ops #51 comment 6811511777), the Biological
Capability rubric 2.1 / capability V2 and `biological-state-score-v1` stay as they are. No score, rubric, switch or live setting
is changed. Request: Sector_Ops #51, owner direction 7830065303 and Michael's chat of 2026-12-17.

Fish today is the deployed combined package `biological-state` (`brains/fish/`), which serves both target Brains: **Fish**
(`fish-knowledge`: species facts, presence, spawn windows) and **Biological Brain** (`fish-behavior`: what fish are doing tonight).
This draft keeps the two apart (BA-02).

## 1. Where the two numbers come from

**Readiness 17%** (the dashboard shows 17%; no 20% value was found in Ops or the Engine). Source: `tools/ops/brain_readiness.py`
run of 2026-12-16 (#51 comment 7759074809), shown by Sector Ops from `src/data/snapshots/brain-readiness-gates-2026-12-16.json`.
`pct = round(marks / 6 × 100)` (`brain_readiness.py:338`):

| Gate | Fish | Why |
|---|---|---|
| 1 Code live | ✓ | Fish runs inside the Orchestrator job, which ran |
| 2 Runs clean | ? | no Fish execution in 24 h (it is input-driven, scoped to Guntersville only) |
| 3 Real values only | ✗ | no Fish tile in `conditions_sources.TILES` (`jobs/brain-orchestrator/conditions_sources.py:53-65`) |
| 4 Customer copy | ✗ | `lastSuccessfulRun` about 2026-10-19 (1,393 h old) |
| 5 Reaches the app | ✗ | no tile |
| 6 Validated against its bar | ✗ | `NOT_VALIDATED` |

**Strength 5.1** is `/scores/biological-state` under `docs/brains/scoring/biological-state-score-v1.json` (value 5.135, 95% complete;
fixture `jobs/brain_platform/tests/score_explanation_live_2026-10-19.json`):

| Dimension | Weight | Value | Lost (weight × shortfall / 100) |
|---|---|---|---|
| knowledgeDepth (median of 27 species) | 20 | 4.0 | 1.2 |
| biologicalStateValidation | 10 | 0 (NOT_STARTED) | 1.0 |
| biologicalStateImpl | 15 | 4.0 (IN_PROGRESS) | 0.9 |
| evidenceQuality (all species at RESEARCH maturity) | 10 | 2.0 | 0.8 |
| regionalTransfer | 5 | UNKNOWN (never published) | 0.5 |
| contradictionsGaps | 10 | 6.4 | 0.36 |
| assessedCoverage (27 of 29) | 15 | 9.3 | 0.1 |
| registryCompleteness, productionIntegration | 10, 5 | 10, 10 | 0 |

A 6.0 cap applies while no species is VALIDATED, so Fish cannot pass 6.0 on this rubric without species validation. The
capability V2 measurement is separate and unpublished: TARGET cohort 6.81 (8 species), overall 3.77 (26 species)
(`FISH_BIOLOGICAL_CAPABILITY_V2.md`).

## 2. What turning Fish on would take

What the phone shows today about fish does **not** come from Fish: species, legality and spawn intensity come from the customer
Engine's own tables (`Sources/SectorEngine/Engine/Config/SpeciesDatabase.swift`, `SpeciesLegality.swift`, `Factors/SpawnFactor.swift`).
That is a second copy of Fish domain knowledge; consolidating it is decision-required.

| # | Step | Who | Gate |
|---|---|---|---|
| F1 | Read the execution control; enable `biological-state` (it ran in production until about 2026-10-19). It is input-driven, so it also needs an input change or an admin run | **[LOGIN]** Michael, or standing approval item 9 with the owner identity; an admin run needs a who/why record | item 9; admin run (PROJECT §7) |
| F2 | Approved knowledge release: today `approved = NONE`; the candidate bundle is `gs://sector-biology-private/biology/v1` | **[DECIDE]** Michael plus scientific validation | knowledge promotion |
| F3 | Pass a bar (today: FISH-NOW-1; every one of 144 rule versions abstains; the carp rising-stage rules are NOT_ACCEPTED on Kentucky Lake and Barkley) | research (agent), then Michael | — |
| F4 | A Fish customer copy and tile (species and spawn window per lake), Publisher planner and writer behind a switch, default off; Engine reader | agent (PR) → **[LOGIN]** rules, switch; **[DECIDE]** `serve` | customer-visible |
| F5 | Publisher cutover for `biological-state` from SHADOW (order stays Water Clarity → Fish → Wind) | **[DECIDE]** Michael | writer change |
| F6 | **Per-lake behaviour (Biological Brain) waits** for real Depth and Vegetation values (owner rule 2026-11-23; IO-14). Depth and Vegetation have no executor today | owner release decision for Depth and Vegetation | — |

Recommended order: ship the **fish-knowledge half first** (which target species live in this lake, and whether it is their spawn
window), because it does not depend on Depth or Vegetation, then the behaviour half once those exist.

## 3. Proposed practical bar: PB-FISH-1 (draft)

Question it answers: **can the app tell a bowfisher which target fish are in this lake and whether they are likely spawning (in
the shallows) now, without saying anything false?** Thresholds are set before any new data is read.

| # | Criterion | Bar | Owner | Data (all public) | Today |
|---|---|---|---|---|---|
| P1 | Target species present at a lake (8 TARGET species: bigmouth and smallmouth buffalo, bowfin, common, grass and silver carp, longnose and spotted gar) | precision ≥ 0.90 on a frozen sample of ≥ 30 lakes in ≥ 3 regions; a species with no evidence is not shown (no `UNKNOWN` to customers) | Fish | USGS NAS occurrences, state lake survey reports | **not measured** |
| P2 | Spawn window per species and region (temperature and date) | ≥ 80% of dated public spawn records fall inside the shown window; ≥ 20 records over ≥ 2 regions per species shown; a species without enough records shows no window | Fish | DOI-listed literature and agency reports, frozen before scoring | **not measured** (FISH-NOW-1 PHENOLOGY could not be tested without this list) |
| P3 | Legal and protected species | 100% agreement with the state regulations for every state served (product safety) | Fish (and the customer Engine table) | state regulations | **not measured** |
| P4 | Engine and Fish agree | the customer Engine's species temperatures and windows match the Fish bundle, or the difference is listed and decided | Fish | repo | **not measured** |
| P5 | No unsupported behaviour claims | a behaviour rule is shown only if it passed its test (rising stage stays hidden: NOT_ACCEPTED) | Biological Brain | FISH-NOW-1 record | **meets** (nothing is shown) |
| P6 | Runs and publishes | publishes on every knowledge version change with no failed run | Fish | readiness box 2 | **fails**: no run since about 10-19 |

**Not required by this bar:** per-lake behaviour state (waits for Depth and Vegetation), electrofishing-grade habitat validation,
regional transfer scoring, tournament records (never used, owner decision 2026-11-23), owner field data (optional, RS-39).

## 4. Fish measurements that have never run, cheapest first

| Rank | Measurement | Effort | Effect |
|---|---|---|---|
| 1 | P2 / FISH-NOW-1 PHENOLOGY: build and freeze a dated spawn-record list (DOIs), then score the 26 phenology rules | about 1 day | the most useful on the phone; no score moves without Michael |
| 2 | P4 Engine-vs-bundle consistency check | hours | finds contradictions the phone shows today |
| 3 | P1 presence precision on 30 lakes | 1–2 days | first measured presence accuracy |
| 4 | Capability V2 reference-case review (6 cases) | 1–2 h of a **named human** (the tool refuses an agent) | enables V2 publication; no number changes |
| 5 | `regionalTransfer` (weight 5): needs Fish to publish region tags, a new output | about 1 day of code; decision-required | up to +0.5 on 5.1 |
| 6 | `evidenceQuality`: independent species review | hours per species, human reviewer | up to +0.5 |
| 7 | `biologicalStateValidation` | large; needs Depth and Vegetation | up to +1.0, but capped at 6.0 |

None of these was run in this session. Ranks 1 and 3 need a list frozen before any scoring (a pre-registration step of its own),
rank 2 needs a read of the private bundle (credential not on this host), and ranks 4 and 6 need a human. Rank 1 is the
recommended next step.
