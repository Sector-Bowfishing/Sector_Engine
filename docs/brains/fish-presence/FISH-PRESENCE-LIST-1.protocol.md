# FISH-PRESENCE-LIST-1: which target fish live in 40 lakes (pre-registration)

Written 2026-12-28 (UTC), registered on Sector_Ops #51 **before any lake source is read**. Direction: Michael's chat of 2026-12-27, "Yes, lake
fish first". Amended once before any source was read: a row may give up to three sources. Research only: it changes no score, rubric, validation status or live setting and shows nothing to users.

## 1. Question
When Fish says a target species lives in a lake, is it right? The draft bar (PB-FISH-1 P1, not adopted) asks for at least 90% right over
at least 30 lakes in at least 3 regions.

## 2. Lakes (fixed)
40 lakes drawn by `tools/research/fish_presence.py draw` from the lake directory: SOUTHEAST 14, MIDWEST 10, PLAINS 6, TEXAS 5, NORTHEAST 5,
in hash order. A border lake listed under two states counts once. The 5 pilot lakes are left out because their presence was already seen.
No lake is swapped, whatever is found.

## 3. Species (fixed)
Bigmouth buffalo, smallmouth buffalo, bowfin, common carp, grass carp, silver carp, longnose gar, spotted gar.

## 4. What counts
A source that names the species **and** this lake (its own water, not the river below the dam or the wider basin), for a year from 2000 on:
a fisheries agency's survey, management report or lake page; a federal or museum occurrence record; a peer-reviewed paper or thesis; or a
state record fish or fish-kill report from the agency. An undated agency lake page counts as the year it was read. "Buffalo", "gar" or
"carp" without the species does not count, except that an agency's plain "carp" next to a separately named grass or silver carp is common carp.
Stocking alone counts only for grass carp stocked from 2010 on.

Not used: tournament records (owner decision 2026-11-23), range maps, general guides, fishing-tip and forum pages, AI summaries, and any
source that refuses automated reading (listed as blocked, never bypassed). ScienceBase and iNaturalist are not contacted.

## 5. Two blind passes
1. **Claims.** Agents A find, for each lake and species, the best qualifying source. No source, no claim.
2. **Check.** Different agents B, who never see the claims or that claims exist for a lake, answer all 320 lake-species pairs:
   `PRESENT` with a source, `ABSENT` (a source says it is not there, never took hold or is gone), or `NOT_FOUND`.
Neither opens Fish's private presence data. Every row carries `source` (address), `title`, `observation` (which survey, specimen or statement
is behind it), `year` and `quote` (at most 14 words). A row may give up to two more sources in `also`, with the same fields.

## 6. Scoring (once, after both hashes are on #51)
A claim is `CONFIRMED` when B found it PRESENT in at least one source that differs from every source of the claim and rests on a different
observation (section 8); `SAME_SOURCE` when B found
only the same one(s), comparing every source of both rows; `NOT_FOUND`; or `CONTRADICTED`.
- **PASS:** `CONFIRMED` / all claims is at least 0.90, with claims on at least 30 lakes in at least 3 regions. Fewer lakes or regions is
  INSUFFICIENT. Anything else is FAIL.
- An unconfirmed claim counts against the pass even though it may be true. This makes the bar harder than plain precision, on purpose.
  The share that also counts `SAME_SOURCE` is reported beside it and decides nothing.

## 7. What the result is used for
Whatever the verdict, only `CONFIRMED` rows may go into a candidate list for the Fish tile. Turning anything on stays Michael's decision.
Per-lake results are private: they stay in the Fish research folder, and only counts are published.

## 8. Second amendment (2026-12-28, before the lists were frozen, compared or scored)
An independent code review found two ways the scorer was too easy. Both changes can only lower the share.
1. A claim with two sources counted as confirmed when B found just one of them. Now B must bring a source the claim does not have.
2. "A different observation" was a comparison of wording, so one survey described in two ways looked like two. Now a separate judge, who is not
   told what the marks are for, marks each possible pair `SAME` or `DIFFERENT`; when unclear, `SAME`. The scorer refuses unmarked pairs.

Source screen, applied to both lists before the freeze: a source whose own site refused automated reading is dropped, including a row that rests
only on its search-result text or on someone else's copy. Records the agency itself publishes through GBIF's public API are kept. The screen can move the share either way.

When this was written the Fish session had seen a summary of one of the two claim lists (18 claims on 10 of 20 lakes, before the screen) and
nothing from the check.
