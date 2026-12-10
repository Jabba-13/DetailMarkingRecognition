"""Вход через AD, выдача токенов, обновление доступа и выход."""

import logging
import math
import ssl
from datetime import UTC, datetime, timedelta
from threading import Lock

from ldap3 import NONE, SUBTREE, Connection, Server, Tls
from ldap3.core.exceptions import LDAPException
from ldap3.utils.conv import escape_filter_chars

from app.core.config import Settings
from app.core.exceptions import ApiError
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_refresh_token,
    verify_refresh_token,
)
from app.repositories.auth import AuthRepository, AuthUser
from app.schemas.auth import LoginResult, TokenPair

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(UTC)


def ldap_server(settings: Settings) -> Server:
    """LDAPS с проверкой CA и имени сервера из production-настроек."""
    names = [name.strip() for name in settings.LDAP_CERT_NAMES.split(",") if name.strip()]
    tls = Tls(
        validate=ssl.CERT_REQUIRED,
        version=ssl.PROTOCOL_TLS_CLIENT,
        ca_certs_file=str(settings.LDAP_CA_CERT),
        valid_names=names or None,
        sni=settings.LDAP_SERVER,
    )
    return Server(
        settings.LDAP_SERVER,
        port=settings.LDAP_PORT,
        use_ssl=True,
        tls=tls,
        get_info=NONE,
        connect_timeout=settings.LDAP_TIMEOUT_S,
    )


def authenticate_ldap(settings: Settings, username: str, password: str) -> str | None:
    """Вернуть логин AD при верном пароле, None при отказе, 503 при сбое AD."""
    if not username.strip() or not password:
        return None

    service_connection = None
    user_connection = None
    try:
        server = ldap_server(settings)
        service_connection = Connection(
            server,
            user=settings.LDAP_BIND_USER,
            password=settings.LDAP_BIND_PASSWORD.get_secret_value(),
            receive_timeout=settings.LDAP_TIMEOUT_S,
            auto_referrals=False,
            read_only=True,
        )
        if not service_connection.bind():
            logger.warning("AD service bind failed")
            raise ApiError(503, "AD_UNAVAILABLE", "Служба входа AD недоступна")

        # Значение пользователя экранируется, чтобы оно не стало частью LDAP-фильтра.
        login_filter = (
            f"(&(objectClass={settings.LDAP_OBJECT_CLASS})"
            f"({settings.LDAP_USER_ATTR}={escape_filter_chars(username.strip())}))"
        )
        service_connection.search(
            settings.LDAP_SEARCH_BASE,
            login_filter,
            search_scope=SUBTREE,
            attributes=[settings.LDAP_USER_ATTR],
            size_limit=2,
            time_limit=settings.LDAP_TIMEOUT_S,
        )
        if service_connection.result.get("result") != 0:
            logger.warning("AD user search failed")
            raise ApiError(503, "AD_UNAVAILABLE", "Служба входа AD недоступна")

        users = [
            item for item in service_connection.response if item.get("type") == "searchResEntry"
        ]
        if not users:
            return None
        if len(users) != 1:
            raise ApiError(503, "AD_UNAVAILABLE", "Служба входа AD недоступна")

        user = users[0]
        ad_login = user["attributes"].get(settings.LDAP_USER_ATTR)
        if isinstance(ad_login, list):
            ad_login = ad_login[0] if len(ad_login) == 1 else None
        if not user.get("dn") or not isinstance(ad_login, str) or not ad_login.strip():
            raise ApiError(503, "AD_UNAVAILABLE", "Служба входа AD недоступна")

        # Отдельное соединение проверяет именно пароль найденного пользователя.
        user_connection = Connection(
            server,
            user=user["dn"],
            password=password,
            receive_timeout=settings.LDAP_TIMEOUT_S,
            auto_referrals=False,
            read_only=True,
        )
        if not user_connection.bind():
            if user_connection.result.get("result") in (49, 32):
                return None
            raise ApiError(503, "AD_UNAVAILABLE", "Служба входа AD недоступна")
        return ad_login.strip().casefold()
    except (LDAPException, OSError) as error:
        logger.warning("AD connection failed: %s", type(error).__name__)
        raise ApiError(503, "AD_UNAVAILABLE", "Служба входа AD недоступна") from error
    finally:
        for connection in (user_connection, service_connection):
            if connection is not None:
                try:
                    connection.unbind()
                except (LDAPException, OSError):
                    pass


class LoginAttempts:
    def __init__(self):
        self.failures = 0
        self.blocked_until: datetime | None = None
        self.lock = Lock()


class AuthService:
    def __init__(self, settings: Settings, repository: AuthRepository):
        self.settings = settings
        self.repository = repository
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

    def login(self, username: str, password: str) -> LoginResult:
        username = username.strip().casefold()
        with self.attempts_lock:
            attempts = self.login_attempts.setdefault(username, LoginAttempts())

        # Попытки одного логина выполняются по очереди. Другие логины не ждут.
        with attempts.lock:
            now = utcnow()
            if attempts.blocked_until is not None:
                remaining = (attempts.blocked_until - now).total_seconds()
                if remaining > 0:
                    raise ApiError(
                        429,
                        "LOGIN_RATE_LIMITED",
                        "Слишком много попыток входа. Повторите позже",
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
        with self.repository.transaction() as repository:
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
        with self.repository.transaction() as repository:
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

        with self.repository.transaction() as repository:
            record = repository.get_refresh_token(token_hash)
            if record is not None:
                repository.lock_session(record.session_id)
                repository.revoke_session(record.session_id, utcnow())
