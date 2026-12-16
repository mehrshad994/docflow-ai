"""Provider abstraction: the rest of the code never imports a vendor SDK."""

from abc import ABC, abstractmethod
from typing import Any, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class AIProvider(ABC):
    """Minimal interface every concrete provider must implement."""

    name: str = "base"

    @abstractmethod
    async def generate_structured(
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        model: str | None = None,
    ) -> T:
        """Return a validated instance of ``schema``.

        Implementations must raise ``ProviderError`` when the provider is
        unreachable or returns something unusable; the caller decides whether
        to retry or to fail the document.
        """

    @abstractmethod
    async def generate_text(self, *, system: str, user: str, model: str | None = None) -> str:
        """Plain text completion (used for explanations and the assistant)."""

    async def aclose(self) -> None:  # pragma: no cover - default no-op
        return None

    @staticmethod
    def usage_info(payload: dict[str, Any]) -> tuple[int | None, int | None]:
        """Extract ``(input_tokens, output_tokens)`` when the provider reports them."""
        usage = payload.get("usage") or {}
        prompt = usage.get("prompt_tokens", usage.get("inputTokenCount"))
        completion = usage.get("completion_tokens", usage.get("outputTokenCount"))
        return (
            int(prompt) if isinstance(prompt, (int, float)) else None,
            int(completion) if isinstance(completion, (int, float)) else None,
        )


__all__ = ["AIProvider"]
