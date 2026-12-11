"""Чтение справочника классов полей."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import FieldClass


class FieldClassRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_all(self) -> list[FieldClass]:
        return list(self.session.scalars(select(FieldClass).order_by(FieldClass.id)))

    def get_by_id(self, field_class_id: int) -> FieldClass | None:
        return self.session.get(FieldClass, field_class_id)

    def get_by_ids(self, field_class_ids: Sequence[int]) -> list[FieldClass]:
        statement = select(FieldClass).where(FieldClass.id.in_(field_class_ids))
        return list(self.session.scalars(statement.order_by(FieldClass.id)))

    def get_by_name(self, name: str) -> FieldClass | None:
        return self.session.scalar(select(FieldClass).where(FieldClass.name == name))
