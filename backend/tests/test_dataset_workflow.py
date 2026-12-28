import hashlib
import json
from datetime import UTC, datetime
from io import BytesIO
from uuid import UUID, uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import sessionmaker

from app.core.exceptions import ApiError
from app.db.models import DetectedField, MarkingPhoto, User, VerifiedField
from app.main import create_app
from app.repositories.field_class import FieldClassRepository
from app.services import recognition


@pytest.fixture
def workflow(settings, db_session_factory, db_auth, tmp_path, monkeypatch):
    settings.DATA_DIR = tmp_path
    monkeypatch.setattr(recognition, "FieldClassRepository", FieldClassRepository)
    with db_session_factory() as outer:
        sessions = sessionmaker(bind=outer.connection(), join_transaction_mode="create_savepoint")
        with TestClient(create_app(session_factory=sessions)) as client:
            response = client.post(
                "/api/auth/login",
                json={
                    "username": f"sample-{uuid4().hex}",
                    "password": "correct-password",
                    "device_id": "a" * 64,
                },
            )
            assert response.status_code == 200
            client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
            yield client, sessions


def test_corrected_fields_reach_dataset_after_storage_retry(
    workflow, storage, recognition_pipeline, monkeypatch
):
    client, sessions = workflow
    buffer = BytesIO()
    Image.new("RGB", (100, 60), "gray").save(buffer, "PNG")
    photo = buffer.getvalue()
    response = client.post("/api/recognitions", files={"photo": ("part.png", photo, "image/png")})
    assert response.status_code == 200
    result = response.json()
    identifier = UUID(result["recognition_id"])
    path = f"/api/recognitions/{identifier}/confirm"
    article, number, unknown = result["detected_fields"]
    verified = [
        {
            "field_class_id": article["field_class_id"],
            "confirmed_text": "КМ.001/03",
            "polygon": [[8, 4], [91, 4], [91, 26], [8, 26]],
        },
        {
            "field_class_id": unknown["field_class_id"],
            "confirmed_text": number["suggested_text"],
            "polygon": number["polygon"],
        },
    ]
    body = {"confirmed": True, "verified_fields": verified}
    assert not storage.put_calls
    with sessions() as session:
        assert session.get(MarkingPhoto, identifier) is None

    def unavailable(*args):
        raise ApiError(503, "STORAGE_UNAVAILABLE", "Хранилище недоступно")

    with monkeypatch.context() as patch:
        patch.setattr(storage, "put_photo", unavailable)
        failed = client.post(path, json=body)
    assert failed.status_code == 503
    assert failed.json()["error"]["code"] == "STORAGE_UNAVAILABLE"
    assert client.get("/api/recognitions/history").json() == {"items": []}
    with sessions() as session:
        assert session.get(MarkingPhoto, identifier) is None

    saved = client.post(path, json=body)
    assert saved.status_code == 201
    assert recognition_pipeline.calls == 1
    assert len(storage.put_calls) == 1
    history = client.get("/api/recognitions/history")
    assert history.status_code == 200
    assert history.headers["Cache-Control"] == "no-store"
    assert history.json()["items"] == [
        {"number": 1, "created_at": saved.json()["created_at"], "text": "КМ.001/03\n0007"}
    ]

    # Отделяем снимок от записей других тестов при выгрузке за день.
    with sessions.begin() as session:
        session.get(MarkingPhoto, identifier).created_at = datetime(2019, 3, 5, 12, tzinfo=UTC)
    export = client.post(
        "/api/export_dataset", json={"date_from": "2019-03-05", "date_to": "2019-03-05"}
    )
    assert export.status_code == 200
    with ZipFile(BytesIO(export.content)) as archive:
        record = json.loads(archive.read(f"annotations/{identifier}.json"))
        assert record["image"] == f"images/{identifier}.png"
        assert archive.read(record["image"]) == photo
        assert record["image_sha256"] == hashlib.sha256(photo).hexdigest()
        assert record["detected_fields"] == result["detected_fields"]
        assert record["verified_fields"] == verified


def test_history_shows_only_the_users_five_latest_confirmed_results(workflow):
    client, sessions = workflow
    account = client.post(
        "/api/auth/login",
        json={
            "username": f"history-{uuid4().hex}",
            "password": "correct-password",
            "device_id": "b" * 64,
        },
    ).json()
    user_id = account["user_id"]
    field_id = client.get("/api/field-classes").json()["items"][0]["id"]
    field = {"field_class_id": field_id, "polygon": [[0, 0], [10, 0], [0, 10]]}
    with sessions.begin() as session:
        other = User(ad_login=f"other-{uuid4().hex}")
        session.add(other)
        session.flush()
        # Вставляем вне хронологического порядка. Снимки 8 и 9 в историю не входят.
        for day in (4, 1, 6, 7, 2, 5, 3, 8, 9):
            session.add(
                MarkingPhoto(
                    id=uuid4(),
                    uploaded_by_user_id=other.id if day == 8 else user_id,
                    created_at=datetime(2026, 1, day, 12, 30, tzinfo=UTC),
                    s3_key=f"markings/{day}.jpg",
                    image_hash=bytes(32),
                    detected_fields=[
                        DetectedField(**field, suggested_text=None if day == 6 else f"М-{day}")
                    ],
                    verified_fields=(
                        [] if day == 9 else [VerifiedField(**field, confirmed_text=f"К-{day}")]
                    ),
                )
            )

    # Первый пользователь не может выбрать чужую историю через параметры запроса.
    path = "/api/recognitions/history"
    assert client.get(path, params={"user_id": user_id}).json() == {"items": []}
    response = client.get(path, headers={"Authorization": f"Bearer {account['access_token']}"})
    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["number"] for item in items] == [7, 6, 5, 4, 3]
    assert [item["text"] for item in items] == ["К-7", "К-6", "К-5", "К-4", "К-3"]
    assert [datetime.fromisoformat(item["created_at"]) for item in items] == [
        datetime(2026, 1, day, 12, 30, tzinfo=UTC) for day in (7, 6, 5, 4, 3)
    ]
