"""Items a page sets side by side stay apart, a word the page broke at a
line-end hyphen is one word again, and a piece cut out of a line is reported.
No AI and no database. Everything here is made up.
"""
import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.extractors.structured_extractor import create_extraction_prompt
from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.result_builder import resume_from_extraction
from backend.utils.resume_parsing.text_extraction import GAP_MARK, extract_text, layout_text, normalize_text

SIZE = 10


def boxes(row, top=100, size=SIZE):
    """Word boxes for one line. ``row`` is a list of (x, text): each text is
    laid out from its x with ordinary spaces between its words."""
    out = []
    for x, text in row:
        for token in text.split():
            width = len(token) * size * 0.5
            out.append({"text": token, "x0": x, "x1": x + width, "top": top, "bottom": top + size})
            x += width + size * 0.3
    return out


def line(row, **options):
    return layout_text(boxes(row), **options)


# ------------------------------------------------------------ side by side --

GRID = [(40, "Shift Planning & Rostering"), (230, "Dock Scheduling"), (420, "Vendor Scorecards")]


def test_three_items_set_side_by_side_are_kept_apart():
    assert line(GRID, mark_gaps=True) == "Shift Planning & Rostering | Dock Scheduling | Vendor Scorecards"


def test_without_the_mark_they_ran_together_which_is_what_ocr_text_still_does():
    # OCR word boxes are not steady enough to measure a gap by, so that
    # reader is left as it was.
    assert line(GRID) == "Shift Planning & Rostering Dock Scheduling Vendor Scorecards"


def test_dates_against_the_right_margin_are_set_apart_from_the_heading():
    assert line([(40, "Harborline Freight"), (480, "Mar 2019 - Present")], mark_gaps=True) == "Harborline Freight | Mar 2019 - Present"


def test_an_ordinary_space_and_a_slightly_stretched_one_stay_a_space():
    words = boxes([(40, "Ran the night shift")])
    stretched = [dict(w, x0=w["x0"] + 12 * i, x1=w["x1"] + 12 * i) for i, w in enumerate(words)]
    assert layout_text(stretched, mark_gaps=True) == "Ran the night shift"


@pytest.mark.parametrize("mark", ["•", "-", "1.", "(a)", "b)", "(cid:127)"])
def test_the_indent_after_a_bullet_or_a_number_is_not_a_gap(mark):
    assert line([(40, mark), (90, "Trained six dispatchers")], mark_gaps=True) == f"{mark} Trained six dispatchers"


def test_a_label_and_the_pages_own_separators_get_no_second_mark():
    assert line([(40, "Systems:"), (160, "SAP, Kronos")], mark_gaps=True) == "Systems: SAP, Kronos"
    assert line([(40, "Dayton, OH"), (160, "|"), (230, "555-0100")], mark_gaps=True) == "Dayton, OH | 555-0100"


def test_a_real_pdf_with_a_grid_under_a_heading(tmp_path):
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    path = tmp_path / "grid.pdf"
    page = canvas.Canvas(str(path), pagesize=letter)
    page.setFont("Helvetica", 10)
    page.drawString(72, 700, "CORE STRENGTHS")
    for row, items in enumerate([("Shift Planning & Rostering", "Dock Scheduling", "Vendor Scorecards"),
                                 ("Cycle Counting", "Carrier Negotiation")]):
        for column, item in enumerate(items):
            page.drawString(72 + 170 * column, 684 - 14 * row, item)
    page.drawString(72, 640, "Harborline Freight")
    page.drawRightString(540, 640, "Mar 2019 - Present")
    page.drawString(72, 626, "Ran the night shift for a cross-dock of forty people and cut mis-sorts by a third.")
    page.save()

    lines = extract_text(str(path)).text.split("\n")
    assert "Shift Planning & Rostering | Dock Scheduling | Vendor Scorecards" in lines
    assert "Cycle Counting | Carrier Negotiation" in lines
    assert "Harborline Freight | Mar 2019 - Present" in lines
    assert "Ran the night shift for a cross-dock of forty people and cut mis-sorts by a third." in lines


def test_a_word_or_text_file_sets_things_apart_with_tabs_or_runs_of_spaces():
    assert normalize_text("Shift Planning & Rostering\tDock Scheduling\t\tVendor Scorecards") == \
        "Shift Planning & Rostering | Dock Scheduling | Vendor Scorecards"
    assert normalize_text("Shift Planning & Rostering    Dock Scheduling     Vendor Scorecards") == \
        "Shift Planning & Rostering | Dock Scheduling | Vendor Scorecards"
    assert normalize_text("Harborline Freight \t Mar 2019 - Present") == "Harborline Freight | Mar 2019 - Present"


def test_two_spaces_after_a_full_stop_and_an_indent_are_not_a_gap():
    assert normalize_text("Ran the night shift.  Trained six dispatchers.") == "Ran the night shift. Trained six dispatchers."
    assert normalize_text("\t\tRan the night shift.   ") == "Ran the night shift."


@pytest.mark.parametrize("line, read", [
    ("•\tTrained six dispatchers", "• Trained six dispatchers"),
    ("-    Trained six dispatchers", "- Trained six dispatchers"),
    ("1.\tTrained six dispatchers", "1. Trained six dispatchers"),
    ("Systems:\tSAP, Kronos", "Systems: SAP, Kronos"),
    ("Dayton, OH   |   555-0100", "Dayton, OH | 555-0100"),
])
def test_in_a_word_or_text_file_the_same_three_are_left_as_a_space(line, read):
    assert normalize_text(line) == read


def test_a_real_word_file_with_items_set_apart_by_tabs(tmp_path):
    import docx

    document = docx.Document()
    document.add_paragraph("CORE STRENGTHS")
    document.add_paragraph("Shift Planning & Rostering\tDock Scheduling\tVendor Scorecards")
    document.add_paragraph("Harborline Freight\tMar 2019 - Present")
    document.add_paragraph("Ran the night shift for a cross-dock of forty people.")
    path = tmp_path / "grid.docx"
    document.save(str(path))
    lines = [line for line in extract_text(str(path)).text.split("\n") if line]
    assert lines == ["CORE STRENGTHS", "Shift Planning & Rostering | Dock Scheduling | Vendor Scorecards",
                     "Harborline Freight | Mar 2019 - Present", "Ran the night shift for a cross-dock of forty people."]


def test_the_model_is_told_what_the_mark_means():
    prompt = create_extraction_prompt("resume text")
    assert GAP_MARK == " | "
    assert 'items set side by side on one line, can be separated by " | ", which is not part of any value' in prompt
    assert 'separated by " | " (for example "Shift Planning | Dock Scheduling | Vendor Scorecards"), each item is its own entry in "lines"' in prompt


# ------------------------------------------------------------ broken words --

TEXT = """Dana Whitfield
EXPERIENCE
Harborline Freight | Mar 2019 - Present
Shift Supervisor
Led a cross-
functional team of dispatchers and planners through a move to a new long-
term scheduling system.
Covered short- and
long-haul routes on the pre-
and post-holiday rota.
Wrote the hand- over notes each morning and filed the hand-
over log each night."""


def answer(*bullets):
    return {"personal_info": {"name": "Dana Whitfield"},
            "experience": [{"title": "Shift Supervisor", "company": "Harborline Freight", "start_date": "Mar 2019",
                            "end_date": "Present", "responsibilities": list(bullets)}]}


def built(*bullets, text=TEXT):
    return resume_from_extraction(ExtractionContract.model_validate(answer(*bullets)).model_dump(), text).to_dict()


def bullets_of(resume):
    job = resume["experience"][0]
    return job.get("highlights") or job.get("responsibilities")


def test_a_word_the_page_broke_at_a_line_end_hyphen_is_one_word_again():
    joined = "Led a cross- functional team of dispatchers and planners through a move to a new long- term scheduling system."
    resume = built(joined)
    assert bullets_of(resume) == [
        "Led a cross-functional team of dispatchers and planners through a move to a new long-term scheduling system."]
    # The check still finds the mended bullet in the original, and counts
    # none of its three lines as left out.
    report = check_fidelity(resume, TEXT)
    assert report["changed"] == [] and report["not_found"] == [], report
    left_out = " ".join(item["text"] for item in report["missing"])
    assert "cross-" not in left_out and "functional" not in left_out and "term scheduling" not in left_out, report


def test_a_hyphen_that_belongs_to_no_next_word_is_left_alone():
    said = "Covered short- and long-haul routes on the pre- and post-holiday rota."
    assert bullets_of(built(said)) == [said]


def test_a_pair_the_resume_also_writes_apart_is_left_alone():
    said = "Wrote the hand- over notes each morning and filed the hand- over log each night."
    assert bullets_of(built(said)) == [said]


def test_nothing_changes_when_the_page_did_not_break_the_word():
    text = TEXT.replace("cross-\nfunctional", "cross- functional")
    said = "Led a cross- functional team of dispatchers and planners through a move to a new long- term scheduling system."
    assert bullets_of(built(said, text=text)) == [
        "Led a cross- functional team of dispatchers and planners through a move to a new long-term scheduling system."]


# ------------------------------------------------- a piece cut from a line --

CUT_TEXT = """Dana Whitfield
EXPERIENCE
Northgate Foods (Chilled Distribution) | Jun 2015 - Feb 2019
Inventory Controller
Ran cycle counts across three cold stores and cut write-offs by a fifth.
Military Leadership: Platoon Sergeant - Army Reserve (2006-2013)"""


def cut_answer(company):
    return {"personal_info": {"name": "Dana Whitfield"},
            "experience": [{"title": "Inventory Controller", "company": company, "start_date": "Jun 2015", "end_date": "Feb 2019",
                            "responsibilities": ["Ran cycle counts across three cold stores and cut write-offs by a fifth."]}],
            "military": [{"branch": "Army Reserve", "title": "Platoon Sergeant", "start_date": "2006", "end_date": "2013"}]}


def cut_report(company, notes=True):
    resume = resume_from_extraction(ExtractionContract.model_validate(cut_answer(company)).model_dump(), CUT_TEXT).to_dict()
    if not notes:
        resume["experience"][0]["notes"] = None
    return check_fidelity(resume, CUT_TEXT)


def test_an_employer_cut_short_is_reported_though_most_of_its_line_is_there():
    # As a reading made before the builder kept such brackets as the job's
    # note: read now, the job has "(Chilled Distribution)" as its note.
    assert cut_report("Northgate Foods")["missing"] == []
    report = cut_report("Northgate Foods", notes=False)
    assert [item["text"] for item in report["missing"]] == ["Northgate Foods (Chilled Distribution) | Jun 2015 - Feb 2019"]
    assert not report["ok"]


def test_the_whole_employer_raises_nothing_and_a_label_that_opens_a_line_is_not_a_cut_piece():
    report = cut_report("Northgate Foods (Chilled Distribution)")
    assert report["missing"] == [] and report["ok"], report


def test_words_kept_in_a_field_the_check_does_not_look_up_are_not_a_cut_piece():
    # A school's city is stored but is not one of the checked values. The
    # first version of this rule flagged the line for it.
    text = "\n".join([CUT_TEXT, "EDUCATION", "Lakeshore Technical College - Dayton, OH (2010 - 2012)",
                      "Associate of Applied Science, Logistics"])
    answer = cut_answer("Northgate Foods (Chilled Distribution)")
    answer["education"] = [{"institution": "Lakeshore Technical College", "degree": "Associate of Applied Science",
                            "field_of_study": "Logistics", "start_date": "2010", "end_date": "2012", "location": "Dayton, OH"}]
    resume = resume_from_extraction(ExtractionContract.model_validate(answer).model_dump(), text).to_dict()
    assert resume["education"][0]["location"] == "Dayton, OH"
    assert check_fidelity(resume, text)["missing"] == []
    # Without the city anywhere in the result, the same line is reported.
    answer["education"][0]["location"] = None
    resume = resume_from_extraction(ExtractionContract.model_validate(answer).model_dump(), text).to_dict()
    assert [item["text"] for item in check_fidelity(resume, text)["missing"]] == ["Lakeshore Technical College - Dayton, OH (2010 - 2012)"]
