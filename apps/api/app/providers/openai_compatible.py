"""OpenAI-compatible chat provider (Groq and OpenAI share the wire format)."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator

import httpx

from app.core.config import settings
from app.core.errors import ProviderError
from app.providers.base import LLMProvider

logger = logging.getLogger("docmind.providers.openai_compatible")


class OpenAICompatibleProvider(LLMProvider):
    def __init__(self, *, name: str, base_url: str, api_key: str, model: str) -> None:
        if not api_key:
            raise ProviderError(
                f"{name} API key is not configured. Set {name.upper()}_API_KEY or switch LLM_PROVIDER.",
                code="provider_not_configured",
            )
        self.name = name
        self.model = model
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}

    async def stream(
        self,
        messages: list[dict[str, str]],
        *,
        context: list[str] | None = None,
        question: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": settings.llm_temperature if temperature is None else temperature,
            "max_tokens": max_tokens or settings.llm_max_output_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        attempts = settings.llm_max_retries + 1
        for attempt in range(attempts):
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(settings.llm_timeout_seconds, connect=15)
                ) as client:
                    async with client.stream(
                        "POST",
                        f"{self._base_url}/chat/completions",
                        headers=self._headers(),
                        json=payload,
                    ) as response:
                        if response.status_code == 429:
                            raise ProviderError(
                                f"{self.name} rate limit reached. Please retry shortly.",
                                code="provider_rate_limited",
                            )
                        if response.status_code >= 400:
                            body = (await response.aread()).decode("utf-8", "ignore")[:500]
                            raise ProviderError(
                                f"{self.name} returned HTTP {response.status_code}: {body}",
                                code="provider_http_error",
                            )
                        async for line in response.aiter_lines():
                            if not line or not line.startswith("data:"):
                                continue
                            data = line[5:].strip()
                            if data == "[DONE]":
                                break
                            try:
                                event = json.loads(data)
                            except json.JSONDecodeError:
                                continue
                            if event.get("error"):
                                raise ProviderError(
                                    f"{self.name} stream error: {event['error']}",
                                    code="provider_stream_error",
                                )
                            usage = event.get("usage")
                            if usage:
                                from app.providers.base import LLMUsage

                                self.last_usage = LLMUsage(
                                    prompt_tokens=int(usage.get("prompt_tokens") or 0),
                                    completion_tokens=int(usage.get("completion_tokens") or 0),
                                )
                            for choice in event.get("choices", []):
                                delta = choice.get("delta", {})
                                content = delta.get("content")
                                if content:
                                    yield content
                        return
            except ProviderError:
                raise
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if attempt == attempts - 1:
                    raise ProviderError(
                        f"{self.name} request failed after {attempts} attempts: {type(exc).__name__}",
                        code="provider_unreachable",
                    ) from exc
                await asyncio.sleep(1.5 * (attempt + 1))
            except httpx.HTTPError as exc:
                raise ProviderError(f"{self.name} request error: {exc}", code="provider_error") from exc

    async def complete(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        response = await super().complete(*args, **kwargs)
        # Rough estimates; real usage is reported by provider-specific integrations.
        return response

    async def health(self) -> dict:
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                response = await client.get(
                    f"{self._base_url}/models",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                )
            return {
                "provider": self.name,
                "model": self.model,
                "status": "ok" if response.status_code < 500 else "degraded",
                "http_status": response.status_code,
                "generative": True,
            }
        except httpx.HTTPError as exc:
            return {"provider": self.name, "model": self.model, "status": "unreachable", "error": str(exc)}


class GroqProvider(OpenAICompatibleProvider):
    def __init__(self) -> None:
        super().__init__(
            name="groq",
            base_url="https://api.groq.com/openai/v1",
            api_key=settings.groq_api_key,
            model=settings.groq_model,
        )


class OpenAIProvider(OpenAICompatibleProvider):
    def __init__(self) -> None:
        super().__init__(
            name="openai",
            base_url="https://api.openai.com/v1",
            api_key=settings.openai_api_key,
            model=settings.openai_model,
        )
