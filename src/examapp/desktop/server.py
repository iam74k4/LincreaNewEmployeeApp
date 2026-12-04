"""開発・画面テスト用の外枠: 画面を HTTP で配り、Api を POST /api/<名前> で呼べるようにする。

Windows アプリ（pywebview）と同じ画面・同じ Api を、普通のブラウザ（Playwright の Chromium など）で動かせる。
127.0.0.1 だけで待ち受ける。本番では使わない。
"""

from __future__ import annotations

import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from ..services.context import Context
from .api import Api, api_methods

UI = Path(__file__).resolve().parent.parent / "ui"


class DevShell:
    native = False

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.opened: list[str] = []

    def open_document(self, path: Path) -> dict:
        rel = self.ctx.paths.rel(path)
        self.opened.append(rel)
        return {"url": "/files/" + quote(rel), "rel": rel}

    def pick_files(self, pdf_only: bool = False) -> list[str]:
        return []

    def pick_folder(self) -> str | None:
        return None


def make_server(ctx: Context, port: int = 0, host: str = "127.0.0.1"):
    shell = DevShell(ctx)
    api = Api(ctx, shell)
    methods = api_methods(api)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code: int, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = unquote(urlparse(self.path).path)
            if path.startswith("/files/"):
                try:
                    p = ctx.paths.abs(path[len("/files/"):])
                except ValueError:
                    return self._send(403, b"forbidden", "text/plain")
            else:
                p = (UI / (path.lstrip("/") or "index.html")).resolve()
                if not p.is_relative_to(UI):
                    return self._send(403, b"forbidden", "text/plain")
            if not p.is_file():
                return self._send(404, b"not found", "text/plain")
            self._send(200, p.read_bytes(), mimetypes.guess_type(p.name)[0] or "application/octet-stream")

        def do_POST(self):
            name = urlparse(self.path).path.removeprefix("/api/")
            fn = methods.get(name)
            if not fn:
                return self._send(404, b'{"ok":false,"error":"unknown"}', "application/json")
            n = int(self.headers.get("Content-Length") or 0)
            args = json.loads(self.rfile.read(n) or b"[]") if n else []
            res = fn(*args)
            self._send(200, json.dumps(res, ensure_ascii=False, default=str).encode(), "application/json; charset=utf-8")

    srv = ThreadingHTTPServer((host, port), H)
    srv.api, srv.shell = api, shell
    return srv


def serve_in_thread(ctx: Context, port: int = 0):
    srv = make_server(ctx, port)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"
