# Weather, Moon and Generation: status record (2026-12-28)

Copy of [Sector_Ops #51 comment 8159776193](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159776193). A record, not an approval.

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine. Research record (Claude), not an owner approval.

**In short:** Weather and Moon are retired. Generation is at 0%, and its move into Lake hasn't started. USGS gauges below dams failed as a stand-in for dam releases. The next data check needs Michael's yes.

## 1. Readiness now

| Brain | Boxes ticked (1, 2, 3, 4, 6) | Percent | Evidence |
|---|---|---|---|
| Weather | None | 0%, **retired**, no longer counted | [#394](https://github.com/Sector-Bowfishing/Sector_Engine/pull/394) |
| Moon | None | 0%, **retired**, no longer counted | [#394](https://github.com/Sector-Bowfishing/Sector_Engine/pull/394) |
| Generation | None | **0%** | [Control manifest](https://github.com/Sector-Bowfishing/Sector_Engine/blob/9e71820c/jobs/brain_platform/sector_brain_platform/control_manifest.json): manual, no scheduler owner. Its package can read 0 lakes ([#392](https://github.com/Sector-Bowfishing/Sector_Engine/pull/392)) |

I found no evidence that would tick any box. This comes from the repo; I didn't run the readiness tool against live data.

## 2. What I found

| Test | Result | Key number | Report |
|---|---|---|---|
| Moon Brain against the Engine's own moon code, one year, 54 lakes | No pass mark was set | Same darkness class on 98.35% of 19,710 nights | [Record](https://github.com/Sector-Bowfishing/Sector_Engine/blob/9e71820c/docs/cortex/sessions/2026-12-27-weather-moon-generation-decision.md) |
| Engine moonrise function, asked at sunset | **Problem found**, users don't see it | Another night's moonrise 39.1% of the time (7,167 of 18,308) | Same record |
| Weather past-data test (WX-RETRO-2026-11-23.5) | **Never run** | None. "Weather showed no gain" is untested | Same record |
| Possible dam-release sources without TVA (stored 11-01 survey plus SWPA) | A count, not a test | 226 of 401 dam lakes; 188 relied on a gauge below the dam | Same record |
| First look at gauges against dams, one week | No pass mark was set | 4 pairs: two close, one fair, one (Folsom) poor | [Post](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8127137454) |
| **DAM-RELEASE-RETRO A:** does a USGS gauge below a dam show its release? | **FAIL (NOT_SUPPORTED)** | 7 of 12 dams (58%); the mark was 80%. Within 5 km, 6 of 9. One failure, Fort Gibson, looks like a wrong gauge pairing; without it, 7 of 11 | [Report](https://github.com/Sector-Bowfishing/Sector_Engine/blob/9e71820c/docs/brains/lake/dam-release-retro-2026-12-28/REPORT.md) |
| Same test, date error corrected after scoring | Still fails; not registered | 8 of 12; within 5 km, 7 of 9 | Same report |
| Rend Lake IL and Jordan AL in test A | **Couldn't be scored** | USGS returned no daily values | Same report |
| **B:** night readings at the gauges | 178 of 198 gauges passed; no overall mark | At least 90% of nights in both years | Same report |
| **C:** operators' own Army Corps service records | 26 of 30 lakes passed; no overall mark | At least 90% of days last year. The other 4 have records only from 2026-06-08 | Same report |
| **D:** does the evening flow hold overnight? | Exploratory, no mark | Held on 91% of 32,195 nights | Same report |
| How late Army Corps values arrive | **Not run** | None | [Helper's report](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8158052649) |

- **Failed first download:** the first DAM-RELEASE-RETRO download failed because my requests were in the wrong format. I fixed that before reading any values ([amendment](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8135467169)).
- **Code tests:** the suites run for all three PRs passed, except six `tools/ops` redeploy-script tests that fail on this Mac mini. At least four fail because `tools/ops/owner-redeploy.sh:60` uses a `tee` option macOS lacks; I haven't confirmed the cause of the others. I haven't changed the script.

## 3. Merged, open, stuck
- **Merged:** [#392](https://github.com/Sector-Bowfishing/Sector_Engine/pull/392) (TVA, RISE and the newer USGS API blocked in Generation's package), [#394](https://github.com/Sector-Bowfishing/Sector_Engine/pull/394) (Weather and Moon retired, no files deleted), [#398](https://github.com/Sector-Bowfishing/Sector_Engine/pull/398) (dam-release test). Each had a clean independent review and all checks green.
- **Open:** only the PR that saves this record.
- **Stuck: the Army Corps lateness check.** The Mac mini helper's permission check denied its first command, which included a request to `cwms-data.usace.army.mil`. Nothing was read. In my session, reads from that service worked for DAM-RELEASE-RETRO.
- **Stuck: TVA lakes.** TVA's `robots.txt` forbids automated reads, so they need TVA's written permission. The [email draft](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8127137454) is ready; I don't know whether it has been sent.
- **Not deployed by me:** #394 takes effect at the next Orchestrator deploy.

## 4. Michael's answers in my chat
1. **2026-12-27 7:13 PM CT**, to "Yes to all three: drop Weather, drop Moon, and fold Generation into Lake?":
   > Yes to all three
   > I start testing permitted dam-release sources on past data and prepare both drops
2. **2026-12-27 11:24 PM CT**, to "Merge the Weather and Moon drops (#394) once CI is green?":
   > Yes, merge when green
   > I merge #394 once every check passes; no files are deleted

Each is also posted separately as an owner approval: [8159776545](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159776545) and [8159776879](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8159776879). My last question, about starting the lateness check, hasn't been answered.

## 5. Next, without Michael
- **Today:** save this record in the repo, and add the Fish tool to the list of things that read Moon's lake file.
- **After that, by 12-29:** write the design for moving Generation into Lake: what moves, what stays off, and which dams have passed their own check. Document only.
- **By 12-29:** draft the lateness test's plan and pass marks with the helper's proposal, so only one of us runs it. No data is read before question 1 is answered.

## 6. Questions for Michael
1. **May I run the Army Corps lateness check from this session on the Mac mini?** Public, free data; nothing goes to Firebase. *Recommend: yes.* This would replace the helper's run, so its permission settings wouldn't need changing.
