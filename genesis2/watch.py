"""Read-only loopback spectator. No run controls or file access over HTTP."""

import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from .spectator import page
from .transport import encode


class Watch:
    def __init__(self):
        self.rows = []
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
                if self.path == watch.prefix:
                    data, kind = watch.html, "text/html"
                elif self.path == watch.prefix + "events":
                    data, kind = b"[" + b",".join(watch.rows) + b"]", "application/json"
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

        class Quiet(HTTPServer):
            def handle_error(self, request, client_address):
                pass

        self.server = Quiet(("127.0.0.1", 0), Feed)
        self.host = f"127.0.0.1:{self.server.server_port}"
        self.url = "http://" + self.host + self.prefix

    def __enter__(self):
        self.thread = Thread(target=self.server.serve_forever, args=(0.1,), daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def emit(self, row):
        self.rows.append(encode(row))
