"""应用装配。

本单只对外暴露一个小程序端只读接口，写接口由其它工单负责。
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import episodes
from app.config import Settings
from app.db import build_engine, build_session_factory, create_all
from app.errors import install_error_handlers
from app.services.stub_client import StubClient
from app.services.stubs import router as stubs_router

logger = logging.getLogger("podcast")

API_DESCRIPTION = """\
会员空间平台 · 创始人播客栏目（小程序端）只读接口。

- 详情聚合：基本信息、rich-text 摘要、章节、嘉宾卡（含会员企业摘要）、相关推荐、合作披露、播放信息、外部收听链接。
- 摘要由服务端把 Markdown 转成小程序 rich-text 节点数组，并在服务端剔除脚本、事件属性与外链图片。
- 相关推荐依赖活动/课程/商机三个上游，单次调用 800ms 超时；超时的块返回空数组，不影响主体。
- 未发布、已下架、已归档、不存在的节目统一返回 404，`code=EPISODE_UNAVAILABLE`。

错误体统一为 `{"code": "...", "message": "...", "detail": ...}`。
"""

TAGS_METADATA = [
    {"name": "mini-podcast", "description": "小程序端播客接口（只读）"},
    {"name": "stubs", "description": "本单自带的上游接口桩，仅联调用；上线时指向真实网关"},
]


def create_app(
    settings: Settings | None = None,
    *,
    session_factory=None,
    stub_transport=None,
    member_transport=None,
    create_schema: bool = False,
) -> FastAPI:
    settings = settings or Settings.from_env()

    engine = None
    if session_factory is None:
        engine = build_engine(settings.database_url)
        if create_schema:
            create_all(engine)
        session_factory = build_session_factory(engine)

    related_client = StubClient(
        settings.stub_base_url,
        settings.related_timeout_ms,
        transport=stub_transport,
    )
    member_client = StubClient(
        settings.stub_base_url,
        settings.member_timeout_ms,
        transport=member_transport,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info(
            "startup service=%s db=%s related_timeout_ms=%d",
            settings.service_name,
            settings.database_url.split("://", 1)[0],
            settings.related_timeout_ms,
        )
        try:
            yield
        finally:
            await related_client.aclose()
            await member_client.aclose()
            if engine is not None:
                engine.dispose()

    app = FastAPI(
        title="会员空间平台 · 创始人播客 · 节目详情接口",
        version="1.0.0",
        description=API_DESCRIPTION,
        openapi_tags=TAGS_METADATA,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.session_factory = session_factory
    app.state.engine = engine
    app.state.related_client = related_client
    app.state.member_client = member_client

    install_error_handlers(app)
    app.include_router(episodes.router, prefix=settings.api_prefix, tags=["mini-podcast"])
    app.include_router(stubs_router)

    @app.get("/healthz", tags=["ops"], summary="存活探针")
    async def healthz() -> dict:
        return {"status": "ok", "service": settings.service_name}

    return app


app = create_app()
