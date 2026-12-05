"""数据库装配。

- 生产：PODCAST_DATABASE_URL=postgresql+psycopg://...（PostgreSQL 16）
- 本机演示 / 单测：sqlite:///...（同一套 SQLAlchemy 模型与迁移）
"""

from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.models import Base


def ensure_sqlite_parent(database_url: str) -> None:
    """sqlite:///./var/x.db 这种相对路径，先把目录建出来，否则连库就报错。"""
    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        return
    raw = database_url[len(prefix):]
    if raw.startswith(":memory:"):
        return
    path = Path(raw)
    if path.parent and str(path.parent) not in ("", "."):
        path.parent.mkdir(parents=True, exist_ok=True)


def build_engine(database_url: str, *, echo: bool = False) -> Engine:
    ensure_sqlite_parent(database_url)
    connect_args: dict = {}
    if database_url.startswith("sqlite"):
        # 单测里多线程（TestClient 线程池）访问同一个文件库，需要放开线程检查；
        # 生产是 PostgreSQL，不受影响。
        connect_args = {"check_same_thread": False}
    return create_engine(database_url, echo=echo, future=True, connect_args=connect_args)


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


def create_all(engine: Engine) -> None:
    Base.metadata.create_all(engine)


def drop_all(engine: Engine) -> None:
    Base.metadata.drop_all(engine)


def default_database_url() -> str:
    return os.environ.get("PODCAST_DATABASE_URL", "sqlite:///./var/podcast.db")
