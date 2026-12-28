## [Wind shelter robustness research] Status record (2026-12-28)

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine. Research and status record (Claude), not an owner approval.

**In short:** this session tested Wind's bank answers and its forecast for the next 7 nights. The bank answers aren't ready to show. The better wind for nights 2–7 is supported, and it [went live this morning](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8145987134). Its weak spot, missed windy nights, is now live too, and the fix isn't built.

This covers a different part of Wind from the [18:14Z Wind record](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159771485) (night speed, Pulse shadow, sealed-data breach). I have not opened the sealed figures it warns about.

### 1. Readiness: 40% (2 of 5 boxes)
| Box | State | Evidence |
|---|---|---|
| 1 Code live | ✓ | [12-16 readiness run](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7759074809) |
| 2 Runs clean | Not ticked | That run found no finished Wind run. The [18:14Z record](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159771485) says there are still no production runs |
| 3 Real values | ✓ | Same 12-16 run. It reads the wind tile the Engine serves, not the Wind Brain's own copy |
| 4 Customer copy publishing | Not ticked | Waits on the Pulse cutover, [#389](https://github.com/Sector-Bowfishing/Sector_Engine/pull/389) |
| 6 Validated | Not ticked | Validation status is Michael's decision |

Boxes 1 and 3 are 12 days old. I did not re-run the tool, because it reads the Brain database and this session was told not to. Nothing I did moved the percent.

### 2. Tests since I started (12-19)
| Test | Result | Key number |
|---|---|---|
| Hardest hit, on real water (WIND-RW2) | **FAIL** | 79–81% right, needed 85%; badly wrong 3.5%, limit 0.5% |
| Out of the wind, on real water (WIND-RW2) | **Could not be scored** | 2 buoys, needed 5. Those two were 39–48% right, against 95% needed |
| Shore wind is lower when sheltered (WIND-RW2) | **PASS** | 14 of 15 stations. Weaker than it sounds: 8 had to be moved to reach water on the map |
| First version of that test (WIND-RW) | **Never scored** | NOAA's shoreline file was gone (404); replaced by WIND-RW2 before any reading |
| Better wind source, tomorrow night | **PASS** | Right wind range 67% of nights, against 46% |
| "Could get windy" note | **PASS**, only just at 7 days | Windy nights caught tomorrow: 72%, against 48% without the note and 64% with the old source |
| Lake Tahoe retest of hardest hit | **Not run** | Plan only; blocked (section 3) |

- **Reports:** [real water](https://github.com/Sector-Bowfishing/Sector_Engine/blob/main/docs/brains/wind/real-water-2026-12-19/REPORT.md) ([post](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7878130585)) · [next 7 nights](https://github.com/Sector-Bowfishing/Sector_Engine/blob/main/docs/brains/wind/outlook-nights-2026-12-20/REPORT.md) ([post](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7881091307)) · [Tahoe plan](https://github.com/Sector-Bowfishing/Sector_Engine/blob/main/docs/brains/wind/tahoe-2026-12-19/PLAN.md).
- **Checked by others:** a separate agent recomputed the real-water test and got the same outcomes. The Mac mini helper [re-ran the 7-night test](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7883984633): identical output, and its log shows the plan was pushed before the run.
- **The 7-night test is a re-check of saved airport data, not a fresh test on water.** Day 2 was not in the files.
- **Correction to my 12-20 post:** at 5 days ahead the old source caught 44% of windy nights, not 45%.
- **Note at 7 days ahead:** it caught 33.6% of the missed windy nights and needed 30%. The low end of its range is 29.7%.
- **Tahoe can probably only disprove the rule.** In a made-up lake with equal waves everywhere, the rule still scored 79–97%, because sensors on the bottom favor it. That holds unless the readings were already corrected for depth.
- **Search for wave records near the bank:** three usable sets found, none a fair test of both bank answers ([list](https://github.com/Sector-Bowfishing/Sector_Engine/blob/main/docs/brains/wind/real-water-2026-12-19/NEAR-BANK-RECORDS.md)).

### 3. Merged, open, stuck
- **Merged by other sessions:** real-water test ([#374](https://github.com/Sector-Bowfishing/Sector_Engine/pull/374)); 7-night test, Tahoe plan and record search ([#377](https://github.com/Sector-Bowfishing/Sector_Engine/pull/377)); run-order evidence ([#378](https://github.com/Sector-Bowfishing/Sector_Engine/pull/378)).
- **Live:** NBM wind for nights 2–7, under Michael's [12-21 approval](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-7935890486), which was given in another chat. Tonight's wind is unchanged.
- **Open:** only the PR for this record ([#407](https://github.com/Sector-Bowfishing/Sector_Engine/pull/407)).
- **Not built:** the "could get windy" note. The 12-21 approval says it does not cover it.
- **Stuck, Tahoe:** Dryad blocks downloads on new accounts for up to 3 weeks, so until about 01-09. Michael's last message here also mentions waiting for a reply; I read that as the data's author, and I have not seen one.
- **Stuck, out of the wind:** no public record has enough shore spots on small lakes. The realistic fix is our own wave loggers, which cost money.

### 4. Michael's answers in this chat
| Time (CT) | Michael's words | What it answered |
|---|---|---|
| 12-19 2:39 PM | "Yes, download them (Recommended)" (button) | Download the NOAA buoy files and shoreline map |
| 12-19 3:00 PM | "Look it up on NOAA (Recommended)" (button) | Find the shoreline map's new address |
| 12-19 3:07 PM | "Allow the lookup" | The same lookup |
| 12-19 6:58 PM | "Use the Hawaii copy" | Take the map from the University of Hawaii |
| 12-19 7:19 PM | "Look for records" | Search for public wave records near the bank |
| 12-19 8:38 PM | "Write the Tahoe plan" | Write the plan only |
| 12-19 11:14 PM | "Does me doing all of this only cover one lake?" | A question. The answer was yes |
| 12-19 11:15 PM | "I cant be doing this for every single lake. While we wait for his reply we need to keep moving to get wind strong. It just needs to be beneficial for bowfishing and how it can affect people who bowfish" | Direction, not an approval |

- The yes answers are posted separately as owner approvals: [download](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8161449481), [lookup](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8161449840), [Hawaii copy](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8161450199). All three are used up.
- **Not answered here:** I also asked whether to set a January 9 reminder, whether to park Tahoe, and whether to turn on NBM for nights 2–7. Michael gave no yes or no to those in this chat, so I record none.

### 5. Next steps without Michael
Nothing is scheduled. This session works only when it is opened.
- **When it next runs:** write the design for the "could get windy" note, on paper only.
- **After 2027-01-01:** register a check of the live nights 2–7 wind, using only forecasts issued in 2027. Sealed dates stay closed.
- **No more lake-by-lake tests,** as Michael directed.

### 6. Questions for Michael (yes or no)
1. **Build the "could get windy" note, switched off?** It adds a field to what the apps receive, so it needs your yes. Showing it would be a separate question. *Recommend yes:* since this morning, nights 2–7 miss more windy nights than before.
2. **Still run the Tahoe test when downloads open, about January 9?** *Recommend no:* it covers one lake, it probably can't prove the rule, and nothing in the app would change either way.

No score, rubric, validation status, switch or customer screen was changed for this record.

Posted on Sector_Ops #51: https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8161450634
