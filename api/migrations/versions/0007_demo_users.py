"""demo users

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-19

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "demo_users",
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("seeded", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("user_id"),
    )
    # Same as 0006: the Supabase REST roles must not read this table. Postgres only.
    if op.get_bind().dialect.name == "postgresql":
        op.execute("alter table public.demo_users enable row level security")


def downgrade() -> None:
    op.drop_table("demo_users")
