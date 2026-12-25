"""Вход через AD, выдача токенов, обновление доступа и выход."""

import math
from datetime import UTC, datetime, timedelta
from threading import Lock

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.exceptions import ApiError
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_refresh_token,
    verify_refresh_token,
)
from app.integrations.ldap import authenticate_ldap
from app.repositories.auth import AuthRepository, AuthUser
from app.schemas.auth import LoginResult, TokenPair


def utcnow() -> datetime:
    return datetime.now(UTC)


class LoginAttempts:
    def __init__(self):
        self.failures = 0
        self.blocked_until: datetime | None = None
        self.lock = Lock()


class AuthService:
    def __init__(self, settings: Settings, session_factory: sessionmaker[Session]):
        self.settings = settings
        self.session_factory = session_factory
        self.login_attempts: dict[str, LoginAttempts] = {}
        self.attempts_lock = Lock()

    def create_tokens(
        self, user: AuthUser, session_id: int, refresh_token: str, issued_at: datetime
    ) -> TokenPair:
        return TokenPair(
            access_token=create_access_token(
                user_id=user.id,
                ad_login=user.ad_login,
                session_id=session_id,
                secret_key=self.settings.SECRET_KEY.get_secret_value(),
                expires_in=self.settings.ACCESS_MINUTES * 60,
                issued_at=issued_at,
            ),
            refresh_token=refresh_token,
            expires_in=self.settings.ACCESS_MINUTES * 60,
            refresh_expires_in=self.settings.REFRESH_DAYS * 86400,
        )

    def login(self, username: str, password: str, device_id: str) -> LoginResult:
        username = username.strip().casefold()
        with self.attempts_lock:
            attempts = self.login_attempts.setdefault(device_id, LoginAttempts())

        # Попытки одного устройства идут по очереди, даже если меняется логин.
        with attempts.lock:
            now = utcnow()
            if attempts.blocked_until is not None:
                remaining = (attempts.blocked_until - now).total_seconds()
                if remaining > 0:
                    raise ApiError(
                        429,
                        "LOGIN_RATE_LIMITED",
                        "Слишком много попыток входа с этого устройства. Повторите позже",
                        headers={"Retry-After": str(math.ceil(remaining))},
                    )
                attempts.failures = 0
                attempts.blocked_until = None

            ad_login = authenticate_ldap(self.settings, username, password)
            if ad_login is None:
                attempts.failures += 1
                if attempts.failures >= self.settings.LOGIN_MAX_ATTEMPTS:
                    attempts.blocked_until = utcnow() + timedelta(
                        seconds=self.settings.LOGIN_BLOCK_SECONDS
                    )
                raise ApiError(401, "INVALID_CREDENTIALS", "Неверный логин или пароль")
            attempts.failures = 0

        now = utcnow()
        refresh_token = generate_refresh_token()
        with self.session_factory.begin() as session:
            repository = AuthRepository(session)
            user = repository.get_or_create_user(ad_login)
            session_id = repository.create_session(
                user.id,
                hash_refresh_token(refresh_token),
                now,
                now + timedelta(days=self.settings.REFRESH_DAYS),
            )
            tokens = self.create_tokens(user, session_id, refresh_token, now)
        return LoginResult(**tokens.model_dump(), user_id=user.id, ad_login=user.ad_login)

    def refresh(self, token: str | None) -> TokenPair:
        token_hash = hash_refresh_token(token)
        with self.session_factory.begin() as session:
            repository = AuthRepository(session)
            record = repository.get_refresh_token(token_hash)
            if record is None:
                raise ApiError(401, "INVALID_REFRESH_TOKEN", "Недействительный refresh-токен")

            # Refresh и logout одной сессии не должны менять её одновременно.
            repository.lock_session(record.session_id)
            record = repository.get_refresh_token(token_hash)
            if record is None:
                raise ApiError(401, "INVALID_REFRESH_TOKEN", "Недействительный refresh-токен")

            now = utcnow()
            verify_refresh_token(
                token,
                token_hash=record.token_hash,
                expires_at=record.expires_at,
                revoked_at=record.revoked_at,
                now=now,
            )
            user = repository.get_user(record.user_id)
            if user is None:
                raise ApiError(401, "INVALID_REFRESH_TOKEN", "Недействительный refresh-токен")

            refresh_token = generate_refresh_token()
            repository.revoke_refresh_token(record.id, now)
            repository.add_refresh_token(
                user.id,
                record.session_id,
                hash_refresh_token(refresh_token),
                now,
                now + timedelta(days=self.settings.REFRESH_DAYS),
            )
            tokens = self.create_tokens(user, record.session_id, refresh_token, now)
        return tokens

    def logout(self, token: str | None) -> None:
        try:
            token_hash = hash_refresh_token(token)
        except ApiError:
            return

        with self.session_factory.begin() as session:
            repository = AuthRepository(session)
            record = repository.get_refresh_token(token_hash)
            if record is not None:
                repository.lock_session(record.session_id)
                repository.revoke_session(record.session_id, utcnow())
