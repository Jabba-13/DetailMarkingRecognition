"""Операция распознавания и связь со снимком."""

from sqlalchemy import BigInteger, DateTime, ForeignKey, Uuid, func
from sqlalchemy.orm import mapped_column, relationship

from app.db.base import Base


class Recognition(Base):
    __tablename__ = "recognition"

    # При подтверждении используется UUID операции распознавания.
    id = mapped_column(Uuid, primary_key=True)
    scan_id = mapped_column(
        BigInteger,
        ForeignKey("marking_photo.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    created_at = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    photo = relationship("MarkingPhoto", back_populates="recognition")
    detected_fields = relationship(
        "DetectedField", back_populates="recognition", passive_deletes="all"
    )
    verified_fields = relationship(
        "VerifiedField", back_populates="recognition", passive_deletes="all"
    )
