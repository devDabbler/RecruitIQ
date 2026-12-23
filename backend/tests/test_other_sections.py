"""Sections with no list of their own (key achievements, awards, volunteer
work) reach the result, and the fidelity check notices when they do not,
even when their bullets say again what the jobs say. No AI and no database.
Everyone here is made up (evals/wording_cases).
"""
import copy

import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.extractors.structured_extractor import OUTPUT_SHAPE, create_extraction_prompt, extraction_schema
from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.models.resume_schema import ResumeData
from backend.utils.resume_parsing.result_builder import is_empty, resume_from_extraction
from evals.wording_cases import CASES, FILES, W03_ACHIEVEMENTS, W03_VOLUNTEER

CASE = next(case for case in CASES if case["id"] == "w03")
TEXT = (FILES / CASE["file"]).read_text(encoding="utf-8")


def parsed(answer=None):
    return resume_from_extraction(ExtractionContract.model_validate(answer or CASE["faithful"]).model_dump(), TEXT).to_dict()


def without_other_sections():
    answer = copy.deepcopy(CASE["faithful"])
    answer["other_sections"] = []
    return answer


# ------------------------------------------------------- asking and keeping --

def test_the_model_is_given_a_place_for_every_other_section():
    prompt = create_extraction_prompt("resume text")
    assert '"other_sections": [{"heading": "...", "above_experience": false' in OUTPUT_SHAPE
    assert 'goes in "other_sections", in the order they appear' in prompt
    assert "A bullet that says again what a job's bullet says is still copied here." in prompt
    assert 'Never move a job out of "experience" into here.' in prompt
    schema = extraction_schema()
    assert "other_sections" in schema["required"]
    assert set(schema["$defs"]["OtherSectionAnswer"]["required"]) == {"heading", "above_experience", "entries"}


def test_every_section_reaches_the_result_in_the_resumes_order_with_its_own_heading():
    sections = parsed()["other_sections"]
    assert [(s["heading"], s["above_experience"]) for s in sections] == [
        ("KEY ACHIEVEMENTS", True), ("AWARDS", False), ("VOLUNTEER & COMMUNITY", False)]
    assert sections[0]["entries"][0]["lines"] == W03_ACHIEVEMENTS
    post = sections[2]["entries"][0]
    assert (post["title"], post["organization"], post["start_date"], post["end_date"]) == (
        "Board Member", "Harbor Literacy Project", "Jan 2021", "Present")
    assert post["lines"] == W03_VOLUNTEER
    assert CASE["check"](parsed()) == []


def test_a_bullet_that_repeats_a_jobs_bullet_is_kept_in_both_places():
    resume = parsed()
    assert len(resume["experience"][0]["highlights"]) == 4
    assert len(resume["other_sections"][0]["entries"][0]["lines"]) == 4


def test_answers_in_looser_shapes_are_still_kept():
    answer = {"other_sections": [
        {"heading": "Awards:", "above_experience": "true", "entries": ["Founders Award, 2020", "  "]},
        {"heading": "Volunteer", "entries": [{"organisation": "Harbor Literacy Project", "bullets": ["- Chair the committee"]}, {}, 7]},
        {"heading": "", "entries": []},
        "not a section",
    ]}
    sections = resume_from_extraction(ExtractionContract.model_validate(answer).model_dump(), "").to_dict()["other_sections"]
    assert [(s["heading"], s["above_experience"], len(s["entries"])) for s in sections] == [("Awards", True, 1), ("Volunteer", False, 1)]
    assert sections[0]["entries"][0]["lines"] == ["Founders Award, 2020"]
    assert sections[1]["entries"][0]["lines"] == ["Chair the committee"]
    assert sections[1]["entries"][0]["organization"] == "Harbor Literacy Project"


def test_a_resume_parsed_before_this_existed_still_loads_and_one_with_only_such_a_section_is_not_empty():
    old = ResumeData(**{"personal_info": {"name": "Priya Raghunathan"}, "skills": ["Zendesk"]})
    assert old.other_sections == [] and old.to_dict()["other_sections"] == []
    only = resume_from_extraction({"other_sections": [{"heading": "Awards", "entries": [{"lines": ["Founders Award"]}]}]}, "")
    assert not is_empty(only)


# ------------------------------------------------------------- the check --

def test_a_faithful_parse_raises_no_flags_and_the_sections_are_checked_as_facts():
    report = check_fidelity(parsed(), TEXT, detail=True)
    assert report["ok"] is True, {k: report[k] for k in ("changed", "not_found", "misplaced", "missing")}
    fields = [item["field"] for item in report["items"]]
    assert "other_sections[0].heading" in fields and "other_sections[0].entries[0].lines[3]" in fields
    assert "other_sections[2].entries[0].start_date" in fields


def test_a_dropped_section_is_reported_line_by_line_even_when_the_jobs_say_the_same_things():
    """The case that got through: every word of the key achievements is also
    in the job bullets, so the old check called each line covered."""
    report = check_fidelity(parsed(without_other_sections()), TEXT)
    missing = [entry["text"] for entry in report["missing"]]
    for line in W03_ACHIEVEMENTS + W03_VOLUNTEER:
        assert line in missing, line
    assert "Support Leader of the Year, Midwest Customer Experience Association, 2022" in missing
    assert "Harbor Literacy Project | Jan 2021 - Present" in missing
    assert report["ok"] is False
    assert CASE["check"](parsed(without_other_sections())) != []


def test_one_dropped_bullet_of_a_kept_section_is_reported():
    answer = copy.deepcopy(CASE["faithful"])
    answer["other_sections"][0]["entries"][0]["lines"].pop(1)
    report = check_fidelity(parsed(answer), TEXT)
    assert [entry["text"] for entry in report["missing"]] == [W03_ACHIEVEMENTS[1]]


def test_a_line_that_is_not_on_the_page_is_reported_as_made_up():
    answer = copy.deepcopy(CASE["faithful"])
    answer["other_sections"][2]["entries"][0]["lines"].append("Mentored 14 new tutors through their first term")
    answer["other_sections"].append({"heading": "PUBLICATIONS", "entries": [{"lines": ["Support at Scale, 2021"]}]})
    report = check_fidelity(parsed(answer), TEXT)
    assert [e["field"] for e in report["not_found"]] == [
        "other_sections[2].entries[0].lines[2]", "other_sections[3].heading", "other_sections[3].entries[0].lines[0]"]


def test_a_volunteer_post_moved_into_the_jobs_is_caught_by_the_case_check():
    answer = without_other_sections()
    answer["experience"].append({"title": "Board Member", "company": "Harbor Literacy Project", "start_date": "Jan 2021",
                                 "end_date": "Present", "responsibilities": W03_VOLUNTEER})
    problems = CASE["check"](parsed(answer))
    assert any("work experience is" in p for p in problems)


@pytest.mark.parametrize("original, kept", [
    # A bullet wrapped over two lines is covered by the one bullet that holds both.
    ("- Managed 9 agents handling\n1,400 tickets a month", "Managed 9 agents handling 1,400 tickets a month"),
    # A date written another way still covers its line.
    ("Brightwater Apps 06/2014 - 02/2019", None),
])
def test_the_stricter_check_raises_no_false_alarm(original, kept):
    text = TEXT.replace("- Managed 9 agents handling 1,400 tickets a month", original) if kept else TEXT.replace(
        "Brightwater Apps | Dayton, OH | Jun 2014 - Feb 2019", original + "\nDayton, OH")
    resume = resume_from_extraction(ExtractionContract.model_validate(CASE["faithful"]).model_dump(), text).to_dict()
    report = check_fidelity(resume, text)
    assert report["missing"] == [], report["missing"]
