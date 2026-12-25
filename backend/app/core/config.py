"""Параметры окружения и конфигурация приложения."""

import re
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Все значения обязательны и читаются из .env или переменных окружения."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=True)

    SECRET_KEY: SecretStr = Field(min_length=32)
    DATABASE_URL: SecretStr = Field(min_length=1)
    PUBLIC_ORIGIN: str
    DATA_DIR: Path
    WEIGHTS_PATH_YOLO: Path
    WEIGHTS_PATH_PADDLE: Path
    YOLO_DEVICE: str
    YOLO_OFFLINE: bool
    YOLO_AUTOINSTALL: bool
    YOLO_CONFIG_DIR: Path
    PADDLE_PDX_CACHE_HOME: Path
    PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK: bool
    NVIDIA_DRIVER_CAPABILITIES: str

    YOLO_CONFIDENCE: float = Field(gt=0, le=1, allow_inf_nan=False)
    YOLO_IMAGE_SIZE: int = Field(gt=0, multiple_of=32)
    YOLO_MAX_DETECTIONS: int = Field(gt=0)
    PADDLE_DEVICE: str = Field(min_length=1)
    ML_CPU_THREADS: int = Field(gt=0)
    OCR_BATCH_SIZE: int = Field(gt=0)
    OCR_MIN_SCORE: float = Field(ge=0, le=1, allow_inf_nan=False)
    MAX_IMAGE_BYTES: int = Field(gt=0)
    MAX_IMAGE_PIXELS: int = Field(gt=0)
    RECOGNITION_TIMEOUT_SECONDS: float = Field(gt=0, allow_inf_nan=False)
    RECOGNITION_TTL_SECONDS: int = Field(gt=0)
    RECOGNITION_CACHE_SIZE: int = Field(gt=0)
    RECOGNITION_CACHE_BYTES: int = Field(gt=0)

    S3_ENDPOINT: str
    S3_REGION: str = Field(min_length=1)
    AWS_ACCESS_KEY_ID: SecretStr = Field(min_length=1)
    AWS_SECRET_ACCESS_KEY: SecretStr = Field(min_length=1)
    S3_BUCKETS: Annotated[tuple[str, ...], NoDecode] = Field(min_length=1)
    SSL_CERT_FILE: Path
    S3_CONNECT_TIMEOUT_SECONDS: int = Field(gt=0)
    S3_READ_TIMEOUT_SECONDS: int = Field(gt=0)
    S3_MAX_ATTEMPTS: int = Field(gt=0)
    EXPORT_TIMEZONE: str
    EXPORT_MAX_SAMPLES: int = Field(gt=0)
    EXPORT_MAX_BYTES: int = Field(gt=0)

    ACCESS_MINUTES: int = Field(gt=0)
    REFRESH_DAYS: int = Field(gt=0)
    LOGIN_MAX_ATTEMPTS: int = Field(gt=0)
    LOGIN_BLOCK_SECONDS: int = Field(gt=0)

    LDAP_SERVER: str = Field(min_length=1)
    LDAP_BIND_USER: str = Field(min_length=1)
    LDAP_BIND_PASSWORD: SecretStr = Field(min_length=1)
    LDAP_PORT: int = Field(ge=1, le=65535)
    LDAP_SECURITY: Literal["ldaps"]
    LDAP_CA_CERT: Path
    LDAP_CERT_NAMES: str
    LDAP_SEARCH_BASE: str
    LDAP_USER_ATTR: str
    LDAP_OBJECT_CLASS: str
    LDAP_TIMEOUT_S: int = Field(gt=0)

    @field_validator("S3_ENDPOINT")
    @classmethod
    def s3_https_endpoint(cls, value: str) -> str:
        parts = urlsplit(value)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username
            or parts.password
            or parts.query
            or parts.fragment
        ):
            raise ValueError("Укажите HTTPS-адрес S3 без логина, пароля и параметров URL")
        return value.rstrip("/")

    @field_validator("S3_BUCKETS", mode="before")
    @classmethod
    def dataset_buckets(cls, value):
        if isinstance(value, str):
            value = tuple(name.strip() for name in value.split(","))
        if not isinstance(value, (tuple, list)) or not value:
            raise ValueError("Укажите бакеты через запятую; первый используется для фотографий")
        if any(
            not isinstance(name, str)
            or re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", name) is None
            for name in value
        ):
            raise ValueError("Некорректное имя бакета в S3_BUCKETS")
        if len(set(value)) != len(value):
            raise ValueError("Бакеты в S3_BUCKETS не должны повторяться")
        return tuple(value)

    @field_validator("EXPORT_TIMEZONE")
    @classmethod
    def known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError("Неизвестный часовой пояс экспорта") from error
        return value

    @field_validator("SECRET_KEY")
    @classmethod
    def signing_key(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("Секрет подписи не должен быть пустым")
        return value

    @field_validator("LDAP_SERVER")
    @classmethod
    def ldap_host(cls, value: str) -> str:
        if any(character in value for character in ("/", "\\", "@")):
            raise ValueError("Укажите имя LDAP-сервера без схемы URL и пути")
        return value

    @field_validator("LDAP_SERVER", "LDAP_BIND_USER", "LDAP_SEARCH_BASE")
    @classmethod
    def nonempty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Значение не должно быть пустым")
        return value

    @field_validator("LDAP_USER_ATTR", "LDAP_OBJECT_CLASS")
    @classmethod
    def ldap_identifier(cls, value: str) -> str:
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9-]*", value) is None:
            raise ValueError("Некорректный идентификатор LDAP")
        return value


settings = Settings()
