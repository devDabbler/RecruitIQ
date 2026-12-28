"""What a resume writes under a school, and beside a project's name.

The check used to stop at a school's name, degree, field, town and dates. A
line kept under the school was still called missing, and one made up there
would have passed. It now looks at each line on its own, and says when a line
stands under another school of the same resume.

A project had no place for what its heading line writes beside its name: a
town set against the right margin was dropped, and when that town was also a
school's the check found its words and said nothing. The piece is now kept
with the name, read from the page.

No AI and no database. Everyone here is made up.
"""
import copy

import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.result_builder import resume_from_extraction

# As the reader hands the page on: " | " is its own mark for a wide gap.
PAGE = """Tobias Amari-Kessler
Duluth, MN | (218) 555-0142 | tobias.ak@example.com

SUMMARY
Surveyor with nine years on road and rail schemes.

EXPERIENCE
Senior Surveyor | Northgate Civil | Apr 2019 - Present
- Set out eleven miles of track bed for the Harlan spur
- Checked the contractors' levels against the design model each week

EDUCATION
Marlow Technical Institute, Higher Diploma in Land Surveying | Ashby, MN | 2017
Graduated with distinction, second in a class of forty
Thesis: settlement of embankments on peat
Fenner Community College, Certificate in Drafting | Pine Ridge, MN | 2014
Evening classes, taken while working full time

PROJECTS
Towpath Levels Archive | Carlow, WI
Scanned and indexed sixty years of canal survey books for the county.
- Wrote the index that the county archive now uses
Footbridge Deck Monitor | Ashby, MN
Logged the movement of a timber deck through two winters.
"""

FIRST = ["Graduated with distinction, second in a class of forty", "Thesis: settlement of embankments on peat"]
SECOND = ["Evening classes, taken while working full time"]


def answer():
    """What the model gives: no line under a school, no place beside a project."""
    return {
        "personal_info": {"name": "Tobias Amari-Kessler", "email": "tobias.ak@example.com", "phone": "(218) 555-0142",
                          "location": "Duluth, MN", "summary": "Surveyor with nine years on road and rail schemes."},
        "experience": [{"title": "Senior Surveyor", "company": "Northgate Civil", "start_date": "Apr 2019", "end_date": "Present",
                        "responsibilities": ["Set out eleven miles of track bed for the Harlan spur",
                                             "Checked the contractors' levels against the design model each week"]}],
        "education": [
            {"institution": "Marlow Technical Institute", "degree": "Higher Diploma in Land Surveying", "end_date": "2017", "location": "Ashby, MN"},
            {"institution": "Fenner Community College", "degree": "Certificate in Drafting", "end_date": "2014", "location": "Pine Ridge, MN"},
        ],
        "projects": [
            {"name": "Towpath Levels Archive", "description": "Scanned and indexed sixty years of canal survey books for the county.",
             "highlights": ["Wrote the index that the county archive now uses"]},
            {"name": "Footbridge Deck Monitor", "description": "Logged the movement of a timber deck through two winters."},
        ],
    }


def built(said=None, text=PAGE):
    return resume_from_extraction(ExtractionContract.model_validate(said or answer()).model_dump(), text).to_dict()


def kept(first=FIRST, second=SECOND, text=PAGE, said=None):
    """The same resume with the lines under each school kept, a line to a line."""
    resume = built(said, text)
    for school, lines in zip(resume["education"], (first, second)):
        school["description"] = "\n".join(lines) or None
    return resume


def lines_looked_up(report):
    return [(item["value"], item["status"]) for item in report["items"] if item["field"].startswith("education") and item["field"].endswith(".description")]


# ------------------------------------------------------------- a school's lines --

def test_lines_kept_under_their_schools_are_looked_up_and_not_called_missing():
    report = check_fidelity(kept(), PAGE, detail=True)
    assert lines_looked_up(report) == [(FIRST[0], "ok"), (FIRST[1], "ok"), (SECOND[0], "ok")]
    assert report["missing"] == [] and report["ok"] is True


def test_lines_the_reading_did_not_keep_are_still_called_missing():
    report = check_fidelity(built(), PAGE)
    assert [entry["text"] for entry in report["missing"]] == FIRST + SECOND


def test_a_line_the_page_does_not_have_is_reported_on_its_own():
    resume = kept(first=FIRST + ["Winner of the county prize for field work"])
    report = check_fidelity(resume, PAGE)
    assert [(entry["field"], entry["value"]) for entry in report["not_found"]] == [
        ("education[0].description", "Winner of the county prize for field work")]
    assert report["changed"] == [] and report["missing"] == []


def test_a_line_worded_differently_is_reported_with_the_words_of_the_page():
    resume = kept(second=["Evening classes, taken while working part time"])
    report = check_fidelity(resume, PAGE)
    [entry] = report["changed"]
    assert entry["field"] == "education[1].description" and "working full time" in entry["closest"]


def test_lines_under_their_own_schools_are_not_reported_as_another_schools():
    assert check_fidelity(kept(), PAGE)["taken_from_elsewhere"] == []


def test_a_line_filed_with_the_other_school_is_reported():
    report = check_fidelity(kept(first=FIRST + SECOND, second=[]), PAGE)
    [entry] = report["taken_from_elsewhere"]
    assert entry["label"] == "Line under school" and entry["value"] == SECOND[0]
    # Two degrees can be from one school, so the degree is named with it.
    assert entry["fields"] == ["education[0].description"] and entry["where"] == ["Higher Diploma in Land Surveying at Marlow Technical Institute"]
    assert entry["found"] == SECOND[0]
    # And where it does stand, in the original's own words for that entry.
    assert entry["under"] == "Fenner Community College, Certificate in Drafting | Pine Ridge, MN | 2014"
    assert report["ok"] is False


def test_a_line_from_above_filed_with_the_school_below_is_reported():
    report = check_fidelity(kept(first=FIRST[:1], second=FIRST[1:] + SECOND), PAGE)
    [entry] = report["taken_from_elsewhere"]
    assert entry["value"] == FIRST[1] and entry["fields"] == ["education[1].description"]
    assert entry["where"] == ["Certificate in Drafting at Fenner Community College"]


TWO_DEGREES_ONE_SCHOOL = PAGE.replace("Fenner Community College, Certificate in Drafting | Pine Ridge, MN | 2014",
                                      "Marlow Technical Institute, Certificate in Drafting | Ashby, MN | 2014")


def two_degrees(first, second):
    said = answer()
    said["education"][1].update(institution="Marlow Technical Institute", location="Ashby, MN")
    return kept(first, second, TWO_DEGREES_ONE_SCHOOL, said)


def test_two_degrees_at_one_school_each_keep_their_own_lines():
    """The school is written on both heading lines, so its name alone does
    not say whose a line is. The degree does."""
    assert check_fidelity(two_degrees(FIRST, SECOND), TWO_DEGREES_ONE_SCHOOL)["taken_from_elsewhere"] == []
    report = check_fidelity(two_degrees(FIRST + SECOND, []), TWO_DEGREES_ONE_SCHOOL)
    assert [(entry["value"], entry["fields"]) for entry in report["taken_from_elsewhere"]] == [(SECOND[0], ["education[0].description"])]
    report = check_fidelity(two_degrees(FIRST[:1], FIRST[1:] + SECOND), TWO_DEGREES_ONE_SCHOOL)
    assert [(entry["value"], entry["fields"]) for entry in report["taken_from_elsewhere"]] == [(FIRST[1], ["education[1].description"])]


SCHOOL_WRITTEN_ONCE = PAGE.replace(
    "Marlow Technical Institute, Higher Diploma in Land Surveying | Ashby, MN | 2017",
    "Marlow Technical Institute | Ashby, MN\nHigher Diploma in Land Surveying, 2017").replace(
    "Fenner Community College, Certificate in Drafting | Pine Ridge, MN | 2014", "Certificate in Drafting, 2014")


def test_a_school_written_once_over_two_degrees():
    said = answer()
    said["education"][1].update(institution="Marlow Technical Institute", location="Ashby, MN")
    right = kept(FIRST, SECOND, SCHOOL_WRITTEN_ONCE, said)
    assert check_fidelity(right, SCHOOL_WRITTEN_ONCE)["taken_from_elsewhere"] == []
    wrong = kept(FIRST + SECOND, [], SCHOOL_WRITTEN_ONCE, said)
    report = check_fidelity(wrong, SCHOOL_WRITTEN_ONCE)
    assert [(entry["value"], entry["fields"]) for entry in report["taken_from_elsewhere"]] == [(SECOND[0], ["education[0].description"])]


def test_a_line_both_schools_have_is_each_schools_own():
    page = PAGE.replace(FIRST[1], "Member of the survey society").replace(SECOND[0], "Member of the survey society")
    resume = kept([FIRST[0], "Member of the survey society"], ["Member of the survey society"], page)
    report = check_fidelity(resume, page)
    assert report["taken_from_elsewhere"] == [] and report["missing"] == []


def test_a_school_the_page_does_not_name_is_not_judged():
    """Its name and its degree are flagged themselves, and say enough."""
    resume = kept(first=FIRST + SECOND, second=[])
    resume["education"][0].update(institution="Marlow Polytechnic", degree="Diploma of Surveying")
    report = check_fidelity(resume, PAGE)
    assert [entry for entry in report["taken_from_elsewhere"] if entry["label"] == "Line under school"] == []


def test_a_school_with_no_lines_is_checked_as_before():
    before = check_fidelity(built(), PAGE, detail=True)
    assert lines_looked_up(before) == []
    with_blanks = built()
    for school in with_blanks["education"]:
        school["description"] = " \n "
    assert lines_looked_up(check_fidelity(with_blanks, PAGE, detail=True)) == []


# ---------------------------------------------------- beside a project's name --

def names(resume):
    return [project["name"] for project in resume["projects"]]


def test_a_place_beside_a_projects_name_is_kept_with_the_name():
    resume = built()
    assert names(resume) == ["Towpath Levels Archive, Carlow, WI", "Footbridge Deck Monitor, Ashby, MN"]
    report = check_fidelity(kept(), PAGE)
    assert report["missing"] == [] and report["not_found"] == [] and report["changed"] == [] and report["ok"] is True


def test_dropped_the_second_place_was_lost_and_nothing_said_so():
    """Why it is read from the page: the second project's town is also a
    school's, so the check finds its words and reports only the first."""
    resume = kept()
    for project, name in zip(resume["projects"], ("Towpath Levels Archive", "Footbridge Deck Monitor")):
        project["name"] = name
    report = check_fidelity(resume, PAGE)
    assert [(entry["text"], entry.get("lost")) for entry in report["missing"]] == [("Towpath Levels Archive | Carlow, WI", "Carlow, WI")]


def test_a_projects_dates_beside_its_name_stay_its_dates():
    page = PAGE.replace("Towpath Levels Archive | Carlow, WI", "Towpath Levels Archive | 2021 - 2022")
    said = answer()
    said["projects"][0].update(start_date="2021", end_date="2022")
    project = built(said, page)["projects"][0]
    assert (project["name"], project["start_date"], project["end_date"]) == ("Towpath Levels Archive", "2021", "2022")


@pytest.mark.parametrize("beside", ["Jan - Jun 2021", "Spring 2021", "Summer - Fall", "Present", "Team lead, 2021", "since March"])
def test_nothing_that_says_when_is_taken_into_the_name(beside):
    """Months with one year after them, a season, a role with its year. The
    first cut knew whole dates only: on a real resume it put a range of
    months into two projects' names."""
    page = PAGE.replace("Towpath Levels Archive | Carlow, WI", f"Towpath Levels Archive | {beside}")
    assert names(built(text=page))[0] == "Towpath Levels Archive"


def test_a_place_and_dates_beside_the_name_part_ways():
    page = PAGE.replace("Towpath Levels Archive | Carlow, WI", "Towpath Levels Archive | Carlow, WI | Mar 2021 - Present")
    said = answer()
    said["projects"][0].update(start_date="Mar 2021", end_date="Present")
    project = built(said, page)["projects"][0]
    assert project["name"] == "Towpath Levels Archive, Carlow, WI"


def test_a_piece_the_project_already_holds_is_not_said_twice():
    said = answer()
    said["projects"][0]["name"] = "Towpath Levels Archive, Carlow, WI"
    said["projects"][1]["description"] = "Ashby, MN. Logged the movement of a timber deck through two winters."
    assert names(built(said)) == ["Towpath Levels Archive, Carlow, WI", "Footbridge Deck Monitor"]


def test_two_projects_side_by_side_are_not_run_together():
    page = PAGE.replace("Towpath Levels Archive | Carlow, WI", "Towpath Levels Archive | Footbridge Deck Monitor").replace(
        "Footbridge Deck Monitor | Ashby, MN\n", "")
    assert names(built(text=page)) == ["Towpath Levels Archive", "Footbridge Deck Monitor"]


def test_a_name_that_shares_its_cell_is_left_alone():
    page = PAGE.replace("Towpath Levels Archive | Carlow, WI", "Lead on the Towpath Levels Archive | Carlow, WI")
    assert names(built(text=page))[0] == "Towpath Levels Archive"


def test_a_row_of_a_table_is_left_alone():
    """Three rows of short cells are a table, and tables are not mended here."""
    page = PAGE[:PAGE.index("PROJECTS")] + ("PROJECTS\nTowpath Levels Archive | Lead surveyor | Carlow\n"
                                            "Footbridge Deck Monitor | Volunteer | Ashby\nCulvert Register | Author | Duluth\n")
    said = answer()
    said["projects"] = [{"name": name} for name in ("Towpath Levels Archive", "Footbridge Deck Monitor", "Culvert Register")]
    assert names(built(said, page)) == ["Towpath Levels Archive", "Footbridge Deck Monitor", "Culvert Register"]


def test_a_project_the_page_writes_alone_on_its_line_is_unchanged():
    page = PAGE.replace("Towpath Levels Archive | Carlow, WI", "Towpath Levels Archive").replace("Footbridge Deck Monitor | Ashby, MN", "Footbridge Deck Monitor")
    assert names(built(text=page)) == ["Towpath Levels Archive", "Footbridge Deck Monitor"]


def test_nothing_else_of_the_resume_changes():
    before = resume_from_extraction(ExtractionContract.model_validate(answer()).model_dump(), "").to_dict()
    after = copy.deepcopy(built())
    for project, name in zip(after["projects"], names(before)):
        project["name"] = name
    after["raw_text"] = before["raw_text"]
    assert after == before
