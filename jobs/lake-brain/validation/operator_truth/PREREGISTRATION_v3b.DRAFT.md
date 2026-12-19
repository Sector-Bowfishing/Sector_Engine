# Lake Brain: operator-truth validation v3b (`lake-operator-truth-v3b`), discovery first: DRAFT, NOT REGISTERED

**Nothing may run from this file.** It has no sha256 lock, frozen list or window dates, and the runner refuses without them. It becomes a pre-registration only after the steps in
section 9. No level was fetched to write it: every number comes from committed files, or from the published results of v2 and census run 1.

`/validation/lake-brain` stays `NOT_VALIDATED`. A v3b `PASS` does not set `PARTIAL` (section 10, answer 4).

**Why "v3b":** the id `lake-operator-truth-v3` belongs to the separate protocol in Sector_Engine #324, anchored first on Sector_Ops #51. Michael
chose this design and its future nights for the verdict (#51 comment 7796562874); #324 stays as lake-by-lake evidence. **#324 has already been scored**
(2026-12-17 06:00Z, `INCONCLUSIVE`: 5 verdict lakes, 0 with independent-agency truth; #51 comment 7796828316), and v3b's registration must say so.

Direction: Michael, 2026-12-16 (Sector_Ops #51 comment 7787510262): all lakes at once, no cap, public read-only sources, drafts only.

**v2's opening rules bind v3b word for word:** anything not written here may not decide pass or fail; thresholds are fixed and never lowered, widened or
reinterpreted after results are seen; a harness bug found after the run is fixed and the run repeated once on the same frozen set and window, with the
bug and both results reported (RS-30).

## 1. Why v3b, and what it needs

- v2 ran once (2026-11-24, #51 comment 7117812471): `INCONCLUSIVE`, as registered. It scored 7 lakes and needed 45. Its truth came only from series
  already bound to each lake. v3b finds **unbound** truth first, freezes it, then reads values.
- Census run 1 (`LGC-2026-12-01.1`, #51 comment 7588063243) ran out of budget after 152 of 648 lakes and found **0** v3-eligible lakes.
- **Finding more gauges is not enough by itself.** `v3b_reachability.py` asks the census's own `independence()` about an ideal second gauge at every
  evaluable lake (section 3: 185 of the 294 reviewed lakes). RISE is off in every row, as in the registered census rules. These are upper bounds, except the two "if no"
rows:

| Case | Lakes that could qualify | Cross-agency | By primary provider | v2's V1 possible (45 lakes, 3 strata, both sets)? |
|---|---|---|---|---|
| A. The census's own tiers | 42 | 0 | usgs 42 | **No** |
| B. A, but judged against the value series only (4.1) | 60 | 0 | usgs 60 | **No** |
| **C. B + origin evidence (this draft)** | 93 | 86 | usgs 61, cwms 22, a2w 10 | Yes, on paper |
| **C, if no site datum or fallback source can be shown** | **50** | **46** | usgs 35, cwms 8, a2w 7 | Yes, but barely |
| D. C, and evidence may also resolve a `-rev` CWMS series | 139 | 123 | usgs 61, cwms 41, a2w 37 | Yes, on paper |
| D, if no site datum or fallback source can be shown | 76 | 67 | usgs 35, cwms 19, a2w 22 | Yes, on paper |
| E. C, but second gauges from USGS only | 76 | 16 | usgs 60, cwms 12, a2w 4 | **No** |
| E, and no coordinates for bound CWMS gauges | 60 | 0 | usgs 60 | **No** |

**Added 2026-12-19: without the CWMS catalog, v3b can neither pass nor fail.** Census run 2 stopped because `cwms-data.usace.army.mil`'s robots.txt
disallows `/cwms-data/catalog/` (#51 comment 7841412935). That catalog is the only source here for CWMS second gauges, and for the coordinates of bound CWMS
gauges. Without it at most 16 lakes can have cross-agency truth (0 if those coordinates cannot be read another way), against the 45 that V1 needs. The result would be `INCONCLUSIVE` before any level is read. Cases C and D assume
the catalog may be read. The level readings themselves (`/cwms-data/timeseries?...`) are not disallowed: the rule there is `/cwms-data/timeseries/`.
Allowing `-rev` series (case D) would not rescue it: cross-agency truth would then come from two strata only (cwms and a2w), and V1 needs three.

**`INCONCLUSIVE` is the likely result.** v3b needs 45 cross-agency lakes. Case C allows 46 if no site record names a missing datum and no fallback's
source gauge can be shown (rules 4.5 and 4.6), and at most 86 if all can. Every one also needs a real second gauge and proof of who owns a CWMS gauge,
and run 1 found no eligible lake in its 152. Two things would raise the odds: showing which gauge each NWPS or TVA fallback relays (rule 4.6), and
allowing `-rev` series, which section 10 rules out for now. Without them, v3b is worth running mainly for its per-lake evidence.

USGS is the only agency the census can name without help. Almost every CWMS series has an unknown origin by rule. So a verdict depends on **proving who
owns specific CWMS gauges**, and the gauges that matter are not known until census run 2 has listed them. v3b therefore applies the evidence when it
freezes its list, after discovery and before any level is read. **Census run 2 does not have to wait for v3b.**

Table inputs: sha256 `01e461434241c6e0a16d7288b6a82bb549bdc5279161f56c35403fcd2ffb18a3` (`inputsSha256` in the script's output).

## 2. What is validated

As v2 section 2: the **fresh current observed level** (LB-04) at night. Not history bands, trend labels, operating zones, flood state or outlooks.

## 3. Frame: every reviewed lake

All lakes in `customer_lake_level_eligible.json` at the freeze commit (294 today). **No cap and no sampling:** every lake with an eligible truth is
scored. Lakes reviewed after the freeze wait for the next protocol id; none is added or swapped. A lake with no reviewed binding publishes no level,
so there is nothing to validate there yet.

The Brain's value is `live[0]`, rebuilt as in v2 section 3.1: selection window, offset, 0.01 ft rounding and freshness gate. Not evaluable, and listed
with the reason:
- TVA-primary lakes (the public feed covers 48 h);
- NWPS-primary lakes (the NWS redistributes another agency's gauge);
- a2w-primary lakes whose CWMS office is not evidenced in committed metadata (v2's rule A1);
- RISE-primary lakes, while `data.usbr.gov`'s robots.txt disallows `/rise/api`.

## 4. Which truth may count

Candidates are the rows of **census run 2**. Run 1's rows are not used: it was partial, and its `RULE_CURVE` verdicts compared against a clock frozen at
the start of a long run. Rows count only from states that run 2 ended as `DONE`. Lakes in any other state are listed as `NOT_DISCOVERED` and are not
scored; a `DONE` lake's structural gaps (a truncated listing, an oversized search box) are listed beside it. Rows older than 60 days at the freeze are
not used until their liveness is read again from metadata. The freeze script (section 9) applies these rules to the rows; the census's own `eligibleForV3` flag is not used.

**A bound series is never a candidate:** a row flagged `boundToThisLake`, or equal to any primary, fallback or history series of the lake at the freeze
commit, is dropped. (The census lists such rows; it only leaves out their independence fields.)

A candidate enters the verdict only when all hold:

1. **Independent of the value series.** The census tiers `INDEPENDENT_AGENCY` and `INDEPENDENT_SITE` with its distances and origin rules, compared with
   `live[0]`, the only series v3b tests. Its tier against every other bound series is reported beside the result.
2. **Origin known on both sides.** `USACE_UNLABELLED` stays `UNCERTAIN` unless an evidence entry (section 5) names USACE as the sensor's owner.
3. **Not derived.** A series with a derived version (`best`, `rev`, `comp`, `calc`, `ccp`) stays out on either side. Case D is not allowed
   (section 10, answer 2).
4. **Pool, position and live:** census class `POOL`, inside or within 1.5 km of the outline, live by S4.
5. **Same named vertical datum, no offset.** For either side the datum is the first of these that names one: `reviewed-lake-bindings-v1.json` (value
   series only), the USGS parameter (62614 = NGVD29, 62615 = NAVD88), the datum field of the site or CWMS location record. Different, unnamed or
   `SITE_DATUM` means report-only. So does a non-zero `datumOffsetFt` on the value series. No conversion or offset is estimated from values.
6. **Not a gauge that helped choose the lake.** Report-only when the candidate is the **same gauge** as any of these, meaning the same USGS site, the
   same CWMS base location, or within 300 m:
   - a bound fallback (check (b) compared it with the primary);
   - any bound series with a recorded offset;
   - a gauge named in `batch2Check.secondSource`.

   A bound fallback whose location is unknown (TVA, NWPS, HADS) could be the candidate itself, so every candidate on that lake is report-only unless a
   public record, found by the section 5 procedure, names the gauge the fallback relays and it is a different one. "Different" then means that nothing in the platform's record
   (id, name) identifies the candidate's USGS site or CWMS location, **and** that it is more than 300 m away when the two owners are
   known and differ, and at least 1,000 m away (the census's `otherSiteMinDistanceM`) when they are the same or either is unknown, because published coordinates are not always the
   sensor's. Where `corroboratedBy` names an agency (60 reviewed lakes), every candidate from that agency on that lake is report-only, because the record does not say
   which gauge was compared. "Recorded" means recorded in `bindings.proposed.v1.json` or `bindings.batch2.v1.json` at the freeze commit. If nothing is
   recorded there, the rule does not apply.
7. **This lake's gauge, used once.** The census's S7 test, which the census itself applies only to unbound lakes, is applied to every truth across all
   states: not bound by another reviewed lake, and no other directory lake has the station inside or nearer its outline. One station serves one lake. A station that could belong to a lake in a state that is not `DONE` (the station is in that state, or within
   1.5 km of a lake listed there) is report-only.

Ceilings A to E include rules 1 to 3 and the agency part of rule 6. The two "if no" rows are **not**
ceilings: they add rule 5 and the unknown-fallback part of rule 6 with neither exception proven (every CWMS location is assumed to name its datum).
Rules 4 and 7 can only lower every row.

**One truth per lake,** chosen without values: `INDEPENDENT_AGENCY` before `INDEPENDENT_SITE`; then sub-daily before daily (USGS: `ivAvailable`; CWMS: the interval in the series id); then inside the outline
before outside; then the earlier begin date; then provider, station and series in ascending text order. There is no second choice: a truth that stops
reporting leaves its lake `INSUFFICIENT`.

The 7 lakes of v2's verdict set get no special treatment. Their v2 truths are bound series, so they cannot carry over.

## 5. Origin evidence

A committed JSON list, `{provider, station, series, origin, evidence}`, with origin `USACE`. It covers both value series and candidates. Each entry needs a
**public document or page from the owning agency** that names who operates the sensor behind that series (a district water-control page, a project data
sheet), with its URL, the date read and a quoted line. Not evidence: the series name, the office that serves it, closeness of values, or a person's or
model's inference. If the owner is anyone else (a power company, a water district, TVA), the series stays `UNCERTAIN`. Robots and terms rules are the
census's; `tva.com` is never read.

It is written after census run 2 and before the list is frozen. It is not given to the census and changes none of its output. Because a district's pages
often show current levels, the search itself is fixed so that nobody can stop, or try harder, depending on what they see:

- **Procedure first.** The sources, their order, the search words and the page limit per series are committed before anyone opens run 2's output:
  [`ORIGIN_EVIDENCE_PROCEDURE_v3b.md`](ORIGIN_EVIDENCE_PROCEDURE_v3b.md), locked by its `.sha256`.
- **Every series, one pass.** It covers every unlabelled CWMS series that passes the other rules, and every fallback with an unknown location, in ascending text order, with the same procedure.
  Nothing is added or searched again after the pass ends, or after the number of qualifying lakes is known. The only exception is the redo below.
- **Log.** Every page opened is listed with its result, `FOUND` or `NOT_FOUND`. If a page showed a level for that lake, the log says so.
- **Check.** An independent reviewer checks every `FOUND` quote, and repeats the 20 `NOT_FOUND` series that come first in ascending
  `sha256("lake-operator-truth-v3b|" + series)`. If any repeat finds evidence, the pass is void. It may be redone once, in
  full, under a corrected procedure committed first; both logs are kept and published. A second failure ends this protocol id.

Findings about which gauge a fallback relays go in a second list, `{provider, station, series, relays, evidence}`, with the same URL, date and quote. The evidence
file, that list and the log are pinned by sha256 in the registration.

## 6. Window: nights that have not happened yet

21 consecutive nights, `M` = 00:00 lake-local, on calendar dates written in at registration. The registration is **void** if it merges later than 72 h
before the earliest lake's first `M`, so no scored value exists when the list is frozen. Values are fetched once, from 24 h after the latest lake's
last `M` and no later than 6 days after it.

**The window has a last possible date.** v2's reader, kept unchanged here, takes every USGS level from `waterservices.usgs.gov`, which USGS
[closes in the first quarter of 2027](https://waterdata.usgs.gov/blog/api-waterservices-decom). The replacement API's robots.txt disallows the paths
that serve levels, so it is not used. By the schedule recorded on 2026-11-22 (project migration plan, from USGS's degradation post; to be read again
at registration) the service is slowed in steps, is off for about 24 h on 2027-01-27 and 48 h on 2027-02-15, and is gone on 2027-02-22. To fetch
with a day to spare before the second blackout, the first night can be no later than **2027-01-23**, so v3b must be on main before
**2027-01-20T05:00Z**: in practice by the end of 2027-01-19. The fetch days should also miss 2027-01-27. A first night in the last week of January would leave
only the few days between that blackout and the closure. Any later one needs another USGS reader, which would change v2's method and is Michael's decision.

**Attempts.** One fetch counts, the first that completes; up to three may be begun. An attempt is aborted for reasons that never look at a level: the
process or its disk fails, the request budget or the window ends, robots.txt cannot be reached, or more than 20 % of one host's requests end in a
timeout, 408, 429, 5xx, a redirect or a page that is not JSON. The next attempt asks for everything again, and the ledger shows every attempt. A lake whose
own series fails in the attempt that completes is `INSUFFICIENT`. If no attempt completes, v3b ends without a verdict: nothing is scored, and the ledger and
#51 say so.

## 7. Matching, per-lake result and fleet verdict: v2's, unchanged

- **Matching and metric:** v2 section 6. PASS: `n >= 14`, at least 90 % of nights within 0.50 ft, and MedAE <= 0.25 ft.
- **Fleet:** v2 section 7, V1 to V4, evaluated on the whole verdict set **and** on the `INDEPENDENT_AGENCY` subset alone. `PASS` needs all eight; if V1
  fails on either, `INCONCLUSIVE`; otherwise `FAIL`. Strata are primary providers.
- **Go / no-go at the freeze, before any value:** if either set has fewer than 45 lakes or fewer than 3 strata with 5 lakes, V1 cannot pass. The
  protocol then says `INCONCLUSIVE` in advance, as v2 did, and Michael decides whether the per-lake evidence is worth the run. The 45 is not lowered.

## 8. Run binding and publication

One counted run on the Mac mini through `tools/research/protocol_run_ledger.py`, with the anchor, start and result posted on #51. Outputs go to the
Lake research folder only. The runner proposes no status change by itself. No binding, accepted list, score, rubric or published value changes.

## 9. Steps from this draft to a registered v3b

1. ~~Michael answers section 10.~~ Done 2026-12-17.
2. ~~Commit the evidence search procedure (section 5).~~ Done. Census run 2 is registered as `LGC-2026-12-18.1`
   (`docs/brains/lake-gauge-census/`). It stopped at its controls step on 2026-12-18 and searched no lake (section 1, case E). Michael's decision
   (2026-12-19, #51 comment 7858644796, item 3): USGS only, so census run 3 (`LGC-2026-12-19.1`) reads no CWMS and **cannot supply v3b**. The scripts below
   stay pinned to run 2's id and refuse to run. v3b waits for USACE's permission to read the catalog, then a census registration that may use it.
3. ~~Write the freeze script.~~ Done, before run 2 started: `freeze_v3b.py`. Its `metadata` step looks up the bound gauges' coordinates and datum
   (metadata only; the census records them only for bound gauges it rediscovers), `worklists` writes the two lists of section 5's procedure, and
   `freeze` applies section 4. Where section 4 leaves a case open, the choice made is listed in the script's `OPEN_CASES`, which every frozen
   list carries. Next, after run 2: `metadata` on the Mac mini, then `worklists`.
4. Write and review the origin-evidence file (section 5).
5. ~~Write the v3b runner and tests.~~ Done, before run 2 started: `run_operator_truth_v3b.py`. It refuses until the files below exist and match.
   Left: freeze the list (`frozen_v3b.json`) and commit it with `origin_evidence_v3b.json`, `relays_v3b.json` and `evidence_log_v3b.jsonl`; write
   `PREREGISTRATION_v3b.md` from this draft with the runner's window and pins blocks, and its `.sha256`; get an independent review, and merge. Only
   then is v3b registered.

## 10. Michael's decisions

Answered 2026-12-17 (Owner approval, Sector_Ops #51 comment 7823195955; his "Yes" accepted the recommended answers to 1 to 3).

1. **Judge independence against the series being tested, not every series bound to the lake (4.1)? Yes.** v3b tests only that series, the gauges that
   helped choose the lake are barred by 4.6, and the other comparisons are still reported.
2. **May evidence also resolve `-rev` series (case D)? No,** until a USACE source shows what `-rev` is. Allowing it would raise case C's lower figure
   from 50 lakes to 76.
3. **Leave RISE-primary lakes out while `data.usbr.gov`'s robots.txt disallows `/rise/api`? Yes.**
4. **May a v3b `PASS` set `/validation/lake-brain` to `PARTIAL`? No** (#51 comment 7796562874; unchanged).

**Added after his answers, stricter only:** rule 4.6 now says when a relayed gauge counts as "a different one" (1,000 m when the owners are the same or
unknown). It can only remove candidates. Michael may strike it before registration.

## 11. Limitations

- Section 1's numbers are ceilings, except the two "if no" rows. How many lakes really have a second gauge is unknown until run 2; run 1's 0 in its first 152 lakes is a warning.
- Without evidence for enough CWMS series the verdict is `INCONCLUSIVE`, however many gauges run 2 finds.
- Rule 4.6 can only act on what the binding reviews recorded.
- Two gauges on one lake can truly differ: wind set-up, or slope in a long, river-shaped reservoir. Those nights count as errors; the 0.50 ft limit is
  not widened.
- One three-week window covers one season. Ice, spring floods and summer drawdown are not tested. Neighbouring nights, and lakes on one river, are
  correlated.
- The spike filter (`LakeLevelValidity`) is not reproduced, as in v2.
