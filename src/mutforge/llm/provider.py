"""OpenAI-compatible LLM gateway with retries, cost/cache tracking, and offline mock."""

from __future__ import annotations

import json
import os
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

import httpx
from dotenv import load_dotenv

from mutforge.protocol.models import LLMResponse, LLMUsage, ToolCallRequest


class LLMProviderError(RuntimeError):
    """Raised when an LLM request fails after retries."""


# Approximate pricing per 1M tokens (USD) for observability and ablation cost reporting.
MODEL_PRICING_PER_1M: dict[str, dict[str, float]] = {
    "deepseek-chat": {"input": 0.27, "cache_hit": 0.07, "output": 1.10},
    "deepseek-reasoner": {"input": 0.55, "cache_hit": 0.14, "output": 2.19},
    "gpt-4o-mini": {"input": 0.15, "cache_hit": 0.075, "output": 0.60},
    "gpt-4o": {"input": 2.50, "cache_hit": 1.25, "output": 10.00},
}


def estimate_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    cache_hit_tokens: int = 0,
) -> float:
    rates = MODEL_PRICING_PER_1M.get(model, MODEL_PRICING_PER_1M["deepseek-chat"])
    uncached_prompt = max(0, prompt_tokens - cache_hit_tokens)
    cost = (
        uncached_prompt * rates["input"]
        + cache_hit_tokens * rates["cache_hit"]
        + completion_tokens * rates["output"]
    ) / 1_000_000.0
    return round(cost, 6)


class LLMProvider(ABC):
    """Abstract gateway implemented by live API providers and offline mocks."""

    model_name: str

    @abstractmethod
    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> LLMResponse:
        """Run a single chat completion call."""


class OpenAICompatibleProvider(LLMProvider):
    """HTTPX-based OpenAI-compatible gateway tuned for DeepSeek and similar APIs."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.deepseek.com/v1",
        model: str = "deepseek-chat",
        timeout_seconds: float = 90.0,
        max_retries: int = 3,
    ) -> None:
        if not api_key:
            raise ValueError("API key must not be empty.")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model_name = model
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            timeout=httpx.Timeout(self.timeout_seconds),
        )

    def close(self) -> None:
        self._client.close()

    def _parse_tool_calls(self, raw_calls: list[dict[str, Any]] | None) -> list[ToolCallRequest]:
        parsed: list[ToolCallRequest] = []
        if not raw_calls:
            return parsed
        for call in raw_calls:
            fn = call.get("function") or {}
            raw_args = fn.get("arguments", "{}")
            if isinstance(raw_args, str):
                try:
                    args = json.loads(raw_args) if raw_args.strip() else {}
                except json.JSONDecodeError:
                    args = {"_raw_arguments": raw_args}
            elif isinstance(raw_args, dict):
                args = raw_args
            else:
                args = {}
            parsed.append(
                ToolCallRequest(
                    id=str(call.get("id") or f"call_{len(parsed)}"),
                    name=str(fn.get("name") or ""),
                    arguments=args,
                )
            )
        return parsed

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": messages,
        }
        if self.model_name != "deepseek-reasoner":
            payload["temperature"] = temperature
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        last_err: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            t0 = time.perf_counter()
            try:
                resp = self._client.post("/chat/completions", json=payload)
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                if resp.status_code in {429, 500, 502, 503, 504}:
                    raise LLMProviderError(f"Transient HTTP {resp.status_code}: {resp.text[:300]}")
                if resp.status_code >= 400:
                    raise LLMProviderError(f"HTTP {resp.status_code}: {resp.text[:500]}")

                data = resp.json()
                choice = (data.get("choices") or [{}])[0]
                message = choice.get("message") or {}
                usage_raw = data.get("usage") or {}

                prompt_tokens = int(usage_raw.get("prompt_tokens") or 0)
                completion_tokens = int(usage_raw.get("completion_tokens") or 0)
                total_tokens = int(
                    usage_raw.get("total_tokens") or (prompt_tokens + completion_tokens)
                )
                cache_hit_tokens = int(
                    usage_raw.get("prompt_cache_hit_tokens")
                    or (usage_raw.get("prompt_tokens_details") or {}).get("cached_tokens")
                    or 0
                )

                usage = LLMUsage(
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=total_tokens,
                    cache_hit_tokens=cache_hit_tokens,
                    estimated_cost_usd=estimate_cost_usd(
                        self.model_name, prompt_tokens, completion_tokens, cache_hit_tokens
                    ),
                )

                return LLMResponse(
                    content=str(message.get("content") or ""),
                    tool_calls=self._parse_tool_calls(message.get("tool_calls")),
                    reasoning_content=message.get("reasoning_content"),
                    model=str(data.get("model") or self.model_name),
                    usage=usage,
                    latency_ms=latency_ms,
                    raw_finish_reason=choice.get("finish_reason"),
                )
            except (httpx.TimeoutException, httpx.TransportError, LLMProviderError) as exc:
                last_err = exc
                is_transient = isinstance(
                    exc, (httpx.TimeoutException, httpx.TransportError)
                ) or "Transient HTTP" in str(exc)
                if not is_transient or attempt == self.max_retries:
                    break
                time.sleep(min(8.0, 1.5 * (2 ** (attempt - 1))))

        raise LLMProviderError(f"LLM completion failed: {last_err}") from last_err


MockHandler = Callable[[list[dict[str, Any]], list[dict[str, Any]] | None], LLMResponse]


class MockLLMProvider(LLMProvider):
    """Deterministic offline provider for CI testing and reproducible demos."""

    def __init__(
        self,
        responses: list[LLMResponse] | None = None,
        handler: MockHandler | None = None,
        model: str = "mock-deepseek",
    ) -> None:
        self.model_name = model
        self._responses = list(responses or [])
        self._handler = handler
        self.call_history: list[dict[str, Any]] = []

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> LLMResponse:
        self.call_history.append(
            {
                "messages": messages,
                "tools": [t["function"]["name"] for t in (tools or [])],
                "temperature": temperature,
                "json_mode": json_mode,
            }
        )
        if self._handler is not None:
            resp = self._handler(messages, tools)
        elif self._responses:
            resp = self._responses.pop(0)
        else:
            resp = LLMResponse(content="Done.", model=self.model_name)

        if resp.usage.total_tokens == 0:
            est_prompt = max(20, sum(len(str(m.get("content", ""))) for m in messages) // 4)
            est_comp = max(10, len(resp.content) // 4 + 25 * len(resp.tool_calls))
            resp.usage = LLMUsage(
                prompt_tokens=est_prompt,
                completion_tokens=est_comp,
                total_tokens=est_prompt + est_comp,
                cache_hit_tokens=0,
                estimated_cost_usd=estimate_cost_usd(self.model_name, est_prompt, est_comp),
            )
        return resp


def create_default_provider(model: str | None = None) -> OpenAICompatibleProvider:
    """Create a live OpenAI-compatible provider from environment/.env variables."""
    load_dotenv()
    api_key = os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
    if not api_key:
        raise LLMProviderError(
            "Missing DEEPSEEK_API_KEY (or OPENAI_API_KEY). Set it in .env or environment variables."
        )
    base_url = os.getenv("MUTFORGE_BASE_URL") or (
        "https://api.deepseek.com/v1"
        if os.getenv("DEEPSEEK_API_KEY")
        else "https://api.openai.com/v1"
    )
    resolved_model = model or os.getenv("MUTFORGE_MODEL") or "deepseek-chat"
    timeout = float(os.getenv("MUTFORGE_TIMEOUT_SECONDS", "90"))
    retries = int(os.getenv("MUTFORGE_MAX_RETRIES", "3"))
    return OpenAICompatibleProvider(
        api_key=api_key,
        base_url=base_url,
        model=resolved_model,
        timeout_seconds=timeout,
        max_retries=retries,
    )
