"""BrainRtdb's default transport keeps one connection open per thread (Sector_Ops #51, 2026-12-18): same requests, same results, fewer connections.
Runs against a local HTTP server on 127.0.0.1 only."""
import http.server
import json
import os
import sys
import threading
import urllib.parse

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from sector_brain_platform import rtdb as R   # noqa: E402


class Server:
    """GET returns the tree node; PATCH echoes; /status/NNN answers NNN; /redirect -> /ok; `drop_after` makes the server close the socket after
    that many responses WITHOUT saying so (the client still thinks the connection is reusable: the stale-connection case)."""

    def __init__(self, tree):
        self.tree, self.connections, self.requests, self.drop_after = tree, 0, [], None
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self):
                super().setup()
                outer.connections += 1
                self.served = 0

            def log_message(self, *a):
                pass

            def _reply(self, code, body: bytes, extra=None):
                self.send_response(code)
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                self.served += 1
                if outer.drop_after is not None and self.served >= outer.drop_after:
                    self.close_connection = True          # silent close: no "Connection: close" header

            def do_GET(self):
                u = urllib.parse.urlsplit(self.path)
                outer.requests.append(("GET", self.path, self.headers.get("User-Agent"), self.headers.get("Content-Type")))
                p = u.path.strip("/")
                if p.startswith("db/status/"):
                    code = int(p.split("/")[2].split(".")[0])
                    return self._reply(code, json.dumps({"error": f"e{code}", "x": "\u00e9"}).encode())
                if p == "db/redirect.json":
                    return self._reply(307, b"", {"Location": "/db/ok.json?" + u.query})
                node = outer.tree
                for part in p[len("db/"):-len(".json")].split("/"):
                    node = node.get(part) if isinstance(node, dict) and part else node
                return self._reply(200, json.dumps(node).encode())

            def do_PATCH(self):
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                outer.requests.append(("PATCH", self.path, raw))
                return self._reply(200, raw)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/db"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


class Tokens:
    def token(self):
        return "t0k"


@pytest.fixture
def srv():
    s = Server({"brains": {"wind": {"v": 1}}, "ok": {"fine": True}, "uni": "\u00e9\u00e8"})
    yield s
    s.httpd.shutdown()


def db(srv, **kw):
    """A real BrainRtdb (accepted_url needs "sector-brain" in its URL), then pointed at the local server."""
    d = R.BrainRtdb("http://127.0.0.1:1/sector-brain", Tokens(), sleep=lambda s: None, **kw)
    d.url = srv.url
    d.transport = kw.get("transport") or R.KeepAliveTransport(d.url, d.timeout_s, d._urllib)
    return d


def test_default_transport_is_keep_alive():
    d = R.BrainRtdb("https://sector-brain.firebaseio.com", Tokens())
    assert isinstance(d.transport, R.KeepAliveTransport) and d.transport.origin == ("https", "sector-brain.firebaseio.com", None)
    sentinel = lambda *a: (200, "null")                                       # noqa: E731
    assert R.BrainRtdb("https://sector-brain.firebaseio.com", Tokens(), transport=sentinel).transport is sentinel   # injected transports untouched


def test_many_requests_one_connection_same_results_as_urllib(srv):
    keep = db(srv)
    one_shot = db(srv, transport=None)
    one_shot.transport = one_shot._urllib
    paths = ["brains", "brains/wind", "ok", "uni", "missing"] * 4
    a = [keep.get(p) for p in paths] + [keep.get("brains", shallow=True)]
    n_keep = srv.connections
    b = [one_shot.get(p) for p in paths] + [one_shot.get("brains", shallow=True)]
    assert a == b
    assert n_keep == 1 and srv.connections - n_keep == len(paths) + 1          # urllib: one connection per request
    assert keep.transport.connections_opened == 1


def test_status_and_body_match_urllib_for_errors(srv):
    keep = db(srv)
    for code in (401, 404, 429, 500, 503):
        url = f"{srv.url}/status/{code}.json?access_token=t0k"
        assert keep.transport("GET", url, None) == keep._urllib("GET", url, None)


def test_request_bytes_match_urllib(srv):
    keep = db(srv)
    keep.update({"brains/wind/v": 2})
    keep.get("ok")
    k = list(srv.requests)
    srv.requests.clear()
    keep._urllib("PATCH", f"{srv.url}/.json?access_token=t0k&print=silent", json.dumps({"brains/wind/v": 2}, separators=(",", ":")).encode())
    keep._urllib("GET", f"{srv.url}/ok.json?access_token=t0k", None)
    assert k == srv.requests                                                    # method, path+query, body, User-Agent, Content-Type


def test_redirect_goes_through_urllib(srv):
    keep = db(srv)
    url = f"{srv.url}/redirect.json?access_token=t0k"
    assert keep.transport("GET", url, None) == keep._urllib("GET", url, None) == (200, json.dumps({"fine": True}))


def test_stale_connection_get_is_resent_once_on_a_fresh_connection(srv):
    keep = db(srv)
    srv.drop_after = 1                                                           # every connection dies silently after one answer
    assert [keep.get("ok") for _ in range(3)] == [{"fine": True}] * 3
    assert keep.transport.connections_opened == 3 and keep.writes == 0


def test_stale_connection_patch_is_not_resent_by_the_transport(srv):
    keep = db(srv)
    srv.drop_after = 1
    keep.get("ok")
    with pytest.raises(R.KeepAliveTransport.STALE):
        keep.transport("PATCH", f"{srv.url}/.json?access_token=t0k&print=silent", b'{"a":1}')
    assert [r for r in srv.requests if r[0] == "PATCH"] == []                   # never reached the server; BrainRtdb's own retry decides


def test_patch_after_stale_connection_succeeds_through_existing_retry(srv):
    keep = db(srv)
    srv.drop_after = 1
    keep.get("ok")
    keep.update({"brains/wind/v": 3})
    assert [r[2] for r in srv.requests if r[0] == "PATCH"] == [b'{"brains/wind/v":3}']   # sent exactly once, on the retry's fresh connection


def test_idle_connection_is_reopened(srv, monkeypatch):
    keep = db(srv)
    keep.get("ok")
    t = [1000.0]
    monkeypatch.setattr(R.time, "monotonic", lambda: t[0])
    keep.transport._local.last = 0.0
    keep.get("ok")
    assert keep.transport.connections_opened == 2


def test_one_connection_per_thread(srv):
    keep = db(srv)
    out = []

    def work():
        out.append([keep.get("brains/wind") for _ in range(5)])
    ts = [threading.Thread(target=work) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert out == [[{"v": 1}] * 5] * 4 and keep.transport.connections_opened == 4


def test_other_host_or_proxy_uses_urllib(srv, monkeypatch):
    keep = db(srv)
    calls = []
    keep.transport.fallback = lambda m, u, b: calls.append(u) or (200, "1")
    assert keep.transport("GET", "http://127.0.0.2:9/x.json", None) == (200, "1")
    monkeypatch.setattr(R.urllib.request, "getproxies", lambda: {"http": "http://proxy:3128"})
    assert keep.transport("GET", f"{srv.url}/ok.json", None) == (200, "1") and len(calls) == 2
