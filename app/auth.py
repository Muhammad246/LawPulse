import hashlib
import secrets
import time
from datetime import timedelta
from threading import BoundedSemaphore

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app import config, database

router = APIRouter(prefix="/auth", tags=["Authentication"])
hasher = PasswordHasher(type=Type.ID)
dummy = hasher.hash(secrets.token_urlsafe(32))
hash_slots = BoundedSemaphore(3)


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: SecretStr = Field(min_length=7, max_length=128)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def limit(key, count, seconds, *, units=1):
    bucket = int(time.time()) // seconds
    query = {"_id": digest(f"{key}:{bucket}")}
    if units != 1:
        # Reject an over-budget token reservation without consuming the balance.
        if not 0 < units <= count:
            raise HTTPException(429, "Token allowance exceeded.")
        query["n"] = {"$lte": count - units}
    try:
        record = database.db.lex_limits.find_one_and_update(
            query,
            {
                "$inc": {"n": units},
                "$setOnInsert": {
                    "expires": database.now() + timedelta(seconds=seconds * 2)
                },
            },
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
    except DuplicateKeyError:
        record = None
    if not record or record["n"] > count:
        raise HTTPException(429, "Too many requests. Please try again later.")


def session_key(request):
    return digest(request.cookies.get(config.COOKIE, ""))


def current_user(request: Request):
    session = database.db.lex_sessions.find_one(
        {"_id": session_key(request), "expires": {"$gt": database.now()}}
    )
    if session:
        user = database.db.lex_accounts.find_one({"_id": session["user"]}, {"email": 1})
        if user:
            return str(user["_id"])
    raise HTTPException(401, "Please sign in to continue.")


def issue(user, request, response):
    token = secrets.token_urlsafe(32)
    sessions = database.db.lex_sessions
    sessions.delete_one({"_id": session_key(request)})
    sessions.insert_one(
        {
            "_id": digest(token),
            "user": user["_id"],
            "expires": database.now() + timedelta(seconds=config.SESSION_SECONDS),
        }
    )
    response.set_cookie(
        config.COOKIE,
        token,
        max_age=config.SESSION_SECONDS,
        secure=config.PRODUCTION,
        httponly=True,
        samesite="strict",
        path="/",
    )
    return {"email": user["email"]}


def authenticate(credentials, request, response, register):
    email = str(credentials.email).casefold()
    password = credentials.password.get_secret_value()
    limit("auth-ip:" + (request.client.host if request.client else "unknown"), 30, 600)
    limit("auth-user:" + email, 8, 600)
    if not hash_slots.acquire(blocking=False):
        raise HTTPException(429, "Please try again shortly.")
    try:
        accounts = database.db.lex_accounts
        user: dict | None
        if register:
            if not password.strip():
                raise HTTPException(422, "Choose a nonblank password.")
            user = {"email": email, "hash": hasher.hash(password)}
            try:
                accounts.insert_one(user)
            except DuplicateKeyError:
                raise HTTPException(
                    409, "Unable to register. Try signing in."
                ) from None
        else:
            user = accounts.find_one({"email": email})
            try:
                hasher.verify(user["hash"] if user else dummy, password)
            except VerificationError:
                raise HTTPException(401, "Incorrect email or password.") from None
            if not user:
                raise HTTPException(401, "Incorrect email or password.")
        return issue(user, request, response)
    finally:
        hash_slots.release()


@router.post("/register", status_code=201)
def register(credentials: Credentials, request: Request, response: Response):
    return authenticate(credentials, request, response, True)


@router.post("/login")
def login(credentials: Credentials, request: Request, response: Response):
    return authenticate(credentials, request, response, False)


@router.get("/me")
def me(user: str = Depends(current_user)):

    record = database.db.lex_accounts.find_one({"_id": ObjectId(user)}, {"email": 1})
    if not record:
        raise HTTPException(401, "Please sign in again.")
    return {"email": record["email"]}


@router.post("/logout")
def logout(request: Request, response: Response):
    database.db.lex_sessions.delete_one({"_id": session_key(request)})
    response.delete_cookie(
        config.COOKIE, secure=config.PRODUCTION, httponly=True, samesite="strict"
    )
    return {"message": "Signed out"}
