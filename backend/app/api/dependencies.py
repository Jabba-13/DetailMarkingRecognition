"""Общие проверки перед выполнением защищённых методов API."""

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError

from app.core.config import settings
from app.core.exceptions import ApiError
from app.core.security import verify_access_token
from app.schemas.auth import CurrentUser

bearer = HTTPBearer(auto_error=False)

def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> CurrentUser:
    """Проверить Bearer-токен перед распознаванием или сохранением."""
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
