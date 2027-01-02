# Fish in the conditions probe, for readiness box 3 (2027-01-02)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (exported from a local clone, so the briefing says "uncommitted"), pack sector/engine. Cloud engineering session.

- **Direction:** owner request 2027-01-02 (Sector_Ops #51, comment 8300623092), item 2. Start note: comment 8300979784. Stacked on the Sector Intelligence probe entry (`2027-01-02-si-feed-probe.md`).
- **Change:** `conditions_sources.FEEDS` gains `fish` (`brainId` `biological-state`). It is `AVAILABLE` when the Engine served an `AVAILABLE`, `NOT_VALIDATED` list with at least one species, and `UNKNOWN` otherwise. `lastUpdate` is `reviewedAt`. Cadence 365 days, so the entry is green within the Engine's 730-day limit. No species is copied into the projection.
- **Effect today:** none until an Orchestrator deploy. With `SECTOR_CONDITIONS_FISH_OUTPUT` off, every point is `UNKNOWN` and Fish's boxes 3 and 5 stay ✗, with the reason "no value served" in place of "no tile".
- **Not done: Fish box 4's customer lane.** The Publisher plans from a publication's write set, and the source of the private presence list is undecided (#421). That is Michael's decision.
- **Unchanged:** switches, scores, rubrics, validation status, rules, IAM, Firebase, the phone contract.
