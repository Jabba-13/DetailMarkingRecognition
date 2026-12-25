"""Вход, обновление токенов и выход мобильного клиента."""

from fastapi import APIRouter, Request, Response
from app.schemas.auth import Login, LoginResult, LogoutResult, RefreshRequest, TokenPair


router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=LoginResult)
def login(body: Login, request: Request, response: Response):
    auth = request.app.state.auth
    response.headers["Cache-Control"] = "no-store"
    return auth.login(body.username, body.password.get_secret_value(), body.device_id)


@router.post("/refresh", response_model=TokenPair)
def refresh(body: RefreshRequest, request: Request, response: Response):
    auth = request.app.state.auth
    response.headers["Cache-Control"] = "no-store"
    token = body.refresh_token.get_secret_value() if body.refresh_token is not None else None
    return auth.refresh(token)


@router.post("/logout", response_model=LogoutResult)
def logout(body: RefreshRequest, request: Request):
    auth = request.app.state.auth
    token = body.refresh_token.get_secret_value() if body.refresh_token is not None else None
    auth.logout(token)
    return LogoutResult()