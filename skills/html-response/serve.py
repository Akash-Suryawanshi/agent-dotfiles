#!/usr/bin/env python3
"""
html-response · local server.

Serves response HTML files from `state/responses/` on a fixed port (8081 by
default). Routing:

  GET /            -> latest response file (alias)
  GET /version     -> JSON {latest: "<filename>", mtime: <unix>}
  GET /index       -> auto-generated list of all responses
  GET /r-*.html    -> specific response file
  GET /<other>     -> 404

Idempotent re-entry: if another instance is already bound to the port, exits 0
(the caller can assume the server is up). Otherwise binds, writes PID to
`state/server.pid`, and serves until killed.

Stdlib only — no pip install.
"""
from __future__ import annotations

import json
import os
import socket
import sys
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOST = "127.0.0.1"
PORT = 8081
SKILL_ROOT = Path(__file__).resolve().parent
STATE_DIR = Path(f"/tmp/agent-html-response-{os.getuid()}")
RESPONSES_DIR = STATE_DIR / "responses"
PID_FILE = STATE_DIR / "server.pid"
LOG_FILE = STATE_DIR / "server.log"


def latest_response_path() -> Path | None:
    """Lexicographically last `r-*.html` file in responses/, or None if empty.

    Filenames use ISO-8601-ish timestamps (`r-2026-05-14T16-34-22.html`) so
    lexical order = chronological order. No mtime stat per file needed.
    """
    if not RESPONSES_DIR.exists():
        return None
    files = sorted(RESPONSES_DIR.glob("r-*.html"))
    return files[-1] if files else None


def render_index() -> bytes:
    """Auto-generated HTML index of all responses, newest first."""
    files = sorted(RESPONSES_DIR.glob("r-*.html"), reverse=True) if RESPONSES_DIR.exists() else []
    rows = []
    for f in files:
        # Extract timestamp portion from filename: r-2026-05-14T16-34-22.html
        ts = f.stem[2:].replace("T", " · ").replace("-", ":", 2)  # crude prettify
        # Try to peek at the <title> tag for a label
        title = ""
        try:
            head = f.read_text(encoding="utf-8", errors="ignore")[:4096]
            start = head.find("<title>")
            end = head.find("</title>")
            if start != -1 and end > start:
                title = head[start + 7 : end].strip()
        except Exception:
            pass
        rows.append(
            f'<tr><td><a href="/{f.name}"><span class="ts">{ts}</span></a></td>'
            f'<td>{title or "—"}</td></tr>'
        )
    body = "\n".join(rows) if rows else (
        '<tr><td colspan="2" style="color:var(--ink-3);padding:20px;text-align:center;">'
        "no responses yet — The next response will appear here</td></tr>"
    )
    return (
        f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>html-response · all responses</title>
<style>
body{{background:#faf9f6;color:#242424;font:19px/1.7 Georgia,'Times New Roman',serif;margin:0;padding:40px 24px;}}
.r-page{{max-width:900px;margin:auto;}}
h1{{font-weight:400;}}
a{{color:#375f83;}}
table{{width:100%;border-collapse:collapse;}}
th,td{{text-align:left;padding:12px;border-bottom:1px solid #d8d5ce;}}
.r-footer{{margin-top:40px;}}
</style></head><body>
<div class="r-page">
  <div class="r-eyebrow">html-response · history</div>
  <h1>all responses</h1>
  <table><thead><tr><th>when</th><th>title</th></tr></thead><tbody>
  {body}
  </tbody></table>
  <div class="r-footer"><a href="/">← latest</a></div>
</div>
</body></html>"""
    ).encode("utf-8")


class ResponseHandler(BaseHTTPRequestHandler):
    # Quieter than default — we'll log via log_message override
    def log_message(self, fmt: str, *args) -> None:
        ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
        line = f"{ts} {self.address_string()} {fmt % args}\n"
        try:
            with LOG_FILE.open("a", encoding="utf-8") as fh:
                fh.write(line)
        except Exception:
            pass

    def _send(self, status: int, body: bytes, content_type: str = "text/html; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 — http.server API
        path = self.path.split("?", 1)[0]

        if path == "/" or path == "":
            latest = latest_response_path()
            if latest is None:
                self._send(200, render_empty_landing())
                return
            try:
                self._send(200, latest.read_bytes())
            except Exception as exc:
                self._send(500, f"<pre>error reading {latest.name}: {exc}</pre>".encode())
            return

        if path == "/version":
            latest = latest_response_path()
            if latest is None:
                payload = {"latest": None, "mtime": 0}
            else:
                payload = {"latest": latest.name, "mtime": latest.stat().st_mtime}
            self._send(200, json.dumps(payload).encode(), "application/json")
            return

        if path == "/index":
            self._send(200, render_index())
            return

        # Serve any file (html, png, jpg, svg, gif, webp, ico) from state/responses/.
        # Path traversal guarded; arbitrary other extensions get a 404.
        if "/" not in path.lstrip("/"):  # single-level only, no subdirs
            fname = path.lstrip("/")
            ext = fname.rsplit(".", 1)[-1].lower() if "." in fname else ""
            if ext in {"html", "png", "jpg", "jpeg", "svg", "gif", "webp", "ico"}:
                candidate = (RESPONSES_DIR / fname).resolve()
                try:
                    candidate.relative_to(RESPONSES_DIR.resolve())
                except ValueError:
                    self._send(403, b"<pre>forbidden</pre>")
                    return
                if not candidate.is_file():
                    self._send(404, f"<pre>not found: {path}</pre>".encode())
                    return
                mime = {
                    "html": "text/html; charset=utf-8",
                    "png": "image/png",
                    "jpg": "image/jpeg", "jpeg": "image/jpeg",
                    "svg": "image/svg+xml",
                    "gif": "image/gif",
                    "webp": "image/webp",
                    "ico": "image/x-icon",
                }[ext]
                self._send(200, candidate.read_bytes(), mime)
                return

        self._send(404, f"<pre>not found: {path}</pre>".encode())


def render_empty_landing() -> bytes:
    return (
        """<!doctype html><html><head><meta charset="utf-8">
<title>html-response · ready</title>
<style>
body{background:#faf9f6;color:#242424;font:19px/1.7 Georgia,'Times New Roman',serif;margin:40px auto;max-width:900px;padding:24px;}
h1{font-weight:400;}
</style></head><body><div>
<div class="eyebrow">html-response · ready</div>
<h1>waiting for the first response</h1>
<p>The server is up on port 8081. The next HTML answer will appear here and this page will refresh.</p>
<div class="hint">port 8081 · stdlib http.server</div>
<script>setInterval(()=>fetch('/version').then(r=>r.json()).then(d=>{if(d.latest)location.reload();}),3000);</script>
</div></body></html>"""
    ).encode("utf-8")


def port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        try:
            s.connect((host, port))
            return True
        except (ConnectionRefusedError, socket.timeout, OSError):
            return False


def main() -> int:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    RESPONSES_DIR.mkdir(parents=True, exist_ok=True)

    if port_in_use(HOST, PORT):
        # Another instance is up — that's fine, that's the contract
        print(f"html-response server already running on http://{HOST}:{PORT}/", file=sys.stderr)
        return 0

    PID_FILE.write_text(str(os.getpid()))
    server = ThreadingHTTPServer((HOST, PORT), ResponseHandler)
    print(f"html-response serving on http://{HOST}:{PORT}/", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            PID_FILE.unlink()
        except FileNotFoundError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
