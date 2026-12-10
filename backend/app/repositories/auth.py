"""Auth Repository: данные refresh-токенов и сессий."""

# Только контракт для реализации разработчиком БД. Здесь нет моделей и SQL.
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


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


class AuthRepository(Protocol):
    def transaction(self):
        """Вернуть контекст транзакции: with repo.transaction() as repository.

        Внутри контекста repository предоставляет перечисленные ниже методы.
        При успехе — commit, при исключении — rollback. Чтение после ожидания
        блокировки должно видеть последние данные (READ COMMITTED).
        Сбой подключения адаптер сообщает через RepositoryUnavailable.
        """
        ...

    def get_or_create_user(self, ad_login: str) -> AuthUser: ...
    def get_user(self, user_id: int) -> AuthUser | None: ...
    def create_session(
        self, user_id: int, token_hash: str, issued_at: datetime, expires_at: datetime
    ) -> int:
        """Сохранить первый refresh и вернуть уникальный BIGINT session_id."""
        ...

    def get_refresh_token(self, token_hash: str) -> RefreshTokenRecord | None:
        """Искать также отозванные и истёкшие записи: они нужны для logout."""
        ...

    def lock_session(self, session_id: int) -> None:
        """Сериализовать refresh/logout одной сессии до конца транзакции.

        Например, pg_advisory_xact_lock. После ожидания запись перечитывается.
        """
        ...

    def revoke_refresh_token(self, token_id: int, revoked_at: datetime) -> None: ...
    def add_refresh_token(
        self,
        user_id: int,
        session_id: int,
        token_hash: str,
        issued_at: datetime,
        expires_at: datetime,
    ) -> None: ...
    def revoke_session(self, session_id: int, revoked_at: datetime) -> None: ...
