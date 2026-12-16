# Lake Brain: operator-truth validation v3 (`lake-operator-truth-v3`), discovery first: DRAFT, NOT REGISTERED

**Nothing may run from this file.** It has no sha256 lock, frozen list, runner or window dates. It becomes a pre-registration only after the steps in
section 9. No level was fetched to write it: every number comes from committed files, or from the published results of v2 and census run 1.

`/validation/lake-brain` stays `NOT_VALIDATED`. Whether an operator-truth `PASS` may ever set `PARTIAL` is Michael's decision and is still open.

Direction: Michael, 2026-12-16 (Sector_Ops #51 comment 7787510262): all lakes at once, no cap, public read-only sources, drafts only.

**v2's opening rules bind v3 word for word:** anything not written here may not decide pass or fail; thresholds are fixed and never lowered, widened or
reinterpreted after results are seen; a harness bug found after the run is fixed and the run repeated once on the same frozen set and window, with the
bug and both results reported (RS-30).

## 1. Why v3, and what it needs

- v2 ran once (2026-11-24, #51 comment 7117812471): `INCONCLUSIVE`, as registered. It scored 7 lakes and needed 45. Its truth came only from series
  already bound to each lake. v3 finds **unbound** truth first, freezes it, then reads values.
- Census run 1 (`LGC-2026-12-01.1`, #51 comment 7588063243) ran out of budget after 152 of 648 lakes and found **0** v3-eligible lakes.
- **Finding more gauges is not enough by itself.** `v3_reachability.py` asks the census's own `independence()` about an ideal second gauge at every
  evaluable lake (section 3: 185 of the 294 reviewed lakes). RISE is off in every row, as in the registered census rules. These are upper bounds:

| Case | Lakes that could qualify | Cross-agency | By primary provider | v2's V1 possible (45 lakes, 3 strata, both sets)? |
|---|---|---|---|---|
| A. The census's own tiers | 42 | 0 | usgs 42 | **No** |
| B. A, but judged against the value series only (4.1) | 60 | 0 | usgs 60 | **No** |
| **C. B + origin evidence (this draft)** | 93 | 86 | usgs 61, cwms 22, a2w 10 | Yes, on paper |
| D. C, and evidence may also resolve a `-rev` CWMS series | 139 | 123 | usgs 61, cwms 41, a2w 37 | Yes, on paper |

USGS is the only agency the census can name without help. Almost every CWMS series has an unknown origin by rule. So a verdict depends on **proving who
owns specific CWMS gauges**, and the gauges that matter are not known until census run 2 has listed them. v3 therefore applies the evidence when it
freezes its list, after discovery and before any level is read. **Census run 2 does not have to wait for v3.**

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
- RISE-primary lakes, while `data.usbr.gov`'s robots.txt disallows the host.

## 4. Which truth may count

Candidates are the rows of **census run 2**. Run 1's rows are not used: it was partial, and its `RULE_CURVE` verdicts compared against a clock frozen at
the start of a long run. Rows count only from states that run 2 ended as `DONE`. Lakes in any other state are listed as `NOT_DISCOVERED` and are not
scored. The freeze script (section 9) applies these rules to the rows; the census's own `eligibleForV3` flag is not used.

A candidate enters the verdict only when all hold:

1. **Independent of the value series.** The census tiers `INDEPENDENT_AGENCY` and `INDEPENDENT_SITE` with its distances and origin rules, compared with
   `live[0]`, the only series v3 tests. Its tier against every other bound series is reported beside the result.
2. **Origin known on both sides.** `USACE_UNLABELLED` stays `UNCERTAIN` unless an evidence entry (section 5) names USACE as the sensor's owner.
3. **Not derived.** A series with a derived version (`best`, `rev`, `comp`, `calc`, `ccp`) stays out on either side. Case D is an owner question
   (section 10), not a rule here.
4. **Pool, position and live:** census class `POOL`, inside or within 1.5 km of the outline, live by S4.
5. **Same named vertical datum, no offset.** The truth's datum comes from its USGS parameter (62614 = NGVD29, 62615 = NAVD88), or from the datum field of
   its site or location record in the census row. The value series' datum comes from `reviewed-lake-bindings-v1.json`. Different, unnamed or
   `SITE_DATUM` means report-only. So does a non-zero `datumOffsetFt` on the value series. No conversion or offset is estimated from values.
6. **Not a gauge that helped choose the lake.** Report-only when the candidate is the **same gauge** as any of these, meaning the same USGS site, the
   same CWMS base location, or within 300 m:
   - a bound fallback (check (b) compared it with the primary);
   - any bound series with a recorded offset;
   - a gauge named in `batch2Check.secondSource`.

   Where `corroboratedBy` names an agency (62 lakes), every candidate from that agency on that lake is report-only, because the record does not say
   which gauge was compared. "Recorded" means recorded in `bindings.proposed.v1.json` or `bindings.batch2.v1.json` at the freeze commit. If nothing is
   recorded there, the rule does not apply.
7. **This lake's gauge, used once.** The census's S7 test, which the census itself applies only to unbound lakes, is applied to every truth across all
   states: not bound by another reviewed lake, and no other directory lake has the station inside or nearer its outline. One station serves one lake.

Ceilings A to D include rules 1 to 3, and the agency part of rule 6. They do not include rules 4, 5 and 7, so the real counts will be lower.

**One truth per lake,** chosen without values: `INDEPENDENT_AGENCY` before `INDEPENDENT_SITE`; then sub-daily before daily; then inside the outline
before outside; then the earlier begin date; then provider, station and series in ascending text order. There is no second choice: a truth that stops
reporting leaves its lake `INSUFFICIENT`.

The 7 lakes of v2's verdict set get no special treatment. Their v2 truths are bound series, so the census does not list them and they cannot carry over.

## 5. Origin evidence

A committed JSON list, `{provider, series, origin, evidence}`, with origin `USACE`. It covers both value series and candidates. Each entry needs a
**public document or page from the owning agency** that names who operates the sensor behind that series (a district water-control page, a project data
sheet), with its URL, the date read and a quoted line. Not evidence: the series name, the office that serves it, closeness of values, or a person's or
model's inference. If the owner is anyone else (a power company, a water district, TVA), the series stays `UNCERTAIN`. Robots and terms rules are the
census's; `tva.com` is never read.

It is written after census run 2 and before any level is read, for **every** unlabelled CWMS series that passes the other rules, found or not: the file
also lists each series searched without success. It is independently reviewed and pinned by sha256 in the registration. It is not given to the census
and changes none of its output.

## 6. Window: nights that have not happened yet

21 consecutive nights, `M` = 00:00 lake-local, on calendar dates written in at registration. The registration is **void** if it merges later than 72 h
before the earliest lake's first `M`, so no scored value exists when the list is frozen. Values are fetched once, from 24 h after the latest lake's
last `M` and no later than 6 days after it.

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
2. Register and run census run 2 under its own new rules id: the per-state budget (Sector_Engine #312 suggests 3,000) and the ledger binding that
   `lake_gauge_census_by_state.py` does not have yet. v3 asks for no other change to it.
3. Write the freeze script. It looks up the bound gauges' coordinates (metadata only; the census output does not record them) and applies section 4.
4. Write and review the origin-evidence file (section 5).
5. Freeze the list. Write the v3 runner and tests, fill in the window, pin every sha256, get an independent review, and merge. Only then is v3
   registered.

## 10. Decisions for Michael

1. **Judge independence against the series being tested, not every series bound to the lake (4.1)?** Recommended: yes. v3 tests only that series, the
   gauges that helped choose the lake are barred by 4.6, and the other comparisons are still reported.
2. **May evidence also resolve `-rev` series (case D)?** `-rev` looks like a district's checked copy of its own raw feed. Allowing it could add up to 46
   lakes, but the claim needs a USACE source, which this draft does not have. Recommended: not until such a source is found.
3. **RISE:** leave RISE-primary lakes out while robots.txt disallows the host? Recommended: yes.
4. **Still open from v2:** may a v3 `PASS` set `/validation/lake-brain` to `PARTIAL`? This draft assumes no.

## 11. Limitations

- Section 1's numbers are ceilings. How many lakes really have a second gauge is unknown until run 2; run 1's 0 in its first 152 lakes is a warning.
- Without evidence for enough CWMS series the verdict is `INCONCLUSIVE`, however many gauges run 2 finds.
- Rule 4.6 can only act on what the binding reviews recorded.
- Two gauges on one lake can truly differ: wind set-up, or slope in a long, river-shaped reservoir. Those nights count as errors; the 0.50 ft limit is
  not widened.
- One three-week window covers one season. Ice, spring floods and summer drawdown are not tested. Neighbouring nights, and lakes on one river, are
  correlated.
- The spike filter (`LakeLevelValidity`) is not reproduced, as in v2.
