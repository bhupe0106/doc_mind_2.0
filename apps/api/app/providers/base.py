"""Common LLM provider interface."""

from __future__ import annotations

import abc
from collections.abc import AsyncIterator
from dataclasses import dataclass


@dataclass
class LLMUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    usage: LLMUsage
    finish_reason: str = "stop"


class LLMProvider(abc.ABC):
    name: str = "unknown"
    model: str = "unknown"
    is_generative: bool = True
    last_usage: LLMUsage | None = None

    @abc.abstractmethod
    async def stream(
        self,
        messages: list[dict[str, str]],
        *,
        context: list[str] | None = None,
        question: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]: ...

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        context: list[str] | None = None,
        question: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        parts: list[str] = []
        async for token in self.stream(
            messages,
            context=context,
            question=question,
            temperature=temperature,
            max_tokens=max_tokens,
        ):
            parts.append(token)
        text = "".join(parts)
        return LLMResponse(
            text=text,
            provider=self.name,
            model=self.model,
            usage=LLMUsage(
                prompt_tokens=sum(len((m.get("content") or "").split()) for m in messages),
                completion_tokens=len(text.split()),
            ),
        )

    async def health(self) -> dict:
        return {"provider": self.name, "model": self.model, "status": "configured", "generative": self.is_generative}
