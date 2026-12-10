"""Точка входа FastAPI."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.router import router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.repositories.auth import AuthRepository
from app.services.auth import AuthService


def create_app(repository: AuthRepository | None = None) -> FastAPI:
    """Реальный репозиторий подключается здесь после реализации слоя БД."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.auth = AuthService(settings, repository) if repository is not None else None
        yield

    application = FastAPI(title="Detail Marking Recognition", version="0.1.0", lifespan=lifespan)
    register_exception_handlers(application)
    application.include_router(router, prefix="/api")

    @application.get("/health", include_in_schema=False)
    def health():
        # Liveness для Docker; не подменяет проверку подключения репозитория БД.
        return {"status": "ok"}

    return application


app = create_app()
