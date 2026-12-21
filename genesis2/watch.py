"""Read-only loopback spectator. No run controls or file access over HTTP."""

import re
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Event, Thread

from .spectator import page
from .transport import encode


class Watch:
    def __init__(self, *, port=0):
        self.rows = []
        self.route = None
        self.delivered = Event()
        self.final = None
        self.viewed = False
        self.prefix = "/" + secrets.token_urlsafe(24) + "/"
        self.html = page()
        watch = self

        class Feed(BaseHTTPRequestHandler):
            def setup(self):
                super().setup()
                self.connection.settimeout(2)

            def log_message(self, format, *args):
                pass

            def do_GET(self):
                if (
                    self.headers.get_all("Host") != [watch.host]
                    or self.headers.get("Origin", "http://" + watch.host)
                    != "http://" + watch.host
                    or self.headers.get("Sec-Fetch-Site", "none")
                    not in ("none", "same-origin")
                ):
                    self.send_error(403)
                    return
                delivered = False
                if self.path == watch.prefix:
                    data, kind = watch.html, "text/html"
                elif match := re.fullmatch(
                    re.escape(watch.prefix) + r"events(?:/([0-9]{1,6}))?", self.path
                ):
                    first = int(match[1] or 0)
                    end = len(watch.rows)
                    if first > end:
                        self.send_error(404)
                        return
                    watch.viewed = True
                    delivered = watch.final == end and first < end
                    data, kind = (
                        b"[" + b",".join(watch.rows[first:end]) + b"]",
                        "application/json",
                    )
                elif watch.route and self.path.startswith(watch.prefix):
                    data = watch.route(self.path[len(watch.prefix) :])
                    if data is None:
                        self.send_error(404)
                        return
                    kind = "text/html"
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", kind + "; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Cross-Origin-Resource-Policy", "same-origin")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                if delivered:
                    watch.delivered.set()

        class Quiet(HTTPServer):
            def handle_error(self, request, client_address):
                pass

        self.server = Quiet(("127.0.0.1", port), Feed)
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.url = "http://" + self.host + self.prefix

    def __enter__(self):
        self.thread = Thread(target=self.server.serve_forever, args=(0.1,), daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *args):
        if self.viewed and self.final is not None:
            self.delivered.wait(2)
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def emit(self, row):
        if row.get("kind") == "end":
            self.final = len(self.rows) + 1
        self.rows.append(encode(row))
