"""Authentication endpoints and token handling."""

from tests.conftest import auth_headers, login, register


async def test_register_creates_user_and_organization(client):
    token = register(client)

    assert token["token_type"] == "bearer"
    assert token["access_token"]

    me = client.get("/api/v1/auth/me", headers=auth_headers(token))
    assert me.status_code == 200
    body = me.json()
    assert body["email"] == "owner@example.com"
    assert body["role"] == "owner"
    assert "document:write" in body["permissions"]


async def test_duplicate_registration_is_rejected(client):
    register(client)
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@example.com",
            "password": "anotherpass1",
            "full_name": "Someone",
            "organization_name": "Other Co",
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def test_login_with_wrong_password_is_rejected(client):
    register(client)
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@example.com", "password": "not-the-password"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Invalid email or password."


async def test_login_with_unknown_email_gives_the_same_message(client):
    register(client)
    unknown = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "whatever123"},
    )
    wrong = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@example.com", "password": "whatever123"},
    )
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json()["error"]["message"] == wrong.json()["error"]["message"]


async def test_protected_route_requires_a_token(client):
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401


async def test_malformed_token_is_rejected(client):
    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": "Bearer not-a-token"}
    )
    assert response.status_code == 401


async def test_refresh_issues_a_new_access_token(client):
    token = register(client)
    response = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": token["refresh_token"]}
    )
    assert response.status_code == 200
    assert response.json()["access_token"] != token["access_token"]


async def test_access_token_cannot_be_refreshed(client):
    token = register(client)
    response = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": token["access_token"]}
    )
    assert response.status_code == 401


async def test_login_returns_a_token_that_works(client):
    register(client)
    token = login(client, "owner@example.com")
    assert client.get("/api/v1/auth/me", headers=auth_headers(token)).status_code == 200
