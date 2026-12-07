"""Хеш refresh-токена и сведения о сессии."""

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Text, func
from sqlalchemy.orm import mapped_column, relationship

from app.db.base import Base


class RefreshToken(Base):
    __tablename__ = "refresh_token"
    __table_args__ = (
        CheckConstraint("expires_at > issued_at", name="ck_refresh_token_expires_at"),
        CheckConstraint("revoked_at >= issued_at", name="ck_refresh_token_revoked_at"),
    )

    id = mapped_column(BigInteger, primary_key=True)
    user_id = mapped_column(
        BigInteger, ForeignKey("user.id", ondelete="CASCADE"), nullable=False
    )
    token_hash = mapped_column(Text, nullable=False, unique=True)
    session_id = mapped_column(BigInteger, nullable=False)
    issued_at = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at = mapped_column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="refresh_tokens")
