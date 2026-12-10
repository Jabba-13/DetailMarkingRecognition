"""Проверка access JWT и непрозрачных refresh-токенов.

Access JWT содержит sub (пользователь), sid (сессия), type=access, iat и exp.
Refresh — случайная строка без claims; в БД хранятся только её SHA-256-хеш,
связь с пользователем и сессией, срок действия и отметка отзыва.
"""

import hashlib
import hmac
import re
import secrets
from datetime import UTC, datetime
from typing import Any

import jwt

from app.core.exceptions import ApiError

_REFRESH_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")
_TOKEN_HASH_PATTERN = re.compile(r"[0-9a-f]{64}")


def create_access_token(
    user_id: int,
    ad_login: str,
    session_id: int,
    secret_key: str,
    expires_in: int,
    issued_at: datetime,
) -> str:
    """Создать access JWT для пользователя, уже проверенного через AD."""
    issued_timestamp = int(issued_at.timestamp())
    return jwt.encode(
        {
            "sub": str(user_id),
            "sid": str(session_id),
            "ad_login": ad_login,
            "type": "access",
            "iat": issued_timestamp,
            "exp": issued_timestamp + expires_in,
        },
        secret_key,
        algorithm="HS256",
    )


def verify_access_token(token: str | None, secret_key: str) -> dict[str, Any]:
    """Проверить access JWT и вернуть claims; при неверном токене — HTTP 401.

    secret_key передаётся из настроек приложения, алгоритм фиксирован: HS256.
    sub и sid представлены строками, iat и exp — целыми секундами Unix.
    Отзыв refresh-токена не отменяет access JWT до истечения его срока.
    """
    if not isinstance(secret_key, str) or not secret_key.strip():
        raise ValueError("Не задан секрет подписи токенов")

    unauthorized = ApiError(
        401,
        "INVALID_ACCESS_TOKEN",
        "Недействительный access-токен",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not isinstance(token, str) or not token:
        raise unauthorized

    try:
        payload = jwt.decode(
            token,
            secret_key,
            algorithms=["HS256"],
            options={"require": ["sub", "sid", "type", "iat", "exp"]},
        )
    except jwt.ExpiredSignatureError as error:
        raise ApiError(
            401,
            "ACCESS_TOKEN_EXPIRED",
            "Срок действия access-токена истёк",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    except (jwt.InvalidTokenError, TypeError, ValueError, OverflowError) as error:
        raise unauthorized from error

    # require проверяет наличие claims; типы и смысл полей проверяем отдельно.
    if payload["type"] != "access":
        raise unauthorized
    for claim in ("sub", "sid"):
        if not isinstance(payload[claim], str) or not payload[claim].strip():
            raise unauthorized
    if type(payload["iat"]) is not int or type(payload["exp"]) is not int:
        raise unauthorized
    if payload["exp"] <= payload["iat"]:
        raise unauthorized

    return payload


def generate_refresh_token() -> str:
    """Создать URL-safe refresh-токен из 32 случайных байт (256 бит).

    Открытое значение передаётся клиенту; в БД записывается hash_refresh_token().
    """
    return secrets.token_urlsafe(32)


def _invalid_refresh_token() -> ApiError:
    return ApiError(
        401,
        "INVALID_REFRESH_TOKEN",
        "Недействительный или просроченный refresh-токен",
    )


def hash_refresh_token(token: str | None) -> str:
    """Получить SHA-256-хеш для записи в БД или поиска токена в репозитории.

    Принимает формат generate_refresh_token(): 43 символа URL-safe base64.
    Наличие хеша ещё не означает, что токен существует, действует или не отозван.
    """
    if not isinstance(token, str) or _REFRESH_TOKEN_PATTERN.fullmatch(token) is None:
        raise _invalid_refresh_token()
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def verify_refresh_token(
    token: str | None,
    *,
    token_hash: str | None,
    expires_at: datetime | None,
    revoked_at: datetime | None,
    now: datetime | None = None,
) -> None:
    """Проверить opaque-токен по доверенным данным записи из PostgreSQL.

    Auth Service ищет запись по hash_refresh_token(token) и передаёт поля
    найденной записи сюда. Для отсутствующей записи token_hash/expires_at=None.
    Даты должны содержать часовой пояс (TIMESTAMP WITH TIME ZONE).

    При успехе возвращает None, при отказе — HTTP 401. Функция не обращается
    к БД и не отзывает токен. Проверка и ротация должны выполняться сервисом
    в одной транзакции с блокировкой записи, чтобы исключить повторную выдачу.
    """
    supplied_hash = hash_refresh_token(token)
    if (
        not isinstance(token_hash, str)
        or _TOKEN_HASH_PATTERN.fullmatch(token_hash) is None
        or not hmac.compare_digest(supplied_hash, token_hash)
        or expires_at is None
        or revoked_at is not None
    ):
        raise _invalid_refresh_token()

    checked_at = datetime.now(UTC) if now is None else now
    if expires_at.utcoffset() is None or checked_at.utcoffset() is None:
        raise ValueError("Время проверки refresh-токена должно содержать часовой пояс")
    if expires_at <= checked_at:
        raise _invalid_refresh_token()
