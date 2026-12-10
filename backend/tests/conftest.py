"""Общие фикстуры тестов backend."""

import os
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from threading import RLock

import pytest

# Тестовое окружение задаётся до импорта настроек приложения.
TEST_ENV = {
    "SECRET_KEY": "test-key-with-more-than-thirty-two-bytes",
    "DATABASE_URL": "postgresql+psycopg://test:test@db/test",
    "PUBLIC_ORIGIN": "http://localhost:28000",
    "DATA_DIR": "/app/data",
    "WEIGHTS_PATH_YOLO": "/app/models/best_yolo.pt",
    "WEIGHTS_PATH_PADDLE": "/app/models/best_paddle.pt",
    "YOLO_DEVICE": "cpu",
    "NVIDIA_DRIVER_CAPABILITIES": "compute,utility,video",
    "ACCESS_MINUTES": "120",
    "REFRESH_DAYS": "7",
    "LOGIN_MAX_ATTEMPTS": "3",
    "LOGIN_BLOCK_SECONDS": "600",
    "LDAP_SERVER": "ldap",
    "LDAP_BIND_USER": "cn=service,dc=example,dc=local",
    "LDAP_BIND_PASSWORD": "service-password",
    "LDAP_PORT": "636",
    "LDAP_SECURITY": "ldaps",
    "LDAP_CA_CERT": "/certs/ca.crt",
    "LDAP_CERT_NAMES": "",
    "LDAP_SEARCH_BASE": "dc=pzm,dc=su",
    "LDAP_USER_ATTR": "sAMAccountName",
    "LDAP_OBJECT_CLASS": "person",
    "LDAP_TIMEOUT_S": "5",
    "ALLOWED_NETWORKS": "127.0.0.1/32,::1/128",
}
os.environ.update(TEST_ENV)

from app import main
from app.api import dependencies
from app.core.config import Settings
from app.repositories.auth import AuthUser, RefreshTokenRecord
from app.services import auth as auth_module
from app.services.auth import AuthService


@pytest.fixture
def settings(monkeypatch):
    settings = Settings(_env_file=None, **TEST_ENV)
    monkeypatch.setattr(main, "settings", settings)
    monkeypatch.setattr(dependencies, "settings", settings)
    return settings


class TestRepository:
    """Тестовый адаптер контракта, не используется рабочим приложением."""

    __test__ = False

    def __init__(self):
        self.users = {}
        self.tokens = {}
        self.session_sequence = 0
        self.lock = RLock()

    @contextmanager
    def transaction(self):
        with self.lock:
            snapshot = deepcopy((self.users, self.tokens, self.session_sequence))
            try:
                yield self
            except Exception:
                self.users, self.tokens, self.session_sequence = snapshot
                raise

    def get_or_create_user(self, ad_login):
        for user in self.users.values():
            if user.ad_login == ad_login:
                return user
        user = AuthUser(len(self.users) + 1, ad_login)
        self.users[user.id] = user
        return user

    def get_user(self, user_id):
        return self.users.get(user_id)

    def create_session(self, user_id, token_hash, issued_at, expires_at):
        self.session_sequence += 1
        self.add_refresh_token(user_id, self.session_sequence, token_hash, issued_at, expires_at)
        return self.session_sequence

    def get_refresh_token(self, token_hash):
        return self.tokens.get(token_hash)

    def lock_session(self, session_id):
        # transaction() уже удерживает тестовую блокировку до commit/rollback.
        pass

    def revoke_refresh_token(self, token_id, revoked_at):
        for key, record in self.tokens.items():
            if record.id == token_id:
                self.tokens[key] = replace(record, revoked_at=revoked_at)
                return

    def add_refresh_token(self, user_id, session_id, token_hash, issued_at, expires_at):
        self.tokens[token_hash] = RefreshTokenRecord(
            len(self.tokens) + 1,
            user_id,
            session_id,
            token_hash,
            issued_at,
            expires_at,
        )

    def revoke_session(self, session_id, revoked_at):
        for key, record in self.tokens.items():
            if record.session_id == session_id and record.revoked_at is None:
                self.tokens[key] = replace(record, revoked_at=revoked_at)


@pytest.fixture
def repository():
    return TestRepository()


@pytest.fixture
def clock():
    class Clock:
        now = datetime.now(UTC)

        def __call__(self):
            return self.now

    return Clock()


def fake_directory(settings, username, password):
    return username if password == "correct-password" else None


@pytest.fixture
def auth(settings, repository, clock, monkeypatch):
    monkeypatch.setattr(auth_module, "utcnow", clock)
    monkeypatch.setattr(auth_module, "authenticate_ldap", fake_directory)
    return AuthService(settings, repository)
