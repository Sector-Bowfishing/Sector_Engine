# Depth's new release from the attempt-3 method: engineering step 1 (2027-01-02)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (pinned export at /home/claude/work/cortex-74c334e, not a git checkout), pack sector/engine

**Request:** item 3 of Michael's request of 2027-01-02 ([Sector_Ops #51 comment 8300623092](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8300623092)): build Depth's new release from the attempt-3 method ([Sector_Engine#446](https://github.com/Sector-Bowfishing/Sector_Engine/pull/446)), hidden and switched off.

## What this step adds

1. **`brains/depth/runtime/depth_brain/own_curve.py`** (pure): a lake's own-image curve as depth-share knowledge. The share of the pool surface that is dry at a level is read on straight lines between the curve's known levels, as the test scored it (`on_curve`). The test's refusal rules are kept unchanged: fewer than 3 known levels with the pool, under 0.5% of the surface drying per foot, a level not strictly inside the curve's known levels. A test holds the constants equal to the protocol file.
2. **Runtime wiring, inert by default:** `zones.effective_zones`, `state.build_state` and `publish.publish` accept an own-curve record only with its own valid curve from the same release (`own_curves=`). With `own_curves=None`, as everywhere today, the output is unchanged. Above pool no flooded margin is claimed. A band that needs a level outside the curve is withheld.
3. **`knowledge.load_own_curve(DIR)`:** loads and verifies a new-release directory (`candidates.json`, `own_image_curves.json`). It is never packaged: Depth keeps one packaged release (BR-11, `test_every_packaged_release_in_the_repo_is_declared_by_its_brain`). `run.py --dry-run --own-curve-release DIR --allow-unapproved-release` is the only use. `--write` with it is refused.
4. **`research/tools/depth_research/own_curve_release.py`:** builds that directory from the images attempt 3 already kept, on the Mac mini. The curve comes from the pinned `own_curve.measure_lake`, unchanged and hash-checked, given one extra at-pool image copy dated in a year no image has. So no calibration image is left out, and the curve recorded for it is the lake's all-years curve. A test shows it equals the curve the counted run builds for an image of an unseen year. Refused lakes are listed with their reason. It writes only outside the repository.

## What it does not do

No curve is built here. The images are in the research home on the Mac mini, and this cloud session downloads nothing. No switch, lane, execution-control entry, control-manifest target, deploy, score, rubric, validation status or customer-visible change. Today's packaged release (`depth-knowledge-candidate-2026-10-20.1`, operator tables) and the shadow lane are unchanged.

## Readiness boxes 1 to 4 for Depth (tools/ops/brain_readiness.py)

| Box | Needs | Today | After this step |
|---|---|---|---|
| 1 Code live | an executor in the control manifest with a `/jobs` record that ran | `executionTarget kind none` | no change |
| 2 Runs clean | finished executions in 24 h | none (the shadow lane does not count) | no change |
| 3 Real values only | a Depth tile or feed in the `/conditions` probe, contract-checked | the Engine serves nothing from Depth | no change |
| 4 Customer copy publishing | Publisher output this cycle, or `/brains/depth.lastSuccessfulRun` fresh | `run.py --write` refuses: release NOT_RECORDED | no change |

Every later step needs this release built first. The order: build the curves (Mac mini) → a reviewed PR that adopts the release as Depth's packaged release → a prepared in-process executor, inert until the manifest names it → a Depth feed in the Engine and probe → Michael approves the release and switches Depth on.

## Checks run

- `brains/depth` suite: 529 passed, 14 skipped. `jobs/brain_platform` 1311, `jobs/brain-orchestrator` 435, `jobs/brain-publisher` 78, `tools/architecture` 197, all passed.
- `verification`: 50 passed, 1 failed. `test_wind_package.py::test_staged_image_verifies_its_packaged_knowledge_release` fails the same way without this change, because eccodes is not installed in this cloud session.
- `collect_certification.py`: only the source digest changed. Wind's entry was kept from main, because Wind cannot be collected here without eccodes. `build_engineering_status.py --write` then `--check`: OK.
- Cortex `data-check`, `research-check`, `ops-check`, `mission-audit`: no new finding.

**Cortex gap (no change made):** BR-11 allows one packaged release per Brain. There is no rule for staging a candidate successor release beside it for review. Here it is kept outside the image and built on demand.
