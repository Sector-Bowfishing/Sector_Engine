Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

## Wind for the next 7 nights: the better source also wins for tomorrow night, and a "could get windy" note covers its weak spot (research only, 2026-12-20)

**Summary**
- **Switching nights 2 to 7 to NBM (the National Weather Service blend) is supported for tomorrow night too.** It puts tomorrow night in the right wind range 67% of the time, against 46% with today's source.
- **Its weak spot is windy nights.** It misses more of them than today's source. A simple note, "could get windy", more than makes up for that.
- **It works anywhere in the lower 48.** Nothing has to be measured or set up lake by lake.
- Nothing live changed. The switch is built and still off in code. The note isn't built.

### How often the wind range is right
The ranges are the app's own: up to 4, 7, 11, 15 and 20 mph, and above.

| Night | Today's source | NBM |
|---|---|---|
| Tomorrow (about 24 h) | 46% | **67%** |
| 3 days ahead | 44% | **62%** |
| 5 days ahead | 41% | **57%** |
| 7 days ahead | 37% | **51%** |

**Check A (tomorrow night): PASS.** 21 points better (95% range 18 to 24). Tonight keeps today's source, which was slightly better there (70% against 68%).

### Windy nights caught (an hour of 15 mph or more)
| Night | Today's source | NBM alone | NBM plus the note |
|---|---|---|---|
| Tomorrow | 64% | 48% | **72%** |
| 3 days ahead | 53% | 37% | **62%** |
| 5 days ahead | 45% | 25% | **52%** |
| 7 days ahead | 37% | 13% | **42%** |

**Check B (the note): PASS at every lead checked.** The note shows when today's source says windy and NBM doesn't. It would show on 9 to 13% of nights.

| What the two sources say about tomorrow night | It really got windy |
|---|---|
| Both say windy | 87% |
| Only today's source says windy (the note) | 39% |
| Neither says windy | 5% |

So the note means "about a 1 in 3 chance", not "it will be windy". Seven days out, even with the note, more than half of windy nights are missed.

### How far to trust it
- **A re-check of saved data, not a fresh test.** It uses 44,982 nights at 144 airports near 154 lakes, Nov 2025 to Sep 2026. The rules were written and pushed before the run. The error of each source was already known.
- **Airports, not water.** Wind is usually stronger over open water.
- **Day 2 isn't in the files.** The days on either side both improve.
- The 3 to 7 day figures match the separate count made on 2026-11-05 to within 1 point. The tomorrow-night figure comes from the same code, and no one else has recomputed it.

### Next
1. Turn on NBM for nights 2 to 7. This changes what customers see, so it needs Michael's yes.
2. Build the "could get windy" note in the Engine, switched off, then in the app.

**Files:** [plan](PLAN.md) · [results](results.json) · `tools/research/wind_outlook_nights.py`
