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
| Army Corps outflow reading (Python) | **Rebuilt in Lake's Swift reader** | Lake already reads pool levels from the same service, with retries and a run-wide stop when it fails. One reader keeps those limits in one place |
| Rules: never estimate, never turn megawatts into flow, a river gauge never sets the dam's status | **Move as Lake rules** | Still right; the 12-28 gauge test supports the last one |
| Source access list (`source_access.json`) | **Its rule moves, for new release bindings only** | A new release binding may only use a source marked ALLOWED. It does not govern Lake's existing TVA and RISE readers, which it would otherwise block |
| Dam catalog, 427 lakes (`dams.json`) | **Moves as research input** | Useful for finding series; not approved knowledge |
| Schedule readers (TVA, SWPA) | **Stay off, not ported** | TVA needs permission. SWPA's access check is open and it has no past record to test. Later work under LB-17 |
| Reclamation (RISE) and USGS OGC readers | **Not ported** | Their robots.txt disallows them |
| `/lakes/{k}/states/generation`, `/brains/generation` and the other Generation paths | **Never written** | Lake's own state carries the release |
| Draft score rubric | **Retired** | No score is proposed |

## Which lakes, and on what evidence

| Lake | Value correct against a gauge (12-28) | There at 8 PM (12-30) | Lake reads its level from the Army Corps today | Use |
|---|---|---|---|---|
| Carlyle, IL | Pass | Pass, daily | Yes | **First group** |
| Shelbyville, IL | Pass | Pass, daily; once 68 h old | Yes | **First group** |
| Tuttle Creek, KS | Pass | Pass, daily; no value on the first evening | Yes | **First group** |
| Wappapello, MO | Failed as registered; passes only with corrected dates | Pass, daily | Yes | Second group: needs a fresh gauge check |
| Rend, IL | Couldn't be scored | Pass, daily | No reviewed binding | Second group: needs a binding and a gauge check |
| Branched Oak, NE | Failed; the gauge is 13.9 km away | Pass, hourly | Yes | Second group: needs a better check |
| Lake Buchanan, TX | Not tested | Pass, hourly | Yes | Second group: needs a gauge check |
| Grand Lake, Possum Kingdom, Seminole | Pass | Failed; entry times unreliable | Yes | Wait for the 8 PM recording below |
| Folsom, CA | Pass | Failed, and 4 to 6 h old in every live read | No reviewed binding | Unlikely as hourly. Wait for the recording |
| All others | Failed or not tested | Failed or not tested | Mixed | `UNKNOWN` |

The first group gives **the latest daily release, never "releasing now"**. It adds little for tonight on its own. Its value is proving the path safely before live lakes are added.

## Changes in Lake
1. **A release source of its own, per lake.** Today a release is only taken from the source that supplied the level, and is called stale by that source's timing (`LakeLevelClassifier.releaseState`). A daily release beside a 30-minute level would always look stale. Each lake gets a release binding: series, office, kind, what its time stamp means, and its own stale limit (3 h or 48 h, as tested).
2. **An off switch that has to be built.** Lake compiles its bindings into the program and never checks whether a knowledge release was approved. The three lakes in the first group already have reviewed *level* bindings, so without a new gate the next routine deploy could publish releases. Therefore:
   - release bindings live in **their own file**, outside the approved level-binding release, so that approval is untouched;
   - each has its own `candidate` or `reviewed` status, and the runner reads and publishes only `reviewed` ones;
   - every one starts as `candidate`;
   - a test proves that with only candidates, Lake makes no extra request and its output is identical to today's.
3. **Say what kind of value it is.** Add optional fields to `LakeReleaseState`: `period` (`DAILY_MEAN`, `DAILY_READING`, `HOURLY_MEAN`, `HOURLY_READING`) and `periodEnd`, the end of the time an average covers. `observationTime` stays the operator's own stamp. Existing fields keep their names and meaning. The schema describes `release` only as an object today, so its fields should be typed there too.
4. **Time stamps.** Carlyle, Shelbyville and Wappapello stamp at local clock midnight; Tuttle Creek's values are stamped 12:00 UTC (seen in the stored responses). The binding records this. A fixed offset caused the 12-28 date error.
5. **Old and missing values.** An old value is handled as TVA's is today: published with `stale: true`, and readers must treat stale as unknown. No binding, a failed read or wrong units gives no release. Zero from the Army Corps is a real value and is kept; TVA's "zero means no value" rule is not changed.
6. **When the level is missing, so is the release,** as today. Changing that would alter what a lake state means and isn't needed for the first group. A failed release read adds a flag; it doesn't fail the lake or the run.
7. **Provider ownership.** `usace-cwms-release` in `providers/PROVIDERS.json` belongs to Generation. Ownership moves to Lake, and it is added to Lake's `brain.json` and certification spec (`brains/lake/tests/lake_cert_spec.py`). `generation` stays an authorized consumer while its archive is on disk, because the certification kit checks that every declared provider lists the Brain. Lake's contract says a new LB-09 provider needs its own approval.

Load: one extra request per reviewed release binding per run, inside the existing Army Corps retry and stop limits.

## Order of work

| Step | What | Needs Michael? |
|---|---|---|
| 1 | Record what the Army Corps service shows at 8 PM each evening for 27 evenings, all 29 records. Plan and marks on #51 first | Start of the recording |
| 2 | Gauge checks for the second group, with corrected dates and hand-checked gauge pairs | No |
| 3 | Lake code and tests on a branch, all bindings `candidate`; dry runs compared with today's output. **Not merged before step 4**, because it adds public fields | No |
| 4 | Approve the new fields, the provider move and each lake's release binding | **Yes** |
| 5 | Mark Generation RETIRED (below) | **Yes, to merge** |
| 6 | LB-09 validation status and rubric | **Yes, separately** |

Steps 1 and 2 can run while step 3 is built. Step 5 doesn't have to wait for step 4.

## Retiring Generation
Follow the Weather and Moon retirement ([#394](https://github.com/Sector-Bowfishing/Sector_Engine/pull/394)): mark it, stop it from starting, keep the entries.

**Changes:**
- `control_manifest.json`: a `retirement` block. `orchestrate.planned_executors` already refuses a Brain that has one.
- `cutover_order.json`; `brains/generation/brain.json` and `README.md` notes; `docs/brains/GENERATION_BRAIN_*.md` marked retired
- `tools/ops/tests/test_brain_readiness.py`: the tool already skips a Brain with a `retirement` block; its test expects Generation
- The tests that list active or planned Brains
- `docs/cortex/engineering-status/inputs/decisions.json`: withdraw Generation's open decisions, including D-H (moving dam releases *away* from Lake). Keep D-G (TVA permission and the SWPA check), re-homed to Lake.
- `docs/cortex/engineering-status/inputs/source.json`: Generation's decision ids, and its next work, which still says dam releases move away from Lake. Then refresh `inputs/certification.json` and regenerate the status file.
- `docs/cortex/CORTEX_GAPS.md`: withdraw CG-3.1-20

**Stay as they are:** `keys.py`, `publisher/registry.py`, `BrainPlatform.swift`, `stable_brain_ids.json` and both `platform/security` plans keep the id. Stable ids are never reused, and no security file needs to change. The draft rubric stays an unused draft. `brains/generation/` stays on disk until Michael approves deleting it; that would need its own search for readers.

**The app's Generation tile is separate.** It never reads this Brain. Its live values come from the Engine, and when switched to `serve` it can take the *choice of dam* from a different Lake binding (`GenerationBindingOutput.swift`). The new release bindings must not feed that path.

## Risks
- **Entry times can mislead.** The service replaces them when old values are entered again. Only values seen live at 8 PM prove timing for most lakes.
- **Small evidence.** Three lakes, one year of gauge data, one December of timing. No flood.
- **TVA and RISE.** Lake already has readers for both, outside this design and not extended by it. Both sites' robots.txt files disallow automated reading, so their standing depends on the permission requests.
- **Cortex.** Its architecture already lists dam releases under Lake, so no Cortex change is needed for ownership. Only the gap row CG-3.1-20 is withdrawn.

## Done when
Lake publishes a release with the right period and age for each approved lake whose level is observed, and none for lakes without an approved source. TVA lakes are unchanged. Generation is registered as RETIRED, can't be started, and no live component reads it. The app's Generation tile has not changed.
