import base64
import http.client
import json
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

from app.server import BurnerServer


class FakeEngine:
    def __init__(self):
        self.started = []

    def sources(self):
        return []

    def devices(self):
        return []

    def jobs(self):
        return []

    def inspect_source(self, source):
        return {"id": source, "sha256": "a" * 64}

    def job(self, id):
        return {"id": id, "status": "completed", "logs": ["Prüfung erfolgreich."]}

    def plan(self, body):
        return {"token": "test", "confirmation": "START"}

    def start(self, token, confirmation):
        self.started.append((token, confirmation))
        return {"id": "abc", "status": "running"}

    def continue_job(self, id):
        return {"id": id, "status": "running"}


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.engine = FakeEngine()
        self.server = BurnerServer(("127.0.0.1", 0), self.engine, auth_user="", auth_password="")
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)

    def request(self, path, method="GET", body=None, headers=None):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        payload = json.dumps(body).encode() if body is not None else None
        conn.request(method, path, body=payload, headers=headers or {})
        response = conn.getresponse()
        content = response.read()
        conn.close()
        return response.status, dict(response.getheaders()), content

    def post(self, path="/api/jobs", body=None, headers=None):
        return self.request(path, "POST", body or {"token": "test", "confirmation": "START"}, {"Content-Type": "application/json", "X-CSRF-Token": self.server.csrf, **(headers or {})})

    def test_state_and_health_metadata(self):
        status, headers, raw = self.request("/api/state")
        self.assertEqual(status, 200)
        state = json.loads(raw)
        self.assertEqual(state["csrf"], self.server.csrf)
        self.assertEqual(state["devices"], [])
        self.assertIn("nightly.", state["version"])
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertNotIn("csrf", json.loads(self.request("/healthz")[2]))

    def test_missing_csrf_cannot_start(self):
        status, _, _ = self.post(headers={"X-CSRF-Token": ""})
        self.assertEqual(status, 403)
        self.assertEqual(self.engine.started, [])

    def test_cross_origin_and_cross_site_blocked(self):
        self.assertEqual(self.post(headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.post(headers={"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.engine.started, [])

    def test_dns_rebinding_host_blocked(self):
        self.assertEqual(self.request("/api/state", headers={"Host": "evil.example:8080"})[0], 403)
        self.assertEqual(self.request("/api/state", headers={"Host": "user@127.0.0.1"})[0], 403)

    def test_same_origin_can_submit_but_does_not_skip_engine(self):
        host, port = self.server.server_address
        self.assertEqual(self.post(headers={"Origin": f"http://{host}:{port}"})[0], 201)
        self.assertEqual(self.engine.started, [("test", "START")])

    def test_basic_auth_protects_assets_and_api(self):
        self.server.auth_user, self.server.auth_password = "user", "secret"
        self.assertEqual(self.request("/api/state")[0], 401)
        self.assertEqual(self.request("/")[0], 401)
        self.assertEqual(self.request("/healthz")[0], 200)
        credentials = base64.b64encode(b"user:secret").decode()
        self.assertEqual(self.request("/api/state", headers={"Authorization": "Basic " + credentials})[0], 200)
        self.assertEqual(self.request("/api/state", headers={"Authorization": "Basic !!!"})[0], 401)

    def test_path_traversal_and_arbitrary_file_blocked(self):
        for path in ("/../VERSION", "/%2e%2e/VERSION", "/app/server.py", "/VERSION", "/api/unknown"):
            self.assertEqual(self.request(path)[0], 404, path)

    def test_ui_assets_have_working_routes_and_mime_types(self):
        for path, content_type in (("/static/app.js", "javascript"), ("/static/style.css", "text/css"), ("/static/themes.css", "text/css"), ("/static/xelavie.png", "image/png"), ("/banner.png", "image/png")):
            status, headers, raw = self.request(path)
            self.assertEqual(status, 200, path)
            self.assertIn(content_type, headers["Content-Type"])
            self.assertTrue(raw)
        self.assertEqual(self.request("/static/../VERSION")[0], 404)

    def test_source_id_transmitted_without_shell_interpretation(self):
        status, _, raw = self.request("/api/source?id=test%20%24%28touch%29.iso")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["id"], "test $(touch).iso")
        self.assertEqual(self.request("/api/source?id=a&id=b")[0], 400)

    def test_bad_json_and_oversized_requests_rejected(self):
        self.assertEqual(self.post(body={"token": 1})[0], 400)
        self.assertEqual(self.post(body={"token": "x" * 20000})[0], 413)
        self.assertEqual(self.post(headers={"Content-Type": "text/plain"})[0], 415)

    def test_log_download_is_attachment_with_metadata(self):
        status, headers, data = self.request("/api/jobs/abc/log")
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers["Content-Disposition"])
        self.assertIn("Prüfung erfolgreich.", data.decode())
        self.assertIn('"status": "completed"', data.decode())

    def test_partial_auth_configuration_rejected(self):
        with self.assertRaises(ValueError):
            BurnerServer(("127.0.0.1", 0), FakeEngine(), auth_user="user", auth_password="")


if __name__ == "__main__":
    unittest.main()
