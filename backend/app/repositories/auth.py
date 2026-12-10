"""Пользователи и сеансы входа в PostgreSQL."""

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import RefreshToken, User


class AuthRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_user(self, user_id: int) -> User | None:
        return self.db.get(User, user_id)

    def get_or_create_user(self, ad_login: str) -> User:
        insert_user = (
            insert(User)
            .values(ad_login=ad_login)
            .on_conflict_do_nothing(index_elements=[User.ad_login])
        )
        self.db.execute(insert_user)

        query = select(User).where(User.ad_login == ad_login)
        return self.db.scalars(query).one()

    def add_refresh_token(
        self, *, user_id: int, session_id: int, token_hash: str, expires_at: datetime
    ) -> RefreshToken:
        token = RefreshToken(
            user_id=user_id,
            session_id=session_id,
            token_hash=token_hash,
            issued_at=func.statement_timestamp(),
            expires_at=expires_at,
        )
        self.db.add(token)
        self.db.flush()
        return token

    def rotate_refresh_token(
        self, *, old_token_hash: str, new_token_hash: str, expires_at: datetime
    ) -> RefreshToken | None:
        find_user = select(RefreshToken.user_id).where(
            RefreshToken.token_hash == old_token_hash
        )
        user_id = self.db.scalar(find_user)
        if user_id is None:
            return None

        self._lock_user(user_id)
        now = func.statement_timestamp()
        revoke_old_token = (
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.token_hash == old_token_hash,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > now,
            )
            .values(revoked_at=now)
            .returning(RefreshToken.session_id)
        )
        session_id = self.db.scalar(revoke_old_token)
        if session_id is None:
            return None

        return self.add_refresh_token(
            user_id=user_id,
            session_id=session_id,
            token_hash=new_token_hash,
            expires_at=expires_at,
        )

    def revoke_session(self, *, user_id: int, session_id: int) -> None:
        self._lock_user(user_id)
        revoke_tokens = (
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.session_id == session_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=func.statement_timestamp())
        )
        self.db.execute(revoke_tokens)

    def _lock_user(self, user_id: int) -> None:
        # Продление и выход для одного пользователя выполняются по очереди.
        query = select(User.id).where(User.id == user_id).with_for_update()
        self.db.scalar(query)
