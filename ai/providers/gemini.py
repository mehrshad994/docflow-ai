"""Google Gemini provider using the REST API (no SDK dependency)."""

import asyncio
import json
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel

from ai.providers.base import AIProvider
from core.config import settings
from core.exceptions import ProviderError
from core.logging import get_logger

logger = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)

_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


class GeminiProvider(AIProvider):
    name = "gemini"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        base_url: str | None = None,
    ) -> None:
        self._api_key = api_key if api_key is not None else settings.gemini_api_key
        self._model = model or settings.ai_model
        self._timeout = timeout or settings.ai_timeout_seconds
        self._max_retries = max_retries if max_retries is not None else settings.ai_max_retries
        self._base_url = (base_url or _ENDPOINT).format(model="{model}")
        self._client: httpx.AsyncClient | None = None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=self._timeout)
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
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
                "responseSchema": _to_gemini_schema(schema),
            },
        }
        payload = await self._post(model or self._model, body)
        text = _collect_text(payload)
        try:
            return schema.model_validate_json(text)
        except Exception as exc:  # noqa: BLE001 - provider output is untrusted
            raise ProviderError(
                "Gemini returned JSON that does not match the expected schema.",
                details={"error": str(exc), "raw": text[:2000]},
            ) from exc

    async def generate_text(self, *, system: str, user: str, model: str | None = None) -> str:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0},
        }
        payload = await self._post(model or self._model, body)
        return _collect_text(payload)

    async def _post(self, model: str, body: dict[str, Any]) -> dict[str, Any]:
        if not self._api_key:
            raise ProviderError("No API key configured for the gemini provider.")

        url = self._base_url.format(model=model)
        headers = {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}
        last_error: Exception | None = None

        for attempt in range(1, self._max_retries + 1):
            try:
                response = await self._http().post(url, json=body, headers=headers)
            except httpx.HTTPError as exc:
                last_error = exc
                logger.warning("Gemini transport error (attempt %s): %s", attempt, exc)
                await asyncio.sleep(_backoff(attempt))
                continue

            if response.status_code in _RETRYABLE_STATUS:
                last_error = ProviderError(f"Gemini HTTP {response.status_code}.")
                await asyncio.sleep(_backoff(attempt))
                continue

            if response.status_code >= 400:
                raise ProviderError(
                    f"Gemini rejected the request (HTTP {response.status_code}).",
                    details={"body": response.text[:1000]},
                )

            try:
                return response.json()
            except ValueError as exc:
                raise ProviderError("Gemini returned a non-JSON response.") from exc

        raise ProviderError(
            "Gemini is unavailable after retries.",
            details={"error": str(last_error) if last_error else None},
        )


def _backoff(attempt: int) -> float:
    return min(8.0, 0.5 * (2 ** (attempt - 1)))


def _collect_text(payload: dict[str, Any]) -> str:
    candidates = payload.get("candidates") or []
    if not candidates:
        raise ProviderError(
            "Gemini response contains no candidates.",
            details={"payload": json.dumps(payload)[:1000]},
        )
    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
    if not text:
        raise ProviderError("Gemini returned an empty message.")
    return text


def _to_gemini_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """Convert a Pydantic JSON schema to Gemini's supported subset.

    Gemini rejects several JSON Schema keywords (``$defs``, ``anyOf`` with
    null, ...), so optional values are flattened to plain nullable fields.
    """
    raw = schema.model_json_schema()
    raw.pop("$defs", None)
    raw.pop("definitions", None)
    raw.pop("title", None)
    _strip(raw)
    return raw


def _strip(node: Any) -> None:
    if isinstance(node, dict):
        node.pop("title", None)
        node.pop("default", None)
        for key in ("anyOf", "allOf", "oneOf"):
            if key in node:
                variants = [v for v in node[key] if v.get("type") != "null"]
                non_null = [v for v in variants if "type" in v]
                if len(non_null) == 1 and len(variants) == 1:
                    node.update(non_null[0])
                else:
                    node.update(non_null[0] if non_null else variants[0])
                node.pop(key)
        for value in node.values():
            _strip(value)
    elif isinstance(node, list):
        for item in node:
            _strip(item)


__all__ = ["GeminiProvider"]
