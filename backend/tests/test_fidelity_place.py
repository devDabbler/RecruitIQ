"""The check knows where things stand on the page: a note cut from the
headings of several jobs, content printed under the wrong job or heading, and
a value given to an entry from somewhere else in the file. In every case here
each word of the result is in the original, which is why the word-for-word
comparison alone passes it. No AI and no database. Everyone here is made up.
"""
import copy
import time

import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.result_builder import resume_from_extraction
from evals.corpus import layout
from evals.corpus.personas import PERSONAS
from evals.run_corpus_eval import perfect_answer

PLACE_KEYS = ("lost_from_headings", "under_wrong_heading", "taken_from_elsewhere")

JOBS = [
    ("Senior Claims Analyst", "Redfern Mutual", "Commercial Lines", "Mar 2021", "Present",
     ["Closed forty complex liability files a month while holding leakage under two percent",
      "Trained four adjusters on the reserving worksheet used across commercial lines"]),
    ("Claims Analyst", "Plainview Benefits", "Group Health", "Jan 2019", "Feb 2021",
     ["Audited six hundred group health claims a quarter for duplicate payments",
      "Wrote the appeals checklist that cut reopened files by a fifth"]),
    ("Claims Examiner", "Tallgrass Insurance", "Personal Auto", "Jun 2017", "Dec 2018",
     ["Settled personal auto claims up to fifty thousand dollars without referral",
      "Recovered ninety thousand dollars in subrogation during the first year"]),
    ("Claims Processor", "Osage County Health Plan", "Member Services", "Feb 2016", "May 2017",
     ["Keyed two hundred member services claims a day at ninety nine percent accuracy"]),
    ("Billing Clerk", "Cimarron Dental Group", "Patient Accounts", "Aug 2014", "Jan 2016",
     ["Posted patient accounts payments and balanced the drawer at close"]),
    ("Records Clerk", "Verdigris Clinic", "Medical Records", "May 2013", "Jul 2014",
     ["Scanned and indexed medical records for nine providers"]),
]
EXPERTISE = ["Subrogation recovery and salvage disposal", "Reserve setting on bodily injury files",
             "Litigation budgets and panel counsel"]


def page(note=" (Contract)", lines_of_business=True, expertise=True):
    out = ["Marisol Okafor", "Tulsa, OK | (918) 555-0142 | marisol.okafor@example.com", "",
           "SUMMARY", "Claims analyst with nine years across insurers and benefits administrators.", ""]
    if expertise:
        out += ["AREAS OF EXPERTISE", *[f"- {line}" for line in EXPERTISE], ""]
    out.append("EXPERIENCE")
    for title, company, business, start, end, bullets in JOBS:
        employer = f"{company} ({business})" if lines_of_business else company
        out.append(f"{title} | {employer} | {start} - {end}{note}")
        out += [f"- {bullet}" for bullet in bullets]
        out.append("")
    out += ["EDUCATION", "Associate of Applied Science, Business Administration", "Red Fork Community College, 2013", ""]
    out += ["SKILLS", "Xactimate, ClaimCenter, Excel"]
    return "\n".join(out) + "\n"


def answer(note="", lines_of_business=True, expertise=True):
    return {
        "personal_info": {"name": "Marisol Okafor", "email": "marisol.okafor@example.com", "phone": "(918) 555-0142",
                          "location": "Tulsa, OK",
                          "summary": "Claims analyst with nine years across insurers and benefits administrators."},
        "experience": [
            {"title": title, "company": f"{company} ({business})" if lines_of_business else company,
             "start_date": start, "end_date": end + note, "responsibilities": list(bullets)}
            for title, company, business, start, end, bullets in JOBS],
        "education": [{"institution": "Red Fork Community College", "degree": "Associate of Applied Science",
                       "field_of_study": "Business Administration", "end_date": "2013"}],
        "skills": [{"name": "Xactimate"}, {"name": "ClaimCenter"}, {"name": "Excel"}],
        "other_sections": ([{"heading": "Areas of Expertise", "above_experience": True, "entries": [{"lines": list(EXPERTISE)}]}]
                           if expertise else []),
    }


def built(said, text):
    return resume_from_extraction(ExtractionContract.model_validate(said).model_dump(), text).to_dict()


def report_of(said, text):
    return check_fidelity(built(said, text), text)


def read_before_notes_were_kept(said, text):
    """The check on a result whose jobs have no notes. The builder now reads
    what stands in brackets after an employer from the page; a reading made
    before it did holds none, and the check must still say so."""
    resume = built(said, text)
    for job in resume["experience"]:
        job["notes"] = None
    return check_fidelity(resume, text)


def old_keys_are_clean(report):
    return not (report["changed"] or report["not_found"] or report["misplaced"] or report["missing"])


# ----------------------------------------------------------------- faithful --

def test_a_faithful_result_raises_nothing_new():
    text = page()
    report = report_of(answer(note=" (Contract)"), text)
    assert report["ok"] is True, report
    for key in PLACE_KEYS:
        assert report[key] == [], (key, report[key])
    assert report["place_checked"] is True


@pytest.mark.parametrize("persona", PERSONAS, ids=[p["id"] for p in PERSONAS])
def test_the_made_up_people_raise_nothing_new(persona):
    text = layout.canonical_text(persona)
    report = check_fidelity(resume_from_extraction(perfect_answer(persona), text).to_dict(), text)
    assert {key: report[key] for key in PLACE_KEYS} == {key: [] for key in PLACE_KEYS}
    assert report["ok"] is True


# ------------------------------------------------- lost from the headings --

def test_a_note_kept_on_two_jobs_and_dropped_on_four_is_reported_once_with_the_count():
    text = page()
    said = answer()
    for job in said["experience"][:2]:
        job["end_date"] += " (Contract)"
    report = report_of(said, text)
    # The word is in the result, so no line of the original counts as missing.
    assert old_keys_are_clean(report), report
    assert len(report["lost_from_headings"]) == 1
    lost = report["lost_from_headings"][0]
    assert lost["text"] == "(Contract)" and lost["count"] == 4
    assert lost["where"] == ["Claims Examiner at Tallgrass Insurance (Personal Auto)",
                             "Claims Processor at Osage County Health Plan (Member Services)",
                             "Billing Clerk at Cimarron Dental Group (Patient Accounts)",
                             "Records Clerk at Verdigris Clinic (Medical Records)"]
    assert lost["fields"] == ["experience[2]", "experience[3]", "experience[4]", "experience[5]"]
    assert lost["lines"][0] == "Claims Examiner | Tallgrass Insurance (Personal Auto) | Jun 2017 - Dec 2018 (Contract)"
    assert report["ok"] is False


def test_a_note_dropped_on_every_job_is_reported_though_each_line_loses_only_one_word():
    report = report_of(answer(), page())
    assert report["missing"] == []
    assert [(lost["text"], lost["count"]) for lost in report["lost_from_headings"]] == [("(Contract)", 6)]


def test_a_line_of_business_cut_from_an_employer_is_reported_though_its_words_are_elsewhere_in_the_result():
    text = page(note="")
    said = answer(lines_of_business=False)
    report = read_before_notes_were_kept(said, text)
    found = {lost["text"]: lost["where"] for lost in report["lost_from_headings"]}
    # "commercial lines", "group health", "personal auto", "member services",
    # "patient accounts" and "medical records" are all words of the bullets.
    assert report["missing"] == []
    assert found == {
        "(Commercial Lines)": ["Senior Claims Analyst at Redfern Mutual"],
        "(Group Health)": ["Claims Analyst at Plainview Benefits"],
        "(Personal Auto)": ["Claims Examiner at Tallgrass Insurance"],
        "(Member Services)": ["Claims Processor at Osage County Health Plan"],
        "(Patient Accounts)": ["Billing Clerk at Cimarron Dental Group"],
        "(Medical Records)": ["Records Clerk at Verdigris Clinic"],
    }


def test_read_now_each_of_those_jobs_keeps_its_line_of_business_as_a_note():
    text = page(note="")
    resume = built(answer(lines_of_business=False), text)
    assert [job["notes"] for job in resume["experience"]] == [[f"({business})"] for _title, _company, business, *_rest in JOBS]
    report = check_fidelity(resume, text)
    assert report["lost_from_headings"] == [] and report["missing"] == [] and report["ok"] is True, report


def test_a_piece_the_line_check_already_reports_is_not_reported_twice():
    text = page(note="").replace("(Medical Records)", "(Oncology Archive)")
    said = answer(lines_of_business=False)
    report = read_before_notes_were_kept(said, text)
    assert [m["text"] for m in report["missing"]] == ["Records Clerk | Verdigris Clinic (Oncology Archive) | May 2013 - Jul 2014"]
    assert "(Oncology Archive)" not in [lost["text"] for lost in report["lost_from_headings"]]


def test_labels_lengths_of_time_and_company_suffixes_are_not_lost_pieces():
    text = "\n".join([
        "Dana Whitfield", "EXPERIENCE",
        "Client: Harborline Freight, Inc. | Role: Shift Supervisor",
        "Duration: Mar 2019 - Present (5 yrs 2 mos)",
        "Responsibilities:",
        "- Ran the night shift for a cross-dock of forty people",
        "Client: Northgate Foods LLC | Role: Inventory Controller",
        "Duration: Jun 2015 - Feb 2019 (3 yrs 9 mos)",
        "Responsibilities:",
        "- Ran cycle counts across three cold stores"])
    said = {"personal_info": {"name": "Dana Whitfield"}, "experience": [
        {"title": "Shift Supervisor", "company": "Harborline Freight", "start_date": "Mar 2019", "end_date": "Present",
         "responsibilities": ["Ran the night shift for a cross-dock of forty people"]},
        {"title": "Inventory Controller", "company": "Northgate Foods", "start_date": "Jun 2015", "end_date": "Feb 2019",
         "responsibilities": ["Ran cycle counts across three cold stores"]}]}
    assert report_of(said, text)["lost_from_headings"] == []


def test_a_title_cut_short_is_a_lost_piece():
    text = page(note="")
    said = answer()
    said["experience"][0]["title"] = "Claims Analyst"      # the page says Senior Claims Analyst
    report = report_of(said, text)
    assert [(lost["text"], lost["where"]) for lost in report["lost_from_headings"]] == [
        ("Senior", ["Claims Analyst at Redfern Mutual (Commercial Lines)"])]


# ------------------------------------------------ under the wrong heading --

def test_general_bullets_printed_as_duties_of_the_first_job_are_reported_once():
    text = page()
    said = answer(note=" (Contract)", expertise=False)
    said["experience"][0]["responsibilities"] = EXPERTISE + said["experience"][0]["responsibilities"]
    report = report_of(said, text)
    assert old_keys_are_clean(report), report
    assert len(report["under_wrong_heading"]) == 1
    moved = report["under_wrong_heading"][0]
    assert moved["label"] == "Bullets under Senior Claims Analyst at Redfern Mutual (Commercial Lines)"
    assert moved["found_under"] == "AREAS OF EXPERTISE"
    assert moved["count"] == 3 and moved["values"] == EXPERTISE
    assert moved["fields"] == [f"experience[0].highlights[{n}]" for n in range(3)]
    assert report["ok"] is False


def test_a_jobs_bullets_attached_to_its_neighbour_are_reported():
    text = page()
    said = answer(note=" (Contract)")
    said["experience"][1]["responsibilities"] += said["experience"][2]["responsibilities"]
    said["experience"][2]["responsibilities"] = []
    report = report_of(said, text)
    assert old_keys_are_clean(report), report
    assert [(m["label"], m["found_under"], m["count"]) for m in report["under_wrong_heading"]] == [
        ("Bullets under Claims Analyst at Plainview Benefits (Group Health)",
         "Claims Examiner at Tallgrass Insurance (Personal Auto)", 2)]


def test_headings_listed_together_over_shared_bullets_are_not_a_wrong_place():
    text = "\n".join([
        "Dana Whitfield", "EXPERIENCE", "Harborline Freight",
        "Shift Supervisor | Mar 2019 - Present",
        "Dispatcher | Jun 2015 - Feb 2019",
        "- Ran the night shift for a cross-dock of forty people",
        "- Planned two hundred loads a week across four lanes"])
    said = {"personal_info": {"name": "Dana Whitfield"}, "experience": [
        {"title": "Shift Supervisor", "company": "Harborline Freight", "start_date": "Mar 2019", "end_date": "Present",
         "responsibilities": ["Ran the night shift for a cross-dock of forty people"]},
        {"title": "Dispatcher", "company": "Harborline Freight", "start_date": "Jun 2015", "end_date": "Feb 2019",
         "responsibilities": ["Planned two hundred loads a week across four lanes"]}]}
    report = report_of(said, text)
    assert report["under_wrong_heading"] == [] and report["ok"], report


def test_a_line_every_job_carries_is_in_place_under_each():
    text = page().replace("\n\nClaims", "\n- Hours per week: 40\n\nClaims")
    said = answer(note=" (Contract)")
    for job in said["experience"][:4]:
        job["responsibilities"].append("Hours per week: 40")
    assert text.count("Hours per week: 40") == 3
    report = report_of(said, text)
    # The fourth job has no such line on the page; the words are there three
    # times, under other jobs, and that is a wrong place.
    assert [(m["label"], m["count"]) for m in report["under_wrong_heading"]] == [
        ("Bullets under Claims Processor at Osage County Health Plan (Member Services)", 1)]


PROJECT_TEXT = "\n".join([
    "Dana Whitfield", "EXPERIENCE",
    "Shift Supervisor | Harborline Freight | Mar 2019 - Present",
    "- Ran the night shift for a cross-dock of forty people",
    "Project: Dock Door Scheduler",
    "- Replaced the paper door board with a shared schedule",
    "Project: Yard Audit",
    "- Counted every trailer in the yard twice a week",
    "Inventory Controller | Northgate Foods | Jun 2015 - Feb 2019",
    "- Ran cycle counts across three cold stores",
    "Project: Freezer Slotting",
    "- Moved the fastest lines to the dock end of the freezer",
    "EDUCATION", "Associate of Applied Science, Logistics, Lakeshore Technical College, 2015"])
PROJECT_JOBS = [
    {"title": "Shift Supervisor", "company": "Harborline Freight", "start_date": "Mar 2019", "end_date": "Present",
     "responsibilities": ["Ran the night shift for a cross-dock of forty people"]},
    {"title": "Inventory Controller", "company": "Northgate Foods", "start_date": "Jun 2015", "end_date": "Feb 2019",
     "responsibilities": ["Ran cycle counts across three cold stores"]}]
PROJECTS = [
    {"name": "Dock Door Scheduler", "highlights": ["Replaced the paper door board with a shared schedule"]},
    {"name": "Yard Audit", "highlights": ["Counted every trailer in the yard twice a week"]},
    {"name": "Freezer Slotting", "highlights": ["Moved the fastest lines to the dock end of the freezer"]}]
EDUCATION = [{"institution": "Lakeshore Technical College", "degree": "Associate of Applied Science",
              "field_of_study": "Logistics", "end_date": "2015"}]


def test_projects_that_stand_under_employers_and_are_printed_in_a_section_of_their_own_are_reported():
    said = {"personal_info": {"name": "Dana Whitfield"}, "experience": copy.deepcopy(PROJECT_JOBS),
            "projects": copy.deepcopy(PROJECTS), "education": EDUCATION}
    report = report_of(said, PROJECT_TEXT)
    assert [(m["label"], m["found_under"], m["values"]) for m in report["under_wrong_heading"]] == [
        ("Projects", "Shift Supervisor at Harborline Freight", ["Dock Door Scheduler", "Yard Audit"]),
        ("Projects", "Inventory Controller at Northgate Foods", ["Freezer Slotting"])]
    assert report["ok"] is False


def test_projects_in_a_section_of_their_own_on_the_page_are_in_place():
    lines = [line for line in PROJECT_TEXT.split("\n") if not line.startswith(("Project:", "- Replaced", "- Counted", "- Moved"))]
    text = "\n".join(lines + ["PROJECTS", "Dock Door Scheduler", "- Replaced the paper door board with a shared schedule",
                              "Yard Audit", "- Counted every trailer in the yard twice a week"])
    said = {"personal_info": {"name": "Dana Whitfield"}, "experience": copy.deepcopy(PROJECT_JOBS),
            "projects": copy.deepcopy(PROJECTS[:2]), "education": EDUCATION}
    report = report_of(said, text)
    assert report["under_wrong_heading"] == [] and report["ok"], report


def test_a_course_from_education_printed_as_military_service_is_reported():
    text = "\n".join([
        "Dana Whitfield", "EXPERIENCE",
        "Shift Supervisor | Harborline Freight | Mar 2019 - Present",
        "- Ran the night shift for a cross-dock of forty people",
        "EDUCATION",
        "Associate of Applied Science, Logistics, Lakeshore Technical College, 2015",
        "Transportation Management Coordinator Course, Fort Hollis, 2009"])
    said = {"personal_info": {"name": "Dana Whitfield"}, "experience": copy.deepcopy(PROJECT_JOBS[:1]),
            "education": EDUCATION,
            "military": [{"title": "Transportation Management Coordinator Course", "location": "Fort Hollis", "end_date": "2009"}]}
    report = report_of(said, text)
    assert [(m["label"], m["found_under"], m["values"]) for m in report["under_wrong_heading"]] == [
        ("Military service", "EDUCATION", ["Transportation Management Coordinator Course"])]
    # Under a heading of its own it is where it belongs, however the heading is written.
    for heading in ("MILITARY SERVICE", "Military training", "Army schools:"):
        own = text.replace("Transportation Management", heading + "\nTransportation Management")
        assert report_of(said, own)["under_wrong_heading"] == [], heading


# ------------------------------------------------ taken from elsewhere --

def test_a_place_named_in_one_bullet_and_printed_beside_every_employer_is_reported_once():
    text = page().replace("Audited six hundred group health claims a quarter for duplicate payments",
                          "Audited six hundred group health claims a quarter for the unit based in Wichita, KS")
    said = answer(note=" (Contract)")
    said["experience"][1]["responsibilities"][0] = "Audited six hundred group health claims a quarter for the unit based in Wichita, KS"
    for job in said["experience"]:
        job["location"] = "Wichita, KS"
    report = report_of(said, text)
    assert old_keys_are_clean(report), report
    assert len(report["taken_from_elsewhere"]) == 1
    taken = report["taken_from_elsewhere"][0]
    assert taken["label"] == "Job location" and taken["value"] == "Wichita, KS" and taken["count"] == 6
    assert taken["fields"] == [f"experience[{n}].location" for n in range(6)]
    assert taken["found"] == "Audited six hundred group health claims a quarter for the unit based in Wichita, KS"
    assert report["ok"] is False


def test_a_place_written_once_over_two_positions_with_one_employer_belongs_to_both():
    text = "\n".join([
        "Dana Whitfield", "EXPERIENCE", "Harborline Freight, Dayton, OH",
        "Shift Supervisor | Mar 2019 - Present",
        "- Ran the night shift for a cross-dock of forty people",
        "- Cut mis-sorts by a third in the first year",
        "- Trained six dispatchers on the new routing screens",
        "Dispatcher | Jun 2015 - Feb 2019",
        "- Planned two hundred loads a week across four lanes"])
    said = {"personal_info": {"name": "Dana Whitfield"}, "experience": [
        {"title": "Shift Supervisor", "company": "Harborline Freight", "location": "Dayton, OH", "start_date": "Mar 2019",
         "end_date": "Present", "responsibilities": ["Ran the night shift for a cross-dock of forty people",
                                                     "Cut mis-sorts by a third in the first year",
                                                     "Trained six dispatchers on the new routing screens"]},
        {"title": "Dispatcher", "company": "Harborline Freight", "location": "Dayton, OH", "start_date": "Jun 2015",
         "end_date": "Feb 2019", "responsibilities": ["Planned two hundred loads a week across four lanes"]}]}
    report = report_of(said, text)
    assert report["ok"] is True, report


def test_the_home_town_printed_beside_employers_that_give_no_place_is_reported():
    said = answer(note=" (Contract)")
    for job in said["experience"]:
        job["location"] = "Tulsa, OK"
    report = report_of(said, page())
    taken = report["taken_from_elsewhere"]
    assert [(t["label"], t["value"]) for t in taken] == [("Job location", "Tulsa, OK")]
    assert taken[0]["count"] == 6
    assert taken[0]["found"] == "Tulsa, OK | (918) 555-0142 | marisol.okafor@example.com"


def test_a_title_taken_from_the_summary_for_a_job_that_gives_none_is_reported():
    text = page(note="").replace("Records Clerk | Verdigris Clinic", "Verdigris Clinic")
    said = answer()
    said["experience"][5]["title"] = "Claims analyst"       # words of the summary
    report = report_of(said, text)
    assert [(t["label"], t["value"], t["fields"]) for t in report["taken_from_elsewhere"]] == [
        ("Job title", "Claims analyst", ["experience[5].title"])]


CERT_TEXT = "\n".join([
    "Dana Whitfield", "SUMMARY", "Member of the Lakeshore Logistics Institute since 2016.",
    "EXPERIENCE", "Shift Supervisor | Harborline Freight | Mar 2019 - Present",
    "- Ran the night shift for a cross-dock of forty people",
    "- Taught the forklift refresher at Lakeshore Technical College each spring",
    "EDUCATION", "Associate of Applied Science, Logistics, Lakeshore Technical College, 2015",
    "Certificate in Cold Chain Handling, 2017",
    "CERTIFICATIONS", "Certified Dock Safety Lead, 2018",
    "Forklift Instructor", "Tri-County Safety Council, 2020"])


def cert_report(issuer=None, school=None):
    said = {"personal_info": {"name": "Dana Whitfield", "summary": "Member of the Lakeshore Logistics Institute since 2016."},
            "experience": [{"title": "Shift Supervisor", "company": "Harborline Freight", "start_date": "Mar 2019",
                            "end_date": "Present", "responsibilities": [
                                "Ran the night shift for a cross-dock of forty people",
                                "Taught the forklift refresher at Lakeshore Technical College each spring"]}],
            "education": EDUCATION + [{"degree": "Certificate in Cold Chain Handling", "institution": school, "end_date": "2017"}],
            "certifications": [{"name": "Certified Dock Safety Lead", "issuer": issuer, "date": "2018"},
                               {"name": "Forklift Instructor", "issuer": "Tri-County Safety Council", "date": "2020"}]}
    return report_of(said, CERT_TEXT)


def test_an_issuer_the_page_gives_on_the_next_line_and_a_school_on_the_same_line_are_in_place():
    report = cert_report()
    assert report["ok"] is True, report


def test_an_issuer_taken_from_another_part_of_the_file_is_reported():
    report = cert_report(issuer="Lakeshore Logistics Institute")
    assert old_keys_are_clean(report), report
    assert [(t["label"], t["value"], t["where"], t["found"]) for t in report["taken_from_elsewhere"]] == [
        ("Certification issuer", "Lakeshore Logistics Institute", ["Certified Dock Safety Lead"],
         "Member of the Lakeshore Logistics Institute since 2016.")]


def test_an_issuer_borrowed_from_the_certification_below_is_reported():
    report = cert_report(issuer="Tri-County Safety Council")
    assert [(t["value"], t["where"]) for t in report["taken_from_elsewhere"]] == [
        ("Tri-County Safety Council", ["Certified Dock Safety Lead"])]


def test_a_school_given_to_an_entry_that_names_none_is_reported():
    text = CERT_TEXT.replace("Associate of Applied Science, Logistics, Lakeshore Technical College, 2015\n", "")
    said_report = check_fidelity(built({
        "personal_info": {"name": "Dana Whitfield", "summary": "Member of the Lakeshore Logistics Institute since 2016."},
        "experience": [{"title": "Shift Supervisor", "company": "Harborline Freight", "start_date": "Mar 2019",
                        "end_date": "Present", "responsibilities": [
                            "Ran the night shift for a cross-dock of forty people",
                            "Taught the forklift refresher at Lakeshore Technical College each spring"]}],
        "education": [{"degree": "Certificate in Cold Chain Handling", "institution": "Lakeshore Technical College", "end_date": "2017"}],
        "certifications": [{"name": "Certified Dock Safety Lead", "date": "2018"},
                           {"name": "Forklift Instructor", "issuer": "Tri-County Safety Council", "date": "2020"}]}, text), text)
    assert [(t["label"], t["value"], t["where"]) for t in said_report["taken_from_elsewhere"]] == [
        ("School", "Lakeshore Technical College", ["Certificate in Cold Chain Handling"])]
    assert said_report["taken_from_elsewhere"][0]["found"] == \
        "Taught the forklift refresher at Lakeshore Technical College each spring"


# ------------------------------------------------------------- safe and fast --

@pytest.mark.parametrize("resume", [
    {}, {"experience": None}, {"experience": ["text", 7, None]}, {"experience": [{}]},
    {"experience": [{"title": "Nurse", "company": "x", "highlights": "one line", "location": 7}]},
    {"projects": [None, {"name": None, "highlights": [None, 3]}], "military": [{"title": None}], "education": [{"degree": 5}],
     "certifications": [{"issuer": "x"}, "y"]},
])
def test_odd_shapes_do_not_raise(resume):
    for text in ("", "EXPERIENCE\nShift Supervisor | Harborline Freight\n- x\n"):
        report = check_fidelity(resume, text)
        for key in PLACE_KEYS:
            assert report[key] == []


def test_a_long_resume_is_checked_quickly():
    jobs, lines = [], ["Dana Whitfield", "EXPERIENCE"]
    for n in range(40):
        title, company = f"Controller Grade {n}", f"Northgate Foods Depot {n}"
        bullets = [f"Ran cycle counts across cold store {n} aisle {k} and cut write-offs by a fifth every quarter of the year"
                   for k in range(6)]
        lines += [f"{title} | {company} | {1980 + n} - {1981 + n}", *[f"- {b}" for b in bullets]]
        jobs.append({"title": title, "company": company, "start_date": str(1980 + n), "end_date": str(1981 + n),
                     "responsibilities": bullets})
    text = "\n".join(lines)
    assert len(text) > 25000
    resume = built({"personal_info": {"name": "Dana Whitfield"}, "experience": jobs}, text)
    started = time.perf_counter()
    report = check_fidelity(resume, text)
    assert time.perf_counter() - started < 3
    assert report["ok"] is True, {key: report[key] for key in PLACE_KEYS}


# ------------------------------------------------------- holding back --

HELD_BACK = "\n".join([
    "Dana Whitfield", "EXPERIENCE",
    "Shift Supervisor | Harborline Freight | 2019 - 2021",
    "- Promoted in 2021 after running the night shift for a cross-dock of forty people",
    "- Cut mis-sorts by a third in the first year",
    "Inventory Controller | Northgate Foods | 2015 - 2019",
    "- Ran cycle counts across three cold stores",
    "SKILLS", "Forklift, Kronos"])


def held_back(first_bullet, text=HELD_BACK, skills=("Forklift", "Kronos")):
    said = {"personal_info": {"name": "Dana Whitfield"}, "experience": [
        {"title": "Shift Supervisor", "company": "Harborline Freight", "start_date": "2019", "end_date": "2021",
         "responsibilities": [first_bullet, "Cut mis-sorts by a third in the first year"]},
        {"title": "Inventory Controller", "company": "Northgate Foods", "start_date": "2015", "end_date": "2019",
         "responsibilities": ["Ran cycle counts across three cold stores"]}],
        "skills": [{"name": skill} for skill in skills]}
    return report_of(said, text)


def test_a_reworded_bullet_under_a_heading_is_not_taken_for_part_of_the_heading():
    # The bullet names a year of the job, and the result words it differently,
    # so it cannot be found on the page. Its line is still a bullet's line.
    text = HELD_BACK.replace("- Promoted in 2021", "- Was promoted in 2021")
    report = held_back("Got promoted in 2021 after running the night shift for a cross-dock of forty people", text=text)
    assert [entry["field"] for entry in report["changed"]] == ["experience[0].highlights[0]"]
    assert report["missing"] == []
    assert report["lost_from_headings"] == [], report["lost_from_headings"]


def test_a_skill_the_page_sets_beside_a_heading_is_not_a_piece_of_the_heading():
    # A sidebar read straight across puts its words on the heading's line.
    text = HELD_BACK.replace("| 2019 - 2021", "| 2019 - 2021 | Forklift").replace("| 2015 - 2019", "| 2015 - 2019 | Kronos")
    report = held_back("Promoted in 2021 after running the night shift for a cross-dock of forty people", text=text)
    assert report["lost_from_headings"] == [], report["lost_from_headings"]
    # The same word, when the result holds it nowhere as a value of its own, is a lost piece.
    report = held_back("Promoted in 2021 after running the night shift for a cross-dock of forty people", text=text, skills=("Kronos",))
    assert [lost["text"] for lost in report["lost_from_headings"]] == ["Forklift"]


def test_when_most_jobs_have_bullets_out_of_place_the_page_is_not_understood_and_nothing_is_said():
    # A page read with every job's duties ahead of its heading.
    lines = []
    said = {"personal_info": {"name": "Dana Whitfield"}, "experience": []}
    for title, company, _business, start, end, bullets in JOBS[:4]:
        lines += [f"- {bullet}" for bullet in bullets] + [f"{title} | {company} | {start} - {end}"]
        said["experience"].append({"title": title, "company": company, "start_date": start, "end_date": end,
                                   "responsibilities": list(bullets)})
    text = "Dana Whitfield\nEXPERIENCE\n" + "\n".join(lines)
    assert report_of(said, text)["under_wrong_heading"] == []


def test_a_school_a_few_lines_under_its_degree_is_in_place():
    text = "\n".join([
        "Dana Whitfield", "EXPERIENCE", "Shift Supervisor | Harborline Freight | Mar 2019 - Present",
        "- Ran the night shift for a cross-dock of forty people",
        "EDUCATION", "Associate of Applied Science", "Concentration in Logistics", "Graduated with honors, 2015",
        "Lakeshore Technical College"])
    said = {"personal_info": {"name": "Dana Whitfield"}, "experience": copy.deepcopy(PROJECT_JOBS[:1]),
            "education": [{"institution": "Lakeshore Technical College", "degree": "Associate of Applied Science", "end_date": "2015"}]}
    assert report_of(said, text)["taken_from_elsewhere"] == []


def test_an_employer_that_is_a_school_does_not_vouch_for_a_degree_two_lines_below_it():
    text = "\n".join([
        "Dana Whitfield", "EXPERIENCE", "Forklift Instructor | Lakeshore Technical College | Mar 2019 - Present",
        "EDUCATION", "Certificate in Cold Chain Handling, 2017"])
    said = {"personal_info": {"name": "Dana Whitfield"},
            "experience": [{"title": "Forklift Instructor", "company": "Lakeshore Technical College",
                            "start_date": "Mar 2019", "end_date": "Present"}],
            "education": [{"institution": "Lakeshore Technical College", "degree": "Certificate in Cold Chain Handling", "end_date": "2017"}]}
    assert [(t["label"], t["value"]) for t in report_of(said, text)["taken_from_elsewhere"]] == [
        ("School", "Lakeshore Technical College")]


# ------------------------------------------------- after the last job --

LAST_JOB = "\n".join([
    "Dana Whitfield", "EXPERIENCE",
    "Shift Supervisor | Harborline Freight | Mar 2019 - Present",
    "- Ran the night shift for a cross-dock of forty people",
    "KEY ACHIEVEMENTS",
    "- Cut mis-sorts by a third in the first year",
    "PROJECTS",
    "Dock Door Scheduler: Replaced the paper door board with a shared schedule",
    "EDUCATION",
    "Associate of Applied Science, Logistics, Lakeshore Technical College, 2015",
    "Certificate in Cold Chain Handling, Dayton Career Institute, 2017"])
TWO_SCHOOLS = [{"institution": "Lakeshore Technical College", "degree": "Associate of Applied Science",
                "field_of_study": "Logistics", "end_date": "2015"},
               {"institution": "Dayton Career Institute", "degree": "Certificate in Cold Chain Handling", "end_date": "2017"}]


def last_job(bullets, projects, education=TWO_SCHOOLS):
    return report_of({"personal_info": {"name": "Dana Whitfield"}, "education": copy.deepcopy(education), "projects": projects,
                      "experience": [{"title": "Shift Supervisor", "company": "Harborline Freight", "start_date": "Mar 2019",
                                      "end_date": "Present", "responsibilities": bullets}]}, LAST_JOB)


def test_a_heading_inside_the_last_job_does_not_end_it():
    report = last_job(["Ran the night shift for a cross-dock of forty people", "Cut mis-sorts by a third in the first year"],
                      [{"name": "Dock Door Scheduler", "description": "Replaced the paper door board with a shared schedule"}])
    assert report["under_wrong_heading"] == [] and report["taken_from_elsewhere"] == [], report


def test_a_projects_text_printed_as_a_duty_of_the_only_job_is_reported():
    report = last_job(["Ran the night shift for a cross-dock of forty people", "Cut mis-sorts by a third in the first year",
                       "Replaced the paper door board with a shared schedule"], [{"name": "Dock Door Scheduler"}])
    assert [(m["label"], m["found_under"], m["values"]) for m in report["under_wrong_heading"]] == [
        ("Bullets under Shift Supervisor at Harborline Freight", "PROJECTS", ["Replaced the paper door board with a shared schedule"])]


def test_schools_swapped_between_two_degrees_on_neighbouring_lines_are_reported():
    swapped = copy.deepcopy(TWO_SCHOOLS)
    swapped[0]["institution"], swapped[1]["institution"] = swapped[1]["institution"], swapped[0]["institution"]
    report = last_job(["Ran the night shift for a cross-dock of forty people", "Cut mis-sorts by a third in the first year"],
                      [{"name": "Dock Door Scheduler", "description": "Replaced the paper door board with a shared schedule"}],
                      education=swapped)
    assert old_keys_are_clean(report), report
    assert [(t["value"], t["where"]) for t in report["taken_from_elsewhere"]] == [
        ("Dayton Career Institute", ["Associate of Applied Science"]),
        ("Lakeshore Technical College", ["Certificate in Cold Chain Handling"])]


# ------------------------------------------------ finding a job on the page --

def test_a_short_job_between_two_headings_is_not_swallowed_by_the_heading_below_it():
    """The employer of the job above stands two lines over this job's title.
    The job is still placed where its own title and employer stand together."""
    text = "\n".join([
        "Dana Whitfield", "EXPERIENCE",
        "Shift Supervisor, Harborline Freight, Dayton, OH, 2019 - 2021", "- Ran night shifts",
        "Dispatcher, Harborline Freight, Dayton, OH, 2017 - 2019", "- Planned outbound loads",
        "Inventory Controller, Northgate Foods, Toledo, OH, 2015 - 2017", "- Ran cycle counts"])
    said = {"personal_info": {"name": "Dana Whitfield"}, "experience": [
        {"title": title, "company": company, "location": place, "start_date": start, "end_date": end, "responsibilities": [bullet]}
        for title, company, place, start, end, bullet in (
            ("Shift Supervisor", "Harborline Freight", "Dayton, OH", "2019", "2021", "Ran night shifts"),
            ("Dispatcher", "Harborline Freight", "Dayton, OH", "2017", "2019", "Planned outbound loads"),
            ("Inventory Controller", "Northgate Foods", "Toledo, OH", "2015", "2017", "Ran cycle counts"))]}
    report = report_of(said, text)
    assert report["ok"] is True, {key: report[key] for key in PLACE_KEYS}
    # And a bullet moved up one job is still seen.
    said["experience"][0]["responsibilities"].append(said["experience"][1]["responsibilities"].pop())
    moved = report_of(said, text)["under_wrong_heading"]
    assert [(m["found_under"], m["values"]) for m in moved] == [("Dispatcher at Harborline Freight", ["Planned outbound loads"])]


def test_an_issuer_two_lines_under_its_certification_with_a_note_between_is_in_place():
    text = CERT_TEXT.replace("Forklift Instructor\n", "Forklift Instructor\nValid through 2026, renewed twice\n")
    said = {"personal_info": {"name": "Dana Whitfield"},
            "certifications": [{"name": "Certified Dock Safety Lead", "date": "2018"},
                               {"name": "Forklift Instructor", "issuer": "Tri-County Safety Council", "date": "2020"}]}
    assert report_of(said, text)["taken_from_elsewhere"] == []


def test_a_sidebar_read_between_the_pages_of_the_last_job_does_not_end_it():
    """A page with a sidebar is read a page at a time. When the last job runs
    over the page break, the sidebar's headings stand between its bullets."""
    text = "\n".join([
        "Dana Whitfield", "EXPERIENCE",
        "Shift Supervisor | Harborline Freight | Mar 2019 - Present",
        "- Ran the night shift for a cross-dock of forty people",
        "SKILLS", "Forklift", "Kronos",
        "EDUCATION", "Associate of Applied Science, Logistics", "Lakeshore Technical College, 2015",
        "LANGUAGES", "English", "Spanish",
        "- Cut mis-sorts by a third in the first year",
        "- Trained six dispatchers on the new routing screens"])
    said = {"personal_info": {"name": "Dana Whitfield"}, "education": EDUCATION,
            "skills": [{"name": "Forklift"}, {"name": "Kronos"}], "languages": [{"name": "English"}, {"name": "Spanish"}],
            "experience": [{"title": "Shift Supervisor", "company": "Harborline Freight", "start_date": "Mar 2019",
                            "end_date": "Present", "responsibilities": [
                                "Ran the night shift for a cross-dock of forty people",
                                "Cut mis-sorts by a third in the first year",
                                "Trained six dispatchers on the new routing screens"]}]}
    report = report_of(said, text)
    assert report["ok"] is True, report


def test_projects_under_a_heading_every_employer_carries_stand_under_the_employers():
    text = PROJECT_TEXT.replace("Project: Dock Door Scheduler", "Key Projects:\nDock Door Scheduler") \
                       .replace("Project: Yard Audit", "Yard Audit") \
                       .replace("Project: Freezer Slotting", "Key Projects:\nFreezer Slotting")
    said = {"personal_info": {"name": "Dana Whitfield"}, "experience": copy.deepcopy(PROJECT_JOBS),
            "projects": copy.deepcopy(PROJECTS), "education": EDUCATION}
    report = report_of(said, text)
    assert [(m["found_under"], m["values"]) for m in report["under_wrong_heading"]] == [
        ("Shift Supervisor at Harborline Freight", ["Dock Door Scheduler", "Yard Audit"]),
        ("Inventory Controller at Northgate Foods", ["Freezer Slotting"])]


def test_a_projects_section_read_between_two_jobs_is_a_section_of_its_own():
    """One heading, once on the page. It may be a sidebar read between the
    pages of the work history, and then the projects are where they belong."""
    text = "\n".join([
        "Dana Whitfield", "EXPERIENCE",
        "Shift Supervisor | Harborline Freight | Mar 2019 - Present",
        "- Ran the night shift for a cross-dock of forty people",
        "PROJECTS", "Dock Door Scheduler", "- Replaced the paper door board with a shared schedule",
        "Yard Audit", "- Counted every trailer in the yard twice a week",
        "Inventory Controller | Northgate Foods | Jun 2015 - Feb 2019",
        "- Ran cycle counts across three cold stores"])
    said = {"personal_info": {"name": "Dana Whitfield"}, "experience": copy.deepcopy(PROJECT_JOBS),
            "projects": copy.deepcopy(PROJECTS[:2])}
    report = report_of(said, text)
    assert report["under_wrong_heading"] == [] and report["ok"], report


@pytest.mark.parametrize("heading", ["Technical projects", "Side projects and open source", "What I built:"])
def test_a_heading_in_ordinary_letters_over_the_projects_is_still_a_heading(heading):
    lines = [line for line in PROJECT_TEXT.split("\n") if not line.startswith(("Project:", "- Replaced", "- Counted", "- Moved", "EDUCATION", "Associate"))]
    text = "\n".join(lines + [heading, "Dock Door Scheduler", "- Replaced the paper door board with a shared schedule",
                              "Yard Audit", "- Counted every trailer in the yard twice a week"])
    said = {"personal_info": {"name": "Dana Whitfield"}, "experience": copy.deepcopy(PROJECT_JOBS),
            "projects": copy.deepcopy(PROJECTS[:2])}
    assert report_of(said, text)["under_wrong_heading"] == []


# ------------------------------- a school by name only, printed as service --

def school_as_service(field, capitals, heading=None):
    """Education lists two schools. The second is a name on a line of its
    own, set like the first school's name, with no degree, dates or place.
    The result keeps one school and prints the other as a military entry."""
    first, second = "Lakeshore Technical College", "Northgate Career Institute"
    shown = (lambda name: name.upper()) if capitals else (lambda name: name)
    lines = ["Dana Whitfield", "EXPERIENCE", "Shift Supervisor | Harborline Freight | Mar 2019 - Present",
             "- Ran the night shift for a cross-dock of forty people",
             "EDUCATION", shown(first), "Associate of Applied Science, Logistics, 2015"]
    lines += ([heading] if heading else []) + [shown(second)]
    text = "\n".join(lines)
    said = {"personal_info": {"name": "Dana Whitfield"}, "experience": copy.deepcopy(PROJECT_JOBS[:1]),
            "education": [{"institution": first, "degree": "Associate of Applied Science", "field_of_study": "Logistics",
                           "end_date": "2015"}],
            "military": [{field: second}]}
    resume = built(said, text)
    assert [entry.get(field) for entry in resume["military"]] == [second]
    return check_fidelity(resume, text)


@pytest.mark.parametrize("field", ["title", "branch", "rank"])
@pytest.mark.parametrize("capitals", [True, False], ids=["capitals", "ordinary letters"])
def test_a_school_named_on_a_line_of_its_own_and_printed_as_military_service_is_reported(field, capitals):
    report = school_as_service(field, capitals)
    assert old_keys_are_clean(report), report
    assert [(m["label"], m["found_under"], m["values"], m["fields"]) for m in report["under_wrong_heading"]] == [
        ("Military service", "EDUCATION", ["Northgate Career Institute"], ["military[0]"])]


@pytest.mark.parametrize("heading", ["MILITARY SERVICE", "DEPLOYMENTS", "Service schools"])
def test_the_same_name_under_a_heading_of_its_own_is_left_alone(heading):
    assert school_as_service("title", True, heading=heading)["under_wrong_heading"] == []
