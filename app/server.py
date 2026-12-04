"""Small same-origin HTTP API for Xelavie Burner's local web interface."""

from __future__ import annotations

import base64
import binascii
import hmac
import ipaddress
import json
import logging
import mimetypes
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from app import VERSION

LOG = logging.getLogger("burner.http")
STATIC = Path(__file__).resolve().parent / "static"
JOB_PATH = re.compile(r"^/api/jobs/([A-Za-z0-9_-]{1,80})(/log|/continue)?$")
MAX_BODY = 16384


class BurnerServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, engine, *, auth_user=None, auth_password=None):
        self.engine = engine
        self.csrf = secrets.token_urlsafe(32)
        self.auth_user = os.environ.get("AUTH_USER", "") if auth_user is None else auth_user
        self.auth_password = os.environ.get("AUTH_PASSWORD", "") if auth_password is None else auth_password
        if bool(self.auth_user) != bool(self.auth_password):
            raise ValueError("AUTH_USER und AUTH_PASSWORD müssen gemeinsam gesetzt werden.")
        self.allowed_hosts = {"localhost", socket.gethostname().lower()}
        self.allowed_hosts.update(x.strip().lower() for x in os.environ.get("ALLOWED_HOSTS", "").split(",") if x.strip())
        self.connections = threading.BoundedSemaphore(32)
        self.inspections = threading.BoundedSemaphore(2)
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if not self.connections.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.connections.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.connections.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "XelavieBurner"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def log_message(self, fmt, *args):
        # Do not log request URLs: they may contain user filenames.
        if len(args) > 1:
            LOG.debug("HTTP %s", args[1])

    def respond(self, status, data, content_type="application/json; charset=utf-8", extra=None):
        if isinstance(data, (dict, list)):
            data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        elif isinstance(data, str):
            data = data.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def fail(self, status, message):
        self.respond(status, {"error": message})

    def host_allowed(self):
        try:
            parsed = urlsplit("//" + self.headers.get("Host", ""))
            hostname = (parsed.hostname or "").lower()
            if parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
                return False
            if hostname in self.server.allowed_hosts:
                return True
            ip = ipaddress.ip_address(hostname)
            return ip.is_loopback or (ip.is_private and not ip.is_unspecified and not ip.is_multicast)
        except ValueError:
            return False

    def authorized(self):
        if not self.host_allowed():
            self.fail(403, "Host nicht freigegeben. Hostname in ALLOWED_HOSTS eintragen.")
            return False
        if not self.server.auth_user:
            return True
        value = self.headers.get("Authorization", "")
        valid = False
        if value.startswith("Basic "):
            try:
                decoded = base64.b64decode(value[6:], validate=True)
                expected = (self.server.auth_user + ":" + self.server.auth_password).encode("utf-8")
                valid = hmac.compare_digest(decoded, expected)
            except (ValueError, binascii.Error):
                pass
        if not valid:
            self.respond(401, {"error": "Anmeldung erforderlich."}, extra={"WWW-Authenticate": 'Basic realm="Xelavie Burner", charset="UTF-8"'})
        return valid

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        parsed = urlsplit(self.path)
        path = parsed.path
        if path == "/healthz":
            self.respond(200, {"status": "ok", "version": VERSION})
            return
        if not self.authorized():
            return
        try:
            if path == "/api/state":
                self.respond(200, {
                    "version": VERSION,
                    "build_date": os.environ.get("BUILD_DATE", "2026-12-04"),
                    "revision": os.environ.get("VCS_REF", "local"),
                    "timezone": os.environ.get("TZ", "Europe/Berlin"),
                    "csrf": self.server.csrf,
                    "sources": self.server.engine.sources(),
                    "devices": self.server.engine.devices(),
                    "jobs": self.server.engine.jobs(),
                })
                return
            if path == "/api/source":
                params = parse_qs(parsed.query, max_num_fields=4)
                if list(params) != ["id"] or len(params["id"]) != 1:
                    raise ValueError("Genau eine ISO-ID ist erforderlich.")
                if not self.server.inspections.acquire(blocking=False):
                    self.fail(429, "Es laufen bereits zwei ISO-Prüfungen. Bitte kurz warten.")
                    return
                try:
                    self.respond(200, self.server.engine.inspect_source(params["id"][0]))
                finally:
                    self.server.inspections.release()
                return
            if path == "/api/jobs":
                self.respond(200, self.server.engine.jobs())
                return
            match = JOB_PATH.fullmatch(path)
            if match and match[2] != "/continue":
                job = self.server.engine.job(match[1])
                if match[2] == "/log":
                    metadata = {k: v for k, v in job.items() if k != "logs"}
                    body = json.dumps(metadata, ensure_ascii=False, indent=2) + "\n\n" + "\n".join(job.get("logs", [])) + "\n"
                    self.respond(200, body, "text/plain; charset=utf-8", {"Content-Disposition": f'attachment; filename="xelavie-burner-{match[1]}.log"'})
                else:
                    self.respond(200, job)
                return
            if path.startswith("/api/"):
                self.fail(404, "Nicht gefunden.")
                return
            if path == "/banner.png":
                target = STATIC.parent.parent / "docs" / "assets" / "xelavie-burner-banner.png"
            else:
                asset = "index.html" if path == "/" else path.removeprefix("/static/").removeprefix("/")
                if "/" in asset or "\\" in asset or asset not in {"index.html", "app.js", "style.css", "themes.css", "xelavie.png", "favicon.ico"}:
                    self.fail(404, "Nicht gefunden.")
                    return
                target = STATIC / asset
            if not target.is_file():
                self.fail(404, "Nicht gefunden.")
                return
            content_type = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            if content_type.startswith("text/") or content_type == "application/javascript":
                content_type += "; charset=utf-8"
            self.respond(200, target.read_bytes(), content_type)
        except (ValueError, FileNotFoundError) as exc:
            self.fail(400, str(exc))
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except Exception:
            LOG.exception("GET failed")
            self.fail(500, "Anfrage fehlgeschlagen. Serverprotokoll prüfen.")

    def do_POST(self):
        # Close denied POSTs because their request body has not been consumed.
        self.close_connection = True
        if not self.authorized():
            return
        origin = self.headers.get("Origin")
        if origin:
            try:
                parsed_origin = urlsplit(origin)
                origin_ok = parsed_origin.scheme in {"http", "https"} and parsed_origin.netloc.lower() == self.headers.get("Host", "").lower() and not parsed_origin.path and not parsed_origin.query and not parsed_origin.fragment
            except ValueError:
                origin_ok = False
            if not origin_ok:
                self.fail(403, "Fremde Herkunft nicht erlaubt.")
                return
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            self.fail(403, "Fremde Herkunft nicht erlaubt.")
            return
        if not hmac.compare_digest(self.headers.get("X-CSRF-Token", "").encode("utf-8"), self.server.csrf.encode("utf-8")):
            self.fail(403, "Sitzung abgelaufen. Seite neu laden.")
            return
        if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
            self.fail(415, "JSON erforderlich.")
            return
        try:
            if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1:
                raise ValueError("Ungültige Anfragegröße.")
            length = int(self.headers["Content-Length"])
            if not 0 < length <= MAX_BODY:
                self.fail(413, "Anfrage zu groß oder leer.")
                return
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError("Unvollständige Anfrage.")
            body = json.loads(raw)
            if not isinstance(body, dict):
                raise ValueError("JSON-Objekt erforderlich.")
            path = urlsplit(self.path).path
            if path == "/api/plan":
                self.respond(200, self.server.engine.plan(body))
            elif path == "/api/jobs":
                if not isinstance(body.get("token"), str) or not isinstance(body.get("confirmation"), str):
                    raise ValueError("Plan und Bestätigung fehlen.")
                self.respond(201, self.server.engine.start(body["token"], body["confirmation"]))
            else:
                match = JOB_PATH.fullmatch(path)
                if match and match[2] == "/continue":
                    self.respond(200, self.server.engine.continue_job(match[1]))
                else:
                    self.fail(404, "Nicht gefunden.")
        except (ValueError, FileNotFoundError, UnicodeDecodeError) as exc:
            self.fail(400, str(exc))
        except RuntimeError as exc:
            self.fail(409, str(exc))
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except Exception:
            LOG.exception("POST failed")
            self.fail(500, "Anfrage fehlgeschlagen. Serverprotokoll prüfen.")


def main():
    from app.backend import Engine

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    data_root = Path(os.environ.get("DATA_ROOT", "/data"))
    iso_root = Path(os.environ.get("ISO_ROOT", "/isos"))
    engine = Engine(data_root, iso_root)
    server = BurnerServer((os.environ.get("BIND_HOST", "0.0.0.0"), int(os.environ.get("PORT", "8080"))), engine)

    def stop(signum, frame):
        LOG.info("Stopping web server; in-flight jobs recover as interrupted on next start.")
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    LOG.info("Xelavie Burner %s listening on %s", VERSION, server.server_address)
    try:
        server.serve_forever(poll_interval=0.25)
    finally:
        server.server_close()
        engine.shutdown()


if __name__ == "__main__":
    main()
