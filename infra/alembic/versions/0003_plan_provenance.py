"""Persist planner provenance independently of editable plan steps.

Revision ID: 0003_plan_provenance
Revises: 0002_guest_session_fields
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import context, op

revision = "0003_plan_provenance"
down_revision = "0002_guest_session_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = (
        set()
        if context.is_offline_mode()
        else {column["name"] for column in sa.inspect(op.get_bind()).get_columns("plan_versions")}
    )
    if "provenance_json" not in existing:
        op.add_column(
            "plan_versions",
            sa.Column("provenance_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        )


def downgrade() -> None:
    op.drop_column("plan_versions", "provenance_json")
