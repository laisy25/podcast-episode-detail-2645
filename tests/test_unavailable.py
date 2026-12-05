"""验收 2：未发布 / 已下架 / 已归档 / 不存在 → 404 且 code=EPISODE_UNAVAILABLE。"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.models import PodcastEpisode
from tests.conftest import ARCHIVED_SLUG, DRAFT_SLUG, EMBED_SLUG, PUBLISHED_SLUG, UNPUBLISHED_SLUG

DETAIL = "/api/mini/podcast/episodes"
CODE = "EPISODE_UNAVAILABLE"


@pytest.mark.parametrize(
    ("slug", "reason"),
    [
        (DRAFT_SLUG, "未发布"),
        (UNPUBLISHED_SLUG, "已下架"),
        (ARCHIVED_SLUG, "已归档"),
        ("ep-not-exist-999", "不存在"),
    ],
)
async def test_unavailable_episodes_return_404(client, slug, reason):
    response = await client.get(f"{DETAIL}/{slug}")
    assert response.status_code == 404, reason
    body = response.json()
    assert body["code"] == CODE
    assert body["message"]


async def test_error_body_shape_is_stable(client):
    body = (await client.get(f"{DETAIL}/{DRAFT_SLUG}")).json()
    assert set(body) <= {"code", "message", "detail", "request_id"}
    assert body["code"] == CODE


async def test_404_does_not_leak_draft_content(client):
    response = await client.get(f"{DETAIL}/{DRAFT_SLUG}")
    assert "组织能力建设" not in response.text
    assert "ep-044" not in response.text


async def test_soft_deleted_episode_is_404(client, session_factory):
    with session_factory() as session:
        episode = session.execute(
            select(PodcastEpisode).where(PodcastEpisode.slug == PUBLISHED_SLUG)
        ).scalar_one()
        episode.deleted_at = datetime.now(timezone.utc)
        session.commit()

    assert (await client.get(f"{DETAIL}/{PUBLISHED_SLUG}")).status_code == 404


async def test_stream_endpoint_404_for_unavailable(client):
    response = await client.get(f"{DETAIL}/{UNPUBLISHED_SLUG}/stream")
    assert response.status_code == 404
    assert response.json()["code"] == CODE


async def test_stream_endpoint_404_for_external_embed(client):
    response = await client.get(f"{DETAIL}/{EMBED_SLUG}/stream", follow_redirects=False)
    assert response.status_code == 404
    assert response.json()["code"] == CODE


async def test_stream_endpoint_redirects_for_self_hosted(client):
    response = await client.get(f"{DETAIL}/{PUBLISHED_SLUG}/stream", follow_redirects=False)
    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith("https://media.example-podcast.test/podcast/episodes/2026/ep-042/")
    assert "exp=" in location


async def test_unknown_route_returns_404_not_500(client):
    response = await client.get(f"{DETAIL}/{PUBLISHED_SLUG}/chapters")
    assert response.status_code == 404
