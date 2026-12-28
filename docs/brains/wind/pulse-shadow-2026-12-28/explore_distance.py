"""EXPLORATORY, run after WIND-SH-C3B failed; no pass mark. Is the miss distance, season, or a fault? Read-only.
usage: python explore_distance.py <wind-shadow folder> <out.json>   (from the repository root)"""
import datetime as dt, json, os, sys
import numpy as np
sys.path[:0] = [os.path.join(os.getcwd(), p) for p in ("tools/research", "tools/ops", "brains/wind/runtime", "jobs/brain_platform")]
import wind_shadow_own_time_skill as T
from sector_wind.brain.lakes import WIND_LAKE_IDS
from sector_wind.ingest import load_config
from sector_wind.interp import CutoutIndex, blend_wind
from sector_wind.store import LocalStore
from sector_wind.validate import parse_iso, skill
J, OUT = sys.argv[1:]; K = T.WPS.MPH_PER_MS
store, cfg, lake_of = LocalStore(J + "/archive"), load_config(), {v: k for k, v in WIND_LAKE_IDS.items()}
rep, d = {}, T.START - dt.timedelta(days=1)
while d <= T.START + dt.timedelta(days=8):
    for o in (store.get_json(f"metar/{d:%Y%m%d}.json.gz") or {}).get("observations", []):
        if o.get("speedMS") is not None: rep.setdefault(o["station"], []).append((parse_iso(o["validTime"]), float(o["speedMS"])))
    d += dt.timedelta(days=1)
idx, rows, gap = {}, [], []
for (lid, t), sealed in sorted(T.sealed(T.WPS.load_artifacts(J + "/seals"), lake_of).items()):
    lake = lake_of[lid]; a = store.get_json(f"rtma/{lake}/{t:%Y%m%d}/{t:%H%M}.json.gz")
    if not a: gap.append((lid, str(t))); continue
    if lake not in idx: g = store.get_json(a["grid"]); idx[lake] = CutoutIndex(g["cells"], g["lat"], g["lon"], g["nx"])
    for sid, s in cfg["stations"].items():
        if s["lake"] != lake: continue
        o = T.nearest(rep.get(sid, []), t); f = blend_wind(a["speedMS"], a["dirFromDeg"], idx[lake].weights(s["lat"], s["lon"]))[0]
        if o is not None and f is not None: rows.append((sid, sealed, f * K, o * K))
A = np.array([r[1:] for r in rows]); L, S, O = A.T
m = lambda e: {"maeMph": float(np.abs(e).mean()), "biasMph": float(e.mean()), "pairs": len(e)}
sk = skill(store, cfg, T.START, T.START + dt.timedelta(days=7))["allHours"]
out = {"label": "EXPLORATORY, after the failed check; no pass mark", "analysisFilesMissing": gap,
       "sealedAtLake_vs_station": m(L - O), "sameAnalysis_atStation_vs_station": m(S - O), "sealedAtLake_minus_sameAnalysisAtStation": m(L - S),
       "observedMeanMph": float(O.mean()), "observedCalmShare": float((O == 0).mean()), "observed15mphShare": float((O >= 15).mean()),
       "atStationExcludingCalm": m((S - O)[O > 0]), "atLakeExcludingCalm": m((L - O)[O > 0]),
       "perStation": {s: {"atLake": m((L - O)[[r[0] == s for r in rows]]), "atStation": m((S - O)[[r[0] == s for r in rows]])} for s in sorted({r[0] for r in rows})},
       "nbmForecastAtStation_thisWeek": {str(k): {"maeMph": v["mae"] * K, "biasMph": v["bias"] * K, "pairs": v["n"]} for k, v in sk.items() if v.get("n")}}
json.dump(out, open(OUT, "w"), indent=1, sort_keys=True); print(json.dumps(out, indent=1))
