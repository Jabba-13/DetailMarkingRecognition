"""Точка входа FastAPI."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.api.router import router
from app.api.routers.recognitions import RecognitionBodyLimit
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.cv.pipeline import RecognitionPipeline
from app.db.session import SessionFactory, engine
from app.integrations.s3 import S3Client
from app.services.auth import AuthService
from app.services.recognition import RecognitionService
from app.services.saving import SavingService
from scripts.export_dataset import DatasetExporter


def create_app(session_factory: sessionmaker[Session] | None = None) -> FastAPI:

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        recognition = None
        storage = None
        try:
            if session_factory is None:
                with engine.connect() as connection:
                    connection.execute(text("SELECT 1"))
            factory = session_factory if session_factory is not None else SessionFactory
            app.state.auth = AuthService(settings, factory)
            recognition = RecognitionService(settings, factory, RecognitionPipeline(settings))
            app.state.recognition = recognition
            storage = S3Client(settings, settings.S3_BUCKETS[0])
            app.state.storage = storage
            app.state.saving = SavingService(factory, storage, recognition)
            app.state.exporter = DatasetExporter(settings, factory, storage)
            await recognition.start()
            yield
        finally:
            if recognition is not None:
                await recognition.close()
            if storage is not None:
                storage.close()
            if session_factory is None:
                engine.dispose()

    application = FastAPI(title="Detail Marking Recognition", version="0.1.0", lifespan=lifespan)
    register_exception_handlers(application)
    application.add_middleware(RecognitionBodyLimit, max_image_bytes=settings.MAX_IMAGE_BYTES)
    application.include_router(router, prefix="/api")

    @application.get("/health", include_in_schema=False)
    def health():
        # Liveness для Docker; не подменяет проверку подключения репозитория БД.
        return {"status": "ok"}

    return application


app = create_app()
