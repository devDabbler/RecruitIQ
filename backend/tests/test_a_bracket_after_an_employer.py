"""What a page writes in brackets straight after an employer's name is a
note about the job. A model keeps "(Contract)" and mostly leaves a longer
bracket out, so the result builder reads it from the page: the page's own
words, brackets and all, added to the job's notes where the job does not
hold them. Only where the page leaves no doubt whose they are; anything
else stays as the model gave it and is left to the check.

No AI and no database. Everyone here is made up.
"""
import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.fidelity import check_fidelity, notes_that_stand_after_employers
from backend.utils.resume_parsing.result_builder import resume_from_extraction

HEAD = ["Ilka Vanterpool", "Hull | ilka.vanterpool@mailbox.test", "", "EXPERIENCE"]
LONG = "(the chilled haulage arm of Dunmore Holdings, sold to Carrow Logistics)"
PLANS = "Plans the night trunk runs for forty trailers out of two depots"
BOOKED = "Booked every inbound load and kept the gatehouse log"


def page(first=f"Transport Planner | Brackwater Freight {LONG} | 2019 - Present",
         second="Yard Clerk | Lowmoor Dairies (Contract) | 2015 - 2018", after=()):
    return "\n".join(HEAD + [first, f"- {PLANS}", "", second, f"- {BOOKED}", ""] + list(after)) + "\n"


def answer(first=None, second=None):
    """What a model gives for that page: the short note kept, the long one not."""
    jobs = [{"title": "Transport Planner", "company": "Brackwater Freight", "notes": [], "start_date": "2019", "end_date": "Present",
             "responsibilities": [PLANS]},
            {"title": "Yard Clerk", "company": "Lowmoor Dairies", "notes": ["(Contract)"], "start_date": "2015", "end_date": "2018",
             "responsibilities": [BOOKED]}]
    jobs[0].update(first or {})
    jobs[1].update(second or {})
    return {"personal_info": {"name": "Ilka Vanterpool", "email": "ilka.vanterpool@mailbox.test", "location": "Hull"}, "experience": jobs}


def built(said, text):
    return resume_from_extraction(ExtractionContract.model_validate(said).model_dump(), text).to_dict()


def notes(said, text):
    return [job["notes"] for job in built(said, text)["experience"]]


def to_look_at(report):
    lists = ("changed", "not_found", "misplaced", "taken_from_elsewhere", "lost_from_headings", "limits_dropped")
    return {name: report[name] for name in lists if report.get(name)} | (
        {"missing": [entry for entry in report["missing"] if not entry.get("kind")]} if any(not e.get("kind") for e in report["missing"]) else {})


def test_a_long_bracket_after_an_employer_is_kept_as_the_jobs_note():
    text = page()
    assert notes(answer(), text) == [[LONG], ["(Contract)"]]
    # And the check, which reported the loss, has nothing left to say.
    assert to_look_at(check_fidelity(built(answer(), text), text)) == {}


def test_before_that_the_check_reported_what_the_job_lost():
    text = page()
    as_given = ExtractionContract.model_validate(answer()).model_dump()
    assert notes_that_stand_after_employers(text, as_given["experience"]) == {0: LONG}
    assert notes_that_stand_after_employers("", as_given["experience"]) == {}      # without the page nothing is known


def test_a_note_the_model_kept_is_not_said_twice():
    assert notes(answer(first={"notes": [LONG]}), page()) == [[LONG], ["(Contract)"]]


def test_a_short_one_the_model_left_out_is_kept_too():
    assert notes(answer(second={"notes": []}), page()) == [[LONG], ["(Contract)"]]


def test_what_follows_the_brackets_may_be_the_jobs_own_town_and_dates():
    text = page(first=f"Transport Planner | Brackwater Freight {LONG}, Hull, 2019 - Present")
    assert notes(answer(first={"location": "Hull"}), text)[0] == [LONG]


def test_a_note_kept_in_part_is_left_for_a_person():
    text = page(second="Yard Clerk | Lowmoor Dairies (Contract, through Quayside Staffing) | 2015 - 2018")
    assert notes(answer(), text)[1] == ["(Contract)"]


def test_an_employer_two_jobs_share_is_left_alone():
    # One line names the employer over two roles: the brackets do not say which role they are about.
    text = "\n".join(HEAD + [f"Brackwater Freight {LONG}", "Transport Planner | 2019 - Present", f"- {PLANS}", "",
                             "Yard Clerk | 2015 - 2018", f"- {BOOKED}", ""]) + "\n"
    assert notes(answer(second={"company": "Brackwater Freight", "notes": []}), text) == [None, None]


def test_an_employer_the_page_names_twice_is_left_alone_however_the_result_names_it():
    # The page writes the employer beside both jobs. A result that calls
    # one of them something else must not make the brackets the other's.
    text = page(second="Yard Clerk | Brackwater Freight | 2015 - 2018")
    assert notes(answer(second={"company": "Brackwater Depot Services", "notes": []}), text) == [None, None]
    assert notes(answer(second={"company": "Brackwater Freight", "notes": []}), text) == [None, None]


@pytest.mark.parametrize("held", [
    "(2019 - 2022)", "(Jan - Jun)", "(since 2019)",             # when
    "(2 yrs 3 mos)", "(Contract, 6 months)",                    # how long
    "(www.brackwater.test)", "(jobs@brackwater.test)",          # where to find it
    "(2)", "(*)",                                                # no words
])
def test_brackets_that_hold_a_date_a_length_of_time_or_an_address_are_no_note(held):
    text = page(first=f"Transport Planner | Brackwater Freight {held} | 2019 - Present")
    assert notes(answer(), text)[0] is None


def test_a_bracket_after_a_title_is_not_read_from_the_page():
    text = page(first="Transport Planner (nights) | Brackwater Freight | 2019 - Present")
    assert notes(answer(), text)[0] is None


def test_brackets_with_something_else_before_them_are_not_the_employers():
    text = page(first=f"Transport Planner | Brackwater Freight Northern Division {LONG} | 2019 - Present")
    assert notes(answer(), text)[0] is None


def test_a_cell_that_goes_on_with_words_that_are_not_the_jobs_is_left_alone():
    # Two columns read across: the next job's employer stands in the same cell.
    text = page(first=f"Transport Planner | Brackwater Freight {LONG} Lowmoor Dairies | 2019 - Present")
    assert notes(answer(), text)[0] is None


def test_brackets_the_job_holds_as_a_line_of_its_own_are_not_said_twice():
    assert notes(answer(first={"responsibilities": [LONG.strip("()"), PLANS]}), page())[0] is None


def test_brackets_with_another_jobs_heading_between_are_not_its_note():
    # The employer is written with its brackets over the first job, which
    # the result files under the parent company. Two lines down the same
    # employer stands in the next job's heading. They are not that job's.
    over = [f"Brackwater Freight {LONG}", "Transport Planner | 2019 - Present"]
    under = ["Yard Clerk, Brackwater Freight | 2015 - 2018", f"- {BOOKED}", ""]
    said = answer(first={"company": "Dunmore Holdings", "responsibilities": []}, second={"company": "Brackwater Freight", "notes": []})
    assert notes(said, "\n".join(HEAD + over + under) + "\n") == [None, None]
    # With no other job between, the same two lines are that job's own.
    said["experience"].pop(0)
    assert notes(said, "\n".join(HEAD + over[:1] + under) + "\n") == [[LONG]]


def test_brackets_that_stand_far_from_the_job_are_not_its_note():
    # The job's own heading does not name the employer; the employer and
    # its brackets stand under another heading at the foot of the page.
    text = page(first="Transport Planner | 2019 - Present",
                after=["", "", "REFEREES", "Any of my managers will speak for me.", "They can be reached through the office in Hull.",
                       f"Brackwater Freight {LONG}"])
    assert notes(answer(), text)[0] is None
    # On the line under the job's own heading they are the job's.
    text = "\n".join(HEAD + ["Transport Planner | 2019 - Present", f"Brackwater Freight {LONG}", f"- {PLANS}", "",
                             "Yard Clerk | Lowmoor Dairies (Contract) | 2015 - 2018", f"- {BOOKED}", ""]) + "\n"
    assert notes(answer(), text)[0] == [LONG]
