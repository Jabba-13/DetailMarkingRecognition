"""Чтение справочника классов полей."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import FieldClass


class FieldClassRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_all(self) -> list[FieldClass]:
        query = select(FieldClass).order_by(FieldClass.id)
        return list(self.db.scalars(query))
