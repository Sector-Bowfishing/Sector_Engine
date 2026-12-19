# Lake: the new USGS reader keeps today's sensor at Conroe TX and Livingston TX (2026-12-19, approved-work runner)

Scope: the Lake part of the USGS move, merged under the standing approvals (item 3: clean review, green checks, switch off). It answers the Mac mini's request in Sector_Ops #51
comment 7862707724. **The default is unchanged (`LAKE_USGS_API=legacy`); nothing was deployed, and no served level, agreement rule, binding, score or status changed.**

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing, `ops-check` and `data-check` were not run. No Swift toolchain either: the
Swift build and tests run in CI only. This session did not contact USGS.

## The evidence
| Lake (gauge, 62614) | Sensor legacy serves | Sensor USGS marks Primary |
|---|---|---|
| Conroe TX (08067600) | `6d11217d`, begins 2026-08-17, 761/761 | `174e4850`, begins 2007, 631/761, up to 0.04 ft apart |
| Livingston TX (08066190) | `2f692bf6`, begins 2026-08-10, 763/763 | `073537eb`, begins 2007, 202/763, up to 0.17 ft apart |

## The decision, and what it is not
Two questions were being asked as one:
1. **Does moving to the new service change what we serve?** It must not. So the reader names the sensor legacy serves. This is a reversible choice (standing item 6).
2. **Is that the better sensor?** Not known. USGS's Primary mark is evidence for the other one. No committed data separates them, and both river authorities' own pages are
   recorded as forbidden to us (`lake-agency-feeds/SOURCES.md`). The gap is at most 2 inches.

**This reverses the earlier note the same day** (`2026-12-19-lake-usgs-named-series.md`), which left Livingston unnamed until question 2 was settled. Waiting would have kept every shadow day
unclean past 01-03, for a question that exists on the legacy service too and that the migration does not make worse.

**What "agree" now means at all four named gauges:** the new service still returns the same sensor with the same values. It no longer says that USGS's own mark would pick that sensor.
A clean day must not be quoted as proof that the sensor is right.

## Limits
- Both named sensors are only four months old. If USGS retires one, the read is refused and the lake falls to its NWPS source (`LCTT2`, `LVDT2`), a different reading.
- The shadow line for these gauges no longer prints the USGS marks (`primary`, `sub`, `begin`).
- Live level only. Daily history is picked by the Primary rule, so history and the live level may come from different sensors, up to the gaps above.
- The shadow build on the Mac mini must be rebuilt from main to use this.

## Open
Which sensor is better at Livingston and Conroe: compare both with the lake's NWPS gauge over the same days, or ask USGS.
