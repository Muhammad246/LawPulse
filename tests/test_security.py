import io
import logging
import unittest
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import httpx
import mongomock
from fastapi.testclient import TestClient
from google.genai import errors
from pymongo.errors import AutoReconnect
from pypdf import PdfWriter
from test_analysis import SOURCE, payload, response

from app import config, database
from app.main import app
from app.routes import analysis
from app.service import gemini_analyse as provider
from app.service.document_parser import InvalidDocument, parse_upload

HEADERS = {"X-LexPulse": "1"}
CONSENT = {"X-AI-Consent": "confirmed"}
ACCOUNT = {"email": "owner@example.org", "password": "synthetic passphrase only!"}


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.multiple(config, LLM_PROVIDER="gemini", GEMINI_API_KEY="offline", GROQ_API_KEY="offline"))
        self.enterContext(patch.object(config, "DEMO", False))
        self.db = mongomock.MongoClient().test
        self.enterContext(patch.object(database, "db", self.db))
        self.enterContext(patch.object(logging.getLogger("lexpulse"), "disabled", True))
        self.generate = AsyncMock(return_value=response(payload()))
        fake = self.enterContext(patch.object(provider, "_get_client"))
        fake.return_value.aio.models.generate_content = self.generate
        database.init_db()
        self.a = TestClient(app, headers=HEADERS)
        self.b = TestClient(app, headers=HEADERS)
        self.addCleanup(self.a.close)
        self.addCleanup(self.b.close)

    def register(self):
        res = self.a.post("/auth/register", json=ACCOUNT)
        self.assertEqual(res.status_code, 201, res.text)
        return res

    def upload(self):
        result = self.a.post(
            "/contracts/upload", files={"file": ("s.txt", SOURCE, "text/plain")}
        )
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()["contract"]["id"]

    def test_password_boundaries(self):
        for password in ("abcdef", " " * 7, "x" * 129):
            data = {**ACCOUNT, "password": password}
            self.assertEqual(self.a.post("/auth/register", json=data).status_code, 422)
        self.assertEqual(self.db.lex_accounts.count_documents({}), 0)
        for index, password in enumerate(("abcdefg", "x" * 128)):
            data = {"email": f"demo{index}@example.org", "password": password}
            self.assertEqual(self.a.post("/auth/register", json=data).status_code, 201)
            self.a.post("/auth/logout")
            self.assertEqual(self.a.get("/auth/me").status_code, 401)
            self.assertEqual(self.a.post("/auth/login", json=data).status_code, 200)
        self.a.post("/auth/logout")
        data["password"] = "x" * 127 + "y"
        self.assertEqual(self.a.post("/auth/login", json=data).status_code, 401)

    def test_existing_account_hash_preserved(self):
        from app.auth import hasher

        original = hasher.hash(ACCOUNT["password"])
        self.db.lex_accounts.insert_one({"email": ACCOUNT["email"], "hash": original})
        self.assertEqual(self.a.post("/auth/login", json=ACCOUNT).status_code, 200)
        self.assertEqual(self.db.lex_accounts.find_one()["hash"], original)

    def test_session_login_expiry_logout(self):
        res = self.register()
        self.assertIn("HttpOnly", res.headers["set-cookie"])
        self.assertIn("SameSite=strict", res.headers["set-cookie"])
        self.assertTrue(
            self.db.lex_accounts.find_one()["hash"].startswith("$argon2id$")
        )
        self.assertEqual(self.a.get("/auth/me").json(), {"email": ACCOUNT["email"]})
        token = self.a.cookies.get(config.COOKIE)
        self.assertNotEqual(token, self.db.lex_sessions.find_one()["_id"])
        self.a.post("/auth/logout")
        self.assertEqual(self.db.lex_sessions.count_documents({}), 0)
        self.assertEqual(self.a.get("/contracts/").status_code, 401)
        self.assertEqual(self.a.post("/auth/login", json=ACCOUNT).status_code, 200)
        self.db.lex_sessions.update_many(
            {}, {"$set": {"expires": database.now() - timedelta(seconds=1)}}
        )
        self.assertEqual(self.a.get("/auth/me").status_code, 401)

    def test_public_probes_and_csrf(self):
        for url in ["/health", "/ready", "/"]:
            res = self.a.get(url)
            self.assertEqual(res.status_code, 200)
            self.assertIn("x-request-id", res.headers)
            self.assertEqual(res.headers["cache-control"], "no-store")
        self.assertEqual(
            self.a.post(
                "/auth/login",
                json=ACCOUNT,
                headers={"Origin": "https://invalid.example"},
            ).status_code,
            403,
        )
        self.assertEqual(
            TestClient(app).post("/auth/login", json=ACCOUNT).status_code, 403
        )
        self.assertEqual(
            self.a.post("/auth/login", content=b"a" * 17000).status_code, 413
        )
        self.assertEqual(
            self.a.post(
                "/auth/login", json={**ACCOUNT, "password": "short"}
            ).status_code,
            422,
        )
        for path in [
            "/contracts/",
            "/analysis/",
            "/analysis/123",
            "/analysis/contract/123",
        ]:
            self.assertEqual(self.a.get(path).status_code, 401)
        self.assertEqual(
            self.a.post("/analysis/analyse/123", headers=CONSENT).status_code, 401
        )
        self.assertEqual(self.a.delete("/contracts/123").status_code, 401)
        self.assertEqual(
            self.a.post(
                "/contracts/upload", files={"file": ("a.txt", SOURCE)}
            ).status_code,
            401,
        )
        self.generate.assert_not_called()

    def test_rate_limit(self):
        for _ in range(8):
            self.assertEqual(self.a.post("/auth/login", json=ACCOUNT).status_code, 401)
        self.assertEqual(self.a.post("/auth/login", json=ACCOUNT).status_code, 429)

    def test_isolation_legacy_and_delete(self):
        self.register()
        cid = self.upload()
        path = "/analysis/analyse/" + cid
        self.assertEqual(self.a.post(path).status_code, 400)
        self.generate.assert_not_called()
        review = self.a.post(path, headers=CONSENT)
        self.assertEqual(review.status_code, 200, review.text)
        saved = review.json()["analysis"]
        self.assertEqual(saved["risk_flags"][0]["clause_reference"], "2.")
        self.assertNotIn("owner_id", saved)
        aid = saved["id"]
        self.assertEqual(self.a.get("/analysis/" + aid).json()["analysis"], saved)
        self.b.post("/auth/register", json={**ACCOUNT, "email": "other@example.org"})
        for url in [
            "/contracts/" + cid,
            "/analysis/" + aid,
            "/analysis/contract/" + cid,
        ]:
            self.assertEqual(self.b.get(url).status_code, 404)
        self.assertEqual(self.b.delete("/contracts/" + cid).status_code, 404)
        self.assertEqual(self.b.post(path, headers=CONSENT).status_code, 404)
        self.assertFalse(self.b.get("/contracts/").json()["contracts"])
        self.assertFalse(self.b.get("/analysis/").json()["analyses"])
        legacy = self.db.contracts.insert_one({"filename": "legacy"}).inserted_id
        old = self.db.analysis.insert_one({"contract_id": str(legacy)}).inserted_id
        self.assertEqual(self.a.get("/contracts/" + str(legacy)).status_code, 404)
        self.assertEqual(self.a.get("/analysis/" + str(old)).status_code, 404)
        self.assertEqual(self.a.delete("/contracts/" + cid).status_code, 200)
        self.assertFalse(self.a.get("/analysis/").json()["analyses"])
        self.assertEqual(self.db.analysis.count_documents({}), 1)
        self.assertIsNotNone(self.db.contracts.find_one({"_id": legacy}))
        self.generate.assert_awaited_once()

    def test_duplicate_and_global_limits(self):
        self.register()
        cid = self.upload()
        owner = self.db.contracts.find_one()["owner_id"]
        key = analysis.active_contract(cid, owner)
        analysis.acquire(key, "held")
        path = "/analysis/analyse/" + cid
        self.assertEqual(self.a.post(path, headers=CONSENT).status_code, 409)
        self.assertEqual(self.a.delete("/contracts/" + cid).status_code, 409)
        with patch.object(config, "CONCURRENCY", 1):
            self.assertEqual(self.a.post(path, headers=CONSENT).status_code, 429)
        analysis.release(key, "held")
        with patch.object(config, "ANALYSES_PER_HOUR", 1):
            self.assertEqual(self.a.post(path, headers=CONSENT).status_code, 429)
        self.generate.assert_not_called()

    def test_provider_failures_are_private_and_retryable(self):
        self.register()
        cid = self.upload()
        path = "/analysis/analyse/" + cid
        self.generate.side_effect = RuntimeError("private information")
        res = self.a.post(path, headers=CONSENT)
        self.assertEqual(res.status_code, 502)
        self.assertNotIn("private information", res.text)
        self.assertEqual(self.db.contracts.find_one()["status"], "error")
        self.assertEqual(self.db.analysis.count_documents({}), 0)
        self.generate.side_effect = errors.ClientError(
            429, {"error": {"message": "quota"}}
        )
        self.assertEqual(self.a.post(path, headers=CONSENT).status_code, 429)
        self.assertEqual(self.generate.await_count, 2)
        self.generate.side_effect = httpx.ReadTimeout("timeout")
        self.assertEqual(self.a.post(path, headers=CONSENT).status_code, 504)
        self.assertEqual(self.generate.await_count, 3)

    def test_upload_rejections(self):
        self.register()
        for name, data in [
            ("../bad.txt", b"x"),
            ("a.exe", b"x"),
            ("a.pdf", b"x"),
            ("a.txt", b"\0binary"),
            ("a.txt", b"%PDF-1.7"),
            ("a.txt", b""),
        ]:
            result = self.a.post("/contracts/upload", files={"file": (name, data)})
            self.assertIn(result.status_code, [400, 422])
        with patch.object(config, "MAX_BYTES", 10):
            self.assertEqual(
                self.a.post(
                    "/contracts/upload", files={"file": ("a.txt", SOURCE)}
                ).status_code,
                413,
            )
        self.assertEqual(self.db.contracts.count_documents({}), 0)

    def test_pdf_limits(self):
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.add_blank_page(width=100, height=100)
        stream = io.BytesIO()
        writer.write(stream)
        with (
            patch.object(config, "MAX_PAGES", 1),
            self.assertRaisesRegex(InvalidDocument, "page limit"),
        ):
            parse_upload(stream.getvalue(), ".pdf")
        with self.assertRaisesRegex(InvalidDocument, "searchable"):
            parse_upload(stream.getvalue(), ".pdf")
        self.register()
        path = "/contracts/upload"
        result = self.a.post(path, files={"file": ("image.pdf", stream.getvalue())})
        self.assertEqual(result.status_code, 422)
        self.assertIn("searchable", result.text)
        writer.encrypt("synthetic")
        stream = io.BytesIO()
        writer.write(stream)
        with self.assertRaisesRegex(InvalidDocument, "Encrypted"):
            parse_upload(stream.getvalue(), ".pdf")

        result = self.a.post(path, files={"file": ("locked.pdf", stream.getvalue())})
        self.assertEqual(result.status_code, 422)
        self.assertIn("Encrypted", result.text)
        self.assertEqual(self.db.contracts.count_documents({}), 0)

    def test_production_origin_cookie_and_transport(self):
        with patch.multiple(
            config,
            PRODUCTION=True,
            COOKIE="__Host-lexpulse",
            ORIGINS=["https://example.org"],
        ):
            self.assertEqual(self.a.get("/health").status_code, 400)
            secured = TestClient(app, base_url="https://example.org", headers=HEADERS)
            result = secured.post("/auth/register", json=ACCOUNT)
            self.assertEqual(result.status_code, 201)
            cookie = result.headers["set-cookie"]
            self.assertIn("__Host-lexpulse=", cookie)
            self.assertIn("Secure", cookie)
            self.assertIn("HttpOnly", cookie)
            self.assertIn("strict-transport-security", result.headers)
            self.assertEqual(secured.get("/contracts/").status_code, 200)
            secured.close()

    def test_interrupted_deletion_is_private_and_retryable(self):
        self.register()
        cid = self.upload()
        saved = self.a.post("/analysis/analyse/" + cid, headers=CONSENT).json()
        with patch(
            "app.routes.contracts.finish_delete", side_effect=RuntimeError("secret")
        ):
            failed = self.a.delete("/contracts/" + cid)
        self.assertEqual(failed.status_code, 500)
        self.assertNotIn("secret", failed.text)
        self.assertEqual(self.a.get("/analysis/" + saved["id"]).status_code, 404)
        self.assertFalse(self.a.get("/contracts/").json()["contracts"])
        self.assertFalse(self.a.get("/analysis/").json()["analyses"])
        self.assertEqual(self.a.delete("/contracts/" + cid).status_code, 200)
        self.assertFalse(self.db.analysis.count_documents({}))

    def test_searchable_pdf(self):
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

        writer = PdfWriter()
        page = writer.add_blank_page(width=300, height=300)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        content = DecodedStreamObject()
        lines = " 0 -18 Td ".join(f"({line}) Tj" for line in SOURCE.splitlines())
        content.set_data(f"BT /F1 9 Tf 20 200 Td {lines} ET".encode())
        page[NameObject("/Contents")] = writer._add_object(content)
        stream = io.BytesIO()
        writer.write(stream)
        self.register()
        self.b.post("/auth/register", json={**ACCOUNT, "email": "other@example.org"})
        self.assertEqual(self.a.get("/").json()["document_mode"], "reviewed")
        for name, data, expected in (
            ("review.pdf", stream.getvalue(), SOURCE),
            ("review.txt", ("\ufeff" + SOURCE + " \u2014").encode(), SOURCE + " \u2014"),
        ):
            upload = self.a.post("/contracts/upload", files={"file": (name, data)})
            self.assertEqual(upload.status_code, 200)
            cid = upload.json()["contract"]["id"]
            path = "/contracts/" + cid
            self.assertEqual(self.a.get(path).json()["contract"]["text_content"], expected)
            self.assertEqual(self.b.get(path).status_code, 404)
            route = "/analysis/analyse/" + cid
            self.assertEqual(self.b.post(route, headers=CONSENT).status_code, 404)
            review = self.a.post(route, headers=CONSENT)
            self.assertEqual(review.status_code, 200, review.text)
            history = self.a.get("/analysis/contract/" + cid).json()["analyses"]
            self.assertEqual(history, [review.json()["analysis"]])
            self.assertEqual(self.b.get("/analysis/" + history[0]["id"]).status_code, 404)
        self.assertEqual(self.generate.await_count, 2)

    def test_failure_categories(self):
        self.register()
        path = "/analysis/analyse/" + self.upload()
        for failure, status, detail in [
            (errors.ServerError(503, {"error": {"message": "private"}}), 503, "unavailable"),
            (errors.ClientError(403, {"error": {"message": "private"}}), 502, "configuration"),
            (errors.ClientError(429, {"error": {"message": "private"}}), 429, "quota"),
            (httpx.ReadTimeout("private"), 504, "timed out"),
            ([response("{"), response("{")], 502, "Invalid AI response"),
        ]:
            self.generate.reset_mock()
            self.generate.side_effect = failure
            result = self.a.post(path, headers=CONSENT)
            self.assertEqual(result.status_code, status)
            self.assertIn(detail, result.json()["detail"])
            self.assertNotIn("private", result.text)
            if status == 503:
                self.generate.assert_awaited_once()
        self.generate.side_effect = None
        with patch.object(database, "atomic", side_effect=AutoReconnect("private")):
            result = self.a.post(path, headers=CONSENT)
            self.assertEqual(result.status_code, 503)
            self.assertIn("Check history", result.text)
            self.assertNotIn("private", result.text)
        self.assertEqual(self.db.analysis.count_documents({}), 0)

    def test_production_requires_synthetic(self):
        with patch.multiple(config, PRODUCTION=True, DOCUMENT_MODE="reviewed"):
            with self.assertRaisesRegex(RuntimeError, "synthetic"):
                config.validate()

    def test_analysis_budget_and_permanent_error(self):
        self.register()
        cid = self.upload()
        path = "/analysis/analyse/" + cid
        with patch.object(config, "MAX_CHARS", 6):
            self.assertEqual(self.a.post(path, headers=CONSENT).status_code, 422)
        self.generate.assert_not_called()
        self.generate.side_effect = errors.ClientError(
            400, {"error": {"message": "secret"}}
        )
        result = self.a.post(path, headers=CONSENT)
        self.assertEqual(result.status_code, 502)
        self.assertNotIn("secret", result.text)
        self.generate.assert_awaited_once()

    def test_synthetic_mode_checks_both_boundaries(self):
        self.register()
        with patch.object(config, "DEMO", True):
            self.assertEqual(self.a.get("/").json()["document_mode"], "synthetic")
            denied = self.a.post("/contracts/upload", files={"file": ("sample.pdf", b"%PDF-")})
            self.assertEqual(denied.status_code, 403)
            items = self.a.get("/").json()["demo_samples"]
            self.assertEqual(len(items), 8)
            item = items[2]
            invalid = self.a.post(
                "/contracts/upload",
                files={"file": ("test.txt", item["text"] + " added text")},
            )
            self.assertEqual(invalid.status_code, 403)
            result = self.a.post(
                "/contracts/upload", files={"file": ("untrusted.txt", item["text"])}
            )
            doc = result.json()["contract"]
            self.assertEqual(doc["original_name"], item["name"])
            route = "/analysis/analyse/" + doc["id"]
            self.assertEqual(self.a.post(route, headers=CONSENT).status_code, 200)
            self.db.contracts.update_one(
                {}, {"$set": {"text_content": "not an approved sample"}}
            )
            self.assertEqual(self.a.post(route, headers=CONSENT).status_code, 403)
            self.generate.assert_awaited_once()

    def test_legacy_records_stay_unclaimed(self):
        contract = self.db.contracts.insert_one(
            {"filename": "historical", "owner_id": None}
        ).inserted_id
        record = self.db.analysis.insert_one({"contract_id": str(contract)}).inserted_id
        self.register()
        self.assertFalse(self.a.get("/contracts/").json()["contracts"])
        self.assertFalse(self.a.get("/analysis/").json()["analyses"])
        self.assertEqual(
            self.a.post(
                "/analysis/analyse/" + str(contract), headers=CONSENT
            ).status_code,
            404,
        )
        self.assertEqual(self.a.delete("/contracts/" + str(contract)).status_code, 404)
        self.assertIsNone(self.db.contracts.find_one({"_id": contract})["owner_id"])
        self.assertNotIn("owner_id", self.db.analysis.find_one({"_id": record}))
        self.generate.assert_not_called()

    def test_upload_handle_cleanup(self):
        from tempfile import SpooledTemporaryFile

        handles = []

        def capture(*args, **kwargs):
            handle = SpooledTemporaryFile(*args, **kwargs)  # noqa: SIM115 - Starlette owns and must close it
            handles.append(handle)
            return handle

        self.register()
        with patch("starlette.formparsers.SpooledTemporaryFile", capture):
            self.upload()
            failure = self.a.post(
                "/contracts/upload",
                files={"file": ("x.txt", b"binary\x00" + b"x" * 1100000)},
            )
            self.assertEqual(failure.status_code, 422)
        self.assertEqual(len(handles), 2)
        self.assertTrue(all(f.closed for f in handles))

    def test_production_mongo_settings(self):
        from unittest.mock import MagicMock

        host = "mongodb://user:placeholder@localhost/"
        with patch.multiple(
            config,
            PRODUCTION=True,
            ORIGINS=["https://app.example.org"],
            DOCUMENT_MODE="synthetic",
            GEMINI_API_KEY="offline",
            MONGODB_URI=host + "?tls=true",
        ):
            config.validate()
            for uri in (
                "mongodb://localhost/?tls=true",
                host,
                host + "?tls=false",
                host + "?tls=true&tlsAllowInvalidHostnames=true",
                host + "?tls=true&tlsAllowInvalidCertificates=true",
                host + "?tls=true&tlsInsecure=true",
            ):
                with (
                    patch.object(config, "MONGODB_URI", uri),
                    self.assertRaises(RuntimeError),
                ):
                    config.validate()
            fake = MagicMock()
            with patch.object(database, "db", fake):
                fake.command.return_value = {"ok": 1}
                self.assertRaises(RuntimeError, database.check_connection)
                fake.command.return_value = {
                    "setName": "test",
                    "logicalSessionTimeoutMinutes": 30,
                }
                database.check_connection()
                fake.contracts.find_one.assert_called_once()
            with patch.object(database, "client") as client:
                session = client.start_session.return_value.__enter__.return_value
                session.with_transaction.side_effect = lambda callback: callback(
                    session
                )
                self.assertIs(database.atomic(lambda current: current), session)


    def test_groq_synthetic_review(self):
        import json
        from app.service import groq_analyse
        from test_groq import completion, mock_client, wire_payload

        requests = []

        def handler(request):
            requests.append(json.loads(request.content))
            return completion(wire_payload())

        self.register()
        with (
            patch.multiple(config, LLM_PROVIDER="groq", DEMO=True, GROQ_MODEL="openai/gpt-oss-120b"),
            patch.object(groq_analyse, "client", lambda: mock_client(handler)),
        ):
            self.assertEqual(self.a.get("/").json()["llm_provider"], "groq")
            cid = self.upload()
            path = "/analysis/analyse/" + cid
            self.assertEqual(self.a.post(path, headers=CONSENT).status_code, 400)
            headers = {"X-AI-Consent": "confirmed:groq"}
            result = self.a.post(path, headers=headers)
            self.assertEqual(result.status_code, 200, result.text)
            saved = self.a.get("/analysis/contract/" + cid).json()["analyses"]
            self.assertEqual(saved, [result.json()["analysis"]])
            self.assertEqual(saved[0]["risk_flags"][0]["clause_reference"], "2.")
            self.assertEqual(self.a.post(path, headers=headers).status_code, 429)
        self.generate.assert_not_called()
        self.assertEqual(len(requests), 1)
        wire = requests[0]
        self.assertEqual(wire["model"], "openai/gpt-oss-120b")
        self.assertEqual(wire["messages"][0]["content"], groq_analyse.CONTRACT_ANALYSIS_PROMPT)
        self.assertEqual(json.loads(wire["messages"][1]["content"])["document_text"], SOURCE)
        self.assertEqual(wire["response_format"]["type"], "json_schema")
        self.assertTrue(wire["response_format"]["json_schema"]["strict"])
        self.assertEqual(wire["response_format"]["json_schema"]["schema"], groq_analyse.SCHEMA)

    def test_groq_http_deadlines(self):
        import asyncio
        import json
        from app.service import groq_analyse
        from test_groq import completion, mock_client, wire_payload

        self.register()
        path = "/analysis/analyse/" + self.upload()
        headers = {"X-AI-Consent": "confirmed:groq"}
        calls = []

        async def handler(request):
            calls.append(request)
            # Advance only this test server event loop's clock, including the
            # real asyncio timers, without changing the host clock.
            loop = asyncio.get_running_loop()
            original = loop.time
            with patch.object(loop, "time", lambda: original() + delay):
                await asyncio.sleep(0.005)
            return completion(wire_payload())

        with (
            patch.multiple(config, LLM_PROVIDER="groq", DEMO=True,
                           PROVIDER_SECONDS=120, ANALYSIS_SECONDS=155),
            patch.object(groq_analyse, "client", lambda: mock_client(handler)),
            patch.object(logging.getLogger("lexpulse"), "info") as logged,
        ):
            for index, delay in enumerate([10, 45, 60, 90, 130, 160]):
                with self.subTest(delay=delay):
                    # Isolated per-minute buckets for the virtual test cases.
                    self.db.lex_limits.delete_many({})
                    result = self.a.post(path, headers=headers)
                    self.assertEqual(result.status_code, 200 if delay < 125 else 504)
                    self.assertEqual(len(calls), index + 1)
                    self.assertEqual(self.db.lex_slots.count_documents({}), 0)
                    self.assertNotIn("lease", self.db.contracts.find_one())
                    self.assertEqual(self.db.analysis.count_documents({}), min(4, index + 1))
                    record = json.loads(logged.call_args.args[0])
                    self.assertEqual(record["attempts"], 1)
                    self.assertIn("provider_ms", record)
                    if delay < 125:
                        self.assertIn("validation_ms", record)
                        self.assertIn("persistence_ms", record)
                    else:
                        self.assertEqual(record["timeout_source"],
                                         "provider_deadline" if delay == 130 else "analysis_deadline")
                    self.assertNotIn(SOURCE, str(record))

    def test_groq_document_scope_through_authenticated_review(self):
        from app.service import groq_analyse
        from test_groq import completion, mock_client, wire_payload

        self.register()
        text = SOURCE + "\n" + "\n".join(
            f"{i}. Atlas shall supply the monthly report to Birch within five days."
            for i in range(3, 153)
        )
        self.assertEqual(len(text.split()), 1823)
        upload = self.a.post("/contracts/upload", files={"file": ("medium.txt", text)})
        cid = upload.json()["contract"]["id"]
        path = "/analysis/analyse/" + cid
        protection = {
            "title": "Transition", "importance": "medium",
            "explanation": "No transition obligation.", "recommendation": "Discuss handover.",
        }
        with patch.object(config, "LLM_PROVIDER", "groq"):
            for scenario in (
                "partial", "contradiction", "flag", "fabrication", "complete",
                "false_contract", "unknown_contract", "null_summary", "blank_summary",
                "absent_summary", "conflicting_summary", "complete_without_summary",
            ):
                with self.subTest(scenario=scenario):
                    self.db.lex_limits.delete_many({})
                    data = wire_payload()
                    doc = data["document_validation"]
                    if scenario in ("complete", "complete_without_summary"):
                        doc["missing_protections"] = [protection]
                    else:
                        doc.update(document_status="incomplete", limitations=["Only a fragment is available."])
                        doc.pop("missing_protections")
                    if scenario == "false_contract":
                        doc["is_contract"] = False
                    if scenario == "unknown_contract":
                        doc["is_contract"] = None
                    if scenario in ("null_summary", "complete_without_summary"):
                        doc["summary"] = None
                    if scenario == "blank_summary":
                        doc["summary"] = "   "
                    if scenario == "absent_summary":
                        doc.pop("summary")
                    if scenario == "conflicting_summary":
                        data["summary"] = "Conflicting assessment."
                    if scenario == "contradiction":
                        doc["missing_protections"] = [protection]
                    if scenario == "flag":
                        data["risk_flags"][0]["risk_category"] = "missing_protection"
                    if scenario == "fabrication":
                        data["risk_flags"][0]["supporting_text"] = "fabricated evidence"
                    before = self.db.analysis.count_documents({})
                    with patch.object(groq_analyse, "client", lambda: mock_client(
                        lambda request: completion(data)
                    )):
                        result = self.a.post(path, headers={"X-AI-Consent": "confirmed:groq"})
                    self.assertEqual(self.db.lex_slots.count_documents({}), 0)
                    self.assertNotIn("lease", self.db.contracts.find_one())
                    if scenario not in ("partial", "complete"):
                        self.assertEqual(result.status_code, 502)
                        self.assertEqual(self.db.analysis.count_documents({}), before)
                        continue
                    self.assertEqual(result.status_code, 200, result.text)
                    review = result.json()["analysis"]
                    self.assertEqual(review["document_validation"]["document_status"], doc["document_status"])
                    self.assertIs(review["document_validation"]["is_contract"], True)
                    self.assertEqual(review["summary"], doc["summary"])
                    self.assertNotIn("summary", review["document_validation"])
                    self.assertNotIn("missing_protections", review["document_validation"])
                    self.assertEqual(review["missing_protections"], [protection] if scenario == "complete" else [])
                    self.assertEqual(review["risk_flags"][0]["supporting_text"], data["risk_flags"][0]["supporting_text"])
                    history = self.a.get("/analysis/contract/" + cid).json()["analyses"]
                    self.assertIn(review, history)
        self.generate.assert_not_called()

    def test_groq_unreviewable_classifications(self):
        from app.service import groq_analyse
        from test_groq import completion, mock_client, wire_payload

        self.register()
        with patch.multiple(config, LLM_PROVIDER="groq", DEMO=True):
            samples = self.a.get("/").json()["demo_samples"]
            for status, flag, item in (
                ("non_contract", False, samples[6]),
                ("insufficient", None, samples[5]),
            ):
                upload = self.a.post("/contracts/upload", files={"file": ("case.txt", item["text"])})
                path = "/analysis/analyse/" + upload.json()["contract"]["id"]
                for invalid in (None, "summary", "is_contract"):
                    with self.subTest(status=status, invalid=invalid):
                        self.db.lex_limits.delete_many({})
                        data = wire_payload()
                        data.update(
                            contract_type=None, parties=[], key_clauses=[], risk_flags=[],
                            recommendations=[], overall_risk_level="undetermined",
                            overall_risk_reason="No reviewable agreement.",
                        )
                        doc = data["document_validation"]
                        doc.pop("missing_protections")
                        doc.pop("summary")
                        doc.update(document_status=status,
                                   limitations=["No reviewable agreement."])
                        if invalid:
                            doc[invalid] = True if invalid == "is_contract" else "Invented summary."
                        before = self.db.analysis.count_documents({})
                        with patch.object(groq_analyse, "client", lambda: mock_client(
                            lambda request: completion(data)
                        )):
                            result = self.a.post(path, headers={"X-AI-Consent": "confirmed:groq"})
                        if invalid:
                            self.assertEqual(result.status_code, 502)
                            self.assertEqual(self.db.analysis.count_documents({}), before)
                        else:
                            self.assertEqual(result.status_code, 200, result.text)
                            review = result.json()["analysis"]
                            self.assertIsNone(review["summary"])
                            self.assertIs(review["document_validation"]["is_contract"], flag)
                            self.assertEqual(review["risk_flags"], [])
        self.generate.assert_not_called()

    def test_groq_generation_rejection_and_output_headroom(self):
        import json
        from app.service import groq_analyse as groq
        from test_groq import completion, mock_client, wire_payload

        self.register()
        text = (SOURCE + " Birch must provide a monthly report within five days." * 25
                + " Birch must pay PKR 100 in 30 days." * 18 + " payment" * 44).ljust(2480)
        self.assertEqual(len(text), 2480)
        self.assertEqual(groq.count_tokens(json.dumps(text)[1:-1]), 544)
        upload = self.a.post("/contracts/upload", files={"file": ("fixture.txt", text)})
        path = "/analysis/analyse/" + upload.json()["contract"]["id"]
        with (patch.multiple(config, LLM_PROVIDER="groq", OUTPUT_TOKENS=4608, GROQ_TPM=8000),
              patch.object(logging.getLogger("lexpulse"), "info") as logged):
            for reason, rejected in [
                ("malformed_json", '{"private":'),
                ("schema_mismatch", '{"private":true}'),
                ("unclassified", None),
                ("passed", None),
            ]:
                self.db.lex_limits.delete_many({})
                sent = []

                def handler(request):
                    sent.append(json.loads(request.content))
                    if reason == "passed":
                        return completion(wire_payload())
                    return httpx.Response(400, json={"error": {
                        "code": "json_validate_failed", "message": "private",
                        "failed_generation": rejected,
                    }})

                with patch.object(groq, "client", lambda: mock_client(handler)):
                    response = self.a.post(path, headers={"X-AI-Consent": "confirmed:groq"})
                self.assertEqual(len(sent), 1)
                self.assertTrue(sent[0]["response_format"]["json_schema"]["strict"])
                self.assertEqual(sent[0]["max_completion_tokens"], 4608)
                self.assertEqual(json.loads(sent[0]["messages"][1]["content"])["document_text"], text)
                self.assertEqual(self.db.lex_slots.count_documents({}), 0)
                if reason == "passed":
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertEqual(self.db.analysis.count_documents({}), 1)
                    continue
                self.assertEqual(response.status_code, 502)
                self.assertEqual(self.db.analysis.count_documents({}), 0)
                diagnostic = logged.call_args.args[0]
                self.assertNotIn("private", diagnostic + response.text)
                self.assertNotIn("extracted text", response.text)
                self.assertIn(response.headers["X-Request-ID"], response.text)
                self.assertEqual(json.loads(diagnostic)["generation_reason"], reason)
        self.generate.assert_not_called()

    def test_manual_provider_switch_requires_fresh_consent(self):
        from app.service import groq_analyse
        from test_groq import mock_client

        self.assertEqual(self.a.get("/analysis/providers").status_code, 401)
        self.register()
        calls = []

        def unavailable(request):
            calls.append(request)
            return httpx.Response(503, json={"error": {"message": "private"}})

        with patch.object(config, "LLM_PROVIDER", "groq"), patch.object(
            groq_analyse, "client", lambda: mock_client(unavailable)
        ):
            info = self.a.get("/analysis/providers").json()
            self.assertEqual(info["providers"], ["groq", "gemini"])
            self.assertEqual(info["default"], "groq")
            path = "/analysis/analyse/" + self.upload()
            groq = {"X-AI-Consent": "confirmed:groq"}
            gemini = {"X-AI-Consent": "confirmed:gemini"}
            self.assertEqual(self.a.post(path + "?provider=other", headers=groq).status_code, 400)
            self.assertEqual(self.a.post(path + "?provider=groq", headers=groq).status_code, 503)
            self.assertEqual(self.a.post(path + "?provider=gemini", headers=groq).status_code, 400)
            self.generate.assert_not_called()
            with patch.object(config, "GEMINI_API_KEY", ""):
                self.assertEqual(self.a.get("/analysis/providers").json()["providers"], ["groq"])
                self.assertEqual(self.a.post(path + "?provider=gemini", headers=gemini).status_code, 503)
            result = self.a.post(path + "?provider=gemini", headers=gemini)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(self.db.analysis.count_documents({}), 1)
            self.assertEqual(config.LLM_PROVIDER, "groq")
            self.generate.assert_awaited_once()
            self.assertEqual(len(calls), 1)

    def test_gemini_output_limit_with_groq_default(self):
        import json
        from google.genai import types

        self.register()
        path = "/analysis/analyse/" + self.upload() + "?provider=gemini"
        headers = {"X-AI-Consent": "confirmed:gemini"}
        truncated = response('{"summary":', "MAX_TOKENS")
        truncated.usage_metadata = types.GenerateContentResponseUsageMetadata(
            prompt_token_count=1621, candidates_token_count=172, thoughts_token_count=4420,
        )
        with (
            patch.multiple(config, LLM_PROVIDER="groq", OUTPUT_TOKENS=4608,
                           GEMINI_OUTPUT_TOKENS=12288, GEMINI_THINKING_LEVEL="LOW"),
            patch.object(logging.getLogger("lexpulse"), "info") as logged,
        ):
            self.generate.return_value = truncated
            failed = self.a.post(path, headers=headers)
            self.assertEqual(failed.status_code, 502)
            self.assertIn("output limit", failed.json()["detail"])
            self.assertNotIn("extracted text", failed.text)
            self.generate.assert_awaited_once()
            log = json.loads(logged.call_args.args[0])
            self.assertEqual(log["finish_reason"], "MAX_TOKENS")
            self.assertEqual(log["error_class"], "output_limit")
            self.assertEqual(log["reasoning_tokens"], 4420)
            self.assertEqual(log["completion_tokens"], 172)
            self.assertEqual(self.db.analysis.count_documents({}), 0)
            self.assertEqual(self.db.lex_slots.count_documents({}), 0)
            self.assertNotIn("lease", self.db.contracts.find_one())
            self.generate.return_value = response(payload())
            result = self.a.post(path, headers=headers)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(self.generate.await_count, 2)
            options = self.generate.await_args.kwargs["config"]
            self.assertEqual(options.max_output_tokens, 12288)
            self.assertEqual(options.thinking_config.thinking_level, types.ThinkingLevel.LOW)
            self.assertEqual(json.loads(logged.call_args.args[0])["finish_reason"], "STOP")
            self.assertEqual(self.db.analysis.count_documents({}), 1)
