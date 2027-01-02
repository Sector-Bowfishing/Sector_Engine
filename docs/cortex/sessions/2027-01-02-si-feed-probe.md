# Sector Intelligence in the conditions probe, for readiness box 3 (2027-01-02)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (exported from a local clone, so the briefing says "uncommitted"), pack sector/engine. Cloud engineering session.

- **Direction:** owner request 2027-01-02 (Sector_Ops #51, comment 8300623092), item 1. Start note: comment 8300683678.
- **What was missing:** the Engine serves `sectorIntelligence` behind `SECTOR_CONDITIONS_INTELLIGENCE_OUTPUT` (#413) and the Publisher can write its copy behind `PUBLISHER_CUSTOMER_INTELLIGENCE` (#421). Box 3 ("real values only") and box 5 ("reaches the app") read `control/conditionsSourcesV1`, and the probe had no entry with `brainId` `sector-intelligence`, so both boxes read "no tile for this Brain" whatever the Engine served.
- **Change:** `conditions_sources.FEEDS` adds a `sectorIntelligence` entry, read from the response body (not `tileSources`, because it is not a tile). Served and well-formed: `AVAILABLE` on path `brain`; anything else `UNKNOWN`. Its contract check covers only `sectorIntelligence`. The eleven tiles are unchanged (a test compares them with and without the object). Spec note added under "Engine implementation note: Sector Intelligence and Fish".
- **Effect today:** none until an Orchestrator deploy. After one, with the Engine switch off, every point is `UNKNOWN` and boxes 3 and 5 read ✗ "contract-checked but no AVAILABLE/ESTIMATE value served" instead of "no tile". The internal Ops Conditions Sources page lists unknown keys as extra rows, so it will show one more row. Users see nothing.
- **For box 3 to move:** Sector Intelligence at BETA (it is at CALIBRATION), Michael's `inputs.biology` decision, `PUBLISHER_CUSTOMER_INTELLIGENCE=1`, `SECTOR_CONDITIONS_INTELLIGENCE_OUTPUT=1`, and the Orchestrator and Engine deploys. All of these are Michael's.
- **Unchanged:** switches, scores, rubrics, validation status, rules, IAM, Firebase, the phone contract.
