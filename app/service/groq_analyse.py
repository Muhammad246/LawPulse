"""Groq strict structured output with local validation and no cross-provider retries."""
import json
from functools import lru_cache

import groq
import httpx
import tiktoken
from starlette.concurrency import run_in_threadpool

from app import config
from app.auth import limit
from app.models import AnalysisPayload, AnalysisResult
from app.service import review_metrics as metrics
from app.service.evidence import AnalysisError
from app.service.prompt import CONTRACT_ANALYSIS_PROMPT as BASE_PROMPT
from app.service.provider_common import (
    ProviderError, configuration_error, document_input, validate_output,
)


def strict_schema(node):
    # Traverse schema nodes only. A property literally named "title" is data.
    result = {k: node[k] for k in ("type", "enum", "$ref") if k in node}
    for key in ("$defs", "properties"):
        if key in node:
            result[key] = {name: strict_schema(value) for name, value in node[key].items()}
    if node.get("type") == "object":
        result["required"] = list(result["properties"])
        result["additionalProperties"] = False
    if "items" in node:
        result["items"] = strict_schema(node["items"])
    if "anyOf" in node:
        variants = [strict_schema(branch) for branch in node["anyOf"]]
        if {"type": "number"} in variants and {"type": "integer"} in variants:
            variants.remove({"type": "integer"})
        if len(variants) == 1:
            return variants[0]
        result["anyOf"] = variants
    return result


def review_schema():
    # Keep dependent fields in the same nested branch during generation.
    # The public AnalysisPayload and persisted representation remain flat.
    schema = strict_schema(AnalysisPayload.model_json_schema())
    protections = schema["properties"].pop("missing_protections")
    schema["properties"].pop("summary")
    schema["required"].remove("missing_protections")
    schema["required"].remove("summary")
    definitions = schema["$defs"]
    validation = definitions["DocumentValidation"]["properties"]
    # One explicit classification encodes both status and contract identity.
    # Use string enums only, without boolean enums or bare null-only fields.
    branches = []
    for statuses in (["complete"], ["incomplete"], ["non_contract", "insufficient"]):
        fields = {
            "document_status": {"type": "string", "enum": statuses},
            "limitations": validation["limitations"],
        }
        if statuses[0] in ("complete", "incomplete"):
            fields["summary"] = {"type": "string"}
        if statuses == ["complete"]:
            fields["missing_protections"] = protections
        branches.append({
            "type": "object",
            "properties": fields,
            "required": list(fields),
            "additionalProperties": False,
        })
    definitions["DocumentValidation"] = {"anyOf": branches}
    # Flags require positive clause evidence. Absences have their own list.
    definitions["RiskFlag"]["properties"]["risk_category"]["enum"].remove("missing_protection")
    return schema


SCHEMA = review_schema()
CONTRACT_ANALYSIS_PROMPT = BASE_PROMPT + """
Select exactly one document_validation shape. Always include document_status
and limitations. Additional keys inside that object:
- complete: summary and missing_protections (use [] if none).
- incomplete: summary only. Never infer absence from a fragment.
- insufficient or non_contract: no additional keys.
Never emit is_contract. Keep summary nonblank when required. Use compact JSON,
escape quotes and newlines, and write short explanations without repeating clauses.
"""


CONTEXT_WINDOW = 131072
MIN_COMPLETION = 2048
CHAT_MARGIN = 256
FORMAT = {
    "type": "json_schema",
    "json_schema": {"name": "contract_analysis", "strict": True, "schema": SCHEMA},
}


def count_tokens(text):
    # Embedded Harmony control strings are untrusted ordinary text.
    return len(tiktoken.get_encoding("o200k_harmony").encode_ordinary(text))


@lru_cache(maxsize=1)
def fixed_tokens():
    # The provider may compile the schema separately. Budget its compact
    # representation once, plus a margin for provider-generated chat framing.
    schema = json.dumps(FORMAT, separators=(",", ":"))
    return count_tokens(CONTRACT_ANALYSIS_PROMPT) + count_tokens(schema) + CHAT_MARGIN


def token_budget(contents):
    try:
        document = json.loads(contents)["document_text"]
        document_tokens = count_tokens(json.dumps(document, ensure_ascii=False)[1:-1])
        overhead = fixed_tokens() + count_tokens(contents) - document_tokens
    except (OSError, ValueError, RuntimeError):
        raise ProviderError(503, "GPT-OSS tokenizer unavailable. Check the local vocabulary cache.") from None
    budget = min(CONTEXT_WINDOW, config.GROQ_TPM, config.GROQ_TPD)
    # max_completion_tokens covers both reasoning and visible JSON.
    reserve = min(config.OUTPUT_TOKENS, budget - overhead - document_tokens)
    maximum = max(0, budget - overhead - MIN_COMPLETION)
    metrics.update(document_tokens=document_tokens, overhead_tokens=overhead, token_budget=budget)
    if config.OUTPUT_TOKENS < MIN_COMPLETION:
        raise ProviderError(
            502, f"Completion limit too small. Set OUTPUT_TOKENS to at least {MIN_COMPLETION} "
            "for reasoning and structured output. No text was sent."
        )
    if reserve < MIN_COMPLETION:
        raise ProviderError(
            413, f"Estimated document: {document_tokens:,} tokens. Prompt overhead: {overhead:,}. "
            f"Reserved output (including reasoning): {MIN_COMPLETION:,}. "
            f"Configured budget: {budget:,}. Estimated maximum document: {maximum:,} tokens. "
            "Use a shorter agreement or check the configured Groq limits. No text was sent or truncated."
        )
    return reserve, overhead + document_tokens + reserve


def prepare_request(contents):
    completion_limit, reservation = token_budget(contents)
    return {
        "model": config.GROQ_MODEL,
        "messages": [
            {"role": "system", "content": CONTRACT_ANALYSIS_PROMPT},
            {"role": "user", "content": contents},
        ],
        "response_format": FORMAT,
        "reasoning_effort": config.GROQ_REASONING_EFFORT,
        "max_completion_tokens": completion_limit,
        "temperature": 0,
    }, reservation


def request_options(contents):
    """Return only SDK parameters for callers that do not need rate accounting."""
    return prepare_request(contents)[0]


def client():
    if not config.GROQ_API_KEY:
        raise configuration_error()
    return groq.AsyncGroq(
        api_key=config.GROQ_API_KEY,
        base_url="https://api.groq.com",
        max_retries=0,
        timeout=config.PROVIDER_SECONDS,
        http_client=httpx.AsyncClient(follow_redirects=False, trust_env=False),
    )


def parse_response(response, text, limitations):
    if not response.choices or len(response.choices) != 1:
        raise AnalysisError("No complete analysis candidate was returned.")
    choice = response.choices[0]
    if choice.finish_reason == "length":
        raise AnalysisError("Groq output was truncated at the completion limit. Check the output budget or use a shorter document. No review was saved.")
    if choice.finish_reason != "stop" or not choice.message:
        raise AnalysisError("Analysis stopped before completion.")
    # Flatten only the allowed wire shape. Never discard contradictory
    # findings, promote an incomplete document, or skip the evidence checks.
    try:
        data = json.loads(choice.message.content)
        validation = data["document_validation"]
        if "missing_protections" in data or "summary" in data:
            raise ValueError
        status = validation["document_status"]
        if "is_contract" in validation:
            raise ValueError
        validation["is_contract"] = {
            "complete": True, "incomplete": True,
            "non_contract": False, "insufficient": None,
        }[status]
        if validation["is_contract"] is True:
            data["summary"] = validation.pop("summary")
        else:
            if "summary" in validation:
                raise AnalysisError("Unreviewable text returned a contract summary.")
            data["summary"] = None
        if status == "complete":
            data["missing_protections"] = validation.pop("missing_protections")
        else:
            if "missing_protections" in validation:
                raise AnalysisError("Missing protections cannot be established from partial text.")
            data["missing_protections"] = []
        if any(flag["risk_category"] == "missing_protection" for flag in data["risk_flags"]):
            raise AnalysisError("Missing protections cannot be reported as clause risks.")
    except AnalysisError:
        raise
    except (KeyError, TypeError, ValueError):
        raise AnalysisError("Invalid Groq document assessment.") from None
    return validate_output(json.dumps(data), text, limitations)


class GenerationError(AnalysisError):
    """Provider rejected its own output before returning a completion."""


def generation_failure(error, code, hint):
    # Never repair or persist failed_generation. Inspect only its shape and
    # length, never forward raw output, provider messages or schema paths.
    failed = error.get("failed_generation")
    reason = "unclassified"
    if isinstance(failed, str) and failed:
        metrics.update(failed_generation_chars=len(failed))
        try:
            value = json.loads(failed)
        except (ValueError, RecursionError):
            reason = "malformed_json"
        else:
            reason = "schema_mismatch" if isinstance(value, dict) else "wrong_root"
    if any(marker in hint for marker in (
        "max_completion_tokens", "max_tokens", "length limit", "truncated"
    )):
        reason = "output_limit"
    elif reason == "unclassified" and "schema" in hint:
        reason = "schema_mismatch"
    metrics.update(rejection="generation", generation_code=code, generation_reason=reason)
    detail = {
        "output_limit": "Groq reported an output limit before the review was complete.",
        "schema_mismatch": "Groq rejected the structure of its generated review.",
        "wrong_root": "Groq did not generate a review object.",
        "malformed_json": "Groq generated incomplete or malformed JSON.",
        "unclassified": "Groq rejected its generated review before returning a result.",
    }[reason]
    return GenerationError(detail)


def request_rejection(exc):
    # Accept only known diagnostic categories. Never echo provider text,
    # failed generations, or request headers into responses or logs.
    status = exc.status_code
    body = exc.body if isinstance(exc.body, dict) else {}
    error = body.get("error", body)
    if not isinstance(error, dict):
        error = {}
    code = error.get("code") or getattr(exc, "code", None)
    hint = (str(error.get("param", "")) + " " + str(error.get("message", ""))).lower()
    if status == 401 or code == "invalid_api_key":
        category, detail = "credentials", "Groq rejected the API key. Check GROQ_API_KEY and restart FastAPI."
    elif status == 402:
        category, detail = "billing", "Groq requires a billing review. Check the project's plan."
    elif status == 403:
        category, detail = "access", "Groq denied access. Check project permissions and model access."
    elif status == 404 or code in ("model_not_found", "model_decommissioned"):
        category, detail = "model", "Groq could not access the model. Check GROQ_MODEL and project access."
    elif code in ("json_validate_failed", "failed_generation"):
        return generation_failure(error, code, hint)
    elif "schema" in hint or "response_format" in hint:
        category, detail = "schema", "Groq rejected the structured response schema. Check the server's Groq adapter."
    elif "reasoning_effort" in hint:
        category, detail = "reasoning", "Groq rejected the reasoning setting. Check GROQ_REASONING_EFFORT."
    else:
        category, detail = "request", "Groq rejected the request. Check the model's supported request settings."
    metrics.update(rejection=category)
    return ProviderError(502, f"{detail} (Groq HTTP {status})")


def reserve_request(tokens):
    limit("groq:requests", config.GROQ_RPM, 60)
    limit("groq:requests-day", config.GROQ_RPD, 86400)
    limit("groq:tokens-minute", config.GROQ_TPM, 60, units=tokens)
    limit("groq:tokens-day", config.GROQ_TPD, 86400, units=tokens)


async def analyze_contract(contract_id, text, limitations=None, *, smoke=False):
    contents, limitations = document_input(text, limitations)
    options, tokens = await run_in_threadpool(prepare_request, contents)
    if not smoke:
        await run_in_threadpool(reserve_request, tokens)
    async with client() as sdk:
        metrics.update(output_limit=options["max_completion_tokens"], effort=config.GROQ_REASONING_EFFORT)
        try:
            response = await metrics.generate(sdk.chat.completions.create(**options))
        except (groq.APITimeoutError, TimeoutError) as exc:
            if isinstance(exc, groq.APITimeoutError):
                metrics.update(timeout_source="groq_sdk")
            raise ProviderError(504, "Groq analysis timed out. Try again later.") from None
        except (groq.APIStatusError, groq.APIConnectionError) as exc:
            status = getattr(exc, "status_code", None)
            metrics.update(provider_http=status)
            if status == 429:
                raise ProviderError(429, "Groq rate or token quota reached. Wait before retrying.") from None
            if status == 413:
                raise ProviderError(413, "Groq input limit exceeded. Use a shorter document.") from None
            if status in (408, 504):
                metrics.update(timeout_source="groq_http")
                raise ProviderError(504, "Groq analysis timed out. Try again later.") from None
            if status is not None and status < 500:
                raise request_rejection(exc) from None
            raise ProviderError(503, "Groq unavailable. Try again later.") from None
        except (groq.APIError, ValueError):
            raise AnalysisError("Unreadable Groq response.") from None
        with metrics.measure("validation"):
            payload = parse_response(response, text, limitations)
        return AnalysisResult(contract_id=contract_id, **payload.model_dump())
