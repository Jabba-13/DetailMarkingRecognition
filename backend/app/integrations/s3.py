"""S3-совместимое хранилище с проверкой корпоративного CA и контрольных сумм."""

import base64
import hashlib
import logging
import ssl
from typing import BinaryIO

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings
from app.core.exceptions import ApiError

logger = logging.getLogger(__name__)


class S3Client:
    def __init__(self, settings: Settings, bucket: str):
        # Ошибка пути или PEM обнаруживается при старте, а не при первом снимке.
        ssl.create_default_context(cafile=str(settings.SSL_CERT_FILE))
        self.bucket = bucket
        self.client = boto3.session.Session().client(
            "s3",
            endpoint_url=settings.S3_ENDPOINT,
            region_name=settings.S3_REGION,
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID.get_secret_value(),
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY.get_secret_value(),
            verify=str(settings.SSL_CERT_FILE),
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                connect_timeout=settings.S3_CONNECT_TIMEOUT_SECONDS,
                read_timeout=settings.S3_READ_TIMEOUT_SECONDS,
                retries={"mode": "standard", "total_max_attempts": settings.S3_MAX_ATTEMPTS},
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )

    def close(self) -> None:
        self.client.close()

    def _head(self, key: str):
        try:
            return self.client.head_object(Bucket=self.bucket, Key=key)
        except ClientError as error:
            if error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") == 404:
                return None
            raise

    def put_photo(self, key: str, photo: bytes, content_type: str) -> None:
        """Повтор использует тот же объект; существующие чужие данные не перезаписываются."""
        digest = hashlib.sha256(photo).hexdigest()
        try:
            existing = self._head(key)
            if existing is None:
                try:
                    self.client.put_object(
                        Bucket=self.bucket,
                        Key=key,
                        Body=photo,
                        ContentType=content_type,
                        ContentLength=len(photo),
                        Metadata={"sha256": digest},
                        IfNoneMatch="*",
                        ContentMD5=base64.b64encode(
                            hashlib.md5(photo, usedforsecurity=False).digest()
                        ).decode(),
                    )
                    return
                except ClientError as error:
                    if error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 412:
                        raise
                    existing = self._head(key)
            if (
                existing is None
                or existing.get("ContentLength") != len(photo)
                or existing.get("Metadata", {}).get("sha256") != digest
            ):
                raise ApiError(503, "STORAGE_UNAVAILABLE", "Объект фотографии не прошёл проверку")
        except (BotoCoreError, ClientError, OSError) as error:
            logger.error("S3 write failed: %s", type(error).__name__)
            raise ApiError(503, "STORAGE_UNAVAILABLE", "Хранилище фотографий недоступно") from error

    def download_photo(
        self, key: str, destination: BinaryIO, expected_hash: bytes, max_bytes: int
    ) -> int:
        """Скачать поток в ZIP/файл; неполный или повреждённый снимок не экспортируется."""
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
            body = response["Body"]
            try:
                if response["ContentLength"] > max_bytes:
                    raise ApiError(413, "EXPORT_TOO_LARGE", "Сузьте период выгрузки")
                digest, received = hashlib.sha256(), 0
                while chunk := body.read(1024 * 1024):
                    received += len(chunk)
                    if received > max_bytes:
                        raise ApiError(413, "EXPORT_TOO_LARGE", "Сузьте период выгрузки")
                    digest.update(chunk)
                    destination.write(chunk)
                if received != response["ContentLength"] or digest.digest() != expected_hash:
                    raise ApiError(
                        503, "STORAGE_UNAVAILABLE", "Фотография не прошла проверку целостности"
                    )
                return received
            finally:
                body.close()
        except (BotoCoreError, ClientError) as error:
            logger.error("S3 read failed: %s", type(error).__name__)
            raise ApiError(
                503, "STORAGE_UNAVAILABLE", "Не удалось получить фотографию из хранилища"
            ) from error
