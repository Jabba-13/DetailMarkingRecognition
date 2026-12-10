"""Создание начальной схемы PostgreSQL."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("ad_login", sa.String(255), nullable=False, unique=True),
    )
    op.create_table(
        "field_class",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False, unique=True),
    )
    op.create_table(
        "refresh_token",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("session_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "issued_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.CheckConstraint("expires_at > issued_at", name="ck_refresh_token_expires_at"),
        sa.CheckConstraint("revoked_at >= issued_at", name="ck_refresh_token_revoked_at"),
    )
    op.create_table(
        "marking_photo",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("uploaded_by_user_id", sa.BigInteger(), nullable=False),
        sa.Column("s3_key", sa.Text(), nullable=False),
        sa.Column("image_hash", postgresql.BYTEA(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["uploaded_by_user_id"], ["user.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("octet_length(image_hash) = 32", name="ck_marking_photo_image_hash"),
    )
    op.create_table(
        "detected_field",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("marking_photo_id", sa.Uuid(), nullable=False),
        sa.Column("field_class_id", sa.BigInteger(), nullable=False),
        sa.Column("suggested_text", sa.Text(), nullable=True),
        sa.Column("polygon", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(["marking_photo_id"], ["marking_photo.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["field_class_id"], ["field_class.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("jsonb_typeof(polygon) = 'array'", name="ck_detected_field_polygon"),
    )
    op.create_table(
        "verified_field",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("marking_photo_id", sa.Uuid(), nullable=False),
        sa.Column("field_class_id", sa.BigInteger(), nullable=False),
        sa.Column("confirmed_text", sa.Text(), nullable=False),
        sa.Column("polygon", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(["marking_photo_id"], ["marking_photo.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["field_class_id"], ["field_class.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("jsonb_typeof(polygon) = 'array'", name="ck_verified_field_polygon"),
    )


def downgrade() -> None:
    op.drop_table("verified_field")
    op.drop_table("detected_field")
    op.drop_table("marking_photo")
    op.drop_table("refresh_token")
    op.drop_table("field_class")
    op.drop_table("user")
