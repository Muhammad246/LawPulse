"""Local checks establish text provenance, not legal or semantic correctness."""

import re

from app.models import AnalysisPayload


class AnalysisError(ValueError):
    """Only fixed, non-sensitive messages may cross the API boundary."""


def normalize(text: str) -> str:
    return " ".join(text.split())


def locate(source: str, quote: str, start: int = 0) -> int:
    # Do not accept a fragment of a word or a different number, e.g. 10 in 100.
    left = r"(?<!\w)" if quote[0].isalnum() else ""
    right = r"(?!\w)" if quote[-1].isalnum() else ""
    match = re.compile(left + re.escape(quote) + right).search(source, start)
    return match.start() if match else -1


def validate_evidence(data: AnalysisPayload, text: str, extraction: list[str]) -> None:
    doc = data.document_validation
    status = doc.document_status
    doc.limitations = list(dict.fromkeys(extraction + doc.limitations))
    if extraction and status == "complete":
        raise AnalysisError("The analysis ignored incomplete extraction.")
    if status != "complete" and not doc.limitations:
        raise AnalysisError("Document limitations were not explained.")
    if status != "complete" and (
        data.missing_protections
        or any(r.risk_category == "missing_protection" for r in data.risk_flags)
    ):
        raise AnalysisError(
            "Missing protections cannot be established from partial text."
        )
    if status in ("non_contract", "insufficient"):
        if (
            status == "non_contract"
            and doc.is_contract is not False
            or data.overall_risk_level != "undetermined"
            or data.contract_type
            or data.parties
            or data.key_clauses
            or data.risk_flags
            or data.recommendations
            or any(data.contract_details.model_dump().values())
        ):
            raise AnalysisError("Unusable document returned unsupported findings.")
        return
    if doc.is_contract is not True or not data.summary:
        raise AnalysisError("Incomplete contract assessment.")
    if status == "complete" and data.overall_risk_level == "undetermined":
        raise AnalysisError("Complete contract has no overall assessment.")

    source = normalize(text)
    clauses = {}
    cursor = 0
    for i, clause in enumerate(data.key_clauses, 1):
        if clause.clause_id != f"C{i:03d}":
            raise AnalysisError("Clause identifiers are invalid or out of sequence.")
        quote = normalize(clause.clause_text)
        pos = locate(source, quote, cursor)
        if pos < 0:
            raise AnalysisError("Clause quotation not found in source order.")
        if clause.clause_number and locate(quote, normalize(clause.clause_number)) != 0:
            raise AnalysisError("Clause number does not match the quoted prefix.")
        cursor = pos + 1
        clauses[clause.clause_id] = quote

    seen = set()
    seen_titles = set()
    for i, risk in enumerate(data.risk_flags, 1):
        if risk.risk_id != f"R{i:03d}":
            raise AnalysisError("Risk identifiers are invalid or out of sequence.")
        refs = risk.clause_references
        if (
            not refs
            or len(set(refs)) != len(refs)
            or any(ref not in clauses for ref in refs)
        ):
            raise AnalysisError("Unknown, repeated or missing clause reference.")
        quote = normalize(risk.supporting_text or "")
        if not quote or not any(locate(clauses[ref], quote) >= 0 for ref in refs):
            raise AnalysisError("Risk evidence does not match the referenced clauses.")
        key = (risk.risk_category, quote, frozenset(refs))
        title = (normalize(risk.risk_title).casefold(), frozenset(refs))
        if key in seen or title in seen_titles:
            raise AnalysisError(
                "Duplicate risk evidence for the same category and clauses."
            )
        seen.add(key)
        seen_titles.add(title)

    titles = [normalize(item.title).casefold() for item in data.missing_protections]
    if len(titles) != len(set(titles)):
        raise AnalysisError("Duplicate missing protection.")
