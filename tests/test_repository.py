"""仓库读取层：软删除、缺省、企业 ID 去重。"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.models import PodcastChapter, PodcastGuest, PodcastExternalLink
from app.repository import load_episode_snapshot
from scripts.seed_demo import ORG_ID, SITE_ID
from tests.conftest import PUBLISHED_SLUG


def test_loads_published_episode(session_factory):
    snapshot = load_episode_snapshot(session_factory, PUBLISHED_SLUG)
    assert snapshot is not None
    assert snapshot.is_public
    assert snapshot.slug == PUBLISHED_SLUG
    assert len(snapshot.chapters) == 4
    assert snapshot.published_at.startswith("2026-11-18")


def test_missing_slug_returns_none(session_factory):
    assert load_episode_snapshot(session_factory, "nope") is None


def test_soft_deleted_episode_is_invisible(session_factory):
    from app.models import PodcastEpisode

    with session_factory() as session:
        episode = session.execute(
            select(PodcastEpisode).where(PodcastEpisode.slug == PUBLISHED_SLUG)
        ).scalar_one()
        episode.deleted_at = datetime.now(timezone.utc)
        session.commit()

    assert load_episode_snapshot(session_factory, PUBLISHED_SLUG) is None


def test_company_ids_are_deduped(session_factory):
    from app.models import PodcastEpisode

    with session_factory() as session:
        episode = session.execute(
            select(PodcastEpisode).where(PodcastEpisode.slug == PUBLISHED_SLUG)
        ).scalar_one()
        session.add(
            PodcastGuest(
                org_id=ORG_ID,
                site_id=SITE_ID,
                episode_id=episode.id,
                display_name="重复企业嘉宾",
                job_title="顾问",
                role="嘉宾",
                company_id="co-1001",
                position=9,
            )
        )
        session.commit()

    snapshot = load_episode_snapshot(session_factory, PUBLISHED_SLUG)
    assert snapshot.company_ids == ("co-1001", "co-1002", "co-1003")


def test_soft_deleted_children_are_skipped(session_factory):
    with session_factory() as session:
        from app.models import PodcastEpisode

        episode = session.execute(
            select(PodcastEpisode).where(PodcastEpisode.slug == PUBLISHED_SLUG)
        ).scalar_one()
        chapter = session.execute(
            select(PodcastChapter).where(
                PodcastChapter.episode_id == episode.id, PodcastChapter.start_sec == 312
            )
        ).scalar_one()
        chapter.deleted_at = datetime.now(timezone.utc)
        link = session.execute(
            select(PodcastExternalLink).where(PodcastExternalLink.episode_id == episode.id)
        ).scalars().first()
        link.deleted_at = datetime.now(timezone.utc)
        session.commit()

    snapshot = load_episode_snapshot(session_factory, PUBLISHED_SLUG)
    assert [chapter["start_sec"] for chapter in snapshot.chapters] == [0, 1284, 2011]
    assert len(snapshot.external_links) == 2


def test_snapshot_is_immutable_plain_data(session_factory):
    snapshot = load_episode_snapshot(session_factory, PUBLISHED_SLUG)
    assert isinstance(snapshot.chapters, tuple)
    assert uuid.UUID(snapshot.id)
    for guest in snapshot.guests:
        assert set(guest) == {"display_name", "job_title", "role", "company_id"}
