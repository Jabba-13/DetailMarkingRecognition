"""Фотография: ключ S3, контрольная сумма и автор."""

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Text, Uuid, func
from sqlalchemy.dialects.postgresql import BYTEA
from sqlalchemy.orm import mapped_column, relationship

from app.db.base import Base


class MarkingPhoto(Base):
    __tablename__ = "marking_photo"
    __table_args__ = (
        CheckConstraint(
            "octet_length(image_hash) = 32", name="ck_marking_photo_image_hash"
        ),
    )

    # При подтверждении используется UUID снимка, ранее выданный как photo_id.
    id = mapped_column(Uuid, primary_key=True)
    uploaded_by_user_id = mapped_column(
        BigInteger, ForeignKey("user.id", ondelete="RESTRICT"), nullable=False
    )
    s3_key = mapped_column(Text, nullable=False)
    image_hash = mapped_column(BYTEA, nullable=False)
    created_at = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    uploaded_by = relationship("User", back_populates="uploaded_photos")
    detected_fields = relationship(
        "DetectedField", back_populates="photo", passive_deletes="all"
    )
    verified_fields = relationship(
        "VerifiedField", back_populates="photo", passive_deletes="all"
    )
