# Wind for the next 7 nights: two checks on data already saved (plan, written before the run)

Re-analysis of the W1 and W1b files (forecasts and airport readings, 144 stations near 154 lakes, Nov 2025 to Sep 2026). **No new data, no network.** Not a fresh test: the
two sources' error, and how many windy nights each catches, are already known (`../APP_WIND_SOURCE_REVIEW_V1.md`). Not known: both results below.
No score, rubric, switch or screen changes. The files end 2026-09-30, so Wind H2 is not touched.

**Night:** hourly wind from 18:00 to 06:00 local solar time, as in the app; a night counts with at least 10 forecast and 10 observed hours. **Wind range:** the app's bands (4, 7, 11, 15, 20 mph)
on the night's average. **Windy night:** an observed hour of 15 mph or more. Each station counts once. 95% ranges resample stations (1,000, seed 20261220).

## Check A: is NBM also better for tomorrow night?
The switch covers nights 2 to 7, but only days 3 to 7 ahead were checked for the wind range. Tonight was slightly worse with NBM. Lead: about 24 h.
- **PASS:** NBM lands in the right range at least as often as today's source, and the low end of the difference is above -1 point.
- **FAIL:** anything else. Then tomorrow night should stay on today's source.

## Check B: can a "could get windy" note bring back the windy nights NBM misses?
- **Note shown when** today's source has an hour of 15 mph or more and NBM has none. Nothing is fitted.
- **PASS at a lead** when all three hold (the marks already set for the live risky-night flag): the note catches at least 30% of the windy nights NBM misses; noted nights are windy at least 3 times as
  often as nights where neither source says windy; and at most 20% of nights get the note. **Overall PASS:** every lead checked (1, 3, 4, 5, 6 and 7 days).
- Also reported: how often it was really windy when both, one or neither source says so.

Limits: airports, not water, where wind is usually stronger. One season-year. Day 2 is not in the files.
