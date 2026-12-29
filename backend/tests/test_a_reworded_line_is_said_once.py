"""One fault, one finding; and a label inside a cell of a table.

Seen on real resumes read again:

* One letter of a long bullet misread ("NTLK" for "NLTK"). The bullet was
  reported as worded differently from the original, which it is, and the
  line it stands for was reported as missing from the result as well,
  which it is not: a line counts by its longest run of words in one value,
  and the one wrong word cut the run in two. Two things to look at for one
  letter.
* A table of schools, each row "degree | school, faculty Specialization:
  subject". With the subject kept as the field of study and the school as
  the school, the cell was counted as left out of the table, for the word
  "Specialization" alone.

No AI and no database. Everyone here is made up.
"""
import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.result_builder import resume_from_extraction

HEAD = ["Leocadia Achterberg", "Tulsa, OK | leocadia.achterberg@mailbox.test", ""]
BULLET = ("- A number of readers are being tried to get the fields that are needed. Using Linux, python, NLTK, regex, "
          "pdfplumber, Spacy, Keras, tesseract and others")
JOB = ["EXPERIENCE", "Data Engineer | Arkansas River Records | Feb 2019 - Present", BULLET,
       "- Keeps the nightly load of county filings running", ""]
SCHOOL = ["EDUCATION", "BSc in Mathematics, Cimarron State University, 2018"]


def answer(bullet=BULLET[2:], **more):
    said = {
        "personal_info": {"name": "Leocadia Achterberg", "email": "leocadia.achterberg@mailbox.test", "location": "Tulsa, OK"},
        "experience": [{"title": "Data Engineer", "company": "Arkansas River Records", "start_date": "Feb 2019", "end_date": "Present",
                        "responsibilities": [bullet, "Keeps the nightly load of county filings running"]}],
        "education": [{"institution": "Cimarron State University", "degree": "BSc in Mathematics", "end_date": "2018"}],
    }
    said.update(more)
    return said


def report_of(said, lines):
    text = "\n".join(lines) + "\n"
    return check_fidelity(resume_from_extraction(ExtractionContract.model_validate(said).model_dump(), text).to_dict(), text)


def missing(report):
    return [entry["text"] for entry in report["missing"] if not entry.get("kind")]


# ---------------------------------------------------------------------------
# One fault, one finding
# ---------------------------------------------------------------------------
def test_the_page_and_the_answer_agree():
    report = report_of(answer(), HEAD + JOB + SCHOOL)
    assert report["ok"] is True and report["changed"] == [] and missing(report) == []


@pytest.mark.parametrize("was, now", [("NLTK", "NTLK"), ("pdfplumber", "pdfplumer"), ("tried", "tested")])
def test_a_bullet_with_one_word_misread_is_worded_differently_and_not_missing_too(was, now):
    report = report_of(answer(BULLET[2:].replace(was, now)), HEAD + JOB + SCHOOL)
    [changed] = report["changed"]
    assert changed["field"] == "experience[0].highlights[0]" and was in changed["closest"]
    assert missing(report) == [], missing(report)
    assert report["ok"] is False


def test_a_line_that_is_missing_beside_a_bullet_that_is_reworded_is_still_missing():
    """Only the line the reworded bullet stands for is taken as said."""
    said = answer(BULLET[2:].replace("NLTK", "NTLK"))
    said["experience"][0]["responsibilities"].pop()
    report = report_of(said, HEAD + JOB + SCHOOL)
    assert len(report["changed"]) == 1 and missing(report) == ["Keeps the nightly load of county filings running"]


def test_a_short_line_inside_a_long_passage_that_was_reworded_is_still_a_line_of_its_own():
    """Seen on a real resume: one bullet of 400 words worded differently,
    and five short lines inside it that the result does not hold."""
    passage = ["- Kept the county filings in step with the state register through three changes of format, wrote the loader that",
               "Tools used in that work", "checks each filing against the register before it is stored, and trained two clerks to read its nightly report"]
    job = JOB[:2] + passage + [""]
    bullet = ("Kept the county filings in step with the state register through three changes of layout, wrote the loader that "
              "checks each filing against the register before it is stored, and trained two clerks to read its nightly report")
    said = answer()
    said["experience"][0]["responsibilities"] = [bullet]
    report = report_of(said, HEAD + job + SCHOOL)
    assert len(report["changed"]) == 1 and "Tools used in that work" in missing(report)


def test_a_line_that_holds_more_than_the_reworded_bullet_is_still_a_line_of_its_own():
    """Two things on one line of the page, one of them reworded: the other
    is not taken as said."""
    job = JOB[:2] + [BULLET + " | Night shift lead since 2021", JOB[3], ""]
    report = report_of(answer(BULLET[2:].replace("NLTK", "NTLK")), HEAD + job + SCHOOL)
    assert len(report["changed"]) == 1 and any("Night shift lead since 2021" in line for line in missing(report))


def test_a_date_worded_differently_hides_no_line():
    """What a changed date is closest to is a year, and a year is no line."""
    lines = HEAD + JOB + SCHOOL + ["Graduated in 2018 with first class honours in the applied stream"]
    said = answer(education=[{"institution": "Cimarron State University", "degree": "BSc in Mathematics", "end_date": "June 2018"}])
    report = report_of(said, lines)
    assert [entry["field"] for entry in report["changed"]] == ["education[0].end_date"]
    assert missing(report) == ["Graduated in 2018 with first class honours in the applied stream"]


# ---------------------------------------------------------------------------
# A label inside a cell of a table
# ---------------------------------------------------------------------------
TABLE = ["EDUCATION",
         "M.Sc. in Hydrology (2021) | Cimarron State University, Faculty of Earth Science Specialization: River Engineering",
         "M.Sc. in Finance (2018) | University of Ouachita, Faculty of Economic Science Specialization: Quantitative Finance",
         "B.Sc. in Economics (2016) | University of Ouachita, Faculty of Economic Science Major: Regional Economics"]
SCHOOLS = [
    {"institution": "Cimarron State University, Faculty of Earth Science", "degree": "M.Sc. in Hydrology", "field_of_study": "River Engineering",
     "end_date": "2021"},
    {"institution": "University of Ouachita, Faculty of Economic Science", "degree": "M.Sc. in Finance", "field_of_study": "Quantitative Finance",
     "end_date": "2018"},
    {"institution": "University of Ouachita, Faculty of Economic Science", "degree": "B.Sc. in Economics", "field_of_study": "Regional Economics",
     "end_date": "2016"}]


def left_out(report):
    return [(row["line"], row["lost"]) for entry in report["lost_from_tables"] for row in entry["rows"]]


def test_a_cell_with_a_label_before_what_the_result_keeps_is_not_left_out():
    report = report_of(answer(education=SCHOOLS), HEAD + JOB + TABLE)
    assert left_out(report) == [] and missing(report) == [], (left_out(report), missing(report))
    assert report["ok"] is True, {key: value for key, value in report.items() if isinstance(value, list) and value}


def test_what_stands_after_the_label_is_still_looked_for():
    schools = [dict(school) for school in SCHOOLS]
    schools[1]["field_of_study"] = None
    report = report_of(answer(education=schools), HEAD + JOB + TABLE)
    assert left_out(report) == [(TABLE[2], [TABLE[2].split(" | ")[1]])]


def test_a_word_before_a_colon_that_is_no_label_is_a_word_of_the_cell():
    """Only a word that names a field is read past. "Hydrometry:" names
    nothing the result has a place for, and is a word the result lacks."""
    table = [TABLE[0], TABLE[1].replace("Specialization:", "Hydrometry:")] + TABLE[2:]
    report = report_of(answer(education=SCHOOLS), HEAD + JOB + table)
    assert left_out(report) == [(table[1], [table[1].split(" | ")[1]])]
