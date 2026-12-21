"""Local Tideglass screen. The browser can only request frames of a saved build."""

import fcntl
import json
import os
import plistlib
import secrets
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from . import studio
from .isolation import Refused
from .lab import preview
from .quarry_run import atomic
from .team import source
from .team_mail import public
from .tide import MATERIALS, MAX_ROUNDS, NAMES, UNLOCK, World


class Screen:
    def __init__(self, root, world=World):
        self.world = world
        self.root = root
        self.vm = None
        self.version = 0
        self.tick = 0
        self.stamp = None
        self.refresh()

    def refresh(self):
        path = self.root / "session.json"
        stamp = path.stat().st_mtime_ns
        if self.stamp == stamp:
            return
        self.data = json.loads(path.read_bytes())
        self.stamp = stamp
        s = self.data
        rows = [
            {
                k: r[k]
                for k in (
                    "who",
                    "round",
                    "message",
                    "at",
                    "writes",
                    "error",
                    "failures",
                    "overwrites",
                    "lost",
                    "passed",
                    "n",
                )
            }
            for r in s["rows"]
        ]
        self.summary = dict(
            rows=rows,
            messages=public(s),
            stage=s["stage"],
            names=NAMES,
            materials=MATERIALS,
            unlock=UNLOCK,
            limit=s.get("limit", MAX_ROUNDS),
            **{
                k: s[k]
                for k in (
                    "round",
                    "start",
                    "updated",
                    "ended",
                    "phase",
                    "waiting",
                    "release",
                )
            },
        )
        self.sources = json.dumps([r["submission"] for r in s["rows"]]).encode()

    def close(self):
        if self.vm:
            self.vm.close()
        self.vm = None
        self.version = 0

    def frame(self, values):
        if (
            type(values) != list
            or len(values) != 7
            or any(type(x) != int for x in values)
        ):
            raise ValueError
        v, reset, seed, b, x, y, r = values
        if not (
            1 <= v <= len(self.data["rows"])
            and reset in (0, 1)
            and 0 <= seed <= 65535
            and -1 <= b <= 16
            and 0 <= x < 80
            and 0 <= y < 50
            and 0 <= r <= 7
        ):
            raise ValueError
        row = self.data["rows"][v - 1]
        if 0 not in row["passed"]:
            raise ValueError
        if self.version != v:
            self.close()
            self.vm = self.world(self.root)
            err, _ = self.vm.build(source(row["files"]))
            if err:
                raise Refused("preview failed to compile")
            self.version = v
            reset = 1
        if reset:
            self.vm.reset()
            self.tick = 0
        image = self.vm.frame(self.tick, seed, b, x, y, r)
        self.tick += 1
        return image


def observe(root, *, port=0, prefix=None, world=World, routes=None):
    lock = (root / "screen.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        preview(
            plistlib.loads((root / "Play.webloc").read_bytes())["URL"]
            + ("overview" if "--workspace" in sys.argv else "")
        )
        return
    screen = Screen(root, world)
    routes = routes or studio.route
    prefix = prefix or "/" + secrets.token_urlsafe(24) + "/"

    class Feed(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(3)

        def send(self, b, kind="application/json", status=200):
            self.send_response(status)
            for k, v in {
                "Content-Type": kind,
                "Cache-Control": "no-store",
                "Content-Length": str(len(b)),
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Cross-Origin-Resource-Policy": "same-origin",
            }.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(b)

        def valid(self):
            return (
                self.headers.get_all("Host") == [host]
                and self.headers.get("Sec-Fetch-Site", "none")
                in ("none", "same-origin")
                and self.headers.get("Origin", origin) == origin
            )

        def do_GET(self):
            if not self.valid():
                return self.send_error(403)
            screen.refresh()
            if self.path == prefix + "state":
                data = screen.summary.copy()
                if not data["ended"]:
                    try:
                        os.kill(screen.data["pid"], 0)
                    except ProcessLookupError:
                        data.update(phase="Interrupted", ended=True)
                return self.send(json.dumps(data).encode())
            if self.path == prefix + "source":
                return self.send(screen.sources)
            if self.path.startswith(prefix):
                try:
                    result = routes(root.parent, screen.data, self.path[len(prefix) :])
                except (FileNotFoundError, ValueError, KeyError):
                    return self.send_error(404)
                if result:
                    return self.send(*result)
            self.send_error(404)

        def do_POST(self):
            if (
                not self.valid()
                or self.path != prefix + "frame"
                or self.headers.get("Origin") != origin
                or self.headers.get("Content-Type") != "application/json"
            ):
                return self.send_error(403)
            try:
                n = int(self.headers["Content-Length"])
                if n < 1 or n > 100:
                    raise ValueError
                values = json.loads(self.rfile.read(n))
                screen.refresh()
                frame = screen.frame(values)
            except (TypeError, ValueError):
                return self.send(b"{}", status=400)
            except (Refused, EOFError, OSError):
                screen.close()
                return self.send(b"{}", status=503)
            self.send(frame, "application/octet-stream")

    class Server(HTTPServer):
        def handle_error(self, *args):
            pass

    with Server(("127.0.0.1", port), Feed) as server:
        host = f"127.0.0.1:{server.server_port}"
        origin = "http://" + host
        url = origin + prefix
        atomic(root / "Play.webloc", plistlib.dumps({"URL": url}))
        atomic(root / "Workspace.webloc", plistlib.dumps({"URL": url + "overview"}))
        print(url, flush=True)
        if "--open" in sys.argv or "--workspace" in sys.argv:
            preview(url + ("overview" if "--workspace" in sys.argv else ""))
        try:
            server.serve_forever()
        finally:
            screen.close()


if __name__ == "__main__":
    observe(Path(sys.argv[1]).resolve())
