"""A school's name that the page breaks over two lines.

In a narrow column "University of Harlan Valley Eastgate" is written with
"Eastgate" alone on the line under the rest. The instructions say such a
line is the end of the school's name. A model does that on some reads and
not on others: read again and again, one made-up file came back with the
name cut short and its second line as the school's town on one read in
three, and on every read once another sentence was added to the same rule.
So it is done here, from the page, where nothing is left to chance.

No AI and no database. Everyone here is made up.
"""
import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.result_builder import resume_from_extraction

PAGE = """Corinne Aldaba
Bismarck, ND | (701) 555-0164 | corinne.aldaba@example.com

SUMMARY
Translator with seven years in court and hospital interpreting.

EXPERIENCE
Staff Interpreter | Missouri Plateau Health | Jan 2019 - Present
- Interpreted 30 clinic appointments a week in Spanish and Tagalog

EDUCATION
Bachelor of Arts in Linguistics
University of Harlan Valley
Eastgate
2013
Certificate in Court Interpreting
Dakota Bar Foundation
2016
"""


def answer(name="University of Harlan Valley", town="Eastgate"):
    return {
        "personal_info": {"name": "Corinne Aldaba", "email": "corinne.aldaba@example.com", "phone": "(701) 555-0164",
                          "location": "Bismarck, ND", "summary": "Translator with seven years in court and hospital interpreting."},
        "experience": [{"title": "Staff Interpreter", "company": "Missouri Plateau Health", "start_date": "Jan 2019", "end_date": "Present",
                        "responsibilities": ["Interpreted 30 clinic appointments a week in Spanish and Tagalog"]}],
        "education": [
            {"institution": name, "degree": "Bachelor of Arts", "field_of_study": "Linguistics", "end_date": "2013", "location": town},
            {"institution": "Dakota Bar Foundation", "degree": "Certificate in Court Interpreting", "end_date": "2016"},
        ],
    }


def schools(said=None, text=PAGE):
    built = resume_from_extraction(ExtractionContract.model_validate(said or answer()).model_dump(), text).to_dict()
    return [(school["institution"], school["location"]) for school in built["education"]], built


def test_a_name_cut_at_the_end_of_a_line_is_put_together():
    found, built = schools()
    assert found == [("University of Harlan Valley Eastgate", None), ("Dakota Bar Foundation", None)]
    report = check_fidelity(built, PAGE)
    assert report["ok"] is True and report["missing"] == [] and report["taken_from_elsewhere"] == []


def test_the_whole_name_as_the_model_gave_it_is_left_as_it_is():
    found, built = schools(answer("University of Harlan Valley Eastgate", None))
    assert found[0] == ("University of Harlan Valley Eastgate", None) and check_fidelity(built, PAGE)["ok"] is True


def test_a_campus_of_two_words_is_put_with_the_name_too():
    page = PAGE.replace("\nEastgate\n", "\nEast Gate\n")
    found, _ = schools(answer(town="East Gate"), page)
    assert found[0] == ("University of Harlan Valley East Gate", None)


@pytest.mark.parametrize("under, town", [
    ("Eastgate, ND", "Eastgate, ND"),              # a town with its state is a town
    ("Eastgate, North Dakota", "Eastgate"),        # also when the model kept the town alone
    ("Eastgate ND 58501", "Eastgate"),             # more on the line than the place
    ("Eastgate | 2013", "Eastgate"),               # something else beside it
])
def test_a_line_that_holds_more_than_a_place_is_left_alone(under, town):
    page = PAGE.replace("\nEastgate\n", f"\n{under}\n")
    found, _ = schools(answer(town=town), page)
    assert found[0] == ("University of Harlan Valley", town)


def test_a_town_beside_the_school_is_its_town():
    page = PAGE.replace("University of Harlan Valley\nEastgate\n", "University of Harlan Valley | Eastgate\n")
    found, _ = schools(text=page)
    assert found[0] == ("University of Harlan Valley", "Eastgate")


def test_a_town_the_page_does_not_write_under_the_name_stays_a_town():
    """The model can give a town it read elsewhere. Only the line under
    the name is the end of the name."""
    page = PAGE.replace("University of Harlan Valley\nEastgate\n", "University of Harlan Valley\n").replace(
        "Bismarck, ND |", "Eastgate | Bismarck, ND |")
    found, _ = schools(text=page)
    assert found[0] == ("University of Harlan Valley", "Eastgate")


def test_a_gap_between_the_two_lines_ends_the_name():
    page = PAGE.replace("University of Harlan Valley\nEastgate\n", "University of Harlan Valley\n\nEastgate\n")
    found, _ = schools(text=page)
    assert found[0] == ("University of Harlan Valley", "Eastgate")


def test_only_the_school_whose_name_runs_on_is_changed():
    said = answer()
    said["education"][1]["location"] = "Bismarck"
    found, _ = schools(said)
    assert found == [("University of Harlan Valley Eastgate", None), ("Dakota Bar Foundation", "Bismarck")]


def test_with_no_text_to_read_nothing_is_changed():
    found, _ = schools(text="")
    assert found[0] == ("University of Harlan Valley", "Eastgate")
