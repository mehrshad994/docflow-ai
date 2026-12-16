"""Job queue persistence: enqueue, claim, succeed, fail."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from models import Job


class JobRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def enqueue(
        self,
        job_type: str,
        payload: dict,
        *,
        document_id: str | None = None,
        organization_id: str | None = None,
        run_at: datetime | None = None,
        max_attempts: int = 3,
    ) -> Job:
        job = Job(
            job_type=job_type,
            payload=payload,
            status="pending",
            run_at=(run_at or datetime.now(UTC)).isoformat(),
            document_id=document_id,
            organization_id=organization_id,
            max_attempts=max_attempts,
        )
        self._session.add(job)
        await self._session.flush()
        return job

    async def claim(self, worker_id: str, *, job_types: list[str] | None = None) -> Job | None:
        """Atomically take one runnable job.

        PostgreSQL uses ``FOR UPDATE SKIP LOCKED`` so parallel workers never
        claim the same row. SQLite (tests) has no ``SKIP LOCKED``; the
        single-process test runner does not need it.
        """
        now = datetime.now(UTC).isoformat()
        conditions = [
            Job.status == "pending",
            Job.attempts < Job.max_attempts,
            Job.run_at <= now,
        ]
        if job_types:
            conditions.append(Job.job_type.in_(job_types))

        if self._session.get_bind().dialect.name == "postgresql":
            result = await self._session.execute(
                select(Job)
                .where(*conditions)
                .order_by(Job.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            job = result.scalar_one_or_none()
        else:
            job = await self._session.scalar(
                select(Job).where(*conditions).order_by(Job.created_at).limit(1)
            )

        if job is None:
            return None

        job.status = "running"
        job.attempts += 1
        job.locked_by = worker_id
        await self._session.flush()
        return job

    async def mark_succeeded(self, job: Job) -> None:
        job.status = "succeeded"
        job.last_error = None
        job.locked_by = None
        await self._session.flush()

    async def mark_failed(self, job: Job, error: str) -> None:
        job.last_error = error[:4000]
        job.locked_by = None
        if job.attempts >= job.max_attempts:
            job.status = "dead"
        else:
            job.status = "pending"
            # Simple linear backoff: 5s, 15s, 30s ... capped at 60s.
            delay_seconds = min(60, 5 * job.attempts)
            job.run_at = (datetime.now(UTC) + timedelta(seconds=delay_seconds)).isoformat()
        await self._session.flush()

    async def mark_dead(self, job: Job, error: str) -> None:
        """Fail permanently: retrying can never succeed (bad payload, no handler)."""
        job.status = "dead"
        job.last_error = error[:4000]
        job.locked_by = None
        job.attempts = job.max_attempts
        await self._session.flush()

    async def requeue_stuck(self, older_than_seconds: int = 900) -> int:
        """Return jobs whose worker died while running them to the queue."""
        cutoff = datetime.now(UTC) - timedelta(seconds=older_than_seconds)
        result = await self._session.execute(
            update(Job)
            .where(Job.status == "running", Job.updated_at < cutoff)
            .values(status="pending", locked_by=None, run_at=datetime.now(UTC).isoformat())
        )
        return int(result.rowcount or 0)


__all__ = ["JobRepository"]
