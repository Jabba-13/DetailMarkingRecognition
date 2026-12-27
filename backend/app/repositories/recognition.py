"""Recognition Repository: снимки и результаты распознавания."""

from collections.abc import Iterator, Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, load_only, selectinload

from app.db.models import DetectedField, MarkingPhoto, VerifiedField


class RecognitionRepository:
    def __init__(self, session: Session):
        self.session = session

    def lock_photo(self, photo_id: UUID) -> None:
        """Сериализовать повторы confirm в PostgreSQL, включая разные процессы."""
        lock_key = int.from_bytes(photo_id.bytes[:8], byteorder="big", signed=True)
        self.session.execute(select(func.pg_advisory_xact_lock(lock_key)))

    def create(
        self,
        photo_id: UUID,
        user_id: int,
        s3_key: str,
        image_hash: bytes,
        detected_fields: Sequence[DetectedField],
        verified_fields: Sequence[VerifiedField],
    ) -> MarkingPhoto:
        """Сохранить проверенные сервисом данные; commit выполняет сервис."""
        photo = MarkingPhoto(
            id=photo_id,
            uploaded_by_user_id=user_id,
            s3_key=s3_key,
            image_hash=image_hash,
            detected_fields=list(detected_fields),
            verified_fields=list(verified_fields),
        )
        self.session.add(photo)
        self.session.flush()
        return photo

    def get_by_id(self, photo_id: UUID, user_id: int) -> MarkingPhoto | None:
        """Получить снимок пользователя вместе с обоими наборами полей."""
        statement = (
            select(MarkingPhoto)
            .where(MarkingPhoto.id == photo_id, MarkingPhoto.uploaded_by_user_id == user_id)
            .options(
                selectinload(MarkingPhoto.detected_fields).selectinload(DetectedField.field_class),
                selectinload(MarkingPhoto.verified_fields).selectinload(VerifiedField.field_class),
            )
        )
        return self.session.scalar(statement)

    def get_history(self, user_id: int) -> list[tuple[int, MarkingPhoto]]:
        """Нумеровать все подтверждения пользователя, выбрать пять последних."""
        number = func.row_number().over(order_by=(MarkingPhoto.created_at, MarkingPhoto.id))
        statement = (
            select(number, MarkingPhoto)
            .where(
                MarkingPhoto.uploaded_by_user_id == user_id,
                MarkingPhoto.verified_fields.any(),
            )
            .order_by(MarkingPhoto.created_at.desc(), MarkingPhoto.id.desc())
            .limit(5)
            .options(
                load_only(MarkingPhoto.id, MarkingPhoto.created_at),
                selectinload(MarkingPhoto.detected_fields).load_only(
                    DetectedField.id, DetectedField.suggested_text
                ),
            )
        )
        return [(index, photo) for index, photo in self.session.execute(statement)]

    def iter_for_export(
        self,
        date_from: datetime | None = None,
        date_until: datetime | None = None,
        user_id: int | None = None,
    ) -> Iterator[MarkingPhoto]:
        """Читать подтверждённые образцы порциями для серверной выгрузки."""
        statement = (
            select(MarkingPhoto)
            .where(MarkingPhoto.verified_fields.any())
            .options(
                selectinload(MarkingPhoto.detected_fields).selectinload(DetectedField.field_class),
                selectinload(MarkingPhoto.verified_fields).selectinload(VerifiedField.field_class),
            )
            .order_by(MarkingPhoto.created_at, MarkingPhoto.id)
            .execution_options(yield_per=100)
        )
        if date_from is not None:
            statement = statement.where(MarkingPhoto.created_at >= date_from)
        if date_until is not None:
            statement = statement.where(MarkingPhoto.created_at < date_until)
        if user_id is not None:
            statement = statement.where(MarkingPhoto.uploaded_by_user_id == user_id)
        yield from self.session.scalars(statement)
