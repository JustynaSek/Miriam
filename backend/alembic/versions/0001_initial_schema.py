"""Initial schema for bulletins, readings, announcements, calendar events, and push subscriptions.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "bulletins",
        sa.Column("issue_number", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("issue_date", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("pdf_url", sa.String(length=512), nullable=False),
        sa.Column("intro_title", sa.String(length=255), nullable=True),
        sa.Column("pastor_intro", sa.Text(), nullable=True),
        sa.Column("validation_warnings", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("issue_number"),
    )
    op.create_index("ix_bulletins_issue_date", "bulletins", ["issue_date"])

    op.create_table(
        "daily_readings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("bulletin_issue_number", sa.Integer(), nullable=False),
        sa.Column("day_of_week", sa.String(length=24), nullable=False),
        sa.Column("reading_date", sa.Date(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("motto_quote", sa.Text(), nullable=True),
        sa.Column("scripture_reference", sa.String(length=128), nullable=True),
        sa.Column("scripture_text", sa.Text(), nullable=True),
        sa.Column("body_markdown", sa.Text(), nullable=False),
        sa.Column("reflection_questions", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["bulletin_issue_number"],
            ["bulletins.issue_number"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("reading_date"),
    )
    op.create_index(
        "ix_daily_readings_bulletin_issue_number",
        "daily_readings",
        ["bulletin_issue_number"],
    )
    op.create_index("ix_daily_readings_reading_date", "daily_readings", ["reading_date"])

    op.create_table(
        "announcements",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("bulletin_issue_number", sa.Integer(), nullable=False),
        sa.Column("order", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("body_markdown", sa.Text(), nullable=False),
        sa.Column("links", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["bulletin_issue_number"],
            ["bulletins.issue_number"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_announcements_bulletin_issue_number",
        "announcements",
        ["bulletin_issue_number"],
    )

    op.create_table(
        "calendar_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("raw_date", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("details", sa.Text(), nullable=False),
        sa.Column("is_closest", sa.Boolean(), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_calendar_events_event_date", "calendar_events", ["event_date"])

    op.create_table(
        "push_subscriptions",
        sa.Column("device_id", sa.String(length=64), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("p256dh", sa.String(length=255), nullable=False),
        sa.Column("auth", sa.String(length=255), nullable=False),
        sa.Column("morning_hour", sa.Integer(), nullable=True),
        sa.Column("evening_hour", sa.Integer(), nullable=True),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("last_read_date", sa.Date(), nullable=True),
        sa.Column("last_notified_date", sa.Date(), nullable=True),
        sa.Column("last_notified_slot", sa.String(length=16), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("device_id"),
        sa.UniqueConstraint("endpoint"),
    )
    op.create_index("ix_push_subscriptions_is_active", "push_subscriptions", ["is_active"])


def downgrade() -> None:
    op.drop_index("ix_push_subscriptions_is_active", table_name="push_subscriptions")
    op.drop_table("push_subscriptions")

    op.drop_index("ix_calendar_events_event_date", table_name="calendar_events")
    op.drop_table("calendar_events")

    op.drop_index("ix_announcements_bulletin_issue_number", table_name="announcements")
    op.drop_table("announcements")

    op.drop_index("ix_daily_readings_reading_date", table_name="daily_readings")
    op.drop_index("ix_daily_readings_bulletin_issue_number", table_name="daily_readings")
    op.drop_table("daily_readings")

    op.drop_index("ix_bulletins_issue_date", table_name="bulletins")
    op.drop_table("bulletins")
