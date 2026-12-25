from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from threading import Barrier, Lock
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import ApiError
from app.core.security import hash_refresh_token, verify_access_token
from app.db.models import DetectedField, MarkingPhoto, RefreshToken, User, VerifiedField
from app.repositories.auth import AuthRepository, RepositoryUnavailable
from app.repositories.field_class import FieldClassRepository
from app.repositories.recognition import RecognitionRepository
from app.services import auth as auth_module


def test_login_issues_json_tokens_and_stores_only_hash(auth, repository):
    result = auth.login(" Operator ", "correct-password", device_id="a" * 64)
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
    old = auth.login("operator", "correct-password", device_id="a" * 64)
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
    first = auth.login("operator", "correct-password", device_id="a" * 64)
    other_session = auth.login("operator", "correct-password", device_id="a" * 64)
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
    result = auth.login("operator", "correct-password", device_id="a" * 64)
    clock.now += timedelta(days=8)
    with pytest.raises(ApiError) as error:
        auth.refresh(result.refresh_token)
    assert error.value.code == "INVALID_REFRESH_TOKEN"


def test_missing_user_denies_refresh(auth, repository):
    result = auth.login("operator", "correct-password", device_id="a" * 64)
    repository.users.clear()
    with pytest.raises(ApiError):
        auth.refresh(result.refresh_token)


def test_rotation_rolls_back_if_insert_fails(auth, repository, monkeypatch):
    result = auth.login("operator", "correct-password", device_id="a" * 64)
    original = repository.tokens[hash_refresh_token(result.refresh_token)]

    def fail(*args):
        raise RepositoryUnavailable()

    monkeypatch.setattr(repository, "add_refresh_token", fail)
    with pytest.raises(RepositoryUnavailable):
        auth.refresh(result.refresh_token)
    assert repository.tokens[original.token_hash].revoked_at is None


def test_refresh_rereads_after_session_lock(auth, repository, monkeypatch, clock):
    result = auth.login("operator", "correct-password", device_id="a" * 64)

    def revoke_while_waiting(session_id):
        key = hash_refresh_token(result.refresh_token)
        repository.tokens[key] = replace(repository.tokens[key], revoked_at=clock())

    monkeypatch.setattr(repository, "lock_session", revoke_while_waiting)
    with pytest.raises(ApiError):
        auth.refresh(result.refresh_token)


def test_two_concurrent_refresh_requests_issue_only_one_pair(auth):
    result = auth.login("operator", "correct-password", device_id="a" * 64)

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
            auth.login("OPERATOR", "wrong-password", device_id="a" * 64)
        assert error.value.code == "INVALID_CREDENTIALS"
    with pytest.raises(ApiError) as error:
        auth.login("operator", "correct-password", device_id="a" * 64)
    assert error.value.code == "LOGIN_RATE_LIMITED"
    assert error.value.headers["Retry-After"] == "600"
    clock.now += timedelta(seconds=600)
    assert auth.login("operator", "correct-password", device_id="a" * 64)


def test_success_resets_failures(auth):
    for _ in range(2):
        with pytest.raises(ApiError):
            auth.login("operator", "wrong", device_id="a" * 64)
    auth.login("operator", "correct-password", device_id="a" * 64)
    with pytest.raises(ApiError) as error:
        auth.login("operator", "wrong", device_id="a" * 64)
    assert error.value.code == "INVALID_CREDENTIALS"


def test_device_limit_counts_unknown_users_and_changing_logins(auth, monkeypatch, clock):
    calls = []

    def directory(settings, username, password):
        calls.append(username)
        return username if username == "operator" and password == "correct-password" else None

    monkeypatch.setattr(auth_module, "authenticate_ldap", directory)
    for username in ("unknown-one", "unknown-two", "operator"):
        with pytest.raises(ApiError) as error:
            auth.login(username, "wrong-password", device_id="a" * 64)
        assert error.value.code == "INVALID_CREDENTIALS"
    with pytest.raises(ApiError) as error:
        auth.login("operator", "correct-password", device_id="a" * 64)
    assert error.value.code == "LOGIN_RATE_LIMITED"
    assert len(calls) == 3

    # Другой телефон с тем же логином и с той же сетью может войти.
    assert auth.login("operator", "correct-password", device_id="b" * 64)
    clock.now += timedelta(seconds=599.5)
    with pytest.raises(ApiError) as error:
        auth.login("operator", "correct-password", device_id="a" * 64)
    assert error.value.headers["Retry-After"] == "1"
    clock.now += timedelta(seconds=0.5)
    assert auth.login("operator", "correct-password", device_id="a" * 64)


def test_success_on_another_device_does_not_reset_failed_attempts(auth):
    for _ in range(2):
        with pytest.raises(ApiError):
            auth.login("operator", "wrong-password", device_id="a" * 64)
    assert auth.login("operator", "correct-password", device_id="b" * 64)
    with pytest.raises(ApiError) as error:
        auth.login("different-login", "wrong-password", device_id="a" * 64)
    assert error.value.code == "INVALID_CREDENTIALS"
    with pytest.raises(ApiError) as error:
        auth.login("operator", "correct-password", device_id="a" * 64)
    assert error.value.code == "LOGIN_RATE_LIMITED"


def test_ad_failure_does_not_count_as_bad_password(auth, monkeypatch):
    original = auth_module.authenticate_ldap

    def unavailable(*args):
        raise ApiError(503, "AD_UNAVAILABLE", "Служба входа AD недоступна")

    monkeypatch.setattr(auth_module, "authenticate_ldap", unavailable)
    for _ in range(4):
        with pytest.raises(ApiError) as error:
            auth.login("operator", "correct-password", device_id="a" * 64)
        assert error.value.code == "AD_UNAVAILABLE"
    monkeypatch.setattr(auth_module, "authenticate_ldap", original)
    assert auth.login("operator", "correct-password", device_id="a" * 64)


def test_ten_devices_can_authenticate_concurrently(auth, monkeypatch):
    all_started = Barrier(10)

    def directory(settings, username, password):
        all_started.wait(timeout=5)
        return username

    monkeypatch.setattr(auth_module, "authenticate_ldap", directory)
    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(
            pool.map(
                lambda number: auth.login(
                    f"operator{number}", "password", device_id=f"{number:064x}"
                ),
                range(10),
            )
        )
    assert len({result.user_id for result in results}) == 10


def test_parallel_bad_passwords_cannot_bypass_login_limit(auth, monkeypatch):
    calls = 0
    lock = Lock()

    def directory(*args):
        nonlocal calls
        with lock:
            calls += 1

    def login(number):
        try:
            auth.login(f"unknown{number}", "wrong-password", device_id="a" * 64)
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
            auth.login("operator", "wrong-password", device_id="a" * 64)
    clock.now += timedelta(minutes=11)
    with pytest.raises(ApiError):
        auth.login("operator", "wrong-password", device_id="a" * 64)
    with pytest.raises(ApiError) as error:
        auth.login("operator", "correct-password", device_id="a" * 64)
    assert error.value.code == "LOGIN_RATE_LIMITED"


def test_postgres_concurrent_first_logins_create_one_user(db_auth, db_session_factory):
    username = f"parallel-{uuid4().hex}"
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(
            pool.map(
                lambda _: db_auth.login(username, "correct-password", device_id="a" * 64), range(5)
            )
        )
    assert len({result.user_id for result in results}) == 1
    with db_session_factory.begin() as session:
        users = list(session.scalars(select(User).where(User.ad_login == username)))
        tokens = list(
            session.scalars(select(RefreshToken).where(RefreshToken.user_id == users[0].id))
        )
        assert len(users) == 1
        assert len(tokens) == len({token.session_id for token in tokens}) == 5
        assert {token.token_hash for token in tokens} == {
            hash_refresh_token(result.refresh_token) for result in results
        }


def test_postgres_concurrent_refresh_rereads_after_lock(db_auth, db_session_factory, monkeypatch):
    first = db_auth.login(f"refresh-{uuid4().hex}", "correct-password", device_id="a" * 64)
    both_read = Barrier(2)
    original_lock = AuthRepository.lock_session

    def lock_session(repository, session_id):
        both_read.wait(timeout=10)
        original_lock(repository, session_id)

    monkeypatch.setattr(AuthRepository, "lock_session", lock_session)

    def refresh(_):
        try:
            return db_auth.refresh(first.refresh_token)
        except ApiError as error:
            assert error.code == "INVALID_REFRESH_TOKEN"
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(refresh, range(2)))
    assert sum(result is not None for result in results) == 1
    with db_session_factory.begin() as session:
        tokens = list(
            session.scalars(select(RefreshToken).where(RefreshToken.user_id == first.user_id))
        )
        assert len(tokens) == 2
        assert sum(token.revoked_at is None for token in tokens) == 1


def test_postgres_refresh_and_logout_leave_no_active_tokens(
    db_auth, db_session_factory, monkeypatch
):
    first = db_auth.login(f"logout-{uuid4().hex}", "correct-password", device_id="a" * 64)
    both_read = Barrier(2)
    original_lock = AuthRepository.lock_session

    def lock_session(repository, session_id):
        both_read.wait(timeout=10)
        original_lock(repository, session_id)

    monkeypatch.setattr(AuthRepository, "lock_session", lock_session)

    def refresh():
        try:
            db_auth.refresh(first.refresh_token)
        except ApiError as error:
            assert error.code == "INVALID_REFRESH_TOKEN"

    with ThreadPoolExecutor(max_workers=2) as pool:
        rotating = pool.submit(refresh)
        logout = pool.submit(db_auth.logout, first.refresh_token)
        rotating.result(timeout=15)
        logout.result(timeout=15)
    with db_session_factory.begin() as session:
        active = session.scalar(
            select(RefreshToken).where(
                RefreshToken.user_id == first.user_id, RefreshToken.revoked_at.is_(None)
            )
        )
        assert active is None


def test_postgres_rotation_rolls_back_if_insert_fails(db_auth, db_session_factory, monkeypatch):
    first = db_auth.login(f"rollback-{uuid4().hex}", "correct-password", device_id="a" * 64)

    def fail(*args):
        raise RuntimeError("test insert failed")

    with monkeypatch.context() as patch:
        patch.setattr(AuthRepository, "add_refresh_token", fail)
        with pytest.raises(RuntimeError, match="test insert failed"):
            db_auth.refresh(first.refresh_token)
    with db_session_factory.begin() as session:
        old = AuthRepository(session).get_refresh_token(hash_refresh_token(first.refresh_token))
        assert old.revoked_at is None
    assert db_auth.refresh(first.refresh_token)


def test_postgres_field_classes_and_recognition_storage(db_session_factory):
    photo_id = uuid4()
    polygon = [[0, 0], [10, 0], [10, 10], [0, 10]]
    with db_session_factory.begin() as session:
        classes = FieldClassRepository(session)
        all_classes = classes.get_all()
        assert len(all_classes) >= 3
        field_class = all_classes[0]
        assert classes.get_by_id(field_class.id).name == field_class.name
        assert classes.get_by_name(field_class.name).id == field_class.id
        assert classes.get_by_id(-1) is None
        assert classes.get_by_name(f"missing-{uuid4().hex}") is None
        assert classes.get_by_ids([]) == []
        assert [item.id for item in classes.get_by_ids([field_class.id, -1])] == [field_class.id]
        user = AuthRepository(session).get_or_create_user(f"photo-{uuid4().hex}")
        RecognitionRepository(session).create(
            photo_id,
            user.id,
            f"photos/{photo_id}.jpg",
            b"x" * 32,
            [DetectedField(field_class_id=field_class.id, suggested_text="001", polygon=polygon)],
            [VerifiedField(field_class_id=field_class.id, confirmed_text="002", polygon=polygon)],
        )
    with db_session_factory.begin() as session:
        repository = RecognitionRepository(session)
        photo = repository.get_by_id(photo_id, user.id)
        assert repository.get_by_id(photo_id, -1) is None
        assert repository.get_by_id(uuid4(), user.id) is None
        assert photo_id in {item.id for item in repository.iter_for_export()}
    # Поля и классы загружены заранее и доступны после закрытия сессии.
    assert photo.image_hash == b"x" * 32
    assert photo.detected_fields[0].suggested_text == "001"
    assert photo.verified_fields[0].confirmed_text == "002"
    assert photo.verified_fields[0].field_class.name == field_class.name
    assert photo.verified_fields[0].polygon == polygon


def test_postgres_failed_recognition_rolls_back_photo_and_fields(db_session_factory):
    photo_id = uuid4()
    with pytest.raises(IntegrityError), db_session_factory.begin() as session:
        user = AuthRepository(session).get_or_create_user(f"invalid-photo-{uuid4().hex}")
        RecognitionRepository(session).create(
            photo_id,
            user.id,
            "invalid.jpg",
            b"x" * 32,
            [],
            [VerifiedField(field_class_id=-1, confirmed_text="001", polygon=[[0, 0]])],
        )
    with db_session_factory.begin() as session:
        assert session.get(MarkingPhoto, photo_id) is None
        assert (
            session.scalar(select(VerifiedField).where(VerifiedField.marking_photo_id == photo_id))
            is None
        )


# Сервис распознавания: очередь, временные данные и адаптер OCR.
def test_recognition_context_expires_and_is_immutable(settings, repository, recognition_pipeline):
    import asyncio
    from dataclasses import replace
    from datetime import UTC, datetime, timedelta

    from pydantic import ValidationError

    from app.services.recognition import RecognitionService

    async def scenario():
        service = RecognitionService(settings, repository, recognition_pipeline)
        try:
            await service.start()
            result = await service.recognize(b"photo", 5)
            with pytest.raises(ValidationError):
                result.detected_fields[0].suggested_text = "подмена"
            context = service.get_context(result.recognition_id, 5)
            assert context.photo == b"photo"
            service.contexts[result.recognition_id] = replace(
                context,
                result=result.model_copy(
                    update={"expires_at": datetime.now(UTC) - timedelta(seconds=1)}
                ),
            )
            with pytest.raises(ApiError) as error:
                service.get_context(result.recognition_id, 5)
            assert error.value.code == "RECOGNITION_NOT_FOUND"
            assert service.context_bytes == 0
        finally:
            await service.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("limit", ["RECOGNITION_CACHE_SIZE", "RECOGNITION_CACHE_BYTES"])
def test_recognition_cache_preserves_pending_results(
    settings, repository, recognition_pipeline, limit
):
    import asyncio

    from app.services.recognition import RecognitionService

    setattr(settings, limit, 1 if limit.endswith("SIZE") else 5)

    async def scenario():
        service = RecognitionService(settings, repository, recognition_pipeline)
        try:
            await service.start()
            result = await service.recognize(b"photo", 5)
            with pytest.raises(ApiError) as error:
                await service.recognize(b"photo", 5)
            assert error.value.status_code == 503
            assert service.get_context(result.recognition_id, 5).photo == b"photo"
            assert len(service.contexts) == 1
        finally:
            await service.close()
        assert service.context_bytes == 0

    asyncio.run(scenario())


def test_recognition_timeout_keeps_worker_reserved_and_discards_late_result(
    settings, repository, recognition_pipeline, monkeypatch
):
    import asyncio
    from threading import Event, get_ident

    from app.services.recognition import RecognitionService

    settings.RECOGNITION_TIMEOUT_SECONDS = 0.02
    release = Event()
    original = recognition_pipeline.recognize_photo
    threads = []

    def recognize_photo(photo):
        threads.append(get_ident())
        if len(threads) == 1:
            assert release.wait(5)
        return original(photo)

    monkeypatch.setattr(recognition_pipeline, "recognize_photo", recognize_photo)

    async def scenario():
        service = RecognitionService(settings, repository, recognition_pipeline)
        try:
            await service.start()
            with pytest.raises(ApiError) as error:
                await service.recognize(b"timed-out", 5)
            assert error.value.code == "RECOGNITION_TIMEOUT"
            assert service.contexts == {}
            assert service.inference_lock.locked()
            settings.RECOGNITION_TIMEOUT_SECONDS = 2
            second = asyncio.create_task(service.recognize(b"next", 5))
            await asyncio.sleep(0.05)
            assert not second.done()
            assert len(threads) == 1
            release.set()
            result = await asyncio.wait_for(second, timeout=3)
            assert service.get_context(result.recognition_id, 5).photo == b"next"
            assert len(service.contexts) == 1
            assert len(set(threads)) == 1
        finally:
            release.set()
            await service.close()

    asyncio.run(scenario())


def test_recognition_failure_does_not_create_context(
    settings, repository, recognition_pipeline, monkeypatch
):
    import asyncio

    from app.services.recognition import RecognitionService

    def fail(photo):
        raise RuntimeError("internal-model-path")

    monkeypatch.setattr(recognition_pipeline, "recognize_photo", fail)

    async def scenario():
        service = RecognitionService(settings, repository, recognition_pipeline)
        try:
            await service.start()
            with pytest.raises(ApiError) as error:
                await service.recognize(b"photo", 5)
            assert error.value.code == "OCR_UNAVAILABLE"
            assert "internal-model-path" not in error.value.detail
            assert service.contexts == {}
        finally:
            await service.close()

    asyncio.run(scenario())


def test_ocr_preserves_original_text_and_distinguishes_unreadable(settings):
    from types import SimpleNamespace

    from app.cv.recognizer import TextRecognizer

    recognizer = object.__new__(TextRecognizer)
    recognizer.settings = settings
    recognizer.model = SimpleNamespace(
        predict=lambda **kwargs: [
            SimpleNamespace(json={"res": {"rec_text": text, "rec_score": score}})
            for text, score in [("  КМ.001/02  ", 0.99), ("0007", 0.95), ("?", 0.1), ("", 0.9)]
        ]
    )
    assert recognizer.recognize_text([None] * 4) == ["  КМ.001/02  ", "0007", None, None]
    assert recognizer.recognize_text([]) == []


def test_ocr_detects_missing_predictions(settings):
    from types import SimpleNamespace

    from app.cv.recognizer import TextRecognizer

    recognizer = object.__new__(TextRecognizer)
    recognizer.settings = settings
    recognizer.model = SimpleNamespace(predict=lambda **kwargs: [])
    with pytest.raises(RuntimeError):
        recognizer.recognize_text([None])


@pytest.mark.parametrize(
    "photo,status,code", [(b"invalid", 415, "UNSUPPORTED_IMAGE"), (b"", 415, "UNSUPPORTED_IMAGE")]
)
def test_decode_rejects_invalid_images(photo, status, code):
    pytest.importorskip("cv2")
    from app.services.crop_fields import decode_photo

    with pytest.raises(ApiError) as error:
        decode_photo(photo, 10000)
    assert (error.value.status_code, error.value.code) == (status, code)


def test_photo_exif_limits_and_crop_geometry():
    pytest.importorskip("cv2")
    from io import BytesIO

    import numpy as np
    from PIL import Image

    from app.services.crop_fields import crop_field, decode_photo

    buffer = BytesIO()
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (40, 20), "red").save(buffer, format="JPEG", exif=exif)
    image = decode_photo(buffer.getvalue(), 1000)
    assert image.shape == (40, 20, 3)
    assert image[0, 0, 2] > 240 and image[0, 0, 0] < 10  # BGR, не RGB.
    with pytest.raises(ApiError) as error:
        decode_photo(buffer.getvalue(), 100)
    assert error.value.code == "IMAGE_TOO_LARGE"
    crop = crop_field(image, ((2, 2), (12, 2), (12, 30), (2, 30)))
    assert crop.shape == (10, 28, 3)
    with pytest.raises(ValueError):
        crop_field(image, ((1, 1), (1, 1), (1, 1), (1, 1)))
    assert np.isfinite(crop).all()


# Подтверждение и интеграция S3: геометрия, TLS и целостность объектов.
@pytest.mark.parametrize(
    "polygon",
    [
        [[0, 0], [10, 0], [10, 10], [0, 10]],
        [[0, 0], [10, 0], [5, 5], [10, 10], [0, 10]],
        [[0, 0], [0, 10], [10, 10], [10, 0]],
    ],
)
def test_verified_polygon_accepts_simple_polygons(polygon):
    from app.schemas.recognition import VerifiedField

    field = VerifiedField(field_class_id=1, confirmed_text="0007", polygon=polygon)
    assert field.confirmed_text == "0007"


@pytest.mark.parametrize(
    "polygon",
    [
        [[0, 0], [10, 10], [0, 10], [10, 0]],
        [[0, 0], [5, 0], [10, 0]],
        [[0, 0], [10, 0], [10, 10], [0, 0]],
        [[-1, 0], [10, 0], [0, 10]],
        [[0, 0], [float("nan"), 0], [0, 10]],
        [[0, 0], [float("inf"), 0], [0, 10]],
        [[0, 0], [10, 0], [10, 10], [5, 0], [0, 10]],
    ],
)
def test_verified_polygon_rejects_invalid_geometry(polygon):
    from pydantic import ValidationError

    from app.schemas.recognition import VerifiedField

    with pytest.raises(ValidationError):
        VerifiedField(field_class_id=1, confirmed_text="0007", polygon=polygon)


@pytest.mark.parametrize("confirmed", [False, 1, "true", None])
def test_confirm_requires_explicit_boolean(confirmed):
    from pydantic import ValidationError

    from app.schemas.recognition import ConfirmRecognition

    with pytest.raises(ValidationError):
        ConfirmRecognition(
            confirmed=confirmed,
            verified_fields=[
                {
                    "field_class_id": 1,
                    "confirmed_text": "0007",
                    "polygon": [[0, 0], [10, 0], [0, 10]],
                }
            ],
        )


def test_s3_put_is_conditional_and_retry_reuses_object(settings):
    import base64
    import hashlib

    from botocore.stub import Stubber

    from app.integrations.s3 import S3Client

    storage = S3Client(settings, settings.S3_BUCKETS[0])
    assert storage.client._endpoint.http_session._verify == str(settings.SSL_CERT_FILE)
    assert storage.client.meta.config.s3["addressing_style"] == "path"
    photo = b"original-photo"
    digest = hashlib.sha256(photo).hexdigest()
    head = {"Bucket": settings.S3_BUCKETS[0], "Key": "markings/example.jpg"}
    try:
        with Stubber(storage.client) as stub:
            stub.add_client_error(
                "head_object", service_error_code="404", http_status_code=404, expected_params=head
            )
            stub.add_response(
                "put_object",
                {},
                {
                    **head,
                    "Body": photo,
                    "ContentType": "image/jpeg",
                    "ContentLength": len(photo),
                    "Metadata": {"sha256": digest},
                    "IfNoneMatch": "*",
                    "ContentMD5": base64.b64encode(
                        hashlib.md5(photo, usedforsecurity=False).digest()
                    ).decode(),
                },
            )
            stub.add_response(
                "head_object", {"ContentLength": len(photo), "Metadata": {"sha256": digest}}, head
            )
            storage.put_photo(head["Key"], photo, "image/jpeg")
            storage.put_photo(head["Key"], photo, "image/jpeg")
            stub.assert_no_pending_responses()
    finally:
        storage.close()


def test_s3_existing_different_object_is_not_overwritten(settings):
    from botocore.stub import Stubber

    from app.integrations.s3 import S3Client

    storage = S3Client(settings, settings.S3_BUCKETS[0])
    try:
        with Stubber(storage.client) as stub:
            stub.add_response(
                "head_object",
                {"ContentLength": 4, "Metadata": {"sha256": "other"}},
                {"Bucket": settings.S3_BUCKETS[0], "Key": "photo.jpg"},
            )
            with pytest.raises(ApiError) as error:
                storage.put_photo("photo.jpg", b"data", "image/jpeg")
            assert error.value.code == "STORAGE_UNAVAILABLE"
            stub.assert_no_pending_responses()
    finally:
        storage.close()


@pytest.mark.parametrize("corrupt,limit", [(False, 100), (True, 100), (False, 1)])
def test_s3_download_checks_hash_size_and_closes_body(settings, corrupt, limit):
    import hashlib
    from io import BytesIO

    from botocore.response import StreamingBody
    from botocore.stub import Stubber

    from app.integrations.s3 import S3Client

    storage = S3Client(settings, settings.S3_BUCKETS[0])
    data = b"photo"
    raw = BytesIO(data)
    response = {"ContentLength": len(data), "Body": StreamingBody(raw, len(data))}
    expected_hash = hashlib.sha256(b"wrong" if corrupt else data).digest()
    try:
        with Stubber(storage.client) as stub:
            stub.add_response(
                "get_object", response, {"Bucket": settings.S3_BUCKETS[0], "Key": "photo.jpg"}
            )
            if corrupt or limit < len(data):
                with pytest.raises(ApiError) as error:
                    storage.download_photo("photo.jpg", BytesIO(), expected_hash, limit)
                assert error.value.code == (
                    "EXPORT_TOO_LARGE" if limit < len(data) else "STORAGE_UNAVAILABLE"
                )
            else:
                destination = BytesIO()
                assert storage.download_photo(
                    "photo.jpg", destination, expected_hash, limit
                ) == len(data)
                assert destination.getvalue() == data
            assert raw.closed
    finally:
        storage.close()


def test_s3_tls_accepts_configured_ca_and_rejects_untrusted_ca(settings, tmp_path):
    import hashlib
    import os
    import shutil
    import ssl
    import subprocess
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from pathlib import Path
    from threading import Thread

    from app.integrations.s3 import S3Client

    script = Path(__file__).resolve().parents[2] / "dev/mocks/ldap/generate-certs.sh"
    certificates = tmp_path / "ldap"
    bash = "bash"
    if os.name == "nt" and (git := shutil.which("git")):
        git_bash = Path(git).parents[1] / "bin/bash.exe"
        if git_bash.exists():
            bash = str(git_bash)
    subprocess.run(
        [bash, script.as_posix(), certificates.as_posix()],
        env={**os.environ, "MSYS2_ARG_CONV_EXCL": "/CN="},
        check=True,
    )
    s3_certificates = tmp_path / "s3"
    data = b"photo"

    class Handler(BaseHTTPRequestHandler):
        def do_HEAD(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("x-amz-meta-sha256", hashlib.sha256(data).hexdigest())
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(s3_certificates / "public.crt", s3_certificates / "private.key")
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    trusted_ca = settings.SSL_CERT_FILE
    settings.S3_ENDPOINT = f"https://127.0.0.1:{server.server_port}"
    settings.S3_MAX_ATTEMPTS = 1
    try:
        settings.SSL_CERT_FILE = certificates / "ca.crt"
        storage = S3Client(settings, settings.S3_BUCKETS[0])
        try:
            storage.put_photo("test.jpg", data, "image/jpeg")
        finally:
            storage.close()
        settings.SSL_CERT_FILE = trusted_ca
        storage = S3Client(settings, settings.S3_BUCKETS[0])
        try:
            with pytest.raises(ApiError) as error:
                storage.put_photo("test.jpg", data, "image/jpeg")
            assert error.value.code == "STORAGE_UNAVAILABLE"
        finally:
            storage.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_postgres_concurrent_confirm_creates_one_sample(pending_confirmation, storage):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    saving, recognition, identifier, user_id, body = pending_confirmation
    barrier = Barrier(2)

    def confirm():
        barrier.wait(timeout=5)
        return saving.confirm(identifier, user_id, body)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: confirm(), range(2)))
    assert sorted(created for result, created in results) == [False, True]
    assert results[0][0] == results[1][0]
    assert len(storage.put_calls) == 1
    assert recognition.contexts == {}


def test_postgres_uncertain_commit_is_not_compensated_by_deleting_photo(
    pending_confirmation, db_session_factory, storage
):
    from contextlib import contextmanager

    from sqlalchemy.exc import OperationalError

    from app.db.models import MarkingPhoto
    from app.services.saving import SavingService

    saving, recognition, identifier, user_id, body = pending_confirmation

    class UncertainCommit:
        @contextmanager
        def begin(self):
            with db_session_factory.begin() as session:
                yield session
            # Сервер уже выполнил commit, но клиент потерял его ответ.
            raise OperationalError("COMMIT", {}, Exception("lost-commit-response"))

    uncertain = SavingService(UncertainCommit(), storage, recognition)
    with pytest.raises(OperationalError):
        uncertain.confirm(identifier, user_id, body)
    assert len(storage.objects) == 1
    assert recognition.get_context(identifier, user_id)
    with db_session_factory() as session:
        assert session.get(MarkingPhoto, identifier) is not None
    result, created = saving.confirm(identifier, user_id, body)
    assert result.photo_id == identifier
    assert not created
    assert len(storage.put_calls) == 1
    assert recognition.contexts == {}
