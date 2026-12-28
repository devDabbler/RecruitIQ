"""A school's grade is looked up on the page like every other value.

It was the one thing a result says about a school that the check never
looked at: a grade the page does not write, misread or made up, passed
with nothing to say so.

A grade is held as a number, so it is looked up as one. "3.70/4.0" on the
page is 3.7 and "85%" is 85.0, and neither is a grade that is "not in the
original" for being written another way. In the kept readings of real
resumes every one of 116 grades is on its page by this reading of it.

No AI and no database. Everyone here is made up.
"""
import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.result_builder import resume_from_extraction

PAGE = """Ignatius Vandermolen
Dayton, OH | ignatius.vandermolen@mailbox.test

EXPERIENCE
Quality Technician | Miami Valley Castings | Feb 2021 - Present
- Gauges forty housings a shift and signs off the first article of each run

EDUCATION
Bachelor of Science in Materials Engineering
Carrowmore State University, 2020
{grade}
"""


def answer(grade):
    return {
        "personal_info": {"name": "Ignatius Vandermolen", "email": "ignatius.vandermolen@mailbox.test", "location": "Dayton, OH"},
        "experience": [{"title": "Quality Technician", "company": "Miami Valley Castings", "start_date": "Feb 2021", "end_date": "Present",
                        "responsibilities": ["Gauges forty housings a shift and signs off the first article of each run"]}],
        "education": [{"institution": "Carrowmore State University", "degree": "Bachelor of Science", "field_of_study": "Materials Engineering",
                       "end_date": "2020", "gpa": grade}],
    }


def report_of(grade, written):
    text = PAGE.format(grade=written)
    resume = resume_from_extraction(ExtractionContract.model_validate(answer(grade)).model_dump(), text).to_dict()
    return resume, check_fidelity(resume, text)


def grades_said(report):
    return [(entry["field"], entry["value"]) for name in ("changed", "not_found") for entry in report[name] if entry["field"].endswith(".gpa")]


@pytest.mark.parametrize("grade, written", [
    ("3.7", "GPA: 3.7"), ("3.7", "GPA: 3.70/4.0"), ("3.7/4.0", "GPA 3.7 / 4.0"), ("3.7", "Graduated with a 3,7 average"),
    ("85", "CGPA: 85%"), ("85%", "Aggregate - 85 %"), ("4", "GPA: 4.0"), ("4.0", "GPA: 4"),
])
def test_a_grade_the_page_writes_is_found_however_it_writes_it(grade, written):
    resume, report = report_of(grade, written)
    assert isinstance(resume["education"][0]["gpa"], float)
    assert grades_said(report) == [] and report["not_found"] == [] and report["changed"] == []


@pytest.mark.parametrize("grade, written", [
    ("3.9", "GPA: 3.7"),                       # misread
    ("3.7", "Dean's List, four semesters"),    # made up
    ("3.7", "GPA: 3.75"),                      # cut short
    ("37", "GPA: 3.7"),                        # the point lost
])
def test_a_grade_the_page_does_not_write_is_not_in_the_original(grade, written):
    _resume, report = report_of(grade, written)
    [(field, value)] = grades_said(report)
    assert field == "education[0].gpa" and float(value) == float(grade)
    [entry] = [entry for entry in report["not_found"] if entry["field"] == "education[0].gpa"]
    assert entry["label"] == "Grade (Carrowmore State University)" and report["ok"] is False


def test_a_year_or_a_phone_number_on_the_page_is_not_the_grade():
    """The grade is a figure of the page, not digits out of a longer one."""
    _resume, report = report_of("20", "Phone 937 555 0142, class of 2020")
    assert grades_said(report) == [("education[0].gpa", "20.0")]


def test_a_grade_kept_as_words_is_looked_up_as_words():
    """The reader gives a number. Whoever uses the check may hold a grade as
    it is written, and then it is looked up as written."""
    text = PAGE.format(grade="CGPA: 85%, First Class with Distinction")
    resume = resume_from_extraction(ExtractionContract.model_validate(answer("85")).model_dump(), text).to_dict()
    for held in ("85%", "First Class with Distinction", "85 %"):
        resume["education"][0]["gpa"] = held
        assert grades_said(check_fidelity(resume, text)) == [], held
    resume["education"][0]["gpa"] = "Second Class"
    assert grades_said(check_fidelity(resume, text)) == [("education[0].gpa", "Second Class")]


def test_a_school_with_no_grade_has_nothing_looked_up():
    resume, report = report_of(None, "Dean's List, four semesters")
    assert resume["education"][0]["gpa"] is None and grades_said(report) == []
