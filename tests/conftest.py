"""pytest 公共夹具。

原则：测试不依赖外部网络、不依赖本机数据库文件，唯一例外是
PODCAST_TEST_PG_DSN 存在时额外跑一遍「真 PostgreSQL + 真迁移」。
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest
import pytest_asyncio

from app.config import Settings
from app.db import build_engine, build_session_factory
from app.main import create_app
from scripts.seed_demo import seed as seed_database

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures"
EPISODES = FIXTURES / "episodes.json"
ALLOWED_IMAGE_HOSTS = ("cdn.example-podcast.test",)

PUBLISHED_SLUG = "ep-042-supply-chain-2026"
EMBED_SLUG = "ep-043-overseas-expansion"
DRAFT_SLUG = "ep-044-draft-topic"
UNPUBLISHED_SLUG = "ep-041-old-season"
ARCHIVED_SLUG = "ep-030-archived-pilot"


def load_json(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def make_settings(database_url: str, **overrides: Any) -> Settings:
    base = dict(
        database_url=database_url,
        stub_base_url="http://stub.test/api/stubs",
        stream_base_url="https://media.example-podcast.test/podcast",
        related_timeout_ms=800,
        member_timeout_ms=800,
        related_limit=6,
        image_host_allowlist=ALLOWED_IMAGE_HOSTS,
    )
    base.update(overrides)
    return Settings(**base)


def make_stub_handler(
    *,
    related_delay_ms: int = 0,
    member_delay_ms: int = 0,
    fail_paths: tuple[str, ...] = (),
    per_source_delay_ms: dict | None = None,
    extra_activities: int = 0,
) -> Callable[[httpx.Request], httpx.Response]:
    """模拟上游网关：数据来自 fixtures，可按来源注入延迟/失败/额外条目。

    保持行为与 app/services/stubs.py 一致，但跑在测试进程内，
    这样「上游慢 2 秒」不占真实端口，也不受 machine 负载影响。
    """
    related = load_json("stub_related.json")
    companies = load_json("stub_member_companies.json")
    per_source_delay_ms = per_source_delay_ms or {}

    activities = list(related["activities"])
    if extra_activities:
        # 排在已有条目之前，用来验证「最多 6 条」的截断真的发生在末尾
        activities = [
            {
                "id": f"act-91{index:02d}",
                "title": f"额外活动 {index}",
                "status": "published",
                "start_at": f"2026-12-0{index + 1}T09:00:00+08:00",
                "url_path": f"/activities/act-91{index:02d}",
                "summary": "压测截断用",
            }
            for index in range(extra_activities)
        ] + activities

    async def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        source = path.rsplit("/", 1)[-1]
        delay_ms = per_source_delay_ms.get(source, 0)
        if "/member/" in path:
            delay_ms = member_delay_ms or delay_ms
        elif related_delay_ms:
            delay_ms = related_delay_ms
        if delay_ms:
            await asyncio.sleep(delay_ms / 1000)
        if source in fail_paths:
            return httpx.Response(500, json={"code": "UPSTREAM_ERROR"})

        if path.endswith("/related/activities"):
            return httpx.Response(200, json={"items": activities})
        if path.endswith("/related/courses"):
            return httpx.Response(200, json={"items": related["courses"]})
        if path.endswith("/related/opportunities"):
            return httpx.Response(200, json={"items": related["opportunities"]})
        if path.endswith("/member/companies"):
            wanted = request.url.params.get("ids", "")
            ids = [part for part in wanted.split(",") if part]
            items = companies["items"] if not ids else [
                item for item in companies["items"] if item["id"] in ids
            ]
            return httpx.Response(200, json={"items": items})
        return httpx.Response(404, json={"code": "NOT_FOUND"})

    return handler


@pytest.fixture()
def database_url(tmp_path: Path) -> str:
    return f"sqlite:///{(tmp_path / 'podcast.db').as_posix()}"


@pytest.fixture()
def seeded(database_url: str) -> str:
    seed_database(database_url, EPISODES)
    return database_url


@pytest.fixture()
def session_factory(seeded: str):
    engine = build_engine(seeded)
    factory = build_session_factory(engine)
    yield factory
    engine.dispose()


def build_app(settings: Settings, *, handler=None, session_factory=None, stub_transport=None):
    transport = stub_transport or httpx.MockTransport(handler or make_stub_handler())
    return create_app(
        settings,
        session_factory=session_factory,
        stub_transport=transport,
        member_transport=transport,
    )


@pytest_asyncio.fixture()
async def client(seeded: str, session_factory):
    """默认上游（不发延迟）的客户端。"""
    app = build_app(make_settings(seeded), session_factory=session_factory)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest_asyncio.fixture()
async def make_client(seeded: str, session_factory):
    """按需构造客户端（可注入慢/坏的上游），返回 (client, app)。"""
    opened: list[httpx.AsyncClient] = []

    async def factory(handler) -> tuple[httpx.AsyncClient, Any]:
        app = build_app(make_settings(seeded), handler=handler, session_factory=session_factory)
        ac = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            trust_env=False,
        )
        opened.append(ac)
        return ac, app

    yield factory

    for ac in opened:
        await ac.aclose()


@pytest.fixture(scope="session")
def pg_dsn() -> str | None:
    dsn = os.environ.get("PODCAST_TEST_PG_DSN")
    return dsn.strip() if dsn else None
