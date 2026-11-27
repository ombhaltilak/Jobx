#!/usr/bin/env python3
"""Build a resume as Word (.docx) and/or PDF from a simple Markdown file.

  python3 scripts/resume_build.py resume/master.md --out "positions/Data Analyst" --formats docx,pdf --template classic

Templates: classic (black, centered header) | modern (blue accent, left header).
The Markdown format is described in resume/README.md. Output is single-column and ATS-friendly.
PDF is made from the .docx with LibreOffice, so both files look the same.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
DATE = re.compile(r"\b(19|20)\d{2}\b|present|current|ongoing", re.I)

TEMPLATES = {
    "classic": {"font": "Calibri", "size": 10.5, "name": 20, "accent": RGBColor(0, 0, 0), "center": True},
    "modern": {"font": "Calibri", "size": 10.5, "name": 22, "accent": RGBColor(0x1F, 0x4E, 0x79), "center": False},
}


# ---------- parse ----------

def parse(md):
    r = {"name": "", "headline": [], "sections": []}
    sec = None
    entry = None
    for raw in md.splitlines():
        line = raw.rstrip()
        s = line.strip()
        if not s or s.startswith("<!--"):
            continue
        if s.startswith("# ") and not r["name"]:
            r["name"] = s[2:].strip()
        elif s.startswith("## "):
            sec = {"title": s[3:].strip(), "items": []}
            r["sections"].append(sec)
            entry = None
        elif sec is None:
            r["headline"].append(s)
        elif s.startswith("### "):
            entry = {"type": "entry", "parts": [p.strip() for p in s[4:].split("|")], "children": []}
            sec["items"].append(entry)
        elif re.match(r"^[-*] ", s):
            (entry["children"] if entry else sec["items"]).append({"type": "bullet", "text": s[2:].strip()})
        else:
            (entry["children"] if entry else sec["items"]).append({"type": "para", "text": s})
    if not r["name"]:
        sys.exit("ERROR: the resume must start with '# Your Name'")
    return r


# ---------- docx helpers ----------

LINK_COLOR = RGBColor(0x1A, 0x56, 0xDB)
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")


def plain(text):
    """Text without Markdown link/bold syntax (for measuring and date detection)."""
    return LINK.sub(r"\1", text).replace("**", "")


def _style_run(run, size, color, italic, bold):
    run.bold = bold
    run.italic = italic
    if size:
        run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = color


def add_hyperlink(p, text, url, size=None, color=None, italic=False, bold=False):
    r_id = p.part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
                            is_external=True)
    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), r_id)
    run = p.add_run(text)
    _style_run(run, size, LINK_COLOR, italic, bold)
    run.font.underline = True
    run._r.getparent().remove(run._r)
    h.append(run._r)
    p._p.append(h)


def add_runs(p, text, size=None, color=None, italic=False, bold=False):
    """Add text, honouring **bold** markers and [text](url) links."""
    pos = 0
    for m in list(LINK.finditer(text)) + [None]:
        chunk = text[pos:m.start()] if m else text[pos:]
        for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", chunk)):
            if part:
                _style_run(p.add_run(part), size, color, italic, bold or (i % 2 == 1))
        if m:
            add_hyperlink(p, m.group(1), m.group(2), size, color, italic, bold)
            pos = m.end()
    return p


def spacing(p, before=0, after=0, line=1.0):
    before, after = round(before * 2) / 2, round(after * 2) / 2
    pf = p.paragraph_format
    pf.space_before, pf.space_after, pf.line_spacing = Pt(before), Pt(after), line


def bullet(doc):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.left_indent = Inches(0.2)
    p.paragraph_format.first_line_indent = Inches(-0.14)
    return p


def bottom_border(p, color="000000"):
    pPr = p._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    b = OxmlElement("w:bottom")
    for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", color)):
        b.set(qn(k), v)
    bdr.append(b)
    pPr.append(bdr)


# auto-fit levels: (font size, side margin in, top margin in, gap scale). Never below 9 pt.
FIT_LEVELS = [(10.5, 0.7, 0.6, 1.0), (10, 0.6, 0.5, 0.85), (9.5, 0.55, 0.45, 0.7), (9, 0.5, 0.4, 0.55)]


def build_docx(r, template, out_path, level=0):
    t = dict(TEMPLATES[template])
    size, side, top, gap = FIT_LEVELS[level]
    t["size"] = size
    t["name"] = TEMPLATES[template]["name"] - level
    g = lambda v: v * gap
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.27), Inches(11.69)  # A4
    sec.left_margin = sec.right_margin = Inches(side)
    sec.top_margin = sec.bottom_margin = Inches(top)
    usable = sec.page_width - sec.left_margin - sec.right_margin

    st = doc.styles["Normal"]
    st.font.name = t["font"]
    st.font.size = Pt(t["size"])
    st.element.rPr.rFonts.set(qn("w:eastAsia"), t["font"])
    hex_accent = "%02X%02X%02X" % tuple(t["accent"])

    p = doc.add_paragraph()
    add_runs(p, r["name"], size=t["name"], color=t["accent"], bold=True)
    spacing(p, after=2)
    if t["center"]:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for h in r["headline"]:
        p = doc.add_paragraph()
        is_contact = bool(re.search(r"@|\+?\d[\d -]{7,}|linkedin|github|https?://|\.(com|app|in|dev|io)\b", plain(h), re.I))
        add_runs(p, h.replace(" | ", "  |  "), size=t["size"] - 1 if is_contact else t["size"] + 1,
                 color=RGBColor(0x44, 0x44, 0x44) if is_contact else None)
        spacing(p, after=1)
        if t["center"]:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    for s in r["sections"]:
        p = doc.add_paragraph()
        add_runs(p, s["title"].upper(), size=t["size"] + 0.5, color=t["accent"], bold=True)
        spacing(p, before=g(8), after=g(3))
        bottom_border(p, hex_accent)
        for it in s["items"]:
            if it["type"] == "para":
                p = doc.add_paragraph(); add_runs(p, it["text"]); spacing(p, after=g(1.5), line=1.0)
            elif it["type"] == "bullet":
                p = bullet(doc); add_runs(p, it["text"]); spacing(p, after=g(1), line=1.0)
            else:
                parts = it["parts"]
                date = next((x for x in reversed(parts) if DATE.search(plain(x))), None)
                rest = [x for x in parts if x is not date]
                p = doc.add_paragraph()
                spacing(p, before=g(4), after=g(1))
                p.paragraph_format.tab_stops.add_tab_stop(usable, WD_TAB_ALIGNMENT.RIGHT)
                if rest:
                    add_runs(p, rest[0], bold=True)
                if len(rest) > 1:
                    add_runs(p, "  |  " + rest[1])
                if len(rest) > 2:
                    add_runs(p, "  |  " + "  |  ".join(rest[2:]), italic=True, color=RGBColor(0x55, 0x55, 0x55))
                if date:
                    add_runs(p, "\t" + date, italic=True)
                for ch in it["children"]:
                    if ch["type"] == "bullet":
                        q = bullet(doc); add_runs(q, ch["text"]); spacing(q, after=g(1), line=1.0)
                    else:
                        q = doc.add_paragraph(); spacing(q, after=1)
                        q.paragraph_format.left_indent = Inches(0.2)
                        add_runs(q, ch["text"], italic=True, color=RGBColor(0x44, 0x44, 0x44))
    doc.core_properties.title = f"{r['name']} - Resume"
    doc.core_properties.author = r["name"]
    doc.save(out_path)


def to_pdf(docx_path, out_dir):
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        sys.exit("ERROR: LibreOffice is not installed, so PDF can't be made (Word file was made).")
    profile = Path(tempfile.gettempdir()) / "jobx-lo-profile"
    cmd = [soffice, f"-env:UserInstallation=file://{profile}", "--headless", "--convert-to", "pdf",
           "--outdir", str(out_dir), str(docx_path)]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    pdf = Path(out_dir) / (Path(docx_path).stem + ".pdf")
    if not pdf.exists():
        sys.exit(f"ERROR: PDF conversion failed: {res.stderr or res.stdout}")
    return pdf


def page_count(pdf):
    try:
        out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, timeout=20).stdout
        return int(re.search(r"Pages:\s+(\d+)", out).group(1))
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", help="resume Markdown file")
    ap.add_argument("--out", help="output folder (default: same folder as the source)")
    ap.add_argument("--name", help="output file name without extension (default: Firstname_Lastname_Resume)")
    ap.add_argument("--formats", default="docx,pdf", help="docx, pdf or docx,pdf")
    ap.add_argument("--template", default="classic", choices=list(TEMPLATES))
    ap.add_argument("--no-fit", action="store_true", help="don't shrink spacing/font to fit one page")
    a = ap.parse_args()

    src = Path(a.source) if Path(a.source).is_absolute() else ROOT / a.source
    r = parse(src.read_text())
    out_dir = Path(a.out) if a.out and Path(a.out).is_absolute() else ROOT / (a.out or src.parent.relative_to(ROOT))
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = a.name or re.sub(r"[^A-Za-z0-9]+", "_", r["name"].title()).strip("_") + "_Resume"
    formats = {f.strip().lower() for f in a.formats.split(",")}

    # build in a temp folder, shrinking step by step until it fits on one page
    work = Path(tempfile.mkdtemp())
    tmp_docx = work / f"{stem}.docx"
    levels = [0] if a.no_fit else range(len(FIT_LEVELS))
    for level in levels:
        build_docx(r, a.template, tmp_docx, level)
        tmp_pdf = to_pdf(tmp_docx, work)
        pages = page_count(tmp_pdf)
        if not pages or pages <= 1:
            break
    made = []
    if "docx" in formats:
        shutil.copy(tmp_docx, out_dir / tmp_docx.name); made.append(out_dir / tmp_docx.name)
    if "pdf" in formats:
        shutil.copy(tmp_pdf, out_dir / tmp_pdf.name); made.append(out_dir / tmp_pdf.name)
    shutil.rmtree(work, ignore_errors=True)
    for f in made:
        print(f"MADE: {f.relative_to(ROOT) if f.is_relative_to(ROOT) else f}")
    size = FIT_LEVELS[level][0]
    print(f"Pages: {pages}, body font {size} pt" + ("" if level == 0 else " (shrunk to fit one page)")
          + ("  -> still more than 1 page: cut some content" if pages and pages > 1 else ""))


if __name__ == "__main__":
    main()
