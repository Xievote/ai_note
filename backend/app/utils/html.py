"""纯标准库实现：富文本 HTML -> 纯文本（供 AI 总结），Markdown -> 简单 HTML（存为笔记）。

不引入 bs4 / markdown 等第三方库，减少依赖；同时剥掉 <img> 的 base64 数据，避免撑爆 Prompt。
"""
from __future__ import annotations

import html as _html
import re
from html.parser import HTMLParser

_BLOCK_TAGS = {"p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "tr", "br", "section", "blockquote"}
_SKIP_TAGS = {"script", "style", "head", "title"}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag == "img":
            alt = dict(attrs).get("alt") or "图片"
            self._parts.append(f"[{alt}]")
        elif tag in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth:
            return
        if tag in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data):
        if not self._skip_depth:
            self._parts.append(data)

    def result(self) -> str:
        raw = "".join(self._parts)
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw.splitlines()]
        return "\n".join(ln for ln in lines if ln)


def html_to_text(html: str | None) -> str:
    parser = _TextExtractor()
    try:
        parser.feed(html or "")
        parser.close()
        return parser.result()
    except Exception:
        return re.sub(r"<[^>]+>", " ", html or "").strip()


def markdown_to_html(md: str | None) -> str:
    """极简 Markdown 渲染，够用于把总结结果存成一篇可读的笔记。"""
    out: list[str] = []
    in_list = False

    def close_list():
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    for line in (md or "").splitlines():
        s = line.strip()
        if not s:
            close_list()
            continue
        if s.startswith("# "):
            close_list()
            out.append(f"<h2>{_inline(s[2:])}</h2>")
        elif s.startswith("## "):
            close_list()
            out.append(f"<h3>{_inline(s[3:])}</h3>")
        elif s.startswith("### "):
            close_list()
            out.append(f"<h4>{_inline(s[4:])}</h4>")
        elif s.startswith(("- ", "* ", "• ")):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline(s[2:])}</li>")
        elif re.match(r"^\d+[\.、]\s", s):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline(re.sub(r'^\d+[\.、]\s*', '', s))}</li>")
        else:
            close_list()
            out.append(f"<p>{_inline(s)}</p>")
    close_list()
    return "\n".join(out) or "<p>（空）</p>"


def _inline(text: str) -> str:
    escaped = _html.escape(text, quote=False)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"`(.+?)`", r"<code>\1</code>", escaped)
    return escaped
