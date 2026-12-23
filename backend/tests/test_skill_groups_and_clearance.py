"""Wording the parser must carry through: the resume's own headings over its
skills, the words that say when a clearance was held, and one value in one
field. No AI and no database. Everyone here is made up (evals/wording_cases).
"""
import copy

import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.extractors.structured_extractor import OUTPUT_SHAPE, create_extraction_prompt, extraction_schema
from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.models.resume_schema import Skill
from backend.utils.resume_parsing.result_builder import resume_from_extraction
from evals.wording_cases import CASES, FILES

BY_ID = {case["id"]: case for case in CASES}


def text_of(case):
    return (FILES / case["file"]).read_text(encoding="utf-8")


def parsed(case, answer=None):
    return resume_from_extraction(ExtractionContract.model_validate(answer or case["faithful"]).model_dump(), text_of(case)).to_dict()


# ------------------------------------------------------------ the cases --

@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_the_made_up_cases_follow_the_rules_for_made_up_people(case):
    text = text_of(case)
    assert "@example.com" in text and "555-01" in text and "-example" in text


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_a_faithful_answer_passes_its_checks_and_raises_no_flags(case):
    resume = parsed(case)
    assert case["check"](resume) == []
    report = check_fidelity(resume, text_of(case))
    assert report["changed"] == [] and report["not_found"] == [] and report["missing"] == [], report
    assert report["ok"] is True


# ------------------------------------------------------- skill headings --

def test_the_model_is_asked_for_the_resumes_own_heading_and_given_a_place_for_it():
    prompt = create_extraction_prompt("resume text")
    assert '"group": null' in OUTPUT_SHAPE
    assert 'copy that label, without the colon, into "group"' in prompt
    assert "Never make up a label." in prompt
    skill = extraction_schema()["$defs"]["SkillAnswer"]
    assert set(skill["required"]) == {"name", "group"}


def test_a_heading_reaches_the_result_as_written_and_none_is_supplied_when_absent():
    resume = parsed(BY_ID["w01"])
    assert [(s["name"], s["group"]) for s in resume["skills"][:5]] == [
        ("Shift Planning", "Operations"), ("Lean Process Improvement", "Operations"), ("Dock Scheduling", "Operations"),
        ("Carrier Management", "Operations"), ("Manhattan WMS", "Systems"),
    ]
    assert {s["group"] for s in parsed(BY_ID["w02"])["skills"]} == {None}
    # A heading copied with its colon is the same heading. Old answers, and
    # skills given as plain strings, have no heading and still load.
    built = resume_from_extraction({"skills": [{"name": "Excel", "group": "Systems:"}, {"name": "SQL"}, "Python"]}, "").to_dict()
    assert [(s["name"], s["group"]) for s in built["skills"]] == [("Excel", "Systems"), ("SQL", None), ("Python", None)]
    assert Skill(name="Excel").group is None and Skill(name="Excel").category is not None


def test_a_heading_the_result_dropped_is_reported_as_missing():
    case = BY_ID["w01"]
    answer = copy.deepcopy(case["faithful"])
    for skill in answer["skills"]:
        skill["group"] = None
    report = check_fidelity(parsed(case, answer), text_of(case))
    assert [m["text"] for m in report["missing"]] == ["Operations:", "Systems:", "People:"]
    assert all(m["note"] == "a heading the resume puts over a group of skills" for m in report["missing"])
    assert report["ok"] is False
    assert case["check"](parsed(case, answer)) != []


def test_a_heading_that_is_not_on_the_page_is_reported_as_made_up():
    case = BY_ID["w02"]
    answer = copy.deepcopy(case["faithful"])
    for skill in answer["skills"]:
        skill["group"] = "Programming Languages"
    report = check_fidelity(parsed(case, answer), text_of(case))
    assert [(e["field"], e["value"]) for e in report["not_found"]] == [("skills.group[0]", "Programming Languages")]
    assert case["check"](parsed(case, answer)) != []


def test_a_line_that_only_looks_labelled_is_not_taken_for_a_skill_heading():
    text = "Dana Okafor\n\nEXPERIENCE\nAnalyst\nNorthfield Logistics | 2019 - 2022\nSupervisor: J. Smith, may contact\n\nSKILLS\nSkills: Excel, SQL, Tableau\nLanguages: English, Spanish\n"
    answer = {
        "personal_info": {"name": "Dana Okafor"},
        "experience": [{"title": "Analyst", "company": "Northfield Logistics", "start_date": "2019", "end_date": "2022",
                        "responsibilities": ["Supervisor: J. Smith, may contact"]}],
        "skills": [{"name": "Excel"}, {"name": "SQL"}, {"name": "Tableau"}],
        "languages": [{"name": "English"}, {"name": "Spanish"}],
    }
    report = check_fidelity(resume_from_extraction(answer, text).to_dict(), text)
    assert report["missing"] == [] and report["ok"] is True


# ------------------------------------------------------------ clearance --

def test_the_model_is_told_to_keep_a_clearances_own_words():
    prompt = create_extraction_prompt("resume text")
    assert "Copy a clearance together with the resume's own words about whether or when it is held" in prompt
    assert "do not cut it down to the level alone" in prompt


@pytest.mark.parametrize("original, cut, flagged", [
    ("held a Secret security clearance during service", "Secret", True),
    ("Secret clearance (inactive)", "Secret", True),
    ("Previously held TS/SCI", "TS/SCI", True),
    ("Top Secret clearance, expired 2019", "Top Secret", True),
    ("Active Secret clearance", "Secret", False),
    ("Clearance: Secret", "Secret", False),
    ("TS/SCI, current, last investigated 2023", "TS/SCI", False),
])
def test_a_clearance_cut_down_to_its_level_is_flagged_when_the_words_cut_limit_it(original, cut, flagged):
    text = f"Pat Lindqvist\n\nMILITARY SERVICE\nArmy Reserve, Staff Sergeant\n{original}\n"
    answer = {"personal_info": {"name": "Pat Lindqvist"},
              "military": [{"branch": "Army Reserve", "rank": "Staff Sergeant", "clearances": [cut]}]}
    report = check_fidelity(resume_from_extraction(answer, text).to_dict(), text)
    changed = [(e["field"], e["value"]) for e in report["changed"]]
    assert changed == ([("military[0].clearances[0]", cut)] if flagged else [])
    if flagged:
        assert cut.lower() in report["changed"][0]["closest"].lower()
        assert report["ok"] is False


def test_a_clearance_kept_in_full_is_not_flagged():
    text = "Pat Lindqvist\n\nMILITARY SERVICE\nArmy Reserve, Staff Sergeant\nheld a Secret security clearance during service\n"
    answer = {"personal_info": {"name": "Pat Lindqvist"},
              "military": [{"branch": "Army Reserve", "rank": "Staff Sergeant",
                            "clearances": ["held a Secret security clearance during service"]}]}
    report = check_fidelity(resume_from_extraction(answer, text).to_dict(), text)
    assert report["changed"] == [] and report["ok"] is True


def test_words_about_something_else_in_the_next_sentence_do_not_count():
    text = "Pat Lindqvist\n\nSUMMARY\nSecret clearance. Held three posts during a ten-year career.\n"
    answer = {"personal_info": {"name": "Pat Lindqvist", "summary": "Secret clearance. Held three posts during a ten-year career."},
              "military": [{"clearances": ["Secret"]}]}
    assert check_fidelity(resume_from_extraction(answer, text).to_dict(), text)["changed"] == []


# -------------------------------------------------- one value, one field --

def test_the_model_is_told_not_to_put_the_same_text_in_two_fields():
    prompt = create_extraction_prompt("resume text")
    assert "Do not put the same text in two fields of one entry." in prompt
    assert prompt.rstrip().endswith("with every key from OUTPUT SHAPE filled in from the resume text.")
    assert "14. Return one JSON object and nothing else." in prompt


def test_the_checks_notice_a_course_or_a_rank_given_twice():
    case = BY_ID["w01"]
    answer = copy.deepcopy(case["faithful"])
    answer["education"][1]["field_of_study"] = "Supply Chain Analytics"
    answer["military"][0]["title"] = answer["military"][0]["rank"]
    problems = case["check"](parsed(case, answer))
    assert any("education" in p for p in problems) and any("military" in p for p in problems)
