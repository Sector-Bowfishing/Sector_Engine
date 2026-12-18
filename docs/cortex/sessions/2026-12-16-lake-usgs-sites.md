# USGS lake-level site inventory, all app lakes: Session Record

> **Superseded 2026-12-17 by `2026-12-17-lake-usgs-sites-rebuild.md`.** Do not use the v1 counts, independence labels or CSV sha256 below,
> including in the last line. This record is kept as written.

```text
Standards: Rehtac Cortex 3.1.6 @ a785035 (clean), pack sector/engine
Repository: Sector-Bowfishing/Sector_Engine · Branch: cortex/lake-usgs-sites-2026-12-16 · Start commit: 53e5b225 · Date: 2026-12-16
```

**Machine:** Michael's Mac mini (`Mac-Mini.local`, Mac16,10). Nothing ran on the MacBook Pro.

## 1. Scope
- **Request and mode:** an owner-approved research task (Sector_Ops #51, comment 7787510262, "Owner approval (Michael, 2026-12-16)"): for every lake in the app, with no cap, find USGS lake-level sites (reservoir elevation, lake stage, any USGS gauge on the lake). For each site, record identity evidence, datum, period of record and operator independence. Metadata only. Output: one CSV with a Markdown copy and its SHA-256, a draft PR, and a note on #51.
- **Pin:** the request named pin `ecaef70`; this repo's `CLAUDE.md` pins `a785035`. `ecaef70` is an older Cortex commit (3.1.2 maintenance merge). This session used the repo pin `a785035`, which the briefing reported clean.
- **Which session:** a second session ("Lake level USGS readings", branch `cortex/lake-usgs-level-inventory-2026-12-16`, method ULI-2026-12-16.1) had the same task. Michael chose this session in chat ("This session"). The other session stood down before its fetch. Its unpushed commits remain in its own registered worktree.
- **Inspected:** `brains/moon/runtime/knowledge/lakes-directory.json` (648 lakes, the projection of `Sources/SectorEngine/Support/LakeDirectory.swift`), the Lake bindings through `tools/research/lake_gauge_census.load_targets` (generated plus hand-written bindings, reviewed list), the census tool and its LGC-2026-12-01.1 rules and run-1 outputs, and the Lake research folder.
- **Not inspected / not accessible:** waterdata.usgs.gov station pages and help.waterdata.usgs.gov (HTTP 403 to this client, not worked around). The Water Data API items path (disallowed by robots.txt). Annual water-data reports (they contain values, which the task excludes).

## 2. Findings
| ID | Finding | Status | Evidence |
|---|---|---|---|
| F1 | 648 app lakes. 281 have an on-lake USGS gauge-grade series (ON_LAKE or ON_LAKE_REVIEW). 234 have one classed ON_LAKE: 182 with an elevation gauge, 205 with a sub-daily gauge. 26 have only field-visit or sample records. 341 have no on-lake site (NONE_FOUND rows say what was searched and give the nearest level site). | PASS (inventory produced) | `docs/brains/lake-usgs-sites/LAKE_USGS_SITES_2026-12-16.csv` sha256 `8779689e1355085c381e7f10be6c978437bc6c9f24928d2deaedaa995de65e12`; summary in the Markdown header |
| F2 | Operator independence: among lakes with an ON_LAKE gauge, 6 have an `independent` site (USGS-agency record; the app's operator-side CWMS series is labelled as a USGS copy); 229 are `unclear`; 0 are `not independent` (no on-lake series in the catalog is under an operating agency's code). The `unclear` calls need the station remarks, which could not be read. | PARTIAL | table columns `operator_independence`, `independence_reason`; `notes` in the research folder |
| F3 | api.waterdata.usgs.gov robots.txt disallows `/ogcapi/*/collections/*/items*` for every agent. Census run 1 recorded the host as "PARSED, no disallowed paths" because `urllib.robotparser` ignores `*`, and it sent about 9,700 items requests. This session's tool implements RFC 9309 and never contacts that host. This session sent 2 probe requests to that path before reading the rule; both are recorded in the research notes. | FAIL (census tool; pre-existing) | LGC-2026-12-01.1 `census-run-1/robots.json`, `requests.jsonl` (6,687 + 245 HTTP 429, 2,807 + 53 HTTP 200 to items paths); `tools/research/lake_gauge_census.py` `Fetcher.robots_ok` (fixed in #329); CG-3.1-30 |
| F4 | Census run 1 logged 120 WaterServices HTTP 404s as errors (`errorsByStage.usgs-site` 120) and fell back to the OGC API. WaterServices answers an empty box with HTTP 404 and "No sites found matching all criteria". The current census code already treats that answer as empty, so this is fixed since run 1. | PASS (fixed since run 1) | census-run-1 `census.summary.json`; `tools/research/lake_gauge_census.py:842` (`WATERSERVICES_EMPTY`) |
| F5 | The census LGC-2026-12-01.1 outputs (cache, census-run-1) are not registered in the Lake research manifest. This session reused its outline cache, verified file by file against census.json hashes. | FAIL (RS-02; pre-existing) | `lake-brain/manifest.json` has no item mentioning LGC-2026-12-01.1 |
| F6 | No USGS lake gauge exists on the TVA main-stem reservoirs or the Alabama Power lakes in the directory (Guntersville, Norris, Watts Bar, Fontana, Martin, Logan Martin: NONE_FOUND). This agrees with census run 1 (`tvaReservoirsUsgs` all empty). | PASS (observation) | CSV NONE_FOUND rows |

## 3. Plan and changes made
| Correction | Class | Finding IDs | Files | Commit |
|---|---|---|---|---|
| New metadata-only inventory tool. Its fetcher allows only `waterservices.usgs.gov/nwis/site/` with catalog or inventory output, so the value services cannot be reached; GET only; no redirects; rate limited; write-once responses; RFC 9309 robots check. Offline build. | Safe (additive research tool) | F1–F4 | `tools/research/usgs_lake_sites.py`, `tools/research/tests/test_usgs_lake_sites.py` | this branch |
| The table (CSV + Markdown) | Safe (requested research output) | F1, F2, F6 | `docs/brains/lake-usgs-sites/` | this branch |
| Records | Safe | all | this record, `docs/cortex/CORTEX_GAPS.md` (CG-3.1-30, CG-3.1-31) | this branch |

Not changed, as the task requires: no binding, reviewed set, score, rubric, validation status, Remote Config, live setting, Firebase or bucket write. The census tool's robots defect (F3) is recorded, not fixed here; the other session said it is fixing it in its ULI work.

Data class (SEC-01): the table holds public USGS metadata plus lake names and binding descriptions that are already public in this repo. It is PUBLIC and contains no private research data (RS-04).

## 3a. Standing checks
| Check | Component | Result | Evidence | Requirement IDs |
|---|---|---|---|---|
| `data-check --repo .` | Engine | 200 findings, 362 info. All pre-existing; this task adds no RTDB path. | command output at session start | FD-01, FD-02 |
| `research-check` (home) | research home | exit 4, 187 findings; none for this task's item | command output at close | RS-02, RS-08 |
| `research-check --repo .` | Engine | 85 findings; none in the files this task added | command output at close | BR-10, RS-06 |
| `research-check --closeout` | `lake-brain/closeouts/2026-12-16-usgs-lake-sites.md` | 0 findings | command output | RS-09, DEV-08 |
| `worktree-check` | Engine | 25 worktrees: KEEP_MAIN 1, KEEP_ACTIVE 1, KEEP_DIRTY 3, KEEP_UNIQUE 1 (the other session's unpushed ULI branch), REMOVABLE_MERGED 19 (unregistered: owner confirmation needed, DEV-04). None removed. This task created no worktree. | command output | DEV-01…DEV-04, RS-07 |
| `lake-audit --repo .` | Lake Brain | ran; capability dimensions unchanged by this task (no Lake code changed) | command output | LC-09, LC-10 |
| Security (SEC) | — | no trigger: no data path, reader, writer, rules, cache, fixture, consumer or deploy changed | — | SEC-01…SEC-13 |

## 4. Verification
| Check | Command | Result (actual) |
|---|---|---|
| New tests | `python -m pytest tools/research/tests/test_usgs_lake_sites.py` | 34 passed |
| Research tool suite (CI target) | `python -m pytest -q tools/research` | 948 passed, 49 skipped (final code) |
| Reproducibility | second `build` into the scratchpad from the same `raw/` | identical CSV sha256 `8779689e…5e12` |
| Control sites | the 6 USGS sites the app already binds | all ON_LAKE on their lakes: 03012520 Allegheny, 03179800 Bluestone, 02187010 Hartwell, 0234296910 Eufaula, 11450000 Clear Lake, 01483510 Garrisons |

## 5. Open items
### Current release blockers
None. This is internal research.
### Future capability improvements
- Read the station remarks (cooperator, "records furnished by …") for the `unclear` rows. This needs either a source the robots rules allow or the owner's guidance. The v3 operator-truth run (PR #324) consumes this table as t1.
- Hand review of the ON_LAKE_REVIEW rows (216 lake–site pairs).
- Fix F3 (wildcard robots matching) in `lake_gauge_census.py` (the other session reports it is doing this) and register the LGC-2026-12-01.1 outputs in the manifest (F5).

## 6. Decisions required and approvals
### Approvals (gated)
| # | Action | Target, effect, rollback, risk | Granted (scope) / pending |
|---|---|---|---|
| 1 | Push branch, open draft PR, post on #51 | Engine branch `cortex/lake-usgs-sites-2026-12-16` | Granted: the user's request in this session, plus `CLAUDE.md` standing approvals 1, 2 and 7 |
| 2 | Remove 19 unregistered REMOVABLE_MERGED worktrees | `git worktree remove` (no `--force`); branches kept | Granted by Michael in chat ("Yes, remove them"), 2026-12-16. Done. |

## 6a. Cleanup (worktrees and local data)
Closeout: `lake-brain/closeouts/2026-12-16-usgs-lake-sites.md` (0 findings). Manifest item `usgs-lake-sites-2026-12-16` (RECONSTRUCTABLE, 57 files, 420 MB, sha256-tree-v1 `43ef9778…c5c44b`) and task (DONE). Deleted: four DISPOSABLE intermediate builds written by this task. No worktree created. Removed, with the owner's confirmation (DEV-04): 19 unregistered worktrees that `worktree-check` rated REMOVABLE_MERGED (clean, HEAD in origin/main, no process). Each was rechecked first: no ignored files other than caches, nothing modified in the previous 2 hours. The removal used `git worktree remove` without `--force`, and their branches were kept. `Sector_Engine-wt-{cwms-yearly, freeze-1215, r7clock, run-1214, usgs-timeout, wind-r7, wind-r7b, wind-r8, wind-r9, wind-r10, wind-r11, wind-r12, wind-r12b, wt-v7, wt-v8, wtsat1-fit2, wtsat1-listfreeze, wtsat1-min10, wtsat1-recorder}`. `worktree-check` afterwards: 6 worktrees (KEEP_MAIN 1, KEEP_ACTIVE 3, KEEP_UNIQUE 1, KEEP_DIRTY 1), none removable.

## 7. Tested vs. intended
Tested: the fetch (51 states OK, 0 failed), the offline build, 34 unit tests, reproducibility, and the 6 control sites. Not tested: the identity of the ON_LAKE_REVIEW rows, and operator independence beyond what NWIS metadata and the app's bindings show. No value was read, and nothing in this table is validated.

## 8. Cortex gaps
CG-3.1-30 (robots.txt matching is unspecified; wildcard handling); CG-3.1-31 (concurrent sessions in one checkout).

## 9. Next step
The v3 operator-truth session ingests this CSV (by its sha256) as t1.
