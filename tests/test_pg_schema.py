"""真 PostgreSQL + 真 Alembic 迁移的验收（未配置 DSN 时自动跳过）。

    export PODCAST_TEST_PG_DSN=postgresql+psycopg://postgres@127.0.0.1:55432/podcast
    python -m pytest tests/test_pg_schema.py

跑的是「迁移建表 → 真库写入 → 接口返回 → 迁移回滚」整条链路，
用来证明本单不是只在 SQLite 上能跑。
"""

from __future__ import annotations

import json
import os
import uuid
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from app.db import build_session_factory
from app.main import create_app
from app.config import Settings
from tests.conftest import EPISODES, PUBLISHED_SLUG, UNPUBLISHED_SLUG, make_stub_handler
from scripts.seed_demo import seed as seed_database

ROOT = Path(__file__).resolve().parent.parent
DSN = os.environ.get("PODCAST_TEST_PG_DSN", "").strip()

pytestmark = pytest.mark.skipif(not DSN, reason="未设置 PODCAST_TEST_PG_DSN，跳过真 PostgreSQL 用例")

EXPECTED_TABLES = {
    "podcast_episode",
    "podcast_chapter",
    "podcast_guest",
    "podcast_external_link",
}


def _alembic_config(dsn: str) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    os.environ["PODCAST_DATABASE_URL"] = dsn
    return cfg


@contextmanager
def fresh_schema(dsn: str):
    cfg = _alembic_config(dsn)
    command.upgrade(cfg, "head")
    try:
        yield cfg
    finally:
        command.downgrade(cfg, "base")


def test_postgresql_migration_and_detail_endpoint():
    engine = create_engine(DSN, future=True)
    try:
        with fresh_schema(DSN):
            tables = set(inspect(engine).get_table_names())
            assert EXPECTED_TABLES <= tables
            with engine.connect() as conn:
                columns = {col["name"] for col in inspect(engine).get_columns("podcast_episode")}
                assert {"id", "org_id", "site_id", "created_at", "created_by", "updated_at", "deleted_at"} <= columns
                version = conn.execute(text("select version()")).scalar_one()
                assert "PostgreSQL" in version

            # 真库写入（迁移建的表，不再 create_all）
            seed_database(DSN, EPISODES, reset=False, create_schema=False)

            factory = build_session_factory(engine)
            settings = Settings(
                database_url=DSN,
                stub_base_url="http://stub.test/api/stubs",
                image_host_allowlist=("cdn.example-podcast.test",),
            )
            transport = httpx.MockTransport(make_stub_handler())
            app = create_app(
                settings,
                session_factory=factory,
                stub_transport=transport,
                member_transport=transport,
            )

            async def call():
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url="http://pg.test",
                    trust_env=False,
                ) as ac:
                    ok = await ac.get(f"/api/mini/podcast/episodes/{PUBLISHED_SLUG}")
                    down = await ac.get(f"/api/mini/podcast/episodes/{UNPUBLISHED_SLUG}")
                    return ok, down

            import asyncio

            ok, down = asyncio.run(call())
            assert ok.status_code == 200
            body = ok.json()
            assert body["title"].startswith("供应链协同")
            assert len(body["related_items"]) == 6
            raw = json.dumps(body, ensure_ascii=False)
            assert "13800000001" not in raw
            assert "example_wechat" not in raw
            assert down.status_code == 404
            assert down.json()["code"] == "EPISODE_UNAVAILABLE"

        # 回滚后表应全部消失
        assert not (EXPECTED_TABLES & set(inspect(engine).get_table_names()))
    finally:
        engine.dispose()


def test_postgresql_unique_slug_index_is_enforced():
    from sqlalchemy import insert
    from sqlalchemy.exc import IntegrityError

    from scripts.seed_demo import ORG_ID, SITE_ID

    engine = create_engine(DSN, future=True)
    try:
        with fresh_schema(DSN):
            seed_database(DSN, EPISODES, reset=False, create_schema=False)
            statement = text(
                """
                INSERT INTO podcast_episode
                    (id, org_id, site_id, created_at, created_by, updated_at,
                     slug, title, channel_id, channel_name, duration_sec, status,
                     summary_markdown, disclosure_text, play_mode)
                VALUES
                    (:id, :org_id, :site_id, now(), 'tester', now(),
                     :slug, '重复 slug', 'ch', '频道', 0, 'published', '', '', 'self_hosted')
                """
            )
            with pytest.raises(IntegrityError):
                with engine.begin() as conn:
                    conn.execute(
                        statement,
                        {
                            "id": uuid.uuid4(),
                            "org_id": ORG_ID,
                            "site_id": SITE_ID,
                            "slug": PUBLISHED_SLUG,
                        },
                    )
    finally:
        engine.dispose()
