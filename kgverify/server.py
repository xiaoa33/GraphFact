"""Local single-user demo. Only fixed static assets and prediction are served."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}


def make_server(engine, port=8765):
    class Handler(BaseHTTPRequestHandler):
        def send_data(self, data, status=200, mime="application/json"):
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = self.path.partition("?")[0]
            if path == "/api/info":
                return self.send_data(engine.stats)
            if path in ASSETS:
                name, mime = ASSETS[path]
                return self.send_data((ROOT / "web" / name).read_bytes(), mime=mime)
            self.send_error(404)

        def do_POST(self):
            if self.path not in ("/api/verify", "/api/verify-context"):
                return self.send_error(404)
            if self.headers.get_content_type() != "application/json":
                return self.send_error(415)
            if self.headers.get("Origin") not in (None, f"http://127.0.0.1:{self.server.server_port}",
                                                   f"http://localhost:{self.server.server_port}"):
                return self.send_error(403)
            limit = 524288 if self.path == "/api/verify-context" else 16384
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= limit:
                    return self.send_error(413)
                row = json.loads(self.rfile.read(size))
                if not isinstance(row, dict):
                    raise ValueError("需要 JSON 对象")
                if self.path == "/api/verify-context":
                    if not hasattr(engine, "verify_context"):
                        raise ValueError("当前服务未启用 GraphFact 上下文核验模式")
                    ctx = row.get("context", row)
                    result = engine.verify_context(ctx, claim=row.get("claim"), claim_id=row.get("id"))
                else:
                    result = engine.verify(row.get("claim"), row.get("id"))
            except ValueError as e:
                return self.send_data({"error": str(e)}, 400)
            except RuntimeError as e:
                return self.send_data({"error": str(e)}, 500)
            self.send_data(result)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
