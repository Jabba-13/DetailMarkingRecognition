from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from threading import Barrier, Lock

import pytest

from app.core.exceptions import ApiError
from app.core.security import hash_refresh_token, verify_access_token
from app.repositories.auth import RepositoryUnavailable
from app.services import auth as auth_module


def test_login_issues_json_tokens_and_stores_only_hash(auth, repository):
    result = auth.login(" Operator ", "correct-password")
    assert result.ad_login == "operator"
    assert result.expires_in == 120 * 60
    assert result.refresh_expires_in == 7 * 86400
    assert len(repository.users) == len(repository.tokens) == 1
    assert result.refresh_token not in repository.tokens
    assert hash_refresh_token(result.refresh_token) in repository.tokens
    data = verify_access_token(result.access_token, auth.settings.SECRET_KEY.get_secret_value())
    assert data["sub"] == str(result.user_id)
    assert data["ad_login"] == "operator"


def test_refresh_rotates_in_same_session_and_rejects_reuse(auth, repository):
    old = auth.login("operator", "correct-password")
    new = auth.refresh(old.refresh_token)
    assert new.refresh_token != old.refresh_token
    old_record = repository.tokens[hash_refresh_token(old.refresh_token)]
    new_record = repository.tokens[hash_refresh_token(new.refresh_token)]
    assert old_record.revoked_at is not None
    assert new_record.session_id == old_record.session_id
    assert new_record.revoked_at is None
    with pytest.raises(ApiError, match="refresh") as error:
        auth.refresh(old.refresh_token)
    assert error.value.code == "INVALID_REFRESH_TOKEN"


def test_logout_with_old_token_revokes_rotated_token_only_in_its_session(auth, repository):
    first = auth.login("operator", "correct-password")
    other_session = auth.login("operator", "correct-password")
    rotated = auth.refresh(first.refresh_token)
    auth.logout(first.refresh_token)
    auth.logout(first.refresh_token)
    with pytest.raises(ApiError):
        auth.refresh(rotated.refresh_token)
    assert auth.refresh(other_session.refresh_token)
    # Контракт: access остаётся действителен до своего exp.
    data = verify_access_token(first.access_token, auth.settings.SECRET_KEY.get_secret_value())
    assert data["ad_login"] == "operator"


def test_unknown_logout_is_idempotent(auth):
    auth.logout("not-a-token")
    auth.logout("a" * 43)


def test_expired_refresh(auth, repository, clock):
    result = auth.login("operator", "correct-password")
    clock.now += timedelta(days=8)
    with pytest.raises(ApiError) as error:
        auth.refresh(result.refresh_token)
    assert error.value.code == "INVALID_REFRESH_TOKEN"


def test_missing_user_denies_refresh(auth, repository):
    result = auth.login("operator", "correct-password")
    repository.users.clear()
    with pytest.raises(ApiError):
        auth.refresh(result.refresh_token)


def test_rotation_rolls_back_if_insert_fails(auth, repository, monkeypatch):
    result = auth.login("operator", "correct-password")
    original = repository.tokens[hash_refresh_token(result.refresh_token)]

    def fail(*args):
        raise RepositoryUnavailable()

    monkeypatch.setattr(repository, "add_refresh_token", fail)
    with pytest.raises(RepositoryUnavailable):
        auth.refresh(result.refresh_token)
    assert repository.tokens[original.token_hash].revoked_at is None


def test_refresh_rereads_after_session_lock(auth, repository, monkeypatch, clock):
    result = auth.login("operator", "correct-password")

    def revoke_while_waiting(session_id):
        key = hash_refresh_token(result.refresh_token)
        repository.tokens[key] = replace(repository.tokens[key], revoked_at=clock())

    monkeypatch.setattr(repository, "lock_session", revoke_while_waiting)
    with pytest.raises(ApiError):
        auth.refresh(result.refresh_token)


def test_two_concurrent_refresh_requests_issue_only_one_pair(auth):
    result = auth.login("operator", "correct-password")

    def refresh():
        try:
            return auth.refresh(result.refresh_token)
        except ApiError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: refresh(), range(2)))
    assert sum(result is not None for result in results) == 1


def test_three_failed_logins_block_for_ten_minutes(auth, clock):
    for _ in range(3):
        with pytest.raises(ApiError) as error:
            auth.login("OPERATOR", "wrong-password")
        assert error.value.code == "INVALID_CREDENTIALS"
    with pytest.raises(ApiError) as error:
        auth.login("operator", "correct-password")
    assert error.value.code == "LOGIN_RATE_LIMITED"
    assert error.value.headers["Retry-After"] == "600"
    clock.now += timedelta(seconds=600)
    assert auth.login("operator", "correct-password")


def test_success_resets_failures(auth):
    for _ in range(2):
        with pytest.raises(ApiError):
            auth.login("operator", "wrong")
    auth.login("operator", "correct-password")
    with pytest.raises(ApiError) as error:
        auth.login("operator", "wrong")
    assert error.value.code == "INVALID_CREDENTIALS"


def test_ad_failure_does_not_count_as_bad_password(auth, monkeypatch):
    original = auth_module.authenticate_ldap

    def unavailable(*args):
        raise ApiError(503, "AD_UNAVAILABLE", "Служба входа AD недоступна")

    monkeypatch.setattr(auth_module, "authenticate_ldap", unavailable)
    for _ in range(4):
        with pytest.raises(ApiError) as error:
            auth.login("operator", "correct-password")
        assert error.value.code == "AD_UNAVAILABLE"
    monkeypatch.setattr(auth_module, "authenticate_ldap", original)
    assert auth.login("operator", "correct-password")


def test_ten_users_can_authenticate_concurrently(auth, monkeypatch):
    all_started = Barrier(10)

    def directory(settings, username, password):
        all_started.wait(timeout=5)
        return username

    monkeypatch.setattr(auth_module, "authenticate_ldap", directory)
    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(
            pool.map(lambda number: auth.login(f"operator{number}", "password"), range(10))
        )
    assert len({result.user_id for result in results}) == 10


def test_parallel_bad_passwords_cannot_bypass_login_limit(auth, monkeypatch):
    calls = 0
    lock = Lock()

    def directory(*args):
        nonlocal calls
        with lock:
            calls += 1

    def login(_):
        try:
            auth.login("operator", "wrong-password")
        except ApiError as error:
            return error.code

    monkeypatch.setattr(auth_module, "authenticate_ldap", directory)
    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(login, range(10)))
    assert calls == 3
    assert codes.count("INVALID_CREDENTIALS") == 3
    assert codes.count("LOGIN_RATE_LIMITED") == 7


def test_failed_password_count_resets_on_success_or_after_block(auth, clock):
    for _ in range(2):
        with pytest.raises(ApiError):
            auth.login("operator", "wrong-password")
    clock.now += timedelta(minutes=11)
    with pytest.raises(ApiError):
        auth.login("operator", "wrong-password")
    with pytest.raises(ApiError) as error:
        auth.login("operator", "correct-password")
    assert error.value.code == "LOGIN_RATE_LIMITED"
