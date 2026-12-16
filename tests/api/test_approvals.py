"""Human review: approve, reject, request correction and RBAC on decisions."""

from tests.conftest import auth_headers, register, upload_invoice
from tests.pdf_builder import invoice_pdf


async def _processed_document(client, session_factory):
    from workers import Worker

    token = register(client)
    document = upload_invoice(client, token, invoice_pdf())
    await Worker(session_factory=session_factory).drain()
    return token, document


async def test_owner_can_approve_a_document(client, session_factory):
    token, document = await _processed_document(client, session_factory)
    headers = auth_headers(token)

    response = client.post(
        f"/api/v1/documents/{document['id']}/approval",
        headers=headers,
        json={"status": "approved", "comment": "Checked against the PO."},
    )
    assert response.status_code == 200, response.text
    assert response.json()["processing_status"] == "approved"

    history = client.get(
        f"/api/v1/documents/{document['id']}/approvals", headers=headers
    ).json()
    assert len(history) == 1
    assert history[0]["status"] == "approved"
    assert history[0]["comment"] == "Checked against the PO."


async def test_rejection_is_recorded(client, session_factory):
    token, document = await _processed_document(client, session_factory)
    headers = auth_headers(token)

    response = client.post(
        f"/api/v1/documents/{document['id']}/approval",
        headers=headers,
        json={"status": "rejected", "comment": "Wrong supplier."},
    )
    assert response.status_code == 200
    assert response.json()["processing_status"] == "rejected"

    audit = client.get(
        f"/api/v1/documents/{document['id']}/audit", headers=headers
    ).json()
    actions = [entry["action"] for entry in audit]
    assert "document.rejected" in actions
    rejected = next(e for e in audit if e["action"] == "document.rejected")
    assert rejected["metadata"]["previous_status"] == "extracted"


async def test_pending_queue_shows_reviewable_documents(client, session_factory):
    token, document = await _processed_document(client, session_factory)
    headers = auth_headers(token)

    pending = client.get("/api/v1/approvals/pending", headers=headers).json()
    # A clean invoice is extracted, so it is not in the review queue yet.
    assert all(item["id"] != document["id"] for item in pending)

    client.post(
        f"/api/v1/documents/{document['id']}/approval",
        headers=headers,
        json={"status": "needs_correction", "comment": "Re-check totals"},
    )
    pending = client.get("/api/v1/approvals/pending", headers=headers).json()
    assert any(item["id"] == document["id"] for item in pending)


async def test_viewer_cannot_decide(client, session_factory):
    owner, document = await _processed_document(client, session_factory)
    viewer = register(client, email="viewer@example.com")

    client.post(
        "/api/v1/organizations/members",
        headers=auth_headers(owner),
        json={"email": "viewer@example.com", "role": "viewer"},
    )
    owner_org = client.get("/api/v1/auth/me", headers=auth_headers(owner)).json()[
        "organization_id"
    ]

    response = client.post(
        f"/api/v1/documents/{document['id']}/approval",
        headers={**auth_headers(viewer), "X-Organization-Id": owner_org},
        json={"status": "approved"},
    )
    assert response.status_code == 403


async def test_cannot_review_a_document_that_is_not_ready(client):
    token = register(client)
    document = upload_invoice(client, token, invoice_pdf())

    response = client.post(
        f"/api/v1/documents/{document['id']}/approval",
        headers=auth_headers(token),
        json={"status": "approved"},
    )
    assert response.status_code == 409


async def test_dashboard_counts_documents(client, session_factory):
    token, _document = await _processed_document(client, session_factory)
    headers = auth_headers(token)

    dashboard = client.get("/api/v1/dashboard", headers=headers).json()
    assert dashboard["total_documents"] == 1
    assert dashboard["approved_documents"] == 0
    assert dashboard["failed_documents"] == 0
