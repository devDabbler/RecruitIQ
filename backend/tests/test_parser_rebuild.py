"""The parser around the model: what it keeps, when it falls back, what it rejects.

A stand-in for the LLM service returns a fixed answer, so these run with no
AI and no database.
"""
import asyncio
import json
from pathlib import Path

import pytest

from backend.utils.resume_parsing.extractors.structured_extractor import create_extraction_prompt
from backend.utils.resume_parsing.result_builder import is_empty, resume_from_extraction
from backend.utils.resume_parsing.resume_parser_main import ResumeParser
from backend.utils.resume_parsing.text_extraction import UnreadableFileError
from evals import corpus_scorer as scorer
from evals.corpus.personas import BY_ID
from evals.run_corpus_eval import perfect_answer

FILES = Path(__file__).resolve().parents[2] / "evals" / "corpus" / "files"


class FakeModel:
    model = "fake"

    def __init__(self, answer=None, fail=False):
        self.answer, self.fail, self.calls = answer, fail, 0

    async def generate_structured(self, *_a, **_k):
        self.calls += 1
        if self.fail:
            raise RuntimeError("provider down")
        return self.answer

    async def generate_text_async(self, *_a, **_k):
        if self.fail:
            raise RuntimeError("provider down")
        return json.dumps(self.answer)


class SpyExtractor:
    """A backup extractor that records whether it was asked."""
    name = "spy"

    def __init__(self, result=None):
        self.result, self.calls = result, 0

    async def extract(self, _text, _path=""):
        self.calls += 1
        return self.result


def _run(coro):
    """Run a coroutine on a loop of its own. ``asyncio.run`` would clear the
    thread's current loop on the way out, and older test files that call
    ``asyncio.get_event_loop()`` then fail when they run after this one."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _parse(model, file_name, backups=None):
    parser = ResumeParser(llm_service=model)
    if backups is not None:
        parser.extractors = backups
    return _run(parser.parse_resume(str(FILES / file_name)))


# ------------------------------------------------- the two one-job resumes --

@pytest.mark.parametrize("persona_id, file_name", [("c07", "c07-docx.docx"), ("c08", "c08-pdf-single.pdf")])
def test_a_one_job_resume_keeps_the_models_answer(persona_id, file_name):
    """Fewer than two jobs used to mean "the model failed": the answer was
    thrown away and replaced with the regex extractor's."""
    persona = BY_ID[persona_id]
    spy = SpyExtractor({"personal_info": {"name": "Wrong Person"}})
    result = _parse(FakeModel(perfect_answer(persona)), file_name, backups=[spy])
    assert spy.calls == 0
    assert len(result.experience) == 1
    score = scorer.score_document(result.to_dict(), persona)
    assert score["perfect"], score["notes"]


def test_certifications_and_projects_reach_the_result():
    persona = BY_ID["c01"]
    result = _parse(FakeModel(perfect_answer(persona)), "c01-pdf-single.pdf")
    assert [c.name for c in result.certifications] == [c["name"] for c in persona["certifications"]]
    assert result.certifications[0].issuer == "Amazon Web Services"
    assert str(result.certifications[0].date) == "2022"
    assert [p.name for p in result.projects] == [p["name"] for p in persona["projects"]]
    assert result.projects[0].description == persona["projects"][0]["description"]


@pytest.mark.parametrize("persona_id, file_name", [
    ("c01", "c01-pdf-two-column.pdf"), ("c02", "c02-pdf-table.pdf"), ("c06", "c06-doc-legacy.doc"),
    ("c09", "c09-docx-table.docx"), ("c12", "c12-txt.txt"),
])
def test_a_perfect_model_answer_comes_out_perfect(persona_id, file_name):
    """Nothing around the model may add to, drop from or reword its answer."""
    persona = BY_ID[persona_id]
    result = _parse(FakeModel(perfect_answer(persona)), file_name)
    score = scorer.score_document(result.to_dict(), persona)
    assert score["perfect"], score["notes"]
    assert score["invented_total"] == 0
    # A resume whose jobs are rows of a table used to be said to be one,
    # however well it was read, to be compared by eye. Each such job is now
    # compared with its own row of the table, and a perfect answer leaves
    # nothing to say. Nothing may be raised.
    compared = result.fidelity["table_jobs_compared"]
    assert bool(compared) == (file_name in ("c02-pdf-table.pdf", "c09-docx-table.docx"))
    assert compared in (0, len(persona["experience"]))
    assert result.fidelity["ok"] is True
    assert not any(value for key, value in result.fidelity.items()
                   if isinstance(value, list) and key not in ("read_notes", "readers"))
    assert result.fidelity["source"] == "ai"


# ------------------------------------------------------------- fallbacks --

def test_backup_extractors_run_when_the_model_is_down_and_do_not_crash():
    """The backup path used to raise on an unbound name whenever a backup
    extractor returned anything, so there was no result without AI at all."""
    backup = SpyExtractor({
        "personal_info": {"name": "Priya Raman", "email": "priya.raman@example.com"},
        "experience": [{"title": "Senior Software Engineer", "company": "BrightPath Logistics"}],
        "military": [{"branch": "U.S. Army", "rank": "Sergeant"}],
        "skills": ["Python", {"name": "AWS"}],
    })
    result = _parse(FakeModel(fail=True), "c01-txt.txt", backups=[backup])
    assert backup.calls == 1
    assert result.personal_info.name == "Priya Raman"
    assert result.experience[0].company == "BrightPath Logistics"
    assert result.military[0].branch == "U.S. Army"
    assert [s.name for s in result.skills] == ["Python", "AWS"]
    assert result.fidelity["source"] == "backup"
    # The backup found one job and no bullets; the check says what is missing.
    assert any("Led a team of 6 engineers" in m["text"] for m in result.fidelity["missing"])


def test_no_model_and_no_backup_still_returns_a_result_with_everything_flagged():
    result = _parse(FakeModel(fail=True), "c01-txt.txt", backups=[])
    assert result.personal_info.name == "Extraction Failed"
    assert result.fidelity["source"] == "none"
    assert len(result.fidelity["missing"]) > 10


def test_an_answer_about_some_other_resume_is_thrown_away():
    """A local model whose context window cut the resume off returned
    "Tech Corp" and "Innovate Solutions" for every file."""
    made_up = {
        "personal_info": {"name": "Priya Patel", "email": "priya.patel@email.com"},
        "experience": [
            {"title": "Software Developer", "company": "Tech Corp", "start_date": "2019", "end_date": "2022",
             "responsibilities": ["Developed web applications using modern frameworks",
                                  "Collaborated with cross-functional teams"]},
            {"title": "Junior Developer", "company": "Innovate Solutions", "start_date": "2016", "end_date": "2019",
             "responsibilities": ["Maintained legacy systems", "Wrote unit tests"]},
        ],
        "education": [{"institution": "State University", "degree": "Bachelor of Technology"}],
    }
    backup = SpyExtractor({"personal_info": {"name": "Priya Raman"}})
    result = _parse(FakeModel(made_up), "c01-txt.txt", backups=[backup])
    assert backup.calls == 1
    assert result.personal_info.name == "Priya Raman"
    assert all(e.company != "Tech Corp" for e in result.experience)


def test_an_unreadable_file_raises_a_message_fit_for_the_uploader(tmp_path):
    bad = tmp_path / "private-folder" / "notes.pdf"
    bad.parent.mkdir()
    bad.write_bytes(b"%PDF-1.4 this is not really a pdf")
    parser = ResumeParser(llm_service=FakeModel(fail=True))
    with pytest.raises(UnreadableFileError) as err:
        _run(parser.parse_resume(str(bad)))
    assert "private-folder" not in str(err.value)


# --------------------------------------------------- answer -> ResumeData --

def test_bullets_filed_under_achievements_are_kept_in_order():
    data = {"experience": [{
        "title": "Nurse", "company": "Riverbend",
        "responsibilities": ["\u2022 Supervise a 28-bed unit", "Precept new graduates"],
        "achievements": ["Cut patient falls 31%", "Precept new graduates"],
    }]}
    job = resume_from_extraction(data, "").experience[0]
    assert job.highlights == ["Supervise a 28-bed unit", "Precept new graduates", "Cut patient falls 31%"]


def test_duties_returned_as_one_string_become_bullets_by_line_only():
    data = {"experience": [{"title": "Clerk", "description": "- Filed claims\n- Answered phones. Booked rooms."}]}
    assert resume_from_extraction(data, "").experience[0].highlights == ["Filed claims", "Answered phones. Booked rooms."]


def test_certifications_in_any_shape_are_kept_once():
    data = {
        "certifications": ["CompTIA A+", {"title": "PMP", "issuing_organization": "PMI", "year": 2023},
                           {"name": "comptia a+"}, {"issuer": "nobody"}],
        "education": [{"institution": "Mesa CC", "certifications": ["OSHA 10", "PMP"]}],
    }
    certs = resume_from_extraction(data, "").certifications
    assert [(c.name, c.issuer, c.date) for c in certs] == [
        ("CompTIA A+", None, None), ("PMP", "PMI", "2023"), ("OSHA 10", None, None)]


def test_one_bad_entry_costs_that_entry_not_the_resume():
    data = {
        "personal_info": {"name": "Dana Whitlock"},
        "education": [{"institution": "State College", "gpa": "3.8/4.0"}, {"institution": "Night School", "gpa": "honours"}],
        "experience": [{"title": "Clerk", "company": "Acme"}, "not a job"],
        "military": [{"branch": "U.S. Navy", "clearances": "not a list"}, {"branch": "U.S. Army"}],
    }
    resume = resume_from_extraction(data, "text")
    assert [e.gpa for e in resume.education] == [3.8, None]
    assert len(resume.experience) == 1
    assert [m.branch for m in resume.military] == ["U.S. Army"]
    assert resume.raw_text == "text"


def test_is_empty_tells_a_shell_from_a_thin_resume():
    assert is_empty(resume_from_extraction({}, ""))
    assert is_empty(resume_from_extraction({"personal_info": {"location": "Austin"}}, ""))
    assert not is_empty(resume_from_extraction({"personal_info": {"name": "Dana"}}, ""))
    assert not is_empty(resume_from_extraction({"skills": ["Excel"]}, ""))


def test_skills_keep_the_resumes_own_spelling():
    """Post-processing used to upper-case any skill of four letters or fewer
    ("Java" became "JAVA") and cut school names at the last comma."""
    answer = perfect_answer(BY_ID["c02"])
    answer["skills"] = [{"name": "Epic"}, {"name": "Java"}, {"name": "epic"}]
    answer["education"][0]["institution"] = "Ohio State University, Columbus"
    result = _parse(FakeModel(answer), "c02-pdf-single.pdf")
    assert [s.name for s in result.skills] == ["Epic", "Java"]
    assert result.education[0].institution == "Ohio State University, Columbus"


# ------------------------------------------------------------- the prompt --

def test_prompt_asks_for_a_copy_and_carries_no_schema():
    prompt = create_extraction_prompt("Maya Chen\nEngineer")
    assert "Maya Chen\nEngineer" in prompt
    assert "exactly as it is written" in prompt
    assert '"certifications"' in prompt and '"projects"' in prompt
    # Providers receive the schema separately; a second copy here cost 13,000
    # characters per call and pushed the resume out of a small context window.
    assert "$defs" not in prompt and '"properties"' not in prompt
    # The rules themselves have grown as sections gained a place in the
    # answer (skill headings, projects' bullets, other sections). The limit
    # is a tripwire for a schema creeping back in, not a budget for rules.
    # Raised from 7000 when the rules on dates and on a file of several people
    # were added, to 8500 with the rule that the summary is copied whole, and
    # to 8800 with the notes beside a job, a school's town and the words for
    # how well a skill is known (500 letters, after saying them in fewer),
    # and to 9100 with the lines under a school (295 letters: one sentence
    # in rule 7 and a key in the sketch). Nothing else was cut to make room
    # for it: that would have been a second change of wording in one trial.
    assert len(prompt) < 9100
    # Every list the result keeps is sketched, so a small model does not skip it.
    for key in ("responsibilities", "start_date", "end_date", "skills", "email", "phone"):
        assert f'"{key}"' in prompt
