"""Password hashing and JWT behaviour."""

from datetime import timedelta

import pytest

from core.exceptions import UnauthorizedError
from core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    needs_rehash,
    verify_password,
)


def test_password_hash_is_salted_and_verifiable():
    first = hash_password("supersecret1")
    second = hash_password("supersecret1")

    assert first != second, "identical passwords must not share a hash"
    assert verify_password("supersecret1", first)
    assert not verify_password("wrong-password", first)


def test_needs_rehash_is_false_for_current_parameters():
    assert needs_rehash(hash_password("supersecret1")) is False


def test_access_token_roundtrip():
    token = create_access_token("user-123", organization_id="org-456")
    payload = decode_token(token)

    assert payload["sub"] == "user-123"
    assert payload["org"] == "org-456"
    assert payload["type"] == "access"


def test_refresh_token_cannot_be_used_as_access_token():
    token = create_refresh_token("user-123")
    with pytest.raises(UnauthorizedError):
        decode_token(token, expected_type="access")


def test_expired_token_is_rejected():
    from core.security import create_token

    token = create_token(
        "user-123", token_type="access", expires_delta=timedelta(seconds=-5)
    )
    with pytest.raises(UnauthorizedError):
        decode_token(token)


def test_tampered_token_is_rejected():
    token = create_access_token("user-123")
    with pytest.raises(UnauthorizedError):
        decode_token(token + "tampered")
