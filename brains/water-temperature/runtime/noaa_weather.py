#!/usr/bin/env python3
"""NOAA weather for the Water Temp model, every lake from one set of national fields (SWITCHED OFF: nothing calls this yet).

Open-Meteo is asked once per lake. NOAA's fields cover the lower 48, so one download serves all lakes. The inputs are the ones tested in
research WT-NOAA-AIR and WT-NOAA-FCST (Sector_Ops #51 comments 7961171820 and 8001525770):
  air        URMA 2.5 km analysis every 3 h up to the forecast issue, then the National Blend of Models (NBM) 2.5 km forecast
  sun, wind, humidity   GFS 0.25 degree: +3 h and +6 h of every 6-hourly cycle, then the issue's longer leads
A day is the lake's local SOLAR day (UTC offset = longitude / 15, rounded), as in the tests.

Differences from the tests, not yet validated: the lake's height is the directory's full pool (else the ground height, no correction), a single
missing GFS cycle is the mean of the cycles 24 h either side, and issues at 12Z are used as well as 00Z.

  python noaa_weather.py --lakes lakes.json --state DIR --out weather.json [--max-gb 6]
lakes.json is the body of GET /lakes. DIR keeps about 50 days of values at the lakes only, so later runs fetch just what is new.
The Swift job reads weather.json only when WATER_TEMP_NOAA_WEATHER_FILE names it. A lake this file leaves out keeps Open-Meteo.
Exit 0 = weather.json written; 2 = refused or incomplete (an existing weather.json is left as it was).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import http.client
import json
import os
import struct
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

import numpy as np

SCHEMA = "sector-noaa-water-weather-v1"
SOURCE_ID = "noaa-urma-nbm-gfs"
URMA = "https://noaa-urma-pds.s3.amazonaws.com/urma2p5.{d:%Y%m%d}/urma2p5.t{d:%H}z.2dvaranl_ndfd.grb2_wexp"
NBM = "https://noaa-nbm-grib2-pds.s3.amazonaws.com/blend.{d:%Y%m%d}/{d:%H}/core/blend.t{d:%H}z.core.f{f:03d}.co.grib2"
GFS = "https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.{d:%Y%m%d}/{d:%H}/atmos/gfs.t{d:%H}z.pgrb2.0p25.f{f:03d}"
H = dt.timedelta(hours=1)
PAST_DAYS, AHEAD_DAYS = 45, 3                  # the days the model asks Open-Meteo for: 45 past, today, 3 ahead
SPARE_DAYS = 1                                 # one more when the forecast reaches it, so the file still serves after local midnight
LAST_LEAD = 126                                # NBM air, and GFS humidity and wind
LAPSE_C_PER_M = 0.0065
NX, NY, CELL_M, LAT0, LON0 = 2345, 1597, 2539.703, 19.228976, -126.27699      # the URMA/NBM grid; every message is checked against it
TMP_2M, HGT_SFC = (0, 0, 103, 0, 2), (3, 5, 1, 0, 0)


class Refused(RuntimeError):
    """Something is not what this script was written for. Nothing is guessed."""


class ShortRead(Refused):
    """NOAA's stored file ends inside the field that was asked for."""


class LimitReached(Refused):
    """The byte limit. Always stops the run."""


# ---------------------------------------------------------------- places

def grid_xy(lat, lon):
    """Fractional column and row on the URMA/NBM Lambert grid (tangent at 25 N, 95 W, sphere of 6371.2 km); row 0 is the south edge."""
    n = np.sin(np.radians(25.0))
    f = np.cos(np.radians(25.0)) * np.tan(np.pi / 4 + np.radians(25.0) / 2) ** n / n * 6371200.0

    def xy(la, lo):
        r = f / np.tan(np.pi / 4 + np.radians(np.asarray(la, float)) / 2) ** n
        a = n * np.radians(np.asarray(lo, float) + 95.0)
        return r * np.sin(a), -r * np.cos(a)
    (x, y), (x0, y0) = xy(lat, lon), xy(LAT0, LON0)
    return (x - x0) / CELL_M, (y - y0) / CELL_M


def bilinear(field, x, y):
    i, j = np.floor(x).astype(int), np.floor(y).astype(int)
    a, b = x - i, y - j
    return ((1 - b) * ((1 - a) * field[j, i] + a * field[j, i + 1]) + b * ((1 - a) * field[j + 1, i] + a * field[j + 1, i + 1]))


_ONE_ZONE = {z: s.split() for z, s in {
    "America/New_York": "CT DE DC GA ME MD MA NH NJ NY NC OH PA RI SC VT VA WV",
    "America/Chicago": "AL AR IL IA LA MN MS MO OK WI",
    "America/Denver": "CO MT NM UT WY",
    "America/Phoenix": "AZ",
    "America/Los_Angeles": "CA NV WA"}.items()}
# States with two zones: only the part that is clearly on one side of the line. (state, axis, low, high, zone)
_SPLIT = [("TX", "lon", -104.0, 0, "America/Chicago"), ("FL", "lon", -84.7, 0, "America/New_York"), ("FL", "lon", -180, -85.5, "America/Chicago"),
          ("TN", "lon", -180, -85.7, "America/Chicago"), ("TN", "lon", -84.6, 0, "America/New_York"),
          ("KY", "lon", -180, -86.8, "America/Chicago"), ("KY", "lon", -84.8, 0, "America/New_York"),
          ("IN", "lon", -86.2, 0, "America/Indiana/Indianapolis"), ("MI", "lon", -87.0, 0, "America/Detroit"),
          ("KS", "lon", -100.8, 0, "America/Chicago"), ("NE", "lon", -99.5, 0, "America/Chicago"), ("NE", "lon", -180, -102.2, "America/Denver"),
          ("ND", "lon", -99.8, 0, "America/Chicago"), ("SD", "lon", -99.5, 0, "America/Chicago"), ("SD", "lon", -180, -102.2, "America/Denver"),
          ("ID", "lat", 0, 44.9, "America/Boise"), ("ID", "lat", 46.0, 90, "America/Los_Angeles"), ("OR", "lon", -180, -118.3, "America/Los_Angeles")]

# On a zone line although the directory lists one state: these keep Open-Meteo.
_ON_THE_LINE = {"Eufaula / W.F. George|AL"}


def zone_of(lake):
    """The lake's IANA zone when every state it touches agrees and the point is clear of a zone line; else None (the lake keeps Open-Meteo)."""
    if lake["id"] in _ON_THE_LINE:
        return None
    found = set()
    for s in lake.get("states") or [lake["state"]]:
        z = {z for z, states in _ONE_ZONE.items() if s in states}
        z |= {zone for st, axis, lo, hi, zone in _SPLIT if st == s and lo <= lake[axis] <= hi}
        found |= z or {None}
    return found.pop() if len(found) == 1 else None


def usable_lakes(directory):
    """Lakes inside the NOAA grid with a certain zone, in a fixed order."""
    out = []
    for k in sorted(directory, key=lambda k: k["id"]):
        if not (24.5 < k["lat"] < 49.7 and -124.9 < k["lon"] < -66.3):
            continue
        z = zone_of(k)
        if z:
            pool = k.get("fullPoolFt") if k.get("poolBasis") == "fullPool" else None
            out.append(dict(id=k["id"], lat=float(k["lat"]), lon=float(k["lon"]), zone=z, poolM=pool * 0.3048 if pool else None))
    return out


# ---------------------------------------------------------------- reading NOAA files

class Net:
    """Range reads with a byte limit. A failed read is charged in full."""

    def __init__(self, max_bytes, opener=urllib.request.urlopen):
        self.used, self.max_bytes, self.open, self.lock = 0, max_bytes, opener, threading.Lock()

    def charge(self, n):
        with self.lock:
            self.used += n

    def get(self, url, rng=None, tries=4):
        for i in range(tries):
            if self.used >= self.max_bytes:
                raise LimitReached(f"download limit reached ({self.used / 1e9:.1f} GB)")
            try:
                q = urllib.request.Request(url, headers={"Range": f"bytes={rng[0]}-{rng[1]}"} if rng else {})
                with self.open(q, timeout=60) as r:
                    b = r.read()
                if rng and rng[1] != "" and len(b) != rng[1] - rng[0] + 1:
                    raise ShortRead(f"{url} ends inside the field")               # a clean but short answer: the stored file is cut off
                self.charge(len(b))
                return b
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    raise FileNotFoundError(url) from None
                if e.code == 416:
                    raise Refused(f"{url} is shorter than expected") from None
                err = e
            except (OSError, http.client.HTTPException, ShortRead) as e:
                err = e
            self.charge(rng[1] - rng[0] + 1 if rng and rng[1] != "" else 100_000)
            if i + 1 < tries:
                time.sleep(1.5 * (i + 1))
        if isinstance(err, ShortRead):
            raise err
        raise OSError(f"{url}: {err}")


def idx_span(idx, var, level, step):
    """Byte range of exactly one deterministic field."""
    rows = [x.split(":") for x in idx.strip().split("\n")]
    if any(len(p) < 6 or not p[1].isdigit() for p in rows):
        raise Refused("unreadable index")
    m = [i for i, p in enumerate(rows) if p[3] == var and p[4] == level and p[5] == step and not any(p[6:])]
    if len(m) != 1:
        raise Refused(f"{var} {level} {step}: {len(m)} matches in the index")
    a = int(rows[m[0]][1])
    later = [int(p[1]) for p in rows[m[0] + 1:] if int(p[1]) > a]
    return a, (later[0] - 1 if later else "")


def urma_span(net, url, what, guess):
    """URMA files have no index: read field headers, first at the usual place, then from the start of the file."""
    def head(p):
        try:
            h = net.get(url, (p, p + 599))
        except LimitReached:
            raise
        except Refused:                                                     # past the end of a short file
            return None, 0
        if h[:4] != b"GRIB" or h[7] != 2:
            return None, 0
        q = 16
        while q + 5 < len(h):
            n, s = struct.unpack(">IB", h[q:q + 5])
            if s == 4:
                x = h[q:q + n]
                return (x[9], x[10], x[22], x[23], struct.unpack(">I", x[24:28])[0]), struct.unpack(">Q", h[8:16])[0]
            q += n
        return None, 0
    k, n = head(guess)
    if k == what:
        return guess, guess + n - 1
    p = 0
    for _ in range(6):
        k, n = head(p)
        if k == what:
            return p, p + n - 1
        if not n:
            break
        p += n
    raise Refused(f"field {what} not found in {url}")


def decode(blob, when, lead):
    """One GRIB message -> 2-D field. Its grid, issue time and lead must be the expected ones."""
    # ecCodes can crash the whole process on a damaged message, so its frame is checked first
    n = struct.unpack(">Q", blob[8:16])[0] if len(blob) >= 20 and blob[:4] == b"GRIB" and blob[7] == 2 else 0
    if not 20 <= n <= len(blob) or blob[n - 4:n] != b"7777":
        raise Refused("damaged field")
    blob = blob[:n]                                                         # an index range may carry padding after the message
    import eccodes as e
    g = None
    try:
        g = e.codes_new_from_message(blob)

        def k(n):
            return e.codes_get(g, n)
        t = dt.datetime.strptime(f"{k('dataDate')}{k('dataTime'):04d}", "%Y%m%d%H%M")
        if (t, int(str(k("stepRange")).split("-")[-1])) != (when, lead):
            raise Refused(f"expected {when} +{lead} h, got {t} +{k('stepRange')} h")
        v = e.codes_get_values(g)
        if k("gridType") == "regular_ll":
            if (k("Ni"), k("Nj"), k("latitudeOfFirstGridPointInDegrees"), k("longitudeOfFirstGridPointInDegrees")) != (1440, 721, 90, 0) or k("jScansPositively"):
                raise Refused("unexpected GFS grid")
            return v.reshape(721, 1440)
        if (k("gridType"), k("Nx"), k("Ny"), k("jScansPositively"), k("iScansNegatively")) != ("lambert", NX, NY, 1, 0) \
                or abs(k("latitudeOfFirstGridPointInDegrees") - LAT0) > .001 or abs(k("longitudeOfFirstGridPointInDegrees") - 360 - LON0) > .001:
            raise Refused("unexpected 2.5 km grid")
        v = v.reshape(NY, NX)
        return unrow(v) if k("alternativeRowScanning") else v
    except (e.CodesInternalError, ValueError) as x:
        raise Refused(f"unreadable field: {type(x).__name__}: {x}") from None
    finally:
        if g is not None:
            e.codes_release(g)


def unrow(v):
    """NBM stores every other row right to left. Undo it, and require the result to be the smoother field."""
    w = v.copy()
    w[1::2] = w[1::2, ::-1].copy()
    if not np.abs(np.diff(w, axis=0)).mean() < .5 * np.abs(np.diff(v, axis=0)).mean():
        raise Refused("row order of the NBM field is not what was expected")
    return w


# ---------------------------------------------------------------- the store: values at the lakes, one small file per piece

class Store:
    """Values at one exact list of lake points. A changed list gets its own folder, so old positions can never be mixed with new ones."""

    def __init__(self, root, lakes, net):
        key = hashlib.sha256(json.dumps([[k["id"], k["lat"], k["lon"]] for k in lakes]).encode()).hexdigest()[:12]
        self.dir, self.net, self.n = os.path.join(root, key), net, len(lakes)
        os.makedirs(self.dir, exist_ok=True)
        la, lo = np.array([k["lat"] for k in lakes]), np.array([k["lon"] for k in lakes])
        self.fine, self.coarse = grid_xy(la, lo), ((lo % 360) / .25, (90 - la) / .25)

    def path(self, kind, t, lead=0):
        return os.path.join(self.dir, f"{kind}_{t:%Y%m%d%H}_{lead:03d}.npy")

    def _keep(self, p, make, rows):
        try:                                                                 # a damaged or foreign piece is fetched again
            a = np.load(p)
            if a.shape == (rows, self.n) and np.isfinite(a).all():
                return a
        except Exception:                                                    # numpy raises many kinds of error on a damaged file
            pass
        a = np.asarray(make(), np.float32)
        if a.shape != (rows, self.n) or not np.isfinite(a).all():
            raise Refused(f"bad values for {os.path.basename(p)}")
        tmp = f"{p}.{uuid.uuid4().hex}.npy"                                   # two runs at once never share a temporary file
        np.save(tmp, a)
        os.replace(tmp, p)
        return a

    def _air(self, field):
        t = bilinear(field, *self.fine) - 273.15
        if t.min() < -60 or t.max() > 60:
            raise Refused("air temperature out of range")
        return t[None]

    def ground(self, t):
        u = URMA.format(d=t)
        return self._keep(os.path.join(self.dir, "ground.npy"), lambda: bilinear(decode(self.net.get(u, urma_span(self.net, u, HGT_SFC, 0)), t, 0), *self.fine)[None], 1)[0]

    def urma(self, t):
        u = URMA.format(d=t)
        return self._keep(self.path("urma", t), lambda: self._air(decode(self.net.get(u, urma_span(self.net, u, TMP_2M, 14980236)), t, 0)), 1)[0]

    def nbm(self, t, lead):
        u = NBM.format(d=t, f=lead)

        def make():
            idx = self.net.get(u + ".idx").decode("ascii", "replace")
            return self._air(decode(self.net.get(u, idx_span(idx, "TMP", "2 m above ground", f"{lead} hour fcst")), t, lead))
        return self._keep(self.path("nbm", t, lead), make, 1)[0]

    def gfs(self, t, o=0):
        """Six hours starting o hours after issue t: humidity at +3 and +6 h (%), wind at +3 and +6 h (km/h), mean sunlight (W/m2)."""
        def make():
            out = {}
            for f in (o + 3, o + 6):
                u = GFS.format(d=t, f=f)
                idx = self.net.get(u + ".idx").decode("ascii", "replace")

                def one(var, level, step):
                    return bilinear(decode(self.net.get(u, idx_span(idx, var, level, step)), t, f), *self.coarse)
                if f <= LAST_LEAD:
                    w = f"{f} hour fcst"
                    out["rh", f] = np.clip(one("RH", "2 m above ground", w), 0, 100)
                    out["wind", f] = 3.6 * np.hypot(one("UGRD", "10 m above ground", w), one("VGRD", "10 m above ground", w))
                else:                                                       # past the last lead only the sunlight is used
                    out["rh", f] = out["wind", f] = np.full(self.n, -1.)
                if f == o + 6:
                    out["sun"] = np.maximum(one("DSWRF", "surface", f"{o}-{f} hour ave fcst"), 0)
            return np.stack([out["rh", o + 3], out["rh", o + 6], out["wind", o + 3], out["wind", o + 6], out["sun"]])
        return self._keep(self.path("gfs", t, o), make, 5)

    def prune(self, before):
        """Remove this script's own dated pieces older than the history needs."""
        for f in os.listdir(self.dir):
            p = f.split("_")
            if len(p) == 3 and p[0] in ("urma", "nbm", "gfs") and p[1].isdigit() and p[1] < f"{before:%Y%m%d%H}":
                os.remove(os.path.join(self.dir, f))


# ---------------------------------------------------------------- daily values

def fill_gaps(series, step):
    """A single missing time is the mean of the values `step` before and after it. A longer gap stays missing."""
    out = dict(series)
    for t, v in series.items():
        a, b = series.get(t - step), series.get(t + step)
        if v is None and a is not None and b is not None:
            out[t] = (a + b) / 2
    return out


def solar_day(day, off, air, gfs):
    """Daily air (C), sunlight (MJ/m2), wind (km/h) and humidity (%) for the solar day `day` at UTC offset -off; None when a piece is missing."""
    s = dt.datetime.combine(day, dt.time()) + off * H
    t0 = s - (s.hour % 3) * H
    parts = []
    for m in range(1, 9):                                                    # the 8 three-hourly values of the day
        t = t0 + 3 * m * H
        c = t - (t.hour % 6 or 6) * H
        a, g = air.get(t), gfs.get(c)
        if a is None or g is None:
            return None
        k = 0 if t.hour % 6 == 3 else 1
        if (g[k] < 0).any():
            return None
        parts.append((a, g[2 + k], g[k]))
    sun, c = 0., s - (s.hour % 6) * H
    while c < s + 24 * H:                                                    # 6-hour means, shared out by overlap with the day
        g = gfs.get(c)
        if g is None:
            return None
        sun = sun + g[4] * (min(c + 6 * H, s + 24 * H) - max(c, s)).total_seconds() / 1e6
        c += 6 * H
    a, w, r = (np.mean([p[i] for p in parts], axis=0) for i in range(3))
    return a, sun, w, r


def build(lakes, ground, air, gfs, today):
    """{ "lat,lon": the part of an Open-Meteo daily answer the model reads }. A lake with any missing day is left out."""
    air, gfs = fill_gaps(air, 3 * H), fill_gaps(gfs, 24 * H)
    out, offs = {}, np.array([-round(k["lon"] / 15) for k in lakes])
    for off in sorted(set(offs.tolist())):
        at = np.where(offs == off)[0]
        sub_a = {t: None if v is None else v[at] for t, v in air.items()}
        sub_g = {t: None if v is None else v[:, at] for t, v in gfs.items()}
        for zone in sorted({lakes[i]["zone"] for i in at}):
            now_day = today(zone)
            days = [now_day + dt.timedelta(q) for q in range(-PAST_DAYS, AHEAD_DAYS + SPARE_DAYS + 1)]
            v = [solar_day(d, off, sub_a, sub_g) for d in days]
            while len(v) > PAST_DAYS + AHEAD_DAYS + 1 and v[-1] is None:       # only a spare day may be missing
                v.pop(), days.pop()
            if any(x is None for x in v):
                continue
            for n, i in enumerate(at):
                k = lakes[i]
                if k["zone"] != zone:
                    continue
                lift = LAPSE_C_PER_M * (float(ground[i]) - k["poolM"]) if k["poolM"] is not None and abs(ground[i] - k["poolM"]) < 1000 else 0.
                col = [[round(float(x[q][n]), 3) for x in v] for q in range(4)]
                out[f"{k['lat']:.4f},{k['lon']:.4f}"] = dict(timezone=zone, daily=dict(
                    time=[d.isoformat() for d in days], temperature_2m_mean=[round((c + lift) * 9 / 5 + 32, 3) for c in col[0]],
                    shortwave_radiation_sum=col[1], wind_speed_10m_mean=col[2], relative_humidity_2m_mean=col[3]))
    return out


def gather(store, now, workers=3):
    """The newest 00Z or 12Z issue whose every piece exists, with the analysis history before it."""
    def every(jobs):
        with ThreadPoolExecutor(workers) as ex:
            return list(ex.map(lambda j: j(), jobs))

    def maybe(f, t):                                                         # history only: a piece NOAA lacks, or published broken, is a gap
        def go():
            try:
                return f(t)
            except LimitReached:
                raise
            except (FileNotFoundError, Refused) as e:
                print(f"noaa_weather: gap at {t:%Y-%m-%d %HZ}: {e}", file=sys.stderr)
                return None
        return go
    top = now.replace(minute=0, second=0, microsecond=0)
    for issue in (top - (top.hour % 12) * H - 12 * q * H for q in range(4)):
        try:                                                                 # cheapest first: the last pieces NOAA uploads
            store.urma(issue), store.nbm(issue, LAST_LEAD), store.gfs(issue, LAST_LEAD), store.gfs(issue)
            leads, spans = list(range(3, LAST_LEAD + 1, 3)), list(range(0, LAST_LEAD + 1, 6))
            na = every([lambda f=f: store.nbm(issue, f) for f in leads])
            ng = every([lambda o=o: store.gfs(issue, o) for o in spans])
        except LimitReached:
            raise
        except (FileNotFoundError, Refused) as e:
            print(f"noaa_weather: issue {issue:%Y-%m-%d %HZ} not usable: {e}", file=sys.stderr)
            continue
        first = issue.replace(hour=0) - (PAST_DAYS + 3) * 24 * H
        hours = [first + 3 * q * H for q in range(int((issue - first) / (3 * H)) + 1)]
        cycles = [first + 6 * q * H for q in range(int((issue - first) / (6 * H)))]
        air = dict(zip(hours, every([maybe(store.urma, t) for t in hours])))
        gfs = dict(zip(cycles, every([maybe(store.gfs, t) for t in cycles])))
        air.update({issue + f * H: v for f, v in zip(leads, na)})
        gfs.update({issue + o * H: v for o, v in zip(spans, ng)})
        return issue, air, gfs, store.ground(issue)
    raise Refused("no complete NOAA forecast issue in the last 48 hours")


def main(argv=None, now=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--lakes", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-gb", type=float, default=6.0)
    a = ap.parse_args(argv)
    now = now or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    try:
        from zoneinfo import ZoneInfo
        with open(a.lakes) as h:
            directory = json.load(h)["lakes"]
        lakes = usable_lakes(directory)
        if not lakes:
            raise Refused("no usable lakes")
        store = Store(a.state, lakes, Net(a.max_gb * 1e9))
        issue, air, gfs, ground = gather(store, now)
        out = build(lakes, ground, air, gfs, lambda z: now.replace(tzinfo=dt.timezone.utc).astimezone(ZoneInfo(z)).date())
        if not out:
            raise Refused("no lake has a complete history")
        doc = dict(schema=SCHEMA, sourceId=SOURCE_ID, generatedAt=f"{now:%Y-%m-%dT%H:%M:%SZ}", issue=f"{issue:%Y-%m-%dT%H:%M:%SZ}", lakes=out)
        tmp = f"{a.out}.{uuid.uuid4().hex}.tmp"
        with open(tmp, "w") as h:
            json.dump(doc, h, separators=(",", ":"))
        os.replace(tmp, a.out)
        store.prune(issue - (PAST_DAYS + 5) * 24 * H)
    except Exception as e:                                                    # whatever went wrong, the old file stays and the exit code says so
        print(f"noaa_weather: nothing written: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    print(f"{len(out)} of {len(directory)} lakes on NOAA weather, issue {issue:%Y-%m-%d %HZ}, {store.net.used / 1e9:.2f} GB read")
    return 0


if __name__ == "__main__":
    sys.exit(main())
