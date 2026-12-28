# DAM-RELEASE-RETRO-2026-12-28: result

**NOT_SUPPORTED.** A USGS gauge below a dam can't be assumed to show what the dam is releasing. 7 of 12 scorable dams passed; the mark was 80%. Within 5 km, 6 of 9 passed.
Scored once with the frozen tool (`PLAN.md`, amendment 1). Research only: no score, status, setting or Firebase data changed.

## A. Gauge against the operator's own outflow (Dec 2025 to Nov 2026, daily)

| Dam | Gauge distance | Days that match | Typical gauge / operator | Result |
|---|---|---|---|---|
| Lake Shelbyville, IL | 0.2 km | 97% | 0.99 | Pass |
| Seminole, GA | 1.0 km | 100% | 1.00 | Pass |
| Carlyle Lake, IL | 1.1 km | 90% | 1.00 | Pass |
| Possum Kingdom, TX | 1.4 km | 97% | 1.14 | Pass |
| Tuttle Creek, KS | 2.8 km | 88% | 0.99 | Pass |
| Grand Lake, OK | 3.3 km | 89% | 1.03 | Pass |
| Folsom, CA | 9.8 km | 98% | 0.92 | Pass |
| Wappapello, MO | 1.4 km | 84% | 1.153 | Fail: just over the 1.15 bias limit. Caused by a date-label flaw, see below |
| Don Pedro, CA | 4.0 km | 29% | 0.22 | Fail |
| Grenada, MS | 4.2 km | 26% | 1.13 | Fail: the operator recorded no release on 234 of 355 days, while the gauge read about 97 cfs. On the other days 52% match |
| Fort Gibson, OK | 10.7 km | 4% | 2.25 | Fail: the gauge is on the Arkansas River, the dam on the Grand |
| Branched Oak, NE | 13.9 km | 92% | 1.55 | Fail: a constant guess did better (95%), and the median release is 0.5 cfs |

Rend Lake (IL) and Jordan (AL) could not be scored: USGS returned no daily means for their gauges. No dam's two series were the same numbers.
Matching means within 25% or 50 cfs. Possum Kingdom's median release is only 105 cfs; on the 25% rule alone, 81% of its days match.

### Found after scoring (not registered; the verdict above stands)
The tool labels an operator's daily values with a fixed standard-time offset. Carlyle, Shelbyville and Wappapello stamp theirs at local clock midnight, so summer days landed a day early and one shift could not line up both seasons. With the real local date, and the shift still chosen on year 1:

| Dam | Days that match | Typical gauge / operator |
|---|---|---|
| Wappapello | 84% becomes 89% | 1.153 becomes 1.149: **would pass, barely** |
| Shelbyville | 97% becomes 100% | 0.99 |
| Carlyle | 90% becomes 91% | 1.00 |

That would make 8 of 12 overall (67%) and 7 of 9 within 5 km (78%). Both are still under 80%, the second by one dam.
Fort Gibson looks like a pairing mistake: the survey picked the nearest gauge downstream, which is on a bigger river. Without it, the registered result is 7 of 11. The same 15 km search picked the other gauges, so each pairing needs a check before use.

**Checked per dam, not assumed:** distance alone does not sort the passes from the failures. Folsom passed at 9.8 km; Don Pedro and Grenada failed at about 4 km. Why those two failed was not tested.

## B. Night readings
178 of 198 gauges (184 of 204 lakes) had a usable reading on at least 90% of sampled nights in both years. They are there at night, but A says what they measure is the river, not always the dam.

## C. The operator's own record
26 of 30 lakes had a value on at least 90% of days in year 2. The four that did not are the Missouri River dams: Fort Peck, Oahe (listed in ND and SD) and Sakakawea. Their stored series start on 2026-06-08 and have 172 usable days since, so the record is short rather than patchy.
This shows the record is complete now. It does not show how quickly each value appeared at the time.

## D. Does the evening flow hold? (exploratory, no mark)
On 91% of 32,195 usable nights, the 8 PM reading was within 25% or 50 cfs of the overnight average. (The plan words it the other way round, with the 25% taken from the 8 PM reading; that gives 92%.) Flow doubled or halved, by more than 200 cfs, on 7% of nights. 29 gauges did that on more than 10% of nights, so those dams would need re-checking during the night.

## What this supports
1. **Operator outflow from the Army Corps service first:** it is the release itself. 26 lakes have a complete enough record to go further. Next: a live check of how late values arrive.
2. **USGS gauges only as "river flow below the dam",** never as the dam's release, unless that dam has passed its own check. Seven have; Wappapello would with the corrected dates.
3. **The November count of possible sources (226 of 401 lakes) is not a count of working ones.** 188 of them relied on a USGS gauge below the dam (`releaseSource` in the stored 2026-11-01 survey, `level-release-inflow.csv`).

## Limits
- Amendment 1 also cut the request timeout from 180 to 90 seconds, and its #51 note did not mention that or the stop after four failures. Neither affects scoring.
- 12 dams is a small, non-random sample.
- Operator values are taken as truth, and some are marked manual or raw.
- SWPA has no past record to test. TVA and Reclamation were not contacted.
- A dam that passed here was checked on one year. Any use in Lake needs its own release, review and approval.
