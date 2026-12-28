# FISH-PRESENCE-LIST-2: one official survey per lake, read twice (pre-registration)

Written 2026-12-28 (UTC), registered on Sector_Ops #51 **before any of these lakes is searched**. Research only: it changes no score, rubric,
validation status or live setting and shows nothing to users.

**Direction (Michael, chat, 2026-12-27):** "Yes, one is enough", answering whether one official survey, checked by a second reader, is enough to
show a fish. FISH-PRESENCE-LIST-1 needed two different surveys and was INSUFFICIENT: most lakes have one readable public survey.

## 1. Lakes
`tools/research/fish_presence_survey.py order` lists lakes per region in a fixed hash order, without LIST-1's 40 lakes and the 5 pilots.
Finders go down the list and take each lake that has a readable official survey, until the region's quota: SOUTHEAST 12, MIDWEST 10, PLAINS 9,
TEXAS 7, NORTHEAST 7 (45). At most 40 lakes per region are looked at. Every lake passed over is recorded with its reason
(`NO_SURVEY_FOUND`, `SITE_REFUSED`, `CANNOT_BE_READ`); the scorer refuses gaps.

These are lakes with good public records, so the result says nothing about how many lakes can be covered.

## 2. The survey
A document by a government fisheries or environment agency, or by its contractor, that reports fish sampled in this lake in 2000 or later. The finder takes the most recent readable
one that covers the general fish community or, failing that, the most recent management report with survey catches. The finder does **not** look
for the target species or choose by them. The file is saved and hashed; both readers use that same file.
A source that refuses automated reading is not used or worked around. ScienceBase and iNaturalist are not contacted.

## 3. Two blind readings
Reader A and reader B, different agents who never see each other's answers, answer all 8 species of LIST-1 for every surveyed lake:
`NAMED` when the document says the species was caught or is present in this lake in 2000 or later, with `quote` (at most 14 words) and `where`
(page or table); otherwise `NOT_NAMED`. The river below the dam, another lake, older records alone, and plain "buffalo" or "gar" do not count;
plain "carp" counts as common carp only beside a separately named grass or silver carp. Stocking alone counts only for grass carp from 2010 on.

## 4. Scoring (once, after all hashes are on #51)
A claim is a species A read as `NAMED`. It is confirmed when B read it as `NAMED` too.
- **PASS:** at least 90% of claims confirmed, with claims on at least 30 lakes in at least 3 regions. Fewer is INSUFFICIENT; otherwise FAIL.
- **What this measures:** whether the survey is read correctly. It does not measure whether the survey itself was right.

## 5. Use
Only confirmed rows go into the private candidate list. LIST-1 rows join it when they were confirmed there, or when its blind check found the
same official survey independently and that survey meets section 2. The list stays `CANDIDATE` until Michael approves it.
