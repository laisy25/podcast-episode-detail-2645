"""podcast episode detail

Revision ID: 20261206_0001
Revises:
Create Date: 2026-12-06

播客节目（详情聚合接口）四张表：节目、章节、嘉宾、外部收听链接。
业务表统一字段：id(UUID) / org_id / site_id / created_at / created_by / updated_at / deleted_at。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261206_0001"
down_revision = None
branch_labels = None
depends_on = None


def _business_columns() -> list[sa.Column]:
    return [
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "podcast_episode",
        sa.Column("id", sa.Uuid(), primary_key=True),
        *_business_columns(),
        sa.Column("slug", sa.String(length=160), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("subtitle", sa.String(length=300), nullable=True),
        sa.Column("cover_url", sa.String(length=500), nullable=True),
        sa.Column("channel_id", sa.String(length=64), nullable=False),
        sa.Column("channel_name", sa.String(length=120), nullable=False),
        sa.Column("duration_sec", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("summary_markdown", sa.Text(), nullable=False, server_default=""),
        sa.Column("disclosure_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("play_mode", sa.String(length=24), nullable=False, server_default="self_hosted"),
        sa.Column("stream_object_key", sa.String(length=300), nullable=True),
        sa.Column("embed_platform", sa.String(length=80), nullable=True),
        sa.Column("embed_url", sa.String(length=500), nullable=True),
    )
    op.create_index(
        "uq_podcast_episode_slug",
        "podcast_episode",
        ["slug"],
        unique=True,
    )
    op.create_index("ix_podcast_episode_org_id", "podcast_episode", ["org_id"])
    op.create_index("ix_podcast_episode_site_id", "podcast_episode", ["site_id"])
    op.create_index("ix_podcast_episode_status", "podcast_episode", ["status"])

    for table, extra in (
        (
            "podcast_chapter",
            [
                sa.Column("start_sec", sa.Integer(), nullable=False),
                sa.Column("title", sa.String(length=200), nullable=False),
                sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
            ],
        ),
        (
            "podcast_guest",
            [
                sa.Column("company_id", sa.String(length=64), nullable=True),
                sa.Column("display_name", sa.String(length=120), nullable=False),
                sa.Column("job_title", sa.String(length=120), nullable=True),
                sa.Column("role", sa.String(length=60), nullable=True),
                sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
            ],
        ),
        (
            "podcast_external_link",
            [
                sa.Column("platform", sa.String(length=80), nullable=False),
                sa.Column("url", sa.String(length=500), nullable=False),
                sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
            ],
        ),
    ):
        op.create_table(
            table,
            sa.Column("id", sa.Uuid(), primary_key=True),
            *_business_columns(),
            sa.Column(
                "episode_id",
                sa.Uuid(),
                sa.ForeignKey("podcast_episode.id", ondelete="CASCADE"),
                nullable=False,
            ),
            *extra,
        )
        op.create_index(f"ix_{table}_episode_id", table, ["episode_id"])
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])


def downgrade() -> None:
    for table in ("podcast_external_link", "podcast_guest", "podcast_chapter"):
        op.drop_index(f"ix_{table}_org_id", table_name=table)
        op.drop_index(f"ix_{table}_episode_id", table_name=table)
        op.drop_table(table)
    op.drop_index("ix_podcast_episode_status", table_name="podcast_episode")
    op.drop_index("ix_podcast_episode_site_id", table_name="podcast_episode")
    op.drop_index("ix_podcast_episode_org_id", table_name="podcast_episode")
    op.drop_index("uq_podcast_episode_slug", table_name="podcast_episode")
    op.drop_table("podcast_episode")
