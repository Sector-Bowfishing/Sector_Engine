# Fish Intelligence moved into the Engine as an unused library

Standards: Rehtac Cortex 3.2.0 @ 7e2743b (clean), pack sector/engine. The repo pins `12f9635`, which this Mac's Cortex checkout does not contain, so the briefing warned about the mismatch.

Branch `cortex/fish-engine-port-2026-12-29` from `73edb6aa`. Asked for by Michael in chat on 2026-12-29 ("I want it all in one place", then "go ahead and start the work"). Plan: Sector_Ops #53.

## What changed
- New library target `FishIntelligence` (`Sources/FishIntelligence`) and its tests. See its `PORT.md`.
- No server, job, Brain, Dockerfile, score, rubric, switch or contract changed.

## Results
| Check | Result |
|---|---|
| Fish parity, 14 nights x 6,504 banks | all match |
| Full Swift suite on macOS (parallel) | 863 passed, 0 failed |
| One constant changed on purpose (clarity 3.5 to 3.6) | parity test fails; passes again when restored |
| Architecture tests: Swift boundary, coupling, write ownership, knowledge memory, foundation, state schemas | 124 passed |
| `ops-check` | 0 findings |
| `mission-audit --repo` | 1 finding, already known (`LEGACY_COMBINED`, `brains/fish`) |
| `data-check` | exits 4 on unregistered paths; none is in the new files |
| Certification record re-collected (all Brains, all suites run) | only the source digest changed |
| Linux build and tests | CI on the pull request |

## Decision required
Which Brain owns each part before customers see it. `Species/` and `BiologicalState/` overlap with `brains/fish/` (Cortex single implementation, BA-02, BA-05).

## Closeout (DEV-08)
- No data downloaded. Fixtures are the iPhone's own exported answers and the lake file the app already ships, each under 1 MiB.
- Worktree `Worktrees/Sector_Engine/fish-engine-port` kept: the work continues on it.
- Blockers: none.
