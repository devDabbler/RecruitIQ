"""Lines that head other lines: a table's column headings, a heading the
lists did not know, a sentence that ends in a colon over a list, a label
over a group of certificates, and a word in brackets after a certificate's
name.

Seen together on one real resume, eleven things to look at, of which eight
came from these five:

* "Business Area | Description" over a table of skills, and "Project
  Summary | Role / Responsibilities" over the projects, were lines of the
  original called missing. They are column headings.
* "Trainings and certificates" was called missing. It is a heading.
* A sentence ending in a colon stood over a list of classes. The model
  made a section of the list under a heading of its own, "Coursework",
  which the page does not write, and left the sentence out: two things to
  look at for one list. The sentence is the list's heading.
* A label ending in a colon stood over three certificates, and the three
  were given the issuer it names. That was reported as an issuer taken
  from another entry, because the label was held as a certificate too.
* "(trained)" and "(certified)" after two certificates' names were left
  out. They say what kind of claim the certificate is.

No AI and no database. Everyone here is made up.
"""
import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.fidelity import certificates_with_what_stands_after_them, check_fidelity, headings_over_lists, reads_as_heading
from backend.utils.resume_parsing.result_builder import resume_from_extraction

HEAD = ["Odalys Brennecke", "Leeds | odalys.brennecke@mailbox.test", ""]
JOB = ["EXPERIENCE", "Business Analyst | Calder Mutual | 2019 - Present", "- Runs the claims workshops for four regional offices", ""]
SCHOOL = ["EDUCATION", "MSc in Statistics, University of Wharfedale, 2018"]


def answer(**more):
    said = {
        "personal_info": {"name": "Odalys Brennecke", "email": "odalys.brennecke@mailbox.test", "location": "Leeds"},
        "experience": [{"title": "Business Analyst", "company": "Calder Mutual", "start_date": "2019", "end_date": "Present",
                        "responsibilities": ["Runs the claims workshops for four regional offices"]}],
        "education": [{"institution": "University of Wharfedale", "degree": "MSc in Statistics", "end_date": "2018"}],
    }
    said.update(more)
    return said


def built(said, text):
    return resume_from_extraction(ExtractionContract.model_validate(said).model_dump(), text).to_dict()


def report_of(said, lines):
    text = "\n".join(lines) + "\n"
    return check_fidelity(built(said, text), text)


def looked_at(report):
    """What a person is asked to look at: every list but the lines that are not content."""
    lists = ("changed", "not_found", "misplaced", "taken_from_elsewhere", "limits_dropped", "lost_from_tables", "under_wrong_heading",
             "lost_from_headings", "made_from_own_words")
    return {name: report[name] for name in lists if report.get(name)} | (
        {"missing": [entry["text"] for entry in report["missing"] if not entry.get("kind")]}
        if any(not entry.get("kind") for entry in report["missing"]) else {})


# ---------------------------------------------------------------------------
# A table's column headings
# ---------------------------------------------------------------------------
AREAS = ["SKILLS", "Business Area | Description",
         "Insurance claims | Maps the claims process end to end and writes the rules the adjusters work to every day",
         "Policy pricing | Builds the rating tables with the actuaries and tests each change against the book of last year", ""]
SKILLS = [{"name": "Insurance claims: Maps the claims process end to end and writes the rules the adjusters work to every day"},
          {"name": "Policy pricing: Builds the rating tables with the actuaries and tests each change against the book of last year"}]


def test_column_headings_under_a_sections_heading_are_not_a_missing_line():
    report = report_of(answer(skills=SKILLS), HEAD + AREAS + JOB + SCHOOL)
    assert looked_at(report) == {}, looked_at(report)
    assert [(entry["text"], entry["kind"]) for entry in report["missing"]] == [("Business Area | Description", "heading")]
    assert report["ok"] is True


def test_the_same_column_headings_written_again_lower_down_are_not_one_either():
    """A table that runs over a page is headed again on the next."""
    projects = ["SELECTED PROJECTS", "Project Summary | Role / Responsibilities", "Claims desk rebuild for a regional insurer",
                "- Wrote the acceptance tests for the claims desk", "Project Summary | Role / Responsibilities", "Rating engine move",
                "- Moved the rating tables to the new engine"]
    said = answer(projects=[{"name": "Claims desk rebuild for a regional insurer", "highlights": ["Wrote the acceptance tests for the claims desk"]},
                            {"name": "Rating engine move", "highlights": ["Moved the rating tables to the new engine"]}])
    report = report_of(said, HEAD + JOB + SCHOOL + [""] + projects)
    assert looked_at(report) == {}, looked_at(report)
    assert {entry.get("kind") for entry in report["missing"]} == {"heading"}


@pytest.mark.parametrize("line", [
    "Training Manager | Calder Mutual | 2016 - 2019",        # a job: a figure, and an employer that is no heading's word
    "Reporting Analyst | Scioto Freight",                    # two cells with no word of a heading in them
    "Project Coordinator | Skills Coach",                    # a word of a heading in each, but not under a section's heading
])
def test_a_row_that_is_content_is_still_a_missing_line(line):
    report = report_of(answer(), HEAD + JOB + ["Earlier work at the same office", line, ""] + SCHOOL)
    assert line in [entry["text"] for entry in report["missing"] if not entry.get("kind")]


def test_a_row_of_content_right_under_a_heading_is_still_a_missing_line():
    lines = HEAD + JOB + ["EARLIER WORK", "Reporting Analyst | Scioto Freight", ""] + SCHOOL
    assert "Reporting Analyst | Scioto Freight" in looked_at(report_of(answer(), lines))["missing"]


# ---------------------------------------------------------------------------
# A heading the lists did not know
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("line", ["Trainings and certificates", "Seminars and Workshops", "Conferences", "Accreditations"])
def test_more_words_that_only_ever_head_a_section(line):
    assert reads_as_heading(line)
    report = report_of(answer(certifications=[{"name": "Lean Six Sigma Green Belt"}]), HEAD + JOB + SCHOOL + [line, "- Lean Six Sigma Green Belt"])
    # A line of one word is not reported at all; a longer one is reported as a heading, which is nothing to look at.
    assert looked_at(report) == {} and [entry["kind"] for entry in report["missing"]] == (["heading"] if " " in line else [])


# ---------------------------------------------------------------------------
# A sentence that ends in a colon over a list
# ---------------------------------------------------------------------------
OVER = "During the study of statistics completed among other classes:"
CLASSES = SCHOOL + [OVER, "- Survival Analysis", "- Bayesian Methods of Inference"]
OWN_WORDS = [{"heading": "Coursework", "entries": [{"lines": ["Survival Analysis", "Bayesian Methods of Inference"]}]}]


def test_a_list_under_a_heading_of_the_models_own_takes_the_line_that_stands_over_it():
    text = "\n".join(HEAD + JOB + CLASSES) + "\n"
    resume = built(answer(other_sections=OWN_WORDS), text)
    assert [section["heading"] for section in resume["other_sections"]] == [OVER.rstrip(":")]
    report = check_fidelity(resume, text)
    assert looked_at(report) == {} and report["ok"] is True, looked_at(report)


def test_before_that_it_was_two_things_to_look_at():
    """Checked as the model gave it: a heading the page does not write, and
    a line of the page that is in no part of the result."""
    text = "\n".join(HEAD + JOB + CLASSES) + "\n"
    resume = built(answer(other_sections=OWN_WORDS), "")
    said = looked_at(check_fidelity(resume, text))
    assert [entry["field"] for entry in said["not_found"]] == ["other_sections[0].heading"] and said["missing"] == [OVER]


def test_each_entry_one_line_is_read_the_same_way():
    one_each = [{"heading": "Coursework", "entries": [{"title": "Survival Analysis"}, {"title": "Bayesian Methods of Inference"}]}]
    text = "\n".join(HEAD + JOB + CLASSES) + "\n"
    assert built(answer(other_sections=one_each), text)["other_sections"][0]["heading"] == OVER.rstrip(":")


@pytest.mark.parametrize("lines, heading", [
    (SCHOOL + ["COURSEWORK", "- Survival Analysis", "- Bayesian Methods of Inference"], "Coursework"),          # the page has the heading
    (SCHOOL + ["Survival Analysis", "Bayesian Methods of Inference"], "Coursework"),                            # no line over the list ends in a colon
    (SCHOOL + [OVER, "", "A paragraph about something else stands here.", "- Survival Analysis", "- Bayesian Methods of Inference"], "Coursework"),
    (SCHOOL + ["- Thesis on tidal flow models:", "- Survival Analysis", "- Bayesian Methods of Inference"], "Coursework"),  # a bullet is one of the list
])
def test_a_heading_is_only_taken_from_the_line_right_over_the_list(lines, heading):
    text = "\n".join(HEAD + JOB + lines) + "\n"
    assert built(answer(other_sections=OWN_WORDS), text)["other_sections"][0]["heading"] == heading


def test_headings_over_lists_says_which_and_changes_nothing_without_the_page():
    sections = [{"heading": "Coursework", "entries": [{"lines": ["Survival Analysis"]}]}, {"heading": "Education", "entries": []}]
    assert headings_over_lists("\n".join(CLASSES), sections) == {0: OVER.rstrip(":")}
    assert headings_over_lists("", sections) == {}


# ---------------------------------------------------------------------------
# A label over a group of certificates
# ---------------------------------------------------------------------------
GROUP = ["CERTIFICATES", "- Lean Six Sigma Green Belt", "- Harbourline ACE certification (claims core systems):",
         "Certification Claims Desk - Professional 9.0 Configuration", "Harbourline certification - Policy Desk 9.0",
         "Analyst", "Harbourline certification - Billing Desk 9.0"]
NAMED = [{"name": "Lean Six Sigma Green Belt"}, {"name": "Harbourline ACE certification (claims core systems)"},
         {"name": "Certification Claims Desk - Professional 9.0 Configuration", "issuer": "Harbourline ACE"},
         {"name": "Harbourline certification - Policy Desk 9.0 Analyst", "issuer": "Harbourline ACE"},
         {"name": "Harbourline certification - Billing Desk 9.0", "issuer": "Harbourline ACE"}]


def test_an_issuer_named_by_the_label_over_a_group_is_those_certificates_issuer():
    report = report_of(answer(certifications=NAMED), HEAD + JOB + SCHOOL + [""] + GROUP)
    assert looked_at(report) == {}, looked_at(report)


def test_an_issuer_from_the_line_of_another_certificate_is_still_reported():
    """The line it is taken from must end in a colon, and stand over it."""
    plain = [line.rstrip(":") for line in GROUP]
    said = looked_at(report_of(answer(certifications=NAMED), HEAD + JOB + SCHOOL + [""] + plain))
    assert sorted(said["taken_from_elsewhere"][0]["fields"]) == ["certifications[2].issuer", "certifications[3].issuer", "certifications[4].issuer"]
    under = GROUP[:2] + GROUP[3:] + [GROUP[2]]
    said = looked_at(report_of(answer(certifications=NAMED), HEAD + JOB + SCHOOL + [""] + under))
    assert "taken_from_elsewhere" in said


def test_a_label_does_not_reach_past_the_next_label():
    two = GROUP + ["- Tidewater Institute courses:", "Statistics for Underwriters"]
    named = NAMED + [{"name": "Tidewater Institute courses"}, {"name": "Statistics for Underwriters", "issuer": "Harbourline ACE"}]
    said = looked_at(report_of(answer(certifications=named), HEAD + JOB + SCHOOL + [""] + two))
    assert [entry["fields"] for entry in said["taken_from_elsewhere"]] in (["certifications[6].issuer"], [["certifications[6].issuer"]])


# ---------------------------------------------------------------------------
# What a certificate's line writes in brackets after its name
# ---------------------------------------------------------------------------
KINDS = ["CERTIFICATES", "- Scrum Foundations Professional (trained)", "- Lean Six Sigma Green Belt (certified)",
         "- Underwriting Essentials (Tidewater Institute)", "- Claims Law Update (2021)", "- Data Protection for Insurers"]
BARE = [{"name": "Scrum Foundations Professional"}, {"name": "Lean Six Sigma Green Belt"},
        {"name": "Underwriting Essentials", "issuer": "Tidewater Institute"}, {"name": "Claims Law Update", "date": "2021"},
        {"name": "Data Protection for Insurers"}]


def test_a_word_in_brackets_after_a_certificates_name_is_kept_with_the_name():
    text = "\n".join(HEAD + JOB + SCHOOL + [""] + KINDS) + "\n"
    resume = built(answer(certifications=BARE), text)
    assert [cert["name"] for cert in resume["certifications"]] == [
        "Scrum Foundations Professional (trained)", "Lean Six Sigma Green Belt (certified)", "Underwriting Essentials", "Claims Law Update",
        "Data Protection for Insurers"]
    report = check_fidelity(resume, text)
    assert looked_at(report) == {} and report["ok"] is True, looked_at(report)


def test_before_that_the_words_were_reported_as_dropped():
    text = "\n".join(HEAD + JOB + SCHOOL + [""] + KINDS) + "\n"
    said = looked_at(check_fidelity(built(answer(certifications=BARE), ""), text))
    assert sorted(entry["word"] for entry in said["limits_dropped"]) == ["certified", "trained"]


@pytest.mark.parametrize("line, held", [
    ("- Scrum Foundations Professional (trained) and coaching", {"name": "Scrum Foundations Professional"}),      # more after the brackets
    ("- Scrum Foundations Professional (https://example.test/verify/AB12)", {"name": "Scrum Foundations Professional"}),   # a web address
    ("- Advanced Scrum Foundations Professional (trained)", {"name": "Scrum Foundations Professional"}),         # not the whole of the name
    ("- Scrum Foundations Professional (trained)", {"name": "Scrum Foundations Professional (trained)"}),        # kept already
    ("- Scrum Foundations Professional (Tidewater Institute, 2020)", {"name": "Scrum Foundations Professional", "issuer": "Tidewater Institute", "date": "2020"}),
])
def test_only_what_the_certificate_does_not_hold_and_only_the_whole_line(line, held):
    assert certificates_with_what_stands_after_them("CERTIFICATES\n" + line + "\n", [held]) == {}


def test_two_certificates_of_one_name_are_left_alone():
    """Which line is whose cannot be told."""
    lines = "CERTIFICATES\n- Scrum Foundations Professional (trained)\n- Scrum Foundations Professional (certified)\n"
    assert certificates_with_what_stands_after_them(lines, [{"name": "Scrum Foundations Professional"}] * 2) == {}
    assert certificates_with_what_stands_after_them("", BARE) == {}
