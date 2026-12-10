"""Добавление начальных классов полей маркировки."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

FIELD_CLASS_NAMES = ("Артикул", "Порядковый номер", "Неизвестно")
field_class = sa.table("field_class", sa.column("name", sa.Text()))


def upgrade() -> None:
    op.bulk_insert(field_class, [{"name": name} for name in FIELD_CLASS_NAMES])


def downgrade() -> None:
    op.execute(field_class.delete().where(field_class.c.name.in_(FIELD_CLASS_NAMES)))
