"""真起 uvicorn 的端到端冒烟（不是 TestClient）。

    python scripts/smoke_live.py

做两轮：
1. 正常上游：详情 200、相关推荐 6 条、404 码正确、播放 302；
2. 上游相关推荐慢 2 秒：详情仍 < 1s 返回、related_items 为空。
两轮都真跑 uvicorn 子进程 + 真 HTTP 请求，输出写 evidence/live-smoke.txt。
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.seed_demo import seed as seed_database  # noqa: E402

DB_PATH = ROOT / "var" / "smoke.db"
PUBLISHED = "ep-042-supply-chain-2026"
UNPUBLISHED = "ep-041-old-season"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_ready(base: str, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with build_opener().open(f"{base}/healthz", timeout=1) as response:
                if response.status == 200:
                    return
        except (URLError, HTTPError, ConnectionError):
            time.sleep(0.2)
    raise SystemExit(f"服务未在 {timeout}s 内就绪: {base}")


def http_get(url: str, *, follow: bool = True):
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
            return None

    opener = build_opener() if follow else build_opener(NoRedirect)
    started = time.perf_counter()
    try:
        with opener.open(Request(url, headers={"accept": "application/json"}), timeout=10) as response:
            body = response.read().decode("utf-8")
            return response.status, dict(response.headers), body, time.perf_counter() - started
    except HTTPError as error:
        body = error.read().decode("utf-8")
        return error.code, dict(error.headers), body, time.perf_counter() - started


def start_server(port: int, extra_env: dict) -> subprocess.Popen:
    env = os.environ.copy()
    env.update(
        {
            "PODCAST_DATABASE_URL": f"sqlite:///{DB_PATH.as_posix()}",
            "PODCAST_STUB_BASE_URL": f"http://127.0.0.1:{port}/api/stubs",
            "PODCAST_STREAM_BASE_URL": "https://media.example-podcast.test/podcast",
            "PODCAST_STREAM_SIGN_SECRET": "smoke-secret",
            "PYTHONPATH": str(ROOT),
        }
    )
    env.update(extra_env)
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    wait_ready(f"http://127.0.0.1:{port}")
    return process


def stop_server(process: subprocess.Popen) -> str:
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)
    try:
        return (process.stdout.read() or "") if process.stdout else ""
    except (ValueError, OSError):
        return ""


def round_normal() -> None:
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    process = start_server(port, {})
    print(f"--- 第 1 轮：正常上游（端口 {port}）---")
    try:
        status, _, body, elapsed = http_get(f"{base}/api/mini/podcast/episodes/{PUBLISHED}")
        payload = json.loads(body)
        print(f"GET 详情            status={status} elapsed={elapsed * 1000:.0f}ms")
        print(f"  title           = {payload['title']}")
        print(f"  chapters        = {len(payload['chapters'])} 条")
        print(f"  guests          = {len(payload['guests'])} 位，首位企业={payload['guests'][0]['company']['short_name']}")
        print(f"  related_items   = {len(payload['related_items'])} 条")
        print(f"  summary 节点数  = {len(payload['summary'])}")
        print(f"  play            = {payload['play']}")
        assert status == 200
        assert len(payload["related_items"]) == 6
        assert "phone" not in body and "wechat" not in body

        status, _, body, _ = http_get(f"{base}/api/mini/podcast/episodes/{UNPUBLISHED}")
        print(f"GET 下架节目        status={status} code={json.loads(body)['code']}")
        assert status == 404 and json.loads(body)["code"] == "EPISODE_UNAVAILABLE"

        status, headers, _, _ = http_get(f"{base}/api/mini/podcast/episodes/{PUBLISHED}/stream", follow=False)
        print(f"GET 播放地址        status={status} location={headers.get('location')}")
        assert status == 302 and "sig=" in headers.get("location", "")

        status, _, body, _ = http_get(f"{base}/openapi.json")
        print(f"GET /openapi.json   status={status} paths={len(json.loads(body)['paths'])}")
        assert status == 200
    finally:
        stop_server(process)


def round_slow_upstream() -> None:
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    process = start_server(port, {"PODCAST_RELATED_STUB_DELAY_MS": "2000"})
    print(f"\n--- 第 2 轮：相关推荐接口桩慢 2 秒（端口 {port}）---")
    try:
        for path in ("related/activities", "related/courses", "related/opportunities"):
            status, _, _, elapsed = http_get(f"{base}/api/stubs/{path}")
            print(f"  接口桩 {path:24s} status={status} elapsed={elapsed * 1000:.0f}ms")
            assert status == 200

        status, _, body, elapsed = http_get(f"{base}/api/mini/podcast/episodes/{PUBLISHED}")
        payload = json.loads(body)
        print(f"GET 详情            status={status} elapsed={elapsed * 1000:.0f}ms")
        print(f"  related_items   = {payload['related_items']}")
        print(f"  title 仍返回    = {payload['title']}")
        assert status == 200
        assert elapsed < 1.0, f"耗时 {elapsed:.3f}s 超过 1s"
        assert payload["related_items"] == []
        assert payload["title"].startswith("供应链协同")
    finally:
        logs = stop_server(process)

    degraded = [line.strip() for line in logs.splitlines() if "degraded" in line]
    print(f"  服务端降级日志（{len(degraded)} 条，逐上游）:")
    for line in degraded:
        print(f"    {line}")
    assert len(degraded) >= 3, "应有三个上游各自记录一次降级"


def main() -> int:
    import argparse
    import contextlib

    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="", help="把输出同时写进这个文件（UTF-8）")
    args = parser.parse_args()

    buffer: list[str] = []

    class Tee:
        def __init__(self, stream):
            self._stream = stream

        def write(self, text: str) -> int:
            self._stream.write(text)
            buffer.append(text)
            return len(text)

        def flush(self) -> None:
            self._stream.flush()

    def run() -> int:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        seed_database(f"sqlite:///{DB_PATH.as_posix()}", ROOT / "fixtures" / "episodes.json")
        print(f"seeded -> {DB_PATH.name}")
        round_normal()
        round_slow_upstream()
        print("\nSMOKE OK: 两轮真 HTTP 冒烟通过")
        return 0

    with contextlib.redirect_stdout(Tee(sys.stdout)):
        code = run()

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("".join(buffer), encoding="utf-8")
        print(f"evidence -> {out}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
