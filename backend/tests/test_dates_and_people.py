"""Dates the reader was told to cut short, and a file holding more than one person.

Both were found by comparing 45 real resumes with their results. Of 97
schools read, 6 kept a start date: the instructions said of education "Put
the year in end_date", and the sketch of the answer showed a school's
start_date as null. A degree written "2015 - 2019" came back as "2019".

A file of two people, one resume after the other, came back as ONE resume:
the first person's name over both people's jobs. Every value was in the
file, so the comparison with the original passed it. Only the reader can
say how many people a file holds, so it is asked.

No AI here: a stand-in returns a fixed answer.
"""
import asyncio
import json
from pathlib import Path

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.extractors.structured_extractor import OUTPUT_SHAPE, create_extraction_prompt
from backend.utils.resume_parsing.resume_parser_main import ResumeParser
from evals.corpus.personas import BY_ID
from evals.run_corpus_eval import perfect_answer

FILES = Path(__file__).resolve().parents[2] / "evals" / "corpus" / "files"
PROMPT = create_extraction_prompt("resume text")


class FakeModel:
    model = "fake"

    def __init__(self, answer):
        self.answer = answer

    async def generate_structured(self, *_a, **_k):
        return self.answer

    async def generate_text_async(self, *_a, **_k):
        return json.dumps(self.answer)


def _parse(answer, file_name="c01-pdf-single.pdf"):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(ResumeParser(llm_service=FakeModel(answer)).parse_resume(str(FILES / file_name)))
    finally:
        loop.close()


# ------------------------------------------------------------------ dates --

def test_a_schools_dates_are_copied_like_a_jobs_not_cut_to_a_year():
    assert "Put the year in" not in PROMPT
    assert 'copy its start and end dates as written into "start_date" and "end_date"' in PROMPT
    # The sketch of the answer no longer shows a school with no start.
    assert '"field_of_study": "...", "start_date": "...", "end_date": "...", "gpa": null' in OUTPUT_SHAPE


def test_one_date_is_written_once():
    """A job dated "2019" came back with 2019 as its start and its end, and
    was printed "2019 - 2019"."""
    assert "never write the same date in both" in PROMPT


def test_a_position_keeps_its_own_dates_not_its_clients():
    """Several roles under one client, the client's whole span on one line
    and each role's own dates on the next: two roles took the client's."""
    assert "its own dates, never the dates that cover them all" in PROMPT
    # The line over them (a client and its span, a service branch and a
    # rank) is not one more job. Said after the corpus run in which a
    # veteran's rank line came back as a fourth job.
    assert "The line that covers them is not a position: never make an entry of it" in PROMPT
    # What is written under that line for the whole period is not dropped
    # with it. Read against real resumes, a file that describes each
    # employer above its dated roles lost those nine lines.
    assert 'put it, in its place, in the "responsibilities" of the first position listed under the line' in PROMPT


def test_no_word_for_a_current_job_is_made_up():
    assert 'no such word, leave "end_date" null' in PROMPT


# ----------------------------------------------------------------- people --

def test_the_reader_is_asked_how_many_people_the_file_holds():
    # Asked last, after the resume has been copied, and shown last.
    assert OUTPUT_SHAPE.rstrip().rstrip("}").rstrip().endswith('"people_count": 1')
    assert '15. Last, in "people_count"' in PROMPT
    # And it is last in the answer format the provider is given. With it
    # first there and last in the sketch, the model wrote it first and then
    # ended its answer on a comma, waiting to write it again: not valid, and
    # the whole answer was thrown away. 4 of 46 corpus files in one run.
    assert list(ExtractionContract.model_json_schema()["properties"])[-1] == "people_count"
    # A referee or the writer of a recommendation is not a second resume,
    # and what they wrote is still copied.
    assert "is not a second person" in PROMPT and "copied like the rest" in PROMPT


def test_the_count_does_not_tell_the_reader_to_leave_anything_out():
    """The first wording said to transcribe only the first person and take
    nothing from anyone else. Read against real resumes it cost a long
    summary nine tenths of its text and a site profile its recommendations,
    on every read. The count is a question about the file; what to do with
    a file of two people is for the caller."""
    assert "only the first person" not in PROMPT and "take nothing" not in PROMPT


def test_the_summary_is_copied_whole():
    """No rule said what to do with the summary. A long one, or one written
    as bullets, was kept or cut to its first lines depending on what else
    the rules said: 5,000 letters in one reading, 140 in the next."""
    assert 'is copied whole into "summary"' in PROMPT
    assert "Never shorten it and never keep only its first lines" in PROMPT


def test_the_count_is_read_as_a_number_however_it_is_written():
    assert ExtractionContract.model_validate({"people_count": 2}).people_count == 2
    assert ExtractionContract.model_validate({"people_count": "3"}).people_count == 3
    assert ExtractionContract.model_validate({"people_count": "two"}).people_count is None
    # An older answer, or a model that left it out: not known, which is not 1.
    assert ExtractionContract.model_validate({}).people_count is None
    assert "people_count" in ExtractionContract.model_json_schema()["required"]


def test_the_count_reaches_the_report_beside_the_check():
    answer = perfect_answer(BY_ID["c01"])
    assert _parse({**answer, "people_count": 2}).fidelity["people_count"] == 2
    assert _parse({**answer, "people_count": 1}).fidelity["people_count"] == 1
    assert _parse(answer).fidelity["people_count"] is None


def test_the_instructions_have_not_swallowed_a_schema():
    assert "$defs" not in PROMPT and '"properties"' not in PROMPT
