"""OpenAI-compatible chat-completions provider (OpenAI, Azure-compatible, local)."""

import asyncio
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel

from ai.providers.base import AIProvider
from core.config import settings
from core.exceptions import ProviderError
from core.logging import get_logger

logger = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)

_RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class OpenAICompatibleProvider(AIProvider):
    name = "openai"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        self._api_key = api_key if api_key is not None else settings.openai_api_key
        self._base_url = (base_url or settings.ai_base_url or "https://api.openai.com/v1").rstrip("/")
        self._model = model or settings.ai_model
        self._timeout = timeout or settings.ai_timeout_seconds
        self._max_retries = max_retries if max_retries is not None else settings.ai_max_retries
        self._client: httpx.AsyncClient | None = None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                timeout=self._timeout,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()

    async def generate_structured(
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        model: str | None = None,
    ) -> T:
        body: dict[str, Any] = {
            "model": model or self._model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "schema": schema.model_json_schema(),
                },
            },
        }
        payload = await self._post("/chat/completions", body)
        content = _first_content(payload)
        try:
            return schema.model_validate_json(content)
        except Exception as exc:  # noqa: BLE001 - provider output is untrusted
            raise ProviderError(
                "Provider returned JSON that does not match the expected schema.",
                details={"error": str(exc), "raw": content[:2000]},
            ) from exc

    async def generate_text(self, *, system: str, user: str, model: str | None = None) -> str:
        body = {
            "model": model or self._model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        payload = await self._post("/chat/completions", body)
        return _first_content(payload)

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        if not self._api_key:
            raise ProviderError("No API key configured for the openai provider.")

        last_error: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            try:
                response = await self._http().post(path, json=body)
            except httpx.HTTPError as exc:
                last_error = exc
                logger.warning("AI provider transport error (attempt %s): %s", attempt, exc)
                await asyncio.sleep(_backoff(attempt))
                continue

            if response.status_code in _RETRYABLE_STATUS:
                last_error = ProviderError(
                    f"Provider responded with HTTP {response.status_code}."
                )
                logger.warning(
                    "AI provider retryable status %s (attempt %s)",
                    response.status_code,
                    attempt,
                )
                await asyncio.sleep(_backoff(attempt))
                continue

            if response.status_code >= 400:
                raise ProviderError(
                    f"Provider rejected the request (HTTP {response.status_code}).",
                    details={"body": response.text[:1000]},
                )

            try:
                return response.json()
            except ValueError as exc:
                raise ProviderError("Provider returned a non-JSON response.") from exc

        raise ProviderError(
            "Provider is unavailable after retries.",
            details={"error": str(last_error) if last_error else None},
        )


def _backoff(attempt: int) -> float:
    return min(8.0, 0.5 * (2 ** (attempt - 1)))


def _first_content(payload: dict[str, Any]) -> str:
    choices = payload.get("choices") or []
    if not choices:
        raise ProviderError("Provider response contains no choices.")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    if not content:
        raise ProviderError("Provider returned an empty message.")
    return str(content)


__all__ = ["OpenAICompatibleProvider"]
