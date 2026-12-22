
import httpx
from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from app import config
from app.service import review_metrics as metrics
from app.config import GEMINI_API_KEY
from app.models import AnalysisPayload, AnalysisResult
from app.service.evidence import AnalysisError
from app.service.provider_common import (
    ProviderError, configuration_error, document_input, validate_output,
)
from app.service.prompt import CONTRACT_ANALYSIS_PROMPT

GEMINI_MODEL = "gemini-3.5-flash"

_client: genai.Client | None = None


async def close_client():
    global _client
    if _client is not None:
        await _client.aio.aclose()
        _client.close()
        _client = None


def _get_client() -> genai.Client:
    """Lazily initialize the Gemini client so app startup does not fail if key is missing."""
    global _client
    if _client is None:
        if not GEMINI_API_KEY:
            raise RuntimeError("GOOGLE_API_KEY is not configured")
        _client = genai.Client(
            api_key=GEMINI_API_KEY,
            http_options=types.HttpOptions(
                timeout=config.PROVIDER_SECONDS * 1000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
    return _client


class GeminiOutputLimit(AnalysisError):
    """Gemini ended the generation before the structured review was complete."""


def parse_response(response, text: str, limitations: list[str]) -> AnalysisPayload:
    if not response.candidates or len(response.candidates) != 1:
        metrics.update(finish_reason="NO_SINGLE_CANDIDATE")
        raise AnalysisError("No complete analysis candidate was returned.")
    finish = response.candidates[0].finish_reason
    metrics.update(finish_reason=finish.name if isinstance(finish, types.FinishReason) else "UNKNOWN")
    if finish == types.FinishReason.MAX_TOKENS:
        raise GeminiOutputLimit(
            "Gemini reached its output limit. The review was truncated and was not saved. "
            "Choose Groq or ask the operator to check GEMINI_OUTPUT_TOKENS."
        )
    if finish != types.FinishReason.STOP:
        raise AnalysisError("Analysis stopped before completion.")
    raw = response.text
    return validate_output(raw, text, limitations)


async def analyze_contract(
    contract_id: str,
    text_content: str,
    extraction_limitations: list[str] | None = None,
) -> AnalysisResult:
    contents, limitations = document_input(text_content, extraction_limitations)
    try:
        client = _get_client()
    except (ValueError, RuntimeError):
        raise configuration_error() from None
    metrics.update(output_limit=config.GEMINI_OUTPUT_TOKENS, effort=config.GEMINI_THINKING_LEVEL)
    instructions = CONTRACT_ANALYSIS_PROMPT
    try:
        response = await metrics.generate(
            client.aio.models.generate_content(
                model=GEMINI_MODEL,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=instructions,
                    response_mime_type="application/json",
                    response_json_schema=AnalysisPayload.model_json_schema(),
                    max_output_tokens=config.GEMINI_OUTPUT_TOKENS,
                    thinking_config=types.ThinkingConfig(
                        thinking_level=types.ThinkingLevel(config.GEMINI_THINKING_LEVEL)
                    ),
                    temperature=0.2,
                ),
            ),
        )
    except ValidationError:
        raise configuration_error() from None
    except (errors.APIError, httpx.TransportError, TimeoutError) as exc:
        code = getattr(exc, "code", None)
        metrics.update(provider_http=code)
        if isinstance(exc, (TimeoutError, httpx.TimeoutException)) or code in (408, 504):
            if code in (408, 504):
                metrics.update(timeout_source="gemini_http")
            elif isinstance(exc, httpx.TimeoutException):
                metrics.update(timeout_source="gemini_sdk")
            raise ProviderError(504, "Gemini analysis timed out. Check review history before retrying.") from None
        if code == 429:
            raise ProviderError(
                429, "AI provider quota or rate limit reached. Try later or check billing."
            ) from None
        if code is not None and code < 500:
            raise configuration_error() from None
        raise ProviderError(503, "Gemini unavailable. Try again later or choose Groq.") from None
    with metrics.measure("validation"):
        payload = parse_response(response, text_content, limitations)
    return AnalysisResult(contract_id=contract_id, **payload.model_dump())
