"""Render the synthetic personas into real files: PDF, Word, scans, photos.

    poetry run python evals/corpus/build_corpus.py
    poetry run python evals/corpus/build_corpus.py --only c03 --legacy-doc

Writes evals/corpus/files/* and evals/corpus/manifest.json. The files are
committed, so the eval scores the same bytes on every machine and a score
from last month can be compared with a score from today. Rebuild only when
personas.py or a layout changes, and re-record the baseline when you do.

Old-style .doc files can only be produced by Microsoft Word, so they are
skipped unless --legacy-doc is passed on a Windows machine with Word
installed. The committed .doc files stay as they are otherwise.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List
from xml.sax.saxutils import escape as esc

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent.parent))

from evals.corpus import layout  # noqa: E402
from evals.corpus.personas import PERSONAS, VARIANTS, file_name  # noqa: E402

FILES = ROOT / "files"
SCAN_DPI = 150
PHOTO_DPI = 130
SCREENSHOT_DPI = 110


# --------------------------------------------------------------------- PDF --

def _pdf_styles(font: str = "Helvetica"):
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle

    bold = {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold"}[font]
    body = ParagraphStyle("body", fontName=font, fontSize=10, leading=13)
    return {
        "body": body,
        "small": ParagraphStyle("small", parent=body, fontSize=9, leading=12),
        "right": ParagraphStyle("right", parent=body, alignment=TA_RIGHT),
        "name": ParagraphStyle("name", parent=body, fontName=bold, fontSize=18, leading=22, alignment=TA_CENTER),
        "name_left": ParagraphStyle("name_left", parent=body, fontName=bold, fontSize=20, leading=24),
        "contact": ParagraphStyle("contact", parent=body, alignment=TA_CENTER, spaceAfter=6),
        "section": ParagraphStyle("section", parent=body, fontName=bold, fontSize=11, leading=14, spaceBefore=10, spaceAfter=4),
        "bullet": ParagraphStyle("bullet", parent=body, leftIndent=14, bulletIndent=2),
        "side_bullet": ParagraphStyle("side_bullet", parent=body, fontSize=9, leading=12),
    }


def _bullets(job: Dict[str, Any], style) -> List[Any]:
    from reportlab.platypus import Paragraph

    return [Paragraph(esc(b), style, bulletText="•") for b in job["bullets"]]


def pdf_single(p: Dict[str, Any], path: Path) -> None:
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.units import inch
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    s = _pdf_styles()
    doc = SimpleDocTemplate(
        str(path), pagesize=letter, invariant=1,
        leftMargin=0.75 * inch, rightMargin=0.75 * inch, topMargin=0.7 * inch, bottomMargin=0.7 * inch,
        title="Synthetic test document", author="RecruitIQ eval corpus",
    )
    story: List[Any] = [
        Paragraph(esc(p["name"]), s["name"]),
        Paragraph(esc(" | ".join(layout.contact_items(p))), s["contact"]),
        Paragraph("SUMMARY", s["section"]),
        Paragraph(esc(p["summary"]), s["body"]),
    ]
    if p.get("military"):
        story.append(Paragraph("MILITARY SERVICE", s["section"]))
        story += [Paragraph(esc(line), s["body"]) for line in layout.military_lines(p)]
    story.append(Paragraph(layout.experience_heading(p), s["section"]))
    for job in p["experience"]:
        header = Table(
            [[Paragraph(f"<b>{esc(job['title'])}</b>", s["body"]), Paragraph(esc(layout.date_range(job, p)), s["right"])]],
            colWidths=[4.6 * inch, 2.4 * inch],
        )
        header.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(header)
        story.append(Paragraph(f"<i>{esc(job['company'])}, {esc(job['location'])}</i>", s["body"]))
        story += [Paragraph(esc(line), s["small"]) for line in layout.federal_lines(job)]
        story += _bullets(job, s["bullet"])
        story.append(Spacer(1, 6))
    story.append(Paragraph("EDUCATION", s["section"]))
    story += [Paragraph(esc(layout.edu_line(e)), s["body"]) for e in p["education"]]
    if p["certifications"]:
        story.append(Paragraph("CERTIFICATIONS", s["section"]))
        story += [Paragraph(esc(layout.cert_line(c)), s["body"]) for c in p["certifications"]]
    if p["projects"]:
        story.append(Paragraph("PROJECTS", s["section"]))
        story += [Paragraph(f"<b>{esc(pr['name'])}</b>: {esc(pr['description'])}", s["body"]) for pr in p["projects"]]
    story.append(Paragraph("SKILLS", s["section"]))
    story.append(Paragraph(esc(", ".join(p["skills"])), s["body"]))
    doc.build(story)


def pdf_two_column(p: Dict[str, Any], path: Path) -> None:
    """Sidebar on the left (contact, skills, certifications, education), job
    history on the right. A parser that reads straight across the page mixes
    the two."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.units import inch
    from reportlab.platypus import BaseDocTemplate, Frame, FrameBreak, NextPageTemplate, PageTemplate, Paragraph, Spacer

    s = _pdf_styles()
    width, height = letter
    side = Frame(0.35 * inch, 0.5 * inch, 2.15 * inch, height - 1.0 * inch, id="side", showBoundary=0)
    main = Frame(2.8 * inch, 0.5 * inch, 5.3 * inch, height - 1.0 * inch, id="main", showBoundary=0)
    rest = Frame(2.8 * inch, 0.5 * inch, 5.3 * inch, height - 1.0 * inch, id="rest", showBoundary=0)

    def shade(canvas, _doc):
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#E8ECF1"))
        canvas.rect(0, 0, 2.62 * inch, height, stroke=0, fill=1)
        canvas.restoreState()

    doc = BaseDocTemplate(
        str(path), pagesize=letter, invariant=1,
        title="Synthetic test document", author="RecruitIQ eval corpus",
    )
    doc.addPageTemplates([
        PageTemplate(id="first", frames=[side, main], onPage=shade),
        PageTemplate(id="rest", frames=[rest], onPage=shade),
    ])

    story: List[Any] = [NextPageTemplate("rest"), Paragraph("CONTACT", s["section"])]
    story += [Paragraph(esc(item), s["small"]) for item in layout.contact_items(p)]
    story.append(Paragraph("SKILLS", s["section"]))
    story += [Paragraph(esc(skill), s["small"]) for skill in p["skills"]]
    if p["certifications"]:
        story.append(Paragraph("CERTIFICATIONS", s["section"]))
        for c in p["certifications"]:
            story.append(Paragraph(esc(c["name"]), s["small"]))
            story.append(Paragraph(esc(", ".join(x for x in (c.get("issuer"), c["year"]) if x)), s["small"]))
            story.append(Spacer(1, 3))
    story.append(Paragraph("EDUCATION", s["section"]))
    for e in p["education"]:
        story.append(Paragraph(esc(layout.degree_text(e)), s["small"]))
        story.append(Paragraph(esc(e["institution"]), s["small"]))
        story.append(Paragraph(esc(e["year"]), s["small"]))
        story.append(Spacer(1, 3))
    if p.get("military"):
        story.append(Paragraph("MILITARY SERVICE", s["section"]))
        story += [Paragraph(esc(line), s["small"]) for line in layout.military_lines(p)]

    story.append(FrameBreak())
    story.append(Paragraph(esc(p["name"]), s["name_left"]))
    story.append(Paragraph("SUMMARY", s["section"]))
    story.append(Paragraph(esc(p["summary"]), s["body"]))
    story.append(Paragraph(layout.experience_heading(p), s["section"]))
    for job in p["experience"]:
        story.append(Paragraph(f"<b>{esc(job['title'])}</b>", s["body"]))
        story.append(Paragraph(f"{esc(job['company'])} | {esc(job['location'])}", s["body"]))
        story.append(Paragraph(f"<i>{esc(layout.date_range(job, p))}</i>", s["body"]))
        story += [Paragraph(esc(line), s["small"]) for line in layout.federal_lines(job)]
        story += _bullets(job, s["bullet"])
        story.append(Spacer(1, 6))
    if p["projects"]:
        story.append(Paragraph("PROJECTS", s["section"]))
        story += [Paragraph(f"<b>{esc(pr['name'])}</b>: {esc(pr['description'])}", s["body"]) for pr in p["projects"]]
    doc.build(story)


def pdf_table(p: Dict[str, Any], path: Path) -> None:
    """Jobs, education and certifications laid out as bordered tables."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.units import inch
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

    s = _pdf_styles("Times-Roman")
    grid = TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.6, colors.black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DDDDDD")),
    ])
    doc = SimpleDocTemplate(
        str(path), pagesize=letter, invariant=1,
        leftMargin=0.75 * inch, rightMargin=0.75 * inch, topMargin=0.7 * inch, bottomMargin=0.7 * inch,
        title="Synthetic test document", author="RecruitIQ eval corpus",
    )
    story: List[Any] = [
        Paragraph(esc(p["name"]), s["name"]),
        Paragraph(esc(" | ".join(layout.contact_items(p))), s["contact"]),
        Paragraph("SUMMARY", s["section"]),
        Paragraph(esc(p["summary"]), s["body"]),
    ]
    if p.get("military"):
        story.append(Paragraph("MILITARY SERVICE", s["section"]))
        story += [Paragraph(esc(line), s["body"]) for line in layout.military_lines(p)]

    story.append(Paragraph(layout.experience_heading(p), s["section"]))
    rows: List[List[Any]] = [[Paragraph("<b>Dates</b>", s["body"]), Paragraph("<b>Position</b>", s["body"])]]
    for job in p["experience"]:
        cell = [
            Paragraph(f"<b>{esc(job['title'])}</b>", s["body"]),
            Paragraph(f"{esc(job['company'])}, {esc(job['location'])}", s["body"]),
        ]
        cell += [Paragraph(esc(line), s["small"]) for line in layout.federal_lines(job)]
        cell += _bullets(job, s["bullet"])
        rows.append([Paragraph(esc(layout.date_range(job, p)), s["body"]), cell])
    table = Table(rows, colWidths=[1.5 * inch, 5.5 * inch], repeatRows=1)
    table.setStyle(grid)
    story.append(table)

    story.append(Paragraph("EDUCATION", s["section"]))
    rows = [[Paragraph(f"<b>{h}</b>", s["body"]) for h in ("Year", "Qualification", "School")]]
    rows += [
        [Paragraph(esc(e["year"]), s["body"]), Paragraph(esc(layout.degree_text(e)), s["body"]), Paragraph(esc(e["institution"]), s["body"])]
        for e in p["education"]
    ]
    table = Table(rows, colWidths=[0.8 * inch, 3.1 * inch, 3.1 * inch])
    table.setStyle(grid)
    story.append(table)

    if p["certifications"]:
        story.append(Paragraph("CERTIFICATIONS", s["section"]))
        rows = [[Paragraph(f"<b>{h}</b>", s["body"]) for h in ("Certification", "Issued by", "Year")]]
        rows += [
            [Paragraph(esc(c["name"]), s["body"]), Paragraph(esc(c.get("issuer") or ""), s["body"]), Paragraph(esc(c["year"]), s["body"])]
            for c in p["certifications"]
        ]
        table = Table(rows, colWidths=[3.6 * inch, 2.6 * inch, 0.8 * inch])
        table.setStyle(grid)
        story.append(table)

    if p["projects"]:
        story.append(Paragraph("PROJECTS", s["section"]))
        story += [Paragraph(f"<b>{esc(pr['name'])}</b>: {esc(pr['description'])}", s["body"]) for pr in p["projects"]]

    story.append(Paragraph("SKILLS", s["section"]))
    skills = list(p["skills"])
    while len(skills) % 3:
        skills.append("")
    rows = [[Paragraph(esc(x), s["body"]) for x in skills[i:i + 3]] for i in range(0, len(skills), 3)]
    table = Table(rows, colWidths=[2.33 * inch] * 3)
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.6, colors.black)]))
    story.append(table)
    doc.build(story)


# -------------------------------------------------------------------- Word --

def _new_docx():
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    props = doc.core_properties
    props.author = "RecruitIQ eval corpus"
    props.title = "Synthetic test document"
    props.created = props.modified = datetime(2026, 1, 1)
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    return doc


def _docx_job_header(doc, job, p) -> None:
    from docx.enum.text import WD_TAB_ALIGNMENT
    from docx.shared import Inches

    para = doc.add_paragraph()
    para.paragraph_format.tab_stops.add_tab_stop(Inches(6.0), WD_TAB_ALIGNMENT.RIGHT)
    para.add_run(job["title"]).bold = True
    para.add_run("\t" + layout.date_range(job, p))
    doc.add_paragraph().add_run(f"{job['company']}, {job['location']}").italic = True
    for line in layout.federal_lines(job):
        doc.add_paragraph(line)


def _docx_body(doc, p, include_contact: bool = True) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    if include_contact:
        doc.add_heading(p["name"], level=0)
        contact = doc.add_paragraph(" | ".join(layout.contact_items(p)))
        contact.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_heading("SUMMARY", level=1)
    doc.add_paragraph(p["summary"])
    if p.get("military"):
        doc.add_heading("MILITARY SERVICE", level=1)
        for line in layout.military_lines(p):
            doc.add_paragraph(line)
    doc.add_heading(layout.experience_heading(p), level=1)
    for job in p["experience"]:
        _docx_job_header(doc, job, p)
        for b in job["bullets"]:
            doc.add_paragraph(b, style="List Bullet")
    doc.add_heading("EDUCATION", level=1)
    for e in p["education"]:
        doc.add_paragraph(layout.edu_line(e))
    if p["certifications"]:
        doc.add_heading("CERTIFICATIONS", level=1)
        for c in p["certifications"]:
            doc.add_paragraph(layout.cert_line(c))
    if p["projects"]:
        doc.add_heading("PROJECTS", level=1)
        for pr in p["projects"]:
            para = doc.add_paragraph()
            para.add_run(pr["name"]).bold = True
            para.add_run(f": {pr['description']}")
    doc.add_heading("SKILLS", level=1)
    doc.add_paragraph(", ".join(p["skills"]))


def docx_plain(p: Dict[str, Any], path: Path) -> None:
    doc = _new_docx()
    _docx_body(doc, p)
    doc.save(str(path))


def docx_header(p: Dict[str, Any], path: Path) -> None:
    """Name and contact details live in the page header, not the body."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    doc = _new_docx()
    header = doc.sections[0].header
    first = header.paragraphs[0]
    first.alignment = WD_ALIGN_PARAGRAPH.CENTER
    first.add_run(p["name"]).bold = True
    second = header.add_paragraph(" | ".join(layout.contact_items(p)))
    second.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _docx_body(doc, p, include_contact=False)
    doc.save(str(path))


def docx_table(p: Dict[str, Any], path: Path) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    doc = _new_docx()
    doc.add_heading(p["name"], level=0)
    doc.add_paragraph(" | ".join(layout.contact_items(p))).alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_heading("SUMMARY", level=1)
    doc.add_paragraph(p["summary"])
    if p.get("military"):
        doc.add_heading("MILITARY SERVICE", level=1)
        for line in layout.military_lines(p):
            doc.add_paragraph(line)

    doc.add_heading(layout.experience_heading(p), level=1)
    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"
    table.rows[0].cells[0].text = "Dates"
    table.rows[0].cells[1].text = "Position"
    for job in p["experience"]:
        row = table.add_row().cells
        row[0].text = layout.date_range(job, p)
        row[1].paragraphs[0].add_run(job["title"]).bold = True
        row[1].add_paragraph(f"{job['company']}, {job['location']}")
        for line in layout.federal_lines(job):
            row[1].add_paragraph(line)
        for b in job["bullets"]:
            row[1].add_paragraph(b, style="List Bullet")

    doc.add_heading("EDUCATION", level=1)
    table = doc.add_table(rows=1, cols=3)
    table.style = "Table Grid"
    for cell, text in zip(table.rows[0].cells, ("Year", "Qualification", "School")):
        cell.text = text
    for e in p["education"]:
        row = table.add_row().cells
        row[0].text, row[1].text, row[2].text = e["year"], layout.degree_text(e), e["institution"]

    if p["certifications"]:
        doc.add_heading("CERTIFICATIONS", level=1)
        table = doc.add_table(rows=1, cols=3)
        table.style = "Table Grid"
        for cell, text in zip(table.rows[0].cells, ("Certification", "Issued by", "Year")):
            cell.text = text
        for c in p["certifications"]:
            row = table.add_row().cells
            row[0].text, row[1].text, row[2].text = c["name"], c.get("issuer") or "", c["year"]

    if p["projects"]:
        doc.add_heading("PROJECTS", level=1)
        for pr in p["projects"]:
            doc.add_paragraph(layout.project_line(pr))
    doc.add_heading("SKILLS", level=1)
    doc.add_paragraph(", ".join(p["skills"]))
    doc.save(str(path))


def docx_two_column(p: Dict[str, Any], path: Path) -> None:
    """The common Word template: one invisible two-cell table, sidebar on the
    left and job history on the right."""
    from docx.shared import Inches

    doc = _new_docx()
    table = doc.add_table(rows=1, cols=2)
    side, main = table.rows[0].cells
    side.width, main.width = Inches(2.1), Inches(4.4)

    def heading(cell, text):
        cell.add_paragraph().add_run(text).bold = True

    side.paragraphs[0].add_run("CONTACT").bold = True
    for item in layout.contact_items(p):
        side.add_paragraph(item)
    heading(side, "SKILLS")
    for skill in p["skills"]:
        side.add_paragraph(skill)
    if p["certifications"]:
        heading(side, "CERTIFICATIONS")
        for c in p["certifications"]:
            side.add_paragraph(c["name"])
            side.add_paragraph(", ".join(x for x in (c.get("issuer"), c["year"]) if x))
    heading(side, "EDUCATION")
    for e in p["education"]:
        side.add_paragraph(layout.degree_text(e))
        side.add_paragraph(e["institution"])
        side.add_paragraph(e["year"])
    if p.get("military"):
        heading(side, "MILITARY SERVICE")
        for line in layout.military_lines(p):
            side.add_paragraph(line)

    name_run = main.paragraphs[0].add_run(p["name"])
    name_run.bold = True
    heading(main, "SUMMARY")
    main.add_paragraph(p["summary"])
    heading(main, layout.experience_heading(p))
    for job in p["experience"]:
        main.add_paragraph().add_run(job["title"]).bold = True
        main.add_paragraph(f"{job['company']} | {job['location']}")
        main.add_paragraph().add_run(layout.date_range(job, p)).italic = True
        for line in layout.federal_lines(job):
            main.add_paragraph(line)
        for b in job["bullets"]:
            main.add_paragraph(b, style="List Bullet")
    if p["projects"]:
        heading(main, "PROJECTS")
        for pr in p["projects"]:
            main.add_paragraph(layout.project_line(pr))
    doc.save(str(path))


def _identity_leaks(path: Path, names: List[str]) -> List[str]:
    """Names from this machine that ended up inside a written file."""
    data = path.read_bytes().lower()
    return [n for n in names if n and (n.lower().encode("utf-8") in data or n.lower().encode("utf-16-le") in data)]


def doc_legacy(p: Dict[str, Any], path: Path) -> bool:
    """Save a one-column Word document in the pre-2007 binary .doc format.
    Needs Microsoft Word; returns False when it is not available.

    Word stamps the signed-in Office user into every file it saves ("last
    saved by"). This repository is public, so the document information is
    removed before saving and the result is checked for the Office user name
    and the Windows login; a file that still carries either is deleted.
    """
    if sys.platform != "win32":
        return False
    import getpass

    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "source.docx"
        docx_plain(p, source)
        script = (
            "$ErrorActionPreference = 'Stop'; "
            "$word = New-Object -ComObject Word.Application; $word.Visible = $false; "
            "try { "
            "Write-Output $word.UserName; "
            f"$doc = $word.Documents.Open('{source}'); "
            "$doc.RemoveDocumentInformation(99); "  # wdRDIAll
            "$doc.RemovePersonalInformation = $true; "
            f"$doc.SaveAs2('{path.resolve()}', 0); $doc.Close($false) "
            "} finally { $word.Quit() }"
        )
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=180,
        )
    if done.returncode != 0:
        print(f"    Word could not write {path.name}: {done.stderr.strip()[:300]}")
        return False
    office_user = (done.stdout.strip().splitlines() or [""])[0].strip()
    names = [getpass.getuser(), office_user, *office_user.split()]
    leaks = _identity_leaks(path, [n for n in names if len(n) >= 4])
    if leaks:
        path.unlink()
        print(f"    {path.name} still carried a local user name after cleaning; deleted it")
        return False
    return True


# ---------------------------------------------------------- scans and photos --

def _render_pages(pdf_path: Path, dpi: int):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        return [pdf[i].render(scale=dpi / 72).to_pil().convert("RGB") for i in range(len(pdf))]
    finally:
        pdf.close()


def _seed(name: str) -> int:
    return sum(ord(ch) * (i + 1) for i, ch in enumerate(name)) % (2 ** 32)


def pdf_scan(source_pdf: Path, path: Path) -> None:
    """A flatbed scan: every page is a slightly crooked grey picture, and the
    PDF holds no text at all."""
    import numpy as np
    from PIL import Image, ImageFilter

    rng = np.random.default_rng(_seed(path.name))
    pages = []
    for page in _render_pages(source_pdf, SCAN_DPI):
        grey = page.convert("L").rotate(0.6, resample=Image.BICUBIC, fillcolor=255)
        arr = np.asarray(grey).astype("float32")
        arr = arr * 0.93 + 12 + rng.normal(0, 3.0, arr.shape)
        grey = Image.fromarray(np.clip(arr, 0, 255).astype("uint8")).filter(ImageFilter.GaussianBlur(0.5))
        pages.append(grey)
    pages[0].save(str(path), "PDF", resolution=SCAN_DPI, save_all=True, append_images=pages[1:], quality=45)


def jpg_photo(source_pdf: Path, path: Path) -> None:
    """A phone photo of a printed page: tilted, on a desk, uneven light."""
    import numpy as np
    from PIL import Image, ImageFilter

    pages = _render_pages(source_pdf, PHOTO_DPI)
    if len(pages) != 1:
        raise ValueError(f"{path.name}: a photo holds one page, but the resume has {len(pages)}")
    rng = np.random.default_rng(_seed(path.name))
    page = pages[0]
    desk = (96, 86, 76)
    canvas = Image.new("RGB", (page.width + 140, page.height + 140), desk)
    canvas.paste(page, (70, 70))
    canvas = canvas.rotate(2.2, resample=Image.BICUBIC, expand=True, fillcolor=desk)
    arr = np.asarray(canvas).astype("float32")
    h, w = arr.shape[:2]
    gy, gx = np.mgrid[0:h, 0:w]
    light = 1.0 - 0.26 * ((gx / w) * 0.6 + (gy / h) * 0.4)
    arr = arr * light[..., None] * np.array([1.0, 0.97, 0.91], dtype="float32")
    arr += rng.normal(0, 3.5, arr.shape)
    out = Image.fromarray(np.clip(arr, 0, 255).astype("uint8")).filter(ImageFilter.GaussianBlur(0.7))
    out.save(str(path), "JPEG", quality=58)


def png_screenshot(source_pdf: Path, path: Path) -> None:
    """A clean screenshot of the first page, as someone would paste from a viewer."""
    pages = _render_pages(source_pdf, SCREENSHOT_DPI)
    if len(pages) != 1:
        raise ValueError(f"{path.name}: a screenshot holds one page, but the resume has {len(pages)}")
    pages[0].convert("L").save(str(path), "PNG", optimize=True)


# -------------------------------------------------------------------- build --

RENDERERS = {
    "pdf_single": pdf_single,
    "pdf_two_column": pdf_two_column,
    "pdf_table": pdf_table,
    "docx": docx_plain,
    "docx_table": docx_table,
    "docx_two_column": docx_two_column,
    "docx_header": docx_header,
}
FROM_PDF = {"pdf_scan": pdf_scan, "jpg_photo": jpg_photo, "png_screenshot": png_screenshot}


def build(only: List[str] | None = None, legacy_doc: bool = False) -> List[Dict[str, str]]:
    FILES.mkdir(exist_ok=True)
    manifest: List[Dict[str, str]] = []
    with tempfile.TemporaryDirectory() as tmp:
        for p in PERSONAS:
            pid = p["id"]
            for variant in VARIANTS[pid]:
                name = file_name(pid, variant)
                manifest.append({"file": name, "persona": pid, "variant": variant})
                if only and pid not in only:
                    continue
                target = FILES / name
                if variant == "txt":
                    target.write_text(layout.canonical_text(p), encoding="utf-8", newline="\n")
                elif variant in RENDERERS:
                    RENDERERS[variant](p, target)
                elif variant in FROM_PDF:
                    source = Path(tmp) / f"{pid}-source.pdf"
                    pdf_single(p, source)
                    FROM_PDF[variant](source, target)
                elif variant == "doc_legacy":
                    if not legacy_doc:
                        state = "kept" if target.exists() else "MISSING (run with --legacy-doc on Windows with Word)"
                        print(f"  {name}: {state}")
                        continue
                    if not doc_legacy(p, target):
                        print(f"  {name}: could not be written")
                        continue
                else:
                    raise ValueError(f"unknown variant {variant}")
                print(f"  {name}: {target.stat().st_size / 1024:.0f} KB")
    (ROOT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--only", help="comma-separated persona ids, e.g. c03,c07")
    parser.add_argument("--legacy-doc", action="store_true", help="also write .doc files (needs Microsoft Word)")
    args = parser.parse_args()
    built = build(args.only.split(",") if args.only else None, args.legacy_doc)
    print(f"{len(built)} files listed in manifest.json")
