# Session record: Lake agency and operator feed census, 2026-12-16

Standards: Rehtac Cortex 3.1.6 @ a785035 (clean), pack sector/engine

Owner request (chat, 2026-12-16): "Same approval and limits. Do the same for Reclamation RISE, NWS, state agencies, TVA, and any other
operator or agency feed that publishes lake levels. Output a table and a draft PR." "Same" is the parallel USGS sessions' brief under
Owner approval (Michael, 2026-12-16), Sector_Ops #51 comment 7787510262: all lakes, no cap; public, no-permission, read-only sources;
Mac mini compute; evidence, pre-registrations written before any data is read, and draft PRs. Not approved: customer-visible changes,
score/rubric/validation-status changes, accepting bindings, rules/IAM/spend/cloud jobs, deleting anything, anything on the MacBook Pro.

**Machine:** Mac mini (Mac16,10). Worktree `~/Desktop/Development/Worktrees/Sector_Engine/lake-agency-feeds-2026-12-16`, branch
`research/lake-agency-feeds-2026-12-16` from `origin/main` `53e5b225`, registered ACTIVE in the machine-local worktree registry.

**Rules followed:** GET only; no level value read for validation (NWPS values dropped at parse, the body never written); no binding,
accepted list, generated bindings, knowledge release, score, rubric, validation status, flag, tile or live setting changed; TVA and RISE
never contacted (robots); nothing deleted; Cortex not modified.

## Scope

Every directory lake (648). Families: NWS (NWPS gauge list + HADS DCP owners), NOAA CO-OPS (Great Lakes), TVA and Reclamation RISE
(operator-feed rows only, never contacted), and 170 state, utility, authority, district, city, tribal and other-federal sources (desk
survey: robots.txt, terms, endpoint, origin). USGS and CWMS stay with LGC-2026-12-01.1 and the parallel USGS sessions.

## Plan and changes

| Commit | What |
|---|---|
| `bc24d76d` | LAF-2026-12-16.1 rules + sha256 sidecar, committed alone (22:31Z) before the tool and any request |
| `60da57dd` | `tools/research/lake_agency_feeds.py` + 64 offline tests |
| `8e0e349c` | Run 1 of .1 (23:15:25Z–23:18:26Z): table, sha256 `96be184b…`, summary, desk `SOURCES.md`; kept as run |
| `0d47b134` | LAF-2026-12-16.2 rules + sidecar, committed alone (23:20:57Z), superseding .1 only in the HADS owner rule |
| `11d8cddc` | Tool reads .2 (`--rules-id`), .1 stays reproducible; 82 offline tests |
| (this PR) | Run 1 of .2: table, sha256, summary; README results; this record; CORTEX_GAPS CG-3.1-32/33 |

## Findings

- **Run 1 of .1 failed its HADS step by its own rule.** HADS owner values are 6-character agency codes (`USGS01`, `CESWT1`, `TENNVA`,
  `BURPNW`, …); only the USGS ones matched the .1 word vocabulary (48% < 80%), so HADS was CATALOG_UNUSABLE and every one of the 706 NWS
  rows had origin UNKNOWN. The run was kept and committed unchanged (noRelaxation), then one diagnostic read of the HADS definitions
  (metadata only, sha256 `79e66a9a…`, kept in the research folder `agency-feeds/LAF-2026-12-16.1/hads-probe/`) showed the code format,
  and .2 was registered with an owner-code rule before .2 made any request. The .2 rule was dry-checked offline against the probe file
  (PARSED, owner field 2) before its run; that check reads no level value.
- **Run 1 of .2** (23:50:42Z–23:53:51Z, 599 requests, no errors; table sha256
  `a29f7dd510a7d8cc0c74b592453cfcb0c88ce4837156144431d8a9259fabc109`): HADS PARSED (owner field 2, no ambiguous id). 301 lakes have an
  active NWS lake-level gauge in or on the lake; of their active lake-level rows 247 are NOT_INDEPENDENT (operator or bound series),
  32 COPY_OF_USGS, 37 UNCERTAIN, 5 NO_OPERATOR_FEED and 13 INDEPENDENT_AGENCY (11 lakes). A hand reading (not a rule) finds 4 of the 13
  are the neighbouring reservoir's pool caught by the 1.5 km shore buffer (Gaston/Kerr, Taneycomo/Table Rock, Ozarks/Truman, Lucky
  Peak/Arrowrock), 1 needs hand review (Arbuckles, no outline): about 7 lakes have a credible independent agency gauge
  (superseded: at most 5, see the independent review at the end).
- Against .1 the .2 table differs only in NWS `origin`, `originEvidence`, `independence` and catalog time stamps; desk, TVA, RISE,
  CO-OPS and NONE rows are byte-identical.
- Desk survey (170 sources): USABLE only TWDB (aggregator), Colorado CDSS, USBR LC accumweb, CA DWR SWP, ECCC Datamart; 53 HOLD,
  24 FORBIDDEN, the rest no feed. TVA (27 lakes) and RISE (73 lakes) appear as operator-feed rows only, never contacted.

## Standing checks

| Check | Result |
|---|---|
| Session briefing | Cortex 3.1.6 @ a785035 clean; 28 navigation drift items (pre-existing, not touched) |
| `lake-audit` | P1/P2 gaps listed; unchanged by this work (no binding touched) |
| `research-check --repo` | 85 findings, all pre-existing; none in this change's files |
| `data-check` | 2 new UNREGISTERED_PATH hits: the Lake Registry GCS object paths in `lake_agency_feeds.py` and its test. They are public GCS object URLs read through the LGC fetcher, not Firebase paths; false positives |
| `mission-audit --brain lake-brain` | 0 findings |
| `rules-check`, `bundle-scan` | not applicable: no rules or bundle files changed |
| `research-check --closeout` | 0 findings (`closeouts/2026-12-16-lake-agency-feeds.md`) |
| `worktree-check` | this worktree KEEP_ACTIVE once committed (KEEP_DIRTY before); 19 REMOVABLE_MERGED worktrees of other sessions, not touched (removal is the owner's) |

## Verification

- `python -m pytest tools/research/tests/test_lake_agency_feeds.py`: 82 passed (synthetic data; one test reproduces run 1's HADS failure;
  a synthetic level value is asserted absent from every output). `test_lake_gauge_census.py`: 115 passed (LGC unchanged).
- `lake_agency_feeds.py verify` for .1 and .2: sidecar sha256 matches, registration commit precedes HEAD, rules unchanged since.

## Open items

- `curl` is denied by the project permission settings, so the desk-survey robots.txt and terms reads went through web-fetch agents and
  carry no response sha256; the census's own requests (NWPS, HADS, CO-OPS robots, Lake Registry) are logged with sha256 in
  `requests.jsonl`.
- CO-OPS: `tidesandcurrents.noaa.gov/robots.txt` answered HTTP 403, so the census treated CO-OPS as PROVIDER_DISABLED (15 Great Lakes rows).
- 53 HOLD sources whose terms are silent or ask for permission; 24 FORBIDDEN (robots or terms).

## Decisions required (Michael)

1. **Decided (Michael, session chat 2026-12-16): "Follow robots.txt".** The census already does: RISE (`Disallow: /rise/api`) is not
   read. Re-checked 2026-12-17 ~00:10Z from the Mac mini: `data.usbr.gov/robots.txt` 200 with `Disallow: /rise/api`;
   `www.tva.com/robots.txt` and `tva.com/robots.txt` HTTP 403 (any user agent); `api.tidesandcurrents.noaa.gov/robots.txt` HTTP 403.
   **Scope: research only; the live readers stay unchanged (decided 2026-12-18, Sector_Ops #51 comment 7829886722).** Permission
   requests go to Reclamation, TVA and NOAA CO-OPS, and the question is revisited in about 30 days. The live readers read all three hosts today (Lake Brain RISE fleet
   reader, TVA lake feed and CO-OPS reader; Generation Brain `rise.py` and `tva.py`; `jobs/hydrology-hourly`, `jobs/water-temp-tva-archive`;
   the Engine's `TVAGenerationService` and the tide `WaterLevelService`). Changing them removes customer-visible lake levels
   (73 USBR, 27 TVA, 15 Great Lakes lakes), so it is not done here without Michael's explicit go-ahead.
2. CO-OPS robots.txt 403: under the census's robots rule (`lake_gauge_census.Fetcher.robots_ok`: 401/403/429 = disallow all) CO-OPS
   stays disabled, consistent with decision 1. Note: RFC 9309 itself lets a crawler treat any 4xx as "no rules"; the repo's rule is
   the stricter reading.
3. HOLD sources that need a permission request (Northern Water, LCRA Hydromet, Denver Water, GRDA, SJRWMD and others in `SOURCES.md`).
4. Whether any INDEPENDENT_AGENCY lake-level gauge in the .2 table should enter the operator-truth protocol as a truth candidate (a
   separate pre-registration; nothing here changes a validation status).

## Cleanup

Worktree kept (holds the draft PR branch). Research folder items registered in the lake-brain manifest; closeout
`closeouts/2026-12-16-lake-agency-feeds.md`. Nothing deleted.

## Tested vs intended

Intended: one table of every non-USGS lake-level feed per lake, with identity and independence. Delivered: the .2 table (NWS rows with
HADS owners, desk rows, TVA/RISE/CO-OPS operator rows, NONE_FOUND rows), plus run 1 of .1 kept as a failed-step run.
Not done: no value read (by design); TVA, RISE and CO-OPS endpoints not contacted.

## Cortex gaps

CG-3.1-32 (owner allow-list vs robots.txt), CG-3.1-33 (format probe before registering a catalog parse rule).

## Next step

Owner decisions above; then a binding review or an operator-truth pre-registration that cites the .2 table by its sha256.

## Independent review, 2026-12-17 (approved-work runner, cloud session)

A separate agent reviewed `3a48ce7e`: no HIGH, 4 MEDIUM. Hashes, counts, pre-registration order and the RISE finding reproduced from the
repository. Table, rules and tool are unchanged. README corrected:
- credible independent lakes: at most 5, not about 7 (Dworshak and Wateree moved to hand review);
- `NONE_FOUND` (179), 301, 32 and the USABLE lake count (42, not 34) reworded; a "Limits" section added.

This supersedes the "about 7 lakes" line above.

Done at merge (2026-12-18, approved-work runner): CG-3.1-29 and CG-3.1-30 were also used, with other meanings, by #325 and #327
(and -29 by #324). This PR's gaps are now CG-3.1-32 and CG-3.1-33.
