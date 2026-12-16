# Lake Brain: operator-truth validation v3 (`lake-operator-truth-v3`), discovery first: DRAFT, NOT REGISTERED

**Nothing may run from this file.** It has no sha256 lock, frozen list, runner or window dates. It becomes a pre-registration only after the steps in
section 9. No level value was read to write it: every number comes from committed files, or from the published results of v2 and census run 1.

`/validation/lake-brain` stays `NOT_VALIDATED`. Whether an operator-truth `PASS` may ever set `PARTIAL` is Michael's decision and is still open.

Direction: Michael, 2026-12-16 (Sector_Ops #51 comment 7787510262): all lakes at once, no cap, public read-only sources, drafts only.

## 1. Why v3, and what must be settled first

- v2 ran once (2026-11-24, #51 comment 7117812471): `INCONCLUSIVE`, as registered. It scored 7 lakes and needed 45. Its truth came only from series
  already bound to each lake. v3 finds **unbound** truth first, freezes it, then reads values.
- Census run 1 (`LGC-2026-12-01.1`, #51 comment 7588063243) ran out of budget after 152 of 648 lakes and found **0** v3-eligible lakes.
- **A bigger budget alone cannot fix that.** `v3_reachability.py` asks the census's own `independence()` about an ideal second gauge at every one of
  the 294 reviewed lakes. These are upper bounds; real gauges can only do worse:

| Case | Lakes that could qualify | Cross-agency | By primary provider | 45 lakes in 3 strata possible? |
|---|---|---|---|---|
| A. Census rules as they are | 43 | 0 | usgs 43 | **No** |
| B. A + origin evidence for unlabelled CWMS and RISE series | 71 | 66 | usgs 43, rise 10, cwms 9, a2w 9 | Yes, on paper |
| C. A, but judged against the value series only (section 4) | 61 | 0 | usgs 61 | **No** |
| **D. C + origin evidence (this draft)** | 135 | 135 | usgs 61, cwms 29, rise 28, a2w 17 | Yes, on paper |
| E. D, and evidence may also resolve a `-rev` CWMS series | 200 | 200 | a2w 62, usgs 61, cwms 49, rise 28 | Yes, on paper |

So a census run 2 under the current independence rules would spend about 14 hours and still could not give v3 a verdict. Run 2 stays useful for new
bindings. **For v3, origin evidence and the section 4 rule have to be in run 2's registered rules before it starts**, because the census accepts an
evidence file only if it was registered before its first request.

RISE: the census may not contact `data.usbr.gov` (its robots.txt disallows it). Unless that is cleared, RISE-primary lakes are out, and D is at most
107 and E at most 172. Both still span three strata.

## 2. What is validated

As v2 section 2: the **fresh current observed level** (LB-04) at night. Not history bands, trend labels, operating zones, flood state or outlooks.

## 3. Frame: every reviewed lake

All lakes in `customer_lake_level_eligible.json` at the freeze commit (294 today). **No cap and no sampling:** every lake with an eligible truth is
scored. Lakes reviewed after the freeze wait for the next protocol id; none is added or swapped. A lake with no reviewed binding publishes no level,
so there is nothing to validate there yet.

The Brain's value is `live[0]`, rebuilt as in v2 section 3.1: selection window, offset, 0.01 ft rounding, freshness gate, and the a2w office rule
(A1). TVA-primary lakes (48 h public feed) and NWPS-primary lakes (the NWS redistributes another agency's gauge) are not evaluable and are listed.

## 4. Which truth may count

Candidates come only from a **completed, counted census run 2**. Run 1's rows are not used: it was partial, and its `RULE_CURVE` verdicts compared
against a clock frozen at the start of a long run. A candidate enters the verdict only when all hold:

1. **Independent of the value series.** The census tiers apply with the same distances and the same origin rules, but the comparison is with `live[0]`,
   the only series v3 tests. A fallback or history series is not under test. Every one is still compared, and its tier is reported beside the result.
2. **Origin known on both sides.** `USACE_UNLABELLED` and `RISE_UNCONFIRMED` stay `UNCERTAIN` unless a registered evidence entry (section 5) names the
   gauge's owner.
3. **Not derived.** A series with a derived version (`best`, `rev`, `comp`, `calc`, `ccp`) stays out on either side. Case E is an owner question
   (section 10), not a rule here.
4. **Pool, position and live:** census class `POOL`, inside or within 1.5 km of the outline, live by S4.
5. **Same named vertical datum, no offset.** Both sides name the same datum in their metadata. NGVD29 against NAVD88, an unnamed datum, or any lake
   whose value series carries a fitted `datumOffsetFt` is report-only. No datum conversion or offset is estimated from values.
6. **Not already used to accept the lake.** A series that a binding review compared by value (rule R9's second source, dry-run check (b), or an offset
   fit) is report-only, since the lake was partly kept *because* it agreed. If the records don't show whether it was used, it is report-only.

**One truth per lake,** chosen without values: `INDEPENDENT_AGENCY` before `INDEPENDENT_SITE`; then sub-daily before daily; then inside the outline
before outside; then the earlier begin date; then provider, station and series in ascending text order. There is no second choice: a truth that stops
reporting leaves its lake `INSUFFICIENT`.

The 7 lakes of v2's verdict set get no special treatment. Their v2 truths are bound series, so the census does not list them and they cannot carry over.

## 5. Origin evidence

A JSON list in the census's format, `{provider, series, origin, evidence}`. Each entry needs a **public document or page from the owning agency** that
names who operates the sensor behind that series (a district water-control page, a USGS site page naming the cooperator, a project data sheet), with its
URL, the date read and a quoted line. Not evidence: the series name alone, the office that serves it, closeness of values, or a person's or model's
inference. Sources follow the census's robots and terms rules; `tva.com` is never read.

The file is written without reading any level, independently reviewed, and registered (sha256) **before census run 2 begins**. A series with no
evidence is left out of the file and counted as missing.

## 6. Window: nights that have not happened yet

21 consecutive nights, `M` = 00:00 lake-local. The first is the first midnight at least 72 h after the registration merges, so no scored value exists
when the list is frozen. Values are fetched once, between 1 and 6 days after the last night. The dates are written in at registration.

## 7. Matching, per-lake result and fleet verdict: v2's, unchanged

- **Matching and metric:** v2 section 6. PASS: `n >= 14`, at least 90 % of nights within 0.50 ft, and MedAE <= 0.25 ft.
- **Fleet:** v2 section 7, V1 to V4, evaluated on the whole verdict set **and** on the `INDEPENDENT_AGENCY` subset alone. `PASS` needs all eight; if V1
  fails on either, `INCONCLUSIVE`; otherwise `FAIL`. Strata are primary providers.
- **Go / no-go at the freeze, before any value:** if either set has fewer than 45 lakes or fewer than 3 strata with 5 lakes, V1 cannot pass. The
  protocol then says `INCONCLUSIVE` in advance, as v2 did, and Michael decides whether the per-lake evidence is worth the run. The 45 is not lowered.

## 8. Run binding and publication

One counted run on the Mac mini through `tools/research/protocol_run_ledger.py`, with the anchor, start and result posted on #51. Outputs go to the
Lake research folder only. The runner proposes no status change by itself. No binding, accepted list, score, rubric or published value changes.

## 9. Steps from this draft to a registered v3

1. Michael answers section 10.
2. Write and review the origin-evidence file (section 5).
3. Register census run 2 as a new rules id: the per-state budget (Sector_Engine #312 suggests 3,000), the section 4.1 comparison, the evidence file's
   sha256, and the ledger binding that `lake_gauge_census_by_state.py` does not have yet.
4. Run census run 2. It reads metadata only, except its existing USGS time-stamp check, which drops every value.
5. Build the frozen list from its rows with a committed script; write the v3 runner and tests; fill in the window; pin every sha256; get an
   independent review; merge. Only then is v3 registered.

## 10. Decisions for Michael

1. **Judge independence against the series being tested, not every series bound to the lake (4.1)?** Recommended: yes. v3 tests only that series, and
   the other comparisons are still reported.
2. **May evidence also resolve `-rev` series (case E)?** `-rev` looks like a district's checked copy of its own raw feed. Allowing it could
   add up to 65 lakes, but the claim needs a USACE source, which this draft does not have. Recommended: not until such a source is found.
3. **RISE:** leave RISE-primary lakes out while robots.txt disallows the host? Recommended: yes.
4. **Still open from v2:** may a v3 `PASS` set `/validation/lake-brain` to `PARTIAL`? This draft assumes no.

## 11. Limitations

- Section 1's numbers are ceilings. How many lakes really have a second gauge is unknown until run 2; run 1's 0 in its first 152 lakes is a warning.
- Two gauges on one lake can truly differ: wind set-up, or slope in a long, river-shaped reservoir. Those nights count as errors; the 0.50 ft limit is
  not widened.
- One three-week window covers one season. Ice, spring floods and summer drawdown are not tested. Neighbouring nights, and lakes on one river, are
  correlated.
- The spike filter (`LakeLevelValidity`) is not reproduced, as in v2.
