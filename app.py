"""Start the local HarvestSim dashboard with python app.py."""

import argparse
import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Timer
from urllib.parse import urlsplit
from harvestsim.lab.web import catalog, web_run
from harvestsim.mission import FIXED, MIN_SAMPLES, run_mission
from harvestsim.run import DEFAULTS, simulate, scaled

PAGE = Path(__file__).with_name("dashboard.html")
run_lock = Lock()


class Dashboard(BaseHTTPRequestHandler):
    def reply(self, status, content, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        if self.path == "/lab":
            self.reply(
                200, PAGE.with_name("lab.html").read_bytes(), "text/html; charset=utf-8"
            )
            return
        if self.path == "/lab/catalog":
            self.reply(200, json.dumps(catalog()).encode(), "application/json")
            return
        if self.path == "/lab.js":
            self.reply(
                200,
                PAGE.with_name("lab.js").read_bytes(),
                "text/javascript; charset=utf-8",
            )
            return
        if self.path == "/mission":
            self.reply(
                200,
                json.dumps({"fixed": FIXED, "target_samples": MIN_SAMPLES}).encode(),
                "application/json",
            )
            return
        if self.path in ("/dashboard.js", "/station.js"):
            script = PAGE.with_name(self.path[1:])
            self.reply(200, script.read_bytes(), "text/javascript; charset=utf-8")
            return
        if self.path != "/":
            self.send_error(404)
            return
        self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")

    def do_POST(self):
        if self.path not in ("/run", "/mission", "/lab/run"):
            self.send_error(404)
            return
        origin = self.headers.get("Origin")
        if (
            origin and urlsplit(origin).netloc != self.headers.get("Host")
        ) or self.headers.get_content_type() != "application/json":
            self.send_error(403)
            return
        if not run_lock.acquire(blocking=False):
            self.reply(409, b"Another simulation is running.", "text/plain")
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 2048:
                raise ValueError("Invalid request size")
            cfg = json.loads(self.rfile.read(length))
            if not isinstance(cfg, dict):
                raise ValueError("Expected a settings object")
            if self.path == "/lab/run":
                data = web_run(cfg)
            elif self.path == "/mission":
                data = run_mission(cfg, points=96)
            elif set(cfg) != set(DEFAULTS):
                raise ValueError("Specify all seven simulation parameters")
            elif scaled(cfg["devices"], 1) > 10000:
                raise ValueError("The dashboard supports up to 10,000 devices per run")
            else:
                data = simulate(cfg, points=96)
            self.reply(200, json.dumps(data).encode(), "application/json")
        except (ValueError, TypeError) as exc:
            self.reply(400, str(exc).encode(), "text/plain")
        finally:
            run_lock.release()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Dashboard) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        print(url, flush=True)
        if not args.no_browser:
            Timer(0.3, webbrowser.open, args=(url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
