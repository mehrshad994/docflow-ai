"""Probe which Gemini models answer a structured-output call quickly.

Usage:  python -m scripts.probe_models
Useful when Google retires a model (as it did with gemini-2.0-flash) or when
a model is under heavy load: the fastest correct model is the one to put in
``AI_MODEL``.
"""

import asyncio
import time

from ai.providers.gemini import GeminiProvider
from ai.schemas import ClassificationResult
from evals.runner import build_classification_messages

MODELS = (
    "gemini-3.5-flash",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
)


async def try_model(model: str) -> None:
    provider = GeminiProvider(model=model, timeout=45.0, max_retries=1)
    system, user = build_classification_messages("INVOICE INV-1 ACME Total 100 EUR")
    started = time.perf_counter()
    try:
        result = await provider.generate_structured(
            system=system, user=user, schema=ClassificationResult
        )
        elapsed = time.perf_counter() - started
        print(f"{model:26} OK   {elapsed:5.1f}s -> {result.document_type} conf={result.confidence}")
    except Exception as exc:  # noqa: BLE001 - probe script
        elapsed = time.perf_counter() - started
        message = getattr(exc, "message", str(exc))
        print(f"{model:26} FAIL {elapsed:5.1f}s {type(exc).__name__} {message[:120]}")
    finally:
        await provider.aclose()


async def main() -> None:
    for model in MODELS:
        await try_model(model)


if __name__ == "__main__":
    asyncio.run(main())
