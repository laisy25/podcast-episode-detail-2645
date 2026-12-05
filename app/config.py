"""运行期配置：全部来自环境变量，代码里不写死任何密钥或地址。

约定（统一技术约定第 4 条）：配置与密钥只从环境变量读取。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Mapping

DEFAULT_DATABASE_URL = "sqlite:///./var/podcast.db"
DEFAULT_STUB_BASE_URL = "http://127.0.0.1:8000/api/stubs"
DEFAULT_IMAGE_HOSTS = ("cdn.example-podcast.test", "img.example-podcast.test")


def _as_int(raw: str | None, default: int) -> int:
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        return default
    return value if value > 0 else default


def _as_tuple(raw: str | None, default: tuple[str, ...]) -> tuple[str, ...]:
    if raw is None or raw.strip() == "":
        return default
    return tuple(item.strip().lower() for item in raw.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    """一次进程启动内不变的配置快照。"""

    database_url: str = DEFAULT_DATABASE_URL
    stub_base_url: str = DEFAULT_STUB_BASE_URL
    stream_base_url: str = "https://media.example-podcast.test/podcast"
    # 相关推荐与会员模块接口桩的单次超时（毫秒）。本单验收要求 800ms。
    related_timeout_ms: int = 800
    member_timeout_ms: int = 800
    related_limit: int = 6
    # 小程序 rich-text 只允许加载白名单域名的图片（其余外链图片在服务端剔除）。
    image_host_allowlist: tuple[str, ...] = DEFAULT_IMAGE_HOSTS
    # 仅联调用：让接口桩人为变慢，用来演示/回归「超时降级」。
    related_stub_delay_ms: int = 0
    member_stub_delay_ms: int = 0
    service_name: str = "podcast-episode-detail"
    api_prefix: str = "/api/mini/podcast"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        source: Mapping[str, str] = os.environ if env is None else env
        return cls(
            database_url=(source.get("PODCAST_DATABASE_URL") or DEFAULT_DATABASE_URL).strip(),
            stub_base_url=(source.get("PODCAST_STUB_BASE_URL") or DEFAULT_STUB_BASE_URL).strip(),
            stream_base_url=(
                source.get("PODCAST_STREAM_BASE_URL") or "https://media.example-podcast.test/podcast"
            ).strip(),
            related_timeout_ms=_as_int(source.get("PODCAST_RELATED_TIMEOUT_MS"), 800),
            member_timeout_ms=_as_int(source.get("PODCAST_MEMBER_TIMEOUT_MS"), 800),
            related_limit=_as_int(source.get("PODCAST_RELATED_LIMIT"), 6),
            image_host_allowlist=_as_tuple(source.get("PODCAST_IMAGE_HOSTS"), DEFAULT_IMAGE_HOSTS),
            related_stub_delay_ms=_as_int(source.get("PODCAST_RELATED_STUB_DELAY_MS"), 0),
            member_stub_delay_ms=_as_int(source.get("PODCAST_MEMBER_STUB_DELAY_MS"), 0),
            service_name=(source.get("PODCAST_SERVICE_NAME") or "podcast-episode-detail").strip(),
            api_prefix=(source.get("PODCAST_API_PREFIX") or "/api/mini/podcast").strip(),
        )


@dataclass(frozen=True)
class AppState:
    """挂在 app.state 上的运行时依赖，便于测试替换。"""

    settings: Settings
    session_factory: object
    stub_transport: object | None = None
    member_transport: object | None = None
    extra: dict = field(default_factory=dict)
