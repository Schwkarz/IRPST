import asyncio
import json
import random
import re
from collections.abc import Sequence
from typing import Any

from app.core.config import settings

try:
    from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI, RateLimitError
except ImportError:  # pragma: no cover - lets local fallback logic run before deps are installed
    APIConnectionError = APIStatusError = APITimeoutError = RateLimitError = None  # type: ignore[assignment]
    AsyncOpenAI = None  # type: ignore[assignment]


class LLMUnavailableError(RuntimeError):
    """Raised when the LongCat/OpenAI-compatible client cannot be used."""


def _normalize_base_url(raw_url: str) -> str:
    match = re.search(r"https?://[^)\]\s]+", raw_url or "")
    return match.group(0).rstrip("/") if match else "https://api.longcat.chat/openai/v1"


class LLMClient:
    def __init__(self) -> None:
        self._client: Any | None = None
        if AsyncOpenAI is not None and settings.openai_api_key:
            self._client = AsyncOpenAI(
                api_key=settings.openai_api_key,
                base_url=_normalize_base_url(settings.openai_base_url),
                timeout=settings.llm_timeout_seconds,
            )

    @property
    def enabled(self) -> bool:
        return self._client is not None

    async def chat_text(
        self,
        *,
        model: str,
        messages: Sequence[dict[str, str]],
        temperature: float = 0.3,
        max_tokens: int = 1200,
    ) -> str:
        response = await self._completion(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return response.choices[0].message.content or ""

    async def chat_json(
        self,
        *,
        model: str,
        messages: Sequence[dict[str, str]],
        temperature: float = 0.1,
        max_tokens: int = 900,
    ) -> dict[str, Any]:
        content = await self.chat_text(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            json_block = re.search(r"\{.*\}", content, flags=re.S)
            if json_block:
                return json.loads(json_block.group(0))
            raise

    async def _completion(self, **kwargs: Any) -> Any:
        if self._client is None:
            raise LLMUnavailableError("LongCat client is not configured or openai package is missing.")

        last_error: Exception | None = None
        for attempt in range(settings.llm_max_retries + 1):
            try:
                return await self._client.chat.completions.create(**kwargs)
            except Exception as exc:  # noqa: BLE001 - SDK exception classes differ by version
                last_error = exc
                if attempt >= settings.llm_max_retries or not self._is_retryable(exc):
                    raise LLMUnavailableError(str(exc)) from exc
                delay = min(1.5 * (2**attempt) + random.uniform(0, 0.35), 15)
                await asyncio.sleep(delay)

        raise LLMUnavailableError(str(last_error))

    def _is_retryable(self, exc: Exception) -> bool:
        retryable_types = tuple(
            item for item in (RateLimitError, APITimeoutError, APIConnectionError) if item is not None
        )
        if retryable_types and isinstance(exc, retryable_types):
            return True
        if APIStatusError is not None and isinstance(exc, APIStatusError):
            return exc.status_code in {429, 500, 502, 503, 504}
        status_code = getattr(exc, "status_code", None)
        return status_code in {429, 500, 502, 503, 504}


llm_client = LLMClient()

