# Session record: lake gauge census run 2, registration and ledger binding (nothing run)

Standards: the Cortex tooling was not available in this cloud session (`CORTEX_HOME` unset), so the repo `CLAUDE.md` (pin a785035) was followed and the pack files were not read. Date: 2026-12-18. Branch: `cortex/census-run-2-registration-2026-12-18`. Approved-work runner.

Approval: Owner approvals 2026-12-16 (Sector_Ops #51 comment 7787510262) and 2026-12-17 (comment 7823195955), which names section 9 of the Lake operator-truth v3b draft as the next step. This is its step 2.

## Done
- `LGC-2026-12-18.1.rules.json` (sha256 `62afe76ae11cf2ed93c18b97c4c547330055592b48405d4c5005f20962148ffc`): all 648 lakes, 3,000 requests per state. The verdict rules are run 1's word for word, and a test compares them, because run 1's result was already known.
- `lake_gauge_census_by_state.py`: `verify`, `anchor`, `controls`, `census`, `confirm-result` and `audit`, bound to the shared run ledger with the #51 trail. `run` refuses registered rules.
- `MINI_REQUEST_RUN2.md`: the steps for the Mac mini session.

## Choices made
- **The ledger's rules were kept, not loosened.** It treats a started run with no end as terminal, so the census is one long process that goes through the states in passes. A crash ends the rules id. The alternative, resuming one ledger attempt from several processes, would have weakened that guard.
- **The USGS OGC API is a never-host.** robots.txt disallows it, and about 9,700 of run 1's 12,000 requests went there. Without them a lake costs about 15 requests, so the whole census should need about 10,000.
- Only `DONE` states count as results, as the v3b draft requires.
- `protocol_run_ledger.py` is unchanged; `lake_gauge_census.py` flushes the text to post and reads the empty USGS answer correctly.

## Not verified here
No provider was contacted. Whether any CWMS office failed throughout run 1 is not recorded in this repo; if one did, no state could end `DONE`. The request makes the Mac mini check that before it anchors.

## Review
Independent review, round 1 (e51be28e): NOT CLEAN, 2 HIGH, 2 MEDIUM, 3 LOW. Fixed here: the unflushed `Run start:` text, the attempt cap that a 90-minute outage could use up (3 to 12), the controls instructions, the cross-state S7 mismatch, the stop warning and the late lock check.

**Open, and it blocks registration:** run 1's 120 WaterServices 404s happened with the "No sites found" check already in its code (checked at 200f03fe), so the real empty answer is probably not recognised. The body is not in this repo, and no guess was made. The Mac mini request's step 0 gets it. #327's F4 ("fixed since run 1") is wrong on this point.

Round 2 (945c535e): CLEAN apart from the open item, with 2 LOW wording notes, both applied in the next commit.

## Open item closed (2026-12-18, 04:31Z)
The Mac mini session fetched one of run 1's 404 addresses once: HTTP 404, `Content-Length: 0`. All 120 of run 1's were the same (#334 comment 7830229118). The tool and `usgsEmpty` now accept a 404 with no body, the test world answers that way, and the controls step checks one empty area, so a change at USGS stops the run before it counts. The instantaneous-values service is assumed to answer "nothing" either the same way or with an empty 200; that request never ran in run 1.

Round 3 (74d43f6a): CLEAN, 2 LOW. Both applied, and the controls now also send the two USGS requests run 1 never reached (time stamps, bound-site coordinates), so a lasting failure there stops the run before it counts.
