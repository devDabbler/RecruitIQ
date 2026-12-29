"""Three things the reader used to drop, and two things the check could not
see. The reader keeps a note written beside a job's title or employer
("(Contract)"), a school's town, and the words that say how well a skill is
known. The check reports a job headed with dates its own first line
contradicts, and a word that limits a claim that the result has fewer times
than the original. No AI and no database. Everyone here is made up.
"""
import json

import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import (
    EducationAnswer, ExperienceAnswer, ExtractionContract,
)
from backend.utils.resume_parsing.extractors.structured_extractor import OUTPUT_SHAPE, create_extraction_prompt
from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.result_builder import resume_from_extraction

NEW_KEYS = ("dates_contradicted", "limits_dropped")
PLACE_KEYS = ("lost_from_headings", "under_wrong_heading", "taken_from_elsewhere")

PAGE = """Imogen Vasquez-Hart
Dayton, OH | (937) 555-0116 | imogen.vh@example.com

SUMMARY
Payroll specialist with eight years in manufacturing and healthcare.

EXPERIENCE
Senior Payroll Specialist (Contract) | Harborline Insurance Group (via Northway Staffing) | Columbus, OH | Mar 2021 - Present
- Ran a biweekly payroll for two thousand staff across four states
- Cut off-cycle cheques by a third with a pre-close audit

Payroll Specialist | Kettering Castings, now part of Ironbridge Metals | Dayton, OH | Jan 2017 - Feb 2021
- Keyed timecards for three shifts and settled disputes with supervisors
- Filed quarterly returns for Ohio and Indiana

EDUCATION
Bachelor of Science, Accounting
Wright Valley University, Fairborn, OH, 2016

SKILLS
Proficient in ADP Workforce Now, Kronos, Excel
Familiar with Workday, SQL
"""


def answer(notes=True, town=True, levels=True):
    return {
        "personal_info": {"name": "Imogen Vasquez-Hart", "email": "imogen.vh@example.com", "phone": "(937) 555-0116",
                          "location": "Dayton, OH",
                          "summary": "Payroll specialist with eight years in manufacturing and healthcare."},
        "experience": [
            {"title": "Senior Payroll Specialist", "company": "Harborline Insurance Group",
             "notes": ["(Contract)", "(via Northway Staffing)"] if notes else [],
             "location": "Columbus, OH", "start_date": "Mar 2021", "end_date": "Present",
             "responsibilities": ["Ran a biweekly payroll for two thousand staff across four states",
                                  "Cut off-cycle cheques by a third with a pre-close audit"]},
            {"title": "Payroll Specialist", "company": "Kettering Castings",
             "notes": ["now part of Ironbridge Metals"] if notes else [],
             "location": "Dayton, OH", "start_date": "Jan 2017", "end_date": "Feb 2021",
             "responsibilities": ["Keyed timecards for three shifts and settled disputes with supervisors",
                                  "Filed quarterly returns for Ohio and Indiana"]},
        ],
        "education": [{"institution": "Wright Valley University", "degree": "Bachelor of Science",
                       "field_of_study": "Accounting", "end_date": "2016", "location": "Fairborn, OH" if town else None}],
        "skills": ([{"name": name, "group": "Proficient in"} for name in ("ADP Workforce Now", "Kronos", "Excel")]
                   + [{"name": name, "group": "Familiar with"} for name in ("Workday", "SQL")]) if levels else
                  [{"name": name} for name in ("ADP Workforce Now", "Kronos", "Excel", "Workday", "SQL")],
    }


def built(said, text=PAGE):
    return resume_from_extraction(ExtractionContract.model_validate(said).model_dump(), text).to_dict()


def report_of(said, text=PAGE):
    return check_fidelity(built(said, text), text)


# ------------------------------------------------------- what the reader is asked --

def test_the_sketch_and_the_answer_format_give_a_job_and_a_school_their_fields_in_the_same_order():
    """When the two disagreed on where a field goes, the model ended full,
    correct answers on a stray comma."""
    sketch = json.loads(OUTPUT_SHAPE)
    assert list(sketch["experience"][0]) == list(ExperienceAnswer.model_fields)
    assert list(sketch["education"][0]) == list(EducationAnswer.model_fields)


def test_the_instructions_ask_for_the_note_the_town_and_the_level():
    prompt = create_extraction_prompt("Imogen Vasquez-Hart")
    assert '"notes"' in prompt and '"(Contract)"' in prompt
    assert "town written beside the school" in prompt
    assert "how well they are known" in prompt and '"Proficient in"' in prompt and '"Python (advanced)"' in prompt


def test_a_note_is_kept_as_written_and_apart_from_the_employer():
    jobs = built(answer())["experience"]
    assert jobs[0]["notes"] == ["(Contract)", "(via Northway Staffing)"]
    assert jobs[0]["company"] == "Harborline Insurance Group"
    assert jobs[1]["notes"] == ["now part of Ironbridge Metals"]


def test_one_note_given_as_plain_text_is_the_same_note():
    said = answer()
    said["experience"][1]["note"] = said["experience"][1].pop("notes")[0]
    assert built(said)["experience"][1]["notes"] == ["now part of Ironbridge Metals"]


def test_a_note_that_only_repeats_the_title_or_the_employer_is_not_a_note():
    said = answer()
    said["experience"][0]["notes"] = ["Harborline Insurance Group", "(Contract)", "Senior Payroll Specialist"]
    # "(via Northway Staffing)" is not in that answer. The page writes it
    # after the employer, and the builder reads it from there.
    assert built(said)["experience"][0]["notes"] == ["(Contract)", "(via Northway Staffing)"]


def test_a_job_with_no_note_has_none():
    jobs = built(answer(notes=False))["experience"]
    assert jobs[1]["notes"] is None
    # Brackets after an employer are read from the page. Brackets after a
    # title are not: "(Contract)" is the model's to keep.
    assert jobs[0]["notes"] == ["(via Northway Staffing)"]
    assert built(answer(notes=False), text="")["experience"][0]["notes"] is None


def test_the_town_and_the_levels_reach_the_result():
    result = built(answer())
    assert result["education"][0]["location"] == "Fairborn, OH"
    assert [s["group"] for s in result["skills"]] == ["Proficient in"] * 3 + ["Familiar with"] * 2


# --------------------------------------------------------------- a faithful result --

def test_a_result_that_keeps_all_three_raises_nothing():
    report = report_of(answer())
    assert report["ok"] is True, report
    for key in PLACE_KEYS + NEW_KEYS:
        assert report[key] == [], (key, report[key])


def test_a_note_and_a_town_are_looked_up_like_any_other_value():
    said = answer()
    said["experience"][1]["notes"] = ["(Temporary)"]
    said["education"][0]["location"] = "Springfield, OH"
    report = report_of(said)
    assert {(e["field"], e["value"]) for e in report["not_found"]} == {
        ("experience[1].notes[0]", "(Temporary)"), ("education[0].location", "Springfield, OH")}


# ------------------------------------------------------------------- the note --

def test_notes_the_reader_dropped_are_reported_against_their_jobs():
    said = answer()
    said["experience"][0]["notes"] = ["(via Northway Staffing)"]
    report = report_of(said)
    assert [(entry["text"], entry["where"]) for entry in report["lost_from_headings"]] == [
        ("(Contract)", ["Senior Payroll Specialist at Harborline Insurance Group"])]
    # The limiting word is in that flag already, so it is not reported twice.
    assert report["limits_dropped"] == []


def test_a_heading_that_lost_every_note_is_shown_once():
    report = report_of(answer(notes=False))
    heading = ("Senior Payroll Specialist (Contract) | Harborline Insurance Group (via Northway Staffing) | "
               "Columbus, OH | Mar 2021 - Present")
    shown = [e["text"] for e in report["missing"]] + [line for e in report["lost_from_headings"] for line in e["lines"]]
    assert shown.count(heading) == 1
    assert report["limits_dropped"] == []


def test_a_long_note_kept_as_a_note_accounts_for_its_place_in_the_heading():
    text = PAGE.replace("now part of Ironbridge Metals", "a wholly owned casting subsidiary of Ironbridge Metals Holdings")
    said = answer()
    said["experience"][1]["notes"] = ["a wholly owned casting subsidiary of Ironbridge Metals Holdings"]
    report = report_of(said, text)
    assert report["lost_from_headings"] == [] and report["ok"] is True, report


def test_a_note_given_to_a_job_it_does_not_stand_beside_is_reported():
    said = answer()
    said["experience"][1]["notes"] = ["(Contract)"]
    report = report_of(said)
    assert [(e["label"], e["value"], e["where"]) for e in report["taken_from_elsewhere"]] == [
        ("Note beside job", "(Contract)", ["Payroll Specialist at Kettering Castings"])]
    assert report["ok"] is False


# ------------------------------------------------------------------- the town --

def test_the_home_town_given_to_a_school_that_names_none_is_reported():
    text = PAGE.replace("Wright Valley University, Fairborn, OH, 2016", "Wright Valley University, 2016")
    said = answer()
    said["education"][0]["location"] = "Dayton, OH"
    report = report_of(said, text)
    assert [(e["label"], e["value"], e["where"]) for e in report["taken_from_elsewhere"]] == [
        ("School location", "Dayton, OH", ["Wright Valley University"])]


def test_a_town_on_the_line_under_the_school_is_in_place():
    text = PAGE.replace("Wright Valley University, Fairborn, OH, 2016", "Wright Valley University\nFairborn, OH\n2016")
    report = report_of(answer(), text)
    assert report["taken_from_elsewhere"] == [] and report["ok"] is True, report


# ---------------------------------------------- dates the job's own line contradicts --

CLIENT_PAGE = """Tobias Lindqvist
Reno, NV | tobias.lindqvist@example.com

EXPERIENCE
Consultant | Basin Advisory | Client: Silverline Transit | Jan 2019 - Dec 2022
Scheduling Analyst
- Mar 2020 - Aug 2021: rebuilt the weekday timetable for nine bus routes
- Cut missed connections by a fifth on the two busiest corridors
Data Clerk
- Jan 2019 - Feb 2020: cleaned four years of ridership counts for the planning team
- Built the monthly on-time report the board still receives

EDUCATION
Associate of Science, Mathematics
Truckee Meadows College, 2018
"""


def client_answer(own_dates):
    roles = [("Scheduling Analyst", "Mar 2020", "Aug 2021",
              ["Mar 2020 - Aug 2021: rebuilt the weekday timetable for nine bus routes",
               "Cut missed connections by a fifth on the two busiest corridors"]),
             ("Data Clerk", "Jan 2019", "Feb 2020",
              ["Jan 2019 - Feb 2020: cleaned four years of ridership counts for the planning team",
               "Built the monthly on-time report the board still receives"])]
    return {
        "personal_info": {"name": "Tobias Lindqvist", "email": "tobias.lindqvist@example.com", "location": "Reno, NV"},
        "experience": [{"title": title, "company": "Basin Advisory", "notes": ["Client: Silverline Transit"],
                        "start_date": start if own_dates else "Jan 2019", "end_date": end if own_dates else "Dec 2022",
                        "responsibilities": bullets} for title, start, end, bullets in roles],
        "education": [{"institution": "Truckee Meadows College", "degree": "Associate of Science",
                       "field_of_study": "Mathematics", "end_date": "2018"}],
    }


def test_roles_headed_with_their_clients_dates_are_reported_with_the_dates_their_first_line_gives():
    report = report_of(client_answer(own_dates=False), CLIENT_PAGE)
    assert [(e["field"], e["value"], e["found"]) for e in report["dates_contradicted"]] == [
        ("experience[0]", "Jan 2019 - Dec 2022", "Mar 2020 - Aug 2021"),
        ("experience[1]", "Jan 2019 - Dec 2022", "Jan 2019 - Feb 2020")]
    assert report["dates_contradicted"][0]["label"] == "Scheduling Analyst at Basin Advisory"
    assert report["dates_contradicted"][0]["line"].startswith("Mar 2020 - Aug 2021: rebuilt")
    assert report["ok"] is False


def test_roles_headed_with_their_own_dates_are_not():
    assert report_of(client_answer(own_dates=True), CLIENT_PAGE)["dates_contradicted"] == []


@pytest.mark.parametrize("first_line", [
    "Rebuilt the weekday timetable for nine bus routes in 2020",            # a year, not a range
    "Held the role from 03/2020 to 08/2021 and rebuilt the timetable",      # the same range, written another way
    "Rebuilt the timetable; 40-60 routes a year; ext. 2020-21",             # numbers that are not two dates
])
def test_a_first_line_that_gives_no_other_range_is_left_alone(first_line):
    said = client_answer(own_dates=True)
    said["experience"][0]["responsibilities"][0] = first_line
    assert check_fidelity(built(said, CLIENT_PAGE), CLIENT_PAGE)["dates_contradicted"] == []


def test_a_job_with_one_date_or_no_bullets_is_left_alone():
    said = client_answer(own_dates=False)
    said["experience"][0]["start_date"] = None
    said["experience"][1]["responsibilities"] = []
    assert check_fidelity(built(said, CLIENT_PAGE), CLIENT_PAGE)["dates_contradicted"] == []


# ------------------------------------------------------------- a limit dropped --

def test_the_words_for_how_well_a_skill_is_known_are_reported_when_dropped():
    report = report_of(answer(levels=False))
    found = {entry["word"]: entry for entry in report["limits_dropped"]}
    assert set(found) == {"proficient", "familiar"}
    assert found["familiar"]["count"] == 1 and found["familiar"]["lines"] == ["Familiar with Workday, SQL"]
    assert found["proficient"]["lines"] == ["Proficient in ADP Workforce Now, Kronos, Excel"]
    # Every skill is in the result, which is why nothing else sees it.
    assert report["missing"] == [] and report["not_found"] == [] and report["changed"] == []
    assert report["ok"] is False


def test_a_limit_kept_in_any_field_is_not_reported():
    said = answer(levels=False)
    said["skills"] = [{"name": "Proficient in ADP Workforce Now"}, {"name": "Kronos"}, {"name": "Excel"},
                      {"name": "Workday (familiar)"}, {"name": "SQL"}]
    assert report_of(said)["limits_dropped"] == []


def test_a_limit_in_a_line_already_reported_as_missing_is_not_reported_twice():
    text = PAGE + "Certified payroll professional in good standing since 2019\n"
    report = report_of(answer(), text)
    assert [entry["text"] for entry in report["missing"]] == ["Certified payroll professional in good standing since 2019"]
    assert report["limits_dropped"] == []


def test_a_word_dropped_from_inside_a_bullet_is_reported_with_its_line():
    text = PAGE.replace("Filed quarterly returns", "Trained on and filed quarterly returns")
    report = report_of(answer(), text)
    assert [(e["word"], e["count"], e["lines"]) for e in report["limits_dropped"]] == [
        ("trained", 1, ["Trained on and filed quarterly returns for Ohio and Indiana"])]


def test_a_limit_over_five_skills_is_one_limit_and_a_second_one_dropped_is_reported():
    """The heading is held by each skill under it. Counted once for each of
    them, two skills would stand for the heading and for a second line that
    lost its own."""
    text = PAGE.replace("EDUCATION", "TRAINING\nFamiliar with Workday, SQL\n\nEDUCATION")
    said = answer()
    said["other_sections"] = [{"heading": "Training", "entries": [{"lines": ["Workday, SQL"]}]}]
    report = report_of(said, text)
    assert [(e["word"], e["count"], e["lines"]) for e in report["limits_dropped"]] == [
        ("familiar", 1, ["Familiar with Workday, SQL"])]


# ------------------------------------------- one employer over two positions --

TWO_POSITIONS = """Renata Okonkwo-Bell
Aurora, IL | renata.ob@mailbox.test

EXPERIENCE
Prairie State Logistics (acquired by TransMeridian in 2019) | Joliet, IL | 2010 - 2016
Dispatcher | 2013 - 2016
- Routed sixty trucks a day across northern Illinois
Dock Clerk | 2010 - 2013
- Checked inbound loads against their bills of lading
"""


def test_a_note_on_the_line_of_an_employer_written_once_over_two_positions_belongs_to_both():
    said = {
        "personal_info": {"name": "Renata Okonkwo-Bell", "email": "renata.ob@mailbox.test", "location": "Aurora, IL"},
        "experience": [
            {"title": title, "company": "Prairie State Logistics", "notes": ["acquired by TransMeridian in 2019"],
             "location": "Joliet, IL", "start_date": start, "end_date": end, "responsibilities": [bullet]}
            for title, start, end, bullet in (
                ("Dispatcher", "2013", "2016", "Routed sixty trucks a day across northern Illinois"),
                ("Dock Clerk", "2010", "2013", "Checked inbound loads against their bills of lading"))],
    }
    report = report_of(said, TWO_POSITIONS)
    assert report["taken_from_elsewhere"] == [], report["taken_from_elsewhere"]


# ------------------------------------ a job taken out of the jobs as service --

VETERAN = """Desmond Achterberg
Killeen, TX | desmond.achterberg@mailbox.test

EXPERIENCE
Warehouse Lead | Brazos Freight | Temple, TX | 2019 - Present
- Runs a dock of eleven loaders across two shifts
Motor Transport Operator | United States Army | Fort Cavazos, TX | 2013 - 2019
- Moved fuel and ammunition in convoys of up to thirty vehicles
- Kept a fleet of nine trucks at ninety five percent readiness
"""


def veteran(as_service):
    army = {"title": "Motor Transport Operator", "location": "Fort Cavazos, TX", "start_date": "2013", "end_date": "2019",
            "responsibilities": ["Moved fuel and ammunition in convoys of up to thirty vehicles",
                                 "Kept a fleet of nine trucks at ninety five percent readiness"]}
    jobs = [{"title": "Warehouse Lead", "company": "Brazos Freight", "location": "Temple, TX", "start_date": "2019",
             "end_date": "Present", "responsibilities": ["Runs a dock of eleven loaders across two shifts"]}]
    return {
        "personal_info": {"name": "Desmond Achterberg", "email": "desmond.achterberg@mailbox.test", "location": "Killeen, TX"},
        "experience": jobs + ([] if as_service else [{**army, "company": "United States Army"}]),
        "military": [{**army, "branch": "United States Army"}] if as_service else [],
    }


def test_a_job_the_resume_lists_among_the_jobs_and_the_result_prints_as_service_is_reported():
    """The result builder now puts such a job back among the jobs, so the
    check is given a result that still has it under military: one stored
    before the builder did that, or made by another reader."""
    resume = built(veteran(as_service=False), VETERAN)
    job = resume["experience"].pop()
    resume["military"] = [{"title": job["title"], "branch": job["company"], "location": job["location"],
                           "start_date": job["start_date"], "end_date": job["end_date"], "responsibilities": job["highlights"]}]
    report = check_fidelity(resume, VETERAN)
    assert [(e["label"], e["found_under"], e["values"], e["fields"]) for e in report["under_wrong_heading"]] == [
        ("Military service", "EXPERIENCE", ["Motor Transport Operator"], ["military[0]"])]
    assert report["ok"] is False


def test_the_same_job_kept_among_the_jobs_is_not():
    report = report_of(veteran(as_service=False), VETERAN)
    assert report["under_wrong_heading"] == [] and report["ok"] is True, report


def test_service_that_stands_under_a_heading_of_its_own_is_in_place():
    text = VETERAN.replace("Motor Transport Operator |", "\nMILITARY SERVICE\nMotor Transport Operator |")
    assert report_of(veteran(as_service=True), text)["under_wrong_heading"] == []


def test_service_details_that_are_not_a_job_are_left_alone():
    said = veteran(as_service=False)
    said["military"] = [{"branch": "United States Army", "rank": "Motor Transport Operator", "awards": []}]
    assert report_of(said, VETERAN)["under_wrong_heading"] == []


# ----------------------------------------- one skill under two of the headings --

def test_a_skill_the_resume_lists_under_two_headings_is_kept_under_both():
    """Each skill is an entry of its own, so "SQL" under "Languages" and
    again under "Databases" is two entries. Kept once by name, the second
    line of the original lost a skill and nothing said so."""
    from backend.utils.resume_parsing.resume_parser_main import ResumeParser

    said = answer(levels=False)
    said["skills"] = [{"name": "SQL", "group": "Languages"}, {"name": "Python", "group": "Languages"},
                      {"name": "SQL", "group": "Databases"}, {"name": "Oracle", "group": "Databases"},
                      {"name": "sql", "group": "Databases:"}, {"name": "Excel"}, {"name": "excel"}]
    resume = resume_from_extraction(ExtractionContract.model_validate(said).model_dump(), PAGE)
    ResumeParser.__new__(ResumeParser)._post_process_resume(resume)
    assert [(s.name, s.group) for s in resume.skills] == [
        ("SQL", "Languages"), ("Python", "Languages"), ("SQL", "Databases"), ("Oracle", "Databases"), ("Excel", None)]
