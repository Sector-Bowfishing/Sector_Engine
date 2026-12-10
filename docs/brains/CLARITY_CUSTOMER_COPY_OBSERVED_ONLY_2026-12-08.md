# Clarity customer copy: observed only (recommendation, 2026-12-08)

Standards: Rehtac Cortex 3.1.6 @ a785035, pack sector/engine

**Status: implemented in #280 (Michael approved in chat 2026-12-08, "yes to all").** The sections "What is published today" and the status table below describe the behavior BEFORE that change, kept as the record of what was decided.

## What is published today
- The Publisher writes `customer/lakes/{k}/clarity` (`publisher_live/customer_clarity.py`, schema `sector-customer-clarity-v1`) when the switch `PUBLISHER_CUSTOMER_CLARITY=1` is on (switched on with the Dec 1 Publisher deploy at d7197fb3).
- Gate 4 maps the Water Clarity Brain's state to a status:

| Brain state (`stateType` → `kind`, `basis`) | What it is | Copy status today |
|---|---|---|
| `GAUGE_OBSERVED` → `observed`, `OBSERVATION` | a USGS turbidity gauge reading converted to Secchi feet (`secchi-power-v1`) | **AVAILABLE** |
| `RAINFALL_MODELED` → `modeled`, `MODEL` | the rain-decay model (`rain-decay-v0`) | **ESTIMATE** |
| `FALLBACK_NEUTRAL` → `modeled`, `FALLBACK` | no rain data, neutral value | no copy (`NO_SOURCE`) |
| `UNAVAILABLE` | nothing | no copy |

- Guntersville and Hartwell have no turbidity gauge, so their states are `RAINFALL_MODELED`. That is why their copies were **ESTIMATE with low confidence** on Dec 1.
- Who reads the copy:
  - `GET /lakes/ready` maps ESTIMATE to a clarity layer labelled `ESTIMATE` (`LakesReadyAPI.swift`), so the lake is listed with a modeled clarity value.
  - The `/conditions` clarity tile serves **only AVAILABLE** (`ConditionsTileWiring.status`), so it already ignores ESTIMATE.

## The rule to apply
Michael's rule is real values only, no estimates. It was applied to Water Temp on 2026-11-29 (#270, `customer_water_temp.py`, "Observed only"). Clarity should follow it the same way.

## Exact change (one PR, about 10 lines plus tests)
In `jobs/brain_platform/sector_brain_platform/publisher_live/customer_clarity.py`, `copy_for`, gate 4:

```python
    kind, basis = state.get("kind"), state.get("basis")
    if not (kind == "observed" and basis == "OBSERVATION"):
        return None, "NOT_OBSERVED"          # observed only (owner rule): modeled, fallback and unavailable get no copy
    status = "AVAILABLE"
```

- Update the module docstring's gate 4 to match, with the same "Observed only" paragraph as `customer_water_temp.py`.
- No schema change. The writer then emits only AVAILABLE or UNKNOWN; `ESTIMATE` stays in the schema vocabulary, unused.
- A stored ESTIMATE copy is withdrawn **once** with an UNKNOWN copy by the existing `customer_copies.plan_lakes` rule, exactly as the Water Temp ESTIMATE copies were.
- Tests:
  - `test_customer_conditions_copies.py:101-103`: Guntersville becomes `NOT_OBSERVED` with no copy.
  - Add a withdrawal test for a stored ESTIMATE copy, like `test_customer_lane.py:115`.

## Effect
- **Guntersville and Hartwell: the clarity copy becomes UNKNOWN.** No clarity value is shown for them.
  - In `/lakes/ready` their clarity layer disappears. A lake with no other ready layer (Water Temp AVAILABLE, or a validated level) drops out of the list until it has a real value.
  - The `/conditions` tile is unchanged (it never served ESTIMATE). The score is unchanged.
- **Gauge lakes keep AVAILABLE.** Their values are unchanged.
- It takes effect at the next Publisher deploy. That is blocked while the scheduler is paused and the ops gate is red.
- **Reversible:** revert the PR, or switch `PUBLISHER_CUSTOMER_CLARITY` off (that withdraws every clarity copy, gauge lakes included).

## Decisions for Michael
1. **Apply observed-only to Clarity?** Recommendation: **yes**, as written above. It matches Water Temp and the rule.
2. **Does a gauge-derived clarity count as real?** `GAUGE_OBSERVED` is a measured turbidity converted to Secchi feet by a fitted curve, not a Secchi reading. Recommendation: **yes, keep it AVAILABLE**. It rests on a live in-lake measurement, the same standard Water Temp's lake sensors meet. If not, the switch should simply be turned off.
3. **Related, not part of this change:** the Lake level copy also writes ESTIMATE for nearby-gauge proxies (`customer_lake_level.py`, trend only). The same rule would make those UNKNOWN too. It needs its own decision.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
