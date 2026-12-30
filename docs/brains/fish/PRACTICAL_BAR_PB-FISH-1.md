# PB-FISH-1: Fish's practical bar (ADOPTED 2026-12-30)

**Adopted by Michael** in chat, 2026-12-30 14:02 CT ([Sector_Ops #51 comment 8233061083](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8233061083), item 3).
**Adopting it is not passing it. Fish does not pass it today**, and its validation status stays `NOT_VALIDATED`.

The criteria below are the draft's, word for word (`FISH_PRACTICAL_BAR_DRAFT_2026-12-17.md` §3, PR 336 at `8f476bf2`). No threshold changed. FISH-NOW-1,
the capability rubrics and `biological-state-score-v1` stay as they are: this bar changes no score or rubric. A change to a criterion needs Michael.

Question it answers: **can the app tell a bowfisher which target fish are in this lake and whether they are likely spawning (in the shallows) now, without
saying anything false?** Thresholds are set before any new data is read.

| # | Criterion | Bar | Owner | Data (all public) |
|---|---|---|---|---|
| P1 | Target species present at a lake (8 TARGET species: bigmouth and smallmouth buffalo, bowfin, common, grass and silver carp, longnose and spotted gar) | precision ≥ 0.90 on a frozen sample of ≥ 30 lakes in ≥ 3 regions; a species with no evidence is not shown (no `UNKNOWN` to customers) | Fish | USGS NAS occurrences, state lake survey reports |
| P2 | Spawn window per species and region (temperature and date) | ≥ 80% of dated public spawn records fall inside the shown window; ≥ 20 records over ≥ 2 regions per species shown; a species without enough records shows no window | Fish | DOI-listed literature and agency reports, frozen before scoring |
| P3 | Legal and protected species | 100% agreement with the state regulations for every state served (product safety) | Fish (and the customer Engine table) | state regulations |
| P4 | Engine and Fish agree | the customer Engine's species temperatures and windows match the Fish bundle, or the difference is listed and decided | Fish | repo |
| P5 | No unsupported behaviour claims | a behaviour rule is shown only if it passed its test (rising stage stays hidden: NOT_ACCEPTED) | Biological Brain | FISH-NOW-1 record |
| P6 | Runs and publishes | publishes on every knowledge version change with no failed run | Fish | readiness box 2 |

**Not required by this bar:** per-lake behaviour state (waits for Depth and Vegetation), electrofishing-grade habitat validation, regional transfer scoring,
tournament records (never used, owner decision 2026-11-23), owner field data (optional, RS-39).

## Where Fish stands (2026-12-30)

| # | State | Evidence |
|---|---|---|
| P1 | **Not met: too little data** | Two of three tests fell short of 30 lakes (19 of 40, 13 of 45). The third passed its own test (37 of 37 readings agreed, 15 of 21 lakes) but had no lake minimum, so it isn't a pass here ([status record](STATUS_RECORD_2026-12-28.md)) |
| P2 | **Not met: too little data** | At most 8 usable records for any species; 20 needed. So no species may show a spawn window ([status record](STATUS_RECORD_2026-12-28.md)) |
| P3 | **Not measured** | |
| P4 | **Not met: listed, not decided** | 24 species-region pairs: 0 match, 15 differ, 4 have only a draft Fish rule, 5 have none ([result](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159925869)) |
| P5 | Met | Nothing is shown |
| P6 | **Not met** | No Fish run on record since about 2026-10-19. The daily hidden run is deployed; it starts when Fish is switched on in the execution control |

Meeting every criterion supports a request to change Fish's validation status. That change is still Michael's (readiness box 6 reads the recorded status).
