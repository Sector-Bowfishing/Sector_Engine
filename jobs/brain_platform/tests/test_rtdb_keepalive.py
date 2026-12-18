"""BrainRtdb's default transport keeps one connection open per thread (Sector_Ops #51, 2026-12-18): same requests, same results, fewer connections.
Runs against a local HTTP server on 127.0.0.1 only."""
import http.server
import json
import os
import sys
import threading
import urllib.error
import urllib.parse

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from sector_brain_platform import rtdb as R   # noqa: E402


class Server:
    """GET returns the tree node; PATCH echoes; /status/NNN answers NNN; /redirect -> /ok; `drop_after` makes the server close the socket after
    that many responses WITHOUT saying so (the client still thinks the connection is reusable: the stale-connection case)."""

    def __init__(self, tree):
        self.tree, self.connections, self.requests, self.drop_after, self.hang_up = tree, 0, [], None, False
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
                if outer.hang_up:                                # close without any answer
                    self.close_connection = True
                    return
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
                p = urllib.parse.urlsplit(self.path).path.strip("/")
                if p.startswith("db/status/"):
                    code = int(p.split("/")[2].split(".")[0])
                    return self._reply(code, json.dumps({"error": f"e{code}"}).encode(), {"Location": "/db/ok.json"} if 300 <= code < 400 else None)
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


def db(srv, clock=None, **kw):
    """A real BrainRtdb (accepted_url needs "sector-brain" in its URL), then pointed at the local server."""
    d = R.BrainRtdb("http://127.0.0.1:1/sector-brain", Tokens(), sleep=lambda s: None, **kw)
    d.url = srv.url
    d.transport = kw.get("transport") or R.KeepAliveTransport(d.url, d.timeout_s, d._urllib, **({"clock": clock} if clock else {}))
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
    # The closed connection shows while sending (URLError, as urllib wraps it) or while reading the answer (bare): which one is network timing.
    with pytest.raises((*R.KeepAliveTransport.STALE, urllib.error.URLError)) as e:
        keep.transport("PATCH", f"{srv.url}/.json?access_token=t0k&print=silent", b'{"a":1}')
    cause = e.value.reason if isinstance(e.value, urllib.error.URLError) else e.value
    assert isinstance(cause, R.KeepAliveTransport.STALE)
    assert [r for r in srv.requests if r[0] == "PATCH"] == []                   # never reached the server; BrainRtdb's own retry decides


def test_patch_after_stale_connection_succeeds_through_existing_retry(srv):
    keep = db(srv)
    srv.drop_after = 1
    keep.get("ok")
    keep.update({"brains/wind/v": 3})
    assert [r[2] for r in srv.requests if r[0] == "PATCH"] == [b'{"brains/wind/v":3}']   # sent exactly once, on the retry's fresh connection


def test_idle_connection_is_reopened(srv):
    t = [0.0]
    keep = db(srv, clock=lambda: t[0])
    keep.get("ok")
    t[0] = 10.0
    keep.get("ok")
    assert keep.transport.connections_opened == 1
    t[0] = 10.0 + R.KeepAliveTransport.IDLE_REOPEN_S + 1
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


@pytest.mark.parametrize("method,code", [("PATCH", 307), ("PATCH", 301), ("PATCH", 400), ("PATCH", 403), ("PATCH", 500), ("GET", 304), ("GET", 300)])
def test_non_followed_statuses_are_sent_once_and_answered_as_urllib(srv, method, code):
    keep = db(srv)
    url = f"{srv.url}/status/{code}.json?access_token=t0k"
    body = b'{"a":1}' if method == "PATCH" else None
    got = keep.transport(method, url, body)
    sent_keep = len(srv.requests)
    want = keep._urllib(method, url, body)
    assert got == want and got[0] == code
    assert sent_keep == 1 and len(srv.requests) == 2                            # one send each: the new transport never re-sends these


def test_connect_failure_text_matches_urllib():
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()                                                                   # nothing listens here
    d = R.BrainRtdb("http://127.0.0.1:1/sector-brain", Tokens(), sleep=lambda x: None, attempts=1)
    d.url = f"http://127.0.0.1:{port}/sector-brain"
    url = f"{d.url}/.json?access_token=t0k&print=silent"
    old, new = [], []
    for transport, out in ((d._urllib, old), (R.KeepAliveTransport(d.url, d.timeout_s, d._urllib), new)):
        d.transport = transport
        with pytest.raises(R.BrainRtdbError) as e:
            d.update({"a": 1})
        out.append(str(e.value))
    assert old == new and "urlopen error" in new[0]


def test_stale_error_on_a_fresh_connection_is_not_resent(srv):
    keep = db(srv)
    srv.hang_up = True                                                          # the server closes without answering
    with pytest.raises(R.KeepAliveTransport.STALE):
        keep.transport("GET", f"{srv.url}/ok.json?access_token=t0k", None)
    assert keep.transport.connections_opened == 1 and len(srv.requests) == 1   # a fresh connection: no second send


def test_a_timeout_drops_the_connection_and_the_next_request_is_fresh(srv):
    keep = db(srv)
    keep.get("ok")
    srv.httpd.RequestHandlerClass.do_GET_orig = srv.httpd.RequestHandlerClass.do_GET
    keep.transport.timeout_s = 0.3
    keep.transport._drop()
    import time as _t

    def slow(self):
        _t.sleep(1.0)
        return self.do_GET_orig()
    srv.httpd.RequestHandlerClass.do_GET = slow
    with pytest.raises(OSError) as e:
        keep.transport("GET", f"{srv.url}/ok.json?access_token=t0k", None)
    assert not isinstance(e.value, urllib.error.URLError)                      # a read-side failure stays bare, as in urllib
    assert getattr(keep.transport._local, "conn", None) is None
    srv.httpd.RequestHandlerClass.do_GET = srv.httpd.RequestHandlerClass.do_GET_orig
    keep.transport.timeout_s = 10.0
    assert keep.get("ok") == {"fine": True}
