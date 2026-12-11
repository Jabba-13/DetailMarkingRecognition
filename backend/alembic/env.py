"""Окружение миграций PostgreSQL."""

import os

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import create_engine, pool

from app.db import models  # noqa: F401 — регистрация таблиц в Base.metadata
from app.db.base import Base


def run_migrations_offline(database_url: str) -> None:
    context.configure(url=database_url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online(database_url: str) -> None:
    engine = create_engine(database_url, poolclass=pool.NullPool)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


load_dotenv(".env")
database_url = os.environ.get("DATABASE_URL")
if not database_url:
    raise RuntimeError("Укажите DATABASE_URL для запуска миграций.")

if context.is_offline_mode():
    run_migrations_offline(database_url)
else:
    run_migrations_online(database_url)
