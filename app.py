"""SolPulse HTTP server. Zero dependencies."""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import engine

BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(BASE, "static")
PORT = int(os.environ.get("SOLPULSE_PORT", "8090"))
SNAP_INTERVAL = int(os.environ.get("SOLPULSE_SNAPSHOT", "300"))


def snapshot_loop():
    while True:
        try:
            n = engine.snapshot()
            print(f"snapshot {n} assets", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"snapshot failed: {type(e).__name__}: {e}", flush=True)
        time.sleep(SNAP_INTERVAL)


class Handler(BaseHTTPRequestHandler):
    server_version = "SolPulse/0.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def do_GET(self):
        p = urlparse(self.path)
        path = p.path

        if path == "/api/health":
            self._json(200, {"ok": True, "service": "solpulse", "version": "0.1"})
            return

        if path == "/api/markets":
            try:
                assets = engine.aggregate()
            except Exception as e:  # noqa: BLE001
                self._json(502, {"error": "upstream failed", "detail": f"{type(e).__name__}: {e}"})
                return
            self._json(200, {
                "assets": assets,
                "meta": {
                    "contracts": sum(a["contracts"] for a in assets),
                    "assets": len(assets),
                    "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                },
            })
            return

        if path == "/api/history":
            qs = parse_qs(p.query)
            coin = (qs.get("coin") or ["solana"])[0]
            self._json(200, {"coin": coin, "points": engine.history(coin)})
            return

        if path in ("/", "/index.html"):
            f = os.path.join(STATIC, "index.html")
            if os.path.isfile(f):
                with open(f, "rb") as fh:
                    self._send(200, fh.read(), "text/html; charset=utf-8")
            else:
                self._json(404, {"error": "no ui"})
            return

        if path.startswith("/static/"):
            rel = os.path.normpath(path[len("/static/"):]).replace("\\", "/")
            if rel.startswith("..") or os.path.isabs(rel):
                self._json(403, {"error": "forbidden"})
                return
            f = os.path.join(STATIC, rel)
            if not os.path.isfile(f):
                self._json(404, {"error": "not found"})
                return
            ext = os.path.splitext(f)[1].lower()
            types = {".mp4": "video/mp4", ".png": "image/png", ".css": "text/css; charset=utf-8",
                     ".js": "application/javascript; charset=utf-8"}
            with open(f, "rb") as fh:
                self._send(200, fh.read(), types.get(ext, "application/octet-stream"))
            return

        self._json(404, {"error": "not found"})


def main():
    engine.init_db()
    threading.Thread(target=snapshot_loop, daemon=True).start()
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"SolPulse on 127.0.0.1:{PORT}", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
