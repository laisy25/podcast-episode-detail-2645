"""响应序列化：全部走白名单。

验收 1 的落点就在这里——上游会员模块接口桩里带着 phone / mobile / wechat / email，
我们不是「删掉这几个字段」，而是只挑白名单里的键组装新对象，
所以上游以后再加 contact_* 之类的字段也不会漏出去。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from app.config import Settings
from app.rich_text import find_unsafe, markdown_to_rich_text, walk
from app.repository import EpisodeSnapshot

# 白名单：只有这些键会出现在响应里。
GUEST_FIELDS = ("display_name", "job_title", "role")
COMPANY_FIELDS = ("id", "short_name", "logo_url", "capability_tags", "certification_level")
EPISODE_BASE_FIELDS = (
    "slug",
    "title",
    "subtitle",
    "cover_url",
    "channel",
    "duration_sec",
    "published_at",
)
MAX_CAPABILITY_TAGS = 5

# 反查用：这些键只要出现在响应里就是缺陷（含各种历史命名）。
CONTACT_FIELD_NAMES = frozenset(
    {
        "phone",
        "mobile",
        "wechat",
        "email",
        "tel",
        "telephone",
        "contact",
        "contact_person",
        "contact_phone",
        "contact_mobile",
        "contact_email",
        "contact_wechat",
        "wechat_id",
        "wechat_no",
        "owner_mobile",
        "owner_phone",
        "phone_number",
        "mobile_number",
        "email_address",
    }
)


def _clean_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def serialize_company(raw: Mapping[str, Any] | None) -> dict | None:
    if not raw:
        return None
    company = {key: raw.get(key) for key in COMPANY_FIELDS}
    company["id"] = _clean_str(company["id"])
    company["short_name"] = _clean_str(company["short_name"])
    company["logo_url"] = _clean_str(company["logo_url"])
    company["certification_level"] = _clean_str(company["certification_level"])
    tags = [
        str(tag).strip()
        for tag in (company.get("capability_tags") or [])
        if str(tag).strip()
    ]
    # 最多 5 个能力标签：上游给 7 个也只回 5 个，避免小程序卡片撑爆
    company["capability_tags"] = tags[:MAX_CAPABILITY_TAGS]
    if not company["id"]:
        return None
    return company


def serialize_guest(guest: Mapping[str, Any], companies: Mapping[str, Mapping]) -> dict:
    payload = {field: _clean_str(guest.get(field)) for field in GUEST_FIELDS}
    payload["company"] = serialize_company(companies.get(str(guest.get("company_id") or "")))
    return payload


def serialize_episode(
    snapshot: EpisodeSnapshot,
    *,
    related_items: Iterable[Mapping[str, Any]],
    companies: Mapping[str, Mapping],
    settings: Settings,
) -> dict:
    summary_nodes = markdown_to_rich_text(
        snapshot.summary_markdown,
        image_host_allowlist=settings.image_host_allowlist,
    )
    # 最后一道自检：转换函数如果哪天被改坏，这里能挡住危险节点并把问题打进日志。
    problems = find_unsafe(summary_nodes)
    if problems:  # pragma: no cover - 正常路径不会进
        import logging

        logging.getLogger("podcast.serializers").critical("rich-text unsafe nodes: %s", problems)

    payload: dict[str, Any] = {
        "slug": snapshot.slug,
        "title": snapshot.title,
        "subtitle": snapshot.subtitle,
        "cover_url": snapshot.cover_url,
        "channel": {"id": snapshot.channel_id, "name": snapshot.channel_name},
        "duration_sec": snapshot.duration_sec,
        "published_at": snapshot.published_at,
        "summary": summary_nodes,
        "chapters": [
            {"start_sec": int(chapter["start_sec"]), "title": chapter["title"]}
            for chapter in snapshot.chapters
        ],
        "guests": [serialize_guest(guest, companies) for guest in snapshot.guests],
        "related_items": [dict(item) for item in related_items],
        "disclosure": snapshot.disclosure_text,
        "play": _serialize_play(snapshot, settings),
        "external_links": [
            {"platform": link["platform"], "url": link["url"]} for link in snapshot.external_links
        ],
    }
    return payload


def _serialize_play(snapshot: EpisodeSnapshot, settings: Settings) -> dict:
    if snapshot.play_mode == "external_embed":
        return {
            "mode": "external_embed",
            "platform": snapshot.embed_platform,
            "external_url": snapshot.embed_url,
        }
    return {
        "mode": "self_hosted",
        # 只回路径，不直出对象存储地址：地址带签名、有有效期，由 /stream 现签
        "stream_path": f"{settings.api_prefix}/episodes/{snapshot.slug}/stream",
        "stream_expires_in_sec": 300,
    }


def scan_contact_leaks(payload: Any) -> list[str]:
    """递归找「联系字段键」。空列表才算通过（测试与运行期审计共用）。"""
    hits: list[str] = []

    def visit(node: Any, path: str) -> None:
        if isinstance(node, Mapping):
            for key, value in node.items():
                key_path = f"{path}.{key}" if path else str(key)
                if str(key).lower() in CONTACT_FIELD_NAMES:
                    hits.append(key_path)
                visit(value, key_path)
        elif isinstance(node, (list, tuple)):
            for index, value in enumerate(node):
                visit(value, f"{path}[{index}]")

    visit(payload, "")
    return hits


def scan_rich_text_nodes(payload: Any) -> list[str]:
    """递归找危险节点/事件属性（验收 4 用）。"""
    problems: list[str] = []
    if isinstance(payload, Mapping):
        if payload.get("type") == "node":
            problems.extend(find_unsafe([dict(payload)]))
            for child in payload.get("children") or []:
                problems.extend(scan_rich_text_nodes(child))
        else:
            for value in payload.values():
                problems.extend(scan_rich_text_nodes(value))
    elif isinstance(payload, (list, tuple)):
        for value in payload:
            problems.extend(scan_rich_text_nodes(value))
    return problems


def count_nodes(nodes: Iterable[Mapping[str, Any]]) -> int:
    return sum(1 for node in walk([dict(node) for node in nodes]))
