"""Ollama local provider (streaming NDJSON)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx

from app.core.config import settings
from app.core.errors import ProviderError
from app.providers.base import LLMProvider


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self) -> None:
        self.model = settings.ollama_model
        self._base_url = settings.ollama_base_url.rstrip("/")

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
            "stream": True,
            "options": {
                "temperature": settings.llm_temperature if temperature is None else temperature,
                "num_predict": max_tokens or settings.llm_max_output_tokens,
            },
        }
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(settings.llm_timeout_seconds, connect=10)) as client:
                async with client.stream("POST", f"{self._base_url}/api/chat", json=payload) as response:
                    if response.status_code >= 400:
                        raise ProviderError(
                            f"Ollama returned HTTP {response.status_code}. Is the model pulled?",
                            code="provider_http_error",
                        )
                    async for line in response.aiter_lines():
                        if not line.strip():
                            continue
                        try:
                            event = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if event.get("error"):
                            raise ProviderError(f"Ollama error: {event['error']}", code="provider_stream_error")
                        message = event.get("message") or {}
                        content = message.get("content")
                        if content:
                            yield content
                        if event.get("done"):
                            from app.providers.base import LLMUsage

                            self.last_usage = LLMUsage(
                                prompt_tokens=int(event.get("prompt_eval_count") or 0),
                                completion_tokens=int(event.get("eval_count") or 0),
                            )
                            break
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"Ollama is unreachable at {self._base_url}. Start Ollama or switch LLM_PROVIDER.",
                code="provider_unreachable",
            ) from exc

    async def health(self) -> dict:
        try:
            async with httpx.AsyncClient(timeout=6) as client:
                response = await client.get(f"{self._base_url}/api/tags")
            return {
                "provider": self.name,
                "model": self.model,
                "status": "ok" if response.status_code == 200 else "degraded",
                "generative": True,
            }
        except httpx.HTTPError:
            return {"provider": self.name, "model": self.model, "status": "unreachable", "generative": True}
