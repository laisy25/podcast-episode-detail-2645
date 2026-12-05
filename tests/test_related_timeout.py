"""验收 3：相关推荐接口桩延迟 2 秒时，详情仍在 1 秒内返回且 related_items 为空。

上游延迟是用 httpx.MockTransport 在**真实客户端代码路径**上注入的：
请求真的发出了、800ms 超时是真的触发了，只是上游在自己的 handler 里 sleep 2 秒。
"""

from __future__ import annotations

import time

import pytest

from tests.conftest import PUBLISHED_SLUG, make_stub_handler

DETAIL = "/api/mini/podcast/episodes"
BUDGET_SECONDS = 1.0
TIMEOUT_MS = 800


async def _timed_get(client, slug: str = PUBLISHED_SLUG):
    started = time.perf_counter()
    response = await client.get(f"{DETAIL}/{slug}")
    return response, time.perf_counter() - started


async def test_related_stub_2s_delay_keeps_detail_under_1s(make_client):
    client, app = await make_client(make_stub_handler(related_delay_ms=2000))

    response, elapsed = await _timed_get(client)

    assert response.status_code == 200
    body = response.json()
    assert body["related_items"] == []
    assert elapsed < BUDGET_SECONDS, f"详情接口耗时 {elapsed:.3f}s，超过 1s 预算"

    # 主体不受影响
    assert body["title"].startswith("供应链协同")
    assert len(body["chapters"]) == 4
    assert len(body["guests"]) == 3
    assert body["play"]["mode"] == "self_hosted"

    # 三个来源都真的超时了，而不是被短路跳过
    stats = app.state.related_client.stats
    assert len(stats) == 3
    assert all(not stat.ok and stat.reason == "timeout" for stat in stats)
    assert all(TIMEOUT_MS - 100 <= stat.elapsed_ms <= TIMEOUT_MS + 400 for stat in stats)


async def test_single_slow_source_only_drops_that_block(make_client):
    client, _ = await make_client(make_stub_handler(per_source_delay_ms={"activities": 2000}))

    response, elapsed = await _timed_get(client)

    assert response.status_code == 200
    assert elapsed < BUDGET_SECONDS
    items = response.json()["related_items"]
    types = {item["type"] for item in items}
    assert types == {"course", "opportunity"}
    assert len(items) == 4


async def test_slow_member_module_degrades_company_cards_only(make_client):
    client, app = await make_client(make_stub_handler(member_delay_ms=2000))

    response, elapsed = await _timed_get(client)

    assert response.status_code == 200
    assert elapsed < BUDGET_SECONDS
    body = response.json()
    assert len(body["guests"]) == 3
    assert all(guest["company"] is None for guest in body["guests"])
    # 推荐位没被会员模块拖累
    assert len(body["related_items"]) == 6
    member_stats = app.state.member_client.stats
    assert len(member_stats) == 1
    assert member_stats[0].reason == "timeout"


async def test_upstream_500_degrades_to_empty_block(make_client):
    client, _ = await make_client(make_stub_handler(fail_paths=("courses",)))

    response, elapsed = await _timed_get(client)

    assert response.status_code == 200
    assert elapsed < BUDGET_SECONDS
    items = response.json()["related_items"]
    assert {item["type"] for item in items} == {"activity", "opportunity"}
    assert len(items) == 4


async def test_fast_upstream_is_fast(make_client):
    client, _ = await make_client(make_stub_handler())
    response, elapsed = await _timed_get(client)
    assert response.status_code == 200
    assert len(response.json()["related_items"]) == 6
    assert elapsed < 0.5


async def test_related_items_are_truncated_to_six(make_client):
    """9 条可用候选，只回 6 条：超出的按 (start_at, id) 排在后面被丢弃。"""
    client, _ = await make_client(make_stub_handler(extra_activities=3))

    response, elapsed = await _timed_get(client)

    assert response.status_code == 200
    items = response.json()["related_items"]
    assert len(items) == 6
    ids = [item["id"] for item in items]
    assert ids[:3] == ["act-9100", "act-9101", "act-9102"]
    # 第 7 条起（原列表末尾的商机）被丢弃
    assert "opp-4004" not in ids


@pytest.mark.parametrize("delay_ms", [1500, 2000])
async def test_budget_holds_for_various_upstream_delays(make_client, delay_ms):
    client, _ = await make_client(make_stub_handler(related_delay_ms=delay_ms))
    response, elapsed = await _timed_get(client)
    assert response.status_code == 200
    assert response.json()["related_items"] == []
    assert elapsed < BUDGET_SECONDS
