"""What the PACKAGED release may read (runtime/knowledge/source_access.json), with no test override: sources whose robots.txt forbids automated
reading are refused before any request, and no lake is counted as readable through them. Offline."""
from generation_brain import knowledge as K
from generation_brain.http import Fetcher, Response
from generation_brain.publish import publish
from generation_brain.state import sources_to_read
from generation_brain.writer import DryRunWriter
from generation_support import NOW, catalog

FORBIDDEN = {"tva": "https://www.tva.com/RestApi/generation-releases/GVDA1", "rise": "https://data.usbr.gov/rise/api/result?itemId=1",
             "usgs": "https://api.waterdata.usgs.gov/ogcapi/v1/collections/continuous/items?monitoring_location_id=USGS-1"}


def _recording():
    calls = []
    return calls, Fetcher(K.load().access(), transport=lambda u, h, t: calls.append(u) or Response(200, b"[]"), sleep=lambda s: None)


def test_sources_robots_txt_disallows_need_permission_and_are_never_requested():
    access = K.load().access()
    calls, f = _recording()
    for provider, url in FORBIDDEN.items():
        assert access[provider]["status"] == "PERMISSION_REQUIRED" and "robots.txt" in access[provider]["basis"]
        r = f.get(provider, url)
        assert not r.ok and "PERMISSION_REQUIRED" in r.error
    assert calls == []


def test_no_cataloged_dam_is_read_through_a_source_that_needs_permission():
    k = K.load()
    read = {s["provider"] for d in k.catalog()["dams"] for s in sources_to_read(d, k.access())}
    assert not read & set(FORBIDDEN)


def test_a_publish_run_on_the_packaged_access_list_requests_nothing_from_tva():
    k = K.load()
    calls, f = _recording()
    w = DryRunWriter()
    rep = publish(catalog(), k.access(), f, w, NOW, scope="bound", release=k.summary())
    assert not [u for u in calls if "tva.com" in u or "usbr.gov" in u or "waterdata.usgs.gov" in u]
    assert rep["evaluated"] == 0 and not any("states" in (v or {}) for v in w.tree.get("lakes", {}).values())


def test_the_ops_summary_says_no_lake_is_readable_and_why():
    from generation_brain.ops_summary import registry_extras
    k = K.load()
    x = registry_extras(k.catalog(), k.access())
    assert x["fleet"]["readableNow"] == 0 and not set(FORBIDDEN) & set(x["sourceIds"])
    assert any(b.startswith("17 dam lakes are bound only to a source that needs the operator's permission") for b in x["blockers"])
