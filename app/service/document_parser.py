"""Parse bounded uploads without retaining original files or trusting file names."""

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

from pypdf import PdfReader

_slots = threading.BoundedSemaphore(2)


class InvalidDocument(ValueError):
    pass


def extract_text_from_pdf(file, max_pages=150, max_chars=120000):

    reader = PdfReader(file, strict=True)
    if reader.is_encrypted:
        raise InvalidDocument("Encrypted PDFs are not supported.")
    if len(reader.pages) > max_pages:
        raise InvalidDocument("PDF exceeds the page limit.")
    pages, missing = [], []
    remaining = max_chars
    for n, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ""
        remaining -= len(text) + int(n > 1)
        if remaining < 0:
            raise InvalidDocument("Extracted text exceeds the review limit.")
        if not text.strip():
            missing.append(f"No readable text on PDF page {n}.")
        pages.append(text)
    text = "\n".join(pages).strip()
    if not text:
        raise InvalidDocument(
            "No readable PDF text. Provide a searchable PDF or TXT file."
        )
    return {
        "text": text,
        "page_count": len(pages),
        "word_count": len(text.split()),
        "extraction_limitations": missing,
    }


def parse_upload(content, extension):
    from app import config

    if not content or len(content) > config.MAX_BYTES:
        raise InvalidDocument("File is empty or too large.")
    if extension == ".txt":
        if content.lstrip().startswith((b"%PDF-", b"MZ\x90", b"PK\x03\x04")):
            raise InvalidDocument("File contents do not match TXT.")
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise InvalidDocument("Save the document as UTF-8 plain text.") from None
        if (
            not text.strip()
            or len(text) > config.MAX_CHARS
            or text.lstrip().startswith("%PDF-")
            or any(ord(c) < 32 and c not in "\r\n\t\f" for c in text)
        ):
            raise InvalidDocument("Unreadable, binary or oversized text document.")
        lines = sum(bool(line.strip()) for line in text.splitlines())
        return {
            "text": text,
            "page_count": max(1, (lines + 39) // 40),
            "word_count": len(text.split()),
        }
    if (
        extension != ".pdf"
        or not content.startswith(b"%PDF-")
        or not content.rstrip().endswith(b"%%EOF")
    ):
        raise InvalidDocument("Invalid PDF signature or incomplete PDF.")
    if not _slots.acquire(blocking=False):
        raise InvalidDocument("PDF reader busy. Try again shortly.")
    try:
        # Only pipe bytes and numeric limits. Never pass secrets or a user path.
        env = {
            k: os.environ[k]
            for k in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP")
            if k in os.environ
        }
        process = subprocess.run(
            [
                sys.executable,
                "-I",
                str(Path(__file__).with_name("pdf_worker.py")),
                str(config.MAX_PAGES),
                str(config.MAX_CHARS),
            ],
            check=False,
            input=content,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=config.PARSE_SECONDS,
            env=env,
        )
        if process.returncode:
            raise InvalidDocument("Malformed PDF or PDF resource limit exceeded.")
        result = json.loads(process.stdout)
        if "error" in result:
            raise InvalidDocument(result["error"])
        return result
    except subprocess.TimeoutExpired:
        raise InvalidDocument("PDF processing time limit exceeded.") from None
    finally:
        _slots.release()
