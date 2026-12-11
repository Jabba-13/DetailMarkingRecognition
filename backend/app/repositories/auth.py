"""Auth Repository: данные refresh-токенов и сессий."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import RefreshToken, User


@dataclass(frozen=True)
class AuthUser:
    id: int
    ad_login: str


@dataclass(frozen=True)
class RefreshTokenRecord:
    id: int
    user_id: int
    session_id: int
    token_hash: str
    issued_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None


class RepositoryUnavailable(Exception):
    """Адаптер репозитория не может обратиться к PostgreSQL."""


class AuthRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_or_create_user(self, ad_login: str) -> AuthUser:
        # Уникальный логин и ON CONFLICT защищают от одновременного первого входа.
        self.session.execute(
            insert(User)
            .values(ad_login=ad_login)
            .on_conflict_do_nothing(index_elements=[User.ad_login])
        )
        user = self.session.scalars(select(User).where(User.ad_login == ad_login)).one()
        return AuthUser(user.id, user.ad_login)

    def get_user(self, user_id: int) -> AuthUser | None:
        user = self.session.get(User, user_id)
        return AuthUser(user.id, user.ad_login) if user is not None else None

    def create_session(
        self, user_id: int, token_hash: str, issued_at: datetime, expires_at: datetime
    ) -> int:
        """ID первого refresh становится ID сессии; отдельная таблица не нужна."""
        session_id = self.session.scalar(
            select(func.nextval(func.pg_get_serial_sequence("refresh_token", "id")))
        )
        self.session.add(
            RefreshToken(
                id=session_id,
                user_id=user_id,
                session_id=session_id,
                token_hash=token_hash,
                issued_at=issued_at,
                expires_at=expires_at,
            )
        )
        self.session.flush()
        return session_id

    def get_refresh_token(self, token_hash: str) -> RefreshTokenRecord | None:
        """Перечитать данные из БД, включая отозванные токены для logout."""
        # Читаем столбцы напрямую: после ожидания блокировки ORM-кеш не нужен.
        record = (
            self.session.execute(
                select(RefreshToken.__table__).where(RefreshToken.token_hash == token_hash)
            )
            .mappings()
            .one_or_none()
        )
        return RefreshTokenRecord(**record) if record is not None else None

    def lock_session(self, session_id: int) -> None:
        """Блокировка общей сессии действует до commit или rollback."""
        self.session.execute(select(func.pg_advisory_xact_lock(session_id)))

    def revoke_refresh_token(self, token_id: int, revoked_at: datetime) -> None:
        self.session.execute(
            update(RefreshToken)
            .where(RefreshToken.id == token_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=revoked_at)
        )

    def add_refresh_token(
        self,
        user_id: int,
        session_id: int,
        token_hash: str,
        issued_at: datetime,
        expires_at: datetime,
    ) -> None:
        self.session.add(
            RefreshToken(
                user_id=user_id,
                session_id=session_id,
                token_hash=token_hash,
                issued_at=issued_at,
                expires_at=expires_at,
            )
        )
        self.session.flush()

    def revoke_session(self, session_id: int, revoked_at: datetime) -> None:
        self.session.execute(
            update(RefreshToken)
            .where(RefreshToken.session_id == session_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=revoked_at)
        )
