"""A project keeps its whole heading, its dates and its bullets; a section's
place on the page is read from the page; a certificate listed with the
degrees keeps its words in order. No AI and no database. Everyone here is
made up (evals/wording_cases).
"""
import copy

import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.extractors.structured_extractor import OUTPUT_SHAPE, create_extraction_prompt, extraction_schema
from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.result_builder import _stands_above_experience, resume_from_extraction
from evals.wording_cases import CASES, FILES, W04_PROJECT_BULLETS, W04_PROJECT_TEXT

CASE = next(case for case in CASES if case["id"] == "w04")
TEXT = (FILES / CASE["file"]).read_text(encoding="utf-8")


def parsed(answer=None, text=TEXT):
    return resume_from_extraction(ExtractionContract.model_validate(answer or CASE["faithful"]).model_dump(), text).to_dict()


# ---------------------------------------------------------------- projects --

def test_the_model_is_given_a_place_for_a_projects_dates_and_bullets():
    prompt = create_extraction_prompt("resume text")
    assert '"start_date": null, "end_date": null, "highlights": ["..."]}],' in OUTPUT_SHAPE
    assert '"name" is the whole heading line, including a role or label on it' in prompt
    assert "never run them into the description" in prompt
    assert set(extraction_schema()["$defs"]["ProjectAnswer"]["required"]) == {"name", "description", "start_date", "end_date", "highlights"}


def test_a_project_keeps_its_heading_dates_paragraph_and_bullets_apart():
    project = parsed()["projects"][0]
    assert project["name"] == "ShelfWatch - Open Price Tracker Independent Build"
    assert (project["start_date"], project["end_date"]) == ("2024", "Present")
    assert project["description"] == W04_PROJECT_TEXT and project["highlights"] == W04_PROJECT_BULLETS
    assert CASE["check"](parsed()) == []
    assert check_fidelity(parsed(), TEXT)["ok"] is True


def test_a_label_moved_from_the_heading_into_the_paragraph_fails_the_case_check():
    """The name cut short and the rest of the heading pushed on to the front
    of the description. Every word is still in the result, so the fidelity
    check may or may not see it; the case check always does."""
    answer = copy.deepcopy(CASE["faithful"])
    answer["projects"][0].update(name="ShelfWatch - Open Price Tracker", description="Independent Build " + W04_PROJECT_TEXT)
    problems = CASE["check"](parsed(answer))
    assert any("heading came out as" in problem for problem in problems)
    assert any("paragraph came out as" in problem for problem in problems)


def test_a_projects_dropped_dates_are_reported_though_only_the_year_is_unaccounted_for():
    answer = copy.deepcopy(CASE["faithful"])
    answer["projects"][0].update(start_date=None, end_date=None)
    report = check_fidelity(parsed(answer), TEXT)
    assert [entry["text"] for entry in report["missing"]] == ["ShelfWatch - Open Price Tracker Independent Build | 2024 - Present"]


def test_a_projects_dates_are_checked_like_a_jobs():
    answer = copy.deepcopy(CASE["faithful"])
    answer["projects"][0]["start_date"] = "2019"
    report = check_fidelity(parsed(answer), TEXT)
    assert [entry["field"] for entry in report["not_found"]] == ["projects[0].start_date"]


def test_bullets_run_into_the_paragraph_fail_the_case_check():
    answer = copy.deepcopy(CASE["faithful"])
    answer["projects"][0].update(description=W04_PROJECT_TEXT + " - " + " - ".join(W04_PROJECT_BULLETS), highlights=[])
    assert any("bullets came out as" in problem for problem in CASE["check"](parsed(answer)))


# --------------------------------------------------------------- placement --

def test_where_a_section_stands_is_read_from_the_page_not_taken_from_the_model():
    # The faithful answer for this case says "below" on purpose.
    assert CASE["faithful"]["other_sections"][0]["above_experience"] is False
    assert parsed()["other_sections"][0]["above_experience"] is True


@pytest.mark.parametrize("text, said, above", [
    ("SUMMARY\nx\n\nKEY ACHIEVEMENTS\n- a\n\nEXPERIENCE\njob\n", False, True),
    ("SUMMARY\nx\n\nProfessional Experience:\njob\n\nKey achievements\n- a\n", True, False),
    ("WORK HISTORY\njob\n\nKey Achievements:\n- a\n", True, False),
    # A heading that is not a line of its own, or no experience heading: the model's answer stands.
    ("Name\njob one\njob two\nKEY ACHIEVEMENTS\n- a\n", True, True),
    ("EXPERIENCE\njob\n", False, False),
    ("", True, True),
])
def test_placement_from_the_page(text, said, above):
    assert _stands_above_experience("Key Achievements", text, said) is above


def test_a_word_in_a_sentence_is_not_taken_for_the_heading():
    text = "SUMMARY\nMy key achievements are below.\n\nEXPERIENCE\njob\n\nKEY ACHIEVEMENTS\n- a\n"
    assert _stands_above_experience("Key Achievements", text, True) is False


# --------------------------------------------------------------- education --

def test_the_model_is_told_to_keep_a_course_or_certificate_name_whole():
    prompt = create_extraction_prompt("resume text")
    assert 'goes whole, in the order written, in "degree", with "field_of_study" null' in prompt


def test_a_certificate_split_and_turned_round_fails_the_case_check():
    answer = copy.deepcopy(CASE["faithful"])
    answer["education"][1].update(degree="Professional Certificate", field_of_study="Retail Analytics")
    assert any("is not whole in one field" in problem for problem in CASE["check"](parsed(answer)))
