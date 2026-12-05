"""跑全套测试并把完整输出写进 evidence/tests.txt（UTF-8）。

    python scripts/record_tests.py

要求：汇总行来自 `python -m pytest`（不加 -q），evidence 里能直接看到 "N passed"。
"""

from __future__ import annotations

import platform
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "evidence" / "tests.txt"


def versions() -> str:
    import fastapi
    import httpx
    import pydantic
    import sqlalchemy

    return (
        f"python {platform.python_version()} on {platform.platform()}\n"
        f"fastapi {fastapi.__version__} | starlette {__import__('starlette').__version__} | "
        f"sqlalchemy {sqlalchemy.__version__} | pydantic {pydantic.__version__} | httpx {httpx.__version__}"
    )


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    started = time.time()
    completed = subprocess.run(
        [sys.executable, "-m", "pytest"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    elapsed = time.time() - started

    header = (
        "# 测试记录（由 scripts/record_tests.py 生成，请勿手改）\n"
        f"# 生成时间: {datetime.now().astimezone().isoformat(timespec='seconds')}\n"
        f"# 命令: python -m pytest\n"
        f"# 环境: {versions()}\n"
        f"# 耗时: {elapsed:.1f}s\n"
        "# 说明: 行为用例跑 SQLite；设置 PODCAST_TEST_PG_DSN 时额外跑真 PostgreSQL + Alembic 用例。\n"
        "#\n"
    )
    body = completed.stdout + ("\n[stderr]\n" + completed.stderr if completed.stderr.strip() else "")
    OUT.write_text(header + body, encoding="utf-8")

    summary = [line for line in completed.stdout.splitlines() if " passed" in line]
    print(summary[-1] if summary else "(未找到 passed 汇总行)")
    print(f"evidence -> {OUT} ({OUT.stat().st_size} bytes)")
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
