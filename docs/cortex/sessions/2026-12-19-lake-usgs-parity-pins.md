# Lake: the new USGS reader keeps today's sensor at Conroe TX and Livingston TX (2026-12-19, approved-work runner)

Scope: the Lake part of the USGS move, merged under the standing approvals (item 3: clean review, green checks, switch off). It unblocks the comparison described in Sector_Ops #51
comment 7862707724, which asked which sensor is right; that question stays open. **The default is unchanged (`LAKE_USGS_API=legacy`); nothing was deployed, and no served level, agreement rule, binding, score or status changed.**

Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the briefing, `ops-check` and `data-check` were not run. No Swift toolchain either: the
Swift build and tests run in CI only. This session did not contact USGS.

## The evidence
| Lake (gauge, 62614) | Sensor legacy serves | Sensor USGS marks Primary |
|---|---|---|
| Conroe TX (08067600) | `6d11217d`, begins 2026-08-17, 761/761 | `174e4850`, begins 2007, 631/761, up to 0.04 ft apart |
| Livingston TX (08066190) | `2f692bf6`, begins 2026-08-10, 763/763 | `073537eb`, begins 2007, 202/763, up to 0.17 ft apart |

## The decision, and what it is not
Two questions were being asked as one:
1. **Does moving to the new service change what we serve?** It should not. So the reader names the sensor whose readings legacy returned in the one 8-day window compared. This is a
   reversible choice (standing item 6). Legacy does not choose a sensor: it joins them, last one wins. If the named sensor has a gap, legacy may fill it from the other one and v1 will not.
2. **Is that the better sensor?** Not known. USGS's Primary mark is evidence for the other one. No committed data separates them, and both river authorities' own pages are
   recorded as forbidden to us (`lake-agency-feeds/SOURCES.md`). In that window they were up to 0.17 ft (2 inches) apart.

**This reverses the earlier note the same day** (`2026-12-19-lake-usgs-named-series.md`), which left Livingston unnamed until question 2 was settled. The alternative was to leave both gauges out of the
comparison, as for Buchanan and Travis; but USGS is the first source at both, so they should be compared. Until the question is settled no day would be clean, and it is a question that exists on the legacy service too and that the migration does not make worse.

**What "agree" now means at all four named gauges:** the new service still returns the same sensor with the same values. It no longer says that USGS's own mark would pick that sensor.
A clean day must not be quoted as proof that the sensor is right.

## Limits
- Both named sensors are only four months old. If USGS retires one, its last readings go stale (about 4 hours) and the lake falls to its NWPS source (`LCTT2`, `LVDT2`), if that is fresh;
  `pinned-series-missing` only appears once the old readings leave the 8-day window. If NWPS fails too, the lake shows its last reading, marked stale, then no level once the window passes.
- The shadow line for these gauges no longer prints the USGS marks (`primary`, `sub`, `begin`).
- Live level only. Daily history is picked by the Primary rule, so history and the live level may come from different sensors, up to the gaps above.
- The shadow build on the Mac mini must be rebuilt from main to use this.

## Open
Which sensor is better at Livingston and Conroe: ask USGS. The lakes' NWPS gauges can't settle it: our records mark them
USGS-owned and not independent (`LAF-2026-12-16.2.table.csv`), so a match would only show which sensor NWPS relays.

## Review
Round 1 (50a673cd): code sound; 1 MEDIUM and 5 LOW, all wording (claims wider than the evidence, the NWPS check above). All fixed.
