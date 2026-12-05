"""OpenAPI 契约测试 + 导出文件同步检查。

导出的 docs/openapi.json 是交给前端/小程序同学看的交付物，
所以它必须与当前代码生成的 schema 完全一致（忘了重新导出就红）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.serializers import CONTACT_FIELD_NAMES
from tests.conftest import build_app, make_settings

ROOT = Path(__file__).resolve().parent.parent
OPENAPI_FILE = ROOT / "docs" / "openapi.json"
DETAIL_PATH = "/api/mini/podcast/episodes/{slug}"
STREAM_PATH = "/api/mini/podcast/episodes/{slug}/stream"


class _NoSession:
    """create_app 只要拿到非 None 的 session_factory 就不会去连库。"""


@pytest.fixture(scope="module")
def schema() -> dict:
    app = build_app(make_settings("sqlite://"), session_factory=_NoSession())
    return app.openapi()


def test_paths_are_documented(schema):
    assert DETAIL_PATH in schema["paths"]
    assert STREAM_PATH in schema["paths"]
    assert set(schema["paths"][DETAIL_PATH]) == {"get"}


def test_detail_operation_documents_404(schema):
    operation = schema["paths"][DETAIL_PATH]["get"]
    assert "404" in operation["responses"]
    description = json.dumps(operation, ensure_ascii=False)
    assert "EPISODE_UNAVAILABLE" in description


def test_operation_has_chinese_summary(schema):
    summary = schema["paths"][DETAIL_PATH]["get"]["summary"]
    assert summary == "节目详情聚合（小程序端）"


def test_openapi_mentions_upstream_timeout_budget(schema):
    assert "800ms" in schema["info"]["description"]


def test_no_contact_field_in_public_contract(schema):
    raw = json.dumps(schema, ensure_ascii=False).lower()
    for name in sorted(CONTACT_FIELD_NAMES):
        assert f'"{name}"' not in raw, f"OpenAPI 契约里出现了联系字段 {name}"


def test_exported_openapi_matches_code(schema):
    assert OPENAPI_FILE.exists(), "缺少 docs/openapi.json，先跑 python scripts/export_openapi.py"
    exported = json.loads(OPENAPI_FILE.read_text(encoding="utf-8"))
    assert exported == json.loads(json.dumps(schema)), (
        "docs/openapi.json 与代码不一致：请运行 python scripts/export_openapi.py"
    )
