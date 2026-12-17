"""Add monthly_prayers table and opt-in monthly prayer push columns.

Revision ID: 0006_monthly_prayer
Revises: 0005_angelus_snooze
Create Date: 2026-12-17 16:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_monthly_prayer"
down_revision: str | None = "0005_angelus_snooze"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "monthly_prayers",
        sa.Column("month_key", sa.String(length=7), primary_key=True),
        sa.Column("month_label", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("intention", sa.Text(), nullable=True),
        sa.Column("body_markdown", sa.Text(), nullable=False),
        sa.Column("closing_invocation", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    with op.batch_alter_table("push_subscriptions") as batch_op:
        batch_op.add_column(sa.Column("monthly_prayer_hour", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("last_monthly_prayer_date", sa.Date(), nullable=True))
        batch_op.add_column(
            sa.Column("last_monthly_prayer_notified_date", sa.Date(), nullable=True)
        )
        batch_op.add_column(sa.Column("monthly_prayer_snooze_date", sa.Date(), nullable=True))
        batch_op.add_column(sa.Column("monthly_prayer_snooze_hour", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("push_subscriptions") as batch_op:
        batch_op.drop_column("monthly_prayer_snooze_hour")
        batch_op.drop_column("monthly_prayer_snooze_date")
        batch_op.drop_column("last_monthly_prayer_notified_date")
        batch_op.drop_column("last_monthly_prayer_date")
        batch_op.drop_column("monthly_prayer_hour")

    op.drop_table("monthly_prayers")
