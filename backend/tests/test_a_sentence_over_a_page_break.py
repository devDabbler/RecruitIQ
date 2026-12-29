"""A sentence that runs over the foot of a page has the page's number, or
its running header, between two of its lines. A result that copies the
sentence whole copied it right, and was reported as worded differently.
It is found as written now, and only then: a bullet that takes in a line
from further down, or leaves one out, is still reported. No AI and no
database. Everyone here is made up.
"""
import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.result_builder import resume_from_extraction

HEAD = ["Halvard Brennick", "Duluth, MN | halvard.brennick@mailbox.test", ""]
FIRST = "- Runs the grain berth through the shipping season with two crews of nine and"
SECOND = "keeps the loading plan for every vessel that calls between the thaw and the freeze"
THIRD = "so that no ship waits at anchor for a berth that stands empty"
NEXT = "- Trained eleven deckhands to run the shore cranes without a spotter"
WHOLE = f"{FIRST[2:]} {SECOND}"


def page(between, first=FIRST, second=SECOND, after=(NEXT,)):
    return "\n".join(HEAD + [
        "EXPERIENCE",
        "Dock Foreman | Pike Lake Terminals | 2016 - Present",
        first, *between, second, *after,
        "",
        "Deckhand | Pike Lake Terminals | 2011 - 2016",
        "- Worked the lines and the hatches on the self unloaders in every weather",
        "",
    ]) + "\n"


def answer(*bullets, summary=None):
    return {
        "personal_info": {"name": "Halvard Brennick", "email": "halvard.brennick@mailbox.test", "location": "Duluth, MN",
                          **({"summary": summary} if summary else {})},
        "experience": [
            {"title": "Dock Foreman", "company": "Pike Lake Terminals", "start_date": "2016", "end_date": "Present",
             "responsibilities": list(bullets)},
            {"title": "Deckhand", "company": "Pike Lake Terminals", "start_date": "2011", "end_date": "2016",
             "responsibilities": ["Worked the lines and the hatches on the self unloaders in every weather"]},
        ],
    }


def report_of(said, text):
    return check_fidelity(resume_from_extraction(ExtractionContract.model_validate(said).model_dump(), text).to_dict(), text)


def flagged(report):
    return [entry["value"] for name in ("changed", "not_found") for entry in report[name]]


def test_the_same_sentence_with_nothing_between_its_lines_was_always_found():
    report = report_of(answer(WHOLE, NEXT[2:]), page([]))
    assert report["ok"] is True, report


# ------------------------------------------------ what stands at the foot of a page --

@pytest.mark.parametrize("between", [
    ["Page 2"], ["2"], ["- 2 -"], ["Page 2 of 3"], ["2 / 3"],
    ["Halvard Brennick"], ["Halvard Brennick | Resume"], ["Halvard Brennick, page 2"], ["Resume of Halvard Brennick, continued"],
    ["Page 1 of 2", "Halvard Brennick | Resume"], ["1", "Halvard Brennick", "Page 2"],
])
def test_a_bullet_that_runs_over_a_page_number_or_the_running_header_is_found_as_written(between):
    report = report_of(answer(WHOLE, NEXT[2:]), page(between))
    assert flagged(report) == [], report
    # Nothing of the resume's own is called missing either. (A header that
    # says more than the name is itself listed as a line the result lacks,
    # as it was before; that is not looked at here.)
    assert not any(SECOND in entry["text"] or FIRST[2:] in entry["text"] for entry in report["missing"])


@pytest.mark.parametrize("between", [["Page 2"], ["2"], ["Page 2 of 3"], ["Halvard Brennick"], ["Page 2", "Halvard Brennick | Resume"]])
def test_and_then_there_is_nothing_to_look_at(between):
    report = report_of(answer(WHOLE, NEXT[2:]), page(between))
    assert report["ok"] is True, report


def with_an_initial(between):
    text = page(between).replace("Halvard Brennick", "Halvard J. Brennick", 1)
    said = answer(WHOLE, NEXT[2:])
    said["personal_info"]["name"] = "Halvard J. Brennick"
    return report_of(said, text)


def test_an_initial_is_a_word_of_the_name_in_the_running_header():
    assert flagged(with_an_initial(["Halvard J. Brennick | Page 2"])) == []


def test_an_initial_alone_does_not_make_a_line_the_header():
    assert flagged(with_an_initial(["J."])) == [WHOLE]
    assert flagged(with_an_initial(["Wharf J, page 2"])) == [WHOLE]


def test_a_summary_that_runs_over_a_page_break_is_found_as_written():
    first = "Dock foreman with fourteen seasons on the upper lakes, most of them spent loading grain and"
    second = "taconite on to ships that cannot wait for the weather to turn"
    text = "\n".join(HEAD + ["SUMMARY", first, "Page 2", second, ""]) + page([]).split("\n", 3)[3]
    report = report_of(answer(WHOLE, NEXT[2:], summary=f"{first} {second}"), text)
    assert flagged(report) == [], report


# ------------------------------------------------------- what is still reported --

def test_a_bullet_that_takes_in_the_next_bullet_over_a_page_break_is_still_reported():
    """The line after the page number begins a new bullet. Run into the one
    before, it is not the page's sentence."""
    took_in = f"{FIRST[2:]} {NEXT[2:]}"
    report = report_of(answer(took_in), page(["Page 2"], second=NEXT, after=()))
    assert flagged(report) == [took_in]


@pytest.mark.parametrize("second", [
    "Trained eleven deckhands to run the shore cranes without a spotter",       # no bullet mark, and a capital: a new line
    "2016 saw eleven deckhands trained to run the shore cranes",                # a figure: a dated line, as a job's first line is
    "(keeps the loading plan for every vessel that calls)",                     # something before its first word
])
def test_a_line_that_does_not_carry_the_sentence_on_is_not_run_into_it(second):
    words = second.strip("()")
    took_in = f"{FIRST[2:]} {words}"
    report = report_of(answer(took_in), page(["Page 2"], second=second, after=()))
    assert flagged(report) == [took_in]


def test_a_sentence_that_ended_before_the_page_did_is_not_run_into_the_next_line():
    ended = "- Runs the grain berth through the shipping season with two crews of nine."
    took_in = f"{ended[2:]} {SECOND}"
    report = report_of(answer(took_in), page(["Page 2"], first=ended))
    assert flagged(report) == [took_in]


@pytest.mark.parametrize("between", [
    ["Holds the harbour master's ticket for vessels under five hundred tons"],  # a line of the resume's own words
    ["Page 2", "Holds the harbour master's ticket for vessels under five hundred tons"],
    ["Anders Holm | Resume"],                                                   # a header, but not this person's
    ["Resume"], ["Confidential"], ["Pike Lake Terminals"], ["2016"],            # no name and no page number
    ["Page 2", "Page 3", "Page 4", "Page 5"],                                   # more lines than stand at the foot of a page
])
def test_anything_else_between_the_lines_leaves_the_bullet_reported(between):
    report = report_of(answer(WHOLE, NEXT[2:]), page(between))
    assert flagged(report) == [WHOLE]


def test_a_line_passed_over_that_the_result_holds_nowhere_is_still_a_missing_line():
    line = "Holds the harbour master's ticket for vessels under five hundred tons"
    report = report_of(answer(WHOLE, NEXT[2:]), page([line]))
    assert flagged(report) == [WHOLE]
    assert [entry["text"] for entry in report["missing"] if not entry.get("kind")] == [line]


def test_a_bullet_with_its_middle_line_left_out_is_still_reported():
    left_out = f"{FIRST[2:]} {THIRD}"
    for between in ([], ["Page 2"]):
        report = report_of(answer(left_out, NEXT[2:]), page(between, after=(THIRD, NEXT)))
        assert flagged(report) == [left_out], between


def test_a_bullet_that_leaves_out_the_line_after_the_page_break_is_still_reported():
    """The second line on the new page begins small too, but the first one
    after the page number is the resume's own words and is passed over."""
    left_out = f"{FIRST[2:]} {THIRD}"
    report = report_of(answer(left_out, NEXT[2:]), page(["Page 2"], after=(THIRD, NEXT)))
    assert flagged(report) == [left_out]
    assert any(SECOND in entry["text"] for entry in report["missing"])


def test_a_bullet_that_loses_a_word_at_the_break_is_still_reported():
    for value in (f"{FIRST[2:-4]} {SECOND}",                         # the last word of the first line
                  f"{FIRST[2:]} {SECOND.split(' ', 1)[1]}"):         # the first word of the second
        report = report_of(answer(value, NEXT[2:]), page(["Page 2"]))
        assert flagged(report) == [value]


def test_a_single_word_before_the_break_is_not_a_stretch_of_the_sentence():
    value = f"and {SECOND}"
    report = report_of(answer(FIRST[2:], value, NEXT[2:]), page(["Page 2"]))
    assert value in flagged(report)


def test_a_sentence_broken_twice_is_left_as_it_was():
    value = f"{FIRST[2:]} {SECOND} {THIRD}"
    report = report_of(answer(value, NEXT[2:]), page(["Page 2"], after=("Page 3", THIRD, NEXT)))
    assert flagged(report) == [value]
