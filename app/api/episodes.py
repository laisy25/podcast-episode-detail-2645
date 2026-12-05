"""节目详情接口。

GET {prefix}/episodes/{slug}          聚合详情
GET {prefix}/episodes/{slug}/stream   self_hosted 的播放地址（现签）
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import time

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import RedirectResponse

from app.errors import episode_unavailable
from app.models import EpisodeStatus
from app.repository import EpisodeSnapshot, load_episode_snapshot
from app.serializers import scan_contact_leaks, serialize_episode
from app.services.related import fetch_guest_companies, fetch_related_items

logger = logging.getLogger("podcast.api")

router = APIRouter()

STREAM_TTL_SECONDS = 300


def _sign_stream_url(base_url: str, object_key: str, expires_at: int) -> str:
    """对对象存储地址做一次 HMAC 现签（真实网关换成客户自己的鉴权方式）。"""
    secret = os.environ.get("PODCAST_STREAM_SIGN_SECRET", "")
    url = f"{base_url.rstrip('/')}/{object_key.lstrip('/')}?exp={expires_at}"
    if secret:
        signature = hmac.new(
            secret.encode("utf-8"),
            f"{object_key}:{expires_at}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()[:32]
        url = f"{url}&sig={signature}"
    return url


async def _load(snapshot_factory, slug: str) -> EpisodeSnapshot | None:
    return await run_in_threadpool(load_episode_snapshot, snapshot_factory, slug)


@router.get(
    "/episodes/{slug}",
    summary="节目详情聚合（小程序端）",
    response_description="基本信息 + rich-text 摘要 + 章节 + 嘉宾卡 + 相关推荐 + 播放信息",
    responses={
        200: {"description": "OK"},
        404: {"description": "未发布 / 已下架 / 已归档 / 不存在，code=EPISODE_UNAVAILABLE"},
    },
)
async def get_episode_detail(slug: str, request: Request) -> dict:
    state = request.app.state
    settings = state.settings

    snapshot = await run_in_threadpool(load_episode_snapshot, state.session_factory, slug)
    if snapshot is None or snapshot.status != EpisodeStatus.PUBLISHED:
        raise episode_unavailable()

    # 三个推荐来源并发、各自 800ms；会员企业批量一次。
    related_items, companies = await _gather_related(state, snapshot)

    payload = serialize_episode(
        snapshot,
        related_items=related_items,
        companies=companies,
        settings=settings,
    )

    leaks = scan_contact_leaks(payload)
    if leaks:  # pragma: no cover - 白名单生效时不会进
        logger.critical("contact field leaked in response slug=%s paths=%s", slug, leaks)

    return payload


async def _gather_related(state, snapshot: EpisodeSnapshot) -> tuple[list[dict], dict]:
    import asyncio

    related_client = state.related_client
    member_client = state.member_client
    return await asyncio.gather(
        fetch_related_items(related_client, state.settings.related_limit),
        fetch_guest_companies(member_client, snapshot.company_ids),
    )


@router.get(
    "/episodes/{slug}/stream",
    summary="self_hosted 播放地址（302 到现签的媒体地址）",
    responses={302: {"description": "带签名的媒体地址"}, 404: {"description": "EPISODE_UNAVAILABLE"}},
)
async def get_episode_stream(slug: str, request: Request) -> RedirectResponse:
    state = request.app.state
    snapshot = await run_in_threadpool(load_episode_snapshot, state.session_factory, slug)
    if snapshot is None or snapshot.status != EpisodeStatus.PUBLISHED:
        raise episode_unavailable()
    if snapshot.play_mode != "self_hosted" or not snapshot.stream_object_key:
        raise episode_unavailable("该节目不在本站播放")

    expires_at = int(time.time()) + STREAM_TTL_SECONDS
    url = _sign_stream_url(
        state.settings.stream_base_url,
        snapshot.stream_object_key,
        expires_at,
    )
    return RedirectResponse(url=url, status_code=302)
