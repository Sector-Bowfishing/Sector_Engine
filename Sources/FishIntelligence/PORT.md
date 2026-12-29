# Fish Intelligence: moved from the iPhone app

Source: `Sector-Bowfishing/iOS_Sector` `Michael-Master` at `06737f5b`, folder `Sector/FishIntel/`.
Plan: Sector_Ops #53, step 5. **Nothing imports this library yet.** It is not an answer customers see.

| Here | From | Changed? |
|---|---|---|
| `Attraction/`, `BiologicalState/`, `Huntability/`, `Intelligence/`, `Species/`, `Model/`, `Units/`, `Tributary/`, `Lake/LakeEvidenceFrame.swift` | same folders | Imports for Linux. `on date:` is a parameter instead of `Date()`. No default lake id. Two text formats rewritten without `%@`, which Linux lacks |
| `FishIntelligenceChain.swift` | the pure functions of `MapStyle/FishIntelMapModel.swift` | Same date parameter |
| `Huntability/CanonicalClarityLookup.swift` | `CurrentClarity/CurrentClarity.swift` | Rewritten: the caller supplies per-bank clarity. Off in the shipped app |
| `Store/Gunzip.swift`, `Store/LakeShoreline.swift` | `Store/` | New. Apple's Compression framework and app assets do not exist on Linux |

Reused from `SectorEngine`, not copied: `Astronomy`, `ConditionsBand`, `TurbidityType`, the CoreLocation shim.
Left on the phone: map drawing, layer picker, trip learning, priority areas (their list is off in the app), satellite tiles.

## What holds it to the iPhone

`Tests/FishIntelligenceTests`: 14 nights x 6,504 banks on Guntersville, exported from the iPhone's own engines on 2026-10-13.
The engine folders have not changed on iOS since 2026-09-28. If one changes there before the phone's copy is deleted, change it
here too and export the nights again. Not covered by the fixtures: `alternatives` (nearby other banks) and per-bank clarity.

## Not settled: which Brain owns what

This is a move, not the final home. Cortex gives species knowledge to Fish Brain, "what fish are doing" to Biological Brain,
vegetation, depth and wind exposure to their own Brains, and the combined answer to Sector Intelligence. `Species/` and
`BiologicalState/` overlap with `brains/fish/`. Before customers see this library's output, each part needs one owner and
the second copy has to go. That is a decision for the owner (Sector_Ops #53).

Validation status: the iPhone's own models, unvalidated against catches or surveys by this move.
