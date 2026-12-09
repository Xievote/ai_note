"""把 AI 总结导出为 Word（.docx），使用 python-docx。"""
from __future__ import annotations

import re
from io import BytesIO

from docx import Document
from docx.shared import Pt

from app.models import Summary


def summary_to_docx(summary: Summary) -> BytesIO:
    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal.font.size = Pt(11)

    doc.add_heading("AI 笔记总结", level=0)

    meta = doc.add_paragraph()
    meta.add_run("时间范围：").bold = True
    meta.add_run(f"{summary.range_start:%Y-%m-%d} ~ {summary.range_end:%Y-%m-%d}\n")
    meta.add_run("覆盖笔记：").bold = True
    meta.add_run(f"{summary.note_count} 篇\n")
    meta.add_run("生成方式：").bold = True
    meta.add_run("自动总结" if summary.auto_generated else "手动总结")
    meta.add_run("　|　")
    meta.add_run("模型：").bold = True
    meta.add_run(f"{summary.provider} / {summary.model}\n")
    meta.add_run("生成时间：").bold = True
    meta.add_run(f"{summary.created_at:%Y-%m-%d %H:%M}")

    for line in (summary.content or "").splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("### "):
            doc.add_heading(_clean(s[4:]), level=3)
        elif s.startswith("## "):
            doc.add_heading(_clean(s[3:]), level=2)
        elif s.startswith("# "):
            doc.add_heading(_clean(s[2:]), level=1)
        elif s.startswith(("- ", "* ", "• ")):
            doc.add_paragraph(_clean(s[2:]), style="List Bullet")
        elif re.match(r"^\d+[\.、]\s", s):
            doc.add_paragraph(_clean(re.sub(r"^\d+[\.、]\s*", "", s)), style="List Bullet")
        else:
            doc.add_paragraph(_clean(s))

    buf = BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf


def _clean(text: str) -> str:
    return text.replace("**", "").replace("`", "").strip()
