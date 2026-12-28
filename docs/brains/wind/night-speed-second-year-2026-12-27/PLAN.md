# Wind night speed, second year: plan and pass marks (WIND-NS2-2026-12-27)

**Research only. Written before any speed error was computed at these stations for these dates.** Changing a rule after the run needs a new plan id.

## Question
W1 (Sector_Ops #30, scored once on 2026-11-02) found that NBM's night wind speed about 24 h ahead is good enough at 142 of 150 lakes, Nov 2025 to Sep 2026.
**Do those lakes still pass in an earlier year, on NOAA's own NBM files (the source the Wind Brain reads), at the lead times that matter for tonight?**
The 142 were chosen because they passed, so some may have passed by luck. An earlier year shows that.

## Data (already saved; nothing is downloaded)
- `wind-brain/research/w-now-3-2026-11-12/cache/armA/nbm` (NBM core `WIND` 10 m, nearest cell, 00Z and 12Z runs, leads 1/3/6/12/18 h) and `cache/metar` (IEM ASOS/AWOS).
- Stations: the 134 behind the 142 lakes in `brains/wind/runtime/points.json`.
- **Valid times 2024-07-01 to 2025-10-31 only.** W1 starts 2025-11-01, so no hour is shared with it. Wind's sealed window (runs from 2026-10-07) is never opened: the tool skips
  later forecast files by name and later observations by date.
- The 8 lakes W1 failed are not in this archive. They stay excluded and are not re-tested.

**Already known about this data:** W-NOW-3 used it for one thing, how often wind reached 15 mph when NBM said less (0.86% of hours). Those event counts are public. No average error, bias or
per-lake speed score was computed from it, as far as the records show. So this is a new question on partly used data, not untouched data.

## Rules
- Observation: the report nearest the hour, within 10 min; `sknt` x 1.15078 = mph (as W1).
- Night: sun below -0.833 degrees at the station (as W1).
- Unit: one station. Lakes that share a station share its result.
- A station **passes** a cut if its mean absolute error is at most 3.5 mph and its bias is within 2.0 mph (W1's bar, unchanged). It needs 200 night pairs overall, 100 in a sub-cut;
  otherwise it is INSUFFICIENT and leaves that cut's denominator.
- Baseline: persistence, meaning the wind observed at the same station 24 h before the valid hour, on the same rows.

## Pass marks (unrounded)
| # | Check | Needed |
|---|---|---|
| P1 | All leads: stations that pass | at least 90% |
| P2 | Leads 12 and 18 h only | at least 85% |
| P3 | November to March only, all leads | at least 85% |
| P4 | Pooled error compared with persistence | at least 15% lower, **and** lower at 90% of stations or more |
| P5 | Evidence | at least 100 stations sufficient in each of P1, P2 and P3 |

**PASS** needs P1 to P5. If P5 fails the result is INCONCLUSIVE; otherwise any miss is a FAIL.

**The candidate show list** is the lakes that passed W1 **and** whose station passes P1, P2 and P3 individually. Any other lake shows nothing from Wind.

## Reported, no bar
Pooled error and bias; error by lead; share of hours within 3 and 5 mph; how often wind reaches 15 mph when the forecast is under 10 mph; 15 mph catch and false-alarm rates.

## Limits known now
Airports, not water: wind is usually stronger over open water. Older NBM version (v4), while today's is v5 since 2026-05-04. Only two runs a day. Winter on v5 cannot be checked before
2027-01-01, when the sealed window opens. **A pass approves nothing:** validation status, scores and anything users see stay Michael's decisions.

---
**Correction, 2026-12-27, added after the run (the text above is as registered).** "Already known about this data" is wrong in one place: 0.86% is the rate for hours when NBM was under
15 mph **and** the pW15 risk flag was clear. For all hours with NBM under 15 mph it is 1.74% (5,867 of 336,305). W-NOW-3 also published capture, lift and AUC, by lead, season and
station. No rule, mark or result depends on this. See [REPORT.md](REPORT.md).
