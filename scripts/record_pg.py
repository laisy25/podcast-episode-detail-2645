"""在真 PostgreSQL 上跑 PG 专属用例，并把输出写进 evidence/pg-integration.txt。

    export PODCAST_TEST_PG_DSN=postgresql+psycopg://postgres@127.0.0.1:55432/podcast
    python scripts/record_pg.py

不是跑全量：全量行为用例在 SQLite 上更快；这里只跑迁移 + 真库端到端。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "evidence" / "pg-integration.txt"


def main() -> int:
    dsn = os.environ.get("PODCAST_TEST_PG_DSN", "").strip()
    if not dsn:
        print("未设置 PODCAST_TEST_PG_DSN，跳过", file=sys.stderr)
        return 2

    banner = (
        "# 真 PostgreSQL 用例（由 scripts/record_pg.py 生成）\n"
        f"# DSN: {dsn}\n"
        "# 命令: python -m pytest tests/test_pg_schema.py -v\n"
        "#\n"
    )
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/test_pg_schema.py", "-v"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "PODCAST_TEST_PG_DSN": dsn},
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    body = completed.stdout + ("\n[stderr]\n" + completed.stderr if completed.stderr.strip() else "")
    OUT.write_text(banner + body, encoding="utf-8")

    summary = [line for line in completed.stdout.splitlines() if " passed" in line or " failed" in line]
    print(summary[-1] if summary else "(无汇总行)")
    print(f"evidence -> {OUT}")
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
