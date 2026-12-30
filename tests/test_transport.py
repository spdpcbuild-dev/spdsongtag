"""Reverse-proxy authority and origin checks using synthetic local configuration."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from spdsongtag.config import Config, authority_parts
from spdsongtag.api import create_app


class TransportTests(unittest.TestCase):
    def config(self, secure=False):
        return Config(Path("/music"), Path("/data"), allowed_hosts=("music.example.test", "localhost:18787", "[::1]"), secure_cookie=secure)

    def test_explicit_hosts_and_ports(self):
        cfg = self.config()
        for value in ("music.example.test", "MUSIC.EXAMPLE.TEST:443", "localhost:18787", "[::1]:8080"):
            self.assertTrue(cfg.host_allowed(value), value)
        for value in ("evil.example.test", "localhost:18788", "localhost", "music.example.test@evil.example.test",
                      "music.example.test/path", "music.example.test:", "music.example.test:65536",
                      "music.example.test:0", "[::1]evil", "http://music.example.test", "*.example.test"):
            self.assertFalse(cfg.host_allowed(value), value)
        self.assertIsNone(authority_parts("music.example.test\n"))
        with self.assertRaises(ValueError):
            Config(Path("/music"), Path("/data"), allowed_hosts=("*",))

    def test_origin_exact_authority_and_https(self):
        cfg = self.config(secure=True)
        for origin, host in (("https://music.example.test", "music.example.test"),
                             ("https://music.example.test", "music.example.test:443"),
                             ("https://localhost:18787", "localhost:18787"),
                             ("https://[::1]:8080", "[::1]:8080")):
            self.assertTrue(cfg.origin_allowed(origin, host), (origin, host))
        for origin in ("http://music.example.test", "https://evil.example.test", "null", "https://music.example.test/path",
                       "https://music.example.test:444", "https://music.example.test#x", "https://x@music.example.test"):
            self.assertFalse(cfg.origin_allowed(origin, "music.example.test"), origin)
        self.assertTrue(cfg.origin_allowed(None, "music.example.test"))
        self.assertFalse(cfg.origin_allowed(None, "untrusted.test"))

    def test_existing_env_defaults(self):
        with patch.dict(os.environ, {"SPDTAG_ALLOWED_HOSTS": " MUSIC.example.test , localhost:18787",
                                    "SPDTAG_WRITE_ENABLED":"true", "SPDTAG_SECURE_COOKIE":"true"}, clear=True):
            cfg = Config.from_env()
        self.assertTrue(cfg.secure_cookie)
        self.assertTrue(cfg.write_enabled)
        self.assertTrue(cfg.host_allowed("music.example.test"))
        self.assertTrue(cfg.host_allowed("localhost:18787"))

    def test_origin_on_setup_and_login_and_csrf(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "music"
            root.mkdir()
            cfg = Config(root, Path(tmp)/"data", allowed_hosts=("music.example.test",), secure_cookie=True)
            app = create_app(cfg, start_worker=False)
            with TestClient(app, base_url="https://music.example.test") as c:
                payload = {"username":"test-admin","password":"fixture-password-123"}
                self.assertEqual(c.get("/health", headers={"Host":"attacker.test"}).status_code, 400)
                self.assertEqual(c.post("/api/setup", json=payload, headers={"Origin":"https://attacker.test"}).status_code, 403)
                login = c.post("/api/setup", json=payload, headers={"Origin":"https://music.example.test"})
                self.assertEqual(login.status_code, 200, login.text)
                self.assertIn("Secure", login.headers["set-cookie"])
                self.assertIn("HttpOnly", login.headers["set-cookie"])
                csrf = login.json()["csrf"]
                self.assertEqual(c.post("/api/logout", json={}, headers={"Origin":"https://attacker.test", "X-CSRF-Token":csrf}).status_code, 403)
                self.assertEqual(c.post("/api/logout", json={}, headers={"Origin":"https://music.example.test"}).status_code, 403)
                self.assertEqual(c.post("/api/logout", json={}, headers={"Origin":"https://music.example.test", "X-CSRF-Token":csrf}).status_code, 200)
                self.assertEqual(c.post("/api/login", json=payload, headers={"Origin":"http://music.example.test"}).status_code, 403)
                self.assertEqual(c.post("/api/login", json=payload, headers={"Origin":"https://music.example.test"}).status_code, 200)
