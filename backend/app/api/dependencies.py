"""Общие проверки перед выполнением защищённых методов API."""

from ipaddress import ip_address, ip_network
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError

from app.core.config import settings
from app.core.exceptions import ApiError
from app.core.security import verify_access_token
from app.schemas.auth import CurrentUser
from app.services.auth import AuthService

bearer = HTTPBearer(auto_error=False)


def get_auth_service(request: Request) -> AuthService:
    auth = request.app.state.auth
    if auth is None:
        raise ApiError(503, "DB_UNAVAILABLE", "Репозиторий авторизации не подключён")
    return auth


def require_allowed_network(request: Request) -> None:
    """Проверить адрес соединения; произвольному X-Forwarded-For не доверяем."""
    try:
        address = ip_address(request.client.host) if request.client else None
        if address is not None and address.version == 6 and address.ipv4_mapped:
            address = address.ipv4_mapped
    except ValueError:
        address = None
    if address is None or not any(
        address in ip_network(network, strict=False)
        for network in settings.ALLOWED_NETWORKS.split(",")
    ):
        raise ApiError(403, "NETWORK_NOT_ALLOWED", "Подключение из неразрешённой сети")


def current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> CurrentUser:
    """Проверить сеть и Bearer-токен перед распознаванием или сохранением."""
    require_allowed_network(request)
    token = credentials.credentials if credentials else None
    data = verify_access_token(token, settings.SECRET_KEY.get_secret_value())
    try:
        return CurrentUser(user_id=data["sub"], ad_login=data["ad_login"])
    except (KeyError, ValidationError) as error:
        raise ApiError(
            401,
            "INVALID_ACCESS_TOKEN",
            "Недействительный access-токен",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
