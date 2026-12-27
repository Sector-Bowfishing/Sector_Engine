# 2026-12-27: Fish readiness: spawn-window backtest and missing Depth/Vegetation

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

**Why:** Michael asked for Fish to be as ready as possible by 2026-12-31 without waiting for Depth or Vegetation (chat, 2026-12-27).

**Changed**
- `brains/fish/runtime/contracts_in.py`: Fish looked for depth shares in a place Depth never publishes them, so every effective-depth answer was silently ignored. It now reads Depth's own shape (`effectiveZones.shares`, each band `{lo, hi}`). A band Depth withholds gives UNKNOWN. Lake surface that went dry is never counted as deep water.
- `brains/fish/tests/test_missing_depth_vegetation.py`, with pinned copies of six of Depth's contract examples.
- `BIOLOGICAL_CROSS_BRAIN_INPUT_CONTRACTS.md` §4 states the real shape.
- `docs/brains/fish-spawn/`, `tools/research/fish_spawn/`: two pre-registered protocols and the scorer.

No rule, score, rubric, band, weight, validation status or published value changed. Nothing was written to Firebase.

**Measured**
- FISH-SPAWN-SCORE-1, run once against the frozen list of 2026-12-17: no species passes or fails. The detail is on Sector_Ops #51 (private).
- A year of the pilot lakes with every live input missing: 730 states, none crashed, none claimed "in window", every water-driven response UNKNOWN.

**Known limits**
- The lake run (`bio_state.build_lake_state`) does not take Depth or Vegetation input yet. The adapters are tested but not wired in, so these answers stay UNKNOWN for area habitats even once Depth or Vegetation publishes.
- Depth has no approved lake and Vegetation has no observation for any lake, so no real value has passed through either adapter.

- Fish labels its five pilot lakes `south`; by latitude the Engine calls them `lowerMid`. With the live release every answer is the same under both labels (1,140 species-lake-months), so it is recorded and not changed.

**Review round 1** (independent, changes needed; all addressed):
- While the pool is above its reference level, newly flooded ground is not in Depth's shares, so Fish could say "no shallow water". Those classes are now UNKNOWN.
- Share totals above the whole lake, broken sections, a future `generatedAt`, and reference shares of an unverified pool are now UNKNOWN.
- The list-2 scorer matches used sources by title as well, and checks every file of the release. The registered SCORE-1 scorer is unchanged; neither point could have altered its result.
- FISH-SPAWN-LIST-1, which list 2 builds on, is included byte for byte from its registered commit.

**Standing checks:** ops-check 0 findings. data-check, mission-audit and research-check report findings elsewhere in the repository; none names a file changed here.

**Next:** FISH-SPAWN-LIST-2 (southern waters) is being collected without sight of Fish's windows; its hashes are posted on #51 before it is scored.
