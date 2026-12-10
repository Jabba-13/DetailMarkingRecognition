"""Снимки и результаты распознавания в PostgreSQL."""

from collections.abc import Sequence
from typing import TypedDict
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.db.models import DetectedField, MarkingPhoto, VerifiedField


Polygon = list[list[float]]


class DetectedFieldData(TypedDict):
    field_class_id: int
    suggested_text: str | None
    polygon: Polygon


class VerifiedFieldData(TypedDict):
    field_class_id: int
    confirmed_text: str
    polygon: Polygon


class RecognitionRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def save_confirmed(
        self,
        *,
        photo_id: UUID,
        user_id: int,
        s3_key: str,
        image_hash: bytes,
        detected_fields: Sequence[DetectedFieldData],
        verified_fields: Sequence[VerifiedFieldData],
    ) -> bool:
        if not verified_fields:
            raise ValueError("Нужно хотя бы одно подтверждённое поле.")

        insert_photo = (
            insert(MarkingPhoto)
            .values(
                id=photo_id,
                uploaded_by_user_id=user_id,
                s3_key=s3_key,
                image_hash=image_hash,
            )
            .on_conflict_do_nothing(index_elements=[MarkingPhoto.id])
            .returning(MarkingPhoto.id)
        )
        if self.db.scalar(insert_photo) is None:
            return False

        self.db.add_all(
            DetectedField(
                marking_photo_id=photo_id,
                field_class_id=field["field_class_id"],
                suggested_text=field["suggested_text"],
                polygon=field["polygon"],
            )
            for field in detected_fields
        )
        self.db.add_all(
            VerifiedField(
                marking_photo_id=photo_id,
                field_class_id=field["field_class_id"],
                confirmed_text=field["confirmed_text"],
                polygon=field["polygon"],
            )
            for field in verified_fields
        )
        self.db.flush()
        return True

    def get_for_user(self, photo_id: UUID, user_id: int) -> MarkingPhoto | None:
        query = select(MarkingPhoto).where(
            MarkingPhoto.id == photo_id,
            MarkingPhoto.uploaded_by_user_id == user_id,
        )
        return self.db.scalar(query)

    def list_training_samples(
        self, *, after_id: UUID | None = None, limit: int = 100
    ) -> list[MarkingPhoto]:
        query = (
            select(MarkingPhoto)
            .where(MarkingPhoto.verified_fields.any())
            .options(
                selectinload(MarkingPhoto.detected_fields),
                selectinload(MarkingPhoto.verified_fields),
            )
            .order_by(MarkingPhoto.id)
            .limit(limit)
        )
        if after_id is not None:
            query = query.where(MarkingPhoto.id > after_id)

        return list(self.db.scalars(query))
