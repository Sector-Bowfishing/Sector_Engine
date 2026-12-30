# CWMS-LATENESS-2026-12-30: are Army Corps dam-release values there in time?

Written and registered before any value or entry time in the scored window was read. Research only: nothing is written to Firebase, and no score, status, switch or customer output changes.

**Question.** At 8 PM at the lake, how old is the newest dam-release value Lake could have read?

**Records.** The 29 operator records (30 lakes; Oahe is listed in two states) in `../dam-release-retro-2026-12-28/targets.json`: 19 hourly or faster, 10 daily. None is added or dropped.

**Source.** Only `https://cwms-data.usace.army.mil/cwms-data/timeseries`, robots-checked, one request a second, with the API's documented `include-entry-date=true`. No other host.

**Window.** The 27 evenings 2026-12-02 to 2026-12-28. The 12-28 test read values up to 12-01, never entry times.

## Method
1. **Past evenings.** For each value: its time stamp and when it was entered. At 8 PM each evening, take the newest stamp among values that are not empty, stamped by then and entered by then. Its age is 8 PM minus the stamp. No such value: the evening fails.
   - 8 PM uses the lake's longitude hour (`round(lon/15)`); it can be an hour off the clock. No clock change falls in the window.
   - A corrected value shows its last entry time, so it can look later than it first was. A pass is therefore safe; a fail may be a correction.
2. **Live rounds.** Four rounds at least 40 minutes apart, each reading the last 4 days of every record.
   - **Entry-time check:** a value first seen in a later round should have been entered between that record's two reads (5 minutes of slack). At least 90% must, over at least 20 such values. Otherwise entry times aren't trusted and the verdict is INVALID.

## Marks, per record
| Kind | Passes when |
|---|---|
| Hourly or faster: **LIVE** | The newest value is at most 3 hours old on at least 90% of evenings (25 of 27) |
| Daily: **DAY_OLD** | The newest stamp is at most 48 hours old on at least 90% of evenings. It never counts as live |

- **No values in the window:** the record fails.
- **SCHEDULED:** more than 10% of the window's values were entered over 5 minutes before the time they describe. They may be plans, not readings. The record fails.
- **Entry times missing** on more than 5% of values: not scorable.
- **UNCLEAR:** an hourly record fails, but its newest value was at most 3 hours old in all four live rounds. It still counts as a fail; corrections may explain it.

## Verdicts, one for each kind
SUPPORTED if at least 80% of the scorable records pass (hourly 16 of 19, daily 8 of 10, if all are scorable). Otherwise NOT_SUPPORTED. INSUFFICIENT if fewer than 10 hourly or 5 daily records are scorable.
Scored once. Exploratory, with no mark: typical and 90th-percentile delay, share within 24 hours for daily records, and ages in the live rounds.

## Not shown by this test
Whether a value is right, whether a daily value says anything about tonight, or how the service behaves in a flood or outage. December only. A pass permits design work, not use in Lake.
