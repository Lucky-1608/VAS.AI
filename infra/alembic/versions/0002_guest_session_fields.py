"""Add guest session isolation columns (is_guest, expires_at) to users."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_guest_session_fields"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("is_guest", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("users", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "expires_at")
    op.drop_column("users", "is_guest")
