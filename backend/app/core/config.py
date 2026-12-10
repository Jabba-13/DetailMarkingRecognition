"""Параметры окружения и конфигурация приложения."""

import re
from ipaddress import ip_network
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    NVIDIA_DRIVER_CAPABILITIES: str

    ACCESS_MINUTES: int = Field(gt=0)
    REFRESH_DAYS: int = Field(gt=0)
    LOGIN_MAX_ATTEMPTS: int = Field(gt=0)
    LOGIN_BLOCK_SECONDS: int = Field(gt=0)
    ALLOWED_NETWORKS: str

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

    @field_validator("ALLOWED_NETWORKS")
    @classmethod
    def networks(cls, value: str) -> str:
        networks = [item.strip() for item in value.split(",") if item.strip()]
        if not networks:
            raise ValueError("Укажите разрешённые подсети через запятую")
        for network in networks:
            ip_network(network, strict=False)
        return ",".join(networks)


settings = Settings()
