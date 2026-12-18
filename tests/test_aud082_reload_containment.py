"""AUD-082: /api/reload must be POST-only, same-origin loopback, and confined to the casebook dir."""

from __future__ import annotations

import http.client
import json
import shutil
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from mialock.map_ui import DATA_DIR, MapState, make_handler


class Server:
    def __init__(self, casebook: Path) -> None:
        self.state = MapState(casebook)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.state))
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def request(self, method: str, path: str, headers: dict | None = None, body: bytes | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp.status, data

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture()
def env(tmp_path: Path):
    case_dir = tmp_path / "casebook"
    case_dir.mkdir()
    shutil.copyfile(DATA_DIR / "sample_persons.json", case_dir / "sample_persons.json")
    shutil.copyfile(DATA_DIR / "sample_persons.json", case_dir / "other.json")
    outside = tmp_path / "outside.json"
    shutil.copyfile(DATA_DIR / "sample_persons.json", outside)
    srv = Server(case_dir / "sample_persons.json")
    try:
        yield srv, case_dir, outside
    finally:
        srv.close()


def _origin(srv: Server) -> str:
    return f"http://127.0.0.1:{srv.port}"


def test_get_reload_is_405_and_does_not_change_path(env):
    srv, case_dir, outside = env
    before = srv.state.casebook_path
    status, _ = srv.request("GET", f"/api/reload?path={outside}")
    assert status == 405
    status, _ = srv.request("GET", "/api/reload?path=/etc/passwd")
    assert status == 405
    assert srv.state.casebook_path == before


def test_cross_origin_post_is_rejected(env):
    srv, case_dir, outside = env
    before = srv.state.casebook_path
    status, _ = srv.request("POST", "/api/reload", {"Origin": "http://evil.example", "Content-Type": "application/json"}, b"{}")
    assert status == 403
    status, _ = srv.request("POST", "/api/reload", {"Origin": "null"}, b"{}")
    assert status == 403
    status, _ = srv.request("POST", "/api/reload", {"Sec-Fetch-Site": "cross-site"}, b"{}")
    assert status == 403
    status, _ = srv.request("POST", f"/api/reload?path={outside}", {"Host": "evil.example"}, b"")
    assert status == 403
    assert srv.state.casebook_path == before


def test_traversal_outside_casebook_dir_is_rejected(env):
    srv, case_dir, outside = env
    before = srv.state.casebook_path
    headers = {"Origin": _origin(srv), "Content-Type": "application/json"}
    for bad in (str(outside), "../outside.json", "/etc/passwd", str(case_dir / ".." / "outside.json")):
        status, _ = srv.request("POST", "/api/reload", headers, json.dumps({"path": bad}).encode())
        assert status == 403, (bad, status)
    link = case_dir / "link.json"
    link.symlink_to(outside)
    status, _ = srv.request("POST", "/api/reload", headers, json.dumps({"path": "link.json"}).encode())
    assert status == 403
    assert srv.state.casebook_path == before


def test_same_origin_post_inside_casebook_dir_succeeds(env):
    srv, case_dir, outside = env
    headers = {"Origin": _origin(srv), "Content-Type": "application/json"}
    status, data = srv.request("POST", "/api/reload", headers, json.dumps({"path": "other.json"}).encode())
    assert status == 200, data
    assert srv.state.casebook_path == (case_dir / "other.json").resolve()
    status, data = srv.request("POST", "/api/reload", {"Origin": _origin(srv)}, b"")
    assert status == 200, data


def test_nul_byte_in_path_returns_400(env):
    srv, case_dir, outside = env
    before = srv.state.casebook_path
    headers = {"Origin": _origin(srv), "Content-Type": "application/json"}
    status, data = srv.request("POST", "/api/reload", headers, json.dumps({"path": "foo\u0000bar"}).encode())
    assert status == 400, (status, data)
    assert srv.state.casebook_path == before
    status, data = srv.request("POST", "/api/reload", headers, b"")
    assert status == 200, data
