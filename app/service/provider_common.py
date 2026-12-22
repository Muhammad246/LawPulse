import json

from pydantic import ValidationError

from app import config
from app.models import AnalysisPayload
from app.service.evidence import AnalysisError, validate_evidence


class ProviderError(AnalysisError):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def configuration_error():
    return ProviderError(
        502, "AI provider configuration rejected. Ask the operator to check the API key, "
        "model access, billing and request settings."
    )


def validate_output(raw, text, limitations) -> AnalysisPayload:
    if not raw:
        raise AnalysisError("Empty analysis response.")
    try:
        data = AnalysisPayload.model_validate_json(raw, strict=True)
    except ValidationError as exc:
        if exc.errors(include_input=False)[0]["type"] == "json_invalid":
            raise AnalysisError("Malformed analysis JSON.") from None
        raise AnalysisError(
            "The analysis did not match the required response schema."
        ) from None
    validate_evidence(data, text, limitations)
    return data


def document_input(text_content, extraction_limitations):
    if not text_content.strip():
        raise AnalysisError("No readable contract text.")
    if len(text_content) > config.MAX_CHARS:
        raise AnalysisError("Document exceeds the configured analysis limit.")
    limitations = extraction_limitations or []
    contents = json.dumps(
        {"document_text": text_content, "extraction_limitations": limitations},
        ensure_ascii=False,
    )
    return contents, limitations
