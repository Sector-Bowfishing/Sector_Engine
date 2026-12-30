# Moving Generation into Lake: design

Status: **PROPOSED, nothing built.** 2026-12-30. Direction: Michael, chat 2026-12-28 UTC, "Yes to all three" (drop Weather, drop Moon, fold Generation into Lake), Sector_Ops #51 comment 8159776545.
This document changes no code, score, validation status, switch, Firebase data or customer output.

## In short
1. Lake already has the place for this: the `release` field in its lake state (capability LB-09, in Lake's Beta scope). No new Brain, slot or path is needed.
2. Today only TVA fills that field. The move adds **Army Corps outflow for named lakes that passed their own checks**, starting with three.
3. Generation's separate package, job plan and Firebase paths are retired, not ported. It never ran in production, so users lose nothing.
4. The operator's schedule ("starts at 4 PM") does not move now. No permitted source for it has been tested.

## What moves, what doesn't

| Generation has | Decision | Why |
|---|---|---|
| Ownership of dam releases | **Moves to Lake** | Lake's D2 decision already gives it observed outflow; this ends the double ownership (CG-3.1-20) |
| Army Corps outflow reading (Python) | **Rebuilt in Lake's Swift reader** | Lake already reads pool levels from the same service, with retries and a run-wide stop when it fails. A second runtime would double the requests |
| Rules: never estimate, never turn megawatts into flow, a river gauge never sets the dam's status | **Move as Lake rules** | Still right; the 12-28 gauge test supports the last one |
| Source access list (`source_access.json`) | **Moves as is** | Lake must refuse TVA, RISE or USGS OGC additions the same way |
| Dam catalog, 427 lakes (`dams.json`) | **Moves as research input** | Useful for finding series; not approved knowledge |
| Schedule readers (TVA, SWPA) | **Stay off, not ported** | TVA needs permission. SWPA's access check is open and it has no past record to test. Later work under LB-17 |
| Reclamation (RISE) and USGS OGC readers | **Not ported** | Their robots.txt disallows them |
| `/lakes/{k}/states/generation`, `/brains/generation` and the other Generation paths | **Retired, never created by us** | Lake's own state carries the release |
| Draft score rubric | **Retired** | No score is proposed |

## Which lakes, and on what evidence

| Lake | Value correct against a gauge (12-28) | There at 8 PM (12-30) | Lake reads its level from the Army Corps today | Use |
|---|---|---|---|---|
| Carlyle, IL | Pass | Pass, daily | Yes | **First group** |
| Shelbyville, IL | Pass | Pass, daily; once 68 h old | Yes | **First group** |
| Tuttle Creek, KS | Pass | Pass, daily | Yes | **First group** |
| Wappapello, MO | Failed as registered; passes only with corrected dates | Pass, daily | Yes | Second group: needs a fresh gauge check |
| Rend, IL | Couldn't be scored | Pass, daily | No reviewed binding | Second group: needs a binding and a gauge check |
| Branched Oak, NE | Failed; the gauge is 13.9 km away | Pass, hourly | Yes | Second group: needs a better check |
| Lake Buchanan, TX | Not tested | Pass, hourly | Yes | Second group: needs a gauge check |
| Folsom, Grand Lake, Possum Kingdom, Seminole | Pass | Failed; entry times unreliable | Not reviewed here | Wait for the 8 PM recording below |
| All others | Failed or not tested | Failed or not tested | Mixed | `UNKNOWN` |

The first group gives **the latest daily release, never "releasing now"**. It adds little for tonight on its own. Its value is proving the path safely before live lakes are added.

## Changes in Lake
1. **A release source of its own, per lake.** Today a release is only taken from the source that supplied the level, and is called stale by that source's timing (`LakeLevelClassifier.releaseState`). A daily release beside a 30-minute level would always look stale. Each approved lake gets a release binding: series, office, kind (hourly or daily), what its time stamp means, and its own stale limit (3 h or 48 h, as tested).
2. **Say what kind of value it is.** Add two optional fields to `LakeReleaseState`: `period` (`DAILY_MEAN`, `DAILY_READING`, `HOURLY`) and `periodEnd`. Existing fields keep their names and meaning. This is an additive public-contract change and needs Michael's yes.
3. **Time stamps.** Carlyle, Shelbyville and Wappapello stamp at local clock midnight, Tuttle Creek at 12:00 UTC. The binding records this. A fixed offset caused the 12-28 date error.
4. **Abstain by default.** No binding, a failed read, wrong units or an old value gives no release (`UNKNOWN`). Zero from the operator is a real value and is kept; TVA's existing "zero means no value" rule is not changed.
5. **Off until approved.** The bindings go into a candidate knowledge release. Without an approved release, Lake publishes exactly what it does today.

Load: one extra request per approved lake per run, inside the existing Army Corps retry and stop limits.

## Order of work

| Step | What | Needs Michael? |
|---|---|---|
| 1 | Record what the Army Corps service shows at 8 PM each evening for 27 evenings, all 29 records. Plan and marks on #51 first | Start of the recording |
| 2 | Gauge checks for the second group, with corrected dates and hand-checked gauge pairs | No |
| 3 | Lake code and tests behind a candidate release; dry runs compared with today's output | No, while nothing is published |
| 4 | Approve the release bindings and the two new fields | **Yes** |
| 5 | Retire Generation in the platform files (below) | **Yes: the edit list, and any deletion** |
| 6 | LB-09 validation status and rubric | **Yes, separately** |

Steps 1 and 2 can run while step 3 is built. Step 5 doesn't have to wait for step 4.

## Retiring Generation's wiring
These name Generation today and must change together, as in the Weather and Moon retirement:
- `jobs/brain_platform/sector_brain_platform/`: `control_manifest.json`, `keys.py`, `cutover_order.json`, `publisher/registry.py`
- `jobs/brain-orchestrator/orchestrate.py` (planned executor); `Sources/SectorEngine/Brain/BrainPlatform.swift`
- `platform/security/identity_split_plan.json` and `publisher_security_plan.json` (**security files: ask first**)
- `providers/PROVIDERS.json`: the five sources Generation owns
- The tests that list the Brains, and `docs/brains/GENERATION_BRAIN_*.md`

**Not the same thing, leave alone:** the app's Generation tile reads the Engine's own `generation` value (`ConditionsSnapshot.swift`, `conditions_sources.py`), not this Brain. Object-storage "generation" numbers are unrelated too.

`brains/generation/` stays on disk as an archive until Michael approves deleting it.

## Risks
- **Entry times can mislead.** The service replaces them when old values are entered again. Only values seen live at 8 PM prove timing for most lakes.
- **Small evidence.** Three lakes, one year of gauge data, one December of timing. No flood.
- **TVA.** Lake's existing TVA reader is outside this design and is not extended. TVA's robots.txt disallows automated reading, so its standing depends on the permission request.
- **Cortex.** Its architecture already lists dam releases under Lake, so no Cortex change is needed for ownership. CG-3.1-20 should be closed as "folded into Lake" in a Cortex session.

## Done when
Lake publishes a release for each approved lake with the right period and age, publishes `UNKNOWN` everywhere else, nothing outside the archive names a Generation Brain, and the app's Generation tile has not changed.
