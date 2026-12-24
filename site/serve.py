#!/usr/bin/env python3
"""Static site server for DanyStand with byte-range support for large APK files."""

import http.client
import http.server
import os
import re
import socketserver
import sys

ROOT = os.environ.get(
    "DS_SITE_ROOT",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "public"),
)
HOST = os.environ.get("DS_SITE_HOST", "127.0.0.1")
PORT = int(os.environ.get("DS_SITE_PORT", "8097"))
APK_UPSTREAM = os.environ.get("DS_APK_UPSTREAM", "").strip()
APK_REDIRECT_BASE = os.environ.get("DS_APK_REDIRECT_BASE", "").strip()

EXTRA_TYPES = {
    ".apk": "application/vnd.android.package-archive",
    ".svg": "image/svg+xml",
    ".ttf": "font/ttf",
    ".webmanifest": "application/manifest+json",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".html": "text/html; charset=utf-8",
}


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def log_message(self, fmt, *args):
        sys.stderr.write(
            "%s - - [%s] %s\n"
            % (self.address_string(), self.log_date_time_string(), fmt % args)
        )

    def guess_type(self, path):
        ext = os.path.splitext(path)[1].lower()
        return EXTRA_TYPES.get(ext) or super().guess_type(path)

    def end_headers(self):
        path = self.translate_path(self.path)
        if path.endswith((".apk", ".png", ".jpg", ".svg", ".ttf", ".webmanifest")):
            self.send_header("Cache-Control", "public, max-age=86400")
        elif path.endswith((".html", ".css", ".js")):
            self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        super().end_headers()

    def do_HEAD(self):
        if self._handle_apk_upstream(head_only=True):
            return
        super().do_HEAD()

    def do_GET(self):
        if self.path == "/healthz":
            body = b"ok\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self._handle_apk_upstream(head_only=False):
            return
        range_header = self.headers.get("Range")
        if range_header and self.path.split("?")[0].endswith(".apk"):
            path = self.translate_path(self.path.split("?")[0])
            if os.path.isfile(path):
                self._serve_range(path, range_header)
                return
        super().do_GET()

    def _handle_apk_upstream(self, head_only=False):
        clean = self.path.split("?")[0]
        if not clean.startswith("/apk/"):
            return False
        local = self.translate_path(clean)
        if not APK_UPSTREAM and os.path.isfile(local):
            return False
        if APK_REDIRECT_BASE:
            self.send_response(302)
            self.send_header(
                "Location",
                APK_REDIRECT_BASE.rstrip("/") + "/" + os.path.basename(clean),
            )
            self.end_headers()
            return True
        if not APK_UPSTREAM:
            return False
        host, _, port_s = APK_UPSTREAM.partition(":")
        port = int(port_s or "80")
        upstream_path = clean[len("/apk") :] or "/"
        conn = None
        try:
            conn = http.client.HTTPConnection(host, port, timeout=30)
            headers = {}
            if self.headers.get("Range"):
                headers["Range"] = self.headers["Range"]
            if head_only:
                conn.request("HEAD", upstream_path, headers=headers)
            else:
                conn.request("GET", upstream_path, headers=headers)
            resp = conn.getresponse()
            if resp.status >= 400:
                self.send_error(resp.status)
                return True
            self.send_response(resp.status)
            for h in (
                "Content-Type",
                "Content-Length",
                "Content-Range",
                "Accept-Ranges",
                "Last-Modified",
                "ETag",
            ):
                v = resp.getheader(h)
                if v:
                    self.send_header(h, v)
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            if not head_only:
                try:
                    while True:
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass
            return True
        except Exception:
            try:
                self.send_error(502)
            except Exception:
                pass
            return True
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def _serve_range(self, path, range_header):
        m = re.match(r"bytes=(\d*)-(\d*)$", range_header.strip())
        if not m:
            self.send_error(416)
            return
        size = os.path.getsize(path)
        start_s, end_s = m.group(1), m.group(2)
        if start_s == "" and end_s == "":
            self.send_error(416)
            return
        if start_s == "":
            length = int(end_s)
            start = max(0, size - length)
            end = size - 1
        else:
            start = int(start_s)
            end = int(end_s) if end_s else size - 1
        if start >= size or end < start:
            self.send_error(416)
            return
        end = min(end, size - 1)
        length = end - start + 1
        try:
            f = open(path, "rb")
        except OSError:
            self.send_error(404)
            return
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(length))
        self.end_headers()
        try:
            f.seek(start)
            remaining = length
            while remaining > 0:
                chunk = f.read(min(1024 * 256, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            f.close()


class ThreadingServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    os.chdir(ROOT)
    with ThreadingServer((HOST, PORT), Handler) as httpd:
        print(f"DanyStand site listening on http://{HOST}:{PORT}", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
