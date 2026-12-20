"""Tiny local reverse proxy that injects a session cookie (for QA screenshots only)."""
import http.server, urllib.request, urllib.error, os, sys

TARGET = os.environ.get("ARIO_TARGET", "http://127.0.0.1:8011")
COOKIE = os.environ.get("ARIO_COOKIE", "")
PORT = int(os.environ.get("ARIO_PROXY_PORT", "8012"))


class Proxy(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        req = urllib.request.Request(TARGET + self.path, headers={"Cookie": COOKIE, "Accept-Encoding": "identity"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read()
                self.send_response(resp.status)
                for k, v in resp.headers.items():
                    if k.lower() in ("content-type", "location", "cache-control"):
                        self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        except urllib.error.HTTPError as e:
            body = e.read()
            self.send_response(e.code)
            self.send_header("Content-Type", e.headers.get("Content-Type", "text/html"))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception as e:  # noqa
            self.send_response(502)
            self.end_headers()
            self.wfile.write(str(e).encode())

    def log_message(self, *args):
        pass


http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Proxy).serve_forever()
