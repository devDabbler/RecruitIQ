"""A place in the answer for what a resume writes under a school.

A school had seven things in the answer the model fills in, and none of
them was the lines under it: a thesis, the courses taken, an honour, when
the course ends. A key the model wrote on its own was thrown away. So those
lines were lost on every read of a resume that has them, about one ordinary
resume in seven. The answer now has "lines" for a school, the instructions
ask for them, and they are kept in the school's description, a line to a
line, where the check looks each of them up.

No AI and no database. Everyone here is made up (evals/wording_cases).
"""
import copy
import json

import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import EducationAnswer, ExtractionContract
from backend.utils.resume_parsing.extractors.structured_extractor import OUTPUT_SHAPE, create_extraction_prompt, extraction_schema
from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.result_builder import resume_from_extraction
from evals.wording_cases import CASES, FILES, W05_COURSES, W05_FIRST_SCHOOL, W05_SECOND_SCHOOL

CASE = next(case for case in CASES if case["id"] == "w05")
TEXT = (FILES / CASE["file"]).read_text(encoding="utf-8")


def parsed(answer=None, text=TEXT):
    return resume_from_extraction(ExtractionContract.model_validate(answer or CASE["faithful"]).model_dump(), text).to_dict()


def said(**first_school):
    answer = copy.deepcopy(CASE["faithful"])
    answer["education"][0].update(first_school)
    return answer


def lines_of(school):
    return str(school["description"] or "").split("\n") if school["description"] else []


# ------------------------------------------------------ what the reader is asked --

def test_the_answer_and_the_sketch_give_a_school_its_lines_and_agree_on_where():
    """When the sketch and the answer format disagreed on where a field
    goes, the model ended full, correct answers on a stray comma."""
    sketch = json.loads(OUTPUT_SHAPE)
    assert list(sketch["education"][0]) == list(EducationAnswer.model_fields)
    assert list(EducationAnswer.model_fields)[-1] == "lines" and sketch["education"][0]["lines"] == []
    assert "lines" in extraction_schema()["$defs"]["EducationAnswer"]["required"]


def test_the_instructions_ask_for_the_lines_under_a_school():
    prompt = create_extraction_prompt("Ngozi Aldermaston")
    rule = next(line for line in prompt.split("\n") if line.startswith("7. Education:"))
    assert 'goes in that school\'s "lines"' in rule and rule.endswith("one entry each, as written.")
    # A certificate listed with the degrees must stay an entry of its own,
    # and what follows the last school is not the school's.
    assert "school, degree or certificate of its own" in rule
    assert "written directly under a school, before the next school or heading" in rule


def test_the_instructions_do_not_say_where_the_lines_must_not_go():
    """The sentence first ended: never in "skills". It was meant for courses
    listed under a degree. On a real resume with its schools last and loose
    pieces after them, the model then gave no skills at all and dropped what
    followed the school, on three reads of five; without those words, on
    none of six. A word about where something must not go reaches further
    than the thing it was written for."""
    rule = next(line for line in create_extraction_prompt("Ngozi Aldermaston").split("\n") if line.startswith("7. Education:"))
    assert "skills" not in rule


# ------------------------------------------------------------- they reach the result --

def test_the_lines_are_kept_under_their_school_a_line_to_a_line():
    schools = parsed()["education"]
    assert [lines_of(school) for school in schools] == [W05_FIRST_SCHOOL, W05_SECOND_SCHOOL, []]
    assert schools[0]["description"] == "\n".join(W05_FIRST_SCHOOL) and schools[2]["description"] is None


def test_a_faithful_answer_passes_its_case_and_the_check():
    assert CASE["check"](parsed()) == []
    report = check_fidelity(parsed(), TEXT)
    assert report["ok"] is True and report["missing"] == [] and report["taken_from_elsewhere"] == []


def test_what_the_model_gave_before_is_what_the_case_was_written_to_catch():
    answer = copy.deepcopy(CASE["faithful"])
    for school in answer["education"]:
        school.pop("lines")
    problems = CASE["check"](parsed(answer))
    assert len(problems) == 2 and all("expected the resume's" in problem for problem in problems)
    assert [entry["text"] for entry in check_fidelity(parsed(answer), TEXT)["missing"]] == W05_FIRST_SCHOOL + W05_SECOND_SCHOOL


@pytest.mark.parametrize("key", ["details", "description", "notes", "coursework", "honors", "highlights", "bullets"])
def test_lines_written_under_another_name_are_kept(key):
    """A model reaches for the name it would use. What it wrote is kept
    instead of being thrown away with the key the answer does not have."""
    answer = said(**{key: W05_FIRST_SCHOOL})
    answer["education"][0].pop("lines")
    assert lines_of(parsed(answer)["education"][0]) == W05_FIRST_SCHOOL


def test_lines_given_as_one_text_are_its_lines_and_a_bullet_mark_is_not_part_of_one():
    answer = said(lines="- " + "\n• ".join(W05_FIRST_SCHOOL) + "\n\n")
    assert lines_of(parsed(answer)["education"][0]) == W05_FIRST_SCHOOL


def test_a_line_said_twice_is_kept_once():
    answer = said(lines=W05_FIRST_SCHOOL + W05_FIRST_SCHOOL[:1], description=W05_FIRST_SCHOOL[2])
    assert lines_of(parsed(answer)["education"][0]) == W05_FIRST_SCHOOL


@pytest.mark.parametrize("line", ["Wilmington, NC", "2014 - 2018", "BS in Environmental Science", "Cape Lookout State University, Wilmington, NC",
                                  "GPA: 3.7", "Environmental Science (BS), 2018"])
def test_a_line_that_only_says_again_what_the_school_says_is_not_kept(line):
    """Asked for every other line, a model may hand back the school's own
    line as well. Printed under the school it would say everything twice."""
    answer = said(gpa="3.7", lines=[line] + W05_FIRST_SCHOOL)
    assert lines_of(parsed(answer)["education"][0]) == W05_FIRST_SCHOOL


@pytest.mark.parametrize("line", ["GPA: 3.7/4.0, top tenth of the class", "Expected graduation 2018", "Transferred from Wilmington Technical College",
                                  "Environmental Science Society, treasurer"])
def test_a_line_that_says_more_than_the_school_does_is_kept(line):
    answer = said(gpa="3.7", lines=[line])
    assert lines_of(parsed(answer)["education"][0]) == [line]


def test_an_answer_with_no_lines_builds_as_it_did():
    for case in CASES:
        answer = copy.deepcopy(case["faithful"])
        for school in answer.get("education") or []:
            school.pop("lines", None)
        built = resume_from_extraction(ExtractionContract.model_validate(answer).model_dump(), "").to_dict()
        assert [school["description"] for school in built["education"]] == [None] * len(built["education"])


# ------------------------------------------------------------- what the case sees --

def test_courses_filed_as_skills_fail_the_case():
    answer = said(lines=[W05_FIRST_SCHOOL[0], W05_FIRST_SCHOOL[2]])
    answer["skills"] += [{"name": course, "group": "Relevant coursework"} for course in W05_COURSES]
    problems = CASE["check"](parsed(answer))
    assert any("filed as skills" in problem for problem in problems) and any("Cape Lookout State University" in problem for problem in problems)


def test_a_certificate_filed_as_a_line_of_the_school_above_fails_the_case():
    answer = copy.deepcopy(CASE["faithful"])
    del answer["education"][2]
    answer["education"][1]["lines"] = W05_SECOND_SCHOOL + ["Certificate in Laboratory Safety | Eno River Technical Institute | 2019"]
    problems = CASE["check"](parsed(answer))
    assert any("not an entry of its own" in problem for problem in problems)
    assert any("filed as a line under" in problem for problem in problems)


def test_a_line_filed_with_the_wrong_school_is_reported_by_the_check():
    answer = copy.deepcopy(CASE["faithful"])
    answer["education"][0]["lines"] = W05_FIRST_SCHOOL + W05_SECOND_SCHOOL
    answer["education"][1]["lines"] = []
    [entry] = check_fidelity(parsed(answer), TEXT)["taken_from_elsewhere"]
    assert entry["label"] == "Line under school" and entry["value"] == W05_SECOND_SCHOOL[0]
    assert entry["under"].startswith("Associate of Science | Falls Lake Community College")


def test_a_bullet_moved_out_of_a_job_to_make_room_fails_the_case():
    answer = copy.deepcopy(CASE["faithful"])
    moved = answer["experience"][1]["responsibilities"].pop()
    answer["education"][0]["lines"] = W05_FIRST_SCHOOL + [moved]
    assert any("work experience is" in problem for problem in CASE["check"](parsed(answer)))
