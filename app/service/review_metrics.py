"""Per-review measurements. Only fixed labels, configuration and counts are logged."""
import asyncio
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter

from app import config

current = ContextVar("review_metrics", default=None)


def update(**fields):
    metrics = current.get()
    if metrics is not None:
        metrics.update(fields)


@contextmanager
def measure(stage):
    start = perf_counter()
    try:
        yield
    finally:
        metrics = current.get()
        if metrics is not None:
            key = stage + "_ms"
            metrics[key] = metrics.get(key, 0) + round((perf_counter() - start) * 1000, 2)


async def generate(operation):
    metrics = current.get()
    if metrics is not None:
        metrics["attempts"] += 1
    with measure("provider"):
        try:
            response = await asyncio.wait_for(operation, config.PROVIDER_SECONDS + 5)
        except TimeoutError:
            update(timeout_source="provider_deadline")
            raise
    usage = getattr(response, "usage", None) or getattr(response, "usage_metadata", None)
    details = getattr(usage, "completion_tokens_details", None)
    for key, item, attr in (
        ("prompt_tokens", usage, "prompt_tokens"),
        ("completion_tokens", usage, "completion_tokens"),
        ("reasoning_tokens", details, "reasoning_tokens"),
        ("prompt_tokens", usage, "prompt_token_count"),
        ("completion_tokens", usage, "candidates_token_count"),
        ("reasoning_tokens", usage, "thoughts_token_count"),
    ):
        value = getattr(item, attr, None)
        if metrics is not None and isinstance(value, int):
            metrics[key] = metrics.get(key, 0) + value
    return response
