# Addendum 1 (written AFTER the main results; method change made after inspecting results, RS-30)

**Why.** The plan's selection step chose "no guard", because the current rule met the bar on development lakes by 0.0006. It then missed
the 0.95 mark on held-out lakes by 0.0003 (0.9497). So the plan tested no improvement. The held-out lakes have been scored only for the
current rule; no guard-band number has been computed or seen for them.

**New selection step, development lakes only:** right >= 0.98 and badly wrong <= 0.002, then the rule that keeps the most sheltered banks.
From the development table this is **G = 21 deg, S = 0 mph** (right 0.9833, badly wrong 0.00081, banks kept 0.864).

**Scored once on the held-out lakes. Supported only if all hold:**
1. plan bar B at the normal night error (MAE 0.84 m/s), AND
2. plan bar B at the windy-hour error (MAE 1.96 m/s), AND
3. right improves on the current rule by >= 0.02.

Nothing else changes. Whatever happens, no further rule is tried on these lakes.
