from datetime import UTC, datetime

from pymongo import MongoClient

from app import config

try:
    client: MongoClient[dict] = MongoClient(
        config.MONGODB_URI or "mongodb://localhost",
        connect=False,
        connectTimeoutMS=config.CONNECT_MS,
        serverSelectionTimeoutMS=config.SELECTION_MS,
        socketTimeoutMS=10000,
    )
    db = client[config.DB_NAME]
except Exception:  # noqa: BLE001 - never echo connection parser details
    raise RuntimeError("Check MONGODB_URI and MONGO_DATABASE") from None


def now():
    return datetime.now(UTC)


def check_connection():
    db.command("ping")
    if config.PRODUCTION:
        hello = db.command("hello")
        if (
            not hello.get("setName")
            or hello.get("logicalSessionTimeoutMinutes") is None
        ):
            raise RuntimeError(
                "Production requires a session-capable MongoDB replica set."
            )
        # Ping alone can succeed without permission to read application data.
        db.contracts.find_one({}, {"_id": 1})


def atomic(operation):
    if not config.PRODUCTION:
        return operation(None)
    with client.start_session() as session:
        return session.with_transaction(operation)


def init_db():
    check_connection()
    db.contracts.create_index("filename", unique=True)
    db.contracts.create_index([("owner_id", 1), ("_id", -1)])
    db.analysis.create_index("contract_id")
    db.analysis.create_index([("owner_id", 1), ("contract_id", 1), ("_id", -1)])
    db.analysis.create_index([("owner_id", 1), ("_id", -1)])
    # Namespaced accounts keep unrelated or legacy user records isolated.
    db.lex_accounts.create_index("email", unique=True)
    for collection in (db.lex_sessions, db.lex_limits, db.lex_slots):
        collection.create_index("expires", expireAfterSeconds=0)
    db.lex_sessions.create_index("user")
