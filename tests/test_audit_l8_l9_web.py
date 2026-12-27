"""Audit L8 + L9: idle connections are closed, and other sites can't frame the app."""

import socket
import time
import urllib.request

from test_web import running  # noqa: F401 - the fixture

from dmx_suite.web import server


def test_every_response_says_who_may_frame_it(running):  # noqa: F811
    _, url, _ = running
    for path in ("/", "/api/state", "/nothing-here"):
        try:
            r = urllib.request.urlopen(url + path)
        except urllib.error.HTTPError as e:
            r = e
        assert r.headers["X-Frame-Options"] == "SAMEORIGIN", path  # the app frames its own manual
        csp = r.headers["Content-Security-Policy"]
        assert "frame-ancestors 'self'" in csp and "object-src 'none'" in csp and "base-uri 'self'" in csp


def test_a_connection_that_says_nothing_is_closed(running, monkeypatch):  # noqa: F811
    app, _, _ = running
    assert server.IDLE_TIMEOUT_S == 120.0
    web = server.WebServer(app, "127.0.0.1", 0, token="t")
    monkeypatch.setattr(web.handler, "timeout", 0.3)
    web.start()
    try:
        _idle(web.port)
    finally:
        web.stop()


def _idle(port: int) -> None:
    s = socket.create_connection(("127.0.0.1", port))
    s.settimeout(5)
    s.sendall(b"GET /api/state HTTP/1.1\r\nHost: 127.0.0.1\r\n")  # half a request, then silence
    t0 = time.monotonic()
    assert s.recv(100) == b""  # closed by the server (it used to wait for ever)
    assert time.monotonic() - t0 < 4
    s.close()
    # and one that finished a request, then sat idle on keep-alive
    s = socket.create_connection(("127.0.0.1", port))
    s.settimeout(5)
    s.sendall(b"GET /nothing-here HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
    got = b""
    while True:
        chunk = s.recv(65536)
        if not chunk:
            break
        got += chunk
    assert got.startswith(b"HTTP/1.1 ")
    s.close()
