"""Распознавание, временные результаты и история подтверждённых записей."""

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock
from uuid import UUID, uuid4

from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings
from app.core.exceptions import ApiError
from app.cv.pipeline import RecognitionPipeline
from app.repositories.field_class import FieldClassRepository
from app.repositories.recognition import RecognitionRepository
from app.schemas.field_class import FieldClassItem, FieldClassList
from app.schemas.recognition import (
    DetectedField,
    RecognitionHistory,
    RecognitionHistoryItem,
    RecognitionResult,
)

logger = logging.getLogger(__name__)

FIELD_CLASS_NAMES = {"article": "Артикул", "number": "Порядковый номер", "unknown": "Неизвестно"}


@dataclass(frozen=True)
class RecognitionContext:
    user_id: int
    photo: bytes
    result: RecognitionResult


class RecognitionService:
    def __init__(
        self,
        settings: Settings,
        session_factory: sessionmaker[Session],
        pipeline: RecognitionPipeline,
    ):
        self.settings = settings
        self.session_factory = session_factory
        self.pipeline = pipeline
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="recognition")
        self.inference_lock = asyncio.Lock()
        self.context_lock = Lock()
        self.contexts: dict[UUID, RecognitionContext] = {}
        self.context_bytes = 0

    async def start(self) -> None:
        await asyncio.get_running_loop().run_in_executor(self.executor, self.pipeline.load)

    async def close(self) -> None:
        await run_in_threadpool(self.executor.shutdown, wait=True, cancel_futures=True)
        with self.context_lock:
            self.contexts.clear()
            self.context_bytes = 0

    def get_field_classes(self) -> FieldClassList:
        with self.session_factory.begin() as session:
            items = [
                FieldClassItem.model_validate(item)
                for item in FieldClassRepository(session).get_all()
            ]
        names = {item.name: item.id for item in items}
        if not set(FIELD_CLASS_NAMES.values()).issubset(names):
            raise ApiError(503, "FIELD_CLASSES_UNAVAILABLE", "Справочник классов полей не настроен")
        return FieldClassList(items=items, unknown_class_id=names[FIELD_CLASS_NAMES["unknown"]])

    def get_history(self, user_id: int) -> RecognitionHistory:
        items = []
        with self.session_factory.begin() as session:
            for number, photo in RecognitionRepository(session).get_history(user_id):
                # Поля сохраняются в порядке, в котором их вернула модель.
                fields = sorted(photo.detected_fields, key=lambda field: field.id)
                text = "\n".join(
                    field.suggested_text
                    for field in fields
                    if field.suggested_text and field.suggested_text.strip()
                )
                items.append(
                    RecognitionHistoryItem(
                        number=number, created_at=photo.created_at, text=text or None
                    )
                )
        return RecognitionHistory(items=items)

    async def recognize(self, photo: bytes, user_id: int) -> RecognitionResult:
        if len(photo) > self.settings.MAX_IMAGE_BYTES:
            raise ApiError(413, "IMAGE_TOO_LARGE", "Превышен размер фотографии")
        classes = await run_in_threadpool(self.get_field_classes)
        class_ids = {item.name: item.id for item in classes.items}

        # Ожидание очереди не входит в таймаут самого инференса.
        await self.inference_lock.acquire()
        try:
            future = asyncio.get_running_loop().run_in_executor(
                self.executor, self.pipeline.recognize_photo, photo
            )
        except BaseException:
            self.inference_lock.release()
            raise

        def inference_finished(completed):
            self.inference_lock.release()
            # После HTTP-таймаута поток может закончиться исключением.
            if not completed.cancelled():
                completed.exception()

        future.add_done_callback(inference_finished)
        try:
            image, fields = await asyncio.wait_for(
                asyncio.shield(future), timeout=self.settings.RECOGNITION_TIMEOUT_SECONDS
            )
        except TimeoutError as error:
            raise ApiError(504, "RECOGNITION_TIMEOUT", "Превышено время распознавания") from error
        except ApiError:
            raise
        except Exception as error:
            logger.exception("Recognition failed")
            raise ApiError(503, "OCR_UNAVAILABLE", "Модуль распознавания недоступен") from error

        result = RecognitionResult(
            recognition_id=uuid4(),
            expires_at=datetime.now(UTC) + timedelta(seconds=self.settings.RECOGNITION_TTL_SECONDS),
            image=image,
            detected_fields=tuple(
                DetectedField(
                    field_class_id=class_ids[FIELD_CLASS_NAMES[field.detection.field]],
                    suggested_text=field.text,
                    polygon=field.detection.polygon,
                )
                for field in fields
            ),
        )
        with self.context_lock:
            self._remove_expired()
            if (
                len(self.contexts) >= self.settings.RECOGNITION_CACHE_SIZE
                or self.context_bytes + len(photo) > self.settings.RECOGNITION_CACHE_BYTES
            ):
                raise ApiError(503, "OCR_UNAVAILABLE", "Память временных результатов заполнена")
            self.contexts[result.recognition_id] = RecognitionContext(user_id, photo, result)
            self.context_bytes += len(photo)
        return result

    def get_context(self, recognition_id: UUID, user_id: int) -> RecognitionContext:
        """Исходные данные для будущего подтверждения; доступны только владельцу."""
        with self.context_lock:
            self._remove_expired()
            context = self.contexts.get(recognition_id)
            if context is None or context.user_id != user_id:
                raise ApiError(404, "RECOGNITION_NOT_FOUND", "Повторите распознавание фотографии")
            return context

    def _remove_expired(self) -> None:
        now = datetime.now(UTC)
        expired = [key for key, value in self.contexts.items() if value.result.expires_at <= now]
        for key in expired:
            self.context_bytes -= len(self.contexts.pop(key).photo)

    def remove_context(self, recognition_id: UUID, user_id: int) -> None:
        """Освободить память только после успешного commit подтверждения."""
        with self.context_lock:
            context = self.contexts.get(recognition_id)
            if context is not None and context.user_id == user_id:
                self.context_bytes -= len(self.contexts.pop(recognition_id).photo)
