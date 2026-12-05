"""相关推荐聚合。

规则（对应本单验收 3）：
- 活动、课程、商机三个上游各自 800ms 超时，并发发出；
- 任一块超时 → 该块为空数组，其它块与主体照常返回；
- 只保留「仍处于公开或报名中」的条目，不可用的直接丢弃，最多 6 条。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from app.services.stub_client import StubClient


@dataclass(frozen=True)
class RelatedSource:
    item_type: str
    path: str
    allowed_statuses: tuple[str, ...]


SOURCES: tuple[RelatedSource, ...] = (
    RelatedSource("activity", "/related/activities", ("published", "registration_open")),
    RelatedSource("course", "/related/courses", ("public", "enrolling")),
    RelatedSource("opportunity", "/related/opportunities", ("public",)),
)

DEFAULT_LIMIT = 6


def _normalise(source: RelatedSource, raw: dict) -> dict | None:
    status = str(raw.get("status") or "")
    if status not in source.allowed_statuses:
        return None
    item_id = raw.get("id")
    title = raw.get("title")
    if not item_id or not title:
        return None
    return {
        "type": source.item_type,
        "id": str(item_id),
        "title": str(title),
        "status": status,
        "start_at": raw.get("start_at"),
        "url_path": raw.get("url_path"),
    }


async def fetch_related_items(client: StubClient, limit: int = DEFAULT_LIMIT) -> list[dict]:
    """并发拉三个来源；超时源按空数组处理。"""
    payloads = await asyncio.gather(
        *(client.get_json(source.path) for source in SOURCES),
        return_exceptions=True,
    )

    items: list[dict] = []
    for source, payload in zip(SOURCES, payloads):
        if not isinstance(payload, dict):
            continue
        for raw in payload.get("items") or []:
            if not isinstance(raw, dict):
                continue
            normalised = _normalise(source, raw)
            if normalised is not None:
                items.append(normalised)

    # 先按开始时间，再按 id，保证同一份数据每次顺序一致（小程序端不会跳来跳去）
    items.sort(key=lambda item: (str(item.get("start_at") or ""), item["id"]))
    return items[: max(0, limit)]


async def fetch_guest_companies(client: StubClient, company_ids: tuple[str, ...]) -> dict[str, dict]:
    """一次批量取企业摘要；超时返回空 dict（嘉宾卡仍返回，company 为 null）。"""
    if not company_ids:
        return {}
    payload = await client.get_json("/member/companies", {"ids": ",".join(company_ids)})
    if not isinstance(payload, dict):
        return {}
    companies: dict[str, dict] = {}
    for raw in payload.get("items") or []:
        if isinstance(raw, dict) and raw.get("id"):
            companies[str(raw["id"])] = raw
    return companies
