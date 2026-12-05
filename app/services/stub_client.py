"""外部接口客户端：单次调用 800ms 超时，超时/报错一律降级成 None。

降级原则（写进 README，也给接头的人看）：
- 任何一个上游慢或挂，只让「那一块」为空，主体信息照常返回；
- 不重试（小程序详情页不能为了一个推荐位把首屏拖到 2 秒以上）。
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass

import httpx

logger = logging.getLogger("podcast.stub_client")


@dataclass
class CallStat:
    source: str
    elapsed_ms: int
    ok: bool
    reason: str = ""


class StubClient:
    def __init__(
        self,
        base_url: str,
        timeout_ms: int,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._timeout_ms = timeout_ms
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout_ms / 1000),
            transport=transport,
            # 服务端到内部网关的调用不读系统代理：否则宿主机上的 HTTP_PROXY/NO_PROXY
            # 会把内网流量带出去，甚至让本地联调直接失败。
            trust_env=False,
            headers={"accept": "application/json", "user-agent": "podcast-episode-detail/1.0"},
        )
        self.stats: list[CallStat] = []

    @property
    def timeout_seconds(self) -> float:
        return self._timeout_ms / 1000

    async def get_json(self, path: str, params: dict | None = None) -> dict | None:
        started = time.perf_counter()
        try:
            # 硬超时：asyncio.timeout 包住整个调用（建连 + 读响应 + 解析），
            # 不依赖 httpx 自身的 read timeout —— httpx 的超时只覆盖读，
            # 而且换成内存 transport 时根本不生效。两层都设，取小的那个先触发。
            async with asyncio.timeout(self.timeout_seconds):
                response = await self._client.get(path, params=params)
                response.raise_for_status()
                payload = response.json()
        except TimeoutError:
            self._record(path, started, False, "timeout")
            return None
        except httpx.TimeoutException:
            self._record(path, started, False, "timeout")
            return None
        except httpx.HTTPError as exc:
            self._record(path, started, False, f"http_error:{type(exc).__name__}")
            return None
        except ValueError:
            self._record(path, started, False, "bad_json")
            return None
        self._record(path, started, True)
        return payload if isinstance(payload, dict) else None

    def _record(self, path: str, started: float, ok: bool, reason: str = "") -> None:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        self.stats.append(CallStat(source=path, elapsed_ms=elapsed_ms, ok=ok, reason=reason))
        if not ok:
            logger.warning(
                "upstream degraded source=%s elapsed_ms=%d reason=%s timeout_ms=%d",
                path,
                elapsed_ms,
                reason,
                self._timeout_ms,
            )

    async def aclose(self) -> None:
        await self._client.aclose()
