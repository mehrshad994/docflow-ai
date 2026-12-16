"""Ad-hoc harness: run the pipeline outside pytest to isolate harness issues."""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("AI_PROVIDER", "mock")
os.environ.setdefault("SECRET_KEY", "x" * 32)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from core.config import settings  # noqa: E402
from models import Base, Document, Invoice, Job, ValidationResult  # noqa: E402
from repositories import JobRepository  # noqa: E402
from tests.pdf_builder import invoice_pdf  # noqa: E402
from workers import Worker  # noqa: E402

settings.storage_root = Path(tempfile.mkdtemp()) / "storage"
settings.storage_root.mkdir(parents=True, exist_ok=True)


async def main() -> None:
    db_path = Path(tempfile.mkdtemp()) / "harness.db"
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_path}", poolclass=NullPool,
        connect_args={"check_same_thread": False},
    )
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    data = invoice_pdf()
    from core.storage import LocalStorage

    storage = LocalStorage()
    key = storage.save("org-1", data, ".pdf")

    async with factory() as session:
        document = Document(
            organization_id="org-1",
            uploaded_by="user-1",
            original_filename="inv.pdf",
            storage_key=key,
            mime_type="application/pdf",
            file_size=len(data),
            sha256_hash="a" * 64,
        )
        session.add(document)
        await session.flush()
        await JobRepository(session).enqueue(
            "process_document",
            {"document_id": document.id},
            document_id=document.id,
            organization_id="org-1",
        )
        await session.commit()
        doc_id = document.id

    processed = await Worker(session_factory=factory).drain()
    print("processed jobs:", processed)

    async with factory() as session:
        document = await session.get(Document, doc_id)
        print("status:", document.processing_status, "type:", document.document_type)
        invoice = await session.scalar(select(Invoice).where(Invoice.document_id == doc_id))
        print("invoice:", invoice.invoice_number if invoice else None, invoice.total if invoice else None)
        results = (await session.scalars(select(ValidationResult))).all()
        print("checks:", [(r.validation_type, r.status) for r in results])
        job = await session.scalar(select(Job))
        print("job:", job.status, job.last_error)

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
