"""Фотография: ключ S3, контрольная сумма и автор."""

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Text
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

    id = mapped_column(BigInteger, primary_key=True)
    uploaded_by_user_id = mapped_column(
        BigInteger, ForeignKey("user.id", ondelete="RESTRICT"), nullable=False
    )
    s3_key = mapped_column(Text, nullable=False)
    image_hash = mapped_column(BYTEA, nullable=False)

    uploaded_by = relationship("User", back_populates="uploaded_photos")
    recognition = relationship(
        "Recognition",
        back_populates="photo",
        passive_deletes="all",
        uselist=False,
    )
