"""Регистрация роутеров API."""

from fastapi import APIRouter

from app.api.routers.auth import router as auth_router
from app.api.routers.field_classes import router as field_classes_router
from app.api.routers.recognitions import export_router
from app.api.routers.recognitions import router as recognitions_router
from app.schemas.error import ErrorResponse

responses = dict()
for code in (400, 401, 403, 404, 409, 413, 415, 422, 429, 500, 503, 504):
    responses[code] = {"model": ErrorResponse}

router = APIRouter(responses=responses)
router.include_router(auth_router)
router.include_router(field_classes_router)
router.include_router(recognitions_router)
router.include_router(export_router)
