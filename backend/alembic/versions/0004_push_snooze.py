"""Add one-time snooze_date and snooze_hour columns to push_subscriptions.

Revision ID: 0004_push_snooze
Revises: 0003_news_and_contacts
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_push_snooze"
down_revision: str | Sequence[str] | None = "0003_news_and_contacts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("push_subscriptions") as batch_op:
        batch_op.add_column(sa.Column("snooze_date", sa.Date(), nullable=True))
        batch_op.add_column(sa.Column("snooze_hour", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("push_subscriptions") as batch_op:
        batch_op.drop_column("snooze_hour")
        batch_op.drop_column("snooze_date")
