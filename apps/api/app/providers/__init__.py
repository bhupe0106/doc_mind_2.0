"""Provider factory and capability reporting."""

from __future__ import annotations

import logging

from app.core.config import settings
from app.core.errors import ProviderError
from app.providers.base import LLMProvider
from app.providers.extractive import ExtractiveProvider
from app.providers.ollama import OllamaProvider
from app.providers.openai_compatible import GroqProvider, OpenAIProvider

logger = logging.getLogger("docmind.providers")

_provider: LLMProvider | None = None


def build_provider() -> LLMProvider:
    provider = settings.llm_provider
    if provider == "groq":
        return GroqProvider()
    if provider == "openai":
        return OpenAIProvider()
    if provider == "ollama":
        return OllamaProvider()
    return ExtractiveProvider()


def get_provider() -> LLMProvider:
    global _provider
    if _provider is None:
        _provider = build_provider()
    return _provider


def reset_provider() -> None:
    global _provider
    _provider = None


def provider_status() -> dict:
    provider = settings.llm_provider
    configured = True
    reason = ""
    if provider == "groq" and not settings.groq_api_key:
        configured, reason = False, "GROQ_API_KEY is not set."
    elif provider == "openai" and not settings.openai_api_key:
        configured, reason = False, "OPENAI_API_KEY is not set."
    elif provider == "ollama":
        configured, reason = True, "Requires a running Ollama server."
    model = {
        "groq": settings.groq_model,
        "openai": settings.openai_model,
        "ollama": settings.ollama_model,
        "extractive": "extractive-tf",
    }.get(provider, "unknown")
    return {
        "provider": provider,
        "model": model,
        "configured": configured,
        "generative": provider != "extractive",
        "reason": reason,
        "label": "Local extractive baseline (no LLM key configured)" if provider == "extractive" else provider,
    }


async def check_provider_health() -> dict:
    status = provider_status()
    if not status["configured"]:
        status["status"] = "not_configured"
        return status
    try:
        provider = get_provider()
        health = await provider.health()
        status.update(health)
        status.setdefault("status", "ok")
    except ProviderError as exc:
        status["status"] = "error"
        status["error"] = exc.message
    except Exception as exc:  # pragma: no cover - external dependency
        logger.warning("provider health check failed: %s", exc)
        status["status"] = "unreachable"
        status["error"] = str(exc)
    return status
