"""Общие фикстуры тестов backend."""

import os
import ssl
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from threading import RLock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Тестовое окружение задаётся до импорта настроек приложения.
TEST_ENV = {
    "SECRET_KEY": "test-key-with-more-than-thirty-two-bytes",
    "DATABASE_URL": "postgresql+psycopg://test:test@db/test",
    "PUBLIC_ORIGIN": "http://localhost:28000",
    "DATA_DIR": "/app/data",
    "WEIGHTS_PATH_YOLO": "/app/models/best_yolo.pt",
    "WEIGHTS_PATH_PADDLE": "/app/models/cyrillic_PP-OCRv5_mobile_rec",
    "YOLO_DEVICE": "cpu",
    "YOLO_OFFLINE": "true",
    "YOLO_AUTOINSTALL": "false",
    "YOLO_CONFIG_DIR": "/app/data/ultralytics",
    "PADDLE_PDX_CACHE_HOME": "/app/data/paddle",
    "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK": "True",
    "NVIDIA_DRIVER_CAPABILITIES": "compute,utility,video",
    "YOLO_CONFIDENCE": "0.25",
    "YOLO_IMAGE_SIZE": "960",
    "YOLO_MAX_DETECTIONS": "50",
    "PADDLE_DEVICE": "cpu",
    "ML_CPU_THREADS": "2",
    "OCR_BATCH_SIZE": "8",
    "OCR_MIN_SCORE": "0.5",
    "MAX_IMAGE_BYTES": "10485760",
    "MAX_IMAGE_PIXELS": "24000000",
    "RECOGNITION_TIMEOUT_SECONDS": "30",
    "RECOGNITION_TTL_SECONDS": "900",
    "RECOGNITION_CACHE_SIZE": "100",
    "RECOGNITION_CACHE_BYTES": "268435456",
    "S3_ENDPOINT": "https://s3.test.local:9000",
    "S3_REGION": "us-east-1",
    "AWS_ACCESS_KEY_ID": "test-access-key",
    "AWS_SECRET_ACCESS_KEY": "test-secret-key",
    "S3_BUCKETS": "dmr-dataset",
    "SSL_CERT_FILE": ssl.get_default_verify_paths().openssl_cafile,
    "S3_CONNECT_TIMEOUT_SECONDS": "5",
    "S3_READ_TIMEOUT_SECONDS": "30",
    "S3_MAX_ATTEMPTS": "3",
    "EXPORT_TIMEZONE": "Europe/Moscow",
    "EXPORT_MAX_SAMPLES": "10000",
    "EXPORT_MAX_BYTES": "2147483648",
    "ACCESS_MINUTES": "120",
    "REFRESH_DAYS": "7",
    "LOGIN_MAX_ATTEMPTS": "3",
    "LOGIN_BLOCK_SECONDS": "600",
    "LDAP_SERVER": "ldap",
    "LDAP_BIND_USER": "cn=service,dc=example,dc=local",
    "LDAP_BIND_PASSWORD": "service-password",
    "LDAP_PORT": "636",
    "LDAP_SECURITY": "ldaps",
    "LDAP_CA_CERT": "/certs/ca.crt",
    "LDAP_CERT_NAMES": "",
    "LDAP_SEARCH_BASE": "dc=pzm,dc=su",
    "LDAP_USER_ATTR": "sAMAccountName",
    "LDAP_OBJECT_CLASS": "person",
    "LDAP_TIMEOUT_S": "5",
}
os.environ.update(TEST_ENV)

from app import main
from app.api import dependencies
from app.core.config import Settings
from app.cv.detector import Detection
from app.cv.pipeline import RecognizedField
from app.repositories.auth import AuthUser, RefreshTokenRecord
from app.schemas.recognition import ImageSize
from app.services import auth as auth_module
from app.services import recognition as recognition_module
from app.services.auth import AuthService


@pytest.fixture(autouse=True)
def storage(monkeypatch):
    import hashlib

    from app.core.exceptions import ApiError

    class Storage:
        def __init__(self):
            self.objects = {}
            self.put_calls = []

        def put_photo(self, key, photo, content_type):
            self.put_calls.append(key)
            if key in self.objects and self.objects[key] != photo:
                raise ApiError(503, "STORAGE_UNAVAILABLE", "Другой объект")
            self.objects[key] = photo

        def download_photo(self, key, destination, expected_hash, max_bytes):
            if key not in self.objects:
                raise ApiError(503, "STORAGE_UNAVAILABLE", "Нет объекта")
            data = self.objects[key]
            if len(data) > max_bytes:
                raise ApiError(413, "EXPORT_TOO_LARGE", "Сузьте период")
            if hashlib.sha256(data).digest() != expected_hash:
                raise ApiError(503, "STORAGE_UNAVAILABLE", "Неверная сумма")
            destination.write(data)
            return len(data)

        def close(self):
            pass

    storage = Storage()
    monkeypatch.setattr(main, "S3Client", lambda settings, bucket: storage)
    return storage


@pytest.fixture(autouse=True)
def recognition_pipeline(monkeypatch):
    """HTTP/очередь тестируются без загрузки гигабайтов ML-библиотек."""
    from types import SimpleNamespace

    class Pipeline:
        loads = 0
        calls = 0

        def load(self):
            self.loads += 1

        def recognize_photo(self, photo):
            self.calls += 1
            return ImageSize(width=100, height=60), (
                RecognizedField(
                    Detection("article", ((10, 5), (90, 5), (90, 25), (10, 25))), "КМ.001/02"
                ),
                RecognizedField(
                    Detection("number", ((10, 30), (80, 30), (80, 50), (10, 50))), "0007"
                ),
                RecognizedField(Detection("unknown", ((1, 1), (8, 1), (8, 8), (1, 8))), None),
            )

    class Classes:
        def __init__(self, session):
            pass

        def get_all(self):
            return [
                SimpleNamespace(id=11, name="Артикул"),
                SimpleNamespace(id=29, name="Порядковый номер"),
                SimpleNamespace(id=47, name="Неизвестно"),
            ]

    pipeline = Pipeline()
    monkeypatch.setattr(main, "RecognitionPipeline", lambda settings: pipeline)
    monkeypatch.setattr(recognition_module, "FieldClassRepository", Classes)
    return pipeline


@pytest.fixture
def settings(monkeypatch):
    settings = Settings(_env_file=None, **TEST_ENV)
    monkeypatch.setattr(main, "settings", settings)
    monkeypatch.setattr(dependencies, "settings", settings)
    return settings


class TestRepository:
    """Тестовый адаптер контракта, не используется рабочим приложением."""

    __test__ = False

    def __init__(self):
        self.users = {}
        self.tokens = {}
        self.session_sequence = 0
        self.lock = RLock()

    def begin(self):
        return self.transaction()

    @contextmanager
    def transaction(self):
        with self.lock:
            snapshot = deepcopy((self.users, self.tokens, self.session_sequence))
            try:
                yield self
            except Exception:
                self.users, self.tokens, self.session_sequence = snapshot
                raise

    def get_or_create_user(self, ad_login):
        for user in self.users.values():
            if user.ad_login == ad_login:
                return user
        user = AuthUser(len(self.users) + 1, ad_login)
        self.users[user.id] = user
        return user

    def get_user(self, user_id):
        return self.users.get(user_id)

    def create_session(self, user_id, token_hash, issued_at, expires_at):
        self.session_sequence += 1
        self.add_refresh_token(user_id, self.session_sequence, token_hash, issued_at, expires_at)
        return self.session_sequence

    def get_refresh_token(self, token_hash):
        return self.tokens.get(token_hash)

    def lock_session(self, session_id):
        # transaction() уже удерживает тестовую блокировку до commit/rollback.
        pass

    def revoke_refresh_token(self, token_id, revoked_at):
        for key, record in self.tokens.items():
            if record.id == token_id:
                self.tokens[key] = replace(record, revoked_at=revoked_at)
                return

    def add_refresh_token(self, user_id, session_id, token_hash, issued_at, expires_at):
        self.tokens[token_hash] = RefreshTokenRecord(
            len(self.tokens) + 1,
            user_id,
            session_id,
            token_hash,
            issued_at,
            expires_at,
        )

    def revoke_session(self, session_id, revoked_at):
        for key, record in self.tokens.items():
            if record.session_id == session_id and record.revoked_at is None:
                self.tokens[key] = replace(record, revoked_at=revoked_at)


@pytest.fixture
def repository():
    return TestRepository()


@pytest.fixture
def clock():
    class Clock:
        now = datetime.now(UTC)

        def __call__(self):
            return self.now

    return Clock()


def fake_directory(settings, username, password):
    return username if password == "correct-password" else None


@pytest.fixture
def auth(settings, repository, clock, monkeypatch):
    monkeypatch.setattr(auth_module, "utcnow", clock)
    monkeypatch.setattr(auth_module, "authenticate_ldap", fake_directory)
    monkeypatch.setattr(auth_module, "AuthRepository", lambda session: session)
    return AuthService(settings, repository)


@pytest.fixture
def db_session_factory():
    """Тесты PostgreSQL запускаются только с явно заданной тестовой БД."""
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Укажите TEST_DATABASE_URL для интеграционных тестов PostgreSQL")
    engine = create_engine(
        database_url, isolation_level="READ COMMITTED", pool_pre_ping=True, hide_parameters=True
    )
    try:
        yield sessionmaker(bind=engine, expire_on_commit=False)
    finally:
        engine.dispose()


@pytest.fixture
def db_auth(settings, db_session_factory, clock, monkeypatch):
    monkeypatch.setattr(auth_module, "utcnow", clock)
    monkeypatch.setattr(auth_module, "authenticate_ldap", fake_directory)
    return AuthService(settings, db_session_factory)


@pytest.fixture
def export_samples(db_session_factory, storage):
    """Два автора и снимки точно до/на границах выбранного дня по Москве."""
    import hashlib
    from datetime import timedelta
    from uuid import uuid4

    from sqlalchemy import delete, select

    from app.db.models import DetectedField, FieldClass, MarkingPhoto, User, VerifiedField

    identifiers = []
    user_ids = []
    start = datetime(2020, 1, 1, 21, tzinfo=UTC)
    with db_session_factory.begin() as session:
        users = [User(ad_login=f"export-{uuid4().hex}") for _ in range(2)]
        session.add_all(users)
        session.flush()
        user_ids = [user.id for user in users]
        field_class = session.scalar(
            select(FieldClass).where(FieldClass.name == "Порядковый номер")
        )
        for index, moment in enumerate(
            [
                start - timedelta(seconds=1),
                start,
                start + timedelta(days=1, microseconds=-1),
                start + timedelta(days=1),
            ]
        ):
            photo_id = uuid4()
            identifiers.append(photo_id)
            key = f"markings/{photo_id}.jpg"
            data = b"\xff\xd8photo-" + str(index).encode()
            storage.objects[key] = data
            session.add(
                MarkingPhoto(
                    id=photo_id,
                    uploaded_by_user_id=user_ids[index % 2],
                    s3_key=key,
                    image_hash=hashlib.sha256(data).digest(),
                    created_at=moment,
                    detected_fields=[
                        DetectedField(
                            field_class_id=field_class.id,
                            suggested_text="007?",
                            polygon=[[0, 0], [10, 0], [0, 10]],
                        )
                    ],
                    verified_fields=[
                        VerifiedField(
                            field_class_id=field_class.id,
                            confirmed_text="0007",
                            polygon=[[0, 0], [10, 0], [0, 10]],
                        )
                    ],
                )
            )
    try:
        yield identifiers
    finally:
        with db_session_factory.begin() as session:
            session.execute(
                delete(VerifiedField).where(VerifiedField.marking_photo_id.in_(identifiers))
            )
            session.execute(
                delete(DetectedField).where(DetectedField.marking_photo_id.in_(identifiers))
            )
            session.execute(delete(MarkingPhoto).where(MarkingPhoto.id.in_(identifiers)))
            session.execute(delete(User).where(User.id.in_(user_ids)))


@pytest.fixture
def pending_confirmation(settings, db_session_factory, db_auth, recognition_pipeline, storage):
    import asyncio
    from datetime import timedelta
    from uuid import uuid4

    from sqlalchemy import select

    from app.db.models import FieldClass
    from app.schemas.recognition import ConfirmRecognition, DetectedField, RecognitionResult
    from app.services.recognition import RecognitionContext, RecognitionService
    from app.services.saving import SavingService

    user_id = db_auth.login(
        f"pending-{uuid4().hex}", "correct-password", device_id="a" * 64
    ).user_id
    with db_session_factory() as session:
        field_class_id = session.scalar(
            select(FieldClass.id).where(FieldClass.name == "Порядковый номер")
        )
    identifier = uuid4()
    field = DetectedField(
        field_class_id=field_class_id, suggested_text="007?", polygon=((0, 0), (10, 0), (0, 10))
    )
    result = RecognitionResult(
        recognition_id=identifier,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        image=ImageSize(width=100, height=60),
        detected_fields=(field,),
    )
    photo = b"\xff\xd8confirmation-photo"
    recognition = RecognitionService(settings, db_session_factory, recognition_pipeline)
    recognition.contexts[identifier] = RecognitionContext(user_id, photo, result)
    recognition.context_bytes = len(photo)
    body = ConfirmRecognition(
        confirmed=True,
        verified_fields=[
            {"field_class_id": field_class_id, "confirmed_text": "0007", "polygon": field.polygon}
        ],
    )
    saving = SavingService(db_session_factory, storage, recognition)
    try:
        yield saving, recognition, identifier, user_id, body
    finally:
        asyncio.run(recognition.close())
