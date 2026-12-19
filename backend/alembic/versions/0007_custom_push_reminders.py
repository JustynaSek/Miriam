"""Add custom_push_reminders table for optional user-defined prayer reminders.

Revision ID: 0007_custom_push_reminders
Revises: 0006_monthly_prayer
Create Date: 2026-12-19 15:25:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_custom_push_reminders"
down_revision: str | None = "0006_monthly_prayer"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "custom_push_reminders",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "device_id",
            sa.String(length=64),
            sa.ForeignKey("push_subscriptions.device_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("hour", sa.Integer(), nullable=False),
        sa.Column("last_notified_date", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_custom_push_reminders_device_id",
        "custom_push_reminders",
        ["device_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_custom_push_reminders_device_id", table_name="custom_push_reminders")
    op.drop_table("custom_push_reminders")
