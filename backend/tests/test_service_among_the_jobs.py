"""A military job the resume lists among its jobs stays among them.

The model is told that a military job with its own title, dates and duties
is an entry in "experience". Now and then it files one under "military"
instead, and the job leaves the work history. The result builder puts it
back, in the place the page gives it, and only when every line of it stands
under the heading over the jobs. No AI and no database. Everyone here is
made up.
"""
import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.fidelity import check_fidelity, military_jobs_among_the_jobs
from backend.utils.resume_parsing.result_builder import resume_from_extraction
from evals.corpus import layout
from evals.corpus.personas import PERSONAS
from evals.run_corpus_eval import perfect_answer

ARMY = ["Moved fuel and ammunition in convoys of up to thirty vehicles",
        "Kept a fleet of nine trucks at ninety five percent readiness"]
LEAD = ["Runs a dock of eleven loaders across two shifts"]
CLERK = ["Counted stock on four aisles every night and logged the shortfalls"]


def page(order=("lead", "army", "clerk"), heading=""):
    blocks = {
        "lead": ["Warehouse Lead | Brazos Freight | Temple, TX | 2019 - Present", *[f"- {b}" for b in LEAD]],
        "army": ([heading] if heading else []) + ["Motor Transport Operator | United States Army | Fort Cavazos, TX | 2013 - 2019",
                                                  *[f"- {b}" for b in ARMY]],
        "clerk": ["Stock Clerk | Leon Valley Grocers | Killeen, TX | 2011 - 2013", *[f"- {b}" for b in CLERK]],
    }
    out = ["Desmond Achterberg", "Killeen, TX | desmond.achterberg@mailbox.test", "", "EXPERIENCE"]
    for name in order:
        out += blocks[name] + [""]
    out += ["EDUCATION", "Associate of Applied Science, Logistics", "Central Texas College, 2011"]
    return "\n".join(out) + "\n"


def answer(**service):
    army = {"title": "Motor Transport Operator", "branch": "United States Army", "location": "Fort Cavazos, TX",
            "start_date": "2013", "end_date": "2019", "responsibilities": list(ARMY), **service}
    return {
        "personal_info": {"name": "Desmond Achterberg", "email": "desmond.achterberg@mailbox.test", "location": "Killeen, TX"},
        "experience": [
            {"title": "Warehouse Lead", "company": "Brazos Freight", "location": "Temple, TX", "start_date": "2019",
             "end_date": "Present", "responsibilities": list(LEAD)},
            {"title": "Stock Clerk", "company": "Leon Valley Grocers", "location": "Killeen, TX", "start_date": "2011",
             "end_date": "2013", "responsibilities": list(CLERK)},
        ],
        "education": [{"institution": "Central Texas College", "degree": "Associate of Applied Science",
                       "field_of_study": "Logistics", "end_date": "2011"}],
        "military": [army],
    }


def built(said, text):
    return resume_from_extraction(ExtractionContract.model_validate(said).model_dump(), text).to_dict()


def titles(resume):
    return [job["title"] for job in resume["experience"]]


def test_a_military_job_between_two_jobs_goes_back_between_them():
    text = page()
    resume = built(answer(), text)
    assert titles(resume) == ["Warehouse Lead", "Motor Transport Operator", "Stock Clerk"]
    job = resume["experience"][1]
    assert job["company"] == "United States Army" and job["location"] == "Fort Cavazos, TX"
    assert (job["start_date"], job["end_date"]) == ("2013", "2019") and job["highlights"] == ARMY
    assert resume["military"] == []
    report = check_fidelity(resume, text)
    assert report["ok"] is True and report["under_wrong_heading"] == [], report


@pytest.mark.parametrize("order, expected", [
    (("army", "lead", "clerk"), ["Motor Transport Operator", "Warehouse Lead", "Stock Clerk"]),
    (("lead", "clerk", "army"), ["Warehouse Lead", "Stock Clerk", "Motor Transport Operator"]),
])
def test_it_goes_where_the_page_has_it(order, expected):
    assert titles(built(answer(), page(order))) == expected


def test_service_under_a_heading_of_its_own_stays_where_the_model_put_it():
    text = page(("lead", "clerk", "army"), heading="MILITARY SERVICE")
    resume = built(answer(), text)
    assert titles(resume) == ["Warehouse Lead", "Stock Clerk"]
    assert [m["title"] for m in resume["military"]] == ["Motor Transport Operator"]
    assert military_jobs_among_the_jobs(text, answer()["military"], answer()["experience"]) == []


def test_what_is_not_part_of_the_job_stays_under_military_service():
    said = answer(rank="Sergeant", clearances=["Secret clearance, inactive"], awards=["Army Commendation Medal"])
    resume = built(said, page() + "Sergeant. Secret clearance, inactive. Army Commendation Medal.\n")
    assert titles(resume) == ["Warehouse Lead", "Motor Transport Operator", "Stock Clerk"]
    assert len(resume["military"]) == 1
    left = resume["military"][0]
    assert left["branch"] == "United States Army" and left["rank"] == "Sergeant"
    assert left["clearances"] == ["Secret clearance, inactive"] and left["awards"] == ["Army Commendation Medal"]
    assert not left["title"] and not left["responsibilities"] and not left["start_date"]


def test_a_rank_that_heads_the_job_is_its_title_and_is_not_printed_twice():
    said = answer(title=None, rank="Motor Transport Operator")
    resume = built(said, page())
    assert titles(resume) == ["Warehouse Lead", "Motor Transport Operator", "Stock Clerk"]
    assert resume["military"] == []


def test_service_details_with_no_duties_are_not_a_job():
    said = answer(responsibilities=[], rank="Sergeant")
    resume = built(said, page())
    assert titles(resume) == ["Warehouse Lead", "Stock Clerk"]
    assert len(resume["military"]) == 1


def test_an_entry_whose_duties_are_not_on_the_page_is_left_alone():
    said = answer(responsibilities=["Led convoys across three provinces for a year"])
    resume = built(said, page())
    assert titles(resume) == ["Warehouse Lead", "Stock Clerk"] and len(resume["military"]) == 1


def test_two_military_jobs_each_go_to_their_own_place():
    text = page(("lead", "army", "clerk")).replace(
        "EDUCATION", "Rifleman | United States Marine Corps | 2008 - 2011\n- Stood watch at the main gate on a rotating shift\n\nEDUCATION")
    said = answer()
    said["military"].append({"title": "Rifleman", "branch": "United States Marine Corps", "start_date": "2008", "end_date": "2011",
                             "responsibilities": ["Stood watch at the main gate on a rotating shift"]})
    resume = built(said, text)
    assert titles(resume) == ["Warehouse Lead", "Motor Transport Operator", "Stock Clerk", "Rifleman"]
    assert resume["military"] == []


def test_a_resume_with_no_text_or_no_military_entry_is_built_as_before():
    said = answer()
    assert titles(built(said, "")) == ["Warehouse Lead", "Stock Clerk"]
    said["military"] = []
    assert titles(built(said, page())) == ["Warehouse Lead", "Stock Clerk"]


@pytest.mark.parametrize("persona", PERSONAS, ids=[p["id"] for p in PERSONAS])
def test_the_made_up_people_are_built_as_before(persona):
    """A correct answer keeps service details under military and jobs under
    experience, so there is nothing to move."""
    text = layout.canonical_text(persona)
    said = perfect_answer(persona)
    assert military_jobs_among_the_jobs(text, said["military"], said["experience"]) == []
    resume = resume_from_extraction(said, text).to_dict()
    assert len(resume["experience"]) == len(said["experience"]) and len(resume["military"]) == len(said["military"])
