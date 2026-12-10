"""Класс поля маркировки."""

from sqlalchemy import BigInteger, Text
from sqlalchemy.orm import mapped_column, relationship

from app.db.base import Base


class FieldClass(Base):
    __tablename__ = "field_class"

    id = mapped_column(BigInteger, primary_key=True)
    name = mapped_column(Text, nullable=False, unique=True)

    detected_fields = relationship(
        "DetectedField", back_populates="field_class", passive_deletes="all"
    )
    verified_fields = relationship(
        "VerifiedField", back_populates="field_class", passive_deletes="all"
    )
