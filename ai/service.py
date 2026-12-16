"""AI orchestration: prompts -> provider -> validated result -> audit row.

Every call is recorded in ``ai_executions`` (tokens, latency, prompt version,
status) so cost and quality can be inspected per document and per prompt
version instead of being guessed.
"""

import time
from typing import TypeVar

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ai.prompts import (
    CLASSIFICATION_PROMPT_VERSION,
    EXTRACTION_PROMPT_VERSION,
    build_classification_messages,
    build_extraction_messages,
)
from ai.providers import AIProvider, get_provider
from ai.schemas import ClassificationResult, ExtractionResult
from core.config import settings
from core.exceptions import ProviderError
from core.logging import get_logger
from models import AIExecution

logger = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)


class AIService:
    def __init__(
        self,
        session: AsyncSession,
        provider: AIProvider | None = None,
        *,
        owns_provider: bool | None = None,
    ) -> None:
        self._session = session
        self._provider = provider or get_provider()
        self._owns_provider = owns_provider if owns_provider is not None else provider is None

    async def aclose(self) -> None:
        if self._owns_provider:
            await self._provider.aclose()

    def _model_name(self) -> str:
        return "mock-1" if self._provider.name == "mock" else settings.ai_model

    async def classify(
        self, document_text: str, *, document_id: str | None, organization_id: str | None
    ) -> ClassificationResult:
        system, user = build_classification_messages(document_text)
        return await self._invoke(
            ClassificationResult,
            system=system,
            user=user,
            operation="classify",
            prompt_version=CLASSIFICATION_PROMPT_VERSION,
            document_id=document_id,
            organization_id=organization_id,
        )

    async def extract_invoice(
        self, document_text: str, *, document_id: str | None, organization_id: str | None
    ) -> ExtractionResult:
        system, user = build_extraction_messages(document_text)
        return await self._invoke(
            ExtractionResult,
            system=system,
            user=user,
            operation="extract_invoice",
            prompt_version=EXTRACTION_PROMPT_VERSION,
            document_id=document_id,
            organization_id=organization_id,
        )

    async def _invoke(
        self,
        schema: type[T],
        *,
        system: str,
        user: str,
        operation: str,
        prompt_version: str,
        document_id: str | None,
        organization_id: str | None,
    ) -> T:
        started = time.perf_counter()
        execution = AIExecution(
            organization_id=organization_id,
            document_id=document_id,
            provider=self._provider.name,
            model=self._model_name(),
            operation=operation,
            prompt_version=prompt_version,
            status="running",
        )
        self._session.add(execution)
        await self._session.flush()

        try:
            result = await self._provider.generate_structured(
                system=system, user=user, schema=schema
            )
        except ProviderError as exc:
            execution.status = "failed"
            execution.error_message = exc.message
            execution.latency_ms = int((time.perf_counter() - started) * 1000)
            await self._session.flush()
            logger.warning("AI operation %s failed: %s", operation, exc.message)
            raise

        execution.status = "succeeded"
        execution.latency_ms = int((time.perf_counter() - started) * 1000)
        await self._session.flush()
        return result


def settings_model(provider: AIProvider) -> str:
    from core.config import settings

    return settings.ai_model if provider.name != "mock" else "mock-1"


__all__ = ["AIService"]
