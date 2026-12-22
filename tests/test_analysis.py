import json
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import httpx
from google import genai
from google.genai import types

from app.models import ContractDetails
from app.service import gemini_analyse as service
from app.service.evidence import AnalysisError
from app.service.prompt import CONTRACT_ANALYSIS_PROMPT

CASES = json.loads(
    Path(__file__).with_name("evaluation.json").read_text(encoding="utf-8-sig")
)
SOURCE = CASES[2]["text"]
QUOTE = SOURCE.splitlines()[-1]


def payload():
    return {
        "document_validation": {
            "is_contract": True,
            "document_status": "complete",
            "limitations": [],
        },
        "summary": "Atlas pays Birch for services.",
        "contract_type": "Services agreement",
        "parties": [{"name": "Atlas", "role": None, "obligations": ["Pay Birch"]}],
        "contract_details": dict.fromkeys(ContractDetails.model_fields),
        "key_clauses": [
            {
                "clause_id": "C001",
                "clause_number": "2.",
                "clause_title": "Termination",
                "clause_text": QUOTE,
                "explanation": "Birch may end services immediately.",
                "is_standard": None,
                "affected_parties": ["Atlas"],
            }
        ],
        "risk_flags": [
            {
                "risk_id": "R001",
                "risk_title": "Abrupt termination",
                "risk_category": "termination",
                "risk_level": "high",
                "severity_reason": "Atlas may lose services immediately.",
                "description": "Only Birch has this right.",
                "affected_parties": ["Atlas"],
                "clause_references": ["C001"],
                "supporting_text": "terminate immediately without notice",
                "legal_basis": None,
                "legal_reference_status": "unverified",
                "potential_consequences": "Service disruption.",
                "recommendation": "Negotiate notice.",
                "requires_legal_review": True,
            }
        ],
        "missing_protections": [],
        "overall_risk_level": "high",
        "overall_risk_reason": "No transition period.",
        "recommendations": ["Discuss notice."],
        "analysis_limitations": [],
        "disclaimer": "AI review only. Consult qualified counsel.",
    }


def response(data, reason="STOP"):
    return types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                finish_reason=reason,
                content=types.Content(
                    parts=[
                        types.Part(
                            text=data if isinstance(data, str) else json.dumps(data)
                        )
                    ]
                ),
            )
        ]
    )


def parse(data, text=SOURCE, limitations=None):
    return service.parse_response(response(data), text, limitations or [])


class ValidationTests(unittest.TestCase):
    def test_optional_nulls_and_whitespace(self):
        result = parse(
            payload(),
            SOURCE.replace("terminate immediately", "terminate\n immediately"),
        )
        self.assertIsNone(result.contract_details.effective_date)
        self.assertIsNone(result.key_clauses[0].is_standard)
        self.assertEqual(result.risk_flags[0].risk_level, "high")

    def test_malformed_and_incomplete(self):
        for data in ("{", "null", "[]", {}, "", "not JSON", "{}", {"summary": "only"}):
            with self.subTest(data=data), self.assertRaises(AnalysisError):
                parse(data)

    def test_required_fields_and_severity(self):
        data = payload()
        del data["contract_details"]["currency"]
        with self.assertRaises(AnalysisError):
            parse(data)
        for field, value in [
            ("overall_risk_level", "severe"),
            ("summary", "  "),
            ("id", "forged"),
        ]:
            with self.subTest(field=field), self.assertRaises(AnalysisError):
                parse({**payload(), field: value})

    def test_fabricated_or_unlinked_evidence(self):
        for field, value in [
            ("risk_level", "severe"),
            ("supporting_text", "pay Birch"),
            ("supporting_text", None),
            ("supporting_text", "terminate with notice"),
            ("clause_references", ["C999"]),
            ("clause_references", []),
            ("clause_references", ["C001", "C001"]),
            ("risk_id", "R400"),
            ("legal_reference_status", "verified"),
            ("requires_legal_review", "yes"),
        ]:
            data = payload()
            data["risk_flags"][0][field] = value
            with (
                self.subTest(field=field, value=value),
                self.assertRaises(AnalysisError),
            ):
                parse(data)

    def test_clause_text_number_and_identifiers(self):
        for field, value in [
            ("clause_text", "2. Birch must provide notice."),
            ("clause_number", "3."),
            ("clause_id", "C003"),
            ("clause_id", "injected"),
        ]:
            data = payload()
            data["key_clauses"][0][field] = value
            with self.subTest(field=field), self.assertRaises(AnalysisError):
                parse(data)

    def test_out_of_order_and_duplicates(self):
        data = payload()
        clause = data["key_clauses"][0]
        data["key_clauses"].append(
            dict(
                clause,
                clause_id="C002",
                clause_number="1.",
                clause_text=SOURCE.splitlines()[1],
            )
        )
        with self.assertRaises(AnalysisError):
            parse(data)
        data = payload()
        data["risk_flags"].append(dict(data["risk_flags"][0], risk_id="R002"))
        with self.assertRaises(AnalysisError):
            parse(data)

    def test_incomplete_and_missing_protections(self):
        data = payload()
        with self.assertRaises(AnalysisError):
            parse(data, limitations=["Unreadable page"])
        data["document_validation"]["document_status"] = "incomplete"
        result = parse(data, limitations=["Unreadable page"])
        self.assertIn("Unreadable page", result.document_validation.limitations)
        data["missing_protections"] = [
            {
                "title": "Transition",
                "importance": "medium",
                "explanation": "No transition obligation.",
                "recommendation": "Discuss handover.",
            }
        ]
        with self.assertRaises(AnalysisError):
            parse(data, limitations=["Unreadable page"])
        data["document_validation"]["document_status"] = "complete"
        self.assertTrue(parse(data).missing_protections)

    def test_invalid_document_and_insufficient_text(self):
        for status in ("non_contract", "insufficient"):
            data = payload()
            data["document_validation"] = {
                "is_contract": False,
                "document_status": status,
                "limitations": ["Not enough agreement text."],
            }
            with self.assertRaises(AnalysisError):
                parse(data, CASES[6]["text"])
            data.update(
                contract_type=None,
                summary=None,
                parties=[],
                key_clauses=[],
                risk_flags=[],
                recommendations=[],
                overall_risk_level="undetermined",
                overall_risk_reason="No agreement identified.",
            )
            self.assertEqual(
                parse(data, CASES[6]["text"]).overall_risk_level, "undetermined"
            )

    def test_no_forced_risks_or_clauses(self):
        data = payload()
        data.update(
            risk_flags=[],
            key_clauses=[],
            overall_risk_level="low",
            overall_risk_reason="No material issue identified.",
            recommendations=[],
        )
        self.assertEqual(parse(data).risk_flags, [])


class IntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_sdk_wire_format_and_untrusted_input(self):
        requests = []

        def handler(request):
            requests.append(json.loads(request.content))
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {
                                "role": "model",
                                "parts": [{"text": json.dumps(payload())}],
                            },
                        }
                    ]
                },
            )

        # Exercise real SDK serialization with a fake key and an in-memory endpoint.
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as transport:
            client = genai.Client(
                api_key="offline-test",
                http_options=types.HttpOptions(
                    httpx_async_client=transport,
                    base_url="https://mock.invalid",
                ),
            )
            source = CASES[4]["text"] + " " * 16000 + SOURCE
            with patch.object(service, "_get_client", return_value=client):
                result = await service.analyze_contract("test-id", source)
            await client.aio.aclose()
            client.close()
        self.assertEqual(result.contract_id, "test-id")
        self.assertEqual(len(requests), 1)
        request = requests[0]
        self.assertEqual(
            request["systemInstruction"]["parts"][0]["text"], CONTRACT_ANALYSIS_PROMPT
        )
        self.assertEqual(
            json.loads(request["contents"][0]["parts"][0]["text"])["document_text"],
            source,
        )
        self.assertIn("responseJsonSchema", request["generationConfig"])
        self.assertEqual(request["generationConfig"]["maxOutputTokens"],
                         service.config.GEMINI_OUTPUT_TOKENS)
        self.assertEqual(request["generationConfig"]["thinkingConfig"]["thinking_level"],
                         service.config.GEMINI_THINKING_LEVEL)
        self.assertNotIn("tools", request)

    async def test_invalid_response_is_not_retried(self):
        with patch.object(service, "_get_client") as client:
            generate = AsyncMock(return_value=response("{"))
            client.return_value.aio.models.generate_content = generate
            with self.assertRaises(AnalysisError):
                await service.analyze_contract("id", SOURCE)
            generate.assert_awaited_once()

    async def test_truncated_output_is_not_retried(self):
        with patch.object(service, "_get_client") as client:
            generate = AsyncMock(return_value=response(payload(), "MAX_TOKENS"))
            client.return_value.aio.models.generate_content = generate
            with self.assertRaisesRegex(AnalysisError, "truncated"):
                await service.analyze_contract("id", SOURCE)
            generate.assert_awaited_once()

    async def test_unreadable_pdf_pages(self):
        from app.service.document_parser import extract_text_from_pdf

        with patch("app.service.document_parser.PdfReader") as reader:
            pages = [Mock(), Mock()]
            pages[0].extract_text.return_value = SOURCE
            pages[1].extract_text.return_value = None
            reader.return_value.is_encrypted = False
            reader.return_value.pages = pages
            parsed = extract_text_from_pdf("synthetic.pdf")
        self.assertEqual(parsed["text"], SOURCE)
        self.assertEqual(
            parsed["extraction_limitations"], ["No readable text on PDF page 2."]
        )
