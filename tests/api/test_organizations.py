"""Membership management: role changes and the last-owner guarantee.

Demoting the last owner would strip ``member:manage`` from everyone and
permanently lock the members page, so the API must refuse it — even when the
owner is demoting themselves.
"""

from fastapi.testclient import TestClient

from tests.conftest import auth_headers, register


def _me(client: TestClient, token: dict) -> dict:
    return client.get("/api/v1/auth/me", headers=auth_headers(token)).json()


def test_last_owner_cannot_be_demoted(client: TestClient) -> None:
    token = register(client)
    me = _me(client, token)

    response = client.patch(
        f"/api/v1/organizations/members/{me['id']}",
        headers=auth_headers(token),
        json={"role": "reviewer"},
    )
    assert response.status_code == 403, response.text
    assert "last owner" in response.json()["error"]["message"]

    # The membership must be untouched: member:manage still works.
    members = client.get(
        "/api/v1/organizations/members", headers=auth_headers(token)
    )
    assert members.status_code == 200
    assert members.json()[0]["role"] == "owner"


def test_owner_can_be_demoted_once_another_owner_exists(client: TestClient) -> None:
    token = register(client)
    second = register(client, email="second@example.com")
    me = _me(client, token)

    added = client.post(
        "/api/v1/organizations/members",
        headers=auth_headers(token),
        json={"email": "second@example.com", "role": "owner"},
    )
    assert added.status_code == 201, added.text

    response = client.patch(
        f"/api/v1/organizations/members/{me['id']}",
        headers=auth_headers(token),
        json={"role": "reviewer"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "reviewer"

    # Two owners existed, one was demoted: the other one still manages members.
    other_headers = {
        **auth_headers(second),
        "X-Organization-Id": me["organization_id"],
    }
    members = client.get("/api/v1/organizations/members", headers=other_headers)
    assert members.status_code == 200
    assert len(members.json()) == 2


def test_admin_cannot_change_an_owner_role(client: TestClient) -> None:
    token = register(client)
    admin = register(client, email="admin@example.com")
    me = _me(client, token)

    added = client.post(
        "/api/v1/organizations/members",
        headers=auth_headers(token),
        json={"email": "admin@example.com", "role": "admin"},
    )
    assert added.status_code == 201, added.text

    admin_headers = {**auth_headers(admin), "X-Organization-Id": me["organization_id"]}
    response = client.patch(
        f"/api/v1/organizations/members/{me['id']}",
        headers=admin_headers,
        json={"role": "viewer"},
    )
    assert response.status_code == 403, response.text
    assert "owner" in response.json()["error"]["message"]


def test_reviewer_cannot_manage_members(client: TestClient) -> None:
    token = register(client)
    reviewer = register(client, email="reviewer@example.com")
    me = _me(client, token)

    client.post(
        "/api/v1/organizations/members",
        headers=auth_headers(token),
        json={"email": "reviewer@example.com", "role": "reviewer"},
    )

    reviewer_headers = {
        **auth_headers(reviewer),
        "X-Organization-Id": me["organization_id"],
    }
    response = client.get("/api/v1/organizations/members", headers=reviewer_headers)
    assert response.status_code == 403, response.text
