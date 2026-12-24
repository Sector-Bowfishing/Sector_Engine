# 2026-12-23: NOAA weather for the Water Temp model, built switched off

Standards: Rehtac Cortex 3.2.0 @ 12f9635 (clean), pack sector/engine

**Why:** Open-Meteo is asked once per lake and its free tier is non-commercial. Michael chose free NOAA data (chat, 2026-12-22). WT-NOAA-AIR and WT-NOAA-FCST passed for the live model (Sector_Ops #51 comments 7961171820 and 8001525770).

**Added**
- `brains/water-temperature/runtime/noaa_weather.py`: one national download per field, one small file for the lakes. Nothing calls it.
- `NOAAWaterWeather.swift`: read only when `WATER_TEMP_NOAA_WEATHER_FILE` is set. A missing lake or an old file falls back to Open-Meteo.
- The runner names NOAA as the model's source when it was used. The approved knowledge file is unchanged.
- One new `package` symbol, `WaterTempModel.weatherSourceId`, pinned in `swift_package_surface.json`.

**Before it can be switched on**
1. A live trial of the feed (about 3.5 GB for the first 45 days, then roughly 0.5 GB a day; estimates).
2. Validate what the research did not cover: full-pool height for the elevation correction, the single-cycle gap fill, 12Z issues, night accuracy, winter ice.
3. Lakes whose time zone is not certain from the state and position keep Open-Meteo until they have a zone table.
4. Declare the NOAA providers in `brain.json` and the contract, correct the Open-Meteo entry in the runner's source records, and add ecCodes to the job's Python.
5. Michael's yes: it changes customer-visible values.

**Review round 1** (independent; no change to behaviour while switched off): the file now carries a fourth day ahead and Swift takes exactly the days Open-Meteo would return, else falls back; dropped connections are retried and counted; a damaged or short NOAA file is a gap in the history and never crashes the run; Eufaula / W.F. George (on the Alabama-Georgia line) stays on Open-Meteo. The feed can cover 580 of the 648 lakes in the current directory (reviewer's count).

**Still open:** two feed runs at once are safe (every temporary file has its own name) but both download; adding or moving a lake refetches the whole history; old state folders are not removed; `/conditions` would also read the file if the variable were set on the service, without naming the source.
