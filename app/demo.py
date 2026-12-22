"""Only the reviewed fixtures can enter the demonstration workflow."""

import hashlib
import json
from functools import lru_cache

from fastapi import HTTPException

from app.config import ROOT


@lru_cache
def samples():
    raw = (ROOT / "tests/evaluation.json").read_text(encoding="utf-8-sig")
    if (
        hashlib.sha256(raw.encode()).hexdigest()
        != "9bdddf8698c7fdb1bd0da2e9ea1acad0aa0904231bfd1882277054f82dfe16b0"
    ):
        raise RuntimeError(
            "Demo fixtures missing or changed. Restore the approved evaluation set."
        )
    return {
        item["text"]: f"sample-{i}-{item['type']}.txt"
        for i, item in enumerate(json.loads(raw), 1)
    }


def approved_name(text):
    if text not in samples():
        raise HTTPException(
            403, "Demo mode accepts only the built-in synthetic documents."
        )
    return samples()[text]
