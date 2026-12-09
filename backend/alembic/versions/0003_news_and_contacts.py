"""Add news_posts and community_info tables for website news and contacts.

Revision ID: 0003_news_and_contacts
Revises: 0002_angelus_reminder
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_news_and_contacts"
down_revision: str | Sequence[str] | None = "0002_angelus_reminder"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "news_posts",
        sa.Column("wp_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("url", sa.String(length=512), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("wp_id"),
    )
    op.create_index("ix_news_posts_published_at", "news_posts", ["published_at"])

    op.create_table(
        "community_info",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("source_issue_number", sa.Integer(), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("community_info")
    op.drop_index("ix_news_posts_published_at", table_name="news_posts")
    op.drop_table("news_posts")
