"""Signs of a fault that the result carries in itself, each seen on a real
resume with nothing to say so: the same job twice, an employer or an issuer
made of words of its own line, jobs with no dates among dated ones, a job
that began "since" a date printed with the date alone, a name printed as
separate letters, and a school given to an entry that names none. No AI and
no database. Everyone here is made up.
"""
import copy

import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.models.resume_schema import PersonalInfo
from backend.utils.resume_parsing.result_builder import resume_from_extraction
from evals.corpus import layout
from evals.corpus.personas import PERSONAS
from evals.run_corpus_eval import perfect_answer

SIGNS = ("printed_twice", "made_from_own_words", "undated_jobs", "open_ended_dates", "letters_spaced_out")

HEAD = ["Dana Whitcombe", "Madison, WI | dana.whitcombe@mailbox.test", ""]
JOBS = [
    ("Plant Scheduler", "Yahara Bottling", "Mar 2021", "Present", ["Plans three filling lines a week ahead from the order book"]),
    ("Line Supervisor", "Yahara Bottling", "Jun 2017", "Feb 2021", ["Ran the second shift on the glass line with fourteen operators"]),
    ("Machine Operator", "Monona Plastics", "Jan 2014", "May 2017", ["Set up and ran two injection presses on rotating shifts"]),
]


def page(jobs=JOBS, after=()):
    out = list(HEAD) + ["EXPERIENCE"]
    for title, company, start, end, bullets in jobs:
        out.append(f"{title} | {company} | {start} - {end}")
        out += [f"- {b}" for b in bullets] + [""]
    return "\n".join(out + list(after)) + "\n"


def answer(jobs=JOBS, **more):
    return {
        "personal_info": {"name": "Dana Whitcombe", "email": "dana.whitcombe@mailbox.test", "location": "Madison, WI"},
        "experience": [{"title": t, "company": c, "start_date": s, "end_date": e, "responsibilities": list(b)}
                       for t, c, s, e, b in jobs],
        **more,
    }


def built(said, text):
    return resume_from_extraction(ExtractionContract.model_validate(said).model_dump(), text).to_dict()


def report_of(said, text):
    return check_fidelity(built(said, text), text)


def test_a_faithful_result_shows_none_of_the_signs():
    report = report_of(answer(), page())
    assert report["ok"] is True, report
    assert {key: report[key] for key in SIGNS} == {key: [] for key in SIGNS}


@pytest.mark.parametrize("persona", PERSONAS, ids=[p["id"] for p in PERSONAS])
def test_the_made_up_people_show_none_of_the_signs(persona):
    text = layout.canonical_text(persona)
    report = check_fidelity(resume_from_extraction(perfect_answer(persona), text).to_dict(), text)
    assert {key: report[key] for key in SIGNS} == {key: [] for key in SIGNS}


# ------------------------------------------------------------ the same job twice --

def test_a_job_printed_twice_is_reported_once_with_both_places():
    said = answer()
    said["experience"].insert(2, copy.deepcopy(said["experience"][1]))
    report = report_of(said, page())
    assert report["printed_twice"] == [{"label": "Line Supervisor at Yahara Bottling", "fields": ["experience[1]", "experience[2]"]}]
    assert report["ok"] is False


def test_a_job_the_resume_itself_writes_twice_is_left_alone():
    jobs = [JOBS[0], JOBS[1], JOBS[1], JOBS[2]]
    assert report_of(answer(jobs), page(jobs))["printed_twice"] == []


def test_two_spells_in_the_same_post_with_different_bullets_are_two_jobs():
    said = answer()
    again = copy.deepcopy(said["experience"][1])
    again["responsibilities"] = ["Covered the first shift for a quarter while a second supervisor was hired"]
    said["experience"].insert(2, again)
    assert report_of(said, page())["printed_twice"] == []


# ------------------------------------------ made of words of its own title or name --

ROLES = """EXPERIENCE
Yahara Bottling | Madison, WI | Jun 2017 - Present
Scheduling Lead, Glass Line
- Plans three filling lines a week ahead from the order book
Shift Supervisor, Can Line
- Ran the second shift on the can line with fourteen operators

Machine Operator | Monona Plastics | Jan 2014 - May 2017
- Set up and ran two injection presses on rotating shifts
"""


def roles(invented=True):
    return {
        "personal_info": {"name": "Dana Whitcombe", "email": "dana.whitcombe@mailbox.test", "location": "Madison, WI"},
        "experience": [
            {"title": "Scheduling Lead, Glass Line", "company": "Glass Line" if invented else "Yahara Bottling",
             "start_date": None if invented else "Jun 2017", "end_date": None if invented else "Present",
             "responsibilities": ["Plans three filling lines a week ahead from the order book"]},
            {"title": "Shift Supervisor, Can Line", "company": "Can Line" if invented else "Yahara Bottling",
             "start_date": None if invented else "Jun 2017", "end_date": None if invented else "Present",
             "responsibilities": ["Ran the second shift on the can line with fourteen operators"]},
            {"title": "Machine Operator", "company": "Monona Plastics", "start_date": "Jan 2014", "end_date": "May 2017",
             "responsibilities": ["Set up and ran two injection presses on rotating shifts"]},
        ],
    }


def test_an_employer_lifted_from_the_roles_own_title_is_reported():
    text = "\n".join(HEAD) + "\n" + ROLES
    report = report_of(roles(), text)
    assert [(e["label"], e["value"], e["from"], e["field"]) for e in report["made_from_own_words"]] == [
        ("Employer", "Glass Line", "Scheduling Lead, Glass Line", "experience[0].company"),
        ("Employer", "Can Line", "Shift Supervisor, Can Line", "experience[1].company")]
    assert report["made_from_own_words"][0]["line"] == "Scheduling Lead, Glass Line"
    assert report["ok"] is False


def test_an_employer_the_page_also_writes_on_its_own_beside_the_title_is_not():
    text = page([("Yahara Bottling Scheduler", "Yahara Bottling", "Mar 2021", "Present", JOBS[0][4]), JOBS[2]])
    said = answer([("Yahara Bottling Scheduler", "Yahara Bottling", "Mar 2021", "Present", JOBS[0][4]), JOBS[2]])
    assert report_of(said, text)["made_from_own_words"] == []


CERTS = ["CERTIFICATIONS", "Lakeshore Certified Production Planner, 2019", "Lakeshore Certified Quality Auditor, 2021",
         "Forklift Operator Licence, Dane County Safety Council, 2016"]


def test_an_issuer_made_from_the_certificates_own_name_is_reported_for_each():
    said = answer(certifications=[
        {"name": "Lakeshore Certified Production Planner", "issuer": "Lakeshore", "date": "2019"},
        {"name": "Lakeshore Certified Quality Auditor", "issuer": "Lakeshore", "date": "2021"},
        {"name": "Forklift Operator Licence", "issuer": "Dane County Safety Council", "date": "2016"}])
    report = report_of(said, page(after=CERTS))
    assert [(e["label"], e["value"], e["where"]) for e in report["made_from_own_words"]] == [
        ("Certification issuer", "Lakeshore", "Lakeshore Certified Production Planner"),
        ("Certification issuer", "Lakeshore", "Lakeshore Certified Quality Auditor")]


def test_an_issuer_the_page_names_beside_the_certificate_is_not():
    lines = ["CERTIFICATIONS", "Lakeshore Certified Production Planner, Lakeshore, 2019"]
    said = answer(certifications=[{"name": "Lakeshore Certified Production Planner", "issuer": "Lakeshore", "date": "2019"}])
    assert report_of(said, page(after=lines))["made_from_own_words"] == []


# ----------------------------------------------------- no dates among dated jobs --

def test_roles_printed_with_no_dates_among_dated_jobs_are_one_thing_to_look_at():
    text = "\n".join(HEAD) + "\n" + ROLES
    said = roles()
    said["experience"].append({"title": "Packer", "company": "Monona Plastics", "start_date": "2012", "end_date": "2013",
                               "responsibilities": []})
    report = report_of(said, text + "Packer | Monona Plastics | 2012 - 2013\n")
    assert report["undated_jobs"] == [{"count": 2, "fields": ["experience[0]", "experience[1]"],
                                       "where": ["Scheduling Lead, Glass Line at Glass Line", "Shift Supervisor, Can Line at Can Line"]}]


def test_a_resume_that_dates_none_of_its_jobs_or_only_one_is_left_alone():
    said = answer()
    for job in said["experience"]:
        job["start_date"] = job["end_date"] = None
    assert report_of(said, page())["undated_jobs"] == []
    said["experience"][0]["start_date"], said["experience"][0]["end_date"] = "Mar 2021", "Present"
    assert report_of(said, page())["undated_jobs"] == []


# ------------------------------------------------------- a date that goes on --

@pytest.mark.parametrize("written, given", [
    ("since March 2021", "March 2021"), ("Since Mar 2021", "Mar 2021"), ("from Mar-2021", "2021"),
    ("March 2021 onwards", "March 2021"), ("03/2021 -", "03/2021"), ("starting 2021", "2021"),
])
def test_a_job_that_began_since_a_date_and_is_printed_with_the_date_alone_is_reported(written, given):
    text = page().replace("Plant Scheduler | Yahara Bottling | Mar 2021 - Present", f"Plant Scheduler | Yahara Bottling | {written}")
    said = answer()
    said["experience"][0]["start_date"], said["experience"][0]["end_date"] = None, given
    report = report_of(said, text)
    assert [(e["field"], e["value"]) for e in report["open_ended_dates"]] == [("experience[0]", given)]
    assert report["open_ended_dates"][0]["found"] == f"Plant Scheduler | Yahara Bottling | {written}"
    assert report["open_ended_dates"][0]["label"] == "Plant Scheduler at Yahara Bottling"


@pytest.mark.parametrize("written", ["March 2021", "March 2021 - Present", "from March 2021 to June 2021", "Graduated to this post in March 2021"])
def test_a_single_date_the_page_does_not_leave_open_is_left_alone(written):
    text = page().replace("Plant Scheduler | Yahara Bottling | Mar 2021 - Present", f"Plant Scheduler | Yahara Bottling | {written}")
    said = answer()
    said["experience"][0]["start_date"], said["experience"][0]["end_date"] = None, "March 2021"
    assert report_of(said, text)["open_ended_dates"] == []


def test_a_job_with_both_its_dates_is_not_asked_about():
    text = page().replace("Mar 2021 - Present", "since March 2021 - Present")
    assert report_of(answer(), text)["open_ended_dates"] == []


# "Present" printed for a job the page says began, and gives no end for, is
# what the page means. Longer jobs, so that the first job's own "Present"
# stands well away from the third job's heading.
LONGER = [
    ("Plant Scheduler", "Yahara Bottling", "Mar 2021", "Present", [
        "Plans three filling lines a week ahead from the order book",
        "Keeps the changeover board for the glass and can lines right on every shift",
        "Chairs the Monday meeting with purchasing, the warehouse and both shift managers"]),
    ("Line Supervisor", "Yahara Bottling", "Jun 2017", "Feb 2021", [
        "Ran the second shift on the glass line with fourteen operators",
        "Cut the time of a label change from forty minutes to twenty five"]),
    ("Machine Operator", "Monona Plastics", "Jan 2014", "May 2017", ["Set up and ran two injection presses on rotating shifts"]),
]


def third_job_held(written):
    """The third job headed as ``written``, and a result that dates it
    January 2014 to Present."""
    text = page(LONGER).replace("Machine Operator | Monona Plastics | Jan 2014 - May 2017", f"Machine Operator | Monona Plastics | {written}")
    said = answer(LONGER)
    said["experience"][2]["start_date"], said["experience"][2]["end_date"] = "Jan 2014", "Present"
    return report_of(said, text)


@pytest.mark.parametrize("written", ["since Jan 2014", "Jan 2014 onwards", "from January 2014"])
def test_present_beside_a_job_the_page_says_began_is_not_a_date_beside_the_wrong_job(written):
    report = third_job_held(written)
    assert report["misplaced"] == [] and report["not_found"] == [] and report["open_ended_dates"] == []


@pytest.mark.parametrize("written", ["Jan 2014 - May 2017", "Jan 2014"])
def test_present_beside_a_job_the_page_gives_an_end_or_no_open_start_is_still_asked_about(written):
    assert [entry["field"] for entry in third_job_held(written)["misplaced"]] == ["experience[2].end_date"]


def test_present_for_a_job_that_began_is_as_written_on_a_page_with_no_word_for_now():
    said = answer()
    said["experience"][0]["start_date"], said["experience"][0]["end_date"] = "March 2021", "Present"
    since = page().replace("Plant Scheduler | Yahara Bottling | Mar 2021 - Present", "Plant Scheduler | Yahara Bottling | since March 2021")
    report = report_of(said, since)
    assert report["not_found"] == [] and report["misplaced"] == [] and report["open_ended_dates"] == []
    # The same result against a page that leaves nothing open: "Present" is not there.
    ended = page().replace("Plant Scheduler | Yahara Bottling | Mar 2021 - Present", "Plant Scheduler | Yahara Bottling | March 2021")
    assert [entry["field"] for entry in report_of(said, ended)["not_found"]] == ["experience[0].end_date"]


# ------------------------------------------------------------ separate letters --

def test_a_name_read_as_separate_letters_is_reported():
    text = page().replace("Dana Whitcombe", "D A N A  W H I T C O M B E", 1)
    said = answer()
    said["personal_info"]["name"] = "D A N A W H I T C O M B E"
    report = report_of(said, text)
    assert [(e["field"], e["label"]) for e in report["letters_spaced_out"]] == [("personal_info.name", "Name")]


@pytest.mark.parametrize("name", ["Dana Whitcombe", "D. A. Whitcombe", "Dana W", "J R R Tolkien"])
def test_initials_are_not_separate_letters(name):
    said = answer()
    said["personal_info"]["name"] = name
    assert report_of(said, page().replace("Dana Whitcombe", name, 1))["letters_spaced_out"] == []


# --------------------------------------- a school given to an entry that names none --

SCHOOLS = ["EDUCATION",
           "Supervisor Development Programme, 2018 - 2019",
           "Diploma in Operations Management, Blackhawk Technical College, Janesville, WI, 2015 - 2016",
           "Certificate in Lean Manufacturing, Gateway Polytechnic, Kenosha, WI, 2014",
           "University of the Four Lakes",
           "Master of Science, Supply Chain, 2010 - 2012",
           "Bachelor of Science, Industrial Engineering, 2006 - 2010"]


def schooling(borrowed=True):
    return [
        {"institution": "University of the Four Lakes" if borrowed else None, "degree": "Supervisor Development Programme",
         "start_date": "2018", "end_date": "2019"},
        {"institution": "Blackhawk Technical College", "degree": "Diploma in Operations Management", "location": "Janesville, WI",
         "start_date": "2015", "end_date": "2016"},
        {"institution": "Gateway Polytechnic", "degree": "Certificate in Lean Manufacturing", "location": "Kenosha, WI",
         "end_date": "2014"},
        {"institution": "University of the Four Lakes", "degree": "Master of Science", "field_of_study": "Supply Chain",
         "start_date": "2010", "end_date": "2012"},
        {"institution": "University of the Four Lakes", "degree": "Bachelor of Science", "field_of_study": "Industrial Engineering",
         "start_date": "2006", "end_date": "2010"},
    ]


def test_a_school_written_over_its_own_degrees_is_not_the_school_of_a_course_three_lines_up():
    """The course names no school. Given the university written below, past
    two other schools' entries, it reads as a third degree from it."""
    report = report_of(answer(education=schooling()), page(after=SCHOOLS))
    assert [(e["label"], e["value"], e["where"]) for e in report["taken_from_elsewhere"]] == [
        ("School", "University of the Four Lakes", ["Supervisor Development Programme"])]


def test_the_same_school_is_still_in_place_for_the_degrees_it_stands_over():
    report = report_of(answer(education=schooling(borrowed=False)), page(after=SCHOOLS))
    assert report["taken_from_elsewhere"] == []


# ------------------------------------------------------- letters after a name --

@pytest.mark.parametrize("written, kept", [
    ("Dana Whitcombe, MBA, PMP", "Dana Whitcombe, MBA, PMP"),
    ("DANA WHITCOMBE, MBA, PMP", "Dana Whitcombe, MBA, PMP"),
    ("dana whitcombe, CPIM", "Dana Whitcombe, CPIM"),
    ("DANA WHITCOMBE", "Dana Whitcombe"),
    ("Dana Whitcombe", "Dana Whitcombe"),
])
def test_what_follows_a_name_is_kept_as_the_resume_writes_it(written, kept):
    """Put in name case with the name, "MBA, PMP" became "Mba, Pmp"."""
    assert PersonalInfo(name=written).name == kept


# ------------------------------------------- two false alarms seen on real resumes --

def test_a_first_job_the_resume_itself_leaves_undated_is_left_alone():
    """The most recent job, with no dates of its own and none written over
    it. The result is faithful, so there is nothing to look for."""
    jobs = [("Plant Scheduler", "Yahara Bottling", "", "", JOBS[0][4]), JOBS[1], JOBS[2]]
    text = page(jobs).replace("Plant Scheduler | Yahara Bottling |  - ", "Plant Scheduler | Yahara Bottling")
    said = answer(jobs)
    said["experience"][0]["start_date"] = said["experience"][0]["end_date"] = None
    report = report_of(said, text)
    assert report["undated_jobs"] == [] and report["ok"] is True, report


def test_an_undated_job_under_a_dated_one_is_still_something_to_look_at():
    jobs = [JOBS[0], ("Line Supervisor", "Yahara Bottling", "", "", JOBS[1][4]), JOBS[2]]
    text = page(jobs).replace("Line Supervisor | Yahara Bottling |  - ", "Line Supervisor | Yahara Bottling")
    said = answer(jobs)
    said["experience"][1]["start_date"] = said["experience"][1]["end_date"] = None
    assert [e["fields"] for e in report_of(said, text)["undated_jobs"]] == [["experience[1]"]]


def test_an_employer_named_on_its_own_some_way_above_the_role_is_not_made_up():
    """One company line over several roles, each role's title ending in the
    company's name. The employer is on the page in its own right."""
    text = "\n".join(HEAD) + """
EXPERIENCE
Yahara Bottling
Madison, WI
A family bottler of mineral water and soft drinks with three plants in the state
Scheduler, Yahara Bottling | Mar 2021 - Present
- Plans three filling lines a week ahead from the order book
Supervisor, Yahara Bottling | Jun 2017 - Feb 2021
- Ran the second shift on the glass line with fourteen operators
Machine Operator | Monona Plastics | Jan 2014 - May 2017
- Set up and ran two injection presses on rotating shifts
"""
    said = answer([("Scheduler, Yahara Bottling", "Yahara Bottling", "Mar 2021", "Present", JOBS[0][4]),
                   ("Supervisor, Yahara Bottling", "Yahara Bottling", "Jun 2017", "Feb 2021", JOBS[1][4]), JOBS[2]])
    assert report_of(said, text)["made_from_own_words"] == []
