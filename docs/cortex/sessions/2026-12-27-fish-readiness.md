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

- Fish and the Engine use different region labels for the five pilot lakes; recorded on Sector_Ops #51, not changed here.

**Review round 1** (independent, changes needed; all addressed):
- While the pool is above its reference level, newly flooded ground is not in Depth's shares, so Fish could say "no shallow water". Those classes are now UNKNOWN.
- Share totals above the whole lake, broken sections, a future `generatedAt`, and reference shares of an unverified pool are now UNKNOWN.
- The list-2 scorer matches used sources by title as well, and checks every file of the release. The registered SCORE-1 scorer is unchanged; neither point could have altered its result.
- FISH-SPAWN-LIST-1, which list 2 builds on, is included byte for byte from its registered commit.

**Review round 2** (changes needed; all addressed): the flooded depth now follows the zones' own shift (survey pool), not the directory-pool shift; any stated refusal of the zones also refuses the reference shares; in the list-2 scorer, a record without a title is never counted as independent, and a rule without months is reported apart from no rule.

**Standing checks:** ops-check 0 findings. data-check, mission-audit and research-check report findings elsewhere in the repository; none names a file changed here.

**Review rounds 3 and 4:** round 3 found that the list-2 scorer crashed on a record in a region without a rule (fixed, with a whole-run test); round 4 was clean. Merged as PR 391 (`7d9e7227`).

**FISH-SPAWN-LIST-2:** frozen at 18 records, hashes posted on Sector_Ops #51 (comment 8127565254), scored once. No species passes or fails; none reaches the 20 records a verdict needs. Result: #51 comment 8127593843. Closeout: `fish-brain/closeouts/2026-12-27-fish-spawn-backtest.md` (0 findings).

**Species presence:** Fish has presence records for the five pilot lakes only. The draft practical bar (PR 336, not adopted) asks for a frozen sample of at least 30 lakes, so it cannot be measured until such a list is built.

## 2026-12-28 (UTC): which target fish live in a lake
**Direction (Michael, chat, 2026-12-27):** "Yes, lake fish first", with a checked 30-lake list and the tile switched off.

- **FISH-PRESENCE-LIST-1:** registered, amended twice before the freeze, scored once. **INSUFFICIENT:** claims on 19 of 40 lakes, 30 needed. Of 43 claims, 14 were confirmed by a different survey (8 lakes), 23 were found again only in the same survey, 6 were not found and none was contradicted. Closeout: `fish-brain/closeouts/2026-12-28-fish-presence-list-1.md`. Per-lake rows are private.
- **Tile:** `customer_fish.py` (not wired) and `GET /lake/fish` (no route by default). Design: `CUSTOMER_BRAIN_OUTPUT_PATH_V1.md` §8. It serves nothing from a list that is not `APPROVED`; no approved list exists.
- **Review round 1:** the scorer could confirm a claim from its own second source, and compared surveys by wording. Both fixed before the freeze; a species listed twice is no longer named.
- **Not run here:** the Swift build and tests (this Mac's Swift tools are mismatched); CI ran them. Six `test_owner_redeploy.py` tests fail on this Mac because its `tee` lacks an option; unrelated to this change.
- **PR 395** merged as `42bddb40` after a clean independent review and nine green checks. Not deployed.
- **Decision (Michael, chat, 2026-12-27):** "Yes, one is enough": one official survey, checked by a second reader, is enough to show a fish.
- **FISH-PRESENCE-LIST-2:** registered, frozen, scored once. **INSUFFICIENT:** both readers agreed on 33 of 33 claims, but only 13 of 45 surveyed lakes had a target species named; 30 needed. Many surveys report only sport fish.
- **FISH-PRESENCE-LIST-3:** written after that result, to add lakes, using only surveys that list every species caught. 21 lakes surveyed (24 planned; two regions ran out). **PASS:** 37 of 37 claims confirmed, on 15 lakes. It sets no lake minimum and does not turn the first two tests into passes.
- **Private candidate list:** 39 lakes, 94 rows, 17 states, status `CANDIDATE`. In a dry run the tile planner publishes nothing from it, and 39 copies if it were approved and the switch were on. Closeout: `fish-brain/closeouts/2026-12-28-fish-presence-lists-2-3.md`.
- **Review round 1 of PR 400** (text corrections needed; addressed): one grass carp row dropped, because the agency only calculated how many fish remained from 2006-2008 stockings. One other grass carp row rests on stocking alone (2014), which the rule allows. 14 rows from LIST-1 rest on two different sources, some of them not surveys; LIST-1's source documents were not saved. `CONFIRMED` is now defined to cover these. The scorer now refuses one file for both readers, long quotes, changed survey files and a skip reason its list does not have; both results are unchanged.
- **Limits:** the agreement shows that surveys were read correctly, not that they were right; both readers are the same kind of AI model.
- **PR 400** merged as `d9686259` after a clean independent re-review and seven green checks. Not deployed.
- **Approval (Michael, chat, 2026-12-27):** "Yes, approve it / I mark all 94 entries approved; the tile stays off and unconnected". It covers the list only.
- **Approved private list:** the same 94 rows on 39 lakes, status `APPROVED`, version `approved-2026-12-28.1`. Dry run: 0 copies with the switch off; 0 with it on while Fish is below `BETA`; 39 with it on and Fish at `BETA`. Closeout: `fish-brain/closeouts/2026-12-28-fish-presence-list-approved.md`.
- **Still needs Michael:** everything else in the design's "Turning it on".
- **Status record (2026-12-28, at Michael's request):** `docs/brains/fish/STATUS_RECORD_2026-12-28.md`. Fish is at 20%; only box 1 is ticked.
- **Reviews of PR 401:** the first commit (approval record) was clean. The status record was not: it left out that P1 and P2 of the draft bar are also unmet. Corrected here and on Sector_Ops #51.
