"""Add Angelus daily prayer reminder columns to push_subscriptions.

Revision ID: 0002_angelus_reminder
Revises: 0001_initial_schema
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_angelus_reminder"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("push_subscriptions") as batch_op:
        batch_op.add_column(sa.Column("angelus_hour", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("last_angelus_date", sa.Date(), nullable=True))
        batch_op.add_column(sa.Column("last_angelus_notified_date", sa.Date(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("push_subscriptions") as batch_op:
        batch_op.drop_column("last_angelus_notified_date")
        batch_op.drop_column("last_angelus_date")
        batch_op.drop_column("angelus_hour")
