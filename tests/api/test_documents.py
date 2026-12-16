"""Document upload, listing, preview, RBAC and tenant isolation."""

from tests.conftest import auth_headers, register, upload_invoice
from tests.pdf_builder import build_pdf, invoice_pdf


async def test_upload_stores_metadata_and_queues_the_job(client, session_factory):
    token = register(client)
    document = upload_invoice(client, token, invoice_pdf(), "invoice.pdf")

    assert document["processing_status"] == "queued"
    assert document["mime_type"] == "application/pdf"
    assert document["original_filename"] == "invoice.pdf"
    assert document["file_size"] > 0
    assert len(document["sha256_hash"]) == 64
    # The storage key must never expose the user supplied filename.
    assert "invoice.pdf" not in document.get("storage_key", "")

    from sqlalchemy import select

    from models import Job

    async with session_factory() as session:
        jobs = (await session.scalars(select(Job))).all()
    assert len(jobs) == 1
    assert jobs[0].job_type == "process_document"
    assert jobs[0].status == "pending"


async def test_document_can_be_listed_fetched_and_downloaded(client):
    token = register(client)
    document = upload_invoice(client, token, invoice_pdf())
    headers = auth_headers(token)

    listing = client.get("/api/v1/documents", headers=headers)
    assert listing.status_code == 200
    assert listing.json()["total"] == 1

    fetched = client.get(f"/api/v1/documents/{document['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == document["id"]

    download = client.get(f"/api/v1/documents/{document['id']}/file", headers=headers)
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("application/pdf")
    assert download.content[:5] == b"%PDF-"


async def test_status_endpoint_reports_the_current_state(client):
    token = register(client)
    document = upload_invoice(client, token, invoice_pdf())

    response = client.get(
        f"/api/v1/documents/{document['id']}/status", headers=auth_headers(token)
    )
    assert response.status_code == 200
    assert response.json()["processing_status"] == "queued"


async def test_invalid_files_are_rejected(client):
    token = register(client)
    headers = auth_headers(token)

    text_file = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("notes.txt", b"just text", "text/plain")},
    )
    assert text_file.status_code == 415

    disguised = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("fake.pdf", b"<html>not a pdf</html>", "application/pdf")},
    )
    assert disguised.status_code == 415

    empty = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert empty.status_code == 415


async def test_size_limit_is_enforced(client, monkeypatch):
    from core.config import settings

    token = register(client)
    monkeypatch.setattr(settings, "max_upload_mb", 1)

    response = client.post(
        "/api/v1/documents/upload",
        headers=auth_headers(token),
        files={"file": ("huge.pdf", b"x" * (2 * 1024 * 1024), "application/pdf")},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


async def test_delete_removes_the_document(client):
    token = register(client)
    document = upload_invoice(client, token, invoice_pdf())
    headers = auth_headers(token)

    response = client.delete(f"/api/v1/documents/{document['id']}", headers=headers)
    assert response.status_code == 200

    assert client.get(f"/api/v1/documents/{document['id']}", headers=headers).status_code == 404
    assert client.get("/api/v1/documents", headers=headers).json()["total"] == 0


async def test_unknown_document_returns_404(client):
    token = register(client)
    response = client.get(
        "/api/v1/documents/00000000-0000-0000-0000-000000000000",
        headers=auth_headers(token),
    )
    assert response.status_code == 404


async def test_search_and_status_filters(client):
    token = register(client)
    upload_invoice(client, token, invoice_pdf(), "alpha.pdf")
    upload_invoice(client, token, build_pdf(["other"]), "beta.pdf")
    headers = auth_headers(token)

    search = client.get("/api/v1/documents", params={"search": "alpha"}, headers=headers)
    assert search.json()["total"] == 1

    filtered = client.get(
        "/api/v1/documents", params={"status": "queued"}, headers=headers
    )
    assert filtered.json()["total"] == 2

    no_match = client.get(
        "/api/v1/documents", params={"status": "approved"}, headers=headers
    )
    assert no_match.json()["total"] == 0


async def test_documents_of_another_organization_are_invisible(client):
    owner = register(client, email="one@example.com")
    other = register(client, email="two@example.com")
    document = upload_invoice(client, owner, invoice_pdf())

    response = client.get(
        f"/api/v1/documents/{document['id']}", headers=auth_headers(other)
    )
    assert response.status_code == 404

    listing = client.get("/api/v1/documents", headers=auth_headers(other))
    assert listing.json()["total"] == 0


async def test_viewer_can_read_but_not_upload(client):
    owner = register(client, email="owner@example.com")
    viewer = register(client, email="viewer@example.com")

    added = client.post(
        "/api/v1/organizations/members",
        headers=auth_headers(owner),
        json={"email": "viewer@example.com", "role": "viewer"},
    )
    assert added.status_code == 201, added.text

    document = upload_invoice(client, owner, invoice_pdf())
    owner_org = client.get("/api/v1/auth/me", headers=auth_headers(owner)).json()[
        "organization_id"
    ]
    viewer_headers = {
        **auth_headers(viewer),
        "X-Organization-Id": owner_org,
    }

    assert client.get("/api/v1/documents", headers=viewer_headers).status_code == 200
    assert client.get(
        f"/api/v1/documents/{document['id']}", headers=viewer_headers
    ).status_code == 200

    denied = client.post(
        "/api/v1/documents/upload",
        headers=viewer_headers,
        files={"file": ("x.pdf", invoice_pdf(), "application/pdf")},
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"


async def test_audit_trail_records_the_upload(client):
    token = register(client)
    document = upload_invoice(client, token, invoice_pdf())

    response = client.get(
        f"/api/v1/documents/{document['id']}/audit", headers=auth_headers(token)
    )
    assert response.status_code == 200
    actions = [entry["action"] for entry in response.json()]
    assert "document.uploaded" in actions
