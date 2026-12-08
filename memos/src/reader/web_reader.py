"""Serve the Memos reader on this Mac's loopback interface."""
import argparse
import json
import re
import subprocess
import tempfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import reader
import research

PORT = 8766

STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/reader.js": ("reader.js", "text/javascript; charset=utf-8"),
          "/reader.css": ("reader.css", "text/css; charset=utf-8")}
ASSETS = Path(__file__).resolve().parent


def browser_audio(memo_id):
    source = Path(reader.dispatch({"action": "audio", "id": memo_id}))
    if source.suffix.lower() != ".qta":
        return source
    # A QuickTime voice memo can include spatial tracks browsers cannot decode.
    cache = reader.ROOT / ".memos" / "browser-audio"
    cache.mkdir(exist_ok=True)
    dest = cache / (source.stem + ".m4a")
    if not dest.is_file() or dest.stat().st_mtime_ns < source.stat().st_mtime_ns:
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            converted = Path(tmp) / "audio.m4a"
            subprocess.run([reader.memos.MEDIA, "convert", source, converted],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            converted.replace(dest)
    return dest


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def body(self, status, content, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(content)

    def json(self, status, data):
        self.body(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def host_ok(self):
        port = self.server.server_port
        if self.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            return True
        self.json(403, {"error": "Local reader only"})
        return False

    def do_POST(self):
        if not self.host_ok(): return
        if self.path != "/api":
            return self.send_error(404)
        if (self.headers.get("Origin") != "http://" + self.headers["Host"]
                or self.headers.get("X-Memos-Reader") != "1"
                or self.headers.get_content_type() != "application/json"):
            return self.send_error(403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8 * 1024 * 1024:
                return self.send_error(413)
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict) or data.get("action") not in {"library","open","ask","saved","save","restore","research","note","notes","setup","remix","flag","flags","story"}:
                raise ValueError("Unknown reader action")
            if data["action"] == "setup":
                import service
                result = service.setup(data)
            else:
                if data["action"] == "story" and data.get("op") not in ("list","discover"):
                    raise ValueError("Unsupported story action")
                result = reader.dispatch(data)
                if data["action"] == "remix":
                    import remix
                    remix.render(result["key"])
        except (KeyError, ValueError, TypeError, IndexError) as error:
            return self.json(400, {"error": str(error)})
        except Exception:
            return self.json(500, {"error": "The reader could not complete that request."})
        self.json(200, result)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self.host_ok(): return
        url = urlsplit(self.path)
        if url.path == "/health":
            return self.json(200, {"build": (ASSETS.parent / "BUILD").read_text().strip()})
        listen = re.fullmatch(r"/listen/([0-9a-f]{64})/?",url.path)
        if listen:
            import remix
            from listening_page import page
            try:
                key = listen[1]
                try:
                    data = research.read("remixes", key)
                    remix.render(key)
                except FileNotFoundError:
                    data = json.loads((remix.LINKS/(key+".json")).read_text())
                return self.body(200, page(data, key), "text/html; charset=utf-8")
            except (ValueError,OSError,subprocess.SubprocessError):
                return self.send_error(404, "This mix could not be opened")
        if url.path in STATIC:
            file, mime = STATIC[url.path]
            return self.body(200, (ASSETS/file).read_bytes(), mime)
        if url.path not in ("/audio","/mix-audio"):
            return self.send_error(404)
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            return self.send_error(403)
        try:
            if url.path == "/mix-audio":
                key = parse_qs(url.query)["key"][0]
                if not re.fullmatch(r"[a-f0-9]{64}",key):
                    raise ValueError("Unknown remix")
                path = reader.ROOT / ".memos/remix-audio" / (key+".wav")
                if not path.is_file():
                    import remix
                    path = remix.LINKS/(key+".wav")
                if not path.is_file():
                    raise ValueError("Remix audio unavailable")
            else:
                path = browser_audio(parse_qs(url.query)["id"][0])
        except (ValueError, KeyError, OSError, subprocess.SubprocessError):
            return self.send_error(404)
        total = path.stat().st_size
        start, end = 0, total - 1
        part = self.headers.get("Range")
        if part:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", part)
            if match and any(match.groups()):
                low, high = match.groups()
                start = int(low) if low else max(0, total-int(high))
                end = min(end, int(high)) if low and high else end
            else:
                start = total
            if not 0 <= start <= end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{total}")
                self.end_headers()
                return
        self.send_response(HTTPStatus.PARTIAL_CONTENT if part else HTTPStatus.OK)
        self.send_header("Content-Type", "audio/wav" if url.path == "/mix-audio" else "audio/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end-start+1))
        if part:
            self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
        self.end_headers()
        if self.command == "HEAD": return
        with path.open("rb") as audio:
            audio.seek(start)
            remaining = end-start+1
            try:
                while remaining:
                    chunk = audio.read(min(remaining, 131072))
                    if not chunk: break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=PORT)
    port = parser.parse_args().port
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"Memos: http://127.0.0.1:{port}/", flush=True)
        research.start_worker()
        server.serve_forever()
