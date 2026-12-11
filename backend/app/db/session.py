"""Подключение к PostgreSQL и сессии работы с БД."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings

engine = create_engine(
    settings.DATABASE_URL.get_secret_value(),
    pool_pre_ping=True,
    isolation_level="READ COMMITTED",
    hide_parameters=True,
)
SessionFactory = sessionmaker(bind=engine, expire_on_commit=False)
