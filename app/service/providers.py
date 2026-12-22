"""Select one configured transport. Never retry with another provider."""
from app import config
from app.service import gemini_analyse, groq_analyse
from app.service.provider_common import configuration_error


def available_providers():
    available = []
    if (config.GROQ_API_KEY and config.GROQ_MODEL
            and config.GROQ_REASONING_EFFORT in ("low", "medium", "high")):
        available.append("groq")
    if config.GEMINI_API_KEY:
        available.append("gemini")
    return available


async def analyze_contract(contract_id, text, limitations, *, selected):
    provider = {"gemini": gemini_analyse, "groq": groq_analyse}.get(selected)
    if provider is None:
        raise configuration_error()
    return await provider.analyze_contract(contract_id, text, limitations)
