"""Контракты входа и обновления доступа."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=255)
    password: SecretStr = Field(min_length=1, max_length=4096)
    device_id: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh_token: SecretStr | None = Field(default=None, max_length=512)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int
    refresh_expires_in: int


class LoginResult(TokenPair):
    user_id: int
    ad_login: str


class CurrentUser(BaseModel):
    user_id: int = Field(gt=0)
    ad_login: str = Field(min_length=1, max_length=255)


class LogoutResult(BaseModel):
    message: str = "Сеанс завершён"
