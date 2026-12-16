from ai.providers.base import AIProvider
from ai.providers.gemini import GeminiProvider
from ai.providers.mock import MockProvider
from ai.providers.openai_compatible import OpenAICompatibleProvider
from core.config import settings
from core.exceptions import ValidationFailedError

_PROVIDERS = {
    "mock": MockProvider,
    "openai": OpenAICompatibleProvider,
    "gemini": GeminiProvider,
}


def get_provider(name: str | None = None) -> AIProvider:
    """Build the provider selected by ``AI_PROVIDER``.

    The selection is configuration-driven so switching vendors never requires
    a code change, and no API key is ever read from source code.
    """
    resolved = (name or settings.ai_provider).strip().lower()
    try:
        factory = _PROVIDERS[resolved]
    except KeyError as exc:
        raise ValidationFailedError(
            f"Unknown AI provider '{resolved}'.",
            details={"available": sorted(_PROVIDERS)},
        ) from exc
    return factory()


__all__ = [
    "AIProvider",
    "GeminiProvider",
    "MockProvider",
    "OpenAICompatibleProvider",
    "get_provider",
]
