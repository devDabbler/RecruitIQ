"""What nine real resumes showed, each mended or said: a bar nobody wrote in
the middle of a bullet, two lines of a PDF read as one, jobs that stand in a
table, a list printed twice, the line under the name dropped, an unfinished
degree that reads as finished, "None" printed as an issuer, and a missing
line shown with nothing to say where it stood.

No AI and no database. Every person, employer and line here is made up, and
none is taken from a real resume.
"""
import pytest

from backend.utils.resume_parsing import text_extraction as te
from backend.utils.resume_parsing.fidelity import check_fidelity, jobs_in_tables
from backend.utils.resume_parsing.result_builder import resume_from_extraction
from backend.utils.resume_parsing.text_extraction import extract_text, layout_text, normalize_text

SIZE = 10


def boxes(row, top=100, size=SIZE):
    """Word boxes for one line: a list of (x, text), each text laid out from
    its x with ordinary spaces between its words."""
    out = []
    for x, text in row:
        for token in text.split():
            width = len(token) * size * 0.5
            out.append({"text": token, "x0": x, "x1": x + width, "top": top, "bottom": top + size})
            x += width + size * 0.3
    return out


# ------------------------------------------------ a wide gap in a sentence --

def test_three_spaces_after_a_full_stop_in_a_bullet_are_a_space():
    line = "Planned the routes for all four depots.    Cut late deliveries by a fifth in one year."
    assert normalize_text(line) == "Planned the routes for all four depots. Cut late deliveries by a fifth in one year."


def test_a_tab_after_a_comma_in_running_text_is_a_space():
    line = "Kept the stock count right for nine stores,\tand trained the two new counters."
    assert normalize_text(line) == "Kept the stock count right for nine stores, and trained the two new counters."


def test_a_short_name_that_ends_in_a_full_stop_is_still_set_apart_from_its_dates():
    assert normalize_text("Pinecrest Supply Inc.\tMar 2019 - Present") == "Pinecrest Supply Inc. | Mar 2019 - Present"
    assert normalize_text("Tools:    Forklift, Pallet jack") == "Tools: Forklift, Pallet jack"


def test_on_a_pdf_line_a_gap_after_the_end_of_a_clause_is_a_space():
    row = [(40, "Planned the routes for all four depots."), (330, "Cut late deliveries by a fifth.")]
    assert layout_text(boxes(row), mark_gaps=True) == "Planned the routes for all four depots. Cut late deliveries by a fifth."


def test_on_a_pdf_line_a_comma_alone_between_two_gaps_gets_no_bar():
    row = [(40, "the depots"), (160, ","), (230, "the yard and the office")]
    assert layout_text(boxes(row), mark_gaps=True) == "the depots , the yard and the office"


def test_columns_are_still_set_apart():
    row = [(40, "Route Planning"), (230, "Stock Counts"), (420, "Yard Safety")]
    assert layout_text(boxes(row), mark_gaps=True) == "Route Planning | Stock Counts | Yard Safety"
    assert layout_text(boxes([(40, "Pinecrest Supply Inc."), (480, "Mar 2019 - Present")]), mark_gaps=True) == \
        "Pinecrest Supply Inc. | Mar 2019 - Present"


# ------------------------------------------------- two lines read as one --

class Page:
    """A page as pdfplumber gives it: its letters and its height."""
    height = 800

    def __init__(self, chars):
        self.chars = chars


def letters(text, x, baseline, size=10, box_top=None, box_bottom=None):
    """The letters of one line. The box is the font's: by default where the
    ink is, or wherever ``box_top`` and ``box_bottom`` put it."""
    out = []
    for char in text:
        width = size * 0.5
        if char != " ":
            top = baseline - 0.8 * size if box_top is None else box_top
            bottom = baseline + 0.2 * size if box_bottom is None else box_bottom
            out.append({"text": char, "x0": x, "x1": x + width, "top": top, "bottom": bottom, "doctop": top,
                        "upright": True, "size": size, "height": bottom - top, "width": width,
                        "fontname": "Made-Up", "matrix": (1, 0, 0, 1, x, Page.height - baseline)})
        x += width
    return out


def run_together():
    """A place on one line and, on the line under it, a name in a bold face
    whose font puts its box a line too high: over the line above, and clear
    of its own baseline."""
    return letters("Harrow Lane depot", 40, 100) + letters("Pinecrest Supply", 40, 113, box_top=93, box_bottom=105)


def test_a_font_whose_box_reaches_into_the_line_above_shuffles_the_two_lines():
    from pdfplumber.utils import extract_words

    read = [word["text"] for word in extract_words(run_together(), x_tolerance=3, y_tolerance=3)]
    assert "Pinecrest" not in read and "Harrow" not in read


def test_read_from_the_baselines_the_two_lines_are_two_lines():
    from pdfplumber.utils import extract_words

    chars = run_together()
    words = extract_words(chars, x_tolerance=3, y_tolerance=3)
    known = {"harrow", "lane", "depot", "pinecrest", "supply"}
    again = te._lines_kept_apart(Page(chars), words, lambda: known)
    assert [word["text"] for word in again] == ["Harrow", "Lane", "depot", "Pinecrest", "Supply"]
    assert layout_text(again).split("\n") == ["Harrow Lane depot", "Pinecrest Supply"]


def test_nothing_changes_unless_the_other_reader_has_the_words():
    from pdfplumber.utils import extract_words

    chars = run_together()
    words = extract_words(chars, x_tolerance=3, y_tolerance=3)
    assert te._lines_kept_apart(Page(chars), words, lambda: set()) is words
    # A page whose boxes are where the ink is is not read a second time.
    plain = letters("Harrow Lane depot", 40, 100) + letters("Pinecrest Supply", 40, 113)
    asked = []
    words = extract_words(plain, x_tolerance=3, y_tolerance=3)
    assert te._lines_kept_apart(Page(plain), words, lambda: asked.append(1) or {"x"}) is words
    assert not asked


# ------------------------------------------------- jobs that stand in a table --

JOBS = [
    {"title": "Yard Supervisor", "company": "Pinecrest Supply", "start_date": "2019", "end_date": "2023"},
    {"title": "Stock Controller", "company": "Dalby & Sons", "start_date": "2015", "end_date": "2019"},
    {"title": "Counter Hand", "company": "Fenwick Hardware", "start_date": "2012", "end_date": "2015"},
]


def test_jobs_that_are_rows_of_a_table_are_named():
    table = ["Employer Position Years", "Pinecrest Supply Yard Supervisor 2019 - 2023",
             "Dalby & Sons Stock Controller 2015 - 2019", "Fenwick Hardware Counter Hand 2012 - 2015"]
    found = jobs_in_tables({"experience": JOBS}, [table])
    assert found == [{"count": 3, "of": 3, "fields": ["experience[0]", "experience[1]", "experience[2]"],
                      "where": ["Yard Supervisor at Pinecrest Supply", "Stock Controller at Dalby & Sons",
                                "Counter Hand at Fenwick Hardware"]}]


def test_a_table_that_only_lays_the_page_out_is_not_a_table_of_jobs():
    # A sidebar beside the main text: every job stands in the one row.
    one_row = ["Skills Forklift Stock counts " + " ".join(f"{job['company']} {job['title']}" for job in JOBS)]
    assert jobs_in_tables({"experience": JOBS}, [one_row]) == []
    assert jobs_in_tables({"experience": JOBS}, []) == []
    # One job in a table and the rest in running text is not the shape either.
    assert jobs_in_tables({"experience": JOBS}, [["Pinecrest Supply", "Yard Supervisor"]]) == []


def test_a_word_files_tables_are_kept_row_by_row(tmp_path):
    import docx

    document = docx.Document()
    document.add_paragraph("Avery Lindqvist")
    table = document.add_table(rows=3, cols=3)
    for row, job in zip(table.rows, JOBS):
        for cell, value in zip(row.cells, (job["company"], job["title"], f"{job['start_date']} - {job['end_date']}")):
            cell.text = value
    path = tmp_path / "jobs.docx"
    document.save(str(path))
    read = extract_text(str(path))
    assert read.tables == [["Pinecrest Supply Yard Supervisor 2019 - 2023", "Dalby & Sons Stock Controller 2015 - 2019",
                            "Fenwick Hardware Counter Hand 2012 - 2015"]]
    assert jobs_in_tables({"experience": JOBS}, read.tables)[0]["count"] == 3


def test_a_pdfs_ruled_table_is_kept_row_by_row(tmp_path):
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    path = tmp_path / "jobs.pdf"
    page = canvas.Canvas(str(path), pagesize=letter)
    page.setFont("Helvetica", 10)
    page.drawString(72, 740, "Avery Lindqvist")
    tops = [700, 676, 652, 628]
    for y in tops:
        page.line(72, y, 540, y)
    for x in (72, 250, 420, 540):
        page.line(x, tops[0], x, tops[-1])
    for y, job in zip(tops, JOBS):
        page.drawString(78, y - 16, job["company"])
        page.drawString(256, y - 16, job["title"])
        page.drawString(426, y - 16, f"{job['start_date']} - {job['end_date']}")
    page.save()
    read = extract_text(str(path))
    assert read.tables == [["Pinecrest Supply Yard Supervisor 2019 - 2023", "Dalby & Sons Stock Controller 2015 - 2019",
                            "Fenwick Hardware Counter Hand 2012 - 2015"]]
    assert jobs_in_tables({"experience": JOBS}, read.tables)[0]["of"] == 3


# ------------------------------------------------- where a missing line stood --

PAGE = """Avery Lindqvist
Depot and Yard Lead
avery.lindqvist@example.com | 555-0142

EXPERIENCE
Yard Supervisor | Pinecrest Supply | 2019 - 2023
- Ran the yard for a builders' merchant with fourteen staff
- Rebuilt the racking plan so that timber and sheet goods no longer shared a bay
- Wrote the winter gritting rota and kept it for four seasons

EDUCATION
Certificate in Warehousing | Harrowgate College | 2012
Still studying for the transport manager licence in the evenings
"""


def resume(**changes):
    base = {
        "personal_info": {"name": "Avery Lindqvist", "email": "avery.lindqvist@example.com", "phone": "555-0142"},
        "experience": [{"title": "Yard Supervisor", "company": "Pinecrest Supply", "start_date": "2019", "end_date": "2023",
                        "highlights": ["Ran the yard for a builders' merchant with fourteen staff",
                                       "Wrote the winter gritting rota and kept it for four seasons"]}],
        "education": [{"degree": "Certificate in Warehousing", "institution": "Harrowgate College", "end_date": "2012"}],
    }
    base.update(changes)
    return base


def test_a_missing_line_says_which_line_it_is_and_what_it_stands_under():
    report = check_fidelity(resume(), PAGE)
    by_text = {entry["text"]: entry for entry in report["missing"]}
    bullet = by_text["Rebuilt the racking plan so that timber and sheet goods no longer shared a bay"]
    assert (bullet["at"], bullet["last"]) == (7, 7)
    # Counting only the lines that hold words: the two blank lines above it
    # are not rows.
    assert (bullet["row"], bullet["last_row"]) == (6, 6)
    assert bullet["under"] == "Yard Supervisor at Pinecrest Supply"
    study = by_text["Still studying for the transport manager licence in the evenings"]
    assert (study["at"], study["row"]) == (12, 10)
    assert study["under"] == "EDUCATION"


# ------------------------------------------------------------- said twice --

HIGHLIGHTS = ["Cut stock losses by a third in the first year", "Opened the second yard on time and under budget",
              "Trained nine drivers for their forklift tickets", "Kept every audit since 2019 free of findings"]
TWICE_PAGE = "Avery Lindqvist\n\nCAREER HIGHLIGHTS\n" + "\n".join(f"- {line}" for line in HIGHLIGHTS) + \
    "\n\nEXPERIENCE\nYard Supervisor | Pinecrest Supply | 2019 - 2023\n- Ran the yard for a builders' merchant\n"


def twice(**changes):
    base = {
        "personal_info": {"name": "Avery Lindqvist", "summary": "\n".join(HIGHLIGHTS)},
        "experience": [{"title": "Yard Supervisor", "company": "Pinecrest Supply", "start_date": "2019", "end_date": "2023",
                        "highlights": ["Ran the yard for a builders' merchant"]}],
        "other_sections": [{"heading": "Career Highlights", "entries": [{"lines": list(HIGHLIGHTS)}]}],
    }
    base.update(changes)
    return base


def test_a_list_filed_under_two_headings_is_reported_once():
    found = check_fidelity(twice(), TWICE_PAGE)["said_twice"]
    assert len(found) == 1
    assert found[0]["label"] == "the summary" and found[0]["also"] == '"Career Highlights"'
    assert found[0]["count"] == 4 and found[0]["values"] == HIGHLIGHTS
    assert check_fidelity(twice(), TWICE_PAGE)["ok"] is False


def test_lines_the_resume_itself_writes_twice_are_left_alone():
    page = TWICE_PAGE + "\nSUMMARY\n" + "\n".join(HIGHLIGHTS) + "\n"
    assert check_fidelity(twice(), page)["said_twice"] == []


def test_a_skill_that_is_also_a_phrase_of_a_bullet_is_not_printed_twice():
    skills = [{"name": name} for name in ("Stock control", "Forklift training", "Yard safety", "Route planning")]
    bullets = ["Led stock control and forklift training across two yards", "Owned yard safety and route planning for the fleet"]
    page = "Avery Lindqvist\nSKILLS\nStock control, Forklift training, Yard safety, Route planning\nEXPERIENCE\n" \
           "Yard Supervisor | Pinecrest Supply | 2019 - 2023\n- " + "\n- ".join(bullets) + "\n"
    made = twice(skills=skills, other_sections=[], personal_info={"name": "Avery Lindqvist"})
    made["experience"][0]["highlights"] = bullets
    assert check_fidelity(made, page)["said_twice"] == []


def test_jobs_listed_again_as_lines_of_another_section():
    page = "Avery Lindqvist\nEXPERIENCE\nYard Supervisor, Pinecrest Supply, 2019 - 2023\nStock Controller, Dalby & Sons, 2015 - 2019\n"
    made = {"personal_info": {"name": "Avery Lindqvist"}, "experience": JOBS[:2],
            "other_sections": [{"heading": "Earlier Roles", "entries": [
                {"lines": ["Yard Supervisor, Pinecrest Supply, 2019 - 2023", "Stock Controller, Dalby & Sons, 2015 - 2019"]}]}]}
    found = check_fidelity(made, page)["said_twice"]
    assert [(entry["label"], entry["also"], entry["count"]) for entry in found] == [("the jobs", '"Earlier Roles"', 2)]


# ------------------------------------------------- the line under the name --

def test_the_line_under_the_name_in_no_part_of_the_result_is_reported():
    # Every word of it is a word of the job's title or employer, so the
    # check of lines passes it. It is still printed nowhere as a line.
    page = PAGE.replace("Depot and Yard Lead", "Supervisor, Pinecrest Yard")
    report = check_fidelity(resume(), page)
    assert "Supervisor, Pinecrest Yard" not in [entry["text"] for entry in report["missing"]]
    assert report["headline_dropped"] == [{"text": "Supervisor, Pinecrest Yard"}]
    assert report["ok"] is False


def test_a_headline_the_check_of_lines_already_shows_is_not_shown_twice():
    report = check_fidelity(resume(), PAGE)
    assert "Depot and Yard Lead" in [entry["text"] for entry in report["missing"]]
    assert report["headline_dropped"] == []


def test_a_headline_the_result_holds_is_not_reported():
    held = resume(personal_info={"name": "Avery Lindqvist", "summary": "Depot and Yard Lead"})
    assert check_fidelity(held, PAGE)["headline_dropped"] == []
    # Nor one that is only a job's title again.
    page = PAGE.replace("Depot and Yard Lead", "Yard Supervisor")
    assert check_fidelity(resume(), page)["headline_dropped"] == []


def test_a_contact_line_or_a_heading_under_the_name_is_not_a_headline():
    page = PAGE.replace("Depot and Yard Lead\n", "")
    assert check_fidelity(resume(), page)["headline_dropped"] == []


# ------------------------------------------------- a degree not yet finished --

def studying(marker):
    return f"Avery Lindqvist\n\nEDUCATION\nDiploma in Transport Management\n({marker})\nHarrowgate College\nCertificate in Warehousing, 2012\n"


def study(**first):
    return {"personal_info": {"name": "Avery Lindqvist"},
            "education": [{"degree": "Diploma in Transport Management", "institution": "Harrowgate College", **first},
                          {"degree": "Certificate in Warehousing", "end_date": "2012"}]}


@pytest.mark.parametrize("marker", ["Ongoing", "In progress", "Current", "Continuing"])
def test_the_word_that_says_a_degree_is_not_finished_is_reported_when_dropped(marker):
    found = check_fidelity(study(), studying(marker))["limits_dropped"]
    assert [(entry["word"], entry["lines"]) for entry in found] == [(marker.lower(), [f"({marker})"])]


def test_one_the_check_of_lines_already_shows_is_not_shown_twice():
    report = check_fidelity(study(), studying("Till date"))
    assert "(Till date)" in [entry["text"] for entry in report["missing"]]
    assert report["limits_dropped"] == []


def test_a_word_every_resume_says_of_a_job_is_looked_for_beside_a_degree_only():
    # "Current" beside a job is its end date, and is no word left out.
    page = studying("Current") + "\nEXPERIENCE\nYard Supervisor | Pinecrest Supply | 2019 - Current\n"
    made = study(end_date="Current")
    made["experience"] = [{"title": "Yard Supervisor", "company": "Pinecrest Supply", "start_date": "2019", "end_date": "Present"}]
    assert check_fidelity(made, page)["limits_dropped"] == []
    [found] = check_fidelity(study(), studying("Current"))["limits_dropped"]
    assert found["field"] == "education[0]"


def test_it_is_kept_when_the_result_says_so_in_any_way():
    page = studying("Current")
    assert check_fidelity(study(end_date="Current"), page)["limits_dropped"] == []
    assert check_fidelity(study(end_date="Present"), page)["limits_dropped"] == []
    assert check_fidelity(study(description="(Current)"), page)["limits_dropped"] == []


# ------------------------------------------------- a word for nothing --

def test_none_given_as_an_issuer_is_nobodys_issuer():
    answer = {"personal_info": {"name": "Avery Lindqvist"},
              "certifications": [{"name": "Forklift Licence", "issuer": "None", "date": "N/A"},
                                 {"name": "First Aid at Work", "issuer": "St Brannoc Training", "date": "2021"}],
              "experience": [{"title": "Yard Supervisor", "company": "Pinecrest Supply", "location": "Unknown"}]}
    built = resume_from_extraction(answer, "Avery Lindqvist\nForklift Licence\nFirst Aid at Work, St Brannoc Training, 2021\n")
    assert [(cert.name, cert.issuer, cert.date) for cert in built.certifications] == [
        ("Forklift Licence", None, None), ("First Aid at Work", "St Brannoc Training", "2021")]
    assert built.experience[0].location is None


def test_the_word_is_kept_when_the_resume_writes_it():
    answer = {"personal_info": {"name": "Avery Lindqvist"}, "certifications": [{"name": "Forklift Licence", "issuer": "None"}]}
    built = resume_from_extraction(answer, "Avery Lindqvist\nForklift Licence. Issuer: None\n")
    assert built.certifications[0].issuer == "None"
