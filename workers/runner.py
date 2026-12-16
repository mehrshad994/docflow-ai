"""Background worker that drains the database job queue.

Run it with ``python -m workers``. The same code path is exercised in tests via
``Worker.run_once()`` so the production pipeline is what the test suite tests.
"""

import asyncio
import os
import socket
import uuid
from collections.abc import Awaitable, Callable

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from core.config import settings
from core.logging import configure_logging, get_logger
from db.session import SessionLocal
from models import Job, JobType
from repositories import JobRepository
from workflows import DocumentPipeline

logger = get_logger(__name__)

Handler = Callable[[AsyncSession, Job], Awaitable[None]]


def default_handlers() -> dict[str, Handler]:
    async def handle_process_document(session: AsyncSession, job: Job) -> None:
        payload = job.payload or {}
        document_id = payload.get("document_id")
        if not document_id:
            raise ValueError("process_document job has no document_id")
        if not job.organization_id:
            raise ValueError("process_document job has no organization_id")
        await DocumentPipeline(session).run(document_id, job.organization_id)

    return {JobType.PROCESS_DOCUMENT.value: handle_process_document}


class Worker:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        *,
        worker_id: str | None = None,
        handlers: dict[str, Handler] | None = None,
        poll_interval: float | None = None,
    ) -> None:
        self._session_factory = session_factory or SessionLocal
        self._worker_id = worker_id or f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        self._handlers = handlers or default_handlers()
        self._poll_interval = poll_interval or settings.worker_poll_interval_seconds
        self._stopping = False

    @property
    def worker_id(self) -> str:
        return self._worker_id

    def stop(self) -> None:
        self._stopping = True

    async def run_forever(self) -> None:
        logger.info("Worker %s started", self._worker_id)
        while not self._stopping:
            worked = await self.run_once()
            if not worked:
                await asyncio.sleep(self._poll_interval)
        logger.info("Worker %s stopped", self._worker_id)

    async def run_once(self) -> bool:
        """Claim and execute a single job. Returns False when the queue is empty."""
        async with self._session_factory() as session:
            repository = JobRepository(session)
            job = await repository.claim(self._worker_id)
            if job is None:
                return False

            handler = self._handlers.get(job.job_type)
            if handler is None:
                await repository.mark_dead(job, f"No handler for job type '{job.job_type}'")
                await session.commit()
                return True

            try:
                await handler(session, job)
            except Exception as exc:  # noqa: BLE001 - one bad job must not kill the worker
                logger.exception("Job %s failed (attempt %s)", job.id, job.attempts)
                await repository.mark_failed(job, f"{type(exc).__name__}: {exc}")
                await session.commit()
            else:
                await repository.mark_succeeded(job)
                await session.commit()
        return True

    async def drain(self, *, max_jobs: int = 100) -> int:
        """Process everything currently queued (used by tests and scripts)."""
        processed = 0
        for _ in range(max_jobs):
            if not await self.run_once():
                break
            processed += 1
        return processed

    async def requeue_stuck_jobs(self) -> int:
        async with self._session_factory() as session:
            repository = JobRepository(session)
            count = await repository.requeue_stuck()
            await session.commit()
            return count

    async def purge(self, *, job_type: str | None = None) -> int:
        """Delete finished jobs (housekeeping for dev environments)."""
        async with self._session_factory() as session:
            conditions = [Job.status.in_(["succeeded", "dead"])]
            if job_type:
                conditions.append(Job.job_type == job_type)
            result = await session.execute(delete(Job).where(*conditions))
            await session.commit()
            return int(result.rowcount or 0)


async def main() -> None:  # pragma: no cover - manual entry point
    configure_logging()
    worker = Worker()
    logger.info("DocFlow worker online (provider=%s)", settings.ai_provider)
    await worker.run_forever()


if __name__ == "__main__":  # pragma: no cover
    asyncio.run(main())


__all__ = ["Worker", "default_handlers"]
