import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
# A hosted process must never inherit local development files.
if os.getenv("APP_ENV") != "production" and not os.getenv("RENDER"):
    load_dotenv(ROOT / ".env")
    load_dotenv(ROOT / "app/.env")
ON_RENDER = os.getenv("RENDER") == "true"


def number(key, default, maximum):
    value = os.getenv(key, str(default))
    if not value.isdecimal() or not 0 < int(value) <= maximum:
        raise RuntimeError(f"Set {key} between 1 and {maximum}")
    return int(value)


ENV = os.getenv("APP_ENV", "development")
PRODUCTION = ENV == "production"
DOCUMENT_MODE = os.getenv("DOCUMENT_MODE", "synthetic")
DEMO = DOCUMENT_MODE != "reviewed"
CONNECT_MS = number("MONGO_CONNECT_MS", 5000, 30000)
SELECTION_MS = number("MONGO_SELECTION_MS", 8000, 60000)
MONGODB_URI = os.getenv("MONGODB_URI", "")
DB_NAME = os.getenv("MONGO_DATABASE", "mydb")
GEMINI_API_KEY = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini" if GEMINI_API_KEY or not GROQ_API_KEY else "groq").strip().lower()
ORIGINS = [
    v.strip()
    for v in os.getenv(
        "CORS_ORIGINS",
        ""
        if PRODUCTION
        else "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if v.strip()
]
SESSION_SECONDS = number("SESSION_SECONDS", 28800, 86400)
COOKIE = "__Host-lexpulse" if PRODUCTION else "lexpulse_dev"
MAX_FILE_SIZE_MB = number("MAX_FILE_SIZE_MB", 10, 20)
MAX_BYTES = MAX_FILE_SIZE_MB * 1024**2
MAX_PAGES = number("MAX_PAGES", 150, 500)
MAX_CHARS = number("MAX_CHARS", 120000, 500000)
PARSE_SECONDS = number("PARSE_SECONDS", 12, 60)
PROVIDER_SECONDS = number("PROVIDER_SECONDS", 120, 180)
ANALYSIS_SECONDS = PROVIDER_SECONDS + 35
GROQ_REASONING_EFFORT = os.getenv("GROQ_REASONING_EFFORT", "low").strip().lower()
OUTPUT_TOKENS = number("OUTPUT_TOKENS", 4608, 32768)
GEMINI_OUTPUT_TOKENS = number("GEMINI_OUTPUT_TOKENS", 12288, 32768)
GEMINI_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "low").strip().upper()
GROQ_TPM = number("GROQ_TPM", 8000, 10**9)
GROQ_TPD = number("GROQ_TPD", 200000, 10**12)
GROQ_RPM = number("GROQ_RPM", 10, 10**6)
GROQ_RPD = number("GROQ_RPD", 100, 10**9)
ANALYSES_PER_HOUR = number("ANALYSES_PER_HOUR", 12, 120)
CONCURRENCY = number("ANALYSIS_CONCURRENCY", 3, 12)


def validate():
    if ON_RENDER and not PRODUCTION:
        raise RuntimeError("Render requires APP_ENV=production")
    if ON_RENDER:
        if ANALYSIS_SECONDS > 100:
            raise RuntimeError("Set PROVIDER_SECONDS to at most 65 for the Vercel proxy")
        from ipaddress import ip_network

        try:
            proxies = os.getenv("FORWARDED_ALLOW_IPS", "").split(",")
            if any(ip_network(value.strip()).prefixlen == 0 for value in proxies):
                raise ValueError
        except ValueError:
            raise RuntimeError("Set FORWARDED_ALLOW_IPS to trusted ingress IPs or CIDRs") from None
    if PRODUCTION and DOCUMENT_MODE != "synthetic":
        raise RuntimeError("Production requires DOCUMENT_MODE=synthetic")
    if DOCUMENT_MODE not in ("synthetic", "reviewed"):
        raise RuntimeError("Set DOCUMENT_MODE to synthetic or reviewed")
    if not DB_NAME or DB_NAME.lower() in ("admin", "local", "config"):
        raise RuntimeError("Set MONGO_DATABASE to an application database")
    if ENV not in ("development", "production", "test"):
        raise RuntimeError("Set APP_ENV to development, test or production")
    if not MONGODB_URI:
        raise RuntimeError("Configure MONGODB_URI before startup")
    if GEMINI_API_KEY and GEMINI_THINKING_LEVEL not in ("MINIMAL", "LOW", "MEDIUM", "HIGH"):
        raise RuntimeError("Use minimal, low, medium or high for GEMINI_THINKING_LEVEL")
    if LLM_PROVIDER not in ("groq", "gemini"):
        raise RuntimeError("Set LLM_PROVIDER to groq or gemini")
    if LLM_PROVIDER == "groq" and GROQ_REASONING_EFFORT not in ("low", "medium", "high"):
        raise RuntimeError("Use low, medium or high for GROQ_REASONING_EFFORT")
    if LLM_PROVIDER == "groq" and (not GROQ_API_KEY or not GROQ_MODEL):
        raise RuntimeError("Configure GROQ_API_KEY and GROQ_MODEL before startup")
    if LLM_PROVIDER == "gemini" and not GEMINI_API_KEY:
        raise RuntimeError("Configure GOOGLE_API_KEY before startup")
    if not ORIGINS:
        raise RuntimeError("Configure explicit CORS_ORIGINS")
    for origin in ORIGINS:
        url = urlsplit(origin)
        if (
            not url.hostname
            or url.username
            or url.path
            or url.query
            or url.fragment
            or "*" in origin
            or url.scheme not in (["https"] if PRODUCTION else ["https", "http"])
        ):
            raise RuntimeError("Invalid CORS_ORIGINS. Use exact origins without paths")
    if PRODUCTION:
        from pymongo.uri_parser import parse_uri

        try:
            settings = parse_uri(MONGODB_URI, connect_timeout=CONNECT_MS / 1000)
            options = {k.lower(): v for k, v in settings["options"].items()}
        except Exception:  # noqa: BLE001 - URI errors can contain credentials
            raise RuntimeError("Invalid production Mongo configuration") from None
        if (
            not settings["username"]
            or not settings["password"]
            or options.get("tls") is not True
            or any(
                options.get(k)
                for k in (
                    "tlsinsecure",
                    "tlsallowinvalidcertificates",
                    "tlsallowinvalidhostnames",
                    "tlsdisableocspendpointcheck",
                )
            )
        ):
            raise RuntimeError("Production Mongo requires credentials and verified TLS")
