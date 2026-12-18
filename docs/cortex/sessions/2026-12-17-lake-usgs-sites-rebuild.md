# USGS lake-level site inventory, v2 rebuild after review: Session Record

```text
Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine (repo pin a785035; the briefing reports the difference, noted only)
Repository: Sector-Bowfishing/Sector_Engine · Branch: cortex/lake-usgs-sites-2026-12-16 · Start commit: 07be2c36 · Date: 2026-12-17
```

**Machine:** Michael's Mac mini, hourly "Mac mini helper" scheduled session. Nothing ran on the MacBook Pro.

## 1. Scope
- **Request:** the review record `2026-12-17-review-lake-usgs-sites.md` (CHANGES NEEDED) and the approved-work runner's ask on Sector_Ops #51
  (7791834583) that the Mac mini rebuild the table. Authority: owner approval 7787510262 (all lakes; research and draft PRs only).
  The branch had been idle 3.6 h and no file in the research home had changed for 3 h, so the helper took it over (start note #51 7795859967).
- **Inputs:** the 2026-12-16 raw catalogs in the Lake research folder (`fetch-index.json` sha256 `62910138…0221`), unchanged. No request
  was sent to any data host. Before changing anything, a rebuild with the v1 code reproduced the v1 CSV hash `8779689e…5e12`.
- `origin/main` was merged into the branch (it brings `LGC.RobotsRules` from #329).

## 2. Review findings and what was done
| Review item | Change | Result in the v2 table |
|---|---|---|
| HIGH 1: "X LAKE AT OUTLET" classed NOT_ON_LAKE | `tail_cues`: "outlet" in the locator of a station whose subject is a lake does not count; "X LAKE OUTLET near Y" still does | Mullett 04129950, Priest 12393000, Bomoseen 04279490: ON_LAKE STRONG |
| HIGH 1: Houghton NONE_FOUND | a lake-type site whose subject names the lake is searched out to 5 km (`NAME_MATCH_FAR_M`) and is ON_LAKE_REVIEW; a stream-type site with a river/creek word not in the lake's name never qualifies by name | Houghton 442400084472801: ON_LAKE_REVIEW (published point 3.8 km off the outline, coordinate accuracy code M) |
| HIGH 1: add a bound-site check | `bound_site_check`: every USGS site the app binds that is not ON_LAKE, in the Markdown, `build-v2` JSON and summary | 2 listed: Houghton (above) and Columbus Lake MS 02441390 (Tombigbee River at Stennis Lock and Dam, a river gauge at the dam, REVIEW in v1 too) |
| HIGH 2: `independent` on the wrong sites | decided per site; a CWMS copy label is reported as "INFERENCE, not evidence" in `independence_reason`, only on USGS lake/elevation gauges with a continuous record; `independent` is no longer produced | Lanier 02334401 (river at Buford Dam): no inference; 02334400: inference. Kerr 02079490 has the same answer under NC and VA. West Point sample sites: no inference |
| MEDIUM 3: ON_LAKE false positives | `head_noun` (last water word of the subject; "dam" skipped); a stream-type site whose subject is not a pool is a stream; an inflow word makes a stream site an inflow and a lake-type site a review; "stilling basin" is a tail word; rio, arroyo, draw, wash are stream words; a reservoir named for a creek the lake's name lacks is another lake | Rough River 03318007, Big Green 04073468 and 040734605, Diamond 14312500, Flaming Gorge 09230300: NOT_ON_LAKE. Red Lake River 05074500, Cochiti 354316106162510, Kerr VA 02079241, Rend 05595765, Lanier 02334401: ON_LAKE_REVIEW |
| MEDIUM 4: discontinued records counted | new column `series_status` (ACTIVE: end date 2026-06-01 or later; else ENDED); summary states both | 282 lakes with an on-lake gauge, 243 with an active one; 235 strict ON_LAKE, 200 active |
| MEDIUM 5: NONE_FOUND overstated | point-only NONE_FOUND rows say "POINT-ONLY SEARCH"; summary key `lakesNoneFoundPointOnlySearch` | 340 NONE_FOUND, 46 of them point-only searches |
| MEDIUM 6: weaker robots matcher | `robots_allows` uses `LGC.RobotsRules`; the check judges a real query URL; 401/403/429 disallow | no effect on this run (robots.txt HTTP 404) |
| LOW | "51 states + DC" now "50 states + DC"; the REVIEW definition names "another lake"; apostrophes dropped in names (D'Arbonne = Darbonne) | Lake D'Arbonne 07366300 and 07366364: ON_LAKE |
| CI: files over 1 MB | CSV committed as `.csv.gz` (gzip: no name, mtime 0, OS byte 255), uncompressed sha256 recorded; the Markdown has the header, summary, bound-site check and one line per lake | 181,815 B and 55,392 B |

Relation changes v1 → v2 by (lake, site) pair (44): ON_LAKE→REVIEW 16, ON_LAKE→NOT_ON_LAKE 8, REVIEW→NOT_ON_LAKE 8, NOT_ON_LAKE→REVIEW 2,
new REVIEW 5, NOT_ON_LAKE→ON_LAKE 3, REVIEW→ON_LAKE 2. Each change was read against its station name before the final build.
Method changes after seeing output (RS-30): two, both in this run, re-run on the same inputs: (a) a lake-type site named as an inlet
goes to review rather than NOT_ON_LAKE (superseded for bracketed names in round 2: Keuka is ON_LAKE, and Cayuga is REVIEW
because its point is 1.5 km off the outline); (b) the 5 km search needs the lake name in the station's
subject, not its locator ("UNNAMED IMPOUNDMENT NR … DOVER" was matched to Silver Lake (Dover)).

### Second review round (independent agent, on b6793aa0 + 58786f03): CHANGES NEEDED (minor), all fixed
| Finding | Fix | Result |
|---|---|---|
| MEDIUM: the 5 km name search reached stream sites and same-name neighbours, with a wrong reason | far clause limited to lake-type sites; `subject()` also splits on ab/below/blw/bl/bel/in; a re-regulation (afterbay) lake is another lake | Hebgen 06037600 and Eleven Mile 06695000 back to NOT_ON_LAKE; Carters re-regulation lake 02382400 not listed for Carters |
| LOW: `creek_reservoir` misfired on "X C IN Y RES" | the creek word must sit directly before the reservoir word | Pomona 383935095343003 ON_LAKE |
| LOW: "X INLET (X LAKE)" downgraded | NWIS brackets name the water body measured: a bracket naming this lake keeps it ON_LAKE | Keuka 04232450 ON_LAKE |
| LOW: .gz hash differed by platform (zlib OS byte) | written with `GzipFile` (OS byte 255 everywhere) | tested |
| LOW: `app_binding_relation` is lake-wide | kept; the Markdown defines it as the lake's binding | — |

Fixing the creek-word rule re-admitted three v1 tributary gauges by name 300–1,500 m out ("UNNAMED TRIB … LAKE OAHE", "TROUT C A
SOUTH LAKE TAHOE", "UNNAMED TRIB TO SCITUATE RES"). The name rules now skip a stream-type site whose subject has a river or creek
word that is not in the lake's name. A first version also dropped two lake-type sites (Dannelly 02427505 "ALABAMA RIVER AT MILLERS
FERRY DAM", Champlain 04295000 "RICHELIEU R (LAKE CHAMPLAIN)"), so lake-type sites are exempt. Both are REVIEW as in v2.
Net change from the reviewed v2 to the final table: exactly the five rows named in the review round (Carters, Eleven Mile, Hebgen,
Keuka, Pomona).

## 3. Changes
| Correction | Class | Files | Commit |
|---|---|---|---|
| Rule fixes, bound-site check, `series_status`, robots reuse, gzip CSV, short Markdown | Safe (research tool, additive output) | `tools/research/usgs_lake_sites.py`, `tools/research/tests/test_usgs_lake_sites.py` | this branch |
| v2 table | Safe (requested research output) | `docs/brains/lake-usgs-sites/LAKE_USGS_SITES_2026-12-16.csv.gz` (replaces `.csv`), `.md` | this branch |
| Records | Safe | this record | this branch |

Not changed: no binding, reviewed set, score, rubric, validation status, Remote Config, live setting, Firebase or bucket write.
Schema is now `sector-lake-usgs-sites-v2` (one added column, `series_status`). #324 admitted the v1 CSV by its sha256, so it must re-admit v2.

## 4. Verification
| Check | Command | Result |
|---|---|---|
| Baseline reproduces v1 | v1 code, `build` into scratchpad | CSV sha256 `8779689e…5e12` (identical) |
| New tests fail on v1 code | the new test file against the v1 module | 25 failed, 33 passed (each new rule test fails on v1) |
| Tool tests | `python -m pytest tools/research/tests/test_usgs_lake_sites.py` | 58 passed |
| Research suite | `python -m pytest -q tools/research` | 1076 passed |
| Reproducibility | second `build` from the same `raw/` | identical `.csv.gz` bytes (sha256 `77c13cde…6a76`); uncompressed **`47c1231441d315a558b2bd2cac15febe542da032ee74a5f5ee05feca1afff56c`**, 2,660 rows |
| Large files | CI `foundation / architecture / verification` | see PR checks (the first push, b6793aa0, still carried the v1 CSV: a stash/pop had unstaged it; fixed in 58786f03) |
| `research-check --closeout` | `lake-brain/closeouts/2026-12-17-usgs-lake-sites-v2.md` | 0 findings |
| `research-check` (home) | — | 187 findings, all pre-existing, none for this item |

## 5. Open items
- Station remarks for the `unclear` rows (unchanged from v1).
- Hand review of the 229 ON_LAKE_REVIEW (lake, site) pairs; Houghton's published coordinates.
- Done at merge (2026-12-18, approved-work runner): the Cortex gap numbers CG-3.1-29/-30 were shared by #324, #325, #327 and #328. This PR's
  gaps are now CG-3.1-30 and CG-3.1-31; #328 takes -32/-33, #325 takes -34/-35, and #324 keeps -29.

## 6. Approvals
| # | Action | Granted / pending |
|---|---|---|
| 1 | Commit and push the branch, request an independent review, post on #51 | Granted: `CLAUDE.md` standing approvals 1, 2 and 7 |
| 2 | Merge #327 | Not done here: draft research PR; left for the runner or the owner |
