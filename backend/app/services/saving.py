"""Подтверждение: неизменяемая фотография в S3, оба набора полей в одной транзакции."""

import hashlib
import json
import logging
from collections import Counter
from uuid import UUID

from sqlalchemy.exc import InterfaceError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.exceptions import ApiError
from app.db.models import DetectedField, VerifiedField
from app.integrations.s3 import S3Client
from app.repositories.field_class import FieldClassRepository
from app.repositories.recognition import RecognitionRepository
from app.schemas.recognition import ConfirmRecognition, SavedRecognition
from app.services.recognition import RecognitionService

logger = logging.getLogger(__name__)


def field_values(fields) -> Counter:
    """Порядок полей в запросе не меняет смысл повторного подтверждения."""
    return Counter(
        json.dumps(
            {
                "field_class_id": field.field_class_id,
                "confirmed_text": field.confirmed_text,
                "polygon": field.polygon,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        for field in fields
    )


class SavingService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        storage: S3Client,
        recognition: RecognitionService,
    ):
        self.session_factory = session_factory
        self.storage = storage
        self.recognition = recognition

    def confirm(
        self, recognition_id: UUID, user_id: int, body: ConfirmRecognition
    ) -> tuple[SavedRecognition, bool]:
        try:
            with self.session_factory.begin() as session:
                repository = RecognitionRepository(session)
                repository.lock_photo(recognition_id)
                existing = repository.get_by_id(recognition_id, user_id)
                if existing is not None:
                    if field_values(existing.verified_fields) != field_values(body.verified_fields):
                        raise ApiError(
                            409,
                            "RESULT_ALREADY_CONFIRMED",
                            "Результат уже сохранён с другими значениями",
                        )
                    # После неопределённого результата прежнего commit контекст
                    # мог остаться; запись БД уже доказывает успешное сохранение.
                    self.recognition.remove_context(recognition_id, user_id)
                    return SavedRecognition(
                        recognition_id=existing.id,
                        photo_id=existing.id,
                        created_at=existing.created_at,
                    ), False

                context = self.recognition.get_context(recognition_id, user_id)
                size = context.result.image
                for field in body.verified_fields:
                    if any(x > size.width or y > size.height for x, y in field.polygon):
                        raise ApiError(
                            422, "VALIDATION_ERROR", "Полигон выходит за границы фотографии"
                        )
                class_ids = {field.field_class_id for field in body.verified_fields}
                class_ids.update(field.field_class_id for field in context.result.detected_fields)
                known = FieldClassRepository(session).get_by_ids(tuple(class_ids))
                if class_ids != {field.id for field in known}:
                    raise ApiError(422, "VALIDATION_ERROR", "Указан несуществующий класс поля")

                digest = hashlib.sha256(context.photo).digest()
                if context.photo.startswith(b"\x89PNG\r\n\x1a\n"):
                    extension, content_type = ".png", "image/png"
                elif context.photo.startswith(b"\xff\xd8"):
                    extension, content_type = ".jpg", "image/jpeg"
                else:
                    raise ApiError(
                        415, "UNSUPPORTED_IMAGE", "Не удалось определить формат фотографии"
                    )
                key = f"markings/{recognition_id}{extension}"
                self.storage.put_photo(key, context.photo, content_type)
                photo = repository.create(
                    photo_id=recognition_id,
                    user_id=user_id,
                    s3_key=key,
                    image_hash=digest,
                    detected_fields=[
                        DetectedField(**field.model_dump(mode="json"))
                        for field in context.result.detected_fields
                    ],
                    verified_fields=[
                        VerifiedField(**field.model_dump(mode="json"))
                        for field in body.verified_fields
                    ],
                )
                result = SavedRecognition(
                    recognition_id=photo.id, photo_id=photo.id, created_at=photo.created_at
                )
            # Контекст нельзя удалять внутри транзакции: commit тоже может упасть.
            self.recognition.remove_context(recognition_id, user_id)
            return result, True
        except (OperationalError, InterfaceError):
            raise
        except SQLAlchemyError as error:
            logger.error("Saving failed: %s", type(error).__name__)
            raise ApiError(500, "SAVE_FAILED", "Не удалось сохранить результат") from error
