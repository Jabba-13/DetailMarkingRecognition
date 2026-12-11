"""Одна сборка датасета для API и CLI: подтверждённые записи PostgreSQL и фото S3."""

import argparse
import json
import logging
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import BoundedSemaphore
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.exceptions import ApiError
from app.integrations.s3 import S3Client
from app.repositories.field_class import FieldClassRepository
from app.repositories.recognition import RecognitionRepository
from app.schemas.recognition import ExportDatasetRequest

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ExportArchive:
    path: Path
    sample_count: int


class DatasetExporter:
    def __init__(
        self, settings: Settings, session_factory: sessionmaker[Session], storage: S3Client
    ):
        self.settings = settings
        self.session_factory = session_factory
        self.storage = storage
        self.slot = BoundedSemaphore(1)

    def build(self, period: ExportDatasetRequest, user_id: int | None = None) -> ExportArchive:
        """Сначала собрать и проверить весь ZIP; HTTP не отдаёт частичный датасет."""
        if not self.slot.acquire(blocking=False):
            raise ApiError(
                429, "EXPORT_BUSY", "Другая выгрузка ещё собирается", headers={"Retry-After": "10"}
            )
        path = None
        try:
            zone = ZoneInfo(self.settings.EXPORT_TIMEZONE)
            start = datetime.combine(period.date_from, time.min, tzinfo=zone).astimezone(UTC)
            until = datetime.combine(
                period.date_to + timedelta(days=1), time.min, tzinfo=zone
            ).astimezone(UTC)
            self.settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(
                prefix="dataset-", suffix=".zip", dir=self.settings.DATA_DIR, delete=False
            ) as file:
                path = Path(file.name)
            count, total_bytes = 0, 0
            with (
                self.session_factory.begin() as session,
                ZipFile(path, "w", compression=ZIP_DEFLATED) as archive,
            ):
                classes = [
                    {"id": item.id, "name": item.name}
                    for item in FieldClassRepository(session).get_all()
                ]
                classes_json = json.dumps(classes, ensure_ascii=False).encode("utf-8")
                archive.writestr("field_classes.json", classes_json)
                total_bytes += len(classes_json)
                for photo in RecognitionRepository(session).iter_for_export(start, until, user_id):
                    count += 1
                    if count > self.settings.EXPORT_MAX_SAMPLES:
                        raise ApiError(
                            413,
                            "EXPORT_TOO_LARGE",
                            "Слишком много образцов. Сузьте период выгрузки",
                        )
                    extension = ".png" if photo.s3_key.lower().endswith(".png") else ".jpg"
                    image_path = f"images/{photo.id}{extension}"
                    # JPEG/PNG уже сжаты; повторное сжатие только нагружает CPU.
                    info = ZipInfo(image_path)
                    info.compress_type = ZIP_STORED
                    with archive.open(info, "w", force_zip64=True) as destination:
                        total_bytes += self.storage.download_photo(
                            photo.s3_key,
                            destination,
                            photo.image_hash,
                            self.settings.EXPORT_MAX_BYTES - total_bytes,
                        )
                    record = {
                        "photo_id": str(photo.id),
                        "image": image_path,
                        "image_sha256": photo.image_hash.hex(),
                        "s3_key": photo.s3_key,
                        "created_at": photo.created_at.isoformat(),
                        "uploaded_by_user_id": photo.uploaded_by_user_id,
                        "detected_fields": [
                            {
                                "field_class_id": field.field_class_id,
                                "suggested_text": field.suggested_text,
                                "polygon": field.polygon,
                            }
                            for field in sorted(photo.detected_fields, key=lambda item: item.id)
                        ],
                        "verified_fields": [
                            {
                                "field_class_id": field.field_class_id,
                                "confirmed_text": field.confirmed_text,
                                "polygon": field.polygon,
                            }
                            for field in sorted(photo.verified_fields, key=lambda item: item.id)
                        ],
                    }
                    annotation = json.dumps(record, ensure_ascii=False).encode("utf-8")
                    total_bytes += len(annotation)
                    if total_bytes > self.settings.EXPORT_MAX_BYTES:
                        raise ApiError(413, "EXPORT_TOO_LARGE", "Сузьте период выгрузки")
                    archive.writestr(f"annotations/{photo.id}.json", annotation)
                archive.writestr(
                    "dataset.json",
                    json.dumps(
                        {
                            "format_version": 1,
                            "sample_count": count,
                            "date_from": period.date_from.isoformat(),
                            "date_to": period.date_to.isoformat(),
                            "timezone": self.settings.EXPORT_TIMEZONE,
                            "created_at": datetime.now(UTC).isoformat(),
                            "coordinates": "pixels_after_exif_transpose",
                            "images": "original_bytes",
                            "labels": "verified_fields",
                        },
                        ensure_ascii=False,
                    ),
                )
            if path.stat().st_size > self.settings.EXPORT_MAX_BYTES:
                raise ApiError(413, "EXPORT_TOO_LARGE", "Сузьте период выгрузки")
            return ExportArchive(path, count)
        except OSError as error:
            if path is not None:
                path.unlink(missing_ok=True)
            logger.error("Dataset file failed: %s", type(error).__name__)
            raise ApiError(
                503, "EXPORT_UNAVAILABLE", "Не удалось собрать архив датасета"
            ) from error
        except BaseException:
            if path is not None:
                path.unlink(missing_ok=True)
            raise
        finally:
            self.slot.release()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date-from", required=True, help="Первый день, YYYY-MM-DD")
    parser.add_argument("--date-to", required=True, help="Последний день включительно, YYYY-MM-DD")
    parser.add_argument("--output", type=Path, required=True, help="Новый ZIP-файл")
    parser.add_argument(
        "--user-id", type=int, help="Выгрузить только образцы выбранного пользователя"
    )
    args = parser.parse_args()
    period = ExportDatasetRequest(date_from=args.date_from, date_to=args.date_to)
    from app.core.config import settings
    from app.db.session import SessionFactory, engine

    storage = S3Client(settings, settings.S3_BUCKETS[0])
    result = None
    try:
        result = DatasetExporter(settings, SessionFactory, storage).build(period, args.user_id)
        # Не перезаписываем существующий датасет при опечатке в пути.
        output = None
        try:
            output = args.output.open("xb")
            with output, result.path.open("rb") as source:
                shutil.copyfileobj(source, output)
        except BaseException:
            if output is not None:
                args.output.unlink(missing_ok=True)
            raise
        print(f"Сохранено образцов: {result.sample_count}. Архив: {args.output}")
    finally:
        if result is not None:
            result.path.unlink(missing_ok=True)
        storage.close()
        engine.dispose()


if __name__ == "__main__":
    main()
