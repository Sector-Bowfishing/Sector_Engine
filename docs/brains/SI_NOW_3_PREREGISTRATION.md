# SI-NOW-3: historical replay of freshness labels, facts and abstention (pre-registration)

Registered 2026-12-27, before the code under test was run on any stored run.

**Question.** Does the fixed Sector Intelligence label every input correctly, state no stale fact, and abstain below 3 fresh inputs, on every stored production run?

**Code under test.** `brains/sector-intelligence/runtime` at commit `08be1b36`. **Comparison:** `e69f6ae0` (main before the fix).

**Data.** The 93 `sector-intelligence-central` runs stored by Pulse, run ids 1794942220974 (2026-11-17) to 1798390473960 (2026-12-27T16:54Z), and the stored Lake, Water Temp and Water Clarity artifacts they read. Read-only, offline.

**Harness.** `tools/si_now_3_replay.py`, sha256 `0408c3036d0a4ffef118657b6ba6c52550fddea2f8c223fe5a993bc3283abee5`. The oracle inside it is written from the Brain contracts and `CHARTER.json`, reads the specialist states rather than the fleet slots, and imports nothing from the code under test.

**Rebuild check (done before registration).** The old code on the rebuilt inputs reproduces what those runs published: 29,275 of 29,275 labels and fact lists. A first rebuild by run start time did not match (2,696 misses), because stored runs are published later; inputs are now identified by the timestamps each run recorded.

**Bar.** Zero misses in every check: input labels, evaluation inputs, abstention, facts stated only with 3 or more fresh inputs, no stale fact, no stale input used. Any miss is a FAIL. Every miss is reported. The harness is not changed after the first scored run; a correction would be a new, separately reported run.

**Known before registration.** The old code's label counts, the 45% stale-fact share and the approximate number of lakes with 3 fresh inputs had been seen while finding the bug, so this tests the fix on known history; it is not a blind test.

**What a pass does not show.**
- Nothing about fishing outcomes. That was tested on past years by SI-NOW-2 (2009-2022 catch: does not hold) and T0135 (2002-2025 electrofishing: conditions add 0.4%).
- Nothing before 2026-11-17, because no earlier state is stored.
- Inputs with no stored artifact are counted and left out. For the 5 pilots, Wind, Clarity before 2026-12-14 and early species presence are rebuilt from the values and times the run itself recorded.
- Other lakes are evaluated without Wind, which was not live.
