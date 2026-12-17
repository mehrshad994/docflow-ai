"""End-to-end smoke test against the real configured database (PostgreSQL).

Unlike the pytest suite (which runs on SQLite), this exercises the production
engine, the real ``FOR UPDATE SKIP LOCKED`` claim path and the HTTP app on a
single event loop. Run it after ``alembic upgrade head``:

    python scripts/pg_smoke.py

What it checks:
  1. register + login of a throwaway tenant
  2. upload a clean invoice (unique bytes and invoice number) -> ``extracted``
  3. duplicate detection on PG: identical bytes -> ``exact_duplicate``,
     same invoice number with different bytes -> ``possible_duplicate``
  4. extraction values, validation findings, job and AI-execution rows

Exit code 0 on success. Safe to re-run: every run uses fresh identifiers.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Must be set before the application reads its configuration.
os.environ.setdefault("AI_PROVIDER", "mock")
os.environ.setdefault("SECRET_KEY", "smoke-test-secret-not-for-production")
os.environ.setdefault("STORAGE_ROOT", tempfile.mkdtemp(prefix="docflow-smoke-"))

import httpx  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker  # noqa: E402

from api.app import create_app  # noqa: E402
from db.session import engine  # noqa: E402
from models import AIExecution, Document, Job  # noqa: E402
from tests.pdf_builder import INVOICE_TEXT, build_pdf  # noqa: E402
from workers import Worker  # noqa: E402


def invoice_for(
    number: str, *, supplier: str = "Example Supplier GmbH", marker: str = ""
) -> bytes:
    """The fixture invoice with a unique invoice number/supplier (and marker).

    Varying the supplier as well as the invoice number makes duplicate
    detection deterministic across runs: no previous document in this
    organization can share the (supplier, number, total) tuple.
    """
    text = INVOICE_TEXT.replace("INV-2026-001", number).replace(
        "Example Supplier GmbH", supplier
    )
    if marker:
        text += f"Run: {marker}\n"
    return build_pdf(text)


async def main() -> int:
    run_id = uuid.uuid4().hex[:8].upper()
    invoice_number = f"INV-SMOKE-{run_id}"

    app = create_app()
    factory = async_sessionmaker(engine, expire_on_commit=False)
    failures: list[str] = []

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        # 1. register a throwaway tenant (log in if a previous run made it)
        response = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "smoke@example.com",
                "password": "smoke-password-1",
                "full_name": "Smoke Tester",
                "organization_name": "Smoke Org",
            },
        )
        if response.status_code == 409:
            response = await client.post(
                "/api/v1/auth/login",
                json={"email": "smoke@example.com", "password": "smoke-password-1"},
            )
        if response.status_code != 200:
            print(f"register/login failed: {response.status_code} {response.text}")
            return 1
        headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
        print(f"1. authenticated tenant (HTTP {response.status_code})")

        # 2. upload a clean, unique invoice (unique number AND supplier, so no
        #    earlier smoke run can match its duplicate tuple)
        clean = invoice_for(invoice_number, supplier=f"Smoke Supplier {run_id}", marker=run_id)
        response = await client.post(
            "/api/v1/documents/upload",
            headers=headers,
            files={"file": ("smoke-invoice.pdf", clean, "application/pdf")},
        )
        if response.status_code != 201:
            print(f"upload failed: {response.status_code} {response.text}")
            return 1
        document = response.json()
        print(f"2. uploaded document {document['id']} status={document['processing_status']}")

    # 3. drain the worker (real queue claim: FOR UPDATE SKIP LOCKED on PG)
    processed = await Worker(session_factory=factory).drain()
    print(f"3. worker processed {processed} job(s)")
    if processed != 1:
        failures.append(f"expected 1 processed job, got {processed}")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        after = (await client.get(f"/api/v1/documents/{document['id']}", headers=headers)).json()
        print(f"4. document status={after['processing_status']} type={after['document_type']}")
        if after["processing_status"] != "extracted":
            failures.append(f"clean invoice must end 'extracted', got {after['processing_status']}")

        extraction = (
            await client.get(f"/api/v1/documents/{document['id']}/extraction", headers=headers)
        ).json()
        invoice = extraction["invoice"]
        print(
            f"5. extracted invoice_number={invoice['invoice_number']} "
            f"total={invoice['total']!r} fields={len(extraction['fields'])}"
        )
        if invoice["invoice_number"] != invoice_number:
            failures.append(f"unexpected invoice_number {invoice['invoice_number']}")
        # Money must serialise as a JSON decimal string, never a float.
        if invoice["total"] != "1130.50" or not isinstance(invoice["total"], str):
            failures.append(f"unexpected total {invoice['total']!r}")

        validation = (
            await client.get(f"/api/v1/documents/{document['id']}/validation", headers=headers)
        ).json()
        print(
            f"6. validation is_valid={validation['is_valid']} "
            f"failed={validation['failed']} missing={validation['missing']}"
        )
        if not validation["is_valid"]:
            failures.append("clean invoice must pass validation")

        # 7. duplicate detection on PostgreSQL:
        #    a) identical bytes, same tuple   -> exact_duplicate (sha256)
        #    b) same invoice no., other supplier -> possible_duplicate
        twins: list[tuple[str, bytes, str]] = [
            ("same bytes", clean, "exact_duplicate"),
            (
                "same invoice number",
                invoice_for(
                    invoice_number,
                    supplier=f"Other Supplier {run_id}",
                    marker=f"other-{run_id}",
                ),
                "possible_duplicate",
            ),
        ]
        twin_ids: list[str] = []
        for label, content, _expected in twins:
            response = await client.post(
                "/api/v1/documents/upload",
                headers=headers,
                files={"file": (f"smoke-dup-{label.replace(' ', '-')}.pdf", content, "application/pdf")},
            )
            if response.status_code != 201:
                failures.append(f"{label}: twin upload failed {response.status_code}")
            else:
                twin_ids.append(response.json()["id"])

        await Worker(session_factory=factory).drain()

        for (label, _content, expected_level), twin_id in zip(twins, twin_ids, strict=False):
            duplicates = (
                await client.get(f"/api/v1/documents/{twin_id}/duplicates", headers=headers)
            ).json()
            level = duplicates.get("duplicate_level")
            print(f"8. {label}: duplicate_level={level} matched={duplicates.get('matched_document_id')}")
            if level != expected_level:
                failures.append(f"{label}: expected {expected_level}, got {level}")

    # 9. direct database assertions (job + audit rows really persisted)
    async with factory() as session:
        job = await session.scalar(select(Job).where(Job.document_id == document["id"]))
        executions = (
            await session.scalars(
                select(AIExecution).where(AIExecution.document_id == document["id"])
            )
        ).all()
        stored = await session.get(Document, document["id"])
        print(
            f"9. db: job={job.status if job else None} attempts={job.attempts if job else '-'} "
            f"ai_executions={len(executions)} stored_status={stored.processing_status}"
        )
        if job is None or job.status != "succeeded":
            failures.append(f"job should be succeeded, is {job and job.status}")
        if not executions:
            failures.append("ai_executions rows missing")
        if not all(e.status == "succeeded" for e in executions):
            failures.append("an ai_execution did not succeed")

    await engine.dispose()

    if failures:
        print("SMOKE FAILED:")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SMOKE OK: upload -> queue -> SKIP LOCKED claim -> extract -> validate -> duplicates -> API read")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
