"""Add guest session isolation columns (is_guest, expires_at) to users."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "0002_guest_session_fields"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Historical 0001 imported live application metadata and sometimes already
    # created these columns. Preserve those databases and any existing guests.
    # Offline SQL targets the frozen 0001 schema; legacy installs must run online.
    existing = (
        set()
        if context.is_offline_mode()
        else {column["name"] for column in sa.inspect(op.get_bind()).get_columns("users")}
    )
    if "is_guest" not in existing:
        op.add_column(
            "users", sa.Column("is_guest", sa.Boolean(), nullable=False, server_default=sa.false())
        )
    if "expires_at" not in existing:
        op.add_column("users", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    existing_cols = {col["name"] for col in sa.inspect(bind).get_columns("users")}
    if "expires_at" in existing_cols:
        op.drop_column("users", "expires_at")
    if "is_guest" in existing_cols:
        op.drop_column("users", "is_guest")
