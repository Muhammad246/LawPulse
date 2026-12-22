"""Offline Render profile checks. No connection to Atlas or any model."""
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml
from fastapi.testclient import TestClient

from app import config, database
from app.main import app

ROOT = Path(__file__).resolve().parents[1]


class DeploymentTests(unittest.TestCase):
    def test_blueprint_in_clean_production_process(self):
        service, = yaml.safe_load((ROOT / "render.yaml").read_text())["services"]
        self.assertEqual(service["autoDeployTrigger"], "off")
        self.assertEqual(service["healthCheckPath"], "/ready")
        inputs = {entry["key"] for entry in service["envVars"] if entry.get("sync") is False}
        values = {item["key"]: item["value"] for item in service["envVars"] if "value" in item}
        self.assertEqual(inputs, {"MONGODB_URI", "CORS_ORIGINS", "FORWARDED_ALLOW_IPS", "GROQ_API_KEY"})
        self.assertTrue(inputs.isdisjoint(values))
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"SYSTEMROOT", "PATH", "TEMP", "TMP", "WINDIR", "HOME"}}
        env.update(values, RENDER="true", GROQ_API_KEY="offline",
                   MONGODB_URI="mongodb://test:offline@localhost/?tls=true&retryWrites=true&w=majority",
                   CORS_ORIGINS="https://app.example.org", FORWARDED_ALLOW_IPS="192.0.2.1")
        check = """
from app import config, demo
from app.main import app
from app.service.providers import available_providers
config.validate()
assert config.ON_RENDER and config.PRODUCTION and config.DEMO
assert config.LLM_PROVIDER == 'groq' and available_providers() == ['groq']
assert config.DB_NAME == 'lawpulse' and config.GROQ_MODEL == 'openai/gpt-oss-120b'
assert config.PROVIDER_SECONDS == 65 and config.ANALYSIS_SECONDS == 100
assert len(demo.samples()) == 8 and app.openapi_url is None
assert config.COOKIE.startswith('__Host-')
from fastapi.testclient import TestClient
api = TestClient(app, base_url='https://api.example.org')
def preflight(origin):
    return api.options('/analysis/analyse/test', headers={
        'Origin': origin, 'Access-Control-Request-Method': 'POST',
        'Access-Control-Request-Headers': 'x-lexpulse,x-ai-consent,content-type'})
allowed = preflight('https://app.example.org')
assert allowed.status_code == 200
assert allowed.headers['access-control-allow-origin'] == 'https://app.example.org'
assert allowed.headers['access-control-allow-credentials'] == 'true'
blocked = preflight('https://preview.vercel.app')
assert blocked.status_code == 400 and 'access-control-allow-origin' not in blocked.headers
api.close()
"""
        subprocess.run([sys.executable, "-c", check], env=env, cwd=ROOT, check=True, timeout=45)

    def test_readiness_and_https(self):
        api = TestClient(app)
        self.addCleanup(api.close)
        with patch.multiple(config, PRODUCTION=True, ON_RENDER=True), patch.object(
            database, "check_connection"
        ) as probe:
            self.assertEqual(api.get("/ready").status_code, 200)
            probe.side_effect = RuntimeError("private")
            failed = api.get("/ready")
            self.assertEqual(failed.status_code, 503)
            self.assertNotIn("private", failed.text)
            self.assertEqual(api.get("/ready", headers={"Cookie": "session=fake"}).status_code, 400)
            self.assertEqual(api.get("/auth/me").status_code, 400)
            self.assertEqual(api.post("/auth/login").status_code, 400)
            self.assertEqual(api.get("/").status_code, 400)

    def test_render_rejects_unrestricted_proxy_trust(self):
        with patch.multiple(config, PRODUCTION=True, ON_RENDER=True, ANALYSIS_SECONDS=100, DOCUMENT_MODE="synthetic"):
            for value in ("", "*", "127.0.0.1,*", "0.0.0.0/0", "::/0"):
                with patch.dict(os.environ, FORWARDED_ALLOW_IPS=value):
                    with self.assertRaisesRegex(RuntimeError, "FORWARDED_ALLOW_IPS"):
                        config.validate()
    def test_atlas_srv_and_replica_checks(self):
        from unittest.mock import MagicMock
        import mongomock

        uri = "mongodb+srv://demo:offline@cluster.example.org/?authSource=admin&tls=true&retryWrites=true&w=majority"
        with patch.multiple(config, PRODUCTION=True, ON_RENDER=False, MONGODB_URI=uri,
                            DOCUMENT_MODE="synthetic", DB_NAME="lawpulse", LLM_PROVIDER="groq",
                            GROQ_API_KEY="offline", ORIGINS=["https://demo.vercel.app"]), patch(
            "pymongo.synchronous.uri_parser._SrvResolver"
        ) as resolver:
            resolver.return_value.get_hosts.return_value = [("node.example.org", 27017)]
            resolver.return_value.get_options.return_value = None
            config.validate()
            resolver.return_value.get_hosts.assert_called_once()
            db = mongomock.MongoClient().lawpulse
            with patch.object(database, "db", db), patch.object(db, "command") as command:
                command.return_value = {}
                with self.assertRaisesRegex(RuntimeError, "replica set"):
                    database.check_connection()
                command.return_value = {"setName": "rs0", "logicalSessionTimeoutMinutes": 30}
                database.init_db()
                database.init_db()
                self.assertTrue(db.lex_accounts.index_information()["email_1"]["unique"])
                self.assertTrue(db.contracts.index_information()["filename_1"]["unique"])
                self.assertIn("owner_id_1_contract_id_1__id_-1", db.analysis.index_information())
                for col in (db.lex_sessions, db.lex_limits, db.lex_slots):
                    self.assertEqual(col.index_information()["expires_1"]["expireAfterSeconds"], 0)
            with patch.object(database, "client", MagicMock()) as client:
                callback = MagicMock()
                database.atomic(callback)
                client.start_session.return_value.__enter__.return_value.with_transaction.assert_called_once_with(callback)

    def test_proxy_deadline(self):
        with patch.multiple(config, ON_RENDER=True, PRODUCTION=True, ANALYSIS_SECONDS=155):
            with self.assertRaisesRegex(RuntimeError, "PROVIDER_SECONDS"):
                config.validate()

    def test_same_origin_session_through_rewrite(self):
        import json
        import mongomock

        rewrite = json.loads((ROOT / "frontend/vercel.json").read_text())["rewrites"][0]
        self.assertEqual(rewrite["source"], "/api/:path*")
        self.assertRegex(rewrite["destination"], r"^https://[a-z0-9.-]+/:path\*$")

        async def proxy(scope, receive, send):
            self.assertTrue(scope["path"].startswith("/api/"))
            path = scope["path"][4:]
            await app(dict(scope, path=path, raw_path=path.encode()), receive, send)

        origin = "https://demo.vercel.app"
        with patch.multiple(config, PRODUCTION=True, COOKIE="__Host-lexpulse", ORIGINS=[origin]), patch.object(
            database, "db", mongomock.MongoClient().lawpulse
        ):
            api = TestClient(proxy, base_url=origin, headers={"Origin": origin})
            self.addCleanup(api.close)
            account = {"email": "demo@example.org", "password": "synthetic example only"}
            self.assertEqual(api.post("/api/auth/register", json=account).status_code, 403)
            api.headers["X-LexPulse"] = "1"
            registered = api.post("/api/auth/register", json=account)
            self.assertEqual(registered.status_code, 201)
            cookie = registered.headers["set-cookie"].lower()
            for flag in ("secure", "httponly", "samesite=strict", "path=/", "__host-lexpulse="):
                self.assertIn(flag, cookie)
            self.assertNotIn("domain=", cookie)
            self.assertEqual(api.get("/api/auth/me").status_code, 200)
            self.assertEqual(api.post("/api/auth/logout", headers={"Origin": "https://other.vercel.app"}).status_code, 403)
            self.assertEqual(api.get("/api/contracts/").status_code, 200)
            self.assertEqual(api.post("/api/auth/logout").status_code, 200)
            self.assertNotIn(config.COOKIE, api.cookies)
            self.assertEqual(api.get("/api/auth/me").status_code, 401)
            self.assertEqual(api.post("/api/auth/login", json=account).status_code, 200)
            self.assertEqual(api.get("/api/auth/me").status_code, 200)
