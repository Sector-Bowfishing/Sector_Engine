# USGS lake-level sites for every app lake (2026-12-16 catalog, v2 rules, rebuilt 2026-12-17)

**Labels:** INTERNAL_EXPERIMENTAL, NOT_FOR_CUSTOMERS. Research evidence only: no binding, reviewed set, score, rubric, validation status, Remote Config or live setting is changed by this table.

**CSV:** `LAKE_USGS_SITES_2026-12-16.csv.gz` (gzip: no name, mtime 0, OS byte 255, so the same bytes on any platform) · **SHA-256 of the uncompressed CSV:** `47c1231441d315a558b2bd2cac15febe542da032ee74a5f5ee05feca1afff56c` · **SHA-256 of the .gz file:** `77c13cdea6fb334aa52cc714e4affb489e2d8d77759ab15ba06efcbe8c3d6a76`. Read it with `gzip -dc`. This Markdown has the summary, the binding control check and one line per lake. The full table is only in the CSV, because the repo's 1 MB file limit does not allow a Markdown copy of it.

**Request:** Sector_Ops #51, owner approval comment 7787510262 (Michael, 2026-12-16). Run on the Mac mini. **Metadata only:** the NWIS site service (site inventory and series catalog) was the only data endpoint queried. No water-level value was read or downloaded, and nothing was validated.

**v2 (2026-12-17):** rebuilt offline from the same 2026-12-16 catalogs (fetch-index sha256 `62910138…0221`) after the independent review of Sector_Engine #327. The rule changes are listed in the session record `docs/cortex/sessions/2026-12-17-lake-usgs-sites-rebuild.md`. The v1 table (CSV sha256 `8779689e…5e12`) is superseded, so do not use it to choose gauges.

**Tool:** `tools/research/usgs_lake_sites.py` (tests: `tools/research/tests/test_usgs_lake_sites.py`). The raw responses, request log and notes are in the Lake research folder `research/usgs-lake-sites-2026-12-16/`, outside this repo.

## How to read the table

- **One row per series:** a lake, a USGS site and one level parameter (`series_id` = `USGS-<site>:<parameter code>`). Site-level fields repeat on each of the site's rows. A lake with no on-lake site has one `NONE_FOUND` row that says what was searched.
- **Parameters searched:** 62614, 62615, 62616 and 62617 (lake/reservoir elevation, NGVD29 or NAVD88); 00062 (reservoir elevation above gage datum); 63158 and 63160 (water-level elevation, NGVD29 or NAVD88); 00065 and 30207 (gage height, local datum). `value_kind` is ELEVATION or STAGE. `cadence` is SUB_DAILY (a uv/iv series exists), DAILY (dv only) or OTHER (only field visits, water-quality samples or peaks). **`record_grade`** is GAUGE (SUB_DAILY or DAILY) or FIELD_OR_SAMPLE_ONLY: a gage height logged at a visit or sample, not a continuous lake-level record.
- **`series_status`** (new in v2): ACTIVE if the series' catalog end date is 2026-06-01 or later, otherwise ENDED (a discontinued record). The summary gives lake counts both with and without ended records.
- **What a station measures** is read from its name's subject (the part before "at", "near", "above"/"ab", "below"/"blw" or "in"): the last water word there decides (`RED LAKE RIVER` is a river, `LAKE CREEK` a creek, `ISLAND CREEK RESERVOIR` a reservoir). "Dam" marks a place, not a water body (`CHATTAHOOCHEE RIVER BUFORD DAM` is a river gauge).
- **`relation`:**
  - `ON_LAKE`: inside the Lake Registry outline, or within 300 m of it (on the dam, intake or bank), with no tailwater cue. A lake named in the subject with "outlet" only in the locator (`MULLETT LAKE AT OUTLET`) is on the lake. Only surface-water NWIS site types are considered; wells, springs, facilities (taps, outfalls), atmospheric and land sites are excluded.
  - `ON_LAKE_REVIEW`: probably the lake but needs a look. Cases: the tailwater of an upstream dam that sits inside this lake's outline (it reads the lake's upper, riverine end); a stream-type site inside the outline (any stream site whose subject is not a lake or reservoir); a river or canal gauge at the edge of the outline (impounded river or an inflow/outlet channel); a lake-type site named as an inlet or inflow (unless its brackets name this lake: NWIS writes the water body measured in brackets, so `KEUKA INLET (KEUKA LAKE)` is ON_LAKE); a station that names another lake (no distinctive name word in common with this lake, or a reservoir named for a creek this lake's name lacks, or a re-regulation lake below the main dam); a site named for this lake but published off the outline, 300 m to 1.5 km out, or up to 5 km for a lake-type site whose subject names it (NWIS coordinates are often rounded: Houghton Lake MI is 3.8 km off; a stream-type site whose subject has a river or creek word not in the lake's name never qualifies this way); a point-only lake (no outline); or a site that is also on a neighbouring lake that its name and position match better (chained reservoirs, where the dam gauge sits on both outlines).
  - `NOT_ON_LAKE`: tailwater, stilling-basin, downstream, inlet/inflow or tributary gauges (creek, brook, branch, draw, wash, arroyo) at the shoreline, or other gauges within 2 km of the outline. Context only, not a lake level; `operator_independence` is `not assessed (not on lake)`.
  - `NONE_FOUND`: no on-lake site. **For a point-only lake** (no Registry outline: the Great Lakes entries, Great Salt Lake and others), only 3 km around one directory point was searched, and `searched` says so; a gauge elsewhere on the lake would be missed.
- **`identity_check`:** the evidence for the match: position against the outline, name words shared with the lake, NWIS site type, parameter, and pool, dam or tailwater cues in the station name.
- **`datum`:** the vertical datum. For 62614–62617, 63158 and 63160 it comes from the parameter definition. For 00062, 00065 and 30207 it is the local gage datum, with the gage-datum elevation (`alt_va`) and its datum from the NWIS site inventory when published.
- **`operator_independence`** (owner's definition: "not independent" if USGS only republishes the operator's reading, or the site runs from the operator's sensor). It is decided **per site**: a site has the same answer on every lake row.
  - `not independent`: the NWIS record is under an operating agency's code (USCE, TVA, USBR, IBWC), so it is that agency's own data republished in NWIS.
  - `independent`: **not used in v2.** NWIS metadata cannot show it. v1 set it from a CWMS version label, which the review found applied to the wrong sites.
  - `unclear`: everything else, chiefly USGS-agency records. NWIS metadata has no data-source or cooperator field. The station remarks that say "records furnished by …" were not read: waterdata.usgs.gov refused this client (HTTP 403), the Water Data API items path is disallowed by its robots.txt, and the annual reports contain values. When the lake's bound CWMS series is labelled a USGS copy and this site is a USGS lake or elevation gauge with a continuous record, `independence_reason` starts **"INFERENCE, not evidence"**: it may be the original that the operator copies. The label does not say which site, and a copy is not independent of its original.
- **`app_binding_relation`:**
  - `SAME_SITE_AS_BINDING:<role>`: the app already reads this USGS site for the lake.
  - `BINDING_IS_LABELLED_USGS_COPY`: the lake's bound CWMS series is labelled as a USGS copy.
  - `DIFFERENT_SOURCE` or `NO_BINDING`: as named.
- **`robots_status`:** the waterservices.usgs.gov robots.txt result at fetch time (HTTP 404 means no rules, allow all, under RFC 9309).

## Summary

```json
{
 "schema": "sector-lake-usgs-sites-v2",
 "labels": [
  "INTERNAL_EXPERIMENTAL",
  "NOT_FOR_CUSTOMERS"
 ],
 "generatedAt": "2026-12-17T05:27:01+00:00",
 "csvSha256": "47c1231441d315a558b2bd2cac15febe542da032ee74a5f5ee05feca1afff56c",
 "csvGzSha256": "77c13cdea6fb334aa52cc714e4affb489e2d8d77759ab15ba06efcbe8c3d6a76",
 "csvRows": 2660,
 "lakes": 648,
 "lakesWithOnLakeSite": 308,
 "lakesWithOnLakeSiteStrict": 253,
 "lakesWithOnLakeElevationSeries": 216,
 "lakesNoneFound": 340,
 "lakesNoneFoundPointOnlySearch": 46,
 "lakesWithOnLakeGauge": 282,
 "lakesWithOnLakeGaugeStrict": 235,
 "lakesWithOnLakeElevationGaugeStrict": 184,
 "lakesWithOnLakeSubDailyGaugeStrict": 205,
 "lakesWithOnLakeGaugeStrictByIndependence": {
  "independent": 0,
  "not independent": 0,
  "unclear": 235
 },
 "lakesWithOnlyFieldOrSampleRecords": 26,
 "lakesWithOnLakeGaugeActive": 243,
 "lakesWithOnLakeGaugeStrictActive": 200,
 "activeMeans": "a level series whose catalog end date is 2026-06-01 or later",
 "sitesSkippedNotSurfaceWater": {
  "SP": 229,
  "FA-WWTP": 2,
  "GW": 185,
  "FA-DV": 18,
  "FA-STS": 55,
  "SB-GWD": 12,
  "GW-TH": 6,
  "FA-WWD": 1,
  "SB-TSM": 27,
  "FA-OF": 37,
  "LA-SNK": 4,
  "LA-SR": 2,
  "LA": 8,
  "FA-CS": 1,
  "GW-HZ": 55,
  "FA-WDS": 5,
  "FA-FON": 39,
  "FA-PV": 5,
  "AT": 12,
  "FA-QC": 2,
  "SB-UZ": 2,
  "SB-CV": 2,
  "FA-WU": 1,
  "FA-WTP": 1,
  "AS": 8
 },
 "seriesRowsByRelation": {
  "NONE_FOUND": 340,
  "ON_LAKE_REVIEW": 373,
  "NOT_ON_LAKE": 1208,
  "ON_LAKE": 739
 },
 "lakeSitePairsByRelation": {
  "ON_LAKE_REVIEW": 229,
  "NOT_ON_LAKE": 663,
  "ON_LAKE": 515
 },
 "onLakeLakeSitePairsByIndependence": {
  "unclear": 744
 },
 "lakesWithAnIndependentOnLakeSite": 0,
 "robots": "waterservices.usgs.gov robots.txt HTTP_404_ALLOW_ALL at 2026-12-16T23:15:09+00:00: /nwis/site/ allowed",
 "onLakeSitesWithCopyLabelInference": 13,
 "boundUsgsSitesNotOnLake": 2,
 "sitesInCatalog": 24863,
 "statesQueried": 51,
 "statesEmpty": [],
 "geometry": {
  "verified": 592,
  "missing": [],
  "mismatch": [],
  "pointOnly": 56
 },
 "geometryHashesFrom": "census.json",
 "fetchIndexSha256": "62910138a93d01d05026d25a9445239060b0815dfa91a4840c49bdc6cb520221",
 "valuesRead": "none (NWIS site service inventory and series catalog only)"
}
```


## Control check: USGS sites the app binds that are not ON_LAKE for that lake: 2

| lake_id | usgs_site_no | roles | relation | why |
|---|---|---|---|---|
| Houghton Lake\|MI | 442400084472801 | history/primary | ON_LAKE_REVIEW | 3807 m outside the lake outline; station name contains lake-name word(s) ['houghton']; NWIS site type LK (lake/reservoir); reservoir/water-surface elevation series; pool/dam cue ['lake']; outside the 300 m shoreline band but the station name and type identify this lake: check the published coordinates (coordinate accuracy code M) |
| Columbus Lake\|MS | 02441390 | primary | ON_LAKE_REVIEW | 68 m outside the lake outline; river/canal gauge at the edge of the outline: it may read the impounded river (the lake) or an inflow or outlet channel (not the lake); check |

## Per lake: ON_LAKE gauges (site:parameter kind cadence status), 648 lakes

| lake_id | geometry | on_lake_gauges | field_or_sample_only_sites | review_sites |
|---|---|---|---|---|
| Aleknagik\|AK | OUTLINE | NONE_FOUND | 0 | 0 |
| Becharof\|AK | OUTLINE | NONE_FOUND | 0 | 0 |
| Big Lake\|AK | OUTLINE | NONE_FOUND | 0 | 0 |
| Harding\|AK | OUTLINE | NONE_FOUND | 0 | 0 |
| Iliamna\|AK | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Kenai\|AK | OUTLINE | - | 0 | 1 |
| Kvichak / Ugashik\|AK | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Clark\|AK | OUTLINE | NONE_FOUND | 0 | 0 |
| Naknek\|AK | OUTLINE | NONE_FOUND | 0 | 0 |
| Skilak\|AK | OUTLINE | NONE_FOUND | 0 | 0 |
| Teshekpuk\|AK | OUTLINE | NONE_FOUND | 0 | 0 |
| Tustumena\|AK | OUTLINE | NONE_FOUND | 0 | 0 |
| Bankhead\|AL | OUTLINE | - | 0 | 1 |
| Dannelly Reservoir (Millers Ferry)\|AL | POINT_ONLY | - | 0 | 1 |
| Eufaula / W.F. George\|AL | OUTLINE | 0234296910:00065 STAG SUB_DAILY ACTIVE; 0234296910:62614 ELEV SUB_DAILY ACTIVE; 02343240:00062 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Guntersville\|AL | OUTLINE | NONE_FOUND | 0 | 0 |
| Holt Lake\|AL | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Jordan\|AL | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Martin\|AL | OUTLINE | NONE_FOUND | 0 | 0 |
| Lay\|AL | OUTLINE | - | 0 | 2 |
| Logan Martin\|AL | OUTLINE | NONE_FOUND | 0 | 0 |
| Neely Henry\|AL | OUTLINE | - | 0 | 3 |
| Smith (Lewis Smith)\|AL | OUTLINE | NONE_FOUND | 0 | 0 |
| Weiss\|AL | OUTLINE | - | 0 | 2 |
| Wheeler\|AL | OUTLINE | - | 0 | 2 |
| Wilson\|AL | OUTLINE | NONE_FOUND | 0 | 0 |
| Beaver\|AR | OUTLINE | - | 2 | 0 |
| Bull Shoals Lake\|AR | OUTLINE | - | 0 | 1 |
| Catherine\|AR | OUTLINE | 07359000:00065 STAG SUB_DAILY ACTIVE | 0 | 2 |
| Chicot\|AR | OUTLINE | NONE_FOUND | 0 | 0 |
| Dardanelle\|AR | OUTLINE | NONE_FOUND | 0 | 0 |
| DeGray\|AR | OUTLINE | NONE_FOUND | 0 | 0 |
| Greers Ferry\|AR | OUTLINE | NONE_FOUND | 0 | 0 |
| Hamilton\|AR | OUTLINE | 07358500:00065 STAG SUB_DAILY ACTIVE | 0 | 1 |
| Millwood\|AR | OUTLINE | NONE_FOUND | 0 | 0 |
| Nimrod\|AR | OUTLINE | NONE_FOUND | 0 | 0 |
| Norfork\|AR | OUTLINE | NONE_FOUND | 0 | 0 |
| Ouachita (L. Ouachita)\|AR | OUTLINE | NONE_FOUND | 0 | 0 |
| Alamo\|AZ | OUTLINE | NONE_FOUND | 0 | 0 |
| Apache\|AZ | OUTLINE | NONE_FOUND | 0 | 0 |
| Bartlett\|AZ | OUTLINE | 09509502:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Canyon\|AZ | OUTLINE | NONE_FOUND | 0 | 0 |
| Havasu\|AZ | OUTLINE | 09427500:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Lake Mary\|AZ | OUTLINE | NONE_FOUND | 0 | 0 |
| Pleasant\|AZ | OUTLINE | - | 0 | 1 |
| Roosevelt\|AZ | OUTLINE | NONE_FOUND | 0 | 0 |
| Saguaro\|AZ | OUTLINE | NONE_FOUND | 0 | 0 |
| San Carlos\|AZ | OUTLINE | 09469000:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Almanor\|CA | OUTLINE | NONE_FOUND | 0 | 0 |
| Berryessa\|CA | OUTLINE | NONE_FOUND | 0 | 0 |
| Clear Lake\|CA | OUTLINE | 11450000:00065 STAG SUB_DAILY ACTIVE; 11450000:62615 ELEV SUB_DAILY ACTIVE | 4 | 0 |
| Don Pedro\|CA | OUTLINE | 11287500:62614 ELEV SUB_DAILY ACTIVE; 11287500:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Eagle Lake\|CA | OUTLINE | NONE_FOUND | 0 | 0 |
| Folsom\|CA | OUTLINE | NONE_FOUND | 0 | 0 |
| Isabella\|CA | OUTLINE | NONE_FOUND | 0 | 0 |
| Mono\|CA | OUTLINE | NONE_FOUND | 0 | 0 |
| Oroville\|CA | OUTLINE | NONE_FOUND | 0 | 0 |
| Salton Sea\|CA | OUTLINE | 10254005:62614 ELEV SUB_DAILY ACTIVE; 10254005:62615 ELEV SUB_DAILY ACTIVE | 0 | 2 |
| Shasta\|CA | OUTLINE | NONE_FOUND | 0 | 0 |
| Trinity\|CA | OUTLINE | NONE_FOUND | 0 | 0 |
| Blue Mesa Reservoir\|CO | OUTLINE | NONE_FOUND | 0 | 0 |
| Chatfield Reservoir\|CO | OUTLINE | NONE_FOUND | 0 | 0 |
| Cherry Creek Reservoir\|CO | OUTLINE | - | 1 | 0 |
| Dillon Reservoir\|CO | OUTLINE | NONE_FOUND | 0 | 0 |
| Eleven Mile Reservoir\|CO | OUTLINE | NONE_FOUND | 0 | 0 |
| Grand Lake\|CO | OUTLINE | NONE_FOUND | 0 | 0 |
| Horsetooth Reservoir\|CO | OUTLINE | NONE_FOUND | 0 | 0 |
| John Martin Reservoir\|CO | OUTLINE | 07130000:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Granby\|CO | OUTLINE | - | 1 | 0 |
| Pueblo Reservoir\|CO | OUTLINE | 07099350:62614 ELEV SUB_DAILY ACTIVE | 5 | 1 |
| Ruedi Reservoir\|CO | OUTLINE | NONE_FOUND | 0 | 0 |
| Shadow Mountain Reservoir\|CO | OUTLINE | - | 0 | 2 |
| Bantam Lake\|CT | OUTLINE | NONE_FOUND | 0 | 0 |
| Barkhamsted Reservoir\|CT | OUTLINE | NONE_FOUND | 0 | 0 |
| Candlewood Lake\|CT | OUTLINE | NONE_FOUND | 0 | 0 |
| Coventry Lake (Wangumbaug)\|CT | OUTLINE | NONE_FOUND | 0 | 0 |
| Gardner Lake\|CT | OUTLINE | NONE_FOUND | 0 | 0 |
| Highland Lake\|CT | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Lillinonah\|CT | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Waramaug\|CT | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Zoar\|CT | OUTLINE | NONE_FOUND | 0 | 0 |
| Mansfield Hollow Lake\|CT | OUTLINE | NONE_FOUND | 0 | 0 |
| Pachaug Pond\|CT | OUTLINE | NONE_FOUND | 0 | 0 |
| Squantz Pond\|CT | OUTLINE | NONE_FOUND | 0 | 0 |
| Andrews Lake\|DE | OUTLINE | NONE_FOUND | 0 | 0 |
| Becks Pond\|DE | OUTLINE | NONE_FOUND | 0 | 0 |
| Concord Pond\|DE | OUTLINE | NONE_FOUND | 0 | 0 |
| Garrisons Lake\|DE | OUTLINE | 01483510:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Griffith Lake\|DE | OUTLINE | NONE_FOUND | 0 | 0 |
| Killens Pond\|DE | OUTLINE | NONE_FOUND | 0 | 0 |
| Lums Pond\|DE | OUTLINE | NONE_FOUND | 0 | 0 |
| Records Pond\|DE | OUTLINE | NONE_FOUND | 0 | 0 |
| Red Mill Pond\|DE | OUTLINE | NONE_FOUND | 0 | 0 |
| Silver Lake (Dover)\|DE | OUTLINE | NONE_FOUND | 0 | 0 |
| Trap Pond\|DE | OUTLINE | NONE_FOUND | 0 | 0 |
| Wagamons Pond\|DE | OUTLINE | NONE_FOUND | 0 | 0 |
| Apopka\|FL | OUTLINE | 02237600:62614 ELEV DAILY ENDED | 1 | 0 |
| Crescent Lake\|FL | OUTLINE | NONE_FOUND | 0 | 0 |
| East Lake Tohopekaliga\|FL | OUTLINE | 02264900:62614 ELEV DAILY ENDED | 1 | 1 |
| Griffin\|FL | OUTLINE | NONE_FOUND | 0 | 0 |
| Harris\|FL | OUTLINE | 02237520:62614 ELEV DAILY ENDED | 1 | 1 |
| Istokpoga\|FL | OUTLINE | 02271700:62614 ELEV DAILY ENDED | 1 | 2 |
| Jesup\|FL | OUTLINE | - | 0 | 1 |
| Kissimmee\|FL | OUTLINE | 02268900:62614 ELEV DAILY ENDED | 1 | 2 |
| Lake George\|FL | OUTLINE | 02236210:62614 ELEV DAILY ENDED | 0 | 0 |
| Lochloosa\|FL | OUTLINE | - | 1 | 0 |
| Okeechobee\|FL | OUTLINE | 02276400:62614 ELEV DAILY ENDED | 1 | 4 |
| Orange Lake\|FL | OUTLINE | - | 1 | 0 |
| Tohopekaliga (Toho)\|FL | OUTLINE | 02264900:62614 ELEV DAILY ENDED | 1 | 1 |
| Allatoona\|GA | OUTLINE | 02393500:00062 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Blackshear\|GA | OUTLINE | NONE_FOUND | 0 | 0 |
| Burton\|GA | OUTLINE | NONE_FOUND | 0 | 0 |
| Carters\|GA | OUTLINE | 02381400:00062 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Clarks Hill / J.S. Thurmond\|GA | OUTLINE | 02193900:00062 ELEV SUB_DAILY ACTIVE | 0 | 2 |
| Lake Blue Ridge\|GA | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Lake Russell (R.B. Russell)\|GA | OUTLINE | 02188100:00062 ELEV SUB_DAILY ACTIVE; 02188100:63160 ELEV SUB_DAILY ACTIVE | 0 | 3 |
| Lanier (Sidney Lanier)\|GA | OUTLINE | 02334400:00062 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Nottely Lake\|GA | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Oconee\|GA | OUTLINE | - | 0 | 2 |
| Seminole\|GA | OUTLINE | 02357500:00062 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Sinclair\|GA | OUTLINE | NONE_FOUND | 0 | 0 |
| Walter F. George / Eufaula\|GA | OUTLINE | 0234296910:00065 STAG SUB_DAILY ACTIVE; 0234296910:62614 ELEV SUB_DAILY ACTIVE; 02343240:00062 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| West Point\|GA | OUTLINE | 02339400:00062 ELEV SUB_DAILY ACTIVE | 8 | 2 |
| Halulu Lake (Niihau)\|HI | OUTLINE | NONE_FOUND | 0 | 0 |
| Koele ponds (Lanai)\|HI | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Lake Waiau\|HI | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Nuuanu Reservoir\|HI | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Puu Loa Reservoir\|HI | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Waiakea Pond\|HI | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Waimaluhia Reservoir\|HI | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Waita Reservoir\|HI | OUTLINE | NONE_FOUND | 0 | 0 |
| Wilson Lake / Kaelepulu Pond\|HI | OUTLINE | NONE_FOUND | 0 | 0 |
| Big Creek Lake\|IA | OUTLINE | NONE_FOUND | 0 | 0 |
| Black Hawk Lake\|IA | OUTLINE | 05482315:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Clear Lake\|IA | OUTLINE | 05460000:00065 STAG SUB_DAILY ACTIVE | 1 | 0 |
| Coralville Lake\|IA | OUTLINE | 05453510:62614 ELEV DAILY ENDED | 0 | 1 |
| East Okoboji\|IA | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Lake Macbride\|IA | OUTLINE | 05453500:00065 STAG DAILY ENDED | 1 | 0 |
| Lake Red Rock\|IA | OUTLINE | 05488100:62614 ELEV DAILY ENDED | 0 | 0 |
| Rathbun Lake\|IA | OUTLINE | 06903880:00065 STAG SUB_DAILY ACTIVE | 2 | 4 |
| Saylorville Lake\|IA | OUTLINE | 05481630:62614 ELEV DAILY ENDED | 0 | 0 |
| Spirit Lake\|IA | OUTLINE | 06604000:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Storm Lake\|IA | OUTLINE | 05482140:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| West Okoboji\|IA | OUTLINE | 06604200:00065 STAG SUB_DAILY ACTIVE; 06604110:00065 STAG SUB_DAILY ENDED | 0 | 0 |
| American Falls Reservoir\|ID | OUTLINE | 13076500:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Anderson Ranch Reservoir\|ID | OUTLINE | 13190000:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| C.J. Strike Reservoir\|ID | OUTLINE | 13171500:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Coeur d'Alene\|ID | OUTLINE | 12415500:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Dworshak Reservoir\|ID | OUTLINE | NONE_FOUND | 0 | 0 |
| Henrys Lake\|ID | OUTLINE | 13039000:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Lake Cascade\|ID | OUTLINE | - | 0 | 1 |
| Lake Pend Oreille\|ID | OUTLINE | 12392500:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Lucky Peak Lake\|ID | OUTLINE | 13201500:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Palisades Reservoir\|ID | OUTLINE | 13032450:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Payette Lake\|ID | OUTLINE | 13238500:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Priest Lake\|ID | OUTLINE | 12393000:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Redfish Lake\|ID | OUTLINE | NONE_FOUND | 0 | 0 |
| Carlyle Lake\|IL | OUTLINE | NONE_FOUND | 0 | 0 |
| Chain O'Lakes\|IL | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Clinton Lake\|IL | OUTLINE | 05578300:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Crab Orchard Lake\|IL | OUTLINE | NONE_FOUND | 0 | 0 |
| Devil's Kitchen Lake\|IL | OUTLINE | NONE_FOUND | 0 | 0 |
| Fox Lake\|IL | OUTLINE | 05548000:00065 STAG SUB_DAILY ACTIVE; 05547500:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Lake Shelbyville\|IL | OUTLINE | - | 0 | 1 |
| Lake Springfield\|IL | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake of Egypt\|IL | OUTLINE | NONE_FOUND | 0 | 0 |
| Rend Lake\|IL | OUTLINE | - | 0 | 1 |
| Rice Lake\|IL | OUTLINE | NONE_FOUND | 0 | 0 |
| Sangchris Lake\|IL | OUTLINE | NONE_FOUND | 0 | 0 |
| Brookville Lake\|IN | OUTLINE | 03275990:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Cagles Mill Lake\|IN | OUTLINE | 03358900:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Cecil M. Harden Lake\|IN | OUTLINE | 03340870:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Eagle Creek Reservoir\|IN | OUTLINE | 03353450:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Geist Reservoir\|IN | OUTLINE | 03351700:00065 STAG SUB_DAILY ACTIVE; 03351700:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Freeman\|IN | OUTLINE | - | 0 | 2 |
| Lake Michigan\|IN | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Lake Shafer\|IN | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Lake Wawasee\|IN | OUTLINE | 04100450:00065 STAG DAILY ENDED | 0 | 1 |
| Mississinewa Lake\|IN | OUTLINE | 03326950:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Monroe Lake\|IN | OUTLINE | 03372400:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Patoka Lake\|IN | OUTLINE | 03374498:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Salamonie Lake\|IN | OUTLINE | 03324450:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Tippecanoe Lake\|IN | OUTLINE | 03330480:00065 STAG DAILY ENDED | 0 | 1 |
| Cedar Bluff Reservoir\|KS | OUTLINE | 06861500:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Cheney Reservoir\|KS | OUTLINE | 07144790:62614 ELEV SUB_DAILY ACTIVE | 19 | 1 |
| Clinton Lake\|KS | OUTLINE | 06891478:62614 ELEV SUB_DAILY ACTIVE | 6 | 1 |
| El Dorado Lake\|KS | OUTLINE | 07146622:62614 ELEV DAILY ENDED | 0 | 0 |
| John Redmond Reservoir\|KS | OUTLINE | NONE_FOUND | 0 | 0 |
| Kanopolis Lake\|KS | OUTLINE | 06865000:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Marion Reservoir\|KS | OUTLINE | NONE_FOUND | 0 | 0 |
| Melvern Lake\|KS | OUTLINE | 06910997:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Milford Lake\|KS | OUTLINE | 06857050:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Perry Lake\|KS | OUTLINE | 06890898:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Pomona Lake\|KS | OUTLINE | 06912490:62614 ELEV SUB_DAILY ACTIVE | 7 | 1 |
| Tuttle Creek Lake\|KS | OUTLINE | 06886900:62614 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Waconda Lake\|KS | OUTLINE | 06874200:62614 ELEV DAILY ENDED | 0 | 0 |
| Wilson Lake\|KS | OUTLINE | 06868100:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Barren River Lake\|KY | OUTLINE | 03312900:00065 STAG SUB_DAILY ACTIVE; 03312900:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Buckhorn Lake\|KY | OUTLINE | 03280800:00065 STAG SUB_DAILY ACTIVE; 03280800:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Cave Run Lake\|KY | OUTLINE | 03249498:00065 STAG SUB_DAILY ACTIVE; 03249498:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Green River Lake\|KY | OUTLINE | 03305990:00065 STAG SUB_DAILY ACTIVE; 03305990:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Herrington Lake\|KY | OUTLINE | 03286000:62614 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Kentucky Lake\|KY | OUTLINE | - | 0 | 4 |
| Lake Barkley\|KY | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Cumberland\|KY | OUTLINE | - | 0 | 1 |
| Laurel River Lake\|KY | OUTLINE | - | 0 | 1 |
| Nolin River Lake\|KY | OUTLINE | 03310900:00065 STAG SUB_DAILY ACTIVE; 03310900:62614 ELEV SUB_DAILY ACTIVE | 1 | 0 |
| Rough River Lake\|KY | OUTLINE | 03318005:00065 STAG SUB_DAILY ACTIVE; 03318005:62614 ELEV SUB_DAILY ACTIVE | 1 | 0 |
| Taylorsville Lake\|KY | OUTLINE | - | 0 | 1 |
| Calcasieu Lake\|LA | OUTLINE | 08017095:00065 STAG SUB_DAILY ACTIVE | 1 | 0 |
| Catahoula Lake\|LA | OUTLINE | NONE_FOUND | 0 | 0 |
| Cross Lake\|LA | OUTLINE | 07344480:00065 STAG SUB_DAILY ACTIVE; 07344480:62614 ELEV SUB_DAILY ACTIVE | 29 | 1 |
| False River\|LA | OUTLINE | NONE_FOUND | 0 | 0 |
| Grand Lake\|LA | OUTLINE | NONE_FOUND | 0 | 0 |
| Henderson Lake\|LA | OUTLINE | 302020091435700:00065 STAG SUB_DAILY ACTIVE; 302020091435700:63160 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Bistineau\|LA | OUTLINE | 07349250:00065 STAG SUB_DAILY ACTIVE; 07349250:62614 ELEV SUB_DAILY ACTIVE | 2 | 0 |
| Lake D'Arbonne\|LA | OUTLINE | 07366300:00065 STAG DAILY ENDED; 07366364:00065 STAG SUB_DAILY ACTIVE; 07366364:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Maurepas\|LA | OUTLINE | 073802302:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Lake Pontchartrain\|LA | OUTLINE | 301200090072400:00065 STAG SUB_DAILY ACTIVE; 302144090052401:00065 STAG SUB_DAILY ACTIVE | 0 | 3 |
| Lake Verret\|LA | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Sabine Lake\|LA | OUTLINE | NONE_FOUND | 0 | 0 |
| White Lake\|LA | OUTLINE | NONE_FOUND | 0 | 0 |
| Assawompset Pond\|MA | OUTLINE | 415026070563603:62615 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Congamond Lakes\|MA | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Cochituate\|MA | OUTLINE | 01098499:00062 ELEV SUB_DAILY ENDED | 0 | 0 |
| Lake Quinsigamond\|MA | OUTLINE | NONE_FOUND | 0 | 0 |
| Long Pond (Lakeville)\|MA | OUTLINE | 414945070560301:62615 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Onota Lake\|MA | OUTLINE | NONE_FOUND | 0 | 0 |
| Otis Reservoir\|MA | OUTLINE | NONE_FOUND | 0 | 0 |
| Pontoosuc Lake\|MA | OUTLINE | NONE_FOUND | 0 | 0 |
| Quabbin Reservoir\|MA | OUTLINE | - | 0 | 1 |
| Wachusett Reservoir\|MA | OUTLINE | NONE_FOUND | 0 | 0 |
| Watuppa Ponds\|MA | OUTLINE | NONE_FOUND | 0 | 0 |
| Webster Lake\|MA | OUTLINE | NONE_FOUND | 0 | 0 |
| Conowingo Reservoir\|MD | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Deep Creek Lake\|MD | OUTLINE | 03075871:00062 ELEV SUB_DAILY ACTIVE; 03075871:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Jennings Randolph Lake\|MD | OUTLINE | 01595790:00062 ELEV SUB_DAILY ACTIVE; 01595790:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Habeeb (Rocky Gap)\|MD | OUTLINE | NONE_FOUND | 0 | 0 |
| Liberty Reservoir\|MD | OUTLINE | NONE_FOUND | 0 | 0 |
| Loch Raven Reservoir\|MD | OUTLINE | NONE_FOUND | 0 | 0 |
| Piney Run Lake\|MD | OUTLINE | NONE_FOUND | 0 | 0 |
| Prettyboy Reservoir\|MD | OUTLINE | NONE_FOUND | 0 | 0 |
| Rocky Gorge Reservoir\|MD | OUTLINE | - | 0 | 1 |
| Savage River Reservoir\|MD | OUTLINE | 01597490:00062 ELEV SUB_DAILY ACTIVE; 01597490:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Triadelphia Reservoir\|MD | OUTLINE | NONE_FOUND | 0 | 0 |
| Youghiogheny River Lake\|MD | OUTLINE | 03077000:62615 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Chamberlain Lake\|ME | OUTLINE | NONE_FOUND | 0 | 0 |
| Chesuncook Lake\|ME | OUTLINE | NONE_FOUND | 0 | 0 |
| China Lake\|ME | OUTLINE | NONE_FOUND | 0 | 0 |
| Damariscotta Lake\|ME | OUTLINE | NONE_FOUND | 0 | 0 |
| Flagstaff Lake\|ME | OUTLINE | NONE_FOUND | 0 | 0 |
| Great Pond (Belgrade)\|ME | OUTLINE | NONE_FOUND | 0 | 0 |
| Long Lake\|ME | OUTLINE | NONE_FOUND | 0 | 0 |
| Moosehead Lake\|ME | OUTLINE | NONE_FOUND | 0 | 0 |
| Mooselookmeguntic Lake\|ME | OUTLINE | NONE_FOUND | 0 | 0 |
| Rangeley Lake\|ME | OUTLINE | NONE_FOUND | 0 | 0 |
| Schoodic Lake\|ME | OUTLINE | NONE_FOUND | 0 | 0 |
| Sebago Lake\|ME | OUTLINE | 01063995:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Sebec Lake\|ME | OUTLINE | - | 0 | 1 |
| West Grand Lake\|ME | OUTLINE | 01018900:62615 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Burt Lake\|MI | OUTLINE | - | 0 | 1 |
| Elk Lake\|MI | OUTLINE | 445256085240001:00065 STAG DAILY ENDED | 0 | 0 |
| Gull Lake\|MI | OUTLINE | NONE_FOUND | 0 | 0 |
| Higgins Lake\|MI | OUTLINE | 442805084411001:00065 STAG SUB_DAILY ACTIVE; 442805084411001:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Houghton Lake\|MI | OUTLINE | - | 0 | 1 |
| Lake Charlevoix\|MI | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Erie\|MI | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Lake Gogebic\|MI | OUTLINE | 04035995:00065 STAG SUB_DAILY ACTIVE; 04035995:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Huron\|MI | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Lake Michigan\|MI | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Lake St. Clair\|MI | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Superior\|MI | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Mullett Lake\|MI | OUTLINE | 04129950:62615 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Torch Lake\|MI | OUTLINE | - | 0 | 1 |
| Gull Lake\|MN | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Bemidji\|MN | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Minnetonka\|MN | OUTLINE | - | 0 | 1 |
| Lake Pepin\|MN | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Superior\|MN | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Lake Vermilion\|MN | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Winnibigoshish\|MN | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake of the Woods\|MN | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Leech Lake\|MN | OUTLINE | 05205900:00065 STAG SUB_DAILY ACTIVE; 05205900:63160 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Mille Lacs Lake\|MN | OUTLINE | 05284000:00065 STAG SUB_DAILY ACTIVE; 05284000:63160 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Otter Tail Lake\|MN | OUTLINE | NONE_FOUND | 0 | 0 |
| Rainy Lake\|MN | OUTLINE | 05129400:62614 ELEV DAILY ENDED | 0 | 0 |
| Red Lake\|MN | OUTLINE | 05073650:00065 STAG SUB_DAILY ENDED; 05073650:63160 ELEV SUB_DAILY ENDED; 05073500:00065 STAG SUB_DAILY ACTIVE; 05073500:63160 ELEV SUB_DAILY ACTIVE; 05074000:00065 STAG SUB_DAILY ACTIVE; 05074000:63160 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| White Bear Lake\|MN | OUTLINE | NONE_FOUND | 0 | 0 |
| Clearwater Lake\|MO | OUTLINE | 07062000:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Taneycomo\|MO | OUTLINE | 07053600:62615 ELEV SUB_DAILY ACTIVE; 07053820:62615 ELEV SUB_DAILY ACTIVE | 1 | 1 |
| Lake of the Ozarks\|MO | OUTLINE | 06925500:00062 ELEV DAILY ENDED | 22 | 6 |
| Longview Lake\|MO | OUTLINE | - | 0 | 1 |
| Mark Twain Lake\|MO | OUTLINE | - | 0 | 1 |
| Pomme de Terre Lake\|MO | OUTLINE | 06921325:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Smithville Lake\|MO | OUTLINE | 06821140:00065 STAG SUB_DAILY ACTIVE | 1 | 0 |
| Stockton Lake\|MO | OUTLINE | 06918990:00065 STAG SUB_DAILY ACTIVE; 06918990:62614 ELEV DAILY ENDED | 0 | 0 |
| Table Rock Lake\|MO | OUTLINE | 07053400:00062 ELEV DAILY ENDED | 0 | 2 |
| Truman Lake\|MO | OUTLINE | - | 0 | 1 |
| Wappapello Lake\|MO | OUTLINE | 07039000:62614 ELEV SUB_DAILY ENDED | 0 | 0 |
| Arkabutla Lake\|MS | OUTLINE | NONE_FOUND | 0 | 0 |
| Bay Springs Lake\|MS | OUTLINE | NONE_FOUND | 0 | 0 |
| Columbus Lake\|MS | OUTLINE | - | 0 | 1 |
| Eagle Lake\|MS | OUTLINE | - | 1 | 0 |
| Enid Lake\|MS | OUTLINE | NONE_FOUND | 0 | 0 |
| Grenada Lake\|MS | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Washington\|MS | OUTLINE | NONE_FOUND | 0 | 0 |
| Moon Lake\|MS | OUTLINE | NONE_FOUND | 0 | 0 |
| Okatibbee Lake\|MS | OUTLINE | NONE_FOUND | 0 | 0 |
| Ross Barnett Reservoir\|MS | OUTLINE | 02485600:00065 STAG SUB_DAILY ACTIVE | 0 | 1 |
| Sardis Lake\|MS | OUTLINE | NONE_FOUND | 0 | 0 |
| Canyon Ferry Lake\|MT | OUTLINE | NONE_FOUND | 0 | 0 |
| Flathead Lake\|MT | OUTLINE | 12371550:00062 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Fort Peck Lake\|MT | OUTLINE | NONE_FOUND | 0 | 0 |
| Fresno Reservoir\|MT | OUTLINE | NONE_FOUND | 0 | 0 |
| Georgetown Lake\|MT | OUTLINE | 12325000:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Hebgen Lake\|MT | OUTLINE | 06038000:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Holter Lake\|MT | OUTLINE | NONE_FOUND | 0 | 0 |
| Hungry Horse Reservoir\|MT | OUTLINE | 12362000:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Koocanusa\|MT | OUTLINE | NONE_FOUND | 0 | 0 |
| Tiber Reservoir (Lake Elwell)\|MT | OUTLINE | NONE_FOUND | 0 | 0 |
| Whitefish Lake\|MT | OUTLINE | NONE_FOUND | 0 | 0 |
| Badin Lake\|NC | OUTLINE | NONE_FOUND | 0 | 0 |
| Chatuge Lake\|NC | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Falls Lake\|NC | OUTLINE | 02087182:00062 ELEV SUB_DAILY ACTIVE; 02087182:62614 ELEV SUB_DAILY ACTIVE; 02087182:62615 ELEV SUB_DAILY ACTIVE | 0 | 3 |
| Fontana Lake\|NC | OUTLINE | NONE_FOUND | 0 | 0 |
| High Rock Lake\|NC | OUTLINE | NONE_FOUND | 0 | 0 |
| Hiwassee Lake\|NC | OUTLINE | NONE_FOUND | 0 | 0 |
| Jordan Lake\|NC | OUTLINE | 02098197:00062 ELEV SUB_DAILY ACTIVE; 02098197:00065 STAG DAILY ENDED; 02098197:62614 ELEV SUB_DAILY ACTIVE; 02098197:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Kerr Lake (John H. Kerr)\|NC | OUTLINE | 02079490:62614 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Lake Hickory\|NC | OUTLINE | - | 1 | 2 |
| Lake James\|NC | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Mattamuskeet\|NC | OUTLINE | 020845889205:62615 ELEV DAILY ACTIVE; 0208458893:00062 ELEV SUB_DAILY ACTIVE; 0208458893:62615 ELEV SUB_DAILY ACTIVE; 0208458892:00062 ELEV SUB_DAILY ACTIVE; 0208458892:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Norman\|NC | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Waccamaw\|NC | OUTLINE | NONE_FOUND | 0 | 0 |
| Tillery Lake\|NC | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Bowman-Haley Reservoir\|ND | OUTLINE | - | 2 | 0 |
| Devils Lake\|ND | OUTLINE | 05056500:00065 STAG SUB_DAILY ACTIVE; 05056500:62614 ELEV SUB_DAILY ACTIVE; 05056500:62615 ELEV SUB_DAILY ACTIVE | 5 | 3 |
| Jamestown Reservoir\|ND | OUTLINE | - | 1 | 0 |
| Lake Ashtabula\|ND | OUTLINE | 05057500:00065 STAG SUB_DAILY ACTIVE; 05057500:62614 ELEV SUB_DAILY ACTIVE; 05057500:62615 ELEV SUB_DAILY ACTIVE | 8 | 1 |
| Lake Darling\|ND | OUTLINE | 05115500:00065 STAG SUB_DAILY ACTIVE; 05115500:62614 ELEV SUB_DAILY ENDED; 05115500:62615 ELEV SUB_DAILY ACTIVE | 4 | 0 |
| Lake Metigoshe\|ND | OUTLINE | 05123000:00065 STAG DAILY ENDED | 1 | 0 |
| Lake Oahe\|ND | OUTLINE | - | 0 | 5 |
| Lake Sakakawea\|ND | OUTLINE | - | 3 | 6 |
| Lake Tschida\|ND | OUTLINE | - | 3 | 0 |
| Nelson Lake\|ND | OUTLINE | - | 5 | 0 |
| Patterson Lake\|ND | OUTLINE | - | 3 | 0 |
| Stump Lake\|ND | OUTLINE | 05056665:00065 STAG SUB_DAILY ACTIVE; 05056665:62615 ELEV SUB_DAILY ACTIVE | 2 | 0 |
| Box Butte Reservoir\|NE | OUTLINE | NONE_FOUND | 0 | 0 |
| Branched Oak Lake\|NE | OUTLINE | NONE_FOUND | 0 | 0 |
| Calamus Reservoir\|NE | OUTLINE | NONE_FOUND | 0 | 0 |
| Harlan County Lake\|NE | OUTLINE | 06849000:62614 ELEV SUB_DAILY ACTIVE | 10 | 0 |
| Johnson Lake\|NE | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake McConaughy\|NE | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Ogallala\|NE | OUTLINE | NONE_FOUND | 0 | 0 |
| Merritt Reservoir\|NE | OUTLINE | NONE_FOUND | 0 | 0 |
| Sherman Reservoir\|NE | OUTLINE | NONE_FOUND | 0 | 0 |
| Sutherland Reservoir\|NE | OUTLINE | NONE_FOUND | 0 | 0 |
| Swanson Reservoir\|NE | OUTLINE | NONE_FOUND | 0 | 0 |
| First Connecticut Lake\|NH | OUTLINE | NONE_FOUND | 0 | 0 |
| Great East Lake\|NH | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Wentworth\|NH | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Winnipesaukee\|NH | OUTLINE | 01080000:00065 STAG SUB_DAILY ENDED | 0 | 0 |
| Lake Winnisquam\|NH | OUTLINE | NONE_FOUND | 0 | 0 |
| Massabesic Lake\|NH | OUTLINE | NONE_FOUND | 0 | 0 |
| Merrymeeting Lake\|NH | OUTLINE | NONE_FOUND | 0 | 0 |
| Newfound Lake\|NH | OUTLINE | NONE_FOUND | 0 | 0 |
| Ossipee Lake\|NH | OUTLINE | NONE_FOUND | 0 | 0 |
| Squam Lake\|NH | OUTLINE | NONE_FOUND | 0 | 0 |
| Sunapee Lake\|NH | OUTLINE | NONE_FOUND | 0 | 0 |
| Umbagog Lake\|NH | OUTLINE | 01051620:62615 ELEV SUB_DAILY ENDED; 01051715:62615 ELEV SUB_DAILY ENDED; 01051705:62615 ELEV SUB_DAILY ENDED | 0 | 0 |
| Budd Lake\|NJ | OUTLINE | NONE_FOUND | 0 | 0 |
| Culvers Lake\|NJ | OUTLINE | NONE_FOUND | 0 | 0 |
| Greenwood Lake\|NJ | OUTLINE | 01383000:00065 STAG SUB_DAILY ACTIVE; 01383000:62615 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Lake Absegami\|NJ | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Hopatcong\|NJ | OUTLINE | 01455400:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Manasquan Reservoir\|NJ | OUTLINE | NONE_FOUND | 0 | 0 |
| Merrill Creek Reservoir\|NJ | OUTLINE | NONE_FOUND | 0 | 0 |
| Monksville Reservoir\|NJ | OUTLINE | NONE_FOUND | 0 | 0 |
| Round Valley Reservoir\|NJ | OUTLINE | NONE_FOUND | 0 | 0 |
| Spruce Run Reservoir\|NJ | OUTLINE | 01396790:62614 ELEV SUB_DAILY ACTIVE; 01396790:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Swartswood Lake\|NJ | OUTLINE | NONE_FOUND | 0 | 0 |
| Wanaque Reservoir\|NJ | OUTLINE | 01386990:62614 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Abiquiu Lake\|NM | OUTLINE | 08286900:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Bluewater Lake\|NM | OUTLINE | 08341400:62614 ELEV SUB_DAILY ACTIVE | 1 | 0 |
| Caballo Lake\|NM | OUTLINE | NONE_FOUND | 0 | 0 |
| Cochiti Lake\|NM | OUTLINE | 08317300:00065 STAG SUB_DAILY ACTIVE | 1 | 1 |
| Conchas Lake\|NM | OUTLINE | 07223500:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Eagle Nest Lake\|NM | OUTLINE | 07205500:62614 ELEV SUB_DAILY ACTIVE | 1 | 0 |
| El Vado Lake\|NM | OUTLINE | NONE_FOUND | 0 | 0 |
| Elephant Butte Reservoir\|NM | OUTLINE | NONE_FOUND | 0 | 0 |
| Heron Lake\|NM | OUTLINE | NONE_FOUND | 0 | 0 |
| Navajo Reservoir\|NM | OUTLINE | - | 0 | 1 |
| Santa Rosa Lake\|NM | OUTLINE | 08382810:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Sumner Lake\|NM | OUTLINE | 08384000:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Ute Lake\|NM | OUTLINE | 07226800:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lahontan Reservoir\|NV | OUTLINE | 10312100:00062 ELEV SUB_DAILY ENDED; 10312100:62615 ELEV SUB_DAILY ACTIVE | 6 | 0 |
| Lake Mead\|NV | OUTLINE | - | 2 | 2 |
| Lake Mohave\|NV | OUTLINE | 09422500:00065 STAG SUB_DAILY ACTIVE; 09422500:62614 ELEV DAILY ACTIVE | 0 | 0 |
| Lake Tahoe\|NV | OUTLINE | 10337000:00065 STAG SUB_DAILY ACTIVE | 0 | 1 |
| Pyramid Lake\|NV | OUTLINE | 10336500:00062 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Ruby Lake\|NV | OUTLINE | NONE_FOUND | 0 | 0 |
| Rye Patch Reservoir\|NV | OUTLINE | 10334500:00062 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Topaz Lake\|NV | OUTLINE | 10297000:00062 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Walker Lake\|NV | OUTLINE | 10288500:00062 ELEV SUB_DAILY ACTIVE | 6 | 0 |
| Washoe Lake\|NV | OUTLINE | 10348700:00062 ELEV DAILY ENDED; 10348800:00062 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Wild Horse Reservoir\|NV | OUTLINE | 13174000:00062 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Canandaigua Lake\|NY | OUTLINE | 04234500:62614 ELEV DAILY ENDED | 0 | 0 |
| Cayuga Lake\|NY | OUTLINE | - | 1 | 1 |
| Chautauqua Lake\|NY | OUTLINE | 03013946:62614 ELEV SUB_DAILY ACTIVE; 03013946:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Cranberry Lake\|NY | OUTLINE | NONE_FOUND | 0 | 0 |
| Great Sacandaga Lake\|NY | OUTLINE | 01323500:62614 ELEV SUB_DAILY ACTIVE; 01323500:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Indian Lake\|NY | OUTLINE | 01314500:62614 ELEV SUB_DAILY ENDED; 01314500:62615 ELEV SUB_DAILY ENDED | 0 | 0 |
| Keuka Lake\|NY | OUTLINE | 04232450:62614 ELEV DAILY ENDED | 0 | 0 |
| Lake Erie\|NY | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Lake George\|NY | OUTLINE | 04278000:62614 ELEV SUB_DAILY ACTIVE; 04278000:62615 ELEV SUB_DAILY ACTIVE | 1 | 0 |
| Lake Ontario\|NY | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Oneida Lake\|NY | OUTLINE | - | 2 | 0 |
| Owasco Lake\|NY | OUTLINE | 04235396:62614 ELEV SUB_DAILY ACTIVE; 04235396:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Seneca Lake\|NY | OUTLINE | 04232400:62614 ELEV DAILY ENDED | 0 | 0 |
| Skaneateles Lake\|NY | OUTLINE | 04236000:62614 ELEV DAILY ENDED | 0 | 0 |
| Alum Creek Lake\|OH | OUTLINE | NONE_FOUND | 0 | 0 |
| Berlin Lake\|OH | OUTLINE | 03090000:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Buckeye Lake\|OH | OUTLINE | 395417082314200:62614 ELEV SUB_DAILY ENDED; 395540082291600:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Caesar Creek Lake\|OH | OUTLINE | 03242340:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Grand Lake St. Marys\|OH | OUTLINE | 403204084342601:62614 ELEV SUB_DAILY ACTIVE; 403204084342601:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Hoover Reservoir\|OH | OUTLINE | 03228400:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Indian Lake\|OH | OUTLINE | 03260500:62614 ELEV SUB_DAILY ACTIVE; 03260500:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Erie\|OH | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Lake Milton\|OH | OUTLINE | 03091000:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Mosquito Creek Lake\|OH | OUTLINE | 03095000:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Salt Fork Lake\|OH | OUTLINE | NONE_FOUND | 0 | 0 |
| Senecaville Lake\|OH | OUTLINE | 03141000:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Tappan Lake\|OH | OUTLINE | 03128000:62614 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Broken Bow Lake\|OK | OUTLINE | NONE_FOUND | 0 | 0 |
| Canton Lake\|OK | OUTLINE | 07238500:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Fort Gibson Lake\|OK | OUTLINE | NONE_FOUND | 0 | 0 |
| Grand Lake o' the Cherokees\|OK | OUTLINE | 07190000:00065 STAG SUB_DAILY ACTIVE | 2 | 3 |
| Hulah Lake\|OK | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Kaw Lake\|OK | OUTLINE | NONE_FOUND | 0 | 0 |
| Keystone Lake\|OK | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Eufaula\|OK | OUTLINE | - | 0 | 1 |
| Lake Hefner\|OK | POINT_ONLY | - | 0 | 1 |
| Lake Hudson\|OK | OUTLINE | 07191400:00065 STAG SUB_DAILY ACTIVE | 0 | 2 |
| Lake Murray (OK)\|OK | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Overholser\|OK | POINT_ONLY | - | 0 | 1 |
| Lake Tenkiller\|OK | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake of the Arbuckles\|OK | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Oologah Lake\|OK | OUTLINE | NONE_FOUND | 0 | 0 |
| Sardis Lake\|OK | OUTLINE | NONE_FOUND | 0 | 0 |
| Skiatook Lake\|OK | OUTLINE | NONE_FOUND | 0 | 0 |
| Crater Lake\|OR | OUTLINE | 11492200:62614 ELEV SUB_DAILY ACTIVE | 1 | 0 |
| Crescent Lake\|OR | OUTLINE | NONE_FOUND | 0 | 0 |
| Detroit Lake\|OR | OUTLINE | 14180500:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Diamond Lake\|OR | OUTLINE | 14312450:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Fern Ridge Reservoir\|OR | OUTLINE | 14168000:62614 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Lake Billy Chinook\|OR | OUTLINE | 14087520:62614 ELEV SUB_DAILY ACTIVE; 14092050:62614 ELEV SUB_DAILY ACTIVE | 0 | 2 |
| Lake Owyhee\|OR | OUTLINE | 13182500:00065 STAG SUB_DAILY ACTIVE | 0 | 0 |
| Malheur Lake\|OR | OUTLINE | 10401800:62614 ELEV DAILY ENDED | 0 | 0 |
| Odell Lake\|OR | OUTLINE | NONE_FOUND | 0 | 0 |
| Suttle Lake\|OR | OUTLINE | NONE_FOUND | 0 | 0 |
| Timothy Lake\|OR | OUTLINE | NONE_FOUND | 0 | 0 |
| Upper Klamath Lake\|OR | OUTLINE | 11507001:62615 ELEV SUB_DAILY ACTIVE | 1 | 1 |
| Waldo Lake\|OR | OUTLINE | NONE_FOUND | 0 | 0 |
| Wallowa Lake\|OR | OUTLINE | NONE_FOUND | 0 | 0 |
| Allegheny Reservoir\|PA | OUTLINE | 03012520:62615 ELEV SUB_DAILY ACTIVE | 0 | 2 |
| Beltzville Lake\|PA | OUTLINE | 01449790:00062 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Blue Marsh Lake\|PA | OUTLINE | 01470870:00062 ELEV SUB_DAILY ACTIVE | 1 | 0 |
| Conneaut Lake\|PA | OUTLINE | NONE_FOUND | 0 | 0 |
| Harveys Lake\|PA | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Arthur\|PA | OUTLINE | 03106280:00062 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Erie\|PA | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Lake Marburg\|PA | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Nockamixon\|PA | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Wallenpaupack\|PA | OUTLINE | NONE_FOUND | 0 | 0 |
| Pymatuning Reservoir\|PA | OUTLINE | 03100500:00062 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Raystown Lake\|PA | OUTLINE | 01563100:00062 ELEV SUB_DAILY ACTIVE | 0 | 3 |
| Shenango River Lake\|PA | OUTLINE | 03103400:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Yellow Creek Lake\|PA | OUTLINE | NONE_FOUND | 0 | 0 |
| Bowdish Reservoir\|RI | OUTLINE | NONE_FOUND | 0 | 0 |
| Flat River Res. (Johnson's Pond)\|RI | OUTLINE | NONE_FOUND | 0 | 0 |
| Ninigret Pond\|RI | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Pascoag Reservoir\|RI | OUTLINE | NONE_FOUND | 0 | 0 |
| Point Judith Pond\|RI | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Scituate Reservoir\|RI | OUTLINE | NONE_FOUND | 0 | 0 |
| Stafford Pond\|RI | OUTLINE | NONE_FOUND | 0 | 0 |
| Tiogue Lake\|RI | OUTLINE | NONE_FOUND | 0 | 0 |
| Wallum Lake\|RI | OUTLINE | NONE_FOUND | 0 | 0 |
| Watchaug Pond\|RI | OUTLINE | NONE_FOUND | 0 | 0 |
| Winnapaug Pond\|RI | OUTLINE | NONE_FOUND | 0 | 0 |
| Worden Pond\|RI | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Greenwood\|SC | OUTLINE | 02166500:00062 ELEV SUB_DAILY ACTIVE; 02166500:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Hartwell\|SC | OUTLINE | 02187010:00062 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Jocassee\|SC | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Keowee\|SC | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Marion\|SC | OUTLINE | 02169921:00062 ELEV SUB_DAILY ACTIVE; 02171000:00062 ELEV SUB_DAILY ACTIVE; 02171000:62615 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Lake Monticello\|SC | OUTLINE | 02160900:00062 ELEV SUB_DAILY ACTIVE; 02160900:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Moultrie\|SC | OUTLINE | 02171635:00062 ELEV SUB_DAILY ACTIVE; 02171635:62615 ELEV SUB_DAILY ACTIVE; 02172000:00062 ELEV SUB_DAILY ACTIVE; 02172000:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Murray (SC)\|SC | OUTLINE | 02168500:00062 ELEV SUB_DAILY ACTIVE; 02168500:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Robinson\|SC | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Strom Thurmond (Clarks Hill)\|SC | OUTLINE | 02193900:00062 ELEV SUB_DAILY ACTIVE | 0 | 2 |
| Lake Wateree\|SC | OUTLINE | - | 0 | 1 |
| Lake Wylie\|SC | OUTLINE | NONE_FOUND | 0 | 0 |
| Angostura Reservoir\|SD | OUTLINE | NONE_FOUND | 0 | 0 |
| Big Stone Lake\|SD | OUTLINE | 05291500:00065 STAG DAILY ENDED | 0 | 0 |
| Bitter Lake\|SD | OUTLINE | NONE_FOUND | 0 | 0 |
| Enemy Swim Lake\|SD | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Francis Case\|SD | OUTLINE | 06442996:00065 STAG SUB_DAILY ACTIVE; 06442996:62615 ELEV SUB_DAILY ACTIVE; 06452278:00065 STAG DAILY ENDED | 0 | 1 |
| Lake Oahe\|SD | OUTLINE | - | 0 | 5 |
| Lake Poinsett\|SD | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Sharpe\|SD | OUTLINE | - | 0 | 3 |
| Lake Thompson\|SD | OUTLINE | 06478530:00065 STAG DAILY ENDED | 0 | 0 |
| Lewis and Clark Lake\|SD | OUTLINE | - | 0 | 1 |
| Pactola Reservoir\|SD | OUTLINE | 06411000:62614 ELEV SUB_DAILY ACTIVE | 1 | 0 |
| Sheridan Lake\|SD | OUTLINE | NONE_FOUND | 0 | 0 |
| Waubay Lake\|SD | OUTLINE | NONE_FOUND | 0 | 0 |
| Boone Lake\|TN | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Center Hill Lake\|TN | OUTLINE | NONE_FOUND | 0 | 0 |
| Cherokee Lake\|TN | OUTLINE | - | 0 | 1 |
| Chickamauga Lake\|TN | OUTLINE | NONE_FOUND | 0 | 0 |
| Dale Hollow Lake\|TN | OUTLINE | NONE_FOUND | 0 | 0 |
| Douglas Lake\|TN | OUTLINE | NONE_FOUND | 0 | 0 |
| Fort Loudoun Lake\|TN | OUTLINE | NONE_FOUND | 0 | 0 |
| Fort Patrick Henry Lake\|TN | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Great Falls Lake\|TN | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Kentucky Lake\|TN | OUTLINE | - | 0 | 4 |
| Melton Hill Lake\|TN | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Nickajack Lake\|TN | OUTLINE | NONE_FOUND | 0 | 0 |
| Normandy Lake\|TN | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Norris Lake\|TN | OUTLINE | NONE_FOUND | 0 | 0 |
| Old Hickory Lake\|TN | OUTLINE | - | 0 | 1 |
| Percy Priest Lake\|TN | OUTLINE | NONE_FOUND | 0 | 0 |
| Pickwick Lake\|TN | OUTLINE | - | 1 | 2 |
| Reelfoot Lake\|TN | OUTLINE | NONE_FOUND | 0 | 0 |
| Tellico Lake\|TN | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Tims Ford Lake\|TN | OUTLINE | NONE_FOUND | 0 | 0 |
| Watauga Lake\|TN | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Watts Bar Lake\|TN | OUTLINE | NONE_FOUND | 0 | 0 |
| Amistad Reservoir\|TX | OUTLINE | NONE_FOUND | 0 | 0 |
| Belton Lake\|TX | POINT_ONLY | - | 0 | 1 |
| Caddo Lake\|TX | OUTLINE | - | 1 | 0 |
| Canyon Lake\|TX | OUTLINE | 08167700:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Cedar Creek Reservoir\|TX | OUTLINE | 08063010:62614 ELEV SUB_DAILY ACTIVE | 2 | 0 |
| Choke Canyon Reservoir\|TX | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Falcon Lake\|TX | OUTLINE | NONE_FOUND | 0 | 0 |
| Grapevine Lake\|TX | POINT_ONLY | - | 0 | 6 |
| Lake Buchanan\|TX | OUTLINE | 08148000:00062 ELEV SUB_DAILY ACTIVE; 08148000:62615 ELEV SUB_DAILY ACTIVE | 2 | 1 |
| Lake Conroe\|TX | OUTLINE | 08067600:62614 ELEV SUB_DAILY ACTIVE | 9 | 0 |
| Lake Fork Reservoir\|TX | OUTLINE | 08018800:62614 ELEV SUB_DAILY ACTIVE | 12 | 0 |
| Lake Livingston\|TX | OUTLINE | 08066190:62614 ELEV SUB_DAILY ACTIVE | 11 | 6 |
| Lake Palestine\|TX | POINT_ONLY | - | 0 | 2 |
| Lake Somerville\|TX | POINT_ONLY | - | 0 | 1 |
| Lake Tawakoni\|TX | OUTLINE | 08017400:62614 ELEV SUB_DAILY ACTIVE | 11 | 1 |
| Lake Texoma\|TX | OUTLINE | 07331455:00065 STAG SUB_DAILY ACTIVE | 19 | 0 |
| Lake Travis\|TX | OUTLINE | 08154500:00062 ELEV SUB_DAILY ACTIVE; 08154500:00065 STAG DAILY ENDED; 08154500:62615 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Lavon Lake\|TX | POINT_ONLY | - | 0 | 4 |
| Lewisville Lake\|TX | POINT_ONLY | - | 0 | 6 |
| Possum Kingdom Lake\|TX | OUTLINE | 08088440:62614 ELEV SUB_DAILY ACTIVE; 08088500:62614 ELEV SUB_DAILY ACTIVE; 08088435:62614 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Ray Hubbard Lake\|TX | POINT_ONLY | - | 0 | 5 |
| Richland-Chambers Reservoir\|TX | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Sam Rayburn Reservoir\|TX | OUTLINE | 08039300:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Toledo Bend Reservoir\|TX | OUTLINE | 312914093422701:62615 ELEV SUB_DAILY ACTIVE; 08025350:62614 ELEV SUB_DAILY ACTIVE | 0 | 2 |
| Bear Lake\|UT | OUTLINE | 10055000:00062 ELEV SUB_DAILY ACTIVE; 10055000:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Deer Creek Reservoir\|UT | OUTLINE | NONE_FOUND | 0 | 0 |
| Fish Lake\|UT | OUTLINE | NONE_FOUND | 0 | 0 |
| Flaming Gorge Reservoir\|UT | OUTLINE | - | 0 | 3 |
| Great Salt Lake\|UT | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Jordanelle Reservoir\|UT | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Powell\|UT | OUTLINE | 09379900:62614 ELEV SUB_DAILY ACTIVE; 09379900:62615 ELEV SUB_DAILY ACTIVE | 0 | 2 |
| Pineview Reservoir\|UT | OUTLINE | NONE_FOUND | 0 | 0 |
| Sevier Lake\|UT | OUTLINE | NONE_FOUND | 0 | 0 |
| Starvation Reservoir\|UT | OUTLINE | NONE_FOUND | 0 | 0 |
| Strawberry Reservoir\|UT | OUTLINE | NONE_FOUND | 0 | 0 |
| Utah Lake\|UT | OUTLINE | NONE_FOUND | 0 | 0 |
| Willard Bay Reservoir\|UT | OUTLINE | NONE_FOUND | 0 | 0 |
| Chickahominy Lake\|VA | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Claytor Lake\|VA | OUTLINE | NONE_FOUND | 0 | 0 |
| Douthat Lake\|VA | OUTLINE | NONE_FOUND | 0 | 0 |
| Flannagan Reservoir\|VA | OUTLINE | NONE_FOUND | 0 | 0 |
| Kerr Reservoir (Buggs Island)\|VA | OUTLINE | 02079490:62614 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Lake Anna\|VA | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Chesdin\|VA | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Gaston\|VA | OUTLINE | - | 0 | 2 |
| Lake Moomaw\|VA | OUTLINE | NONE_FOUND | 0 | 0 |
| Philpott Lake\|VA | OUTLINE | 02071900:62614 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Smith Mountain Lake\|VA | OUTLINE | NONE_FOUND | 0 | 0 |
| South Holston Lake\|VA | OUTLINE | NONE_FOUND | 0 | 0 |
| Caspian Lake\|VT | OUTLINE | NONE_FOUND | 0 | 0 |
| Crystal Lake\|VT | OUTLINE | NONE_FOUND | 0 | 0 |
| Harriman Reservoir (Whitingham)\|VT | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Bomoseen\|VT | OUTLINE | 04279490:62614 ELEV DAILY ENDED | 0 | 0 |
| Lake Carmi\|VT | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Champlain\|VT | OUTLINE | 04294620:62615 ELEV SUB_DAILY ENDED; 04294413:62614 ELEV SUB_DAILY ACTIVE; 04294413:62615 ELEV SUB_DAILY ACTIVE; 04294500:62614 ELEV SUB_DAILY ACTIVE; 04294500:62615 ELEV SUB_DAILY ACTIVE; 04279085:62614 ELEV SUB_DAILY ACTIVE; 04279085:62615 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Lake Dunmore\|VT | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Memphremagog\|VT | OUTLINE | 04295500:62614 ELEV SUB_DAILY ACTIVE; 04295500:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Seymour\|VT | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake St. Catherine\|VT | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Willoughby\|VT | OUTLINE | NONE_FOUND | 0 | 0 |
| Somerset Reservoir\|VT | OUTLINE | NONE_FOUND | 0 | 0 |
| Banks Lake\|WA | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Chelan\|WA | OUTLINE | 12452000:00062 ELEV SUB_DAILY ACTIVE; 12451200:00062 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Lake Crescent\|WA | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Cushman\|WA | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Quinault\|WA | OUTLINE | 12039490:00065 STAG SUB_DAILY ACTIVE; 12039490:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Roosevelt (FDR)\|WA | OUTLINE | 12436000:62614 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| Lake Sammamish\|WA | OUTLINE | 12122000:00065 STAG DAILY ENDED; 12122000:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Union\|WA | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Washington\|WA | OUTLINE | NONE_FOUND | 0 | 0 |
| Moses Lake\|WA | OUTLINE | 12471000:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Potholes Reservoir\|WA | OUTLINE | NONE_FOUND | 0 | 0 |
| Riffe Lake\|WA | OUTLINE | 14234800:62614 ELEV DAILY ACTIVE | 0 | 0 |
| Ross Lake\|WA | OUTLINE | 12175000:00065 STAG SUB_DAILY ACTIVE | 1 | 0 |
| Big Green Lake\|WI | OUTLINE | 434928088553601:00065 STAG DAILY ENDED; 434840089000001:00065 STAG SUB_DAILY ACTIVE | 2 | 0 |
| Castle Rock Lake\|WI | OUTLINE | NONE_FOUND | 0 | 0 |
| Chippewa Flowage\|WI | OUTLINE | NONE_FOUND | 0 | 0 |
| Green Bay\|WI | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Lac Courte Oreilles\|WI | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Geneva\|WI | OUTLINE | 423525088260400:00065 STAG SUB_DAILY ACTIVE; 423525088260400:62615 ELEV SUB_DAILY ACTIVE | 5 | 1 |
| Lake Mendota\|WI | OUTLINE | 05428000:00065 STAG SUB_DAILY ACTIVE; 05428000:62614 ELEV SUB_DAILY ACTIVE; 05428000:62615 ELEV SUB_DAILY ACTIVE | 1 | 0 |
| Lake Michigan\|WI | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Lake Monona\|WI | OUTLINE | 05429000:00065 STAG SUB_DAILY ACTIVE; 05429000:62614 ELEV SUB_DAILY ACTIVE; 05429000:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Petenwell\|WI | OUTLINE | NONE_FOUND | 0 | 0 |
| Lake Superior\|WI | POINT_ONLY | NONE_FOUND | 0 | 0 |
| Lake Winnebago\|WI | OUTLINE | 04084255:00065 STAG SUB_DAILY ACTIVE; 04084255:62615 ELEV SUB_DAILY ACTIVE; 04082500:00065 STAG SUB_DAILY ACTIVE; 04082500:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Lake Wisconsin\|WI | OUTLINE | 431952089422402:00065 STAG SUB_DAILY ENDED; 431952089422402:62615 ELEV SUB_DAILY ENDED; 432146089413702:00065 STAG SUB_DAILY ENDED; 432146089413702:63160 ELEV SUB_DAILY ENDED; 432102089413102:00065 STAG SUB_DAILY ENDED; 432102089413102:63160 ELEV SUB_DAILY ENDED | 0 | 0 |
| Beech Fork Lake\|WV | OUTLINE | NONE_FOUND | 0 | 0 |
| Bluestone Lake\|WV | OUTLINE | 03179800:62614 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Burnsville Lake\|WV | OUTLINE | - | 0 | 1 |
| Cheat Lake\|WV | OUTLINE | 03071590:62614 ELEV SUB_DAILY ACTIVE | 0 | 1 |
| East Lynn Lake\|WV | OUTLINE | NONE_FOUND | 0 | 0 |
| Mount Storm Lake\|WV | OUTLINE | NONE_FOUND | 0 | 0 |
| R.D. Bailey Lake\|WV | OUTLINE | NONE_FOUND | 0 | 0 |
| Stonewall Jackson Lake\|WV | OUTLINE | 03057900:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Summersville Lake\|WV | OUTLINE | NONE_FOUND | 0 | 0 |
| Sutton Lake\|WV | OUTLINE | NONE_FOUND | 0 | 0 |
| Tygart Lake\|WV | OUTLINE | 03055500:62615 ELEV SUB_DAILY ACTIVE | 0 | 0 |
| Alcova Reservoir\|WY | OUTLINE | NONE_FOUND | 0 | 0 |
| Bighorn Lake\|WY | OUTLINE | - | 0 | 1 |
| Boysen Reservoir\|WY | OUTLINE | NONE_FOUND | 0 | 0 |
| Buffalo Bill Reservoir\|WY | OUTLINE | NONE_FOUND | 0 | 0 |
| Flaming Gorge Reservoir\|WY | OUTLINE | - | 0 | 3 |
| Fontenelle Reservoir\|WY | OUTLINE | NONE_FOUND | 0 | 0 |
| Glendo Reservoir\|WY | OUTLINE | NONE_FOUND | 0 | 0 |
| Jackson Lake\|WY | OUTLINE | 13010500:00062 ELEV SUB_DAILY ACTIVE; 13010500:00065 STAG DAILY ENDED | 0 | 1 |
| Jenny Lake\|WY | OUTLINE | NONE_FOUND | 0 | 0 |
| Keyhole Reservoir\|WY | OUTLINE | NONE_FOUND | 0 | 0 |
| Pathfinder Reservoir\|WY | OUTLINE | NONE_FOUND | 0 | 0 |
| Seminoe Reservoir\|WY | OUTLINE | NONE_FOUND | 0 | 0 |
| Yellowstone Lake\|WY | OUTLINE | NONE_FOUND | 0 | 0 |
