from pathlib import Path
from uuid import uuid4

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pymongo import ReturnDocument

from app import config, database, demo
from app.auth import current_user, limit
from app.models import Contact
from app.service.document_parser import InvalidDocument, parse_upload

router = APIRouter(prefix="/contracts", tags=["Contracts"])


def contract_key(contract_id, user):
    if not ObjectId.is_valid(contract_id):
        raise HTTPException(404, "Contract not found.")
    return {"_id": ObjectId(contract_id), "owner_id": user}


def public(doc):
    contract = Contact(**doc)
    contract.id = str(doc["_id"])
    if contract.status == "uploaded" and doc.get("analysis_status") == "completed":
        contract.status = "analyzed"
    return contract.model_dump()


@router.post("/upload")
def upload_contracts(file: UploadFile, user: str = Depends(current_user)):
    limit("upload:" + user, 30, 600)
    name = file.filename or ""
    if not name or len(name) > 220 or any(c in "/\\:" or ord(c) < 32 for c in name):
        raise HTTPException(400, "Use a simple file name without a path.")
    extension = Path(name).suffix.lower()
    expected = {".pdf": "application/pdf", ".txt": "text/plain"}
    if extension not in expected or (file.content_type or "").split(";")[0] not in (
        expected[extension],
        "application/octet-stream",
        "",
    ):
        raise HTTPException(400, "Only PDF and plain text documents are accepted.")
    content = file.file.read(config.MAX_BYTES + 1)
    if len(content) > config.MAX_BYTES:
        raise HTTPException(
            413, f"Maximum upload size is {config.MAX_FILE_SIZE_MB} MB."
        )
    if config.DEMO and (extension != ".txt" or len(content) > 4096):
        raise HTTPException(
            403, "Choose a built-in synthetic TXT document in demo mode."
        )
    try:
        parsed = parse_upload(content, extension)
    except InvalidDocument as exc:
        raise HTTPException(422, str(exc)) from None
    if config.DEMO:
        name = demo.approved_name(parsed["text"])
    contract = Contact(
        filename=uuid4().hex + extension,
        original_name=name,
        text_content=parsed["text"],
        word_count=parsed["word_count"],
        page_count=parsed["page_count"],
        extraction_limitations=parsed.get("extraction_limitations", []),
    )
    doc = contract.model_dump(exclude={"id"})
    doc["owner_id"] = user
    database.db.contracts.insert_one(doc)
    return {"message": "Contract uploaded.", "contract": public(doc)}


@router.get("/")
def list_contracts(user: str = Depends(current_user)):
    rows = database.db.contracts.find(
        {"owner_id": user, "deleting": {"$ne": True}}
    ).sort("_id", -1)
    return {"contracts": [public(row) for row in rows]}


@router.get("/{contract_id}")
def list_contract_by_id(contract_id: str, user: str = Depends(current_user)):
    row = database.db.contracts.find_one(
        {**contract_key(contract_id, user), "deleting": {"$ne": True}}
    )
    if not row:
        raise HTTPException(404, "Contract not found.")
    return {"contract": public(row)}


def finish_delete(key, session=None):
    database.db.analysis.delete_many(
        {"contract_id": str(key["_id"]), "owner_id": key["owner_id"]}, session=session
    )
    database.db.contracts.delete_one({**key, "deleting": True}, session=session)


@router.delete("/{contract_id}")
def delete_contract(contract_id: str, user: str = Depends(current_user)):
    key = contract_key(contract_id, user)
    return database.atomic(lambda session: delete_owned(key, session))


def delete_owned(key, session):
    # A durable tombstone blocks new work and permits safe retry on standalone Mongo.
    row = database.db.contracts.find_one_and_update(
        {
            **key,
            "$or": [
                {"lease_until": {"$exists": False}},
                {"lease_until": {"$lte": database.now()}},
            ],
        },
        {"$set": {"deleting": True}},
        return_document=ReturnDocument.AFTER,
        session=session,
    )
    if not row:
        if database.db.contracts.find_one(key, {"_id": 1}, session=session):
            raise HTTPException(
                409, "A review is in progress. Try again when it finishes."
            )
        raise HTTPException(404, "Contract not found.")
    finish_delete(key, session)
    return {"message": "Contract and associated analyses deleted."}
