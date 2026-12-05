"""导出 OpenAPI（交付物之一）。

    python scripts/export_openapi.py            # 写 docs/openapi.json
    python scripts/export_openapi.py --stdout   # 打到标准输出
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.main import create_app  # noqa: E402


class _NoSession:
    """只为生成 schema，不连库。"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "docs" / "openapi.json"))
    parser.add_argument("--stdout", action="store_true")
    args = parser.parse_args()

    app = create_app(session_factory=_NoSession())
    schema = app.openapi()
    text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"

    if args.stdout:
        print(text)
        return 0

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out} ({len(schema['paths'])} paths)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
