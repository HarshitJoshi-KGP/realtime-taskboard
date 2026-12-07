"""align schema with models: NOT NULL timestamps/flags and primary-key indexes

`alembic check` flagged drift between the models and migration 001. This brings the
database in line (backfilling any NULLs first) so future autogenerate diffs are clean.

Revision ID: 002
Revises: 001
"""
from alembic import op
import sqlalchemy as sa

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None

TIMESTAMP_COLUMNS = [
    ("activities", "created_at"),
    ("board_members", "joined_at"),
    ("boards", "created_at"),
    ("boards", "updated_at"),
    ("cards", "created_at"),
    ("cards", "updated_at"),
    ("lists", "created_at"),
    ("lists", "updated_at"),
    ("users", "created_at"),
]
ID_INDEXES = ["activities", "boards", "cards", "lists", "users"]


def upgrade() -> None:
    for table, column in TIMESTAMP_COLUMNS:
        op.execute(f"UPDATE {table} SET {column} = now() WHERE {column} IS NULL")
        op.alter_column(table, column, existing_type=sa.DateTime(timezone=True), nullable=False)

    op.execute("UPDATE users SET is_active = true WHERE is_active IS NULL")
    op.alter_column("users", "is_active", existing_type=sa.Boolean(), nullable=False)

    for table in ID_INDEXES:
        op.create_index(f"ix_{table}_id", table, ["id"])


def downgrade() -> None:
    for table in ID_INDEXES:
        op.drop_index(f"ix_{table}_id", table_name=table)

    op.alter_column("users", "is_active", existing_type=sa.Boolean(), nullable=True)
    for table, column in TIMESTAMP_COLUMNS:
        op.alter_column(table, column, existing_type=sa.DateTime(timezone=True), nullable=True)
