"""The text handed to the reader is what the file says, and a line that is
not content is not called a loss.

Three things seen on real resumes. A table's cells were read as scrambled
letters where the page's own words had already been put right; a table
found inside another was written out twice; and a table's last row was lost
between two ways of reading the same page. And the check called headings,
page numbers and lengths of time worked out from dates "missing lines".

No AI and no database. Every person, employer and line here is made up.
"""
import pytest

from backend.utils.resume_parsing import text_extraction as te
from backend.utils.resume_parsing.fidelity import (
    apply_file_facts, check_fidelity, kinds_from_the_file, reads_as_heading,
)
from backend.utils.resume_parsing.text_extraction import extract_text


def word(text, x, top, size=10):
    return {"text": text, "x0": x, "x1": x + len(text) * size * 0.5, "top": top, "bottom": top + size}


class Row:
    def __init__(self, cells):
        self.cells = cells
        boxes = [cell for cell in cells if cell]
        self.bbox = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


class Table:
    """A ruled table as pdfplumber describes one: rows of cells' boxes."""

    def __init__(self, rows, scrambled=None):
        self.rows = [Row(cells) for cells in rows]
        self.bbox = (min(r.bbox[0] for r in self.rows), min(r.bbox[1] for r in self.rows),
                     max(r.bbox[2] for r in self.rows), max(r.bbox[3] for r in self.rows))
        self.scrambled = scrambled

    def extract(self):
        return self.scrambled


# ------------------------------------------------- a table's cells, from the page's words --

CELLS = [[(40, 100, 240, 140), (240, 100, 440, 140)], [(40, 140, 240, 180), (240, 140, 440, 180)]]
WORDS = [word("Pinecrest", 46, 104), word("Supply", 100, 104), word("Harrow", 46, 118), word("Lane", 84, 118),
         word("Yard", 246, 104), word("Supervisor", 274, 104),
         word("Dalby", 46, 146), word("Sons", 80, 146), word("Stock", 246, 146), word("Controller", 280, 146)]


def test_a_tables_cells_are_read_from_the_words_given():
    table = Table(CELLS, scrambled=[["PHianercrreoswt Lane", "Yard Supervisor"], ["Dalby Sons", "Stock Controller"]])
    assert te._cells_from_words(table, WORDS) == [["Pinecrest Supply\nHarrow Lane", "Yard Supervisor"],
                                                 ["Dalby Sons", "Stock Controller"]]
    # Left to itself the block is whatever pdfplumber read from the letters.
    assert "PHianercrreoswt Lane | Yard Supervisor" in te._table_block(table)["block"]
    assert te._table_block(table, WORDS)["block"] == ["Pinecrest Supply Harrow Lane | Yard Supervisor", "Dalby Sons | Stock Controller"]


def test_a_table_inside_another_is_written_out_once():
    outer = Table([[(40, 100, 440, 300)]])
    inner = Table([[(60, 140, 240, 180), (240, 140, 420, 180)]])
    beside = Table([[(40, 320, 440, 360)]])
    again = Table([[(40, 320, 440, 360)]])
    assert te._outermost([outer, inner, beside, again]) == [outer, beside]


# ------------------------------------------------- a line the second reader does not bear out --

def test_a_line_of_words_the_second_reader_lacks_is_held_back():
    known = {"pinecrest", "supply", "harrow", "lane", "yard", "supervisor", "stock", "controller"}
    text = "Pinecrest Supply\nPHianercrreoswt Lhaanree\nYard Supervisor\nXylophonic"
    assert te._unsure_lines(text, known) == ["PHianercrreoswt Lhaanree", "Xylophonic"]


def test_one_odd_word_in_a_full_line_is_let_through_and_nothing_is_said_without_a_second_reader():
    known = {"pinecrest", "supply", "harrow", "lane", "yard", "supervisor"}
    assert te._unsure_lines("Yard Supervisor at Pinecrest Supplies, Harrow Lane", known) == []
    assert te._unsure_lines("PHianercrreoswt Lhaanree", set()) == []


def a_page(tmp_path, name="page.pdf"):
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    path = tmp_path / name
    page = canvas.Canvas(str(path), pagesize=letter)
    page.setFont("Helvetica-Bold", 16)
    page.drawString(72, 740, "Avery Lindqvist")
    page.setFont("Helvetica-Bold", 13)
    page.drawString(72, 700, "Where I have worked")
    page.setFont("Helvetica", 10)
    page.drawString(72, 680, "Ran the yard for a builders' merchant with fourteen staff and two depots.")
    page.drawString(72, 666, "Rebuilt the racking plan so that timber and sheet goods no longer shared a bay.")
    page.setFont("Helvetica-Bold", 13)
    page.drawString(72, 630, "Education")
    page.setFont("Helvetica", 10)
    page.drawString(72, 612, "Certificate in Warehousing, Harrowgate College, 2012")
    page.drawString(280, 30, "Page 1 of 1")
    page.save()
    return path


def test_a_sound_page_raises_nothing(tmp_path):
    read = extract_text(str(a_page(tmp_path)))
    assert read.unsure_lines == [] and read.pages_differ == []


def test_a_page_that_holds_fewer_or_more_letters_than_the_file_is_named(tmp_path, monkeypatch):
    path = a_page(tmp_path)
    whole = te._other_readers_letters(path)[0]
    monkeypatch.setattr(te, "_other_readers_letters", lambda _path: [whole + 200])
    [lost] = extract_text(str(path)).pages_differ
    assert lost["page"] == 1 and lost["read"] == whole and lost["in_the_file"] == whole + 200
    monkeypatch.setattr(te, "_other_readers_letters", lambda _path: [whole - 200])
    assert extract_text(str(path)).pages_differ[0]["read"] > extract_text(str(path)).pages_differ[0]["in_the_file"]
    # A few letters either way is no finding.
    monkeypatch.setattr(te, "_other_readers_letters", lambda _path: [whole + 12])
    assert extract_text(str(path)).pages_differ == []


def test_two_reads_of_a_file_at_once_leave_the_second_reader_working(tmp_path):
    """pdfium is asked about every page of every PDF now, and a file may be
    read twice at the same moment. Used from two threads with pages left
    open, it brought the program down or could open nothing afterwards."""
    import threading

    import pypdfium2

    path = a_page(tmp_path)
    for _ in range(12):
        workers = [threading.Thread(target=extract_text, args=(str(path),)) for _ in range(2)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        with te.PDFIUM_LOCK:
            pdf = pypdfium2.PdfDocument(str(path))
            try:
                assert len(pdf) == 1
            finally:
                pdf.close()
    assert te._other_readers_letters(path)[0] > 100


# ------------------------------------------------- what the file says about a line --

def test_a_pdfs_lines_carry_their_size_weight_and_place(tmp_path):
    facts = {fact["text"]: fact for fact in extract_text(str(a_page(tmp_path))).line_facts}
    assert facts["Education"]["size"] == 13 and facts["Education"]["bold"] is True
    assert facts["Where I have worked"]["size"] == 13
    assert facts["Certificate in Warehousing, Harrowgate College, 2012"]["size"] == 10
    assert facts["Page 1 of 1"]["band"] == "bottom" and "band" not in facts["Education"]


def test_a_heading_by_its_look_is_a_line_set_like_a_heading_we_know(tmp_path):
    kinds = kinds_from_the_file(extract_text(str(a_page(tmp_path))).line_facts)
    # "Education" is known by its words; "Where I have worked" is set the same way.
    assert kinds["where i have worked"] == "heading"
    assert kinds["page 1 of 1"] == "page"
    assert "certificate in warehousing harrowgate college 2012" not in kinds


def test_bold_at_the_size_of_the_text_tells_nothing():
    facts = [{"text": "Education", "size": 10, "bold": True, "upper": False, "page": 1},
             {"text": "Yard Supervisor", "size": 10, "bold": True, "upper": False, "page": 1}] + \
            [{"text": f"Ran the yard for a builders' merchant, line {n}", "size": 10, "bold": False, "upper": False, "page": 1}
             for n in range(8)]
    assert "yard supervisor" not in kinds_from_the_file(facts)


def test_a_word_files_own_styles_and_page_header_are_taken_as_they_are(tmp_path):
    import docx

    document = docx.Document()
    document.sections[0].header.paragraphs[0].text = "Avery Lindqvist, curriculum vitae"
    document.sections[0].footer.paragraphs[0].text = "avery.lindqvist@example.com"
    document.add_paragraph("Avery Lindqvist")
    document.add_heading("What I bring", level=1)
    document.add_paragraph("Ran the yard for a builders' merchant with fourteen staff.")
    path = tmp_path / "styled.docx"
    document.save(str(path))
    read = extract_text(str(path))
    kinds = kinds_from_the_file(read.line_facts)
    assert kinds["what i bring"] == "heading"
    assert kinds["avery lindqvist curriculum vitae"] == "page"
    # An address in a page footer is a contact detail, never page furniture.
    assert "avery lindqvist example com" not in kinds


# ------------------------------------------------- not content, by its words --

@pytest.mark.parametrize("line", ["Selected Highlights", "Summary of Qualifications", "Key Responsibilities:", "Areas of Expertise",
                                  "Technical Skills and Tools", "Additional Information"])
def test_a_heading_is_told_by_its_words(line):
    assert reads_as_heading(line)


@pytest.mark.parametrize("line", ["Yard Supervisor", "Selected for the highlights reel.", "Skills: forklift, pallet jack",
                                  "Research Analyst", "Highlights of 2019", "What I bring", ""])
def test_a_line_with_any_other_word_in_it_is_not(line):
    assert not reads_as_heading(line)


@pytest.mark.parametrize("line", ["Client engagements:", "Depots run:", "Depots: Harrow Lane and Quarry Road", "Since 2019:"])
def test_a_colon_alone_does_not_make_a_line_a_label(line):
    # Two of four such lines on real resumes were real losses.
    assert not reads_as_heading(line)


def test_study_begun_and_not_finished_is_a_limit_on_the_claim():
    page = "Avery Lindqvist\n\nEDUCATION\nDiploma in Transport Management, Harrowgate College, 2010 - 2012 (transferred)\n"
    made = {"personal_info": {"name": "Avery Lindqvist"},
            "education": [{"degree": "Diploma in Transport Management", "institution": "Harrowgate College",
                           "start_date": "2010", "end_date": "2012"}]}
    assert [entry["word"] for entry in check_fidelity(made, page)["limits_dropped"]] == ["transferred"]


PAGE = """Avery Lindqvist
avery.lindqvist@example.com | 555-0142

EXPERIENCE
Yard Supervisor | Pinecrest Supply | Mar 2019 - Jun 2023 (4 yrs 4 mos)
Key Responsibilities:
- Ran the yard for a builders' merchant with fourteen staff
- Wrote the winter gritting rota and kept it for four seasons
Stock Controller | Dalby & Sons | 2015 - 2019
4 yrs 1 mo
- Kept the stock count right for nine stores
Page 1 of 2
Selected Highlights
- Opened the second yard on time
"""


def resume():
    return {
        "personal_info": {"name": "Avery Lindqvist", "email": "avery.lindqvist@example.com", "phone": "555-0142"},
        "experience": [
            {"title": "Yard Supervisor", "company": "Pinecrest Supply", "start_date": "Mar 2019", "end_date": "Jun 2023",
             "highlights": ["Ran the yard for a builders' merchant with fourteen staff",
                            "Wrote the winter gritting rota and kept it for four seasons"]},
            {"title": "Stock Controller", "company": "Dalby & Sons", "start_date": "2015", "end_date": "2019",
             "highlights": ["Kept the stock count right for nine stores", "Opened the second yard on time"]}],
    }


def test_headings_page_numbers_and_lengths_of_time_are_reported_apart_and_are_nothing_to_look_at():
    report = check_fidelity(resume(), PAGE)
    kinds = {entry["text"]: entry.get("kind") for entry in report["missing"]}
    assert kinds == {"Key Responsibilities:": "heading", "4 yrs 1 mo": "computed", "Page 1 of 2": "page",
                     "Selected Highlights": "heading"}
    # The length of time beside the first job's dates is not reported at all:
    # the line is whole without it.
    assert not any("4 yrs 4 mos" in entry["text"] for entry in report["missing"])
    assert report["ok"] is True


def test_a_real_loss_among_them_is_still_something_to_look_at():
    lost = resume()
    lost["experience"][0]["highlights"].pop()
    report = check_fidelity(lost, PAGE)
    seen = [entry["text"] for entry in report["missing"] if not entry.get("kind")]
    assert seen == ["Wrote the winter gritting rota and kept it for four seasons"]
    assert report["ok"] is False


def test_a_line_straight_under_the_name_that_reads_like_a_heading_stays_something_to_look_at():
    # What a person calls themselves can be made of the words headings are.
    page = PAGE.replace("Avery Lindqvist\n", "Avery Lindqvist\nTraining and Education Leadership\n", 1)
    report = check_fidelity(resume(), page)
    [top] = [entry for entry in report["missing"] if entry["text"] == "Training and Education Leadership"]
    assert "kind" not in top and top["under"] == "the name, at the top"
    assert report["ok"] is False


def test_further_down_the_top_of_the_page_a_line_of_heading_words_is_a_heading():
    page = PAGE.replace("\nEXPERIENCE\n", "\nBorn and raised in Harrow, and settled there.\nHappy to travel for the right depot.\n"
                        "Summary of Qualifications\n\nEXPERIENCE\n", 1)
    made = resume()
    made["personal_info"]["summary"] = "Born and raised in Harrow, and settled there.\nHappy to travel for the right depot."
    report = check_fidelity(made, page)
    [line] = [entry for entry in report["missing"] if entry["text"] == "Summary of Qualifications"]
    assert line["kind"] == "heading" and line["under"] == "before the first job"


# ------------------------------------------------- marked from what the file says --

def test_a_missing_line_the_second_reader_does_not_bear_out_is_marked_and_listed():
    lost = resume()
    lost["experience"][0]["highlights"].pop()
    report = check_fidelity(lost, PAGE)
    apply_file_facts(report, unsure_lines=["Wrote the winter gritting rota and kept it for four seasons"])
    [entry] = [entry for entry in report["missing"] if not entry.get("kind")]
    assert entry["unsure"] is True
    assert report["unsure_lines"] == ["Wrote the winter gritting rota and kept it for four seasons"]


def test_a_heading_by_the_files_look_is_marked_but_not_at_the_top_of_the_page():
    page = PAGE.replace("Selected Highlights", "What I am proud of") + "\n"
    report = check_fidelity(resume(), page.replace("Avery Lindqvist\n", "Avery Lindqvist\nDepot and Yard Lead\n", 1))
    facts = [{"text": "EXPERIENCE", "size": 13, "bold": True, "upper": True, "page": 1},
             {"text": "What I am proud of", "size": 13, "bold": True, "upper": False, "page": 1},
             {"text": "Depot and Yard Lead", "size": 13, "bold": True, "upper": False, "page": 1}] + \
            [{"text": f"A line of the body text, number {n}", "size": 10, "bold": False, "upper": False, "page": 1} for n in range(12)]
    apply_file_facts(report, line_facts=facts)
    kinds = {entry["text"]: entry.get("kind") for entry in report["missing"]}
    assert kinds["What I am proud of"] == "heading"
    assert kinds["Depot and Yard Lead"] is None      # under the name: it may be the headline


def test_a_page_that_was_not_read_whole_is_something_to_look_at():
    report = check_fidelity(resume(), PAGE)
    assert report["ok"] is True
    apply_file_facts(report, pages_differ=[{"page": 2, "read": 900, "in_the_file": 1400}])
    assert report["pages_differ"] == [{"page": 2, "read": 900, "in_the_file": 1400}] and report["ok"] is False


# ------------------------------------------------- fewer languages than the resume lists --

def spoken(languages, skills=()):
    made = resume()
    made["languages"] = [{"name": name} for name in languages]
    made["skills"] = [{"name": name} for name in skills]
    return made


TONGUES = PAGE + "\nLANGUAGES\nGerman (native) | Spanish (fluent)\nPolish (basic) | English (fluent)\n"


def test_languages_the_resume_lists_and_the_result_does_not_hold_are_named():
    [found] = check_fidelity(spoken(["German", "Spanish"]), TONGUES)["fewer_than_listed"]
    assert (found["label"], found["listed"], found["held"], found["missing"]) == ("LANGUAGES", 4, 2, ["polish", "english"])
    assert check_fidelity(spoken(["German", "Spanish", "Polish", "English"]), TONGUES)["fewer_than_listed"] == []


def test_only_what_is_a_language_is_counted():
    page = PAGE + "\nLANGUAGES\nPython, Go, T-SQL (communicative), Windows Installer\n"
    assert check_fidelity(spoken([], ["Python", "Go"]), page)["fewer_than_listed"] == []
    # And a language named in a bullet, with no heading for languages, is not a list of them.
    assert check_fidelity(spoken([]), PAGE + "\n- Opened the German market\n")["fewer_than_listed"] == []
