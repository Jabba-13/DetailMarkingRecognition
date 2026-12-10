from typing import Annotated

import pytest
from fastapi import Depends, HTTPException
from fastapi.testclient import TestClient

from app.api.dependencies import current_user
from app.core.security import create_access_token
from app.main import create_app
from app.repositories.auth import RepositoryUnavailable
from app.schemas.auth import CurrentUser


@pytest.fixture
def client(settings, repository, auth):
    app = create_app(repository=repository)

    @app.get("/protected")
    def protected(user: Annotated[CurrentUser, Depends(current_user)]):
        return user

    @app.get("/broken")
    def broken():
        raise RuntimeError("sensitive-database-detail")

    @app.get("/http-error")
    def http_error():
        raise HTTPException(409, "Конфликт")

    with TestClient(app, client=("127.0.0.1", 40000), raise_server_exceptions=False) as test_client:
        app.state.auth = auth
        yield test_client


def login(client):
    return client.post(
        "/api/auth/login", json={"username": "operator", "password": "correct-password"}
    )


def test_json_auth_flow_and_bearer_dependency(client):
    result = login(client)
    assert result.status_code == 200
    assert result.headers["Cache-Control"] == "no-store"
    assert "set-cookie" not in result.headers
    pair = result.json()
    response = client.get("/protected", headers={"Authorization": f"Bearer {pair['access_token']}"})
    assert response.json() == {"user_id": 1, "ad_login": "operator"}
    # Refresh/logout не требуют access, включая истёкший или отсутствующий.
    new = client.post("/api/auth/refresh", json={"refresh_token": pair["refresh_token"]})
    assert new.status_code == 200
    assert new.json()["refresh_token"] != pair["refresh_token"]
    assert (
        client.post("/api/auth/logout", json={"refresh_token": pair["refresh_token"]}).status_code
        == 200
    )
    denied = client.post("/api/auth/refresh", json={"refresh_token": new.json()["refresh_token"]})
    assert denied.status_code == 401
    assert denied.json()["error"]["code"] == "INVALID_REFRESH_TOKEN"


def test_missing_bearer_token_has_unified_error(client):
    response = client.get("/protected")
    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "code": "INVALID_ACCESS_TOKEN",
            "message": "Недействительный access-токен",
            "details": [],
        }
    }
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "path", ["/api/auth/login", "/api/auth/refresh", "/api/auth/logout", "/protected"]
)
def test_disallowed_network_and_forged_forwarded_header(client, settings, path):
    settings.ALLOWED_NETWORKS = "192.0.2.0/24"
    response = (
        client.get(path, headers={"X-Forwarded-For": "192.0.2.1"})
        if path == "/protected"
        else client.post(
            path,
            json={"username": "operator", "password": "correct-password"},
            headers={"X-Forwarded-For": "192.0.2.1"},
        )
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "NETWORK_NOT_ALLOWED"


def test_validation_error_does_not_echo_password_or_token(client):
    response = client.post(
        "/api/auth/login",
        json={
            "username": "operator",
            "password": {"secret": "do-not-leak"},
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "do-not-leak" not in response.text


def test_malformed_json(client):
    response = client.post(
        "/api/auth/login", content="{", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_REQUEST"


@pytest.mark.parametrize(
    "path,status,code",
    [
        ("/missing", 404, "NOT_FOUND"),
        ("/broken", 500, "INTERNAL_ERROR"),
        ("/http-error", 409, "HTTP_ERROR"),
    ],
)
def test_other_errors_have_same_envelope(client, path, status, code):
    response = client.get(path)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert "sensitive-database-detail" not in response.text


def test_auth_without_db_is_explicitly_unavailable(settings):
    with TestClient(create_app(), client=("127.0.0.1", 40000)) as client:
        response = login(client)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DB_UNAVAILABLE"


@pytest.mark.parametrize("body", [{}, {"refresh_token": None}, {"refresh_token": ""}])
def test_missing_refresh_returns_401_and_logout_remains_idempotent(client, body):
    response = client.post("/api/auth/refresh", json=body)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_REFRESH_TOKEN"
    assert client.post("/api/auth/logout", json=body).status_code == 200


def test_repository_outage_has_unified_503_response(client, repository, monkeypatch):
    def unavailable():
        raise RepositoryUnavailable("private-database-detail")

    monkeypatch.setattr(repository, "transaction", unavailable)
    response = login(client)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DB_UNAVAILABLE"
    assert "private-database-detail" not in response.text


def test_expired_access_has_distinct_error_code(client, settings, clock):
    from datetime import timedelta

    token = create_access_token(
        user_id=1,
        ad_login="operator",
        session_id=1,
        secret_key=settings.SECRET_KEY.get_secret_value(),
        expires_in=60,
        issued_at=clock() - timedelta(minutes=2),
    )
    response = client.get("/protected", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "ACCESS_TOKEN_EXPIRED"


def test_health_is_available_without_access_token(client):
    assert client.get("/health").status_code == 200
