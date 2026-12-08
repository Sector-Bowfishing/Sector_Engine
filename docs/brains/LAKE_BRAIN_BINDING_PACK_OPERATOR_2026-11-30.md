# Lake Brain: operator and state sources, binding pack 2026-11-30 (for owner review)

**Status: PROPOSED, for Michael's review.** Nothing here is in a knowledge release. No generator, test or runtime reads the pack. No Lake release was cut. The one new reader is inert.

**Asked for by:** the Lake Brain checklist, item el5. That item asks for readers of operator and state lake-level sources, with the same checks as the gauge readers. Lakes that pass go in as proposed data only.

**Evidence.** The research folder `lake-brain/research/operator-readers-2026-11-30/` has the README, `terms/terms_check.csv` (one row per source) and `raw/`. All of it was read by public GET on 2026-11-29/30 (about 02:30–02:50Z). tva.com was not read.

**Records:** `jobs/lake-brain/data/proposed/binding-pack-operator-2026-11-30.json`. They use the `live` / `history` shape of `LakeSourceBindingsGenerated`. They are review records, not generator input: `eccc` is not yet a provider case, and a few fields are `TO_CONFIRM`.

## Sources

A source is USABLE only when three things hold: its terms allow republication, robots.txt allows the path, and the endpoint answers without login. When the terms say nothing about reuse, the source is HOLD.

| Source | Verdict | Why |
|---|---|---|
| ECCC / Water Survey of Canada, MSC Datamart CSV | **USABLE** | End-use Licence allows copy, publish and distribute, commercial use included, with attribution. `dd.weather.gc.ca` has no robots.txt. No login. Reader added. |
| SJRWMD (St. Johns River WMD) MDP store | HOLD | The disclaimer is silent on republication. Datum is unresolved (see below). |
| SFWMD DBHYDRO Insights | HOLD | The API needs a client id and secret. The disclaimer is silent. |
| SWFWMD, SRWMD, NWFWMD | HOLD | Terms are silent or were not read. No directory lake without a source is in these districts. |
| Alabama Power Shorelines | FORBIDDEN | Southern Company terms: "You may not reproduce, republish, transmit, distribute" without consent. |
| Georgia Power lakes | FORBIDDEN | Same Southern Company terms. |
| Duke Energy lakes | FORBIDDEN | Owner rule; terms research of 2026-11-22. |
| California DWR CDEC | HOLD | Owner rule: no binding without DWR's written permission. robots.txt is `Disallow: /`. |
| NH DES (rtiamanzi), Hawaii UHSLC/DLNR | HOLD | Disclaimers only, no republication grant (2026-11-22 research). |

## The one candidate lake (R8 FLAG)

| Lake | Source | Live series | Datum | R1–R8 | R9 | 30-day median vs full pool (ft) | History |
|---|---|---|---|---|---|---|---|
| Lake of the Woods\|MN | ECCC 05PD029, Lake of the Woods at Cyclone Island (ON) | `eccc` `ON:05PD029` level, 5-min, file refreshed hourly | Sea-level geodetic, presumed CGVD28 (TO_CONFIRM) | R1–R7 PASS, **R8 FLAG** (see notes) | PASS: USGS 05140520 Warroad `63160` NAVD88, 1060.05 ft vs 1058.97 ft, +1.08 ft | 1059.03 vs 1061.0 (−1.97; full pool confidence low) | INSUFFICIENT (Datamart keeps 30 days) |

Today `Lake of the Woods|MN` is `apiLevel: usgsOnly` and has no binding. The lake id matches `LakeDirectory` exactly.

### What to know before approving
- **R6 time offset: confirmed.** Kenora keeps Central time, but the feed stamps -05:00. A raw byte capture on 2026-12-08 (Sector_Ops #51, sha256 `9cd263ce…f913`) shows all 594 rows at -05:00 and correct as instants: the newest row, 06:25Z, precedes the file's Last-Modified, 07:01Z. The reader parses each offset as written. One capture only; a second during a level change would confirm the offset never flips.
- **R1 has no outline.** The gauge is on Cyclone Island in the main lake, 14 km from the directory centre point. In the geometry contract Lake of the Woods is `held-large-water`, so the Engine has no outline to measure against.
- **R4 is a border case.** The gauge is on the Ontario side of the same lake. The precedent is Rainy Lake|MN, bound to NWPS FFCQ6 at Fort Frances, ON, with R4 passed.
- **R3 depends on picking the right gauge.** Keewatin (05PE014) is held as a trap. The Lake of the Woods Control Board leaves it out of the lake mean because the bay near the outlet reads low when outflow rises. The four outlet and Norman Dam sites are also traps.
- **R8 is FLAG, not PASS (review 2026-11-30).** The feed does not name its datum. The level, 322.8 m, sits inside the treaty range of 321.87–323.39 m (1056–1061 ft) on sea-level datum, and LWCB says Canadian levels are on CGVD28. The 1.08 ft gap to USGS NAVD88 may be partly the datum difference and partly wind setup between stations about 50 km apart. Whether the binding needs a `datumOffsetFt` is `TO_CONFIRM`.
- **History is 30 days only.** The long record is HYDAT, a bulk download the reader does not read. Rainy Lake|MN runs with history NONE today.
- **An alternative.** USGS 05140520 itself publishes `63160` (lake elevation above NAVD88). The Engine's USGS lake-parameter list (`usgsElevationParams`) does not include `63160`, so it was used only for R9. Binding USGS instead would be a separate change to that list.
- **Attribution.** If an ECCC reading is shown, the licence requires "Data Source: Environment and Climate Change Canada".

## Held, with reasons
- **SJRWMD lakes**: Apopka, Crescent Lake, Griffin, Harris, Jesup, Lake George, Lochloosa, Orange Lake. The terms are silent on republication. The data store works without login, and the research decoder reads it (Lake Harris, last 62.10 ft at 2026-11-29 23:00Z, provisional). The datum is in conflict: the portal FAQ now calls `Cmd.e` "Edited Continuous NAVD88", while the 2026-10 research recorded `Cmd_E` as NGVD29. Apopka, Griffin and Harris were already held for terms in `jobs/lake-brain/review/held_lakes.py`. No SJRWMD reader was built.
- **East Lake Tohopekaliga|FL**: SFWMD DBHYDRO needs credentials. Its SFWMD stage is mirrored in USACE CWMS SAJ (`E Tohopekaliga.Elev.Inst.1Hour.0.SFWMD-Raw`). That is an existing reader and a separate review.
- **Holt Lake|AL, Weiss|AL, Sinclair|GA, Burton|GA**: Southern Company terms forbid republication. Weiss, Sinclair and Burton are also coordinate-flag held.
- **Duke lakes (9), CDEC reservoirs (7), NH DES lakes (7)**: held as above.
- **Lake of the Woods via Keewatin (05PE014)**: R3 trap.

## Code in this PR (inert)
- `brains/lake/runtime/LakeBrain/LakeLevelFeedsECCC.swift`: `LakeECCCHydrometricClient` with an injected transport and a request gate. Its `recent` and `daily` methods match the `LakeLevelFeeds` shapes. There is no `Provider` case and no dispatch line, because the enum sits in packaged knowledge files and changing it would mean a Lake release.
- `brains/lake/tests/swift/LakeBrainECCCTests.swift`: 12 tests, no network, including one that checks no lake uses ECCC. Fixtures are in `brains/lake/tests/fixtures/eccc/`.
- `docs/brains/LAKE_BRAIN_PROVIDERS.md` section 9.

## If you approve
1. Decide R8. Either accept the presumed CGVD28 with `datumOffsetFt` 0, or have the Mac mini compare a week of 05PD029 against USGS 05140520 `63160` and set the offset.
2. Add the provider in one change: `LevelSeriesRef.Provider.eccc`, `LakeHistorySource.ecccDaily`, the generated-record mapping, the two dispatch lines, and the health-plane registration (`brain.json`, `providers/PROVIDERS.json`, job manifest, `BrainOwnership`). Put `eccc` on the bindings-table allow-list. Build the record with the batch builder.
3. Cut a knowledge release (`lake-knowledge-2026-11-xx.1`) for your final OK. It is customer-facing, because the customer Lake-level list grows by 1. Then do a LakeBrainJob rebuild and a Pulse `lakeJobBinary` repoint.
4. For the SJRWMD lakes, two things are needed first: a written yes from SJRWMD (`hydrodata@sjrwmd.com`), or your ruling that Florida public-records law is enough; and the datum settled. The reader would then be a port of the research decoder (blosc and LZ4 in pure Swift).
