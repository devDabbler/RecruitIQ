"""Labels in a table are not what the table holds.

The check of tables counts each cell of a table of the original and says
which of them the result left out. Seen on a real resume whose schools
stand in a table: three of ten cells counted as left out, and nothing was.

* The heading of the section was written into the table's first column,
  broken over two lines: its first line shared a cell with the first
  school, and its second line was a cell of the second row. Neither is
  anything the result should hold.
* A school's grade stood in a cell with its label, "GPA: 3.4", after the
  degree. The check has never looked at a school's grade, so the cell
  counted as left out with the grade printed.

No AI and no database. Everyone here is made up.
"""
import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.result_builder import resume_from_extraction

HEAD = ["Halvard Brenner", "Duluth, MN | halvard.brenner@mailbox.test", ""]
JOB = ["EXPERIENCE", "Field Technician | Lake Superior Survey | Jun 2019 - Present",
       "- Samples twelve harbour stations a month and keeps the instrument log", ""]
SCHOOLS = ["Education & University of Tarnwick | Aug 2023 - Present | Certificate in Applied Data Analytics",
           "ACCOMPLISHMENTS | Pellham College | 2015-2019 | BSC, Marine Biology & Ecology, GPA: 3.4",
           "Harbor Technical Institute | 2013-2015 | Diploma in Laboratory Methods"]


def page(table=SCHOOLS, before=()):
    return "\n".join(HEAD + JOB + list(before) + list(table)) + "\n"


def answer(**more):
    said = {
        "personal_info": {"name": "Halvard Brenner", "email": "halvard.brenner@mailbox.test", "location": "Duluth, MN"},
        "experience": [{"title": "Field Technician", "company": "Lake Superior Survey", "start_date": "Jun 2019", "end_date": "Present",
                        "responsibilities": ["Samples twelve harbour stations a month and keeps the instrument log"]}],
        "education": [
            {"institution": "University of Tarnwick", "degree": "Certificate in Applied Data Analytics", "start_date": "Aug 2023", "end_date": "Present"},
            {"institution": "Pellham College", "degree": "BSC, Marine Biology & Ecology", "start_date": "2015", "end_date": "2019", "gpa": "3.4"},
            {"institution": "Harbor Technical Institute", "degree": "Diploma in Laboratory Methods", "start_date": "2013", "end_date": "2015"},
        ],
    }
    said.update(more)
    return said


def report_of(said, text):
    resume = resume_from_extraction(ExtractionContract.model_validate(said).model_dump(), text).to_dict()
    return check_fidelity(resume, text)


def left_out(said, text):
    return [(row["line"], row["lost"]) for entry in report_of(said, text)["lost_from_tables"] for row in entry["rows"]]


def schools(change):
    """The made-up answer with one school changed."""
    said = answer()
    said["education"] = [dict(school) for school in said["education"]]
    change(said["education"])
    return said


# ---------------------------------------------------------------------------
# What was seen
# ---------------------------------------------------------------------------
def test_a_heading_in_the_tables_first_column_and_a_grade_behind_its_label_are_not_left_out():
    report = report_of(answer(), page())
    assert report["lost_from_tables"] == [], report["lost_from_tables"]
    assert report["ok"] is True, {key: value for key, value in report.items() if isinstance(value, list) and value}


# ---------------------------------------------------------------------------
# A grade with its label
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("written, held", [
    ("GPA: 3.4", "3.4"), ("GPA 3.4", "3.4"), ("CGPA: 3.4/4.0", "3.4"), ("3.4 GPA", "3.4"), ("GPA: 3.40", "3.4"),
    ("CGPA: 85%", "85"), ("GPA - 3.4 / 4", "3.4"), ("Grade Point Average: 3.4", "3.4"), ("2019 GPA: 3.4", "3.4"),   # the year before the label is not the grade
])
def test_a_grade_the_result_gives_the_school_is_not_left_out_however_it_is_written(written, held):
    table = [SCHOOLS[0], SCHOOLS[1].replace("GPA: 3.4", written), SCHOOLS[2]]
    said = schools(lambda education: education[1].update(gpa=held))
    assert left_out(said, page(table)) == []


def test_a_cell_that_is_only_the_grade_is_not_left_out():
    table = [SCHOOLS[0], "ACCOMPLISHMENTS | Pellham College | 2015-2019 | BSC, Marine Biology & Ecology | GPA: 3.4", SCHOOLS[2]]
    assert left_out(answer(), page(table)) == []


def test_a_grade_the_result_does_not_give_is_still_left_out():
    said = schools(lambda education: education[1].pop("gpa"))
    assert left_out(said, page()) == [(SCHOOLS[1], ["BSC, Marine Biology & Ecology, GPA: 3.4"])]


def test_another_grade_than_the_one_written_is_still_left_out():
    said = schools(lambda education: education[1].update(gpa="3.9"))
    assert left_out(said, page()) == [(SCHOOLS[1], ["BSC, Marine Biology & Ecology, GPA: 3.4"])]


def test_the_degree_beside_the_grade_is_still_looked_for():
    """Taking the grade out of the cell does not let the rest of it pass."""
    said = schools(lambda education: education[1].update(degree="BSC"))
    assert left_out(said, page()) == [(SCHOOLS[1], ["BSC, Marine Biology & Ecology, GPA: 3.4"])]


def test_a_figure_with_no_grade_label_is_not_taken_for_a_grade():
    """3.4 years of Python, in a resume whose school has a grade of 3.4."""
    table = ["Skill | Years", "Python | 3.4", "Tableau | 2", "Excel | 8"]
    said = answer(skills=[{"name": "Python"}, {"name": "Tableau (2)"}, {"name": "Excel (8)"}])
    text = page(SCHOOLS + ["", "TECHNICAL SKILLS"] + table)
    # Built without the page: with it, the builder puts the figure back.
    resume = resume_from_extraction(ExtractionContract.model_validate(said).model_dump(), "").to_dict()
    assert [(row["line"], row["lost"]) for entry in check_fidelity(resume, text)["lost_from_tables"] for row in entry["rows"]] == [
        ("Python | 3.4", ["3.4"])]


# ---------------------------------------------------------------------------
# The heading of the section, written into the table
# ---------------------------------------------------------------------------
def test_a_heading_in_one_line_beside_the_first_row_is_not_left_out():
    table = [SCHOOLS[0].replace("Education & ", "EDUCATION "), SCHOOLS[1].replace("ACCOMPLISHMENTS | ", ""), SCHOOLS[2]]
    assert left_out(answer(), page(table)) == []


def test_the_school_beside_the_heading_is_still_looked_for():
    said = schools(lambda education: education.pop(0))
    assert left_out(said, page())[0] == (SCHOOLS[0], ["Education & University of Tarnwick", "Aug 2023 - Present",
                                                      "Certificate in Applied Data Analytics"])


def test_a_row_whose_label_was_read_past_is_not_a_missing_line_either():
    """A table is reported once, cell by cell. A row with a heading's word
    and a grade's label in it is two thirds "covered" by the count of its
    words, and was hidden from that count only while the table check
    reported it."""
    report = report_of(answer(), page())
    assert report["missing"] == [], report["missing"]
    # A row that did lose something is still the table's to report, once.
    said = schools(lambda education: education[1].update(degree="BSC"))
    report = report_of(said, page())
    assert [row["line"] for entry in report["lost_from_tables"] for row in entry["rows"]] == [SCHOOLS[1]]
    assert not any(SCHOOLS[1] in (entry.get("lines") or [entry.get("text")]) for entry in report["missing"])


def test_a_word_that_reads_as_a_heading_is_a_cell_like_any_other_when_no_heading_is_unfinished_above_it():
    """Only the line after a heading that ends in "and" is the rest of that
    heading. "Leadership" in a grid of skills is a skill."""
    table = [SCHOOLS[0].replace("Education & ", "EDUCATION "), SCHOOLS[1], SCHOOLS[2]]
    assert left_out(answer(), page(table)) == [(SCHOOLS[1], ["ACCOMPLISHMENTS"])]
    grid = ["Sampling | Leadership | Field Safety", "Leadership | Research | Teaching", "Boat Handling | Data Entry | First Aid"]
    names = ["Sampling", "Field Safety", "Research", "Teaching", "Boat Handling", "Data Entry", "First Aid"]
    said = answer(skills=[{"name": name} for name in names])
    assert left_out(said, page(SCHOOLS + ["", "TECHNICAL SKILLS"] + grid)) == [(grid[0], ["Leadership"]), (grid[1], ["Leadership"])]


def test_a_job_title_that_begins_with_a_headings_word_is_not_a_heading_and_a_value():
    """"Education Coordinator" cut to "Coordinator": the word left out is a
    word of the title. What follows a heading must be kept in the part of
    the result the heading names, and a title is not a school."""
    jobs = ["Education Coordinator | Northshore Tutoring | 2016 - 2019", "Lab Assistant | Pellham College | 2014 - 2016",
            "Deckhand | Twin Ports Charters | 2012 - 2014"]
    said = answer(experience=[
        {"title": "Field Technician", "company": "Lake Superior Survey", "start_date": "Jun 2019", "end_date": "Present",
         "responsibilities": ["Samples twelve harbour stations a month and keeps the instrument log"]},
        {"title": "Coordinator", "company": "Northshore Tutoring", "start_date": "2016", "end_date": "2019"},
        {"title": "Lab Assistant", "company": "Pellham College", "start_date": "2014", "end_date": "2016"},
        {"title": "Deckhand", "company": "Twin Ports Charters", "start_date": "2012", "end_date": "2014"}])
    assert left_out(said, page(SCHOOLS + ["", "EARLIER WORK"] + jobs)) == [(jobs[0], ["Education Coordinator"])]


def test_a_heading_lower_in_the_table_is_not_looked_for():
    """The heading stands beside the first row. A cell further down that
    begins with a heading's word is a cell."""
    table = [SCHOOLS[2], SCHOOLS[0], SCHOOLS[1].replace("ACCOMPLISHMENTS | ", "")]
    assert left_out(answer(), page(table)) == [(SCHOOLS[0], ["Education & University of Tarnwick"])]
