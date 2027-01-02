# Depth's own-curve release: built on the Mac mini (2027-01-02)

Standards: Rehtac Cortex 3.2.1 @ 74c334e (clean), pack sector/engine

**Result:** the candidate release is built. 17 lakes have a curve, and they are the same 17 the attempt-3 test scored. The other 14 are refused, each with a reason. It is kept in the research home, outside this repository. Nothing is packaged, approved, switched on or deployed, and no readiness box moves.

**Request:** the Mac mini item in the [next steps for Depth](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8301987657), under [Michael's request](https://github.com/Sector-Bowfishing/Sector_Ops/issues/51#issuecomment-8300623092).

| | |
|---|---|
| Release id | `depth-knowledge-own-curve-candidate-2027-01-02.1` |
| Release digest | `sha256:bf711858f1bf724fe62c1005f53b2a24b283341b2882761e9378141f5b6c96aa` |
| Built by | `brains/depth/research/tools/depth_research/own_curve_release.py` at `85b40987` |
| Built from | the images attempt 3 kept (image manifest sha256 `2f985484…`), with network access blocked |
| Approval | `NOT_RECORDED` |

## Lakes with a curve (17)

Allegheny PA, Arkabutla MS, Bay Springs MS, Berlin OH, Bowman-Haley ND, Canyon TX, Chatfield CO, Dale Hollow TN, DeGray AR, Fern Ridge OR, Harlan County NE, Buchanan TX, Lake Fork TX, Martin AL, Ouachita AR, Stockton MO, Tiber MT. None is a pilot lake.

## Lakes refused (14)

| Reason code | Lakes |
|---|---|
| `OWN_CURVE_SHORE_TOO_STEEP` | Canyon Ferry MT, Isabella CA, Jennings Randolph MD, Pend Oreille ID, Wanaque NJ |
| `OWN_CURVE_TOO_FEW_KNOWN_LEVELS` | Broken Bow OK, Kerr NC, Ashtabula ND, Travis TX, Raystown PA, Salamonie IN |
| `OWN_CURVE_TOO_FEW_POOL_IMAGES` | Center Hill TN, Cumberland KY |
| `OWN_CURVE_TOO_LITTLE_OPEN_WATER` | Great Sacandaga NY |

Four reasons differ from the main cause in the test record:

- **Jennings Randolph:** with every year's images it has enough known levels to reach the steepness rule, and fails that.
- **Broken Bow and Kerr:** the real cause is still too few good images at pool (1 and 2; 3 are needed). The builder reports this as too few known levels when the other images have passed, so its code is misleading here. The refusal itself is right.
- **Ashtabula:** the test record names its missing image at a test level. The release names its missing known levels (it has only pool and 1.5 ft).

## Settle these before adopting it

The builder applied the test's rules unchanged, so every lake here passed them. Refusing any of them would be a new rule made after seeing results.

**10 of the 17 curves depend on a single year.** Take away that year's images and the lake no longer gets a curve at all, under the same rules:

| Lake | Year whose removal leaves no curve |
|---|---|
| Allegheny PA | 2022, 2024 or 2025 |
| Arkabutla MS | 2020 |
| Bay Springs MS | 2019 (then too steep) |
| Berlin OH | 2023 |
| Bowman-Haley ND | 2018 |
| Buchanan TX | 2026 |
| Lake Fork TX | 2022 |
| Martin AL | 2018 |
| Ouachita AR | 2021 (then too steep) |
| Stockton MO | 2021 |

DeGray (without 2021) and Buchanan (without 2024) lose their 12 ft level, and Arkabutla (without 2018) its 6 ft level. This shows thin image records. It doesn't show that the curves are wrong.

Three lakes need a closer look:

- **Lake Martin AL:** the curve reads slightly wetter at 1.45 ft down than at pool (dry share -0.0049), which can't be right. `own_curve.check_curve` accepts a curve that dips like this. `zones.effective_zones` then clips the share to 0. Its test error was 1.50 ft, the worst of the 17.
- **Allegheny PA:** no known level between 1.98 and 11.66 ft, and only one image at 1.98 ft. Its test error was 1.22 ft, from one scored pair.
- **Arkabutla MS:** the dry share near 1.6 ft is 0.126 with every year's images and 0.339 without the 2018 ones, and the 6 ft level rests on one image. Its test error was low (0.19 ft on average over 3 pairs).

Where the test built a curve without the year being read, that curve differs from the release's by at most 0.03 of the pool surface at the same depth, apart from Arkabutla. That covers only the years the test left out. At Allegheny none of those years changed the curve.

## Checks run

- A second build was byte-identical. An independent reviewer's rebuild was too.
- Each image year was left out in turn at all 17 lakes (table above).
- Builder tests: 11 passed. Depth suite: 235 passed, 2 skipped.
- Offline dry runs through the real reader, with made-up lake levels from 1 ft above pool to 15 ft below: no errors and no negative share. At 8 ft below pool only the 8 lakes with a deeper known level give a dry share; at 15 ft none does. **Real lake levels were not used.**
- `research-check`: closeout 0 findings; the research home shows the same 320 older findings before and after. `worktree-check` was run and no worktree was created or removed.

This is not a new test. It adds no evidence that the method works, and Depth's validation status is unchanged.

**Changed here:** this record only. **Closeout** (in the research home): `depth/closeouts/2027-01-02-depth-own-curve-release-build.md`.

Contains modified Copernicus Sentinel data 2017–2026.
