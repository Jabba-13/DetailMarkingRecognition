"""Единый ответ для ошибок приложения, проверки запроса и недоступности БД."""

import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.repositories.auth import RepositoryUnavailable
from app.schemas.error import ErrorDetail, ErrorResponse

logger = logging.getLogger(__name__)


class ApiError(HTTPException):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        details: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ):
        super().__init__(status_code, message, headers)
        self.code = code
        self.details = details or []


def error_response(status_code, code, message, *, details=None, headers=None):
    body = ErrorResponse(error=ErrorDetail(code=code, message=message, details=details or []))
    return JSONResponse(status_code=status_code, content=body.model_dump(), headers=headers)


async def http_error_handler(request: Request, error: StarletteHTTPException):
    if isinstance(error, ApiError):
        return error_response(
            error.status_code,
            error.code,
            error.detail,
            details=error.details,
            headers=error.headers,
        )
    codes = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
    return error_response(
        error.status_code,
        codes.get(error.status_code, "HTTP_ERROR"),
        str(error.detail),
        headers=error.headers,
    )


async def validation_error_handler(request: Request, error: RequestValidationError):
    # input и ctx исключены: они могут содержать пароль или refresh-токен.
    details = [{"field": list(item["loc"]), "reason": item["msg"]} for item in error.errors()]
    if any(item["type"] == "json_invalid" for item in error.errors()):
        return error_response(400, "INVALID_REQUEST", "Некорректный запрос", details=details)
    return error_response(422, "VALIDATION_ERROR", "Проверьте переданные данные", details=details)


async def database_error_handler(request: Request, error: Exception):
    logger.error("Database unavailable: %s", type(error).__name__)
    return error_response(503, "DB_UNAVAILABLE", "База данных недоступна")


async def unexpected_error_handler(request: Request, error: Exception):
    logger.error("Unhandled API error: %s %s", request.method, type(error).__name__)
    return error_response(500, "INTERNAL_ERROR", "Внутренняя ошибка сервера")


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, http_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    for error_type in (RepositoryUnavailable, InterfaceError, OperationalError):
        app.add_exception_handler(error_type, database_error_handler)
    app.add_exception_handler(Exception, unexpected_error_handler)
