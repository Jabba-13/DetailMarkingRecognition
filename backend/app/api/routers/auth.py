"""Вход, обновление токенов и выход мобильного клиента."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.api.dependencies import get_auth_service, require_allowed_network
from app.schemas.auth import Login, LoginResult, LogoutResult, RefreshRequest, TokenPair
from app.services.auth import AuthService

router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(require_allowed_network)])


@router.post("/login", response_model=LoginResult)
def login(body: Login, response: Response, auth: Annotated[AuthService, Depends(get_auth_service)]):
    response.headers["Cache-Control"] = "no-store"
    return auth.login(body.username, body.password.get_secret_value())


@router.post("/refresh", response_model=TokenPair)
def refresh(
    body: RefreshRequest,
    response: Response,
    auth: Annotated[AuthService, Depends(get_auth_service)],
):
    response.headers["Cache-Control"] = "no-store"
    token = body.refresh_token.get_secret_value() if body.refresh_token is not None else None
    return auth.refresh(token)


@router.post("/logout", response_model=LogoutResult)
def logout(body: RefreshRequest, auth: Annotated[AuthService, Depends(get_auth_service)]):
    token = body.refresh_token.get_secret_value() if body.refresh_token is not None else None
    auth.logout(token)
    return LogoutResult()
