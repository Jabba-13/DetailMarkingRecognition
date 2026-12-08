"""Неизменённые текст, класс и полигон, предложенные системой."""

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import mapped_column, relationship

from app.db.base import Base


class DetectedField(Base):
    __tablename__ = "detected_field"
    __table_args__ = (
        CheckConstraint(
            "jsonb_typeof(polygon) = 'array'", name="ck_detected_field_polygon"
        ),
    )

    id = mapped_column(BigInteger, primary_key=True)
    marking_photo_id = mapped_column(
        Uuid, ForeignKey("marking_photo.id", ondelete="CASCADE"), nullable=False
    )
    field_class_id = mapped_column(
        BigInteger, ForeignKey("field_class.id", ondelete="RESTRICT"), nullable=False
    )
    suggested_text = mapped_column(Text, nullable=True)
    polygon = mapped_column(JSONB, nullable=False)

    photo = relationship("MarkingPhoto", back_populates="detected_fields")
    field_class = relationship("FieldClass", back_populates="detected_fields")
