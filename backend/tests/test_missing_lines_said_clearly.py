"""A missing line said so that it can be acted on.

Seen on a real resume, where four findings were really two losses and a
false alarm: a sentence that ran over two lines of the page was reported
twice, the second time as a fragment nobody could place; a line of which
the first half was printed was shown whole, with nothing to say which half
was not; and a result that said "Jan 2004" was called a rewording of an
original that says "Jan - Jun 2004".

No AI and no database. Everyone here is made up.
"""
import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.fidelity import _dates_in, check_fidelity
from backend.utils.resume_parsing.result_builder import resume_from_extraction

HEAD = ["Odalys Ferreira", "Thunder Bay, ON | odalys.ferreira@mailbox.test", ""]
JOB = ["EXPERIENCE", "Survey Party Chief | Kaministiquia Geomatics | Mar 2016 - Present",
       "- Ran the boundary surveys for nine townships over three field seasons", ""]
SCHOOL = ["EDUCATION", "Nipigon Technical University | Thunder Bay, Ontario | 2001 - 2005",
          "Bachelor of Science - Geomatics (Major) and Geology - Graduated with distinction, Captain of the university chess team", "",
          "Certificate: Northern Hydrographic College | Churchill, Manitoba | 2006 - 2008",
          "Among the first surveyors in the province to hold the full offshore charting licence of the national tide",
          "and current survey office.", ""]


def page(school=SCHOOL, extra=()):
    return "\n".join(HEAD + JOB + list(school) + list(extra)) + "\n"


def answer(education=None, **more):
    return {
        "personal_info": {"name": "Odalys Ferreira", "email": "odalys.ferreira@mailbox.test", "location": "Thunder Bay, ON"},
        "experience": [{"title": "Survey Party Chief", "company": "Kaministiquia Geomatics", "start_date": "Mar 2016",
                        "end_date": "Present",
                        "responsibilities": ["Ran the boundary surveys for nine townships over three field seasons"]}],
        "education": education if education is not None else [
            {"institution": "Nipigon Technical University", "location": "Thunder Bay, Ontario", "degree": "Bachelor of Science",
             "field_of_study": "Geomatics (Major) and Geology", "start_date": "2001", "end_date": "2005"},
            {"institution": "Northern Hydrographic College", "location": "Churchill, Manitoba", "degree": "Certificate",
             "start_date": "2006", "end_date": "2008"}],
        **more,
    }


def report_of(said, text):
    return check_fidelity(resume_from_extraction(ExtractionContract.model_validate(said).model_dump(), text).to_dict(), text)


# ------------------------------------------------ a sentence over two lines --

def test_a_sentence_that_runs_over_two_lines_is_one_finding():
    missing = report_of(answer(), page())["missing"]
    sentence = [entry for entry in missing if entry["text"].startswith("Among the first")]
    assert len(sentence) == 1
    assert sentence[0]["text"] == ("Among the first surveyors in the province to hold the full offshore charting licence of the "
                                   "national tide and current survey office.")
    assert sentence[0]["lines"] == SCHOOL[5:7]
    assert "lost" not in sentence[0]
    # The fragment is not a finding of its own.
    assert not any(entry["text"] == "and current survey office." for entry in missing)


def test_the_last_word_of_a_sentence_alone_on_its_line_is_shown_with_it():
    school = SCHOOL[:5] + ["Among the first surveyors in the province to hold the full offshore charting licence of the national",
                           "office.", ""]
    [entry] = [e for e in report_of(answer(), page(school))["missing"] if e["text"].startswith("Among the first")]
    assert entry["text"].endswith("of the national office.")


def test_two_lines_that_are_two_things_stay_two_findings():
    """Neither a line that ends its sentence, nor one followed by a new
    bullet, a labelled line or a line that begins with a capital."""
    extra = ["AWARDS", "Named party chief of the year by the Northern Survey Council.", "also cited by the council for mentoring.",
             "- Won the Superior field cup for traverses closed", "- twice a finalist for the Nipigon service medal",
             "Tools: Starnet, Mapline, Fieldbook", "Languages: Swedish, Cree", ""]
    missing = [entry["text"] for entry in report_of(answer(), page(extra=extra))["missing"]]
    for line in ("Named party chief of the year by the Northern Survey Council.", "also cited by the council for mentoring.",
                 "Won the Superior field cup for traverses closed", "twice a finalist for the Nipigon service medal"):
        assert line in missing, missing
    assert not any("Starnet" in text and "Swedish" in text for text in missing)


# ------------------------------------------------ the part that is not there --

def test_a_line_half_printed_says_which_half_is_not():
    [entry] = [e for e in report_of(answer(), page())["missing"] if e["text"].startswith("Bachelor of Science")]
    assert entry["text"] == SCHOOL[2]
    assert entry["lost"] == "Graduated with distinction, Captain of the university chess team"


def test_the_part_may_be_at_the_start_of_the_line():
    school = SCHOOL[:2] + ["Graduated with distinction, Captain of the university chess team - Bachelor of Science, Geomatics (Major) and Geology", ""]
    [entry] = [e for e in report_of(answer(), page(school))["missing"] if "Bachelor of Science" in e["text"]]
    assert entry["lost"] == "Graduated with distinction, Captain of the university chess team"


def test_a_line_that_is_nowhere_in_the_result_has_no_part():
    extra = ["AWARDS", "Named party chief of the year by the Northern Survey Council in two seasons running", ""]
    [entry] = [e for e in report_of(answer(), page(extra=extra))["missing"] if e["text"].startswith("Named party chief")]
    assert "lost" not in entry


def test_a_bullet_whose_second_line_is_gone_says_so_as_one_finding():
    """Printed as far as the end of the first line of the page: what is not
    there is the rest of the sentence."""
    job = JOB[:2] + ["- Ran the boundary surveys for nine townships over three field seasons while also",
                     "setting the first two control networks the firm ever built in Nunavut", ""]
    [entry] = [e for e in check_fidelity(
        resume_from_extraction(ExtractionContract.model_validate(answer()).model_dump(), "").to_dict(),
        "\n".join(HEAD + job + SCHOOL) + "\n")["missing"] if "Nunavut" in e["text"]]
    assert entry["text"].startswith("Ran the boundary surveys") and entry["text"].endswith("in Nunavut")
    assert entry["lost"] == "while also setting the first two control networks the firm ever built in Nunavut"


# ------------------------------------------------ a month that shares its year --

@pytest.mark.parametrize("written", ["Jan - Jun 2004", "Jan – Jun 2004", "January to June 2004", "Jan. - Jun. 2004", "Jan-Jun 2004"])
def test_a_month_that_shares_its_year_with_the_next_is_that_month_of_that_year(written):
    dates, _years = _dates_in(f"Field term | Kiruna | {written}")
    assert (2004, 1) in dates and (2004, 6) in dates


def test_a_result_that_gives_the_first_month_its_year_is_not_a_rewording():
    school = ["EDUCATION", "Kiruna Mining School | Kiruna, Sweden | Jan - Jun 2004", "Field term in mine surveying", ""]
    said = answer(education=[{"institution": "Kiruna Mining School", "location": "Kiruna, Sweden",
                              "degree": "Field term in mine surveying", "start_date": "Jan 2004", "end_date": "Jun 2004"}])
    report = report_of(said, page(school))
    assert report["changed"] == [] and report["ok"] is True, report


def test_a_month_the_page_does_not_give_is_still_reported():
    school = ["EDUCATION", "Kiruna Mining School | Kiruna, Sweden | Jan - Jun 2004", "Field term in mine surveying", ""]
    said = answer(education=[{"institution": "Kiruna Mining School", "location": "Kiruna, Sweden",
                              "degree": "Field term in mine surveying", "start_date": "Mar 2004", "end_date": "Jun 2004"}])
    assert [entry["value"] for entry in report_of(said, page(school))["changed"]] == ["Mar 2004"]


# ------------------------------------------------ a line over two bullets --

PARAGRAPH = ["EXPERIENCE", "Survey Party Chief | Kaministiquia Geomatics | Mar 2016 - Present",
             "Ran the boundary surveys for nine townships over three field seasons. Set the first",
             "two control networks the firm ever built in Nunavut. Trained every new chainman on the crew.", ""]
SENTENCES = ["Ran the boundary surveys for nine townships over three field seasons.",
             "Set the first two control networks the firm ever built in Nunavut.", "Trained every new chainman on the crew."]


def paragraph_answer(bullets):
    said = answer()
    said["experience"][0]["responsibilities"] = list(bullets)
    return said


def test_a_line_that_ends_one_bullet_and_begins_the_next_is_printed():
    """A paragraph printed a sentence to a bullet: each line of the page
    holds the end of one and the start of another."""
    text = "\n".join(HEAD + PARAGRAPH + SCHOOL[:2]) + "\n"
    report = report_of(paragraph_answer(SENTENCES), text)
    assert not any("control networks" in entry["text"] or "Set the first" in entry["text"] for entry in report["missing"]), report["missing"]


def test_the_same_words_in_bullets_that_are_not_side_by_side_are_not_that_line():
    text = "\n".join(HEAD + PARAGRAPH + SCHOOL[:2]) + "\n"
    apart = [SENTENCES[0], "Ran the spring instrument school in Kenora for four years running.", SENTENCES[2]]
    missing = [entry["text"] for entry in report_of(paragraph_answer(apart), text)["missing"]]
    assert any("Set the first" in line for line in missing) and any("control networks" in line for line in missing), missing


def test_no_part_is_named_beside_a_word_that_only_a_short_value_vouches_for():
    """"Thunder Bay" is in the result as the person's town. It says nothing
    firm about a line it stands on, so that line is shown whole."""
    extra = ["AWARDS", "Thunder Bay Chamber of Commerce young surveyor of the year, shortlisted twice", ""]
    [entry] = [e for e in report_of(answer(), page(extra=extra))["missing"] if "Chamber" in e["text"]]
    assert "lost" not in entry


def test_a_part_whose_words_are_printed_somewhere_is_not_named_as_missing():
    """A note in the margin, read on to the end of a line it does not belong
    to and printed under another: the line is still shown, whole."""
    job = JOB[:3] + ["- Ran the spring instrument school in Kenora for four years running        Best crew 2019", ""]
    said = answer()
    said["experience"][0]["responsibilities"] += ["Ran the spring instrument school in Kenora for four years running and then handed it on",
                                                   "Named the firm's Best crew 2019 by the board"]
    text = "\n".join(HEAD + job + SCHOOL[:2]) + "\n"
    found = [e for e in report_of(said, text)["missing"] if "Kenora" in e["text"]]
    # The line is still reported: its words are printed in two places, not
    # as the line. What it no longer does is name the note as missing.
    assert len(found) == 1 and "lost" not in found[0]
