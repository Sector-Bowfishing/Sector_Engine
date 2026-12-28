# Fish Brain: status record (2026-12-28)

Same record as [Sector_Ops #51 comment 8159842725](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159842725).

Standards: Rehtac Cortex 3.2.0 @ 12f9635, pack sector/engine. Research record from Claude; the owner approvals are separate comments, linked in section 4. Session started 2026-12-27 12:07 CT; this record covers up to 2026-12-28 12:16 CT.

**Corrected after independent review:** the first version of box 6 and question 3 didn't say that P1 and P2 of the draft bar are also unmet.

## 1. Readiness now: Fish, 20% (1 of 5 boxes)

| Box | State | Evidence |
|---|---|---|
| 1. Code live | **Ticked** | [Readiness table, 2026-12-16](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7759074809): Fish runs inside the orchestrator, which had run. The [12-28 morning summary](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8156883761) shows its hourly cycles still succeeding. I haven't re-run the readiness tool since; it needs live database access. |
| 2. Runs clean | Not ticked | No Fish run in the 24 hours checked on 12-16. The [PR 336](https://github.com/Sector-Bowfishing/Sector_Engine/pull/336) draft found none since about 10-19. A clean orchestrator cycle doesn't prove that Fish ran. |
| 3. Real values only | Not ticked | The app's conditions feed has no Fish tile. |
| 4. Customer copy publishing | Not ticked | The copy is built but not connected and is switched off. |
| 6. Validated against its bar | Not ticked | No Fish bar is adopted. PB-FISH-1 is a draft. |

Box 5 isn't counted. **Nothing I did ticked a new box.** Box 1 shows that the code is deployed, not that Fish works.

## 2. What I found

**Tests with a verdict** (each registered before scoring and scored once)

| Test | Verdict | Key number | Report |
|---|---|---|---|
| FISH-SPAWN-SCORE-1: spawn dates, first list | **Could not be scored** | No species had enough usable records. All 29 common carp records are northern, where Fish has no carp spawn rule | [result](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8127098043) |
| FISH-SPAWN-LIST-2: southern spawn dates | **Insufficient** | At most 8 records with a window for any species; 20 needed. Inside the window: common carp 4 of 4, silver carp 3 of 8 | [result](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8127593843) |
| FISH-PRESENCE-LIST-1: two different surveys must agree | **Insufficient** | Claims on 19 of 40 lakes (30 needed); 14 of 43 claims confirmed, none contradicted | [result](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8135736578) |
| FISH-PRESENCE-LIST-2: one survey, two readers | **Insufficient** | Target fish on 13 of 45 lakes (30 needed); readers agreed on 33 of 33 | [result](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8136262723) |
| FISH-PRESENCE-LIST-3: surveys that list every species | **Pass** | Readers agreed on 37 of 37, on 15 of 21 lakes | [result](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8136551901), [correction](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8136746591) |

LIST-3 was written after LIST-2 fell short, to add lakes, and has no lake minimum. It doesn't turn the earlier tests, or the draft bar, into passes.

**Other checks**

| Check | Result | Report |
|---|---|---|
| A year of the 5 pilot lakes with every live input missing | 730 states: no crash, no false "in window", every water-driven answer UNKNOWN | [session record](https://github.com/Sector-Bowfishing/Sector_Engine/blob/main/docs/cortex/sessions/2026-12-27-fish-readiness.md) |
| Reading Depth's output | **Bug found and fixed:** Fish looked in the wrong place, so it ignored every effective-depth answer. It still isn't connected to Depth or Vegetation | [PR 391](https://github.com/Sector-Bowfishing/Sector_Engine/pull/391) |
| Fish's region label against the Engine's, pilot lakes | The labels differ (`south` and `lowerMid`); all 1,140 answers compared are the same. Not changed | [note](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8127457634) |
| The Engine's own spawn table (what phones use) on list 1 | Contains 29 of 29 northern carp dates and 27 of 37 silver carp dates. The silver carp come from one river site, so this is a lead, not a verdict | [result](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8127098043) |
| Tile dry run on the approved list, nothing published | Switch off: 0 lakes. On, Fish below BETA: 0. On, Fish at BETA: 39 | [PR 401](https://github.com/Sector-Bowfishing/Sector_Engine/pull/401) |
| Independent reviews | Final review clean on PRs 391, 395, 400 and the first commit of 401. Earlier rounds found real problems, all fixed | [session record](https://github.com/Sector-Bowfishing/Sector_Engine/blob/main/docs/cortex/sessions/2026-12-27-fish-readiness.md) |
| `test_owner_redeploy.py` on this Mac | **6 tests fail** because of this Mac's `tee`; unrelated to Fish | [session record](https://github.com/Sector-Bowfishing/Sector_Engine/blob/main/docs/cortex/sessions/2026-12-27-fish-readiness.md) |

**Limits**
- Agreement shows that the surveys were read correctly, not that they were right. Both readers are the same kind of AI model.
- Of the 94 approved entries, 14 rest on two different sources, some of them record catches or agency records. One grass carp entry rests on 2014 stocking alone.
- A fish that isn't listed is unknown in that lake, not absent.
- The first presence test's source documents weren't saved.
- During the spawn search, one request went to iNaturalist before its refusal of automated reading was seen. Nothing from it was used.

## 3. Merged, open and stuck

**Merged, none deployed by this session**
- [PR 391](https://github.com/Sector-Bowfishing/Sector_Engine/pull/391): Depth reader fix, missing-input tests and spawn tests.
- [PR 395](https://github.com/Sector-Bowfishing/Sector_Engine/pull/395): the lake-fish tile (off, not connected) and the first presence test.
- [PR 400](https://github.com/Sector-Bowfishing/Sector_Engine/pull/400): the second and third presence tests.

**Open**
- [PR 401](https://github.com/Sector-Bowfishing/Sector_Engine/pull/401): records the list approval and holds this record; documents only. Its first commit had a clean review and 5 of 5 green checks. This record is a new commit, so it needs a fresh review and checks before merging.
- [PR 336](https://github.com/Sector-Bowfishing/Sector_Engine/pull/336), draft: the Wind and Fish bars. It conflicts with main in three files: `CORTEX_GAPS.md`, `engineering-status.json` and `certification.json`.

**Stuck**

| What | What's blocking it |
|---|---|
| Box 2 | A decision: a hidden Fish run writes its internal state to Firebase, and Brains that aren't ready may not write there |
| Boxes 3 and 4 | Decisions: connecting the tile, the public `fish` key, Fish at BETA, database read access and both switches |
| Box 6 | A decision: no bar is adopted. Fish doesn't meet the draft either: P1 (fish in the lake) and P2 (spawn dates) were tested without enough data for a pass, P3 (fishing rules) and P4 (Engine against Fish) are unmeasured, and P6 (box 2) fails |
| Spawn dates | Data: 30 sources refuse automated reading, so a person would have to read them |
| "What the fish are doing tonight" | Depth failed its satellite check ([result](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8127397017)) and Vegetation isn't validated ([result](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8136594964)) |

## 4. Michael's answers in this chat, word for word

| Time (CT) | Question | Answer | Approval |
|---|---|---|---|
| 2026-12-27 19:12 | Should I go with "which fish are in this lake" first, yes or no? | "Yes, lake fish first / I build a checked 30-lake list and the tile, switched off" | [recorded](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159823446) |
| 2026-12-27 19:51 | Is one official survey, checked by a second reader, enough to show a fish, yes or no? | "Yes, one is enough / I'll post the new rule, then test it on new lakes with readable official surveys" | [recorded](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159823774) |
| 2026-12-27 23:24 | Do you approve this 39-lake list, yes or no? | "Yes, approve it / I mark all 94 entries approved; the tile stays off and unconnected" | [recorded](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159824150) |

"/" marks a line break. He has given no other approval in this chat.

## 5. Next steps without Michael

These happen only while this session is running. Dates are targets.
1. **12-28:** get PR 401 reviewed again, and merge it if the review is clean and every check is green.
2. **12-28 to 12-29:** compare the Engine's spawn windows and temperatures with Fish's (P4), and list every difference. Nothing gets changed.
3. **12-29 to 12-30:** check the eight target fish against official state rules for the 17 states on the list (P3). The plan is registered here first. Sites that refuse automated reading are listed for a person.

## 6. Questions for Michael (yes or no)

1. **May Fish run hidden in the live system, writing only its internal state to Firebase?** Recommend **yes**. Box 2 can't be ticked without it, and users would see nothing.
2. **May I connect the lake-fish tile and add the `fish` key to the public conditions contract, with both switches off?** Recommend **yes**. Boxes 3 and 4 can't move without it. Turning it on would be a separate question.
3. **Do you adopt PB-FISH-1 as Fish's bar?** Recommend **yes**. Adopting it isn't passing it, and Fish doesn't pass it today: P1 and P2 had too little data, P3 and P4 are unmeasured, and P6 (box 2) fails. For P2, a species without enough records would show no spawn window.
4. **May I remove the spare working copy left from PR 395?** Recommend **yes**. It is clean and already on main.

**Dec 31:** on today's evidence Fish won't be on phones by then without yeses to 1–3, the switch-on approvals after them, and an app screen that hasn't been built.
