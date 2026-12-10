"""Проверки access JWT и непрозрачных refresh-токенов."""

import hashlib
import re
import time
from datetime import UTC, datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException

from app.core.security import (
    generate_refresh_token,
    hash_refresh_token,
    verify_access_token,
    verify_refresh_token,
)

SECRET = "test-secret-with-at-least-32-bytes" * 2
OTHER_SECRET = "another-secret-with-at-least-32-bytes" * 2
NOW = datetime(2026, 12, 10, tzinfo=UTC)
REFRESH = "a" * 43


def claims():
    now = int(time.time())
    return {"sub": "123", "sid": "42", "type": "access", "iat": now, "exp": now + 60}


def encode(payload, *, key=SECRET, algorithm="HS256"):
    return jwt.encode(payload, key, algorithm=algorithm)


def assert_unauthorized(call, *args, **kwargs):
    with pytest.raises(HTTPException) as error:
        call(*args, **kwargs)
    assert error.value.status_code == 401


def refresh_record(**overrides):
    record = {
        "token_hash": hash_refresh_token(REFRESH),
        "expires_at": NOW + timedelta(days=7),
        "revoked_at": None,
    }
    record.update(overrides)
    return record


def test_valid_access_token():
    payload = claims()
    assert verify_access_token(encode(payload), SECRET) == payload


@pytest.mark.parametrize("token", [None, "", "broken.jwt.token"])
def test_missing_or_malformed_access_token(token):
    assert_unauthorized(verify_access_token, token, SECRET)


def test_opaque_refresh_is_not_access_token():
    assert_unauthorized(verify_access_token, generate_refresh_token(), SECRET)


def test_jwt_with_wrong_type_is_rejected():
    payload = claims()
    payload["type"] = "refresh"
    assert_unauthorized(verify_access_token, encode(payload), SECRET)


def test_wrong_access_signature():
    assert_unauthorized(verify_access_token, encode(claims(), key=OTHER_SECRET), SECRET)


@pytest.mark.parametrize("algorithm", ["HS384", "HS512", "none"])
def test_only_hs256_is_accepted(algorithm):
    token = encode(claims(), key=None if algorithm == "none" else SECRET, algorithm=algorithm)
    assert_unauthorized(verify_access_token, token, SECRET)


def test_expired_access_token():
    payload = claims()
    payload.update(iat=payload["iat"] - 120, exp=payload["iat"] - 60)
    assert_unauthorized(verify_access_token, encode(payload), SECRET)


@pytest.mark.parametrize("claim", ["sub", "sid", "type", "iat", "exp"])
def test_required_access_claims(claim):
    payload = claims()
    del payload[claim]
    assert_unauthorized(verify_access_token, encode(payload), SECRET)


@pytest.mark.parametrize("claim", ["sub", "sid"])
@pytest.mark.parametrize("value", [None, "", " ", 42, [], {}])
def test_invalid_identity(claim, value):
    payload = claims()
    payload[claim] = value
    assert_unauthorized(verify_access_token, encode(payload), SECRET)


@pytest.mark.parametrize("claim", ["iat", "exp"])
@pytest.mark.parametrize("value", [None, True, "9999999999", 9999999999.5, float("inf"), []])
def test_invalid_timestamps(claim, value):
    payload = claims()
    payload[claim] = value
    assert_unauthorized(verify_access_token, encode(payload), SECRET)


def test_future_issued_token():
    payload = claims()
    payload.update(iat=payload["iat"] + 60, exp=payload["exp"] + 60)
    assert_unauthorized(verify_access_token, encode(payload), SECRET)


def test_future_not_before():
    payload = claims()
    payload["nbf"] = payload["iat"] + 60
    assert_unauthorized(verify_access_token, encode(payload), SECRET)


def test_invalid_lifetime():
    payload = claims()
    payload["iat"] -= 60
    payload["exp"] = payload["iat"]
    assert_unauthorized(verify_access_token, encode(payload), SECRET)


@pytest.mark.parametrize("secret", ["", " "])
def test_missing_secret_is_configuration_error(secret):
    with pytest.raises(ValueError, match="секрет"):
        verify_access_token(encode(claims()), secret)


def test_refresh_tokens_are_random_opaque_values():
    first = generate_refresh_token()
    second = generate_refresh_token()
    assert first != second
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", first)
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", second)


def test_refresh_hash_matches_sha256():
    assert hash_refresh_token(REFRESH) == hashlib.sha256(REFRESH.encode("ascii")).hexdigest()
    assert hash_refresh_token(REFRESH) != REFRESH


def test_active_refresh_token():
    token = generate_refresh_token()
    record = refresh_record(token_hash=hash_refresh_token(token))
    assert verify_refresh_token(token, **record, now=NOW) is None


@pytest.mark.parametrize("token", [None, "", "a" * 42, "a" * 44, "я" * 43, " " * 43])
def test_missing_or_malformed_refresh_token(token):
    assert_unauthorized(verify_refresh_token, token, **refresh_record(), now=NOW)
    assert_unauthorized(hash_refresh_token, token)


def test_access_jwt_is_not_refresh_token():
    token = encode(claims())
    assert_unauthorized(verify_refresh_token, token, **refresh_record(), now=NOW)


def test_wrong_refresh_token():
    assert_unauthorized(verify_refresh_token, "b" * 43, **refresh_record(), now=NOW)


def test_tampered_refresh_token():
    token = generate_refresh_token()
    record = refresh_record(token_hash=hash_refresh_token(token))
    tampered = ("a" if token[0] != "a" else "b") + token[1:]
    assert_unauthorized(verify_refresh_token, tampered, **record, now=NOW)


@pytest.mark.parametrize("token_hash", [None, "", "bad-hash", "я" * 64, "0" * 64])
def test_unknown_token_or_invalid_stored_hash(token_hash):
    record = refresh_record(token_hash=token_hash)
    assert_unauthorized(verify_refresh_token, REFRESH, **record, now=NOW)


@pytest.mark.parametrize("expires_at", [None, NOW, NOW - timedelta(seconds=1)])
def test_missing_or_expired_refresh_expiry(expires_at):
    record = refresh_record(expires_at=expires_at)
    assert_unauthorized(verify_refresh_token, REFRESH, **record, now=NOW)


def test_revoked_refresh_token():
    record = refresh_record(revoked_at=NOW - timedelta(seconds=1))
    assert_unauthorized(verify_refresh_token, REFRESH, **record, now=NOW)


def test_refresh_dates_with_different_timezones():
    expires_at = (NOW + timedelta(seconds=1)).astimezone(timezone(timedelta(hours=3)))
    assert verify_refresh_token(REFRESH, **refresh_record(expires_at=expires_at), now=NOW) is None


@pytest.mark.parametrize("naive_field", ["expires_at", "now"])
def test_refresh_dates_require_timezone(naive_field):
    record = refresh_record()
    now = NOW
    if naive_field == "expires_at":
        record["expires_at"] = record["expires_at"].replace(tzinfo=None)
    else:
        now = now.replace(tzinfo=None)
    with pytest.raises(ValueError, match="часовой пояс"):
        verify_refresh_token(REFRESH, **record, now=now)


def test_refresh_check_uses_current_server_time():
    record = refresh_record(expires_at=datetime(2000, 1, 1, tzinfo=UTC))
    assert_unauthorized(verify_refresh_token, REFRESH, **record)
