# Session record: Wind lake batches (point state from NBM/RTMA), all off

- **Standards:** Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine. **Warning:** Cortex HEAD 12f9635 does not match the CLAUDE.md pin a785035 (reported, not changed: Cortex is read-only here).
- **Repository / branch / start:** Sector_Engine, `cortex/wind-lake-batches-2026-12-18` from `origin/main` f913dfaf.
- **Request:** owner direction, Sector_Ops #51 (2026-12-17): "Write Wind to the rest of the lakes in batches in code only. Do not turn on any batch. Each batch goes to Michael for his OK."
- **Class:** a change to Brain outputs, explicitly requested, default OFF (no output change while off). Turning any batch on is gated (owner step).

## Scope inspected

`brains/wind/runtime/sector_wind/{ingest,live,grib,interp,points,retention}.py`, `sector_wind/brain/{lakes,publish,state,contract,artifact,profile}.py`,
`artifact_entry.py`, `knowledge-release.json`, the Wind tests, the Publisher Wind registration (`publisher/registry.py` wind specs), the staged
watchdog fragment and `tools/ops/wind_watchdog_lakes.py`, the Engine directory (`LakeDirectory.swift`), and the frozen national fetch manifest
(research archive, read only; a projection is committed as a test fixture).

## What changed

| File | Change |
|---|---|
| `brains/wind/runtime/sector_wind/brain/lake_batches.json` | 11 batches, 644 lakes (every directory lake except the 4 live ones, exactly once), each `"enabled": false` |
| `brains/wind/runtime/sector_wind/brain/lake_batches.py` | loader, the single enable setting `WIND_POINT_BATCHES` (default empty), point cut-out config, point-state marking |
| `brains/wind/runtime/sector_wind/live.py` | `run_hourly(..., point_batches=None)`: the live lakes alone decide what is fetched; enabled point cut-outs ride on those reads; no bundles for them |
| `brains/wind/runtime/sector_wind/brain/publish.py` | `publish(..., point_batches=None)`: point states for enabled batches; additive registry fields only when on |
| `tools/ops/wind_lake_batches.py` | deterministic generator (`--write` / `--check`), no network |
| `brains/wind/tests/test_lake_batches.py`, `wind_batch_fixture.py`, `fixtures/national_fetch_manifest_2026-10-15.json` | tests (a) (b) (c) + ingest |
| `docs/cortex/engineering-status/*` | certification re-run: digests only, every outcome unchanged |

Placement choices (reversible, stated in the PR): the batch file sits inside `sector_wind/` so the Cloud Run image (`COPY sector_wind`) carries it;
the generator sits in `tools/ops/` because the Wind package gate refuses shipped modules that no runtime entry point reaches; no file under
`brains/` names the staging folder (`test_hybrid_stage`); the directory is read from `LakeDirectory.swift`, not Moon's projection (architecture
invariant 7). `lake_batches.json` is not in Wind's knowledge release; the packaged loader refuses until a release lists it (BR-11), so
`knowledge-release.json` and its `--check` are unchanged.

## Verification (after the change)

| Check | Result |
|---|---|
| `python -m pytest -q brains/wind/tests` (from `brains/wind`) | 288 passed, 16 deselected (main: 274 passed, 16 deselected; +14 new) |
| (a) default off vs main | sealed artifact and write set digests equal the goldens produced on main f913dfaf (4 live lakes; + national profiled lakes) |
| `python tools/knowledge/build_release_manifest.py brains/wind/runtime --check` | OK `wind-knowledge-2026-10-20.1` (unchanged) |
| `python -m pytest -q tools/architecture` | 196 passed (after the certification re-run) |
| `verification`, `verification/integration/test_wind_package.py`, `tools/ops/tests`, `tools/brain_certification`, `jobs/brain-orchestrator` | 51 passed / 3 skipped; 7 passed; 32 passed; 32 passed; 362 passed |
| `tools/architecture/report.py --legacy --baseline` | 0 new findings |
| `tools/ops/wind_watchdog_lakes.py --check`, `tools/ops/wind_lake_batches.py --check` | OK |
| `cortex.py ops-check` | 0 findings |
| `cortex.py data-check` | same findings as main (no new one) |

## Decisions for Michael (batched)

1. **Each batch** (1 to 11): enabling needs ONE reviewed PR that adds the batch to `APPROVED_BATCHES`, regenerates `lake_batches.json` and makes a new Wind knowledge release that lists it (its path is added to `knowledge-release.json` by hand; splitting these stops every Wind run), then `WIND_POINT_BATCHES` on the runner. All gated.
2. **Readiness value `POINT_STATE`** (new value in `lakeFleet/{k}/readiness/wind`, defined in the registry only when a batch is on). Ops renders readiness verbatim; confirm before batch 1.
3. **AK/HI** (21 lakes, incl. 3 national tables) are batch 11 (outside the NBM CONUS / RTMA-RU grids): recommended to stay off until a regional grid exists.

## Not done / not verified

- No live ingest, no cloud, no database, no bucket. The per-cycle cost in the PR is an estimate from the code path plus offline micro-benchmarks on synthetic grids.
- The live archive's national manifest may differ from the frozen 2026-10-15 one used for grouping; at runtime exposure follows the archive's own manifest.

## Addendum 2026-12-18 ~07:40Z: independent review and fixes (approved-work runner, cloud session)

Cortex tooling was not available in this session, so `ops-check` and `data-check` were not re-run. main (d68a5f1e) was merged in.

A separate review agent found nothing that changes output with every batch off: it reproduced the goldens from main's own source and compared the
archive files of main and this branch. It found five MEDIUM and four LOW problems with an ENABLED batch. The claim above and in the PR that a batch
could not affect the live lakes was wrong. Fixed here:

- A failing point lake could cost the live lakes an NBM cycle, and the first run with a batch on could replace a complete live cycle with a partial
  one. Point lakes are no longer merged into the ingest config. `PointCutouts` listens to the live lakes' decoded fields, writes after them and
  contains every error per lake. A cycle the live lakes already hold is never rewritten.
- Point lakes are not back-filled. If the live lakes already hold the newest cycle or quarter-hour and a point lake does not, that one is re-read last.
- Stale point lakes no longer change Wind's health, `staleLakeCount`, source failure counts or the shared section freshness.
- The generator takes `APPROVED_BATCHES`, so a flip no longer reads as drift, and the enable order is written down (`lake_batches.py`).
- Unavailable point states no longer claim an exposure table or an interpolated value. Registry key order is main's again.

**Still open, needed before batch 1 (no effect while off):**

1. Turning a batch off, or a point lake that keeps failing, leaves the last written states in the database. A removal step has to be built.
2. The cost estimate covers the local archive (Pulse). The reviewer counted the calls for one steady hour of one
   point lake: roughly 50 bucket requests on Cloud Run, so (estimate) about 2,500 an hour for batch 1 and over 30,000 for all 644 lakes, against a
   900 s task limit. Point states are also written before the live lakes' fleet, registry and health records. Before any cloud use, write the live
   records first or cap the time spent on point lakes.
3. For about 12 h after a batch is enabled, its lakes' steady-wind duration is too short (no back-fill), so modelled waves can read low with no flag.
   Only lakes with a fetch table (batches 1 and 2). Add a flag, or leave exposure empty until 12 h are archived.

**Review result:** round 2 CLEAN on 8559efaa, with five LOW notes, all about wording or an enabled batch; they are applied or listed above.
Wind suite 333 passed, 6 skipped (this environment also has the research-tool packages, hence more tests than above).
