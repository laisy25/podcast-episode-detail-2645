"""Markdown → rich-text 转换与净化（验收 4 的单元测试在这里）。"""

from __future__ import annotations

import json

import pytest

from app.rich_text import (
    DANGEROUS_NODE_NAMES,
    find_unsafe,
    markdown_to_rich_text,
    sanitize_markdown,
    text_content,
    walk,
)

ALLOWED = ("cdn.example-podcast.test",)

MALICIOUS = """## 本期看点

<script>window.location='https://evil.example.com/steal'</script>

<p onclick="stealCookies()" onmouseover="x()">点我查看花絮</p>

<a href="javascript:alert(1)">恶意链接</a>

正文 **加粗** 与 [正常链接](https://www.example-podcast.test/topic)。

![外链图](https://images.example-cdn.com/tracker.png)

![站内图](https://cdn.example-podcast.test/photos/ep-042.jpg)
"""


def _dump(nodes) -> str:
    return json.dumps(nodes, ensure_ascii=False)


def test_dangerous_elements_are_removed_entirely():
    nodes = markdown_to_rich_text(MALICIOUS, image_host_allowlist=ALLOWED)
    names = {node.get("name") for node in walk(nodes) if node.get("type") == "node"}
    assert not (names & DANGEROUS_NODE_NAMES)
    raw = _dump(nodes)
    assert "script" not in raw.lower()
    assert "stealCookies" not in raw
    assert "evil.example.com" not in raw


def test_event_attributes_do_not_survive():
    nodes = markdown_to_rich_text(MALICIOUS, image_host_allowlist=ALLOWED)
    for node in walk(nodes):
        for key in (node.get("attrs") or {}):
            assert not str(key).lower().startswith("on")
    raw = _dump(nodes)
    assert "onclick" not in raw.lower()
    assert "onmouseover" not in raw.lower()
    # 标签本身被降级成文本，正文不丢
    assert "点我查看花絮" in text_content(nodes)


def test_javascript_url_is_not_emitted():
    nodes = markdown_to_rich_text(MALICIOUS, image_host_allowlist=ALLOWED)
    raw = _dump(nodes)
    assert "javascript:" not in raw.lower()
    assert "alert(1)" not in raw
    # 文字还在，链接节点没了
    assert "恶意链接" in text_content(nodes)
    assert not [n for n in walk(nodes) if n.get("name") == "a" and "javascript" in _dump([n]).lower()]


def test_external_image_is_dropped_and_allowlisted_image_kept():
    nodes = markdown_to_rich_text(MALICIOUS, image_host_allowlist=ALLOWED)
    images = [node for node in walk(nodes) if node.get("name") == "img"]
    assert len(images) == 1
    assert images[0]["attrs"]["src"] == "https://cdn.example-podcast.test/photos/ep-042.jpg"
    raw = _dump(nodes)
    assert "images.example-cdn.com" not in raw
    # 外链图被丢弃但 alt 文字保留，避免整段介绍缺一句话
    assert "外链图" in text_content(nodes)


def test_find_unsafe_reports_nothing_on_clean_output():
    nodes = markdown_to_rich_text(MALICIOUS, image_host_allowlist=ALLOWED)
    assert find_unsafe(nodes) == []


def test_find_unsafe_catches_handmade_bad_nodes():
    bad = [
        {"type": "node", "name": "script", "attrs": {}, "children": [{"type": "text", "text": "x"}]},
        {"type": "node", "name": "a", "attrs": {"href": "javascript:alert(1)"}, "children": []},
        {"type": "node", "name": "p", "attrs": {"onclick": "x()"}, "children": []},
    ]
    problems = find_unsafe(bad)
    assert any(p.startswith("dangerous-node") for p in problems)
    assert any(p.startswith("unsafe-url") for p in problems)
    assert any(p.startswith("event-attr") for p in problems)


def test_block_structure_uses_rich_text_shape():
    nodes = markdown_to_rich_text(
        "## 标题\n\n段落一\n\n- 条目一\n- 条目二\n\n1. 第一\n2. 第二\n\n> 引用\n\n---\n",
        image_host_allowlist=ALLOWED,
    )
    names = [node["name"] for node in nodes]
    assert names == ["h2", "p", "ul", "ol", "blockquote", "hr"]
    assert [child["name"] for child in nodes[2]["children"]] == ["li", "li"]
    assert nodes[0] == {
        "type": "node",
        "name": "h2",
        "attrs": {},
        "children": [{"type": "text", "text": "标题"}],
    }
    assert nodes[2]["children"][0]["children"][0]["text"] == "条目一"


def test_inline_markup_builds_nested_nodes():
    nodes = markdown_to_rich_text("正文 **粗体** 与 *斜体* 和 `code`", image_host_allowlist=ALLOWED)
    children = nodes[0]["children"]
    names = [child.get("name") for child in children if child["type"] == "node"]
    assert names == ["strong", "em", "code"]
    strong = next(child for child in children if child.get("name") == "strong")
    assert strong["children"][0]["text"] == "粗体"


def test_fenced_code_block_keeps_script_as_text():
    """代码块里的 <script> 是被展示的示例，不是要执行的 HTML。"""
    nodes = markdown_to_rich_text("```html\n<script>alert('demo')</script>\n```", image_host_allowlist=ALLOWED)
    assert nodes[0]["name"] == "pre"
    assert nodes[0]["children"][0]["name"] == "code"
    assert "<script>" in nodes[0]["children"][0]["children"][0]["text"]
    # 依旧没有 script 节点
    assert not [n for n in walk(nodes) if n.get("name") == "script"]


def test_sanitize_markdown_removes_blocks_and_attributes():
    cleaned = sanitize_markdown("<script>x()</script>\n<div onclick=\"y()\">正文</div>")
    assert "script" not in cleaned.lower()
    assert "onclick" not in cleaned.lower()
    assert "正文" in cleaned


def test_empty_summary_yields_empty_array():
    assert markdown_to_rich_text("", image_host_allowlist=ALLOWED) == []
    assert markdown_to_rich_text("   \n\n  ", image_host_allowlist=ALLOWED) == []


def test_relative_link_is_allowed_and_absolute_kept():
    nodes = markdown_to_rich_text("[站内](/topics/1) [站外](https://www.example-podcast.test/x)", image_host_allowlist=ALLOWED)
    hrefs = [node["attrs"]["href"] for node in walk(nodes) if node.get("name") == "a"]
    assert hrefs == ["/topics/1", "https://www.example-podcast.test/x"]


def test_entity_encoded_script_stays_text():
    nodes = markdown_to_rich_text("&lt;script&gt;alert(1)&lt;/script&gt;", image_host_allowlist=ALLOWED)
    assert text_content(nodes) == "&lt;script&gt;alert(1)&lt;/script&gt;"
    assert not [n for n in walk(nodes) if n.get("name") == "script"]


@pytest.mark.parametrize("source", ["<iframe src='//evil/x'></iframe>", "<style>body{}</style>", "<svg onload=x()></svg>"])
def test_other_dangerous_containers(source: str):
    nodes = markdown_to_rich_text(source, image_host_allowlist=ALLOWED)
    assert find_unsafe(nodes) == []
    assert "evil" not in _dump(nodes)
