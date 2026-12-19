"""One creek gauge's latest discharge (00060), from either USGS service.

USGS slows the legacy WaterServices past this job's 60 s limit on 2027-02-01 and shuts it down on 2027-02-22. This reads the same
number from the Water Data API (ogcapi/v1), behind a switch that defaults to legacy.

  HYDROLOGY_USGS_API = legacy (default; also unset, empty or unknown) | v1 | shadow
    legacy  the WaterServices request, unchanged
    v1      the Water Data API, then legacy when that fails
    shadow  the legacy answer is returned; v1 is read after it, compared, and logged (one "[usgs-hydrology-shadow]" line), never used
  USGS_API_KEY (optional) is sent as a header to api.waterdata.usgs.gov only, never in a URL or a log.

"The gauge has no reading" is an answer, not a failure: v1 returns None and does not ask legacy.
"""
import os, json, math, time, datetime as dt, urllib.error, urllib.parse, urllib.request

V1_HOST = "api.waterdata.usgs.gov"
V1 = f"https://{V1_HOST}/ogcapi/v1/collections"
PARAMETER, UNIT = "00060", "ft^3/s"
TIMEOUT_S, TRIES, MAX_PAGES = 20, 2, 5


class V1Error(Exception):
    """Why a v1 answer was not used. The text is a short label of ours, safe to log."""


def mode(env=os.environ):
    m = (env.get("HYDROLOGY_USGS_API") or "").strip().lower()
    return m if m in ("v1", "shadow") else "legacy"


# ── legacy

def legacy_url(site):
    return f"https://waterservices.usgs.gov/nwis/iv/?format=json&sites={site}&parameterCd=00060&period=PT3H"


def parse_legacy(d, site):
    try:
        v = d["value"]["timeSeries"][0]["values"][0]["value"][-1]
        cfs = float(v["value"])
        return {"cfs": cfs, "at": v["dateTime"], "site": site} if cfs >= 0 else None   # -999999 = no value
    except Exception:
        return None


# ── Water Data API

class _SameHost(urllib.request.HTTPRedirectHandler):
    """urllib copies our headers, the key included, onto a redirect: refuse one that leaves the API."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _is_v1(newurl):
            raise V1Error("redirected-away")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _is_v1(url):
    u = urllib.parse.urlsplit(url)
    return u.scheme == "https" and u.netloc == V1_HOST


def v1_get(url, opener=None, sleep=time.sleep):
    if not _is_v1(url):
        raise V1Error("link-to-another-host")
    headers = {"Accept": "application/json", "User-Agent": "sector-hydrology/1.0"}
    key = (os.environ.get("USGS_API_KEY") or "").strip()
    if key:
        headers["X-Api-Key"] = key
    opener = opener or urllib.request.build_opener(_SameHost)
    why = "unreachable"
    for i in range(TRIES):
        if i:
            sleep(2)
        try:
            with opener.open(urllib.request.Request(url, headers=headers), timeout=TIMEOUT_S) as r:
                body = r.read()
        except V1Error:
            raise
        except urllib.error.HTTPError as e:
            why = f"http-{e.code}"
            if e.code != 429 and e.code < 500:
                break
            continue
        except Exception:
            why = "unreachable"
            continue
        try:
            return json.loads(body)
        except ValueError:
            raise V1Error("not-json") from None      # the blackout notice page is a 200 with HTML
    raise V1Error(why)


def _items(collection, **query):
    return f"{V1}/{collection}/items?" + urllib.parse.urlencode({"f": "json", **query})


def v1_url(site, parameter=PARAMETER, window="PT3H"):
    return _items("continuous", monitoring_location_id=f"USGS-{site}", parameter_code=parameter, time=window, limit=10000,
                  properties="time_series_id,monitoring_location_id,parameter_code,time,value,unit_of_measure")


def _when(s):
    t = dt.datetime.fromisoformat(s)
    if t.tzinfo is None:
        raise ValueError("no time zone")
    return t


def read_v1(site, get=v1_get, parameter=PARAMETER, unit=UNIT, window="PT3H"):
    """One sensor's last `window`, oldest first: [(time, "time as sent", value or None)]. Raises V1Error when it can't be trusted.
    The defaults are this job's (discharge, 3 hours); tools/ops/lake_binding_dryrun_check.py reads lake levels with it.

    With several sensors at the gauge, the pick is the Engine's (USGSWaterData.assemble): Primary, then the one at the site itself,
    then the longest-running, then the id. They are never merged, and nothing is picked when their details did not load."""
    url, pages, series = v1_url(site, parameter, window), 0, {}
    while url:
        if pages == MAX_PAGES:
            raise V1Error("too-many-pages")
        d = get(url)
        pages += 1
        try:
            for f in d["features"]:
                p = f["properties"]
                if p["monitoring_location_id"] != f"USGS-{site}" or p["parameter_code"] != parameter:
                    raise V1Error("another-gauge")
                if p["unit_of_measure"] != unit:
                    raise V1Error("another-unit")
                cfs = None if p["value"] is None else float(p["value"])
                if cfs is not None and math.isinf(cfs):
                    raise V1Error("unexpected-answer")
                series.setdefault(p["time_series_id"], []).append((_when(p["time"]), p["time"], cfs))
            more = [l["href"] for l in d.get("links") or [] if l.get("rel") == "next"] if d["features"] else []
            if more and not (isinstance(more[0], str) and more[0]):
                raise V1Error("bad-page-link")
            url = more[0] if more else None
        except V1Error:
            raise
        except Exception:
            raise V1Error("unexpected-answer") from None
    if not series:
        return []
    sid = next(iter(series))
    if len(series) > 1:
        d = get(_items("time-series-metadata", id=",".join(sorted(series)), limit=len(series),
                       properties="primary,sublocation_identifier,begin"))
        try:
            meta = {f["id"]: f["properties"] for f in d["features"]}
            sid = min(series, key=lambda s: (meta[s].get("primary") != "Primary", meta[s].get("sublocation_identifier") is not None,
                                             meta[s].get("begin") or "9999", s))
        except Exception:
            raise V1Error("no-sensor-details") from None
    return sorted(series[sid], key=lambda p: p[0])


def latest_v1(points, site):
    """The newest reading decides, as in legacy: when it is missing or negative there is no value, never an older one instead."""
    if not points or points[-1][2] is None or not points[-1][2] >= 0:
        return None
    return {"cfs": points[-1][2], "at": points[-1][1], "site": site}


# ── the switch

def shadow_line(site, answered, legacy, points, error=None):
    """The migration plan's live-discharge rule (section 5, 2026-11-22) on the one value this job keeps: v1's latest time is equal or at
    most 2 h newer, and v1 agrees at legacy's time within the larger of 1 cfs and 0.5 %. A failed legacy read doesn't count against v1."""
    new = None if points is None else latest_v1(points, site)
    verdict, reason, delta, newer = "agree", "-", None, None
    if not answered:
        verdict = "legacy-unavailable"
    elif points is None:
        verdict, reason = "disagree", "v1-failed"
    elif legacy is None or new is None:
        if legacy is not None or new is not None:
            verdict, reason = "disagree", "legacy-empty" if legacy is None else "v1-empty"
    else:
        at = _when(legacy["at"])
        newer = (points[-1][0] - at).total_seconds()
        same = next((v for t, _, v in points if t == at), None)
        delta = None if same is None else abs(same - legacy["cfs"])
        if newer < 0:
            verdict, reason = "disagree", "v1-older"
        elif newer > 7200:
            verdict, reason = "disagree", "v1-newer-than-2h"
        elif delta is None:
            verdict, reason = "disagree", "time-missing-in-v1"
        elif not delta <= max(1, 0.005 * legacy["cfs"]):
            verdict, reason = "disagree", "value"
    num = lambda x: "-" if x is None else f"{x:g}"
    return (f"[usgs-hydrology-shadow] site={site} param={PARAMETER} verdict={verdict} reason={reason} delta={num(delta)} "
            f"tsDeltaS={num(newer)}" + (f" v1Error={error}" if error else ""))


def latest(site, get_json, api=None, get=v1_get, log=lambda s: print(s, flush=True)):
    """{"cfs", "at", "site"} or None. `get_json` is the job's own legacy reader (None when it could not be read)."""
    api = api or mode()
    if api == "v1":
        try:
            return latest_v1(read_v1(site, get), site)
        except V1Error as e:
            log(f"[usgs-hydrology] site={site} v1=rejected reason={e}")
        except Exception as e:                       # whatever v1 sends, the job still gets legacy's answer
            log(f"[usgs-hydrology] site={site} v1=rejected reason={type(e).__name__}")
    d = get_json(legacy_url(site))
    served = parse_legacy(d, site)
    if api == "shadow":
        try:
            points, error = None, None
            try:
                points = read_v1(site, get)
            except V1Error as e:
                error = e
            log(shadow_line(site, d is not None, served, points, error))
        except Exception as e:                       # a comparison never costs the job its reading
            log(f"[usgs-hydrology-shadow] site={site} verdict=not-compared reason={type(e).__name__}")
    return served
