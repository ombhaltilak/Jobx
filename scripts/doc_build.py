#!/usr/bin/env python3
"""Turn a simple Markdown file (headings, paragraphs, bullets, numbered lists, ``` code blocks, [links](url))
into Word and/or PDF, e.g. prompt examples or answers to a JD's questions to attach to an application.

  python3 scripts/doc_build.py samples/prompt-engineering.md --out applications/2026-11-26_Acme_Prompt-Engineer \
      --formats pdf,docx --name Firstname_Lastname_Prompt_Examples
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from docx import Document
from docx.enum.text import WD_BREAK
from docx.shared import Pt, RGBColor

sys.path.insert(0, str(Path(__file__).resolve().parent))
from resume_build import add_hyperlink  # same blue underlined links as the resumes

ROOT = Path(__file__).resolve().parent.parent
LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)|\*\*([^*]+)\*\*|`([^`]+)`")


def inline(par, text):
    pos = 0
    for m in LINK.finditer(text):
        if m.start() > pos:
            par.add_run(text[pos:m.start()])
        if m.group(1):
            add_hyperlink(par, m.group(2), m.group(1))
        elif m.group(3):
            par.add_run(m.group(3)).bold = True
        else:
            r = par.add_run(m.group(4)); r.font.name = "Consolas"
        pos = m.end()
    if pos < len(text):
        par.add_run(text[pos:])


def build(md, out_docx):
    doc = Document()
    st = doc.styles["Normal"]; st.font.name = "Calibri"; st.font.size = Pt(10.5)
    for s in doc.sections:
        s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Pt(54)
    lines, i = md.splitlines(), 0
    while i < len(lines):
        line = lines[i].rstrip()
        if line.startswith("```"):
            code = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                code.append(lines[i]); i += 1
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Pt(12)
            for k, c in enumerate(code):
                r = p.add_run(c); r.font.name = "Consolas"; r.font.size = Pt(9.5); r.font.color.rgb = RGBColor(0x22, 0x22, 0x22)
                if k < len(code) - 1:
                    r.add_break(WD_BREAK.LINE)
        elif m := re.match(r"(#{1,3})\s+(.*)", line):
            h = doc.add_heading(level=len(m.group(1)) - (0 if len(m.group(1)) > 1 else 0))
            inline(h, m.group(2))
        elif m := re.match(r"\s*[-*]\s+(.*)", line):
            inline(doc.add_paragraph(style="List Bullet"), m.group(1))
        elif m := re.match(r"\s*\d+[.)]\s+(.*)", line):
            inline(doc.add_paragraph(style="List Number"), m.group(1))
        elif line.strip():
            inline(doc.add_paragraph(), line.strip())
        i += 1
    doc.save(out_docx)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source"); ap.add_argument("--out", required=True)
    ap.add_argument("--formats", default="pdf"); ap.add_argument("--name")
    a = ap.parse_args()
    src = (ROOT / a.source).resolve() if not Path(a.source).is_absolute() else Path(a.source)
    out = (ROOT / a.out).resolve()
    if ROOT not in src.parents or ROOT not in out.parents and out != ROOT:
        sys.exit("ERROR: source and output must be inside the Jobx folder")
    out.mkdir(parents=True, exist_ok=True)
    stem = a.name or src.stem
    formats = {f.strip().lower() for f in a.formats.split(",")}
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp) / f"{stem}.docx"
        build(src.read_text(encoding="utf-8"), d)
        made = []
        if "docx" in formats:
            shutil.copy(d, out / d.name); made.append(out / d.name)
        if "pdf" in formats:
            subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", tmp, str(d)],
                           check=True, capture_output=True, timeout=120)
            shutil.copy(Path(tmp) / f"{stem}.pdf", out / f"{stem}.pdf"); made.append(out / f"{stem}.pdf")
    for f in made:
        print("MADE:", f.relative_to(ROOT))


if __name__ == "__main__":
    main()
