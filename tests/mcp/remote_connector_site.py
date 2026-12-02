"""A loopback OAuth introspection and synthetic chat fixture; never a live service."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest


class FixtureSite(ThreadingHTTPServer):
    """Only synthetic identity and a switch simulating site-side revocation."""

    revoked = False
    wrong_account = False
    resource = ""
    mode = ""


class Handler(BaseHTTPRequestHandler):
    server: FixtureSite

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def do_GET(self) -> None:
        html = (Path(__file__).resolve().parents[1] / "fixtures/remote_connector/chat.html").read_text()
        if self.server.mode == "redirect" and self.path == "/chat":
            self.send_response(302)
            self.send_header("Location", "/other")
            self.end_headers()
            return
        if self.server.mode == "missing_group":
            html = html.replace('data-group-id="fixture-group"', 'data-group-id="other"')
        if self.server.mode == "duplicate_group":
            html = html.replace("</main>", '<section data-group-id="fixture-group"></section></main>')
        if self.server.mode == "duplicate_account":
            html += '<aside data-connector-account="fixture-account"></aside>'
        if self.server.mode == "long_history":
            html = (
                """<script>localStorage.setItem('outbox',JSON.stringify(
              Array.from({length:25},(_,i)=>i+':'+ 'a'.repeat(600))));</script>"""
                + html
            )
        if self.server.mode == "nested_group":
            html = html.replace(
                "<textarea",
                '<section data-group-id="other"><p data-message>unbound fixture text</p></section><textarea',
            )
        if self.server.mode == "mutate_group":
            html += """<script>document.querySelector('textarea').oninput = () => {
              const duplicate = document.createElement('section');
              duplicate.dataset.groupId = 'fixture-group';
              document.querySelector('main').append(duplicate);
            };</script>"""
        if self.server.mode == "delayed":
            html = "<script>window.READY_DELAY=1500;</script>" + html
        script = (
            f"<script>window.REVOKED={json.dumps(self.server.revoked)};"
            f"window.WRONG_ACCOUNT={json.dumps(self.server.wrong_account)};</script>"
        )
        body = (script + html).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        active = (
            self.path == "/introspect"
            and body == b"token=x"
            and self.headers.get("Authorization") == "Basic Zml4dHVyZTp4"
        )
        grant = {
            "active": active,
            "iss": f"http://127.0.0.1:{self.server.server_port}",
            "aud": self.server.resource,
            "sub": "fixture-subject",
            "client_id": "fixture",
            "exp": time.time() + 600,
            "scope": "connector:use chat:read chat:send",
        }
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(grant).encode())


@pytest.fixture
def connector_site() -> Iterator[FixtureSite]:
    with FixtureSite(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()
