"""The check stays quick on a resume written as long paragraphs.

A value that is not on the page word for word is looked for in its closest
wording. That search compared the value, letter by letter, with every stretch
of the page that starts on one of its words: seconds for an ordinary bullet
on a long page, minutes for a paragraph of a thousand letters, and the parser
runs the check twice. No AI and no database. Everyone here is made up, and
the paragraphs are words drawn from a short list.
"""
import random
import time

import pytest

from backend.utils.resume_parsing import fidelity
from backend.utils.resume_parsing.fidelity import check_fidelity
from backend.utils.resume_parsing.result_builder import resume_from_extraction
from backend.utils.resume_parsing.resume_parser_main import _is_fabricated
from evals.corpus import layout
from evals.corpus.personas import BY_ID
from evals.run_corpus_eval import perfect_answer

WORDS = ("managed coordinated the shipping receiving inventory dock carriers schedule audit team weekly reports for and "
         "with across warehouse vendors customers billing claims freight routing safety training staff budget forecasts "
         "returns quality metrics dashboards orders systems process improved reduced increased delivered maintained "
         "supported led a of in to").split()


def paragraphs(jobs=6, each=4, words=170, width=95, seed=7, reworded=True):
    """A page of long paragraphs under each job, wrapped into lines, and a
    reader's copy of it: two paragraphs joined into one value, and a word
    changed every so often, so no long value is on the page word for word."""
    rng = random.Random(seed)
    lines = ["Dana Whitfield", "Dayton, OH | (937) 555-0133 | dana.whitfield@example.com", "", "EXPERIENCE"]
    experience = []
    for n in range(jobs):
        title, company = f"Operations Lead {n}", f"Harborline Freight Depot {n}"
        lines.append(f"{title} | {company} | {2000 + n} - {2001 + n}")
        said = []
        for _ in range(each):
            text = " ".join(rng.choice(WORDS) for _ in range(words)).capitalize() + "."
            row = []
            for word in text.split():
                if sum(len(w) + 1 for w in row) + len(word) > width:
                    lines.append(" ".join(row))
                    row = []
                row.append(word)
            lines.append(" ".join(row))
            copy = text.split()
            if reworded:
                for at in range(8, len(copy), 23):
                    copy[at] = "and" if copy[at] != "and" else "the"
            said.append(" ".join(copy))
        experience.append({"title": title, "company": company, "start_date": str(2000 + n), "end_date": str(2001 + n),
                           "highlights": [said[0] + " " + said[1]] + said[2:]})
        lines.append("")
    lines += ["TOOLS"] + [f"Category {k}: " + ", ".join(f"Tool{k}{j}" for j in range(8)) for k in range(20)]
    resume = {"personal_info": {"name": "Dana Whitfield"}, "experience": experience,
              "skills": [{"name": f"Tool{k}{j}"} for k in range(10) for j in range(8)]}
    return resume, "\n".join(lines) + "\n"


def timed(resume, text):
    started = time.perf_counter()
    report = check_fidelity(resume, text)
    return report, time.perf_counter() - started


def test_a_resume_of_long_paragraphs_none_of_them_word_for_word_is_checked_in_seconds():
    resume, text = paragraphs()
    assert 30000 < len(text) < 36000
    values = [value for job in resume["experience"] for value in job["highlights"]]
    assert len(values) == 18 and max(len(value) for value in values) > 2000
    report, seconds = timed(resume, text)
    # The unchanged check needed about an hour for one of these values.
    assert seconds < 4, seconds
    # Every paragraph is found for what it is: the page's wording, changed.
    assert len(report["changed"]) == 18 and report["not_found"] == [], (len(report["changed"]), len(report["not_found"]))
    assert report["search_cut_short"] == 0
    first = report["changed"][0]
    page_words = " ".join(text.split())
    assert first["closest"] in page_words and len(first["closest"]) > 0.9 * len(first["value"])


def test_a_resume_the_size_of_the_one_that_took_minutes():
    """About 13,000 letters, six jobs as paragraphs, a list of tools by
    category, and a reader's copy that joins and rewords the paragraphs."""
    resume, text = paragraphs(each=3, words=95)
    assert 12000 < len(text) < 16000
    report, seconds = timed(resume, text)
    assert seconds < 3, seconds
    assert len(report["changed"]) == 12 and report["search_cut_short"] == 0


def test_two_hundred_reworded_bullets_on_a_long_page_are_checked_in_seconds():
    resume, text = paragraphs(jobs=20, each=11, words=22)
    assert len(text) > 25000
    assert sum(len(job["highlights"]) for job in resume["experience"]) == 200
    report, seconds = timed(resume, text)
    assert seconds < 4, seconds
    # More than there is room to look for. Those looked for are found to be
    # the page's wording, changed; the rest are said not to be on the page
    # as written, and the report counts them.
    unsearched = [entry for entry in report["not_found"] if entry.get("searched") is False]
    assert len(report["changed"]) >= 100 and len(report["changed"]) + len(unsearched) == 200
    assert report["search_cut_short"] == len(unsearched)
    assert all("closest" not in entry for entry in unsearched)


def test_values_that_are_on_the_page_are_found_as_before_however_long_the_page():
    resume, text = paragraphs(reworded=False)
    report, seconds = timed(resume, text)
    assert seconds < 3, seconds
    assert report["changed"] == [] and report["not_found"] == [] and report["verbatim"] == report["checked"], report
    assert report["search_cut_short"] == 0
    # Lines the result left out (the contact line, the tools by category)
    # are their own finding, about twenty of them, as on the page that was slow.
    assert len(report["missing"]) >= 20


# ------------------------------------------------ the shorter search --

def faithful(persona_id="c01"):
    persona = BY_ID[persona_id]
    text = layout.canonical_text(persona)
    return resume_from_extraction(perfect_answer(persona), text).to_dict(), text


def reworded(resume):
    job = resume["experience"][0]
    job["highlights"][0] = job["highlights"][0].replace("Led a team of 6 engineers", "Led team of six engineers")
    job["company"] = "Bright Path Logistics"
    resume["experience"][1]["highlights"][0] = "Increased revenue by 40% through strategic initiatives"
    return resume


def findings(report):
    return ([(entry["field"], entry["closest"]) for entry in report["changed"]],
            [entry["field"] for entry in report["not_found"]])


def test_the_shorter_search_finds_what_the_full_search_finds(monkeypatch):
    """With no room for the full search, a reworded bullet and a respelled
    employer are still shown beside the page's own wording, and an invented
    bullet is still not found."""
    resume, text = faithful()
    full = findings(check_fidelity(reworded(resume), text))
    assert full[0] == [("experience[0].company", "BrightPath Logistics"),
                       ("experience[0].highlights[0]", text.split("\n- ")[1].split("\n")[0])]
    assert full[1] == ["experience[1].highlights[0]"]
    monkeypatch.setattr(fidelity, "FULL_SEARCH_MS", 0)
    assert findings(check_fidelity(resume, text)) == full


def test_when_the_search_runs_out_of_room_the_report_says_so(monkeypatch):
    resume, text = faithful()
    reworded(resume)
    monkeypatch.setattr(fidelity, "FULL_SEARCH_MS", 0)
    monkeypatch.setattr(fidelity, "SEARCH_MS", 0)
    report = check_fidelity(resume, text)
    # Nothing was looked for, so nothing can be called a rewording. The
    # values are not on the page as written, and that much is said. The
    # invented bullet shares too few words with the page to be worth a
    # search at any time, so it is plainly not found, as before.
    assert report["changed"] == []
    assert [(entry["field"], entry.get("searched")) for entry in report["not_found"]] == [
        ("experience[0].company", False), ("experience[0].highlights[0]", False), ("experience[1].highlights[0]", None)]
    assert report["search_cut_short"] == 2
    # Every other value is on the page and is found as before.
    assert report["verbatim"] == report["checked"] - 3
    assert report["ok"] is False


def test_a_search_that_was_not_cut_short_marks_nothing(monkeypatch):
    resume, text = faithful()
    report = check_fidelity(reworded(resume), text)
    assert report["search_cut_short"] == 0
    assert all("searched" not in entry for entry in report["not_found"] + report["changed"])


def test_values_the_search_never_looked_for_do_not_make_an_answer_look_made_up():
    report = {"checked": 10, "not_found": [{"field": f"f{n}", "searched": False} for n in range(6)], "search_cut_short": 6}
    assert _is_fabricated(report) is False
    report = {"checked": 10, "not_found": [{"field": f"f{n}"} for n in range(6)], "search_cut_short": 0}
    assert _is_fabricated(report) is True
    assert _is_fabricated({"checked": 10, "not_found": [{"field": f"f{n}"} for n in range(6)]}) is True


@pytest.mark.parametrize("persona_id", ["c01", "c03", "c07", "c09"])
def test_the_shorter_search_agrees_with_the_full_search_on_a_damaged_answer(persona_id, monkeypatch):
    """Every bullet of a right answer with one word swapped for another: the
    two searches name the same values as changed and show the same wording."""
    resume, text = faithful(persona_id)
    for job in resume["experience"]:
        for n, bullet in enumerate(job["highlights"]):
            words = bullet.split()
            if len(words) > 6:
                words[3] = "nearly"
                job["highlights"][n] = " ".join(words)
    full = findings(check_fidelity(resume, text))
    assert len(full[0]) >= 3
    monkeypatch.setattr(fidelity, "FULL_SEARCH_MS", 0)
    assert findings(check_fidelity(resume, text)) == full


def test_the_shorter_search_shows_the_pages_wording_from_its_first_word_to_its_last(monkeypatch):
    """OCR ran two words together at the start of a bullet. The wording shown
    starts at that word, not at the words before it on the page."""
    resume, text = faithful()
    bullet = resume["experience"][0]["highlights"][0]
    assert bullet.startswith("Led a team of 6 engineers") and f"TX\n- {bullet}" not in text
    page = text.replace("Led a team of 6 engineers", "Leda team of 6 engineers")
    monkeypatch.setattr(fidelity, "FULL_SEARCH_MS", 0)
    report = check_fidelity(resume, page)
    assert [(entry["field"], entry["closest"]) for entry in report["changed"]] == [
        ("experience[0].highlights[0]", bullet.replace("Led a team", "Leda team"))]
