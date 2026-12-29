"""Local demonstration. A standalone report needs no server or external assets."""

from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import re
import socket
from time import perf_counter_ns

from .audit import digest
from .checks import preflight
from .evidence import audit
from .jsonio import encode, load_json
from .replay import CASES, expected_history
from .story import Story, transcript
from .wire import Wire, CONTROLS

WEB = Path(__file__).parent / "web"
PATH = re.compile(r"/event/([a-f0-9]{32})/([0-9])/([a-z+]+)")


def _read(name):
    return (WEB / name).read_text(encoding="utf-8")


def _result(path):
    data = load_json(Path(path).read_bytes())
    summary = audit(data)["summary"]
    meta = data["environment"]
    item = dict(
        format=data["format"],
        summary=summary,
        id=data["evidence_sha256"],
        design=data.get("design"),
        system=meta["system"],
        cpus=meta["allowed_cpus"],
        python=meta["python"],
        source=meta["source"],
    )
    if data["format"] in ("paired-delivery/1", "components/1"):
        item["adapters"] = [data["arms"][key]["adapter"] for key in ("baseline", "candidate")]
    if data["format"] == "scheduled/1":
        item["adapter"] = data["adapter"]
    if data["format"] == "paired-delivery/1":
        item["allocations"] = {k: r["python_peak_bytes"] for k, r in data["events"].items()}
    return item


def _expected_display():
    proofs = []
    for frame in expected_history():
        if frame["event"] == "interrupted":
            # A client cannot know whether the write committed until reconnection.
            frame = dict(frame, effects=None)
        proofs.append(digest(frame))
    return proofs


def render_page(evidence=(), *, live=False):
    checks = preflight()
    cases = load_json((CASES / "families.json").read_bytes())
    cases.append(load_json((CASES / "stock-history-017.json").read_bytes()))
    data = dict(
        live=live,
        proofs=_expected_display(),
        verified=checks["checked"],
        cases=cases,
        twins=load_json((CASES / "twins.json").read_bytes()),
        reports=[_result(p) for p in evidence],
        events=None if live else transcript(),
    )
    blob = (
        encode(data)
        .decode()
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    code = _read("reader.mjs") + "\n" + _read("app.mjs") + "\n" + _read("report.mjs")
    return (
        _read("index.html")
        .replace("/*STYLE*/", _read("style.css"))
        .replace("/*SCRIPT*/", code)
        .replace("/*DATA*/", blob)
    )


def write_page(path, evidence=()):
    body = render_page(evidence).encode()
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("xb") as file:
        file.write(body)
    return dict(saved=True, bytes=len(body), reports=len(evidence))


class _Handler(BaseHTTPRequestHandler):
    """Loopback-only same-origin requests. No file service or caller-provided paths."""

    timeout = 3

    def log_message(self, *args):
        pass

    def _response(self, status, raw=b"", *, mime="application/json", headers=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "connect-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, str(v))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.headers.get("Host") != self.server.authority:
            return self._response(403)
        if self.path != "/":
            return self._response(404)
        self._response(200, self.server.html, mime="text/html; charset=utf-8")

    def do_POST(self):
        host = self.server.authority
        if self.headers.get("Host") != host or self.headers.get("Origin") != "http://" + host:
            return self._response(403)
        match = PATH.fullmatch(self.path)
        if not match or match[3] not in CONTROLS or self.headers.get("Content-Length", "0") != "0":
            return self._response(404)
        key, index, adapter = match[1], int(match[2]), match[3]
        sessions = self.server.sessions
        start = perf_counter_ns()
        if index == 0:
            if key in sessions:
                sessions.pop(key).close()
            if len(sessions) >= 4:
                sessions.popitem(last=False)[1].close()
            sessions[key] = Story()
        story = sessions.get(key)
        if not story or story.step != index:
            return self._response(409)
        sessions.move_to_end(key)
        reply = story.advance(index)
        if index == 4:
            # Intentionally drop the HTTP response after the durable transaction.
            self.close_connection = True
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        if index == 9:
            sessions.pop(key).close()
        wire = Wire(adapter)
        raw = wire.serialize(reply["frame"]) if reply["frame"] else b"null"
        payload = wire.compress(raw)
        headers = {
            "X-Effects": reply["effects"],
            "X-Status": reply["status"] or "frame",
            "X-Elapsed-Ns": perf_counter_ns() - start,
            "X-Logical-Bytes": len(raw),
        }
        if wire.compression:
            headers["Content-Encoding"] = "gzip"
        self._response(200, payload, headers=headers)


class _DemoServer(HTTPServer):
    def __init__(self, port, html):
        self.html = html.encode()
        self.sessions = OrderedDict()
        super().__init__(("127.0.0.1", port), _Handler)
        self.authority = f"127.0.0.1:{self.server_port}"

    def _empty(self):
        for story in self.sessions.values():
            story.close()
        self.sessions.clear()

    def serve_forever(self, poll_interval=0.5):
        try:
            super().serve_forever(poll_interval)
        finally:
            # SQLite connections close on the same thread that served the request.
            self._empty()

    def server_close(self):
        self._empty()
        super().server_close()


def local_server(port=0, evidence=()):
    if not 0 <= port <= 65535:
        raise ValueError("invalid port")
    return _DemoServer(port, render_page(evidence, live=True))
