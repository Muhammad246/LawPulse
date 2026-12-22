import asyncio
import time
import pymongo
from datetime import timedelta
from uuid import uuid4

from bson import ObjectId
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError
from starlette.concurrency import run_in_threadpool

from app import config, database, demo
from app.auth import current_user, limit
from app.routes.contracts import contract_key
from app.service.evidence import AnalysisError
from app.service.providers import analyze_contract, available_providers
from app.service.gemini_analyse import GEMINI_MODEL, GeminiOutputLimit
from app.service.groq_analyse import GenerationError
from app.service import review_metrics as metrics
from app.service.provider_common import ProviderError

router = APIRouter(prefix="/analysis", tags=["Analysis"])


def present(doc):
    return {
        **{k: v for k, v in doc.items() if k not in ("owner_id", "_id", "id")},
        "id": str(doc["_id"]),
    }


def active_contract(contract_id, user):
    return {**contract_key(contract_id, user), "deleting": {"$ne": True}}


def acquire(key, token):
    db = database.db
    if not db.contracts.find_one(key, {"_id": 1}):
        raise HTTPException(404, "Contract not found.")
    limit("review:" + key["owner_id"], config.ANALYSES_PER_HOUR, 3600)
    now = database.now()
    expires = now + timedelta(seconds=config.ANALYSIS_SECONDS + 30)
    for slot in range(config.CONCURRENCY):
        try:
            db.lex_slots.update_one(
                {"_id": slot, "expires": {"$lte": now}},
                {"$set": {"token": token, "expires": expires}},
                upsert=True,
            )
            break
        except DuplicateKeyError:
            continue
    else:
        raise HTTPException(429, "Review capacity reached. Please try again later.")
    contract = db.contracts.find_one_and_update(
        {
            **key,
            "$or": [
                {"lease_until": {"$exists": False}},
                {"lease_until": {"$lte": now}},
            ],
        },
        {
            "$set": {
                "status": "analyzing",
                "analysis_status": "in_progress",
                "lease": token,
                "lease_until": expires,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not contract:
        raise HTTPException(409, "Review in progress or contract unavailable.")
    return contract


def save(key, token, result, session=None):
    db = database.db
    lease = {**key, "lease": token, "lease_until": {"$gt": database.now()}}
    if not db.contracts.find_one(lease, {"_id": 1}, session=session):
        raise HTTPException(409, "Review expired. Please retry.")
    doc = result.model_dump(mode="json", exclude={"id"})
    doc["owner_id"] = key["owner_id"]
    doc["contract_id"] = str(key["_id"])
    numbers = {c.clause_id: c.clause_number or c.clause_id for c in result.key_clauses}
    for flag in doc["risk_flags"]:
        flag["clause_reference"] = ", ".join(
            numbers[ref] for ref in flag["clause_references"]
        )
    db.analysis.insert_one(doc, session=session)
    if not db.contracts.update_one(
        lease,
        {
            "$set": {"status": "analyzed", "analysis_status": "completed"},
            "$unset": {"lease": "", "lease_until": ""},
        },
        session=session,
    ).matched_count:
        if session is None:
            db.analysis.delete_one({"_id": doc["_id"], "owner_id": key["owner_id"]})
        raise HTTPException(409, "Review expired. Please retry.")
    return {
        "message": "Contract analyzed successfully",
        "analysis": present(doc),
        "id": str(doc["_id"]),
    }


def release(key, token):
    database.db.lex_slots.delete_one({"token": token})
    database.db.contracts.update_one(
        {**key, "lease": token},
        {
            "$set": {"status": "error", "analysis_status": "failed"},
            "$unset": {"lease": "", "lease_until": ""},
        },
    )


@router.get("/providers")
def list_providers(user: str = Depends(current_user)):
    return {
        "providers": available_providers(),
        "default": config.LLM_PROVIDER,
        "analysis_timeout_seconds": config.ANALYSIS_SECONDS,
    }


@router.post("/analyse/{contract_id}")
async def analyse_contract(
    contract_id: str,
    request: Request,
    user: str = Depends(current_user),
    x_ai_consent: str = Header(default=""),
    provider: str | None = None,
):
    # Keep the original consent format only for clients using the default.
    selected = config.LLM_PROVIDER if provider is None else provider
    if selected not in ("groq", "gemini"):
        raise HTTPException(400, "Select Groq or Gemini.")
    if selected not in available_providers():
        raise HTTPException(503, "Selected provider is not configured. Refresh and select another.")
    expected = "confirmed" if provider is None and selected == "gemini" else f"confirmed:{selected}"
    if x_ai_consent != expected:
        raise HTTPException(400, "Confirm external AI processing before review.")
    key = active_contract(contract_id, user)
    token = uuid4().hex
    request.state.review = {
        "provider": selected,
        "model": config.GROQ_MODEL if selected == "groq" else GEMINI_MODEL,
        "attempts": 0,
    }
    context = metrics.current.set(request.state.review)
    remaining = config.ANALYSIS_SECONDS - (time.monotonic() - request.state.started)
    try:
        async with asyncio.timeout(max(0, remaining)):
            with pymongo.timeout(max(0.001, remaining)):
                return await run_review(key, token, selected)
    except TimeoutError:
        metrics.update(timeout_source="analysis_deadline", error_class="timeout")
        raise HTTPException(504, "Analysis deadline reached. Check review history before retrying.") from None
    except HTTPException as exc:
        if exc.status_code == 429:
            metrics.update(error_class="application_limit")
        raise
    except PyMongoError as exc:
        metrics.update(error_class="database")
        if exc.timeout:
            metrics.update(timeout_source="mongodb")
        raise
    except ProviderError as exc:
        label = {413: "token_budget", 429: "provider_limit", 502: "configuration",
                 503: "unavailable", 504: "timeout"}
        metrics.update(error_class=label.get(exc.status, "provider"))
        raise HTTPException(exc.status, str(exc)) from None
    except GeminiOutputLimit as exc:
        metrics.update(error_class="output_limit")
        raise HTTPException(502, str(exc)) from None
    except GenerationError as exc:
        metrics.update(error_class="provider_generation")
        raise HTTPException(
            502, f"{exc} No review was saved. Reference: {request.state.review_id}."
        ) from None
    except AnalysisError as exc:
        metrics.update(error_class="invalid_response")
        raise HTTPException(
            502, f"Invalid AI response. {exc} Check the extracted text before retrying."
        ) from None
    except Exception:  # Never expose document data or provider exceptions.
        metrics.update(error_class="unexpected")
        raise HTTPException(502, "Review unavailable. Please try again later.") from None
    finally:
        metrics.current.reset(context)
        with pymongo.timeout(10):
            await run_in_threadpool(release, key, token)


async def run_review(key, token, selected):
    contract = await run_in_threadpool(acquire, key, token)
    metrics.update(document_chars=len(contract["text_content"]))
    if not contract["text_content"].strip() or len(contract["text_content"]) > config.MAX_CHARS:
        raise HTTPException(422, "Provide readable text within the document size limit.")
    if config.DEMO:
        demo.approved_name(contract["text_content"])
    result = await analyze_contract(
        str(key["_id"]),
        contract["text_content"],
        [] if config.DEMO else contract.get("extraction_limitations"),
        selected=selected,
    )
    try:
        with metrics.measure("persistence"):
            return await run_in_threadpool(
                database.atomic, lambda session: save(key, token, result, session)
            )
    except PyMongoError as exc:
        metrics.update(error_class="persistence")
        if exc.timeout:
            metrics.update(timeout_source="mongodb_save")
        raise HTTPException(
            503, "Database could not confirm the review was saved. Check history before retrying."
        ) from None


@router.get("/")
def list_analyses(user: str = Depends(current_user)):
    ids = [
        str(c["_id"])
        for c in database.db.contracts.find(
            {"owner_id": user, "deleting": {"$ne": True}}, {"_id": 1}
        )
    ]
    rows = database.db.analysis.find(
        {"owner_id": user, "contract_id": {"$in": ids}}
    ).sort("_id", -1)
    return {"analyses": [present(row) for row in rows]}


@router.get("/contract/{contract_id}")
def get_analyses_for_contract(contract_id: str, user: str = Depends(current_user)):
    key = active_contract(contract_id, user)
    if not database.db.contracts.find_one(key, {"_id": 1}):
        raise HTTPException(404, "Contract not found.")
    rows = database.db.analysis.find(
        {"owner_id": user, "contract_id": str(key["_id"])}
    ).sort("_id", -1)
    analyses = [present(row) for row in rows]
    return {"analyses": analyses, "total": len(analyses)}


@router.get("/{analysis_id}")
def get_analysis_by_id(analysis_id: str, user: str = Depends(current_user)):
    if ObjectId.is_valid(analysis_id):
        doc = database.db.analysis.find_one(
            {"_id": ObjectId(analysis_id), "owner_id": user}
        )
        if doc and database.db.contracts.find_one(
            active_contract(doc["contract_id"], user), {"_id": 1}
        ):
            return {"analysis": present(doc)}
    raise HTTPException(404, "Analysis not found.")
