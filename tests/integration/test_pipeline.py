"""Full pipeline: upload -> queue -> worker -> extraction, validation, duplicates."""

from tests.conftest import auth_headers, register, upload_invoice
from tests.pdf_builder import build_pdf, invoice_pdf


def _statuses(document_json: dict) -> str:
    return document_json["processing_status"]


async def test_pipeline_extracts_and_validates_a_clean_invoice(
    client, session_factory
):
    from workers import Worker

    token = register(client)
    document = upload_invoice(client, token, invoice_pdf(), "invoice.pdf")
    headers = auth_headers(token)

    processed = await Worker(session_factory=session_factory).drain()
    assert processed == 1

    after = client.get(f"/api/v1/documents/{document['id']}", headers=headers).json()
    assert _statuses(after) == "extracted"
    assert after["document_type"] == "purchase_invoice"
    assert after["page_count"] == 1

    extraction = client.get(
        f"/api/v1/documents/{document['id']}/extraction", headers=headers
    ).json()
    invoice = extraction["invoice"]
    assert invoice["invoice_number"] == "INV-2026-001"
    assert invoice["issue_date"] == "2026-12-10"
    assert invoice["currency"] == "EUR"
    assert float(invoice["total"]) == 1130.50
    # Money must never reach the client as a JSON float.
    assert invoice["total"] == "1130.50" and isinstance(invoice["total"], str)
    assert invoice["supplier"]["name"] == "Example Supplier GmbH"
    assert len(invoice["line_items"]) == 1
    assert float(invoice["line_items"][0]["quantity"]) == 2
    assert float(invoice["line_items"][0]["unit_price"]) == 500.00

    field_names = {f["field_name"] for f in extraction["fields"]}
    assert {"invoice_number", "issue_date", "total", "supplier.name"} <= field_names
    assert extraction["extraction_confidence"] > 0

    validation = client.get(
        f"/api/v1/documents/{document['id']}/validation", headers=headers
    ).json()
    assert validation["failed"] == 0
    assert validation["missing"] == 0
    assert validation["is_valid"] is True
    assert validation["duplicate_level"] == "no_duplicate_found"

    pages = client.get(f"/api/v1/documents/{document['id']}", headers=headers)
    assert pages.status_code == 200


async def test_pipeline_flags_a_total_mismatch_for_review(client, session_factory):
    from workers import Worker

    token = register(client)
    document = upload_invoice(
        client,
        token,
        build_pdf(
            [
                "INVOICE",
                "Invoice Number: INV-2026-002",
                "Invoice Date: 2026-12-10",
                "Currency: EUR",
                "Supplier: Other Supplier Ltd",
                "Subtotal: 1000.00",
                "Tax Rate: 10.00",
                "Tax Amount: 100.00",
                "Total: 999.99",
                "Widget 5 200.00 1000.00",
            ]
        ),
        "mismatch.pdf",
    )
    headers = auth_headers(token)

    await Worker(session_factory=session_factory).drain()

    after = client.get(f"/api/v1/documents/{document['id']}", headers=headers).json()
    assert _statuses(after) == "needs_review"

    validation = client.get(
        f"/api/v1/documents/{document['id']}/validation", headers=headers
    ).json()
    assert validation["is_valid"] is False
    failed_types = {c["validation_type"] for c in validation["checks"] if c["status"] == "failed"}
    assert "total" in failed_types


async def test_pipeline_detects_an_identical_reupload(client, session_factory):
    from workers import Worker

    token = register(client)
    headers = auth_headers(token)
    first = upload_invoice(client, token, invoice_pdf(), "one.pdf")
    second = upload_invoice(client, token, invoice_pdf(), "renamed-copy.pdf")

    await Worker(session_factory=session_factory).drain()

    first_after = client.get(f"/api/v1/documents/{first['id']}", headers=headers).json()
    second_after = client.get(f"/api/v1/documents/{second['id']}", headers=headers).json()

    assert _statuses(first_after) == "extracted"
    assert _statuses(second_after) == "needs_review"

    duplicates = client.get(
        f"/api/v1/documents/{second['id']}/duplicates", headers=headers
    ).json()
    assert duplicates["duplicate_level"] == "exact_duplicate"
    assert duplicates["matched_document_id"] == first["id"]
    assert duplicates["reason"]


async def test_ai_executions_are_recorded(client, session_factory):
    from sqlalchemy import select

    from models import AIExecution
    from workers import Worker

    token = register(client)
    upload_invoice(client, token, invoice_pdf())
    await Worker(session_factory=session_factory).drain()

    async with session_factory() as session:
        executions = (await session.scalars(select(AIExecution))).all()

    operations = {e.operation for e in executions}
    assert {"classify", "extract_invoice"} <= operations
    assert all(e.status == "succeeded" for e in executions)
    assert all(e.provider == "mock" for e in executions)
    assert all(e.prompt_version for e in executions)
    assert all(e.latency_ms is not None and e.latency_ms >= 0 for e in executions)


async def test_retry_requeues_a_failed_document(client, session_factory):
    from sqlalchemy import select

    from models import Job
    from workers import Worker

    token = register(client)
    document = upload_invoice(client, token, invoice_pdf())
    headers = auth_headers(token)

    # First run succeeds; the retry endpoint must create a second job.
    await Worker(session_factory=session_factory).drain()
    response = client.post(
        f"/api/v1/documents/{document['id']}/retry", headers=headers
    )
    assert response.status_code == 200

    async with session_factory() as session:
        jobs = (await session.scalars(select(Job))).all()
    assert len(jobs) == 2

    await Worker(session_factory=session_factory).drain()
    after = client.get(f"/api/v1/documents/{document['id']}", headers=headers).json()
    assert _statuses(after) in {"extracted", "needs_review"}


async def test_worker_marks_a_broken_job_as_dead(client, session_factory):
    from sqlalchemy import select

    from models import Job
    from repositories import JobRepository
    from workers import Worker

    token = register(client)
    upload_invoice(client, token, invoice_pdf())

    async with session_factory() as session:
        repository = JobRepository(session)
        await repository.enqueue(
            "unknown_job_type", {"document_id": None}, organization_id="org"
        )
        await session.commit()

    await Worker(session_factory=session_factory).drain(max_jobs=10)

    async with session_factory() as session:
        jobs = (await session.scalars(select(Job))).all()

    dead = [j for j in jobs if j.status == "dead"]
    assert dead, "an unknown job type must be marked dead, not retried forever"
    assert "No handler" in (dead[0].last_error or "")
