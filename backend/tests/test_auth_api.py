from typing import Annotated

import pytest
from fastapi import Depends, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app import main
from app.api.dependencies import current_user
from app.core.security import create_access_token
from app.main import create_app
from app.repositories.auth import RepositoryUnavailable
from app.schemas.auth import CurrentUser


@pytest.fixture
def client(settings, repository, auth):
    app = create_app(session_factory=repository)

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
        "/api/auth/login",
        json={"username": "operator", "password": "correct-password", "device_id": "a" * 64},
    )


@pytest.mark.parametrize("device_id", [None, "", "a" * 63, "a" * 65, "X" * 64, {}, 123])
def test_login_requires_valid_device_id(client, device_id):
    body = {"username": "operator", "password": "correct-password"}
    if device_id is not None:
        body["device_id"] = device_id
    response = client.post("/api/auth/login", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_login_blocks_device_across_logins_but_allows_other_device_on_same_ip(client):
    for username in ("unknown-one", "unknown-two", "operator"):
        response = client.post(
            "/api/auth/login",
            json={"username": username, "password": "wrong", "device_id": "a" * 64},
        )
        assert response.status_code == 401
    response = client.post(
        "/api/auth/login",
        json={"username": "other-user", "password": "correct-password", "device_id": "a" * 64},
    )
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "600"
    assert response.json()["error"]["code"] == "LOGIN_RATE_LIMITED"
    response = client.post(
        "/api/auth/login",
        json={"username": "operator", "password": "correct-password", "device_id": "b" * 64},
    )
    assert response.status_code == 200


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


@pytest.mark.parametrize("path", ["/protected", "/api/recognitions/history"])
def test_missing_bearer_token_has_unified_error(client, path):
    response = client.get(path)
    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "code": "INVALID_ACCESS_TOKEN",
            "message": "Недействительный access-токен",
            "details": [],
        }
    }
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_validation_error_does_not_echo_password_or_token(client):
    response = client.post(
        "/api/auth/login",
        json={"username": "operator", "password": {"secret": "do-not-leak"}, "device_id": "a" * 64},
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


def test_database_connection_failure_stops_startup(settings, monkeypatch):
    def unavailable():
        raise OperationalError("SELECT 1", {}, Exception("test database unavailable"))

    monkeypatch.setattr(main.engine, "connect", unavailable)
    with pytest.raises(OperationalError), TestClient(create_app()):
        pass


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


def test_postgres_auth_endpoints_use_default_database(
    settings, db_session_factory, db_auth, monkeypatch
):
    from uuid import uuid4

    from app.core.security import hash_refresh_token
    from app.repositories.auth import AuthRepository

    monkeypatch.setattr(main, "engine", db_session_factory.kw["bind"])
    monkeypatch.setattr(main, "SessionFactory", db_session_factory)
    username = f"api-{uuid4().hex}"
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/auth/login",
            json={"username": username, "password": "correct-password", "device_id": "a" * 64},
        )
        assert response.status_code == 200
        first = response.json()
        response = client.post("/api/auth/refresh", json={"refresh_token": first["refresh_token"]})
        assert response.status_code == 200
        second = response.json()
        with db_session_factory.begin() as session:
            repository = AuthRepository(session)
            old = repository.get_refresh_token(hash_refresh_token(first["refresh_token"]))
            new = repository.get_refresh_token(hash_refresh_token(second["refresh_token"]))
            assert old.revoked_at is not None
            assert new.revoked_at is None
            assert new.session_id == old.session_id
            assert repository.get_user(new.user_id).ad_login == username
        assert (
            client.post(
                "/api/auth/logout", json={"refresh_token": first["refresh_token"]}
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/auth/logout", json={"refresh_token": first["refresh_token"]}
            ).status_code
            == 200
        )
        response = client.post("/api/auth/refresh", json={"refresh_token": second["refresh_token"]})
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "INVALID_REFRESH_TOKEN"


# Распознавание: тесты API находятся в существующем файле по структуре проекта.
def test_recognition_requires_bearer(client, recognition_pipeline):
    response = client.post(
        "/api/recognitions", files={"photo": ("photo.jpg", b"photo", "image/jpeg")}
    )
    assert response.status_code == 401
    assert recognition_pipeline.calls == 0


def test_recognition_contract_and_owner_context(client, recognition_pipeline):
    pair = login(client).json()
    headers = {"Authorization": f"Bearer {pair['access_token']}"}
    response = client.post(
        "/api/recognitions",
        headers=headers,
        files={"photo": ("photo.jpg", b"original-photo", "image/jpeg")},
    )
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    result = response.json()
    assert result["image"] == {"width": 100, "height": 60}
    assert [field["field_class_id"] for field in result["detected_fields"]] == [11, 29, 47]
    assert [field["suggested_text"] for field in result["detected_fields"]] == [
        "КМ.001/02",
        "0007",
        None,
    ]
    assert result["detected_fields"][0]["polygon"] == [[10, 5], [90, 5], [90, 25], [10, 25]]
    from uuid import UUID

    from app.core.exceptions import ApiError

    service = client.app.state.recognition
    context = service.get_context(UUID(result["recognition_id"]), pair["user_id"])
    assert context.photo == b"original-photo"
    assert context.result.model_dump(mode="json") == result
    with pytest.raises(ApiError) as denied:
        service.get_context(context.result.recognition_id, pair["user_id"] + 1)
    assert denied.value.status_code == 404
    assert recognition_pipeline.loads == 1
    assert recognition_pipeline.calls == 1
    assert (
        client.post(
            f"/api/recognitions/{result['recognition_id']}/confirm", headers=headers
        ).status_code
        == 422
    )


def test_field_classes_are_read_from_repository(client):
    assert client.get("/api/field-classes").status_code == 401
    pair = login(client).json()
    response = client.get(
        "/api/field-classes", headers={"Authorization": f"Bearer {pair['access_token']}"}
    )
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {"id": 11, "name": "Артикул"},
            {"id": 29, "name": "Порядковый номер"},
            {"id": 47, "name": "Неизвестно"},
        ],
        "unknown_class_id": 47,
    }


@pytest.mark.parametrize("status,code", [(415, "UNSUPPORTED_IMAGE"), (422, "NO_FIELDS_DETECTED")])
def test_recognition_pipeline_errors_use_common_envelope(
    client, recognition_pipeline, monkeypatch, status, code
):
    from app.core.exceptions import ApiError

    def fail(photo):
        raise ApiError(status, code, "Проверяемая ошибка")

    monkeypatch.setattr(recognition_pipeline, "recognize_photo", fail)
    pair = login(client).json()
    response = client.post(
        "/api/recognitions",
        headers={"Authorization": f"Bearer {pair['access_token']}"},
        files={"photo": ("photo.jpg", b"photo", "image/jpeg")},
    )
    assert response.status_code == status
    assert response.json() == {
        "error": {"code": code, "message": "Проверяемая ошибка", "details": []}
    }
    assert client.app.state.recognition.contexts == {}


def test_recognition_rejects_missing_photo(client):
    pair = login(client).json()
    response = client.post(
        "/api/recognitions", headers={"Authorization": f"Bearer {pair['access_token']}"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("chunked", [False, True])
def test_recognition_limits_body_before_parsing(
    settings, repository, auth, recognition_pipeline, chunked
):
    settings.MAX_IMAGE_BYTES = 1024
    body = b"x" * (1024 + 64 * 1024 + 1)
    with TestClient(create_app(session_factory=repository)) as limited_client:
        limited_client.app.state.auth = auth
        pair = login(limited_client).json()
        headers = {
            "Authorization": f"Bearer {pair['access_token']}",
            "Content-Type": "multipart/form-data; boundary=example",
        }
        content = iter([body[:100], body[100:]]) if chunked else body
        response = limited_client.post("/api/recognitions", headers=headers, content=content)
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "IMAGE_TOO_LARGE"
        assert recognition_pipeline.calls == 0


def test_recognition_rejects_file_size_even_with_valid_multipart(
    settings, repository, auth, recognition_pipeline
):
    settings.MAX_IMAGE_BYTES = 32
    with TestClient(create_app(session_factory=repository)) as limited_client:
        limited_client.app.state.auth = auth
        pair = login(limited_client).json()
        response = limited_client.post(
            "/api/recognitions",
            headers={"Authorization": f"Bearer {pair['access_token']}"},
            files={"photo": ("photo.jpg", b"x" * 33, "image/jpeg")},
        )
        assert response.status_code == 413
        assert recognition_pipeline.calls == 0


def test_model_load_failure_stops_startup(settings, repository, recognition_pipeline, monkeypatch):
    def fail():
        raise FileNotFoundError("missing-model")

    monkeypatch.setattr(recognition_pipeline, "load", fail)
    with pytest.raises(FileNotFoundError), TestClient(create_app(session_factory=repository)):
        pass


def test_postgres_recognition_reads_classes_without_creating_dataset(
    settings, db_session_factory, db_auth, monkeypatch
):
    from uuid import uuid4

    from sqlalchemy import func, select

    from app.db.models import DetectedField, MarkingPhoto, VerifiedField
    from app.repositories.field_class import FieldClassRepository
    from app.services import recognition as recognition_module

    monkeypatch.setattr(recognition_module, "FieldClassRepository", FieldClassRepository)

    def counts():
        with db_session_factory() as session:
            return [
                session.scalar(select(func.count()).select_from(model))
                for model in (MarkingPhoto, DetectedField, VerifiedField)
            ]

    before = counts()
    with TestClient(create_app(session_factory=db_session_factory)) as db_client:
        pair = db_client.post(
            "/api/auth/login",
            json={
                "username": f"recognition-{uuid4().hex}",
                "password": "correct-password",
                "device_id": "a" * 64,
            },
        ).json()
        headers = {"Authorization": f"Bearer {pair['access_token']}"}
        classes = db_client.get("/api/field-classes", headers=headers)
        assert classes.status_code == 200
        class_ids = {item["name"]: item["id"] for item in classes.json()["items"]}
        response = db_client.post(
            "/api/recognitions",
            headers=headers,
            files={"photo": ("photo.jpg", b"photo", "image/jpeg")},
        )
        assert response.status_code == 200
        assert [field["field_class_id"] for field in response.json()["detected_fields"]] == [
            class_ids["Артикул"],
            class_ids["Порядковый номер"],
            class_ids["Неизвестно"],
        ]
        assert counts() == before


def test_export_page_and_protected_download(client):
    page = client.get("/api/export_dataset")
    assert page.status_code == 200
    assert 'type="date"' in page.text
    assert "Все подтверждённые образцы" in page.text
    assert "Europe/Moscow" in page.text
    assert "test-secret-key" not in page.text
    assert page.headers["Cache-Control"] == "no-store"
    denied = client.post(
        "/api/export_dataset", json={"date_from": "2020-01-02", "date_to": "2020-01-02"}
    )
    assert denied.status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        {"date_from": "2020-01-03", "date_to": "2020-01-02"},
        {"date_from": "not-a-date", "date_to": "2020-01-02"},
        {"date_from": "2020-01-01", "date_to": "9999-12-31"},
    ],
)
def test_export_invalid_period_has_common_error(client, body):
    pair = login(client).json()
    response = client.post(
        "/api/export_dataset",
        headers={"Authorization": f"Bearer {pair['access_token']}"},
        json=body,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_postgres_confirm_is_idempotent_preserves_original_and_checks_owner(
    settings, db_session_factory, db_auth, storage, monkeypatch
):
    import hashlib
    from uuid import UUID, uuid4

    from app.db.models import MarkingPhoto
    from app.repositories.field_class import FieldClassRepository
    from app.services import recognition as recognition_module

    monkeypatch.setattr(recognition_module, "FieldClassRepository", FieldClassRepository)
    with TestClient(create_app(session_factory=db_session_factory)) as db_client:
        pair = db_client.post(
            "/api/auth/login",
            json={
                "username": f"confirm-{uuid4().hex}",
                "password": "correct-password",
                "device_id": "a" * 64,
            },
        ).json()
        headers = {"Authorization": f"Bearer {pair['access_token']}"}
        photo = b"\xff\xd8test-original-photo"
        recognized = db_client.post(
            "/api/recognitions",
            headers=headers,
            files={"photo": ("photo.jpg", photo, "image/jpeg")},
        ).json()
        body = {
            "confirmed": True,
            "verified_fields": [
                {
                    "field_class_id": field["field_class_id"],
                    "confirmed_text": text,
                    "polygon": field["polygon"],
                }
                for field, text in zip(
                    recognized["detected_fields"][:2], ["Исправленный-001", "0007"], strict=True
                )
            ],
        }
        path = f"/api/recognitions/{recognized['recognition_id']}/confirm"
        invalid = {
            **body,
            "verified_fields": [{**body["verified_fields"][0], "field_class_id": 999999999}],
        }
        assert db_client.post(path, headers=headers, json=invalid).status_code == 422
        assert storage.objects == {}
        outside = {
            **body,
            "verified_fields": [
                {**body["verified_fields"][0], "polygon": [[0, 0], [101, 0], [0, 10]]}
            ],
        }
        assert db_client.post(path, headers=headers, json=outside).status_code == 422
        assert storage.objects == {}
        saved = db_client.post(path, headers=headers, json=body)
        assert saved.status_code == 201
        assert saved.json()["photo_id"] == recognized["recognition_id"]
        assert db_client.app.state.recognition.contexts == {}
        reordered = {**body, "verified_fields": list(reversed(body["verified_fields"]))}
        replay = db_client.post(path, headers=headers, json=reordered)
        assert replay.status_code == 200
        assert replay.json() == saved.json()
        assert len(storage.put_calls) == 1
        changed = {
            **body,
            "verified_fields": [{**body["verified_fields"][0], "confirmed_text": "другой"}],
        }
        assert db_client.post(path, headers=headers, json=changed).status_code == 409
        with db_session_factory() as session:
            record = session.get(MarkingPhoto, UUID(recognized["recognition_id"]))
            assert record.image_hash == hashlib.sha256(photo).digest()
            assert storage.objects[record.s3_key] == photo
            assert [
                field.suggested_text
                for field in sorted(record.detected_fields, key=lambda field: field.id)
            ] == ["КМ.001/02", "0007", None]
            assert [
                field.confirmed_text
                for field in sorted(record.verified_fields, key=lambda field: field.id)
            ] == ["Исправленный-001", "0007"]
        other = db_client.post(
            "/api/auth/login",
            json={
                "username": f"other-{uuid4().hex}",
                "password": "correct-password",
                "device_id": "a" * 64,
            },
        ).json()
        denied = db_client.post(
            path, headers={"Authorization": f"Bearer {other['access_token']}"}, json=body
        )
        assert denied.status_code == 404
        assert len(storage.put_calls) == 1


def test_postgres_s3_success_db_failure_keeps_context_for_retry(
    settings, db_session_factory, db_auth, storage, monkeypatch
):
    from uuid import UUID, uuid4

    from app.db.models import MarkingPhoto
    from app.repositories.field_class import FieldClassRepository
    from app.repositories.recognition import RecognitionRepository
    from app.services import recognition as recognition_module

    monkeypatch.setattr(recognition_module, "FieldClassRepository", FieldClassRepository)
    with TestClient(create_app(session_factory=db_session_factory)) as db_client:
        pair = db_client.post(
            "/api/auth/login",
            json={
                "username": f"retry-{uuid4().hex}",
                "password": "correct-password",
                "device_id": "a" * 64,
            },
        ).json()
        headers = {"Authorization": f"Bearer {pair['access_token']}"}
        recognized = db_client.post(
            "/api/recognitions",
            headers=headers,
            files={"photo": ("photo.png", b"\x89PNG\r\n\x1a\nphoto", "image/png")},
        ).json()
        field = recognized["detected_fields"][0]
        body = {
            "confirmed": True,
            "verified_fields": [
                {
                    "field_class_id": field["field_class_id"],
                    "confirmed_text": "0007",
                    "polygon": field["polygon"],
                }
            ],
        }
        path = f"/api/recognitions/{recognized['recognition_id']}/confirm"
        identifier = UUID(recognized["recognition_id"])

        def fail(self, **kwargs):
            raise OperationalError("INSERT", {}, Exception("private-db-error"))

        with monkeypatch.context() as patch:
            patch.setattr(RecognitionRepository, "create", fail)
            response = db_client.post(path, headers=headers, json=body)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DB_UNAVAILABLE"
        assert "private-db-error" not in response.text
        with db_session_factory() as session:
            assert session.get(MarkingPhoto, identifier) is None
        assert len(storage.objects) == 1
        assert db_client.app.state.recognition.get_context(identifier, pair["user_id"])
        assert db_client.post(path, headers=headers, json=body).status_code == 201
        assert len(storage.objects) == 1
        assert db_client.app.state.recognition.contexts == {}


def test_postgres_export_includes_both_dates_all_users_and_both_labels(
    settings, db_session_factory, db_auth, export_samples, storage, tmp_path
):
    import json
    from io import BytesIO
    from uuid import uuid4
    from zipfile import ZipFile

    settings.DATA_DIR = tmp_path
    with TestClient(create_app(session_factory=db_session_factory)) as db_client:
        pair = db_client.post(
            "/api/auth/login",
            json={
                "username": f"downloader-{uuid4().hex}",
                "password": "correct-password",
                "device_id": "a" * 64,
            },
        ).json()
        headers = {"Authorization": f"Bearer {pair['access_token']}"}
        response = db_client.post(
            "/api/export_dataset",
            headers=headers,
            json={"date_from": "2020-01-02", "date_to": "2020-01-02"},
        )
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/zip"
        assert response.headers["X-Export-Samples"] == "2"
        assert "dataset_2020-01-02_2020-01-02.zip" in response.headers["content-disposition"]
        with ZipFile(BytesIO(response.content)) as archive:
            metadata = json.loads(archive.read("dataset.json"))
            assert metadata["sample_count"] == 2
            assert metadata["timezone"] == "Europe/Moscow"
            expected = export_samples[1:3]
            assert {name for name in archive.namelist() if name.startswith("images/")} == {
                f"images/{identifier}.jpg" for identifier in expected
            }
            records = [
                json.loads(archive.read(f"annotations/{identifier}.json"))
                for identifier in expected
            ]
            assert len({record["uploaded_by_user_id"] for record in records}) == 2
            for record in records:
                assert record["detected_fields"][0]["suggested_text"] == "007?"
                assert record["verified_fields"][0]["confirmed_text"] == "0007"
                assert archive.read(record["image"]) == storage.objects[record["s3_key"]]
            assert json.loads(archive.read("field_classes.json"))
        assert list(tmp_path.iterdir()) == []
        empty = db_client.post(
            "/api/export_dataset",
            headers=headers,
            json={"date_from": "1990-01-01", "date_to": "1990-01-01"},
        )
        assert empty.status_code == 200
        assert empty.headers["X-Export-Samples"] == "0"
        assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("failure", ["missing", "corrupt", "limit", "busy"])
def test_postgres_export_failure_does_not_return_partial_zip(
    settings, db_session_factory, db_auth, export_samples, storage, tmp_path, failure
):
    from uuid import uuid4

    settings.DATA_DIR = tmp_path
    key = f"markings/{export_samples[1]}.jpg"
    if failure == "missing":
        del storage.objects[key]
    elif failure == "corrupt":
        storage.objects[key] = b"wrong-photo"
    elif failure == "limit":
        settings.EXPORT_MAX_SAMPLES = 1
    with TestClient(create_app(session_factory=db_session_factory)) as db_client:
        pair = db_client.post(
            "/api/auth/login",
            json={
                "username": f"failed-export-{uuid4().hex}",
                "password": "correct-password",
                "device_id": "a" * 64,
            },
        ).json()
        exporter = db_client.app.state.exporter
        if failure == "busy":
            exporter.slot.acquire()
        try:
            response = db_client.post(
                "/api/export_dataset",
                headers={"Authorization": f"Bearer {pair['access_token']}"},
                json={"date_from": "2020-01-02", "date_to": "2020-01-02"},
            )
        finally:
            if failure == "busy":
                exporter.slot.release()
        assert response.status_code == (
            413 if failure == "limit" else 429 if failure == "busy" else 503
        )
        assert response.headers["content-type"] == "application/json"
        assert response.json()["error"]["code"] in {
            "STORAGE_UNAVAILABLE",
            "EXPORT_TOO_LARGE",
            "EXPORT_BUSY",
        }
        assert list(tmp_path.iterdir()) == []


def test_export_temporary_zip_is_removed_when_download_disconnects(tmp_path):
    import asyncio

    from app.api.routers.recognitions import DatasetFileResponse

    path = tmp_path / "dataset.zip"
    path.write_bytes(b"dataset")
    response = DatasetFileResponse(path, media_type="application/zip")

    async def disconnected_send(message):
        raise OSError("client disconnected")

    async def receive():
        return {"type": "http.disconnect"}

    async def scenario():
        with pytest.raises(OSError):
            await response(
                {"type": "http", "method": "POST", "headers": [], "asgi": {"spec_version": "2.4"}},
                receive,
                disconnected_send,
            )

    asyncio.run(scenario())
    assert not path.exists()
