# Lake agency and operator feed census (LAF-2026-12-16.1 and .2)

Status: **evidence only.** No binding, accepted list, `LakeSourceBindingsGenerated.swift`, knowledge release, score, rubric, validation
status or live setting changes here. Labels: `INTERNAL_EXPERIMENTAL`, `NOT_FOR_CUSTOMERS`, `METADATA_ONLY`.

Approval: Owner approval (Michael, 2026-12-16), Sector_Ops #51 comment 7787510262: all lakes, no cap; public, no-permission, read-only
sources; Mac mini compute; output is evidence and draft PRs.

## Why

The USGS / USACE census (LGC-2026-12-01.1, run 1 on 2026-12-10) and the parallel USGS sessions cover USGS and CWMS. They left out, by rule,
every other family: NWS NWPS / HADS, Reclamation RISE (robots), TVA (robots), NOAA CO-OPS, and all state, utility, authority, district,
city and tribal feeds. This census covers those, for **every directory lake (648)**, and answers two questions per lake:

1. **What other public lake-level feed exists for it** (a binding candidate for unbound lakes)?
2. **Is it independent of the lake operator's own feed** (a truth candidate for the operator-truth protocol v3)?

No value was read for validation. The table is metadata: station ids, names, positions, codes, time stamps, owners and access verdicts.

## Files

| File | What |
|---|---|
| [`LAF-2026-12-16.1.rules.json`](LAF-2026-12-16.1.rules.json) + `.sha256` (`249d1ce0…`) | Pre-registered rules, committed alone in `bc24d76` (22:31Z) before the tool and before any catalog request |
| [`LAF-2026-12-16.2.rules.json`](LAF-2026-12-16.2.rules.json) + `.sha256` (`192c155c…`) | Second registration, committed alone in `0d47b134` (23:20:57Z) before its run: differs from .1 only in the HADS owner rule (see Results) |
| [`LAF-2026-12-16.2.table.csv`](LAF-2026-12-16.2.table.csv) + `.sha256` (`a29f7dd5…`) | **The table**: one row per (lake, candidate or source row); every directory lake appears. Use this one |
| [`LAF-2026-12-16.2.summary.json`](LAF-2026-12-16.2.summary.json) | Counts, input sha256s, robots state per host, request count, registration commit |
| [`LAF-2026-12-16.1.table.csv`](LAF-2026-12-16.1.table.csv) + `.sha256` (`96be184b…`), [`.summary.json`](LAF-2026-12-16.1.summary.json) | Run 1 of .1, kept as run: its HADS step failed by its own rule, so every NWS origin is UNKNOWN |
| [`SOURCES.md`](SOURCES.md) | The desk survey: 170 sources with their access verdict, robots, terms and origin |
| `tools/research/lake_agency_feeds.py` | The census (GET only, metadata only) |
| `tools/research/tests/test_lake_agency_feeds.py` | 82 offline tests on synthetic data |

Research copy (write-once): Lake research folder `agency-feeds/LAF-2026-12-16.1/` (`desk/` inputs, `run-1/` outputs and request log,
`hads-probe/` the diagnostic HADS read) and `agency-feeds/LAF-2026-12-16.2/run-1/` (same desk inputs, by sha256).

## Method

**Targets.** All lakes of `brains/moon/runtime/knowledge/lakes-directory.json`, with the operator named in `LakeDirectory.swift` and the
bound series from the generated bindings (via `lake_gauge_census.load_targets`, unchanged). The operator name gives an operator family
(TVA, USBR, USACE, IBWC, GREAT_LAKES_BOARD, NONE, or OTHER for every utility, authority, district, city, state agency and tribe).

**Families and what was read.**

| Family | Source | Read how | Access |
|---|---|---|---|
| NWS | NWPS national gauge list | one GET; values dropped at parse, the body never written | robots.txt 404 (allow) |
| NWS | HADS DCP definitions (`all_dcp_defs.txt`) | one GET; only the DCP owner per NWS id | robots.txt 404 (allow) |
| NOAA CO-OPS | MDAPI water-level station list (Great Lakes) | one GET if robots.txt allows | see the summary |
| Registry | Sector Lake Registry outlines | as the LGC census | Sector's own bucket |
| TVA | TVA REST API | **never contacted**: robots.txt `Disallow: /` | operator feed row only |
| USBR | RISE API | **never contacted**: robots.txt `Disallow: /rise/api` | operator feed row only |
| State, utility, authority, district, city, tribe, other federal | 170 sources | desk survey (robots.txt, terms, endpoint) by four survey agents and this session; no request by the census | verdict per source |

**Identity (NWPS and CO-OPS).** A gauge counts for a lake when it is inside the Lake Registry outline (`IN_LAKE`) or within 1,500 m of it
(`ON_SHORE`); a lake with no outline uses 5 km around the directory point (`NEAR_POINT`, hand review only). The observed SHEF code gives the
class: `HP`, `HL`, `HK`, `HF`, `HS` = `LAKE_LEVEL`; `HG`, `HA`, `HN`, `HX`, `HY` = `STAGE`; `HT` = `TAILWATER`; `HR` = `RULE_CURVE`; a
name saying tailwater or below dam is `TAILWATER` whatever its code. `nameMatch` says whether a distinctive word of the lake name is in
the gauge name (reported, never a gate). `activity` comes from the catalog time stamp only (7 days).

**Independence from the operator feed.** The census takes the **HADS DCP owner** of a gauge's
NWS id as its origin. That is an inference: the series NWPS shows is not always the one the DCP sends (see "Limits").

| Class | Meaning |
|---|---|
| `OPERATOR_FEED` | the operator's own feed (TVA at a TVA lake, RISE at a USBR lake, a utility's own gauge) |
| `NOT_INDEPENDENT` | the origin is the operator's family, or the family of the lake's bound primary series |
| `COPY_OF_USGS` | the USGS gauge itself, redistributed: the USGS census's row, never counted twice |
| `INDEPENDENT_AGENCY` | a known origin that differs from the operator and from every bound series |
| `NO_OPERATOR_FEED` | natural lake with no operator and no binding: a binding candidate |
| `UNCERTAIN` | origin unknown, or a non-federal origin at a lake run by a non-federal operator |

Independence is a label for the later binding review and operator-truth protocol. It never sets a validation status.

## Results

### Access decision

Owner decision (Michael, session chat 2026-12-16): **follow robots.txt.** This census already does: Reclamation RISE
(`Disallow: /rise/api`), TVA (`robots.txt` HTTP 403, read as disallow-all) and NOAA CO-OPS (`robots.txt` HTTP 403) are not read.
Scope: research only; the live readers stay unchanged (decided 2026-12-18, Sector_Ops #51 comment 7829886722).
Permission requests go to the three agencies. Nothing in this PR changes a live reader.

### Two registrations

**LAF-2026-12-16.1, run 1** (2026-12-16 23:15:25Z–23:18:26Z, 599 requests, table `96be184b…`). The HADS owner step failed by its own
rule: HADS owner values are 6-character agency codes (`USGS01`, `CESWT1`, `TENNVA`, `BURPNW`, `SOCDWR`, …), and only the USGS codes
matched the .1 word vocabulary (48% of lines, below the 80% threshold). HADS was CATALOG_UNUSABLE and all 706 NWS rows got origin
UNKNOWN. Kept and committed unchanged.

**LAF-2026-12-16.2, run 1** (23:50:42Z–23:53:51Z, 599 requests, table `a29f7dd510a7d8cc0c74b592453cfcb0c88ce4837156144431d8a9259fabc109`).
Registered after run 1 and after one diagnostic read of the HADS definitions (metadata only, sha256 `79e66a9a…`); the rules file says so.
Owner field = the field whose values are 6-character codes on ≥ 95% of lines with 20–2000 distinct values; codes map by pattern
(`USGS*` USGS, `CE???#` USACE, `TENNVA` TVA, `BUR*` USBR, `USIBWC` IBWC, `NWS*` NWS, …), any other code kept verbatim as
`OTHER:<code>`. HADS parsed (18,478 lines, NWSLI field 1, owner field 2, no ambiguous id). Against .1 the table differs only in the NWS
rows' `origin`, `originEvidence`, `independence` and catalog time stamps (35 minutes later); every desk, TVA, RISE, CO-OPS and NONE row
is byte-identical.

### What the .2 table says (648 lakes, 1,560 rows)

| | Count |
|---|---|
| NWS gauges in or on a lake (1.5 km of the outline; 5 km of the point when no outline) | 706 rows: 353 lake level, 262 stage, 65 tailwater, 26 other |
| Lakes with an **active NWS lake-level gauge** in the geometric buffer (an upper bound, see "Limits") | **301** |
| … of those active lake-level rows: origin = the operator or the bound series (`NOT_INDEPENDENT`) | 247 |
| … the USGS gauge itself, republished (`COPY_OF_USGS`, the USGS census's row); 42 more have a USGS origin but are `NOT_INDEPENDENT` because USGS is already the bound primary | 32 |
| … origin unknown (no HADS definition) or non-federal at a non-federal lake (`UNCERTAIN`) | 37 |
| … natural lake, no operator and no binding (`NO_OPERATOR_FEED`) | 5 |
| … **independent agency** (`INDEPENDENT_AGENCY`) | **13 rows, 11 lakes** |
| NWS origins | USGS 227, USACE 225, TVA 41, USBR 45, NWS 6, IBWC 3, other agencies 19, no HADS definition 140 |
| Desk sources (170) | 43 lake rows USABLE (42 lakes: 34 lake level, 9 storage, one lake has both), 172 HOLD, 104 FORBIDDEN, 241 NO_FEED |
| TVA | 27 lakes: operator-feed rows, never contacted (robots `Disallow: /` when the LGC census checked; HTTP 403 on 2026-12-17, read as disallow-all) |
| Reclamation RISE | 73 lakes: operator-feed rows, never contacted (robots `Disallow: /rise/api`) |
| NOAA CO-OPS | 15 Great Lakes rows PROVIDER_DISABLED (robots.txt answered HTTP 403) |
| Lakes labelled `NONE_FOUND` (no lake-level row; 120 of them do have other rows, see "Limits") | 179 |

**The 13 active independent-agency lake-level rows, read by hand** (identity is the registered geometry rule; `nameMatch` is reported,
never a gate). The hand reading below is a note for the binding review, not a rule result:

| Lake | Operator | NWS id | Origin (HADS owner) | Hand reading |
|---|---|---|---|---|
| Dworshak Reservoir ID | USACE Walla Walla | DWRI1 | NWS | **hand review**: series code `HFIRX`, may not be the DCP's own (see "Limits") |
| Henrys Lake ID | irrigation district | HLKI1 | USBR | plausible: in lake |
| John Martin Reservoir CO | USACE Albuquerque | JMCC2 | Colorado DWR (`SOCDWR`) | plausible: same reservoir |
| Lake Darling ND | USFWS | DARN8 | USACE | plausible: in lake |
| Lake Wateree SC | Duke Energy | WATS1 | NWS | **hand review**: series code `HPIRZ`, may not be the DCP's own (see "Limits") |
| Savage River Reservoir MD | Upper Potomac River Comm. | SRDM2 | USACE | plausible: at the dam |
| Lake Taneycomo MO | Empire/Liberty | PSZM7, SOGM7 | USACE | plausible: Ozark Beach Dam and Point Lookout are on Taneycomo |
| Lake Taneycomo MO | Empire/Liberty | FORM7 | USACE | **adjacent reservoir** (Table Rock Lake) |
| Lake of the Arbuckles OK | Arbuckle MCD | ARBO2 | USACE | hand review: no outline (5 km of the point) |
| Lake Gaston VA | Dominion | KERV2 | USACE | **adjacent reservoir** (Kerr Dam, Buggs Island Lake) |
| Lake of the Ozarks MO | Ameren | TKZM7 | USACE | **adjacent reservoir** (Truman Dam) |
| Lucky Peak Lake ID | USACE Walla Walla | ARKI1 | USBR | **adjacent reservoir** (Arrowrock) |

So at most 5 lakes have a credible independent agency lake-level gauge (Henrys, John Martin, Darling, Savage River, Taneycomo), 3 need
hand review (Dworshak, Wateree, Arbuckles), and 4 rows are the neighbouring reservoir's
pool caught by the 1.5 km shore buffer. Nothing here changes a binding or a validation status; an operator-truth use of any of them
needs its own pre-registration that cites this table's sha256.

### Limits (added after the independent review of 2026-12-17; the table is unchanged)

- **Origin is inferred from the DCP owner.** 33 of the 334 active lake-level rows have a HADS owner but a SHEF code that does not end in
  `RG` (the GOES, i.e. DCP, source code). Their series may come from somewhere else, including the operator. Dworshak and Lake Wateree are
  two of them, so they are hand review, not credible independent gauges. The SHEF reading was not checked against the NWS manual.
- **`NONE_FOUND` does not mean "nothing exists".** It means no lake-level or stage row and no TVA or RISE operator row. Of the 179 lakes, 120 have another row (a source with no
  feed, on HOLD or disabled, or a tailwater or other gauge) and 59 have none. 14 are Great Lakes entries whose CO-OPS family was disabled; the rules
  call that incomplete, never "none found", so the label is wrong for them. 32 of the 179 already have a USGS or USACE binding. Changing
  the label needs a new registration.
- **301 is a geometric count, not a list of binding candidates.** At 5 lakes the only active lake-level gauge is named for a neighbouring
  dam: Gaston (Kerr), Lucky Peak (Arrowrock), Ogallala (Kingsley), Logan Martin (Neely Henry) and Wheeler (Guntersville). At 21 lakes,
  these included, no gauge name matches the lake name; many of those are legitimate.

**Desk sources that a census may read without asking** (USABLE): Texas Water Development Board (Water Data for Texas, an aggregator;
24 lakes), Colorado DWR CDSS telemetry (9 lakes, storage series), USBR Lower Colorado `accumweb` (8 lakes, the operator's own feed),
California DWR SWP reservoirs (monthly, operator feed), ECCC Datamart (1). Every other state, utility and authority feed is HOLD
(terms silent or permission asked), FORBIDDEN (robots or terms) or NO_FEED; see [`SOURCES.md`](SOURCES.md).

