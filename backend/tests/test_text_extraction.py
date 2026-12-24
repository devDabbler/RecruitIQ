"""The file reader: every kind of resume file in, undamaged text out.

Runs on the synthetic corpus in evals/corpus (no AI, no database). The OCR
tests need the tesseract program and are skipped where it is not installed.
"""
import json
import shutil
from pathlib import Path

import pytest

from backend.utils.resume_parsing import text_extraction as tx
from backend.utils.resume_parsing.text_extraction import (
    OcrUnavailableError,
    UnreadableFileError,
    extract_text,
    html_to_text,
    layout_text,
    normalize_text,
    rtf_to_text,
)
from evals import corpus_scorer as scorer
from evals.corpus.personas import BY_ID

CORPUS = Path(__file__).resolve().parents[2] / "evals" / "corpus"
FILES = CORPUS / "files"
MANIFEST = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))
PICTURES = ("pdf_scan", "jpg_photo", "png_screenshot")
TEXT_FILES = [m for m in MANIFEST if m["variant"] not in PICTURES]
PICTURE_FILES = [m for m in MANIFEST if m["variant"] in PICTURES]

needs_ocr = pytest.mark.skipif(not tx.ocr_available(), reason="tesseract is not installed")


def _facts(text, persona_id):
    counts = scorer.score_text(text, BY_ID[persona_id])
    return sum(v[0] for v in counts.values()), sum(v[1] for v in counts.values()), counts


# ------------------------------------------------------------ whole files --

@pytest.mark.parametrize("entry", TEXT_FILES, ids=[m["file"] for m in TEXT_FILES])
def test_every_fact_survives_reading_a_file_with_a_text_layer(entry):
    """PDF (one column, sidebar, tables), Word (.docx and .doc) and plain text:
    every title, employer, date, bullet, certification and project must come
    out of the reader unbroken."""
    got = extract_text(str(FILES / entry["file"]))
    right, total, counts = _facts(got.text, entry["persona"])
    assert right == total, counts
    assert not got.used_ocr


@needs_ocr
@pytest.mark.parametrize("entry", PICTURE_FILES, ids=[m["file"] for m in PICTURE_FILES])
def test_scans_photos_and_screenshots_are_read_with_ocr(entry):
    got = extract_text(str(FILES / entry["file"]))
    right, total, counts = _facts(got.text, entry["persona"])
    assert got.used_ocr
    # OCR misreads the odd word ("Led a" as "Leda"); it must not lose a job.
    assert right / total >= 0.85, counts
    for field in ("titles", "employers"):
        assert counts[field][0] == counts[field][1], counts


def test_pdf_words_are_not_respelled():
    """The old cleanup turned "Led a team" into "Leda team", "BrightPath" into
    "Bright Path" and "McAllister" into "Mc Allister"."""
    text = extract_text(str(FILES / "c01-pdf-single.pdf")).text
    for intact in ("Led a team of 6 engineers", "BrightPath Logistics", "TypeScript",
                   "PostgreSQL", "GitHub Actions", "McAllister & Reyes Consulting",
                   "route-planning time from 14 seconds to 3"):
        assert intact in text
    for damage in ("Leda team", "Bright Path", "Type Script", "Mc Allister", "(cid:"):
        assert damage not in text


def test_sidebar_pdf_is_read_one_column_at_a_time():
    text = extract_text(str(FILES / "c01-pdf-two-column.pdf")).text
    lines = text.split("\n")
    # A wrapped bullet in the main column is followed by its own continuation,
    # not by a line from the sidebar.
    first = next(i for i, ln in enumerate(lines) if ln.startswith("\u2022 Led a team of 6 engineers"))
    assert lines[first + 1].startswith("PostgreSQL, cutting median route-planning time")
    # The sidebar is one block: its last heading comes before the main column starts.
    assert text.index("CERTIFICATIONS") < text.index("EXPERIENCE")
    assert text.index("Kubernetes") < text.index("Senior Software Engineer")
    # No line mixes a sidebar skill with main-column text.
    assert not any("Docker" in ln and len(ln) > 20 for ln in lines)


def test_ruled_tables_are_read_row_by_row():
    text = extract_text(str(FILES / "c09-pdf-table.pdf")).text
    assert "CompTIA A+ | CompTIA | 2017" in text
    assert "2016 | Associate of Applied Science in Information Technology | Mesa Community College" in text
    # A cell that holds a list keeps its lines.
    assert "\u2022 Patched the full server fleet monthly with a 98% first-pass success rate" in text


def test_old_word_files_are_read_natively():
    got = extract_text(str(FILES / "c06-doc-legacy.doc"))
    assert got.method == "doc"
    assert "Program Analyst" in got.text
    assert "Supervisor: Gregory Banks, (757) 555-0101, may contact" in got.text


# ------------------------------------------------- content, not extension --

def test_a_docx_named_doc_is_read_as_what_it_is(tmp_path):
    disguised = tmp_path / "upload.doc"
    shutil.copy(FILES / "c07-docx.docx", disguised)
    got = extract_text(str(disguised))
    assert got.method == "docx"
    assert "Greenfield Family Dental" in got.text


def test_rtf_saved_as_doc(tmp_path):
    rtf = (
        r"{\rtf1\ansi\deff0{\fonttbl{\f0 Arial;}}{\info{\author Nobody}}"
        r"\f0\fs22 Dana Whitlock\par Office Manager\tab 2019 \endash  Present\par "
        r"{\pict\wmetafile8 0102030405}"
        r"\bullet  Caf\'e9 payroll for 12 staff\par Na\u239?ve bookkeeping\par}"
    )
    path = tmp_path / "upload.doc"
    path.write_text(rtf, encoding="ascii")
    got = extract_text(str(path))
    assert got.method == "rtf"
    lines = got.text.split("\n")
    assert lines[0] == "Dana Whitlock"
    # The tab that sets the dates apart from the title is kept as a mark.
    assert lines[1] == "Office Manager | 2019 \u2013 Present"
    assert lines[2] == "\u2022 Caf\u00e9 payroll for 12 staff"
    assert lines[3] == "Na\u00efve bookkeeping"
    assert "Arial" not in got.text and "Nobody" not in got.text and "0102030405" not in got.text


def test_html_saved_as_doc(tmp_path):
    path = tmp_path / "upload.doc"
    path.write_text(
        "<html><head><title>x</title><style>p{color:red}</style></head><body>"
        "<h1>Dana Whitlock</h1><p>Office Manager</p><ul><li>Ran payroll</li><li>Ordered supplies</li></ul>"
        "</body></html>",
        encoding="utf-8",
    )
    got = extract_text(str(path))
    assert got.method == "html"
    assert got.text.split("\n") == ["Dana Whitlock", "", "Office Manager", "", "\u2022 Ran payroll", "", "\u2022 Ordered supplies"]


def test_unsupported_and_broken_files_fail_with_a_message_that_hides_the_path(tmp_path):
    archive = tmp_path / "secret-folder-name.docx"
    import zipfile

    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("hello.txt", "not a word file")
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")
    for path in (archive, empty, tmp_path / "missing.pdf"):
        with pytest.raises(UnreadableFileError) as err:
            extract_text(str(path))
        assert "secret-folder-name" not in str(err.value)
        assert str(tmp_path) not in str(err.value)


def test_a_picture_without_ocr_fails_clearly(monkeypatch):
    monkeypatch.setattr(tx, "ocr_available", lambda: False)
    for name in ("c03-jpg-photo.jpg", "c01-pdf-scan.pdf"):
        with pytest.raises(OcrUnavailableError) as err:
            extract_text(str(FILES / name))
        assert "scan or a photo" in str(err.value)


# ------------------------------------------------------------ photographs --

DESK = 70


def _drawn_page(width=1000, height=1300):
    """A white page with lines of 'text': rows of short dark bars, a bullet
    list and headings. Drawn, so these tests need no OCR."""
    from PIL import Image, ImageDraw

    page = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(page)
    y = 90
    for row in range(48):
        x, end = 90, (880 if row % 7 else 420)
        while x < end:
            w = 22 + (row * 7 + x) % 46
            draw.rectangle((x, y, min(x + w, end), y + 11), fill=25)
            x += w + 12
        y += 24 if row % 7 else 40
    return page


def _photographed(page, tilt=0.0, shadow=1.0, desk=True):
    """The page as a phone would take it: lying on a dark desk, turned by
    `tilt` degrees, and darker towards one side by `shadow`."""
    from PIL import Image, ImageEnhance

    back = DESK if desk else 255
    photo = Image.new("L", (int(page.width * 1.3), int(page.height * 1.25)), back)
    turned = page.convert("L").rotate(tilt, expand=True, fillcolor=back, resample=Image.BICUBIC)
    photo.paste(turned, ((photo.width - turned.width) // 2, (photo.height - turned.height) // 2))
    if shadow < 1.0:
        shade = Image.linear_gradient("L").rotate(90).resize(photo.size)
        photo = Image.composite(photo, ImageEnhance.Brightness(photo).enhance(shadow), shade)
    return photo


def test_a_level_evenly_lit_page_is_left_exactly_as_it_is():
    """A clean scan or a screenshot is read once, the way it always was."""
    page = _drawn_page()
    assert tx._tilt(page) == 0.0
    assert not tx._light_is_uneven(tx._paper(page))
    assert tx._set_right(page) is None


@pytest.mark.parametrize("tilt", [-14.0, -6.0, -3.5, 2.0, 9.0, 18.0])
def test_the_tilt_of_a_photographed_page_is_measured(tilt):
    found = tx._tilt(_photographed(_drawn_page(), tilt=tilt))
    # The angle to turn the picture by is the opposite of the way it lies.
    assert abs(found + tilt) <= 1.0, found


def test_a_shadow_or_a_desk_is_not_taken_for_a_tilt():
    assert tx._tilt(_photographed(_drawn_page(), tilt=0.0, shadow=0.5)) == 0.0


def test_a_flatbed_scan_half_a_degree_off_is_not_turned():
    scan = _photographed(_drawn_page(), tilt=0.5, desk=False)
    assert tx._set_right(scan) is None


def test_a_page_set_right_is_level_and_evenly_lit():
    photo = _photographed(_drawn_page(), tilt=6.0, shadow=0.5)
    assert tx._light_is_uneven(tx._paper(photo))
    again = tx._set_right(photo)
    assert again is not None
    assert abs(tx._tilt(again)) < tx.WORTH_TURNING
    # The desk and the shadow are gone: what is left around the ink is white.
    assert not tx._light_is_uneven(tx._paper(again))
    # Turning grew the canvas, so nothing at the edge of the page was lost.
    assert again.width >= photo.width and again.height >= photo.height


def _reading(count, sure):
    words = [{"x0": 10.0 + 40 * (i % 10), "x1": 40.0 + 40 * (i % 10), "top": 20.0 * (i // 10),
              "bottom": 20.0 * (i // 10) + 12, "text": f"w{i}", "conf": 95.0 if i < sure else 20.0}
             for i in range(count)]
    return words, {}


@pytest.mark.parametrize("sure_again, kept", [(104, "first"), (110, "first"), (111, "again"), (220, "again")])
def test_the_second_reading_is_kept_only_when_it_is_clearly_fuller(monkeypatch, sure_again, kept):
    """A picture tesseract already reads well must come out as it always
    did: on the corpus's photographs the two readings are a word apart, and
    swapping them lost a date."""
    readings = iter([_reading(120, 100), _reading(230, sure_again)])
    monkeypatch.setattr(tx, "ocr_available", lambda: True)
    monkeypatch.setattr(tx, "_ocr_words", lambda image: next(readings))
    text = tx._ocr_image(_photographed(_drawn_page(), tilt=6.0))
    assert len(text.split()) == (120 if kept == "first" else 230)


def test_a_level_page_is_read_once(monkeypatch):
    calls = []
    monkeypatch.setattr(tx, "ocr_available", lambda: True)
    monkeypatch.setattr(tx, "_ocr_words", lambda image: calls.append(1) or _reading(50, 50))
    tx._ocr_image(_drawn_page())
    assert len(calls) == 1


@needs_ocr
@pytest.mark.parametrize("tilt, shadow, desk", [(9.0, 0.6, True), (-6.0, 0.8, True), (0.0, 0.6, False)],
                         ids=["tilted-and-shadowed", "tilted", "level-with-a-shadow"])
def test_a_phone_photograph_off_level_or_in_shadow_is_read(monkeypatch, tilt, shadow, desk):
    """What this is for: tesseract lost most of a page photographed a few
    degrees off level, and every line it lost was then reported as a place
    where the two readers of a photograph disagree."""
    entry = next(m for m in MANIFEST if m["variant"] == "pdf_single")
    page = tx.render_pdf_pages(FILES / entry["file"], [0], 150)[0]
    photo = _photographed(page, tilt=tilt, shadow=shadow, desk=desk)

    right, total, counts = _facts(tx._ocr_image(photo), entry["persona"])
    assert right / total >= 0.85, counts
    for field in ("titles", "employers"):
        assert counts[field][0] == counts[field][1], counts

    # And it is the setting right that does it.
    monkeypatch.setattr(tx, "_set_right", lambda image: None)
    as_before, _, _ = _facts(tx._ocr_image(photo), entry["persona"])
    assert as_before < right


# ------------------------------------------------------------ normalising --

def test_normalize_never_changes_a_word():
    original = "Led a team at PayPal and McKinsey\nusing TypeScript, PostgreSQL and GitHub\nfor a 2019AB rollout (phase 2)"
    assert normalize_text(original) == original


def test_normalize_keeps_wrapped_lines_apart():
    assert normalize_text("built the\nplatform") == "built the\nplatform"


def test_normalize_tidies_characters_only():
    assert normalize_text("(cid:127) Ran payroll") == "\u2022 Ran payroll"
    assert normalize_text("\uf0b7 Ran payroll") == "\u2022 Ran payroll"
    assert normalize_text("of\ufb01ce work\ufb02ow") == "office workflow"
    assert normalize_text("a\u00a0b\u200b c  d") == "a b c d"
    # A tab is not tidied away: it sets two things apart
    # (test_side_by_side_and_broken_words).
    assert normalize_text("a\u00a0b\u200b c\t d") == "a b c | d"
    assert normalize_text("one\r\n\r\n\r\n\r\ntwo  ") == "one\n\ntwo"
    # Dashes and quotes are the resume's own and stay as they are.
    assert normalize_text("2019 \u2013 2021 \u201cLead\u201d") == "2019 \u2013 2021 \u201cLead\u201d"


# ----------------------------------------------------------------- layout --

def _words(lines, x0, top, size=10, pitch=14):
    """Lay out lines of text as word boxes, roughly the way a PDF does."""
    out = []
    for row, line in enumerate(lines):
        x = x0
        for token in line.split():
            width = len(token) * size * 0.5
            out.append({"text": token, "x0": x, "x1": x + width,
                        "top": top + row * pitch, "bottom": top + row * pitch + size})
            x += width + size * 0.3
    return out


def test_layout_reads_two_columns_one_after_the_other():
    left = ["SKILLS", "Python", "SQL and reporting", "Excel", "Tableau", "Power BI", "Jira"]
    right = ["Analyst at Northwind Traders", "Built weekly sales reports for forty stores",
             "and trained six store managers to use them", "Cut month end close from nine days",
             "to four by automating reconciliations", "Presented findings to the regional director",
             "and wrote the follow up action plan"]
    words = _words(left, 40, 100) + _words(right, 220, 103)
    text = layout_text(words)
    assert text.index("Jira") < text.index("Analyst at Northwind")
    assert "and trained six store managers to use them" in text.split("\n")
    assert not any("Python" in ln and "Built" in ln for ln in text.split("\n"))


def test_layout_keeps_right_aligned_dates_on_the_title_line():
    """One column with dates pushed to the right margin is not two columns."""
    body = []
    for i in range(4):
        body += [f"Job title number {i}", "Wrote and shipped the quarterly report", "Trained new starters"]
    words = _words(body, 40, 100)
    for i in range(4):
        row_top = 100 + (i * 3) * 14
        words += [{"text": "2019", "x0": 500, "x1": 520, "top": row_top, "bottom": row_top + 10},
                  {"text": "2021", "x0": 530, "x1": 550, "top": row_top, "bottom": row_top + 10}]
    lines = layout_text(words).split("\n")
    assert "Job title number 0 2019 2021" in lines
    assert "Job title number 3 2019 2021" in lines


def _nearly_empty_page():
    """The last page of a resume, holding a few lines only: a header with
    something at each end, a centred heading, three short lines, a sentence
    that wraps on to a third line, and a footer."""
    placed = [
        ("Northwind Staffing", 100, 40), ("Presented by A Recruiter", 430, 40),
        ("Staffing and recruiting", 100, 53), ("555 0100 recruiter@northwind.example", 390, 53),
        ("VOLUNTEER WORK", 250, 100),
        ("Co-Founder", 54, 120), ("2019 to Present", 54, 134), ("Riverside Food Bank", 54, 148),
        ("Started a weekend food bank with four neighbours and grew it to serve two hundred", 54, 162),
        ("families a month across three districts with forty regular volunteers on the rota", 54, 176),
        ("and one borrowed van.", 54, 190),
        ("Presented by Northwind Staffing. Please contact your recruiter before the candidate.", 54, 750),
    ]
    words = []
    for text, x0, top in placed:
        words += _words([text], x0, top)
    return words


def test_layout_does_not_make_two_columns_of_a_nearly_empty_page():
    """A few long lines run through the band the short lines leave empty.
    They are running text, not a second column: counted as one, the page was
    read as two columns and the end of the sentence came before its start."""
    lines = [ln for ln in layout_text(_nearly_empty_page()).split("\n") if ln]
    assert lines == [
        "Northwind Staffing Presented by A Recruiter",
        "Staffing and recruiting 555 0100 recruiter@northwind.example",
        "VOLUNTEER WORK",
        "Co-Founder", "2019 to Present", "Riverside Food Bank",
        "Started a weekend food bank with four neighbours and grew it to serve two hundred",
        "families a month across three districts with forty regular volunteers on the rota",
        "and one borrowed van.",
        "Presented by Northwind Staffing. Please contact your recruiter before the candidate.",
    ]


def test_layout_still_reads_a_short_two_column_page_as_two_columns():
    """The same test must not cost a real sidebar: six short lines down the
    left with a paragraph beside them are still two columns, under a line
    that runs the width of the page."""
    top = ["Jordan Example, Senior Analyst, Columbus, Ohio, available from the first of March"]
    left = ["SKILLS", "Python", "SQL", "Excel", "Tableau", "Jira"]
    right = ["Analyst at Northwind Traders", "Built weekly sales reports for forty stores",
             "and trained six store managers to use them", "Cut month end close from nine days",
             "to four by automating reconciliations", "Presented findings to the director"]
    text = layout_text(_words(top, 40, 60) + _words(left, 40, 100) + _words(right, 220, 103))
    assert text.startswith("Jordan Example")
    assert text.index("Jira") < text.index("Analyst at Northwind")
    assert not any("Python" in ln and "Built" in ln for ln in text.split("\n"))


def _ending_at(text, x1, top):
    """One line of text pushed to the right, so that it ends at ``x1``."""
    words = _words([text], 0, top)
    shift = x1 - words[-1]["x1"]
    return [{**w, "x0": w["x0"] + shift, "x1": w["x1"] + shift} for w in words]


def test_layout_keeps_text_pushed_to_the_right_margin_beside_its_line():
    """Five schools, each at the right-hand end of its degree's line, on a
    page with little else. They end at the same place and start at different
    places: the ends of the lines to their left, not a column. Read as a
    column, every degree came first and every school after."""
    pairs = [("Bachelor of Science", "Riverbend College, 2009"), ("Master of Arts", "Ohio Valley University, 2012"),
             ("Certificate in Accounting", "Lakeshore Institute, 2014"), ("Diploma in Payroll", "Dayton Evening School, 2016"),
             ("Certificate in Auditing", "Riverbend College, 2019")]
    words = _words(["Northwind Staffing"], 100, 40) + _ending_at("Presented by A Recruiter", 560, 40)
    words += _words(["Staffing and recruiting"], 100, 53) + _ending_at("555 0100 recruiter@northwind.example", 560, 53)
    words += _words(["EDUCATION"], 54, 100)
    for row, (degree, school) in enumerate(pairs):
        words += _words([degree], 54, 120 + row * 16) + _ending_at(school, 560, 120 + row * 16)
    words += _words(["Presented by Northwind Staffing. Please contact your recruiter first."], 54, 750)
    lines = [ln for ln in layout_text(words).split("\n") if ln]
    assert lines[2:8] == ["EDUCATION"] + [f"{degree} {school}" for degree, school in pairs]
    # One line on the right that is not pushed to the margin (a row of items
    # set apart) does not make the rest a column.
    words += _words(["Payroll"], 54, 220) + _words(["Month end close"], 300, 220)
    lines = [ln for ln in layout_text(words).split("\n") if ln]
    assert lines[2:9] == ["EDUCATION"] + [f"{degree} {school}" for degree, school in pairs] + ["Payroll Month end close"]


def test_layout_splits_two_columns_in_the_space_nothing_runs_through():
    """A sidebar of short lines with two long ones. The band between the
    columns reaches in past the short lines, and its middle falls inside the
    long ones. A long sidebar line level with a line of the main text was
    then moved, whole, into the main column."""
    left = ["SKILLS AND TOOLS", "Requirements gathering", "Stakeholder interviews", "Process mapping",
            "Certified Business Analysis Professional", "Power BI dashboards", "Acceptance testing",
            "Advanced Financial Modelling and Forecasting", "Month end reporting", "Epic"]
    right = ["Analyst at Northwind Traders", "Built weekly sales reports for forty stores",
             "and trained six store managers to use them", "Cut month end close from nine days",
             "to four by automating reconciliations", "Presented findings to the regional director",
             "and wrote the follow up action plan", "Mapped the returns process end to end",
             "and removed three of its nine steps", "Wrote the desk guide the team still uses"]
    # The same tops on both sides, so every sidebar line is level with a line
    # of the main text.
    text = layout_text(_words(left, 40, 100) + _words(right, 320, 100))
    lines = text.split("\n")
    assert "Certified Business Analysis Professional" in lines
    assert "Advanced Financial Modelling and Forecasting" in lines
    assert text.index("Epic") < text.index("Analyst at Northwind")
    assert "Cut month end close from nine days" in lines


def test_rtf_and_html_helpers_drop_markup():
    assert rtf_to_text(r"{\rtf1 A{\*\generator Word}B\par C}") == "AB\nC"
    assert html_to_text("<p>a<br>b</p><script>x()</script>").split() == ["a", "b"]
