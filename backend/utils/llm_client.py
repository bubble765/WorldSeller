"""
LLM client factory with instructor structured output support.
Supports OpenAI, Anthropic, and Tencent (HunYuan) providers.
"""
from __future__ import annotations

import logging
import instructor
from pydantic import BaseModel, ValidationError
from typing import Type, TypeVar

from backend.config import settings, get_llm_config

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


def get_raw_openai_client(task_type: str):
    """
    Return (raw_openai_client, llm_config_dict) for OpenAI-compatible providers.
    """
    provider = settings.LLM_PROVIDER
    cfg = dict(get_llm_config(task_type))
    cfg["_provider"] = provider

    if provider == "openai":
        from openai import AsyncOpenAI
        return AsyncOpenAI(
            api_key=settings.OPENAI_API_KEY,
            base_url=settings.OPENAI_BASE_URL,
            default_headers={"User-Agent": "curl/7.88.1"},
        ), cfg

    if provider == "tencent":
        from openai import AsyncOpenAI
        return AsyncOpenAI(
            api_key=settings.HUNYUAN_API_KEY,
            base_url=settings.HUNYUAN_BASE_URL,
        ), cfg

    raise ValueError(f"Provider does not expose an OpenAI-compatible raw client: {provider}")


def get_instructor_client(task_type: str) -> tuple[instructor.Instructor, dict]:
    """
    Return (instructor_client, llm_config_dict) for the current provider and task type.
    Usage:
        client, cfg = get_instructor_client("country_expert")
        result = await client.chat.completions.create(
            response_model=MySchema,
            messages=[...],
            **cfg,
        )
    """
    provider = settings.LLM_PROVIDER
    cfg = dict(get_llm_config(task_type))
    cfg["_provider"] = provider

    if provider == "openai":
        from openai import AsyncOpenAI
        raw = AsyncOpenAI(
            api_key=settings.OPENAI_API_KEY,
            base_url=settings.OPENAI_BASE_URL,
            default_headers={"User-Agent": "curl/7.88.1"},
        )
        client = instructor.from_openai(raw, mode=instructor.Mode.MD_JSON)

    elif provider == "anthropic":
        from anthropic import AsyncAnthropic
        raw = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
        client = instructor.from_anthropic(raw, mode=instructor.Mode.ANTHROPIC_JSON)

    elif provider == "tencent":
        # HunYuan via TokenHub (OpenAI-compatible)
        from openai import AsyncOpenAI
        raw = AsyncOpenAI(
            api_key=settings.HUNYUAN_API_KEY,
            base_url=settings.HUNYUAN_BASE_URL,
        )
        client = instructor.from_openai(raw, mode=instructor.Mode.JSON)

    else:
        raise ValueError(f"Unsupported LLM_PROVIDER: {provider}")

    return client, cfg


async def call_with_retry(
    client: instructor.Instructor,
    response_model: Type[T],
    messages: list[dict],
    max_attempts: int = 3,
    **cfg,
) -> T:
    """
    Unified retry wrapper with Pydantic error feedback injection.
    On ValidationError, appends the error details as an assistant+user turn
    so the model can self-correct on the next attempt.
    On network/rate-limit errors, retries with exponential backoff.
    """
    import asyncio

    current_messages = list(messages)
    last_exc: Exception | None = None
    request_cfg = dict(cfg)
    request_cfg.pop("_provider", None)

    for attempt in range(1, max_attempts + 1):
        try:
            return await client.chat.completions.create(
                response_model=response_model,
                messages=current_messages,
                **request_cfg,
            )
        except ValidationError as e:
            last_exc = e
            error_summary = _format_validation_error(e, response_model)
            logger.warning("Attempt %d/%d validation error: %s", attempt, max_attempts, error_summary)
            if attempt < max_attempts:
                # Inject error feedback so model can self-correct
                current_messages = current_messages + [
                    {
                        "role": "user",
                        "content": (
                            f"Your previous response failed validation. Please fix these errors and return valid JSON:\n"
                            f"{error_summary}"
                        ),
                    }
                ]
        except Exception as e:
            last_exc = e
            err_str = str(e)
            # Rate limit or server error: backoff and retry
            if _is_retryable(err_str):
                wait = 2 ** attempt
                logger.warning("Attempt %d/%d retryable error (%s), waiting %ds", attempt, max_attempts, type(e).__name__, wait)
                if attempt < max_attempts:
                    await asyncio.sleep(wait)
            else:
                # Non-retryable (auth, bad request, etc.) — fail fast
                raise

    raise last_exc


def _format_validation_error(e: ValidationError, model: Type[BaseModel]) -> str:
    lines = [f"Schema: {model.__name__}"]
    for err in e.errors():
        field = " -> ".join(str(loc) for loc in err["loc"])
        lines.append(f"  Field '{field}': {err['msg']} (got type: {err.get('input', 'unknown').__class__.__name__ if err.get('input') is not None else 'missing'})")
    return "\n".join(lines)


def _is_retryable(error_str: str) -> bool:
    retryable_keywords = ["rate limit", "429", "503", "502", "timeout", "connection", "server error", "overloaded"]
    lowered = error_str.lower()
    return any(k in lowered for k in retryable_keywords)
