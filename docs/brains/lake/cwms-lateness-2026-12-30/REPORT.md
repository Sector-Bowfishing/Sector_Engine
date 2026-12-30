# CWMS-LATENESS-2026-12-30: result

**NOT_SUPPORTED, for both kinds.** The past record does not show that Army Corps dam-release values were there in time at 8 PM.

| Kind | Passed | Needed | Verdict |
|---|---|---|---|
| Hourly or faster: newest value at most 3 hours old on 90% of evenings | 2 of 19 | 16 | NOT_SUPPORTED |
| Daily: at most 48 hours old on 90% of evenings | 5 of 10 | 8 | NOT_SUPPORTED |

Scored once with the frozen plan and tool (`results.json`). The registered entry-time check passed: 57 of 57 new values were entered between the two reads that bracket them. 150 requests, 0 errors. Nothing was written to Firebase; no score, status or setting changed.

## The seven that passed

| Lake | Kind | Evenings in time | Typical age at 8 PM | Oldest |
|---|---|---|---|---|
| Branched Oak, NE | Hourly | 27 of 27 | 1 h | 1 h |
| Lake Buchanan, TX | Hourly | 26 of 27 | 1 h | 8 h |
| Carlyle, IL | Daily | 27 of 27 | 20 h | 44 h |
| Rend, IL | Daily | 27 of 27 | 20 h | 20 h |
| Shelbyville, IL | Daily | 26 of 27 | 20 h | 68 h |
| Tuttle Creek, KS | Daily | 26 of 27 | 14 h | 14 h, and no value on the first evening |
| Wappapello, MO | Daily | 26 of 27 | 20 h | 68 h |

A pass is safe: a later correction can only make a value look later than it was. A daily value is yesterday's or this morning's release, never a live one.

## Found after scoring (not registered; the verdicts above stand)
**Many of the failures can't be read as lateness, because the operator re-enters old values and that replaces the entry time.** The plan allowed for corrections, but not on this scale. The registered check could not catch it: it only looks at values that are new. Evidence is in `after-scoring.json` (`tools/research/cwms_lateness_after.py`) unless noted.

| Records | What was seen | Reading |
|---|---|---|
| Folsom, Oroville, Fort Gibson, Grand Lake, Possum Kingdom | Every value shared by today's first and last reads (89 to 92 each) had a new entry time two hours later; none changed value | The past ages (121, 214, 417 hours) measure the re-entry, not the delay |
| Arkabutla, Enid, Grenada, Sardis (MS), Ouachita (AR) | On 12-30 the values for 12-28, 12-29 and 12-30 were all entered in the same minute, about 3 hours after the 12-30 value's stamp (stored live reads) | Probably the same: earlier days look two days late because they were entered again |
| Seminole | 25 of 370 shared values re-entered. 1,315 values from 11-30 to 12-14 carry one entry time | Can't tell for early December |
| Bankhead, Jordan, Martin, Lay, Logan Martin, Smith, Weiss (AL) | No re-entry seen today. A day or more of values was entered at once on 12-10 or 12-14, 12-15, 12-21 and 12-29; between those, values were about 2 hours old | A real gap or a re-entry: can't tell |
| Fort Peck, Oahe, Sakakawea | One batch of 24 values each morning; 14 to 16 hours old in all four live reads | Really is once a day. Not live |
| Don Pedro | One batch on most workdays; 36 hours old in the first live read | Really is late |

**Would the verdicts change?**
- **Hourly: no.** Fort Peck, Oahe, Sakakawea and Don Pedro are late on the live evidence too. If all 15 others had passed, that is 79%, still under 80%.
- **Daily: possibly.** All five failures are in the re-entry group, so this test can't say whether daily records as a kind are good enough.

## What this supports
1. **Design work may use these seven records**, at the age shown. The two hourly ones only as "about an hour old"; the five daily ones only as "the latest daily release".
2. **Entry times in the archive can't prove lateness for the rest.** The only sound test is to record what is there at 8 PM as it happens. On today's four reads, 12 of the 19 hourly records were never more than 3 hours old, but that is one afternoon.
3. **"Army Corps first" from the 12-28 report still holds for correctness, not yet for timing.**

## Limits
- One December, no flood or outage. The four live reads cover two hours of one afternoon, not 8 PM.
- 8 PM is by longitude, so it can be an hour off the clock.
- Two dams passed both this check and the 12-28 gauge check with a daily value under two days old at worst: Carlyle and Tuttle Creek. Shelbyville passed both but was once 68 hours old.
- Any use in Lake needs its own release, review and approval.
