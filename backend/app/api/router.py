"""Регистрация роутеров API."""

from fastapi import APIRouter

from app.api.routers.auth import router as auth_router
from app.schemas.error import ErrorResponse

router = APIRouter(
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 422, 429, 500, 503)}
)
router.include_router(auth_router)
