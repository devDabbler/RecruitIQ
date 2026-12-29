"""Two ways of writing a date that the check did not read, so a month the
result copied from the page was reported as a month the page does not give:
"March of 2019", as a job written in sentences says it, and the end of a
range with no space after its dash, "8/2015-5/2016". No AI and no database.
Everyone here is made up.
"""
import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.fidelity import _dates_in, check_fidelity
from backend.utils.resume_parsing.result_builder import resume_from_extraction

HEAD = ["Odile Farrant", "Duluth, MN | odile.farrant@mailbox.test", ""]


def page(first, second="Rigger | Tern Island Boatyard | 2012 - 2016"):
    return "\n".join(HEAD + [
        "EXPERIENCE",
        "Deck Officer, Brackwater Ferries",
        first,
        "- Stands the bridge watch on the two car ferries that cross the outer harbour",
        "",
        second,
        "- Stepped masts and set up standing rigging for boats laid up over the winter",
        "",
    ]) + "\n"


def answer(start, end, second=("2012", "2016")):
    return {
        "personal_info": {"name": "Odile Farrant", "email": "odile.farrant@mailbox.test", "location": "Duluth, MN"},
        "experience": [
            {"title": "Deck Officer", "company": "Brackwater Ferries", "start_date": start, "end_date": end,
             "responsibilities": ["Stands the bridge watch on the two car ferries that cross the outer harbour"]},
            {"title": "Rigger", "company": "Tern Island Boatyard", "start_date": second[0], "end_date": second[1],
             "responsibilities": ["Stepped masts and set up standing rigging for boats laid up over the winter"]},
        ],
    }


def report_of(said, text):
    return check_fidelity(resume_from_extraction(ExtractionContract.model_validate(said).model_dump(), text).to_dict(), text)


def dates_called(report, *lists):
    return [entry["value"] for name in lists for entry in report[name] if entry["field"].endswith("_date")]


# ------------------------------------------------------ a month "of" a year --

@pytest.mark.parametrize("written", ["March of 2019", "march of 2019", "Mar. of 2019"])
def test_a_month_of_a_year_is_that_month_of_that_year(written):
    dates, years = _dates_in(f"Joined the ferries in {written} as third mate")
    assert (2019, 3) in dates and 2019 in years


def test_a_month_of_a_year_copied_from_a_sentence_is_not_a_rewording():
    text = page("From March of 2019 to June of 2021, third mate and then deck officer on the harbour run.")
    report = report_of(answer("March 2019", "June 2021"), text)
    assert dates_called(report, "changed", "not_found", "misplaced") == [], report
    assert report["open_ended_dates"] == []


def test_a_job_that_began_in_a_month_of_a_year_and_has_no_end_is_asked_about():
    """The page says when it began and gives no end. The date is the page's,
    so it is not called changed; that the job may still be held is said."""
    text = page("Since March of 2019, deck officer on the harbour run.")
    report = report_of(answer("March 2019", None), text)
    assert dates_called(report, "changed", "not_found", "misplaced") == [], report
    assert [(entry["field"], entry["value"]) for entry in report["open_ended_dates"]] == [("experience[0]", "March 2019")]
    assert report["open_ended_dates"][0]["found"] == "Since March of 2019, deck officer on the harbour run."


def test_a_month_the_page_does_not_give_is_still_reported():
    text = page("Since March of 2019, deck officer on the harbour run.")
    report = report_of(answer("May 2019", None), text)
    assert dates_called(report, "changed") == ["May 2019"]


# ------------------------------------------- a range with no space after its dash --

@pytest.mark.parametrize("written", ["8/2015-5/2016", "8/2015 -5/2016", "08/2015-05/2016", "8/2015\u20135/2016", "8/2015 \u20145/2016",
                                     "8/2015 - 5/2016"])
def test_both_ends_of_a_range_are_read_however_its_dash_is_spaced(written):
    dates, _years = _dates_in(f"Rigger | Tern Island Boatyard | {written}")
    assert (2015, 8) in dates and (2016, 5) in dates


@pytest.mark.parametrize("written", ["8/2015-5/2016", "8/2015 -5/2016"])
def test_the_end_of_such_a_range_copied_from_the_page_is_not_a_rewording(written):
    text = page("2019 - Present", f"Rigger | Tern Island Boatyard | {written}")
    report = report_of(answer("2019", "Present", ("8/2015", "5/2016")), text)
    assert dates_called(report, "changed", "not_found", "misplaced") == [], report


def test_an_end_month_the_range_does_not_give_is_still_reported():
    text = page("2019 - Present", "Rigger | Tern Island Boatyard | 8/2015-5/2016")
    report = report_of(answer("2019", "Present", ("8/2015", "6/2016")), text)
    assert dates_called(report, "changed") == ["6/2016"]


@pytest.mark.parametrize("written, not_read", [
    ("3-5-2015", (2015, 5)),            # a day, a month and a year: the month is not known to be May
    ("Bay 3-5/2016", (2016, 5)),        # no year before the dash: not the end of a range
    ("2015-05/2016", (2015, 5)),        # the first year is a year, not a year and a month
])
def test_what_is_not_the_end_of_a_range_is_not_read_as_one(written, not_read):
    dates, _years = _dates_in(written)
    assert not_read not in dates
