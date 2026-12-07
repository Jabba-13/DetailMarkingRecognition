"""Ссылка на корпоративную учётную запись AD."""

from sqlalchemy import BigInteger, String
from sqlalchemy.orm import mapped_column, relationship

from app.db.base import Base


class User(Base):
    __tablename__ = "user"

    id = mapped_column(BigInteger, primary_key=True)
    ad_login = mapped_column(String(255), nullable=False, unique=True)

    # PostgreSQL применяет ON DELETE из внешних ключей.
    refresh_tokens = relationship(
        "RefreshToken", back_populates="user", passive_deletes="all"
    )
    uploaded_photos = relationship(
        "MarkingPhoto", back_populates="uploaded_by", passive_deletes="all"
    )
