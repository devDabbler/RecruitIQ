"""A table of short cells, read and checked cell by cell, and the word that
says what kind of credential a line of education names.

Two faults seen on real resumes with nothing to say so. A table of skills,
each with a figure for years, in a Word file: it was read one cell to a
line, a third of the skills and every figure were left out, and the check,
which looks at lines of two words or more, saw only the table's headings.
And a certificate listed under a degree, printed without the word
"Certificate", so that it read as the degree's second subject.

No AI and no database. Everyone here is made up.
"""
import docx
import docx2txt
import pytest

from backend.utils.resume_parsing import text_extraction as te
from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.fidelity import _is_table_header, _tables, check_fidelity
from backend.utils.resume_parsing.result_builder import resume_from_extraction

SKILLS = [("6", "Python", "3", "Tableau"), ("4", "SQL Server", "2", "Airflow"), ("8", "Excel", "5", "Power BI"), ("1", "Snowflake", "", "")]


# ---------------------------------------------------------------------------
# Reading a Word file
# ---------------------------------------------------------------------------
def word_file(tmp_path, build, name="made-up.docx"):
    document = docx.Document()
    document.add_paragraph("Priya Nandakumar")
    document.add_paragraph("Columbus, OH\tpriya.nandakumar@mailbox.test")
    build(document)
    document.add_paragraph("EXPERIENCE")
    document.add_paragraph("Reporting Analyst, Scioto Freight")
    path = tmp_path / name
    document.save(str(path))
    return path


def grid(document, rows, heading=("Years", "Skill", "Years", "Skill")):
    table = document.add_table(rows=0, cols=len(heading))
    for row in [heading] + list(rows):
        cells = table.add_row().cells
        for cell, text in zip(cells, row):
            cell.text = text
    return table


def lines_of(path):
    return [line for line in te.extract_text(str(path), False).text.split("\n") if line.strip()]


def as_before(path):
    return [line for line in te.normalize_text(docx2txt.process(str(path))).split("\n") if line.strip()]


def test_a_grid_in_a_word_file_is_read_a_row_to_a_line(tmp_path):
    path = word_file(tmp_path, lambda document: grid(document, SKILLS))
    lines = lines_of(path)
    assert "Years | Skill | Years | Skill" in lines
    assert "6 | Python | 3 | Tableau" in lines
    assert "4 | SQL Server | 2 | Airflow" in lines
    # A cell with nothing in it leaves no bar behind.
    assert "1 | Snowflake" in lines
    # It was one cell to a line: a skill and a figure with nothing between them.
    assert "Python" in as_before(path) and "6 | Python | 3 | Tableau" not in as_before(path)
    # Around the table nothing moved.
    assert lines[:2] == as_before(path)[:2] and lines[-2:] == as_before(path)[-2:]


def test_a_word_file_with_no_table_reads_exactly_as_it_did(tmp_path):
    path = word_file(tmp_path, lambda document: document.add_paragraph("SKILLS\nPython, SQL Server"))
    assert te.extract_text(str(path), False).text == te.normalize_text(docx2txt.process(str(path)))


def test_a_table_that_lays_the_page_out_reads_exactly_as_it_did(tmp_path):
    def build(document):
        table = document.add_table(rows=1, cols=2)
        left, right = table.rows[0].cells
        left.text = "SKILLS"
        for skill in ("Python", "SQL Server", "Excel"):
            left.add_paragraph(skill)
        right.text = "SUMMARY"
        right.add_paragraph("Reporting analyst who builds the weekly freight scorecards and keeps the lane data clean for four depots.")

    path = word_file(tmp_path, build)
    assert te.extract_text(str(path), False).text == te.normalize_text(docx2txt.process(str(path)))


def test_two_rows_are_not_a_grid(tmp_path):
    path = word_file(tmp_path, lambda document: grid(document, SKILLS[:1]))
    assert te.extract_text(str(path), False).text == te.normalize_text(docx2txt.process(str(path)))


def test_a_row_with_a_paragraph_in_it_is_left_as_it_was(tmp_path):
    long = "Built the weekly lane scorecards for four depots and kept the carrier data clean enough to bill from"
    path = word_file(tmp_path, lambda document: grid(document, SKILLS[:3] + [("2", long, "", "")]))
    lines = lines_of(path)
    assert "6 | Python | 3 | Tableau" in lines
    assert long in lines and not any(long in line and " | " in line for line in lines)


def test_a_grid_inside_a_layout_table_is_still_a_grid(tmp_path):
    def build(document):
        outer = document.add_table(rows=1, cols=2)
        left, right = outer.rows[0].cells
        left.text = "Priya Nandakumar"
        left.add_paragraph("Reporting Analyst")
        right.text = "TECHNICAL SKILLS"
        inner = right.add_table(rows=0, cols=4)
        for row in [("Years", "Skill", "Years", "Skill")] + SKILLS:
            for cell, text in zip(inner.add_row().cells, row):
                cell.text = text

    lines = lines_of(word_file(tmp_path, build))
    assert "6 | Python | 3 | Tableau" in lines and "8 | Excel | 5 | Power BI" in lines
    # The table around it is not one line.
    assert "Reporting Analyst" in lines and "TECHNICAL SKILLS" in lines


def test_a_file_that_is_not_a_word_file_is_still_refused(tmp_path):
    path = tmp_path / "made-up.docx"
    path.write_bytes(b"PK\x03\x04 not really a Word file")
    with pytest.raises(te.UnreadableFileError):
        te._read_docx(path)


# ---------------------------------------------------------------------------
# The check
# ---------------------------------------------------------------------------
HEAD = ["Priya Nandakumar", "Columbus, OH | priya.nandakumar@mailbox.test", ""]
JOB = ["EXPERIENCE", "Reporting Analyst | Scioto Freight | Mar 2019 - Present",
       "- Builds the weekly lane scorecards for four depots from the carrier data", ""]


def page(table, before=(), after=()):
    return "\n".join(HEAD + list(before) + ["TECHNICAL SKILLS"] + list(table) + [""] + JOB + list(after)) + "\n"


TABLE = ["Years of Experience | Skill Name | Years of Experience | Skill Name",
         "6 | Python | 3 | Tableau", "4 | SQL Server | 2 | Airflow", "8 | Excel | 5 | Power BI", "1 | Snowflake"]


def answer(skills, **more):
    return {
        "personal_info": {"name": "Priya Nandakumar", "email": "priya.nandakumar@mailbox.test", "location": "Columbus, OH"},
        "experience": [{"title": "Reporting Analyst", "company": "Scioto Freight", "start_date": "Mar 2019", "end_date": "Present",
                        "responsibilities": ["Builds the weekly lane scorecards for four depots from the carrier data"]}],
        "skills": [{"name": name} for name in skills],
        **more,
    }


def report_of(said, text):
    # Built without the page: with it, the builder puts a table's figures
    # back beside their skills, and these tests are of what the check says
    # when they are not there.
    resume = resume_from_extraction(ExtractionContract.model_validate(said).model_dump(), "").to_dict()
    return check_fidelity(resume, text)


def test_a_table_kept_with_its_figures_raises_nothing():
    said = answer(["Python (6)", "Tableau (3)", "SQL Server (4)", "Airflow (2)", "Excel (8)", "Power BI (5)", "Snowflake (1)"])
    report = report_of(said, page(TABLE))
    assert report["lost_from_tables"] == [] and report["missing"] == [], report
    assert report["ok"] is True, report


def test_the_headings_of_a_table_are_not_a_missing_line():
    assert _is_table_header(TABLE[0])
    assert _is_table_header("Skill | Level | Last Used")
    assert not _is_table_header("6 | Python | 3 | Tableau")
    assert not _is_table_header("Reporting Analyst | Scioto Freight")


def test_figures_left_out_of_a_table_are_reported_once_with_their_rows():
    """What was seen: every skill kept as a skill, not one figure."""
    said = answer(["Python", "Tableau", "SQL Server", "Airflow", "Excel", "Power BI", "Snowflake"])
    report = report_of(said, page(TABLE))
    [entry] = report["lost_from_tables"]
    assert (entry["count"], entry["of"], entry["cells"], entry["figures"]) == (7, 14, 0, 7)
    assert entry["rows"][0] == {"line": "6 | Python | 3 | Tableau", "lost": ["6", "3"]}
    assert entry["lines"] == TABLE[1:]
    # The rows are shown in the table's own finding and nowhere else.
    assert not any(line["text"] in TABLE for line in report["missing"])
    assert report["ok"] is False


def test_a_skill_left_out_of_a_row_that_kept_the_rest_is_reported():
    """A line that keeps three of its four words passes as a line."""
    said = answer(["Python (6)", "SQL Server (4)", "Airflow (2)", "Excel (8)", "Power BI (5)", "Snowflake (1)"])
    report = report_of(said, page(TABLE))
    [entry] = report["lost_from_tables"]
    assert (entry["cells"], entry["figures"]) == (1, 1)
    assert entry["rows"] == [{"line": "6 | Python | 3 | Tableau", "lost": ["3", "Tableau"]}]


def test_a_figure_printed_beside_the_wrong_skill_is_not_kept():
    """The figure comes first in this table, so 3 belongs to Tableau."""
    said = answer(["Python (3)", "Tableau", "SQL Server (4)", "Airflow (2)", "Excel (8)", "Power BI (5)", "Snowflake (1)"])
    [entry] = report_of(said, page(TABLE))["lost_from_tables"]
    assert entry["rows"] == [{"line": "6 | Python | 3 | Tableau", "lost": ["6", "3"]}]


def test_a_figure_after_its_skill_belongs_to_the_skill_before_it():
    table = ["Skill | Years", "Python | 6", "Tableau | 3", "Excel | 8"]
    kept = answer(["Python (6)", "Tableau (3)", "Excel (8)"])
    assert report_of(kept, page(table))["lost_from_tables"] == []
    [entry] = report_of(answer(["Python", "Tableau (3)", "Excel (8)"]), page(table))["lost_from_tables"]
    assert entry["rows"] == [{"line": "Python | 6", "lost": ["6"]}]


def test_half_a_year_written_with_no_nought_is_a_figure_too():
    """".5" beside a skill was taken for a word, and a 5 is in any date in May."""
    table = ["Skill | Years", "Python | 6", "Airflow | .5", "Excel | 8+", "Tableau | < 1"]
    kept = answer(["Python (6)", "Airflow (.5)", "Excel (8+)", "Tableau (< 1)"])
    kept["experience"][0]["start_date"] = "May 2019"
    assert report_of(kept, page(table).replace("Mar 2019", "May 2019"))["lost_from_tables"] == []
    said = answer(["Python (6)", "Airflow", "Excel", "Tableau"])
    said["experience"][0]["start_date"] = "May 2019"
    [entry] = report_of(said, page(table).replace("Mar 2019", "May 2019"))["lost_from_tables"]
    assert [row["lost"] for row in entry["rows"]] == [[".5"], ["8+"], ["< 1"]]


def test_a_skill_that_is_only_a_word_of_a_job_sentence_was_left_out_of_the_table():
    table = ["Skill | Years", "Python | 6", "Scorecards | 3", "Excel | 8"]
    said = answer(["Python (6)", "Excel (8)"])
    [entry] = report_of(said, page(table))["lost_from_tables"]
    assert entry["rows"] == [{"line": "Scorecards | 3", "lost": ["Scorecards", "3"]}]


def test_a_table_of_languages_and_levels_kept_raises_nothing():
    table = ["Language | Level", "English | Native", "Tamil | Fluent", "German | Basic"]
    text = "\n".join(HEAD + JOB + ["LANGUAGES"] + table) + "\n"
    said = answer([], languages=[{"name": "English", "proficiency": "Native"}, {"name": "Tamil", "proficiency": "Fluent"},
                                 {"name": "German", "proficiency": "Basic"}])
    report = report_of(said, text)
    assert report["lost_from_tables"] == [], report["lost_from_tables"]


def test_a_grid_of_competencies_kept_as_skills_raises_nothing_and_a_dropped_one_is_reported():
    table = ["Lane Scorecards | Carrier Billing | Depot Planning", "Rate Audits | Fuel Surcharges | Dock Scheduling",
             "Claims Handling | Route Costing | Load Matching"]
    names = [cell for line in table for cell in line.split(" | ")]
    assert report_of(answer(names), page(table))["lost_from_tables"] == []
    [entry] = report_of(answer([name for name in names if name != "Fuel Surcharges"]), page(table))["lost_from_tables"]
    assert entry["rows"] == [{"line": table[1], "lost": ["Fuel Surcharges"]}]
    assert (entry["count"], entry["of"]) == (1, 9)


def test_a_table_of_schools_kept_raises_nothing():
    table = ["Year | Qualification | School", "2016 | Bachelor of Science in Nursing | Ohio State University",
             "2011 | Diploma in Practical Nursing | Sinclair Community College", "2009 | Certificate in Phlebotomy | Sinclair Community College"]
    text = "\n".join(HEAD + JOB + ["EDUCATION"] + table) + "\n"
    said = answer([], education=[
        {"institution": "Ohio State University", "degree": "Bachelor of Science", "field_of_study": "Nursing", "end_date": "2016"},
        {"institution": "Sinclair Community College", "degree": "Diploma in Practical Nursing", "end_date": "2011"},
        {"institution": "Sinclair Community College", "degree": "Certificate in Phlebotomy", "end_date": "2009"}])
    report = report_of(said, text)
    assert report["lost_from_tables"] == [], report["lost_from_tables"]


def test_two_lines_with_a_bar_are_not_a_table():
    assert _tables("Reporting Analyst | Scioto Freight\n- Builds the scorecards\nPlanner | Olentangy Haulage\n") == []
    assert len(_tables("\n".join(TABLE))) == 1
    # Blank lines between rows, as a Word file leaves them, do not end a table.
    assert len(_tables("\n\n".join(TABLE))) == 1


# ---------------------------------------------------------------------------
# The word for a kind of credential
# ---------------------------------------------------------------------------
SCHOOL = ["EDUCATION", "Olentangy State University | May 2018", "Bachelor of Science: Business Analytics",
          "Supply Chain Analytics Certificate", ""]


def schooled(field):
    return answer(["Python"], education=[{"institution": "Olentangy State University", "degree": "Bachelor of Science: Business Analytics",
                                           "field_of_study": field, "end_date": "May 2018"}])


def school_page(lines=SCHOOL):
    return "\n".join(HEAD + JOB + list(lines) + ["SKILLS", "Python"]) + "\n"


def test_a_certificate_printed_without_the_word_is_reported():
    report = report_of(schooled("Supply Chain Analytics"), school_page())
    assert [(entry["word"], entry["count"], entry["lines"]) for entry in report["limits_dropped"]] == [
        ("certificate", 1, ["Supply Chain Analytics Certificate"])]
    assert report["ok"] is False


def test_a_certificate_kept_whole_raises_nothing():
    report = report_of(schooled("Supply Chain Analytics Certificate"), school_page())
    assert report["limits_dropped"] == [], report["limits_dropped"]


@pytest.mark.parametrize("line, kept, word", [
    ("Economics Minor", "Economics", "minor"),
    ("Diploma in Freight Forwarding", "Freight Forwarding", "diploma"),
])
def test_a_minor_or_a_diploma_printed_without_the_word_is_reported(line, kept, word):
    text = school_page(SCHOOL[:3] + [line, ""])
    assert [entry["word"] for entry in report_of(schooled(kept), text)["limits_dropped"]] == [word]
    assert report_of(schooled(line), text)["limits_dropped"] == []


def test_a_heading_that_is_such_a_word_makes_no_claim():
    """A section headed "Certificates" whose entries are kept is not a word
    left out, and nor is the heading row of a table."""
    lines = SCHOOL[:3] + ["", "CERTIFICATE", "Forklift Operator, 2019", "", "Certificate | Issuer | Year"]
    said = schooled(None)
    said["certifications"] = [{"name": "Forklift Operator", "date": "2019"}]
    report = report_of(said, school_page(lines))
    assert report["limits_dropped"] == [], report["limits_dropped"]
