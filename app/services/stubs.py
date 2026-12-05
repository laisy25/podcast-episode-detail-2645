"""依赖工单的接口桩（本单可独立跑）。

真实上线时这些路径由其它工单提供，本仓库只负责：
1. 让详情接口在「上游还没好」时也能联调；
2. 把上游契约（字段名、状态枚举）写死在这里，作为对接点的可执行说明。

上游替换方式：把 PODCAST_STUB_BASE_URL 指向真实网关即可，客户端无需改代码。
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi import APIRouter, Query, Request

FIXTURE_DIR = Path(__file__).resolve().parent.parent.parent / "fixtures"

# 上游返回里确实带联系字段，我们的序列化器用白名单把它挡在外面（验收 1）。
MEMBER_COMPANY_CONTACT_FIELDS = ("contact_person", "phone", "mobile", "wechat", "email")

RELATED_STATUS_ALLOWLIST = {
    "activities": ("published", "registration_open"),
    "courses": ("public", "enrolling"),
    "opportunities": ("public",),
}

router = APIRouter(prefix="/api/stubs", tags=["stubs"])


def _load(name: str) -> dict:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


def _related_payload() -> dict:
    return _load("stub_related.json")


def _member_payload() -> dict:
    return _load("stub_member_companies.json")


async def _maybe_delay(request: Request, kind: str) -> None:
    """仅联调用的变慢开关：请求头 X-Stub-Delay-Ms 优先，其次环境变量。"""
    header = request.headers.get("X-Stub-Delay-Ms")
    delay_ms = 0
    if header and header.strip().isdigit():
        delay_ms = int(header.strip())
    else:
        settings = getattr(request.app.state, "settings", None)
        if settings is not None:
            delay_ms = (
                settings.related_stub_delay_ms if kind == "related" else settings.member_stub_delay_ms
            )
    if delay_ms > 0:
        await asyncio.sleep(delay_ms / 1000)


@router.get("/related/activities", summary="接口桩：公开/报名中的活动")
async def stub_activities(request: Request, limit: int = Query(10, ge=1, le=50)) -> dict:
    await _maybe_delay(request, "related")
    items = _related_payload()["activities"][:limit]
    return {"items": items}


@router.get("/related/courses", summary="接口桩：公开/报名中的课程")
async def stub_courses(request: Request, limit: int = Query(10, ge=1, le=50)) -> dict:
    await _maybe_delay(request, "related")
    items = _related_payload()["courses"][:limit]
    return {"items": items}


@router.get("/related/opportunities", summary="接口桩：公开商机")
async def stub_opportunities(request: Request, limit: int = Query(10, ge=1, le=50)) -> dict:
    await _maybe_delay(request, "related")
    items = _related_payload()["opportunities"][:limit]
    return {"items": items}


@router.get("/member/companies", summary="接口桩：会员企业摘要（含联系字段，供白名单测试）")
async def stub_member_companies(request: Request, ids: str = Query("")) -> dict:
    await _maybe_delay(request, "member")
    wanted = [item.strip() for item in ids.split(",") if item.strip()]
    companies = _member_payload()["items"]
    if wanted:
        companies = [item for item in companies if item["id"] in wanted]
    return {"items": companies}
