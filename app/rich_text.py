"""Markdown → 小程序 rich-text 节点数组，并在服务端完成净化。

为什么自己写而不用通用 markdown 库：
1. 小程序 rich-text 只认一份固定标签集，通用库会把表格、脚注等结构吐成不支持的节点；
2. 净化要求（剔除脚本/事件属性/外链图片）必须发生在「节点生成」这一层，
   而不是先生成 HTML 再拿正则擦一遍——擦一遍很容易漏掉变形写法；
3. 少一个依赖，部署面小。

安全策略（与测试对应）：
- `<script|style|iframe|object|embed|form|svg|math>` 整段（含内容）删除；
- 其余行内 HTML 标签不是「标签」而是文本：标签被转义后原样保留为 text 节点，
  所以永远不会有 name=script 之类的节点，也不会有 attrs 里的 on* 事件属性；
- 任何 `on*=` 事件属性、`javascript:` / `data:` 协议在降级成文本前先摘掉；
- 图片只保留白名单域名（PODCAST_IMAGE_HOSTS），外链图片丢弃并保留 alt 文本；
- 链接只保留 http/https 与站内相对路径，其它协议降级为纯文本。

代码块里的内容不做「脚本删除」——它是被展示的示例文本，不是会被执行的 HTML；
这一点由 test_rich_text.test_fenced_code_block_keeps_script_as_text 固定。
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from urllib.parse import urlsplit

DANGEROUS_ELEMENTS = ("script", "style", "iframe", "object", "embed", "form", "svg", "math")
DANGEROUS_NODE_NAMES = frozenset(
    {"script", "style", "iframe", "object", "embed", "form", "svg", "math", "input", "link", "meta"}
)
_SAFE_URL_SCHEMES = ("http", "https")
_IMAGE_SCHEMES = ("http", "https")

_ELEMENT_BLOCK_RE = re.compile(
    r"<(?P<tag>" + "|".join(DANGEROUS_ELEMENTS) + r")\b[^>]*>.*?</(?P=tag)\s*>",
    re.IGNORECASE | re.DOTALL,
)
_OPEN_DANGEROUS_RE = re.compile(
    r"<\s*/?\s*(?:" + "|".join(DANGEROUS_ELEMENTS) + r")\b[^>]*>",
    re.IGNORECASE,
)
_EVENT_ATTR_RE = re.compile(r"""\son[a-z]+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""", re.IGNORECASE)
_BAD_URL_RE = re.compile(r"""(?:javascript|vbscript|data)\s*:[^"'\s>]*""", re.IGNORECASE)
_TAG_LEFT_RE = re.compile(r"<\s*/?\s*[a-z][^>]*>", re.IGNORECASE)

_HEADING_RE = re.compile(r"^(?P<hashes>#{1,6})\s+(?P<text>.*)$")
_UL_RE = re.compile(r"^\s*[-*+]\s+(?P<text>.*)$")
_OL_RE = re.compile(r"^\s*\d+[.)]\s+(?P<text>.*)$")
_HR_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
_QUOTE_RE = re.compile(r"^\s*>\s?(?P<text>.*)$")
_FENCE_RE = re.compile(r"^\s*```(?P<lang>[A-Za-z0-9_+-]*)\s*$")

_INLINE_RE = re.compile(
    r"(?P<img>!\[(?P<img_alt>[^\]]*)\]\((?P<img_src>[^)\s]+)(?:\s+\"[^\"]*\")?\))"
    r"|(?P<link>\[(?P<link_text>[^\]]*)\]\((?P<link_href>[^)\s]+)(?:\s+\"[^\"]*\")?\))"
    r"|(?P<code>`(?P<code_text>[^`]+)`)"
    r"|(?P<strong>\*\*(?P<strong_text>.+?)\*\*|__(?P<strong_text2>.+?)__)"
    r"|(?P<em>\*(?P<em_text>[^*\s][^*]*?)\*|(?<![0-9A-Za-z])_(?P<em_text2>[^_\s][^_]*?)_(?![0-9A-Za-z]))"
)


def text_node(text: str) -> dict:
    return {"type": "text", "text": text}


def element(name: str, children: Sequence[dict] | None = None, attrs: dict | None = None) -> dict:
    return {
        "type": "node",
        "name": name,
        "attrs": dict(attrs or {}),
        "children": list(children or []),
    }


def text_content(nodes: Iterable[dict]) -> str:
    """把节点数组拍平成纯文本，测试与调试用。"""
    parts: list[str] = []
    for node in nodes:
        if node.get("type") == "text":
            parts.append(str(node.get("text", "")))
        else:
            parts.append(text_content(node.get("children") or []))
    return "".join(parts)


def walk(nodes: Iterable[dict]) -> Iterable[dict]:
    for node in nodes:
        yield node
        if node.get("type") == "node":
            yield from walk(node.get("children") or [])


def sanitize_markdown(source: str) -> str:
    """删除危险元素块与事件属性；代码围栏内不处理。"""
    if not source:
        return ""
    rendered: list[str] = []
    for literal, lines in _segments(source):
        chunk = "\n".join(lines)
        if literal:
            rendered.append(chunk)
            continue
        cleaned = _ELEMENT_BLOCK_RE.sub("", chunk)
        cleaned = _ELEMENT_BLOCK_RE.sub("", cleaned)  # 处理相邻/嵌套的两层
        cleaned = _OPEN_DANGEROUS_RE.sub("", cleaned)
        cleaned = _EVENT_ATTR_RE.sub("", cleaned)
        cleaned = _BAD_URL_RE.sub("", cleaned)
        rendered.append(cleaned)
    return "\n".join(part for part in rendered if part != "")


def _segments(source: str) -> list[tuple[bool, list[str]]]:
    """切成 [(是否围栏内, 行列表)]，围栏标记行本身按原文保留。"""
    lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    segments: list[tuple[bool, list[str]]] = []
    current: list[str] = []
    in_fence = False

    def flush(flag: bool) -> None:
        nonlocal current
        if current:
            segments.append((flag, current))
            current = []

    for line in lines:
        if _FENCE_RE.match(line):
            flush(in_fence)
            in_fence = not in_fence
            current = [line]
            flush(True)
            continue
        current.append(line)
    flush(in_fence)
    return segments


def _normalise_line(line: str) -> str:
    """行内 HTML 降级为文本：先把剩余标签转义，避免其成为节点。"""
    return _TAG_LEFT_RE.sub(lambda m: m.group(0).replace("<", "&lt;").replace(">", "&gt;"), line)


def markdown_to_rich_text(
    source: str,
    *,
    image_host_allowlist: Sequence[str] = (),
    allow_inline_html: bool = False,
) -> list[dict]:
    """把节目介绍的 Markdown 子集转成 rich-text 节点数组。"""
    if not source:
        return []
    cleaned = sanitize_markdown(source)
    lines = cleaned.split("\n")
    allowed = {host.lower() for host in image_host_allowlist}

    nodes: list[dict] = []
    i = 0
    total = len(lines)
    while i < total:
        line = lines[i]
        if line.strip() == "":
            i += 1
            continue

        if _FENCE_RE.match(line):
            i += 1
            body: list[str] = []
            while i < total and not _FENCE_RE.match(lines[i]):
                body.append(lines[i])
                i += 1
            i += 1  # 跳过收尾围栏
            nodes.append(
                element(
                    "pre",
                    [
                        element(
                            "code",
                            [text_node("\n".join(body))],
                        )
                    ],
                )
            )
            continue

        heading = _HEADING_RE.match(line)
        if heading:
            level = len(heading.group("hashes"))
            nodes.append(_block(f"h{level}", heading.group("text"), allowed))
            i += 1
            continue

        if _HR_RE.match(line):
            nodes.append(element("hr", []))
            i += 1
            continue

        if _QUOTE_RE.match(line):
            quoted: list[str] = []
            while i < total and _QUOTE_RE.match(lines[i]):
                quoted.append(_QUOTE_RE.match(lines[i]).group("text"))
                i += 1
            nodes.append(
                element("blockquote", [_block("p", " ".join(quoted), allowed)])
            )
            continue

        if _UL_RE.match(line) or _OL_RE.match(line):
            ordered = bool(_OL_RE.match(line))
            pattern = _OL_RE if ordered else _UL_RE
            items: list[dict] = []
            while i < total and pattern.match(lines[i]):
                text = pattern.match(lines[i]).group("text")
                items.append(element("li", _inline(text, allowed)))
                i += 1
            nodes.append(element("ol" if ordered else "ul", items))
            continue

        paragraph: list[str] = []
        while i < total and lines[i].strip() != "" and not _starts_block(lines[i]):
            paragraph.append(lines[i].strip())
            i += 1
        nodes.append(_block("p", " ".join(paragraph), allowed))

    return nodes


def _starts_block(line: str) -> bool:
    return bool(
        _HEADING_RE.match(line)
        or _HR_RE.match(line)
        or _QUOTE_RE.match(line)
        or _UL_RE.match(line)
        or _OL_RE.match(line)
        or _FENCE_RE.match(line)
    )


def _block(name: str, text: str, allowed: set[str]) -> dict:
    return element(name, _inline(_normalise_line(text), allowed))


def _inline(text: str, allowed: set[str]) -> list[dict]:
    """行内语法：**粗体**、*斜体*、`代码`、[链接](url)、![图](src)。"""
    nodes: list[dict] = []
    pos = 0
    for match in _INLINE_RE.finditer(text):
        if match.start() > pos:
            nodes.append(text_node(text[pos:match.start()]))
        pos = match.end()

        if match.group("img"):
            src = match.group("img_src")
            alt = match.group("img_alt") or ""
            if _host_allowed(src, allowed):
                nodes.append(element("img", [], {"src": src, "alt": alt}))
            elif alt:
                nodes.append(text_node(alt))
            continue

        if match.group("link"):
            href = match.group("link_href")
            label = match.group("link_text") or href
            children = _inline(label, allowed)
            if _url_allowed(href):
                nodes.append(element("a", children, {"href": href}))
            else:
                nodes.extend(children)
            continue

        if match.group("code"):
            nodes.append(element("code", [text_node(match.group("code_text"))]))
            continue

        if match.group("strong"):
            inner = match.group("strong_text") or match.group("strong_text2") or ""
            nodes.append(element("strong", _inline(inner, allowed)))
            continue

        if match.group("em"):
            inner = match.group("em_text") or match.group("em_text2") or ""
            nodes.append(element("em", _inline(inner, allowed)))
            continue

    if pos < len(text):
        nodes.append(text_node(text[pos:]))
    return [node for node in nodes if node.get("type") != "text" or node.get("text")]


def _host_allowed(src: str, allowed: set[str]) -> bool:
    if not src or not allowed:
        return False
    try:
        parts = urlsplit(src)
    except ValueError:
        return False
    if parts.scheme.lower() not in _IMAGE_SCHEMES or not parts.hostname:
        return False
    return parts.hostname.lower() in allowed


def _url_allowed(url: str) -> bool:
    if not url:
        return False
    if url.startswith("/") and not url.startswith("//"):
        return True
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme.lower() in _SAFE_URL_SCHEMES and bool(parts.hostname)


def find_unsafe(nodes: Sequence[dict]) -> list[str]:
    """自检：返回节点树里所有不合规点（测试与启动期断言共用）。"""
    problems: list[str] = []
    for node in walk(nodes):
        name = str(node.get("name") or "").lower()
        if name in DANGEROUS_NODE_NAMES:
            problems.append(f"dangerous-node:{name}")
        for key, value in (node.get("attrs") or {}).items():
            lowered = str(key).lower()
            if lowered.startswith("on"):
                problems.append(f"event-attr:{key}")
            if lowered in ("src", "href") and not _url_allowed(str(value)):
                problems.append(f"unsafe-url:{key}={value}")
    return problems
