"""详情聚合接口的正向用例：返回块齐全、字段形状对、顺序稳定。"""

from __future__ import annotations

import pytest

from tests.conftest import (
    EMBED_SLUG,
    PUBLISHED_SLUG,
    load_json,
)

DETAIL = "/api/mini/podcast/episodes"


async def test_published_episode_returns_basic_info(client):
    response = await client.get(f"{DETAIL}/{PUBLISHED_SLUG}")
    assert response.status_code == 200
    body = response.json()

    assert body["slug"] == PUBLISHED_SLUG
    assert body["title"] == "供应链协同：把交期从 45 天压到 21 天"
    assert body["subtitle"].startswith("第 42 期")
    assert body["cover_url"].startswith("https://cdn.example-podcast.test/covers/")
    assert body["channel"] == {"id": "ch-founder-talk", "name": "创始人播客"}
    assert body["duration_sec"] == 2634
    assert body["published_at"].startswith("2026-11-18T10:00:00")


async def test_chapters_keep_start_sec_and_order(client):
    body = (await client.get(f"{DETAIL}/{PUBLISHED_SLUG}")).json()
    chapters = body["chapters"]
    assert [chapter["start_sec"] for chapter in chapters] == [0, 312, 1284, 2011]
    assert chapters[1]["title"] == "45 天交期是怎么算出来的"
    assert all(set(chapter) == {"start_sec", "title"} for chapter in chapters)


async def test_guests_carry_company_summary(client):
    body = (await client.get(f"{DETAIL}/{PUBLISHED_SLUG}")).json()
    guests = body["guests"]
    assert [guest["display_name"] for guest in guests] == ["林岸", "周予同", "陈默"]
    assert guests[0]["role"] == "主持人"
    assert guests[1]["job_title"] == "供应链负责人"

    company = guests[0]["company"]
    assert company["id"] == "co-1001"
    assert company["short_name"] == "示例智造"
    assert company["logo_url"].endswith("/logo/co-1001.png")
    assert company["certification_level"] == "A"
    # 上游给 7 个标签，接口只回前 5 个
    assert len(company["capability_tags"]) == 5
    assert company["capability_tags"][0] == "精密加工"


async def test_related_items_only_public_or_signup(client):
    body = (await client.get(f"{DETAIL}/{PUBLISHED_SLUG}")).json()
    items = body["related_items"]

    assert len(items) == 6
    assert {item["type"] for item in items} == {"activity", "course", "opportunity"}
    assert {item["status"] for item in items} <= {"published", "registration_open", "public", "enrolling"}
    ids = {item["id"] for item in items}
    # 不可用的直接丢弃
    assert not (ids & {"act-2003", "act-2004", "crs-3003", "opp-4002", "opp-4003"})


async def test_related_items_sorted_by_start_at(client):
    body = (await client.get(f"{DETAIL}/{PUBLISHED_SLUG}")).json()
    starts = [item["start_at"] for item in body["related_items"]]
    assert starts == sorted(starts)
    assert body["related_items"][0]["id"] == "opp-4001"
    assert body["related_items"][-1]["id"] == "opp-4004"


async def test_disclosure_and_external_links(client):
    body = (await client.get(f"{DETAIL}/{PUBLISHED_SLUG}")).json()
    assert "场地支持" in body["disclosure"]
    platforms = [link["platform"] for link in body["external_links"]]
    assert platforms == ["小宇宙", "Apple Podcasts", "QQ 音乐"]
    assert all(link["url"].startswith("https://") for link in body["external_links"])


async def test_self_hosted_play_returns_api_path(client):
    body = (await client.get(f"{DETAIL}/{PUBLISHED_SLUG}")).json()
    play = body["play"]
    assert play["mode"] == "self_hosted"
    assert play["stream_path"] == f"/api/mini/podcast/episodes/{PUBLISHED_SLUG}/stream"
    assert play["stream_expires_in_sec"] == 300


async def test_external_embed_play_returns_platform_and_url(client):
    body = (await client.get(f"{DETAIL}/{EMBED_SLUG}")).json()
    play = body["play"]
    assert play == {
        "mode": "external_embed",
        "platform": "小宇宙",
        "external_url": "https://www.example-podcast.test/embed/ep-043",
    }


async def test_summary_is_rich_text_node_array(client):
    body = (await client.get(f"{DETAIL}/{PUBLISHED_SLUG}")).json()
    summary = body["summary"]
    assert isinstance(summary, list) and summary
    for node in summary:
        assert node["type"] in {"node", "text"}
        if node["type"] == "node":
            assert node["name"]
            assert isinstance(node["attrs"], dict)
            assert isinstance(node["children"], list)

    names = [node["name"] for node in summary]
    assert "h2" in names
    assert "ul" in names
    assert "blockquote" in names


async def test_healthz(client):
    response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.parametrize("slug", [PUBLISHED_SLUG, EMBED_SLUG])
async def test_fixture_episodes_are_all_served(client, slug):
    response = await client.get(f"{DETAIL}/{slug}")
    assert response.status_code == 200


def test_fixture_file_is_fictional():
    """交付里不允许出现真实个人信息：fixture 只用 .test 域名与示例企业名。"""
    raw = load_json("stub_member_companies.json")
    for item in raw["items"]:
        assert item["short_name"].startswith("示例")
        assert item["email"].endswith(".test")
