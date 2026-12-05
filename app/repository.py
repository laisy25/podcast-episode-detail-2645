"""数据库读取：把一集节目读成不可变快照。

为什么要快照：读库在 session 里完成，之后的富文本转换与外部接口调用都在
session 之外进行，避免长事务占着连接等上游（上游最坏 800ms）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload, sessionmaker

from app.models import EpisodeStatus, PodcastEpisode


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


@dataclass(frozen=True)
class EpisodeSnapshot:
    id: str
    slug: str
    title: str
    subtitle: str | None
    cover_url: str | None
    channel_id: str
    channel_name: str
    duration_sec: int
    published_at: str | None
    status: str
    summary_markdown: str
    disclosure_text: str
    play_mode: str
    stream_object_key: str | None
    embed_platform: str | None
    embed_url: str | None
    chapters: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    guests: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    external_links: tuple[dict[str, Any], ...] = field(default_factory=tuple)

    @property
    def is_public(self) -> bool:
        return self.status == EpisodeStatus.PUBLISHED

    @property
    def company_ids(self) -> tuple[str, ...]:
        ids = [guest["company_id"] for guest in self.guests if guest.get("company_id")]
        # 去重但保持顺序，会员模块接口只调一次
        return tuple(dict.fromkeys(ids))


def load_episode_snapshot(
    session_factory: sessionmaker,
    slug: str,
) -> EpisodeSnapshot | None:
    """按 slug 读一集（软删除的当作不存在）。"""
    stmt = (
        select(PodcastEpisode)
        .where(PodcastEpisode.slug == slug, PodcastEpisode.deleted_at.is_(None))
        .options(
            selectinload(PodcastEpisode.chapters),
            selectinload(PodcastEpisode.guests),
            selectinload(PodcastEpisode.external_links),
        )
    )
    with session_factory() as session:
        episode = session.execute(stmt).scalar_one_or_none()
        if episode is None:
            return None
        return EpisodeSnapshot(
            id=str(episode.id),
            slug=episode.slug,
            title=episode.title,
            subtitle=episode.subtitle,
            cover_url=episode.cover_url,
            channel_id=episode.channel_id,
            channel_name=episode.channel_name,
            duration_sec=episode.duration_sec,
            published_at=_iso(episode.published_at),
            status=episode.status,
            summary_markdown=episode.summary_markdown or "",
            disclosure_text=episode.disclosure_text or "",
            play_mode=episode.play_mode,
            stream_object_key=episode.stream_object_key,
            embed_platform=episode.embed_platform,
            embed_url=episode.embed_url,
            chapters=tuple(
                {"start_sec": chapter.start_sec, "title": chapter.title}
                for chapter in episode.chapters
                if chapter.deleted_at is None
            ),
            guests=tuple(
                {
                    "display_name": guest.display_name,
                    "job_title": guest.job_title,
                    "role": guest.role,
                    "company_id": guest.company_id,
                }
                for guest in episode.guests
                if guest.deleted_at is None
            ),
            external_links=tuple(
                {"platform": link.platform, "url": link.url}
                for link in episode.external_links
                if link.deleted_at is None
            ),
        )
