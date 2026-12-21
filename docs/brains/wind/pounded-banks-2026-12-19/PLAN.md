# Wind: which banks are getting pounded? Pre-declared plan

Written 2026-12-19, before any lake was scored for it. Already seen: the two formulas compared at single points, and the
sheltered-bank study on the same outlines (`../shelter-robustness-2026-12-19/`). Research only; changes nothing live. Local commit, so
no public timestamp.

## What a bowfisher needs, and the physical lines used
| State | Waves at the bank | Why that line |
|---|---|---|
| CALM | under 1 in | surface close to flat |
| CHOPPY | 1 to 3 in | chop breaks up the view of the fish |
| POUNDED | 3 in or more | waves this size move the bottom in 1 ft of water at 0.09 m/s or more, the speed measured to stir fine sediment in Lake Constance (Hofmann et al. 2011) |
The 1 and 3 in lines are already class bounds in the frozen Brain. No measured line exists for "waves a bowfisher can't see through".

## Two wave formulas
- **Brain:** frozen CEM formula, unchanged.
- **Small-lake:** Ozeren & Wren 2009, fitted to waves measured on an Arkansas irrigation reservoir: uA = 0.71 U^1.23;
  gH/uA^2 = 0.0025 (gF/uA^2)^0.44. Taken from two later papers that print the same numbers, and it reproduces one paper's worked example
  (0.56 m, 2.11 s). The original was not read. Its fitted fetch range is short, so long fetch is extrapolation.

## Test
Same 584-lake method, bank sampling, 16 directions and error model as the sheltered study, 6 h steady wind. Speeds 8, 10, 12, 15, 20 mph.
- **POUNDED call:** both formulas give >= 3 in at the forecast wind, and still do with the wind G deg either way. G in {0, 6, 12, 21}.
- **CALM-ENOUGH call ("get out of the wind here"):** small-lake formula gives < 3 in at every direction within 21 deg (the guard band
  Michael approved today, now on the higher formula).
- Anything else gets no call.
- **Right** is judged with the true wind under EACH formula separately; the worse of the two counts.
- **Badly wrong:** called pounded but truly < 1 in; called calm-enough but truly >= 6 in.
- **Bar, at the normal night error (0.84 m/s) and the windy-hour error (1.96 m/s), under both formulas:** right >= 0.90, badly wrong <= 0.005,
  and right >= 0.80 on at least 90% of lakes that get such a call.
- **Choice of G:** on development lakes, the smallest G that meets the pounded bar. Split: sha256("WPB-2026-12-19|" + lakeId), last byte odd = held-out.
  Held-out lakes scored once. These outlines were used in the sheltered study, but no pounded number has been computed for any lake.
- **Also reported, no pass mark:** share of truly pounded banks that get the call; share of banks pounded by wind speed, under each formula.
- The expected share of the Brain's current sheltered calls that the small-lake formula puts at >= 3 in, at the forecast wind.
