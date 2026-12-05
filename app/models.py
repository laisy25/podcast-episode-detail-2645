"""数据模型：播客节目、章节、嘉宾、外部收听链接。

业务表统一字段（统一技术约定）：id(UUID)、org_id、site_id、created_at、created_by、
updated_at、deleted_at。软删除用 deleted_at，查询一律带 deleted_at IS NULL。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class Base(DeclarativeBase):
    pass


class BusinessMixin:
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=_uuid)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EpisodeStatus:
    DRAFT = "draft"            # 未发布
    PUBLISHED = "published"    # 已发布
    UNPUBLISHED = "unpublished"  # 已下架
    ARCHIVED = "archived"      # 已归档


class PodcastEpisode(BusinessMixin, Base):
    __tablename__ = "podcast_episode"

    slug: Mapped[str] = mapped_column(String(160), nullable=False, unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    subtitle: Mapped[str | None] = mapped_column(String(300), nullable=True)
    cover_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    channel_id: Mapped[str] = mapped_column(String(64), nullable=False)
    channel_name: Mapped[str] = mapped_column(String(120), nullable=False)
    duration_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default=EpisodeStatus.DRAFT)
    summary_markdown: Mapped[str] = mapped_column(Text, nullable=False, default="")
    disclosure_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    play_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="self_hosted")
    stream_object_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    embed_platform: Mapped[str | None] = mapped_column(String(80), nullable=True)
    embed_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    chapters: Mapped[list["PodcastChapter"]] = relationship(
        back_populates="episode", order_by="PodcastChapter.position", cascade="all, delete-orphan"
    )
    guests: Mapped[list["PodcastGuest"]] = relationship(
        back_populates="episode", order_by="PodcastGuest.position", cascade="all, delete-orphan"
    )
    external_links: Mapped[list["PodcastExternalLink"]] = relationship(
        back_populates="episode",
        order_by="PodcastExternalLink.position",
        cascade="all, delete-orphan",
    )


class PodcastChapter(BusinessMixin, Base):
    __tablename__ = "podcast_chapter"

    episode_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("podcast_episode.id", ondelete="CASCADE"), nullable=False, index=True
    )
    start_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    episode: Mapped[PodcastEpisode] = relationship(back_populates="chapters")


class PodcastGuest(BusinessMixin, Base):
    __tablename__ = "podcast_guest"

    episode_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("podcast_episode.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # 企业 ID 指向会员数据模块（S2-CRM），本库不保存企业联系方式。
    company_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    job_title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    role: Mapped[str | None] = mapped_column(String(60), nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    episode: Mapped[PodcastEpisode] = relationship(back_populates="guests")


class PodcastExternalLink(BusinessMixin, Base):
    __tablename__ = "podcast_external_link"

    episode_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("podcast_episode.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(String(80), nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    episode: Mapped[PodcastEpisode] = relationship(back_populates="external_links")
