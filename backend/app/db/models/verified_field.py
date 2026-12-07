"""Подтверждённые текст, класс и полигон поля."""

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import mapped_column, relationship

from app.db.base import Base


class VerifiedField(Base):
    __tablename__ = "verified_field"
    __table_args__ = (
        CheckConstraint(
            "jsonb_typeof(polygon) = 'array'", name="ck_verified_field_polygon"
        ),
    )

    id = mapped_column(BigInteger, primary_key=True)
    recognition_id = mapped_column(
        Uuid, ForeignKey("recognition.id", ondelete="RESTRICT"), nullable=False
    )
    field_class_id = mapped_column(
        BigInteger, ForeignKey("field_class.id", ondelete="RESTRICT"), nullable=False
    )
    confirmed_text = mapped_column(Text, nullable=False)
    polygon = mapped_column(JSONB, nullable=False)

    recognition = relationship("Recognition", back_populates="verified_fields")
    field_class = relationship("FieldClass", back_populates="verified_fields")
