"""The fidelity check: a parsed resume compared with the text it came from."""
import copy

import pytest

from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.result_builder import resume_from_extraction
from evals.corpus import layout
from evals.corpus.personas import BY_ID, PERSONAS
from evals.run_corpus_eval import perfect_answer


def _parsed(persona):
    text = layout.canonical_text(persona)
    return resume_from_extraction(perfect_answer(persona), text).to_dict(), text


def _fields(entries):
    return [e["field"] for e in entries]


@pytest.mark.parametrize("persona", PERSONAS, ids=[p["id"] for p in PERSONAS])
def test_a_faithful_parse_raises_no_flags(persona):
    resume, text = _parsed(persona)
    report = check_fidelity(resume, text)
    assert report["changed"] == []
    assert report["not_found"] == []
    assert report["missing"] == []
    assert report["skills_not_found"] == []
    assert report["ok"] is True
    assert report["verbatim"] == report["checked"] > 0


def test_an_invented_employer_is_not_found():
    resume, text = _parsed(BY_ID["c01"])
    resume["experience"][0]["company"] = "Tech Corp"
    report = check_fidelity(resume, text)
    assert _fields(report["not_found"]) == ["experience[0].company"]
    assert report["not_found"][0]["label"].startswith("Employer")
    assert report["ok"] is False


def test_an_invented_bullet_is_not_found_and_an_invented_job_is_flagged_whole():
    resume, text = _parsed(BY_ID["c07"])
    resume["experience"][0]["highlights"].append("Increased revenue by 40% through strategic initiatives")
    resume["experience"].append({"title": "Regional Director", "company": "Globex", "start_date": "2010",
                                 "end_date": "2012", "highlights": ["Managed a portfolio of key accounts"]})
    flagged = set(_fields(check_fidelity(resume, text)["not_found"]))
    assert "experience[0].highlights[5]" in flagged
    assert {"experience[1].title", "experience[1].company", "experience[1].start_date",
            "experience[1].end_date", "experience[1].highlights[0]"} <= flagged


def test_a_reworded_bullet_is_changed_and_shows_the_original_wording():
    resume, text = _parsed(BY_ID["c01"])
    original = resume["experience"][0]["highlights"][0]
    assert original.startswith("Led a team of 6 engineers")
    resume["experience"][0]["highlights"][0] = original.replace("Led a team of 6 engineers", "Led team of six engineers")
    report = check_fidelity(resume, text)
    assert _fields(report["changed"]) == ["experience[0].highlights[0]"]
    assert report["changed"][0]["closest"].startswith("Led a team of 6 engineers")
    assert report["not_found"] == []


def test_a_respelled_employer_is_changed():
    resume, text = _parsed(BY_ID["c01"])
    resume["experience"][0]["company"] = "Bright Path Logistics"
    report = check_fidelity(resume, text)
    assert _fields(report["changed"]) == ["experience[0].company"]
    assert report["changed"][0]["closest"] == "BrightPath Logistics"


def test_a_dropped_bullet_is_a_missing_line():
    resume, text = _parsed(BY_ID["c01"])
    dropped = resume["experience"][1]["highlights"].pop(0)
    report = check_fidelity(resume, text)
    assert [m["text"] for m in report["missing"]] == [dropped]
    assert report["changed"] == [] and report["not_found"] == []


def test_a_dropped_job_reports_its_bullets_as_missing():
    resume, text = _parsed(BY_ID["c01"])
    job = resume["experience"].pop(2)
    missing = " ".join(m["text"] for m in check_fidelity(resume, text)["missing"])
    for bullet in job["highlights"]:
        assert bullet in missing


def test_dropped_certifications_and_projects_are_missing_lines():
    resume, text = _parsed(BY_ID["c01"])
    resume["certifications"] = []
    resume["projects"] = []
    missing = " ".join(m["text"] for m in check_fidelity(resume, text)["missing"])
    assert "AWS Certified Solutions Architect" in missing
    assert "OpenRoute Visualizer" in missing


def test_a_reformatted_date_is_the_same_date():
    resume, text = _parsed(BY_ID["c01"])  # the page says "Jun 2021"
    assert "Jun 2021" in text
    for same in ("2021-06", "06/2021", "June 2021", "Jun. 2021"):
        trial = copy.deepcopy(resume)
        trial["experience"][0]["start_date"] = same
        report = check_fidelity(trial, text)
        assert report["changed"] == [] and report["not_found"] == [] and report["missing"] == [], same


def test_a_wrong_or_invented_date_is_flagged():
    resume, text = _parsed(BY_ID["c01"])
    resume["experience"][0]["start_date"] = "Jun 2012"     # a year the page never mentions
    resume["experience"][1]["start_date"] = "Mar 2018"     # right year, wrong month
    report = check_fidelity(resume, text)
    assert _fields(report["not_found"]) == ["experience[0].start_date"]
    assert _fields(report["changed"]) == ["experience[1].start_date"]


def test_dates_swapped_between_two_jobs_are_misplaced():
    """Every date here is on the page. They are beside the wrong jobs."""
    resume, text = _parsed(BY_ID["c09"])  # seven contracts, seven date ranges
    first, last = resume["experience"][0], resume["experience"][6]
    first["start_date"], last["start_date"] = last["start_date"], first["start_date"]
    first["end_date"], last["end_date"] = last["end_date"], first["end_date"]
    report = check_fidelity(resume, text)
    assert set(_fields(report["misplaced"])) == {
        "experience[0].start_date", "experience[0].end_date",
        "experience[6].start_date", "experience[6].end_date"}
    assert report["not_found"] == [] and report["changed"] == []
    assert report["ok"] is False


def test_the_gap_between_two_date_ranges_is_not_read_as_a_date():
    """ "10/2018 - 12/2019" contains "2018 - 12". A local model once gave a
    job the end date 12/2018, and the check accepted it."""
    resume, text = _parsed(BY_ID["c09"])
    assert "10/2018 - 12/2019" in text
    job = resume["experience"][6]
    assert (job["start_date"], job["end_date"]) == ("05/2016", "09/2018")
    job["end_date"] = "12/2018"
    report = check_fidelity(resume, text)
    assert _fields(report["changed"]) == ["experience[6].end_date"]


def test_a_month_added_to_a_year_only_resume_is_flagged():
    resume, text = _parsed(BY_ID["c03"])  # this persona gives years only
    resume["experience"][0]["start_date"] = "January 2021"
    report = check_fidelity(resume, text)
    assert _fields(report["changed"]) == ["experience[0].start_date"]


def test_present_needs_the_page_to_say_so():
    resume, text = _parsed(BY_ID["c01"])
    assert check_fidelity(resume, text)["ok"]
    report = check_fidelity(resume, text.replace("Present", "Dec 2024"))
    assert "experience[0].end_date" in _fields(report["not_found"])


def test_wrapped_lines_and_table_rows_do_not_matter():
    resume, text = _parsed(BY_ID["c01"])
    wrapped = text.replace("rebuilding the dispatch platform", "rebuilding the\ndispatch platform")
    wrapped = "Dates | Position\nCertification | Issued by | Year\n" + wrapped
    assert check_fidelity(resume, wrapped)["ok"] is True


def test_contact_details_are_compared_as_contact_details():
    resume, text = _parsed(BY_ID["c01"])
    info = resume["personal_info"]
    info["phone"] = "512.555.0114"                     # same number, other punctuation
    info["linkedin"] = "https://www.linkedin.com/in/priya-raman-example/"
    assert check_fidelity(resume, text)["ok"] is True
    info["phone"] = "(512) 555-0199"
    info["email"] = "priya.raman@examp1e.com"
    assert set(_fields(check_fidelity(resume, text)["not_found"])) == {"personal_info.phone", "personal_info.email"}


def test_skills_are_reported_apart_from_facts():
    resume, text = _parsed(BY_ID["c07"])
    resume["skills"].append({"name": "Leadership"})
    report = check_fidelity(resume, text)
    assert report["skills_not_found"] == ["Leadership"]
    assert report["not_found"] == []


def test_detail_lists_every_value_with_a_status():
    resume, text = _parsed(BY_ID["c07"])
    report = check_fidelity(resume, text, detail=True)
    assert {i["status"] for i in report["items"]} == {"ok"}
    assert any(i["kind"] == "bullet" for i in report["items"])


def test_empty_inputs_do_not_raise():
    assert check_fidelity({}, "")["checked"] == 0
    assert check_fidelity({"experience": [{"title": "Nurse"}]}, "")["not_found"][0]["field"] == "experience[0].title"
