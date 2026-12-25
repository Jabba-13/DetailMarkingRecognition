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
from app.db.models import MarkingPhoto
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
    with sessions() as session:
        assert session.get(MarkingPhoto, identifier) is None

    saved = client.post(path, json=body)
    assert saved.status_code == 201
    assert recognition_pipeline.calls == 1
    assert len(storage.put_calls) == 1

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
