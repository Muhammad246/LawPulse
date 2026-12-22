"""Manual, synthetic-only evaluation. No SDK retries or automatic repeat runs."""

import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path

import httpx
from google.genai import types

from app import config, demo
from app.config import OUTPUT_TOKENS
from app.service import groq_analyse
from app.service.gemini_analyse import (
    CONTRACT_ANALYSIS_PROMPT,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    AnalysisError,
    AnalysisPayload,
    parse_response,
)


def groq_smoke(ledger, *, approved=False):
    """Only initial case 3, with one durable reservation and no retries."""
    if not approved or config.LLM_PROVIDER != "groq" or not config.GROQ_API_KEY:
        raise SystemExit("Explicit approval and configured Groq provider required")
    if config.GROQ_MODEL != "openai/gpt-oss-120b":
        raise SystemExit("Unexpected smoke model")
    stop = ledger / "STOP"
    if stop.exists() or not all((ledger / f"initial-{i}.json").exists() for i in (1, 2)):
        raise SystemExit("Evaluation paused or prior ledger missing")
    if len(list(ledger.glob("*.json"))) >= 16 or len(list(ledger.glob("initial-*.json"))) >= 8:
        raise SystemExit("Evaluation budget exhausted")
    text = list(demo.samples())[2]
    path = ledger / "initial-3.json"
    record = {"case": 3, "stage": "initial", "provider": "groq",
              "model": config.GROQ_MODEL, "status": "reserved"}
    with path.open("x", encoding="utf-8") as entry:
        json.dump(record, entry)
    try:
        asyncio.run(groq_analyse.analyze_contract("synthetic-3", text, [], smoke=True))
        record.update(status="passed", schema=True, evidence=True)
    except Exception as exc:  # Never emit raw provider data or credentials.
        record.update(status="failed", error=type(exc).__name__)
        if isinstance(exc, AnalysisError):
            record["detail"] = str(exc)
    finally:
        stop.touch()
        path.write_text(json.dumps(record), encoding="utf-8")
    print(record)
    if record["status"] != "passed":
        raise SystemExit(1)


def endpoint_smoke(ledger, *, approved=False):
    """One authenticated application review. Never use real accounts or stored files."""
    import secrets
    from unittest.mock import patch

    import mongomock
    from fastapi.testclient import TestClient

    from app import database
    from app.main import app

    stop = ledger / "STOP"
    if (not approved or stop.exists() or config.PRODUCTION
            or config.LLM_PROVIDER != "groq" or not config.GROQ_API_KEY
            or config.GROQ_MODEL != "openai/gpt-oss-120b"):
        raise SystemExit("Endpoint evaluation paused or configuration unavailable")
    if (not all((ledger / f"initial-{i}.json").is_file() for i in (1, 2, 3))
            or len(list(ledger.glob("*.json"))) >= 16
            or len(list(ledger.glob("verify-*.json"))) >= 4):
        raise SystemExit("Missing ledger or budget unavailable")
    fixture = list(demo.samples())[2]
    path = ledger / "verify-3.json"
    record = {"stage": "verify", "case": 3, "provider": "groq", "model": config.GROQ_MODEL}
    with (patch.object(database, "db", mongomock.MongoClient().test),
          patch.object(config, "DEMO", True)):
        database.init_db()
        api = TestClient(app, headers={"X-LexPulse": "1"}, follow_redirects=False)
        try:
            api.post("/auth/register", json={
                "email": "synthetic@example.org", "password": secrets.token_urlsafe(24)
            }).raise_for_status()
            upload = api.post("/contracts/upload", files={"file": ("case.txt", fixture)})
            upload.raise_for_status()
            cid = upload.json()["contract"]["id"]
            with path.open("x", encoding="utf-8") as entry:
                json.dump(record, entry)
            stop.touch()
            result = api.post("/analysis/analyse/" + cid, headers={"X-AI-Consent": "confirmed:groq"})
            record.update(http=result.status_code, request_id=result.headers.get("X-Request-ID"))
            if result.is_success:
                rows = api.get("/analysis/contract/" + cid).json()["analyses"]
                record["persisted"] = rows == [result.json()["analysis"]]
            path.write_text(json.dumps(record), encoding="utf-8")
            print(record)
            if not record.get("persisted"):
                raise SystemExit(1)
        finally:
            api.close()


def run(stage, indices):
    if config.LLM_PROVIDER != "gemini":
        raise SystemExit("Gemini evaluation requires Gemini selection")
    limits = {"initial": 8, "repeat": 4, "verify": 4}
    root = Path(__file__).resolve().parent
    raw = (root / "tests/evaluation.json").read_text(encoding="utf-8-sig")
    if (
        hashlib.sha256(raw.encode()).hexdigest()
        != "9bdddf8698c7fdb1bd0da2e9ea1acad0aa0904231bfd1882277054f82dfe16b0"
    ):
        raise SystemExit("Evaluation fixtures changed")
    cases = json.loads(raw)
    ledger = root / ".local/evaluation"
    ledger.mkdir(parents=True, exist_ok=True)
    stop = ledger / "STOP"
    if not GEMINI_API_KEY or stop.exists():
        raise SystemExit("Evaluation stopped or key missing")
    with httpx.Client(timeout=90, follow_redirects=False, trust_env=False) as client:
        for i in indices:
            if not 1 <= i <= 8:
                raise SystemExit("Invalid case")
            text = cases[i - 1]["text"]
            path = ledger / f"{stage}-{i}.json"
            if path.exists():
                continue
            if len(list(ledger.glob(stage + "-*.json"))) >= limits[stage]:
                raise SystemExit("Stage budget reached")
            if len(list(ledger.glob("*.json"))) >= 16:
                raise SystemExit("Cumulative budget reached")
            path.touch(exist_ok=False)
            start = time.monotonic()
            result = {"case": i, "stage": stage}
            try:
                response = client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
                    headers={"x-goog-api-key": GEMINI_API_KEY},
                    json={
                        "systemInstruction": {
                            "parts": [{"text": CONTRACT_ANALYSIS_PROMPT}]
                        },
                        "contents": [
                            {
                                "role": "user",
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "document_text": text,
                                                "extraction_limitations": [],
                                            }
                                        )
                                    }
                                ],
                            }
                        ],
                        "generationConfig": {
                            "temperature": 0.2,
                            "maxOutputTokens": OUTPUT_TOKENS,
                            "responseMimeType": "application/json",
                            "responseJsonSchema": AnalysisPayload.model_json_schema(),
                        },
                    },
                )
                result["http"] = response.status_code
                if not response.is_success:
                    stop.touch()
                    result["error"] = (
                        response.json()
                        .get("error", {})
                        .get("status", "provider failure")
                    )
                    if response.status_code == 400:
                        result["diagnostic"] = response.json()["error"]["message"][
                            :350
                        ].replace(GEMINI_API_KEY, "[redacted]")
                else:
                    obj = response.json()
                    result["usage"] = obj.get("usageMetadata")
                    candidate = obj["candidates"][0]
                    answer = "".join(
                        p.get("text", "")
                        for p in candidate["content"]["parts"]
                        if not p.get("thought")
                    )
                    result["answer"] = answer.replace(GEMINI_API_KEY, "[redacted]")
                    parsed = types.GenerateContentResponse(
                        candidates=[
                            types.Candidate(
                                content=types.Content(parts=[types.Part(text=answer)]),
                                finish_reason=candidate["finishReason"],
                            )
                        ]
                    )
                    AnalysisPayload.model_validate_json(answer, strict=True)
                    result["schema"] = True
                    parse_response(parsed, text, [])
                    result["evidence"] = True
            except AnalysisError as exc:
                result["error"] = str(exc)
            except ValueError:
                result["error"] = "Invalid structured response"
            except Exception as exc:  # noqa: BLE001 - stop on any unknown failure
                result["error"] = type(exc).__name__
                stop.touch()
            result["seconds"] = round(time.monotonic() - start, 2)
            path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
            print(
                {k: v for k, v in result.items() if k not in ("answer", "usage")},
                flush=True,
            )
            if stop.exists():
                break


if __name__ == "__main__":
    if sys.argv[1:] == ["endpoint-smoke", "--owner-approved"]:
        endpoint_smoke(config.ROOT / ".local/evaluation", approved=True)
        raise SystemExit(0)
    if sys.argv[1:] == ["groq-smoke", "--owner-approved"]:
        groq_smoke(config.ROOT / ".local/evaluation", approved=True)
        raise SystemExit(0)
    stage = sys.argv[1]
    if stage not in ("initial", "repeat", "verify"):
        raise SystemExit("Invalid stage")
    run(stage, range(1, 9) if stage == "initial" else map(int, sys.argv[2:]))
