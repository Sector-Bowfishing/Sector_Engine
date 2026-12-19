# Lake: the new USGS reader names the sensor at Columbus MS and Marion SC (2026-12-19, approved-work runner)

Scope: the Lake part of the USGS move (background: Sector_Ops #51, comment 7858644796 item 2, which does not name this change), merged under the standing approvals
(item 3: clean review, green checks, switch off), answering item 1 of the Mac mini's report 7861414783.
**The default is unchanged (`LAKE_USGS_API=legacy`); nothing was deployed, and no served level, agreement rule, binding, score or status changed.**

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing, `ops-check` and `data-check` were not run. No Swift toolchain
either: the Swift build and tests run in CI only (result on PR #356). This session can't reach USGS.

## What was decided
A gauge gets a named series only where USGS's own mark can't choose (no Primary, or several), and it is the series the legacy service serves there today.

| Lake (gauge) | USGS marks | Decision |
|---|---|---|
| Columbus MS (02441390, 72020) | none Primary | Named `d6888d0a`, the headwater: 763/763 legacy readings, 163.44 ft against a 162-164 ft pool (`docs/data/full_pool.csv`). The tailwater is about 27 ft lower |
| Marion SC (02169921, 00062) | both Primary | Named `957711b4` (begins 2023-12-18): 764/764. It is the lake's last fallback |
| Livingston TX (08066190, 62614) | one Primary | **Not named.** USGS's mark says one sensor, legacy serves another (up to 0.17 ft apart). Which is right has to be checked first |
| Buchanan TX, Travis TX | series not listed | **Not fixable in the reader.** The new service lists no `00062` there. Both gauges are fallbacks |
| Conroe TX | not explained yet | Waits for a run in which legacy answers |

If the named series is missing, the read is refused, even when the other sensor is the only one answering: at Columbus that would be a tailwater level shown as the lake.

## Limits
- The id is matched by the 8 characters the shadow line prints, and must match exactly one series. If USGS re-issues ids, the read is refused, not wrong. Columbus has no other
  live source, so with the switch on `v1` it would then have no level at all (it has none from v1 today either).
- Naming keeps what we read today; it does not prove Marion's sensor is the right one. The 1.07 ft gap between its two series is not explained. A quick check: which one
  agrees with the lake's main gauge (02171000) on a calm day.
- The name always wins, even if USGS later marks the other sensor Primary. The shadow line for these two gauges no longer prints the USGS marks (`primary`, `sub`, `begin`).
- Live level only. Neither gauge has a history binding.
- Livingston, Buchanan, Travis and possibly Conroe still log `disagree`, so a day can't be fully clean yet.
