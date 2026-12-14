"""Add one-time Angelus snooze columns to push_subscriptions.

Revision ID: 0005_angelus_snooze
Revises: 0004_push_snooze
Create Date: 2026-12-14 09:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_angelus_snooze"
down_revision: str | None = "0004_push_snooze"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("push_subscriptions") as batch_op:
        batch_op.add_column(sa.Column("angelus_snooze_date", sa.Date(), nullable=True))
        batch_op.add_column(sa.Column("angelus_snooze_hour", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("push_subscriptions") as batch_op:
        batch_op.drop_column("angelus_snooze_hour")
        batch_op.drop_column("angelus_snooze_date")
