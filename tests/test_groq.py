import json
import unittest
from unittest.mock import patch

import groq
import httpx

from app import config, demo
from app.service import groq_analyse as service
from app.service.evidence import AnalysisError
from app.service.provider_common import ProviderError
from test_analysis import SOURCE, payload


def mock_client(handler):
    return groq.AsyncGroq(
        api_key="offline-only", max_retries=0, base_url="https://mock.invalid",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


def wire_payload():
    data = payload()
    data["document_validation"].pop("is_contract")
    data["document_validation"]["summary"] = data.pop("summary")
    data["document_validation"]["missing_protections"] = data.pop("missing_protections")
    return data


def completion(data, finish="stop"):
    return httpx.Response(200, json={
        "id": "offline", "model": "openai/gpt-oss-120b", "created": 1,
        "object": "chat.completion",
        "choices": [{"index": 0, "finish_reason": finish, "message": {
            "role": "assistant", "content": json.dumps(data),
        }}],
    })


class GroqTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(config, "GROQ_MODEL", "openai/gpt-oss-120b"))
        self.enterContext(patch.object(service, "limit"))
        self.enterContext(patch.multiple(config, GROQ_TPM=8000, GROQ_TPD=200000, OUTPUT_TOKENS=3072))

    def test_strict_nested_schema(self):
        schema = service.SCHEMA

        def visit(node):
            if "enum" in node:
                self.assertTrue(all(isinstance(x, str) for x in node["enum"]))
            if "$ref" in node:
                self.assertIn(node["$ref"].split("/")[-1], schema["$defs"])
            self.assertFalse({"pattern", "minLength", "default", "format"} & node.keys())
            if node.get("type") == "object":
                self.assertIs(node["additionalProperties"], False)
                self.assertEqual(set(node["required"]), set(node["properties"]))
                for child in node["properties"].values():
                    visit(child)
            for child in node.get("anyOf", []):
                visit(child)
            if "items" in node:
                visit(node["items"])

        visit(schema)
        for definition in schema["$defs"].values():
            visit(definition)
        self.assertIn("title", schema["$defs"]["MissingProtection"]["properties"])
        self.assertNotIn("summary", schema["properties"])
        self.assertEqual(service.strict_schema({"anyOf": [
            {"type": "number"}, {"type": "integer"},
        ]}), {"type": "number"})

    def test_document_scope_branches(self):
        schema = service.SCHEMA
        branches = schema["$defs"]["DocumentValidation"]["anyOf"]
        self.assertNotIn("missing_protections", schema["properties"])
        seen = set()
        for branch in branches:
            fields = branch["properties"]
            self.assertNotIn("is_contract", fields)
            for status in fields["document_status"]["enum"]:
                self.assertNotIn(status, seen)
                seen.add(status)
                if status in ("complete", "incomplete"):
                    self.assertEqual(fields["summary"], {"type": "string"})
                else:
                    self.assertNotIn("summary", fields)
                self.assertEqual("missing_protections" in fields, status == "complete")
        self.assertEqual(seen, {"complete", "incomplete", "insufficient", "non_contract"})
        categories = schema["$defs"]["RiskFlag"]["properties"]["risk_category"]["enum"]
        self.assertNotIn("missing_protection", categories)

    async def test_errors_and_attempt_counts(self):
        for status, expected, attempts in [
            (400, 502, 1), (401, 502, 1), (403, 502, 1), (413, 413, 1),
            (429, 429, 1), (500, 503, 1), (503, 503, 1), (504, 504, 1),
        ]:
            calls = []

            def handler(request):
                calls.append(request)
                return httpx.Response(status, json={"error": {"message": "private"}})

            with patch.object(service, "client", lambda: mock_client(handler)):
                with self.assertRaises(ProviderError) as err:
                    await service.analyze_contract("test", SOURCE)
            self.assertEqual(err.exception.status, expected)
            self.assertNotIn("private", str(err.exception))
            self.assertEqual(len(calls), attempts)

    async def test_rejections_are_specific_and_private(self):
        for status, param, expected in [
            (400, "response_format", "schema"), (401, "", "API key"),
            (402, "", "billing"), (403, "", "denied access"), (404, "", "model"),
            (400, "reasoning_effort", "reasoning setting"), (422, "", "request settings"),
        ]:
            def handler(request):
                return httpx.Response(status, json={"error": {"param": param, "message": "private"}})

            with patch.object(service, "client", lambda: mock_client(handler)):
                with self.assertRaises(ProviderError) as caught:
                    await service.analyze_contract("test", SOURCE)
            self.assertIn(expected, str(caught.exception))
            self.assertNotIn("private", str(caught.exception))

    async def test_invalid_and_truncated_output(self):
        bad = wire_payload()
        bad["risk_flags"][0]["supporting_text"] = "invented"
        for data, finish in [(bad, "stop"), ({}, "stop"), (wire_payload(), "length")]:
            with patch.object(service, "client", lambda: mock_client(
                lambda request: completion(data, finish)
            )), self.assertRaises(AnalysisError):
                await service.analyze_contract("test", SOURCE)

    def test_all_approved_inputs_fit(self):
        self.assertEqual(len(demo.samples()), 8)
        for text, name in demo.samples().items():
            with self.subTest(name=name):
                contents, _ = service.document_input(text, [])
                options, total = service.prepare_request(contents)
                self.assertEqual(options["max_completion_tokens"], 3072)
                self.assertEqual(total, service.fixed_tokens() + service.count_tokens(contents) + 3072)
                self.assertLessEqual(total, 8000)
                self.assertEqual(json.loads(options["messages"][1]["content"])["document_text"], text)

    async def test_medium_agreement_preserves_input(self):
        text = SOURCE + "\n" + "\n".join(
            f"{i}. Atlas shall supply the monthly report to Birch within five days."
            for i in range(3, 153)
        )
        sent = []

        def handler(request):
            sent.append(json.loads(request.content))
            return completion(wire_payload())

        with patch.object(service, "client", lambda: mock_client(handler)):
            await service.analyze_contract("test", text)
        self.assertGreater(len(text.encode()), 9000)
        self.assertEqual(len(sent), 1)
        self.assertEqual(json.loads(sent[0]["messages"][1]["content"])["document_text"], text)

    def test_exact_boundary_and_model_window(self):
        contents, _ = service.document_input(SOURCE + " <|end|>", ["Page 2 unreadable"])
        floor = service.fixed_tokens() + service.count_tokens(contents) + 2048
        with patch.multiple(config, GROQ_TPM=floor, OUTPUT_TOKENS=8192):
            self.assertEqual(service.token_budget(contents), (2048, floor))
        with patch.object(config, "GROQ_TPM", floor - 1), self.assertRaises(ProviderError):
            service.token_budget(contents)
        with patch.object(config, "GROQ_TPD", floor - 1), self.assertRaises(ProviderError):
            service.token_budget(contents)
        with patch.object(config, "GROQ_TPM", 200000), patch.object(service, "CONTEXT_WINDOW", floor):
            self.assertEqual(service.token_budget(contents), (2048, floor))

    def test_length_is_not_a_byte_limit(self):
        # This input previously failed solely because it was over 2,206 bytes.
        contents, _ = service.document_input("x" * 9000, [])
        self.assertEqual(service.request_options(contents)["max_completion_tokens"], 3072)

    async def test_insufficient_output_and_truncation(self):
        with patch.object(config, "OUTPUT_TOKENS", 512), patch.object(service, "client") as sdk:
            with self.assertRaisesRegex(ProviderError, "OUTPUT_TOKENS"):
                await service.analyze_contract("test", SOURCE)
            sdk.assert_not_called()
        with patch.object(service, "client", lambda: mock_client(
            lambda request: completion(wire_payload(), "length")
        )), self.assertRaisesRegex(AnalysisError, "truncated"):
            await service.analyze_contract("test", SOURCE)

    async def test_over_budget_never_sent(self):
        with patch.object(service, "client") as sdk, self.assertRaises(ProviderError) as err:
            await service.analyze_contract("test", "private text " * 4000)
        self.assertEqual(err.exception.status, 413)
        for field in ("document:", "overhead:", "Reserved output", "Configured budget", "maximum document"):
            self.assertIn(field, str(err.exception))
        self.assertNotIn("private text", str(err.exception))
        sdk.assert_not_called()

class SmokeTests(unittest.TestCase):
    def test_reserved_once_and_stopped(self):
        import tempfile
        from pathlib import Path
        from live_eval import groq_smoke

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.multiple(config, LLM_PROVIDER="groq", GROQ_API_KEY="offline",
                           GROQ_MODEL="openai/gpt-oss-120b"),
            patch.object(service, "analyze_contract") as call,
            patch("builtins.print"),
        ):
            ledger = Path(directory)
            for case in (1, 2):
                (ledger / f"initial-{case}.json").write_text("{}")
            with self.assertRaises(SystemExit):
                groq_smoke(ledger)
            call.assert_not_called()
            groq_smoke(ledger, approved=True)
            call.assert_awaited_once_with("synthetic-3", SOURCE, [], smoke=True)
            self.assertEqual(len(list(ledger.glob("*.json"))), 3)
            self.assertTrue((ledger / "STOP").exists())
            with self.assertRaises(SystemExit):
                groq_smoke(ledger, approved=True)
            call.assert_awaited_once()

    def test_endpoint_smoke_offline(self):
        import tempfile
        from pathlib import Path
        from live_eval import endpoint_smoke

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.multiple(config, LLM_PROVIDER="groq", GROQ_API_KEY="offline",
                           PRODUCTION=False, GROQ_MODEL="openai/gpt-oss-120b"),
            patch.object(service, "client", return_value=mock_client(
                lambda request: completion(wire_payload())
            )) as client,
            patch("builtins.print"),
        ):
            ledger = Path(directory)
            for case in (1, 2, 3):
                (ledger / f"initial-{case}.json").write_text("{}")
            with self.assertRaises(SystemExit):
                endpoint_smoke(ledger)
            endpoint_smoke(ledger, approved=True)
            self.assertTrue(json.loads((ledger / "verify-3.json").read_text())["persisted"])
            self.assertTrue((ledger / "STOP").exists())
            with self.assertRaises(SystemExit):
                endpoint_smoke(ledger, approved=True)
            client.assert_called_once()
