# Session record: conditions baseline, 2027-01-01 (Sector_Ops #53, step 1)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine. Branch: `cortex/conditions-baseline-2027-01-01`, from main `20ef55b7`. Run by the Mac mini helper (scheduled session).

## Scope
Step 1 of the owner request of 2026-12-29 on Sector_Ops #53 (comment 8196290103): save today's `/conditions` answers with `tools/conditions_golden/capture.py` at its 17 points. Step 2's 7-day comparison starts from these. Read-only against production. No code, switch, score or deploy changed.

## Done
- Captured all 17 points from 2027-01-01T08:10:16Z to 08:11:12Z. Every response met the phone contract. Serving revision in the responses: `sector-engine-00112-qir`, score version `conditions-score-v1`.
- Redacted copies: `verification/fixtures/phone-contract/2027-01-01/`.
- Unredacted bodies: private research home, `shared/conditions-golden/2027-01-01/` (17 files, 779,467 bytes, `sha256-tree-v1` 7e14588b906d7a45be875e01c57b31752c7342e0c7c22c1f9fbcab495b111d94).

## Findings (2026-11-06 capture against this one)
| Field | Blank 2026-11-06 | Blank 2027-01-01 |
|---|---|---|
| `water` | 4 of 17 | 0 |
| `discharge` | 5 | 0 |
| `clarityGauges` | 4 | 0 |
| `generation` | 7 | 7 |
| `alerts` | 15 | 16 |
| `clarityRain` | 0 | **17** |

1. **`clarityRain` is missing at every point.** It is optional in the contract, so the capture still passes.
   - In the code, the Engine leaves it out when its 14-day rain request fails or returns no usable days (`Sources/SectorEngine/Fetchers/MrmsPrecipService.swift`), or when the whole rain fetch passes its 8-second deadline (`ConditionsSnapshot.swift`). By design, clarity estimates that come from rain then use an Open-Meteo 48-hour point total. That was 15 of the 17 points; Lanier and Memphis used a gauge.
   - **Likely cause, not confirmed:** on 2027-01-01 that request spans two calendar years. `docs/cortex/sessions/2026-12-22-conditions-longer-history.md` lists "whether IEMRE multiday accepts ranges across Jan 1" as unchecked. This session did not query the rain source or read the production logs, so an outage or a timeout is not ruled out.
   - If that is the cause, the 14-day request stops crossing the year on 2027-01-14 (Central time), and the field would return. The separate request for the chart's older days would then cross it from 2027-01-15 through 2027-02-24, leaving `clarityRain.daily` at about 14 days instead of 56.
2. **Alerts are thinly covered.** Only Havasu had any (2), so this baseline says little about alert ids.
3. **Generation windows:** seven points returned at least one (Chickamauga, Guntersville, Lake Martin, Norfork, Pickwick, Table Rock, Wheeler). Hartwell, Lanier and Memphis returned a `generation` object with no windows.

## Verification
- `pytest verification`: 53 passed, 3 skipped. `pytest tools/architecture`: 197 passed. `pytest tools/research`: 1333 passed.
- `swift test --filter PhoneContractTests`: **did not run** on the Mac mini. Its Command Line Tools have no XCTest. The `swift-tests` workflow covers these fixtures.
- Redaction: every string in the new files is `<redacted>`, an ISO date, or on the `KEEP` list (`test_goldens_carry_no_free_text`).
- Cortex `ops-check`: 0 findings. `data-check`: existing findings only; this change adds no code or paths.

## Decisions for the owner
- Whether to fix the rain request (a code change, then an Engine deploy).
- Whether to capture again once `clarityRain` is back. Without a fix, a capture before 2027-02-25 may have a short `clarityRain.daily`. Until then, step 2 has no baseline for that field.
