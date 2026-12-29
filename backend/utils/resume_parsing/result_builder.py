"""
Turn an extractor's dictionary into ``ResumeData`` without losing anything.

The model returns the ``ResumeV2`` contract; the rest of the application reads
``ResumeData``. The two do not line up field for field, and every mismatch
used to be resolved by dropping data: certifications and projects were set to
empty lists, bullets the model filed under ``achievements`` vanished, and one
entry with an awkward value (a GPA of "3.8/4.0") threw away the whole parse.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, Iterable, List, Optional

from .fidelity import (
    certificates_with_what_stands_after_them, figures_beside_skills, headings_over_lists, headings_over_skill_cells,
    military_jobs_among_the_jobs, names_that_run_on, names_with_what_stands_beside_them, notes_that_stand_after_employers,
)
from .models.resume_schema import (
    Certification, Education, Experience, Language, Military, OtherEntry, OtherSection,
    PersonalInfo, Project, ResumeData, Skill,
)

logger = logging.getLogger(__name__)

_BULLET_LEAD = re.compile(r"^[\s\u2022\u25e6\u2043\u2219*\-+]+(?=\S)")


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return " ".join(_text(v) for v in value if v not in (None, ""))
    return str(value).strip()


def _first(item: Dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = item.get(key)
        if value not in (None, "", [], {}):
            return value
    return None


def _key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def _strings(value: Any) -> List[str]:
    """A list of non-empty strings from a list, a string, or nothing."""
    if value is None:
        return []
    if isinstance(value, str):
        value = [line for line in value.split("\n")]
    out = []
    for item in value if isinstance(value, (list, tuple)) else []:
        if isinstance(item, str) and item.strip():
            out.append(_BULLET_LEAD.sub("", item.strip()))
    return out


def _merge(*groups: Iterable[str]) -> List[str]:
    """Join lists in order, dropping repeats."""
    seen = set()
    out: List[str] = []
    for group in groups:
        for item in group:
            key = _key(item)
            if key and key not in seen:
                seen.add(key)
                out.append(item)
    return out


# Asked for an issuer, a place or an employer the page does not give, a model
# sometimes answers with a word for "nothing", and "None" was then printed as
# the issuer of three certificates on a real resume. Such a word is nobody's
# issuer. It is kept only when the resume itself writes it.
_NOTHING = frozenset((
    "none", "n/a", "na", "null", "nil", "unknown", "not specified", "not provided", "not available",
    "not mentioned", "not stated", "not given", "unspecified", "-", "--", "tbd",
))


def _stated(value: Any, text: str) -> str:
    """``value`` as text, or nothing when it is only a word for nothing that
    the resume does not write."""
    said = _text(value)
    key = said.strip(" .()[]").lower()
    if key in _NOTHING and not re.search(rf"(?<!\w){re.escape(key)}(?!\w)", (text or "").lower()):
        return ""
    return said


def _experience(raw: Dict[str, Any], text: str = "") -> Experience:
    exp = dict(raw)
    for name in ("company", "location"):
        exp[name] = _stated(exp.get(name), text) or None
    # ResumeV2 files bullets under `responsibilities` and sometimes splits a
    # few into `achievements`. Experience keeps one list: `highlights`.
    bullets = _merge(
        _strings(exp.get("highlights")),
        _strings(exp.get("responsibilities")),
        _strings(exp.get("achievements")),
    )
    if not bullets and isinstance(exp.get("description"), str):
        # Some models put the duties in one string. Its lines are the bullets;
        # a single paragraph stays one entry, never split by guesswork.
        bullets = _merge(_strings(exp["description"]))
    # A note is kept apart from the title and the employer. One that only
    # says again what either of them says is not a note.
    named = {_key(_text(exp.get("title"))), _key(_text(exp.get("company")))}
    notes = [note for note in _merge(_strings(exp.get("notes"))) if _key(note) not in named]
    return Experience(
        notes=notes or None,
        company=_text(exp.get("company")) or None,
        title=_text(exp.get("title")) or None,
        start_date=_text(exp.get("start_date")) or None,
        end_date=_text(exp.get("end_date")) or None,
        location=_text(exp.get("location")) or None,
        description=exp.get("description") if isinstance(exp.get("description"), (str, list)) else None,
        highlights=bullets or None,
    )


def _notes_after_employers(jobs: List[Experience], text: str) -> List[Experience]:
    """Give a job the note the page writes in brackets after its employer,
    where the model left it out. "(Contract)" it keeps; a longer bracket
    ("(the chilled haulage arm of Dunmore Holdings)") it mostly drops,
    having been told that the employer is the name only. The page's own
    words, brackets and all, are added to the job's notes. A job that holds
    them already is left as it is."""
    if not text or not jobs:
        return jobs
    try:
        for index, note in notes_that_stand_after_employers(text, [job.model_dump() for job in jobs]).items():
            jobs[index].notes = list(jobs[index].notes or []) + [note]
    except Exception as exc:  # noqa: BLE001 - the jobs as the model gave them are still the jobs
        logger.warning("Could not read what stands in brackets after an employer: %s", exc)
    return jobs


def _gpa(value: Any) -> Optional[float]:
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"\d+(?:\.\d+)?", str(value or ""))
    return float(match.group()) if match else None


# Words a line shares with any entry without saying anything of its own, and
# the words for a grade, which is kept as a number.
_SMALL_WORDS = frozenset("a an and at in of on the to from".split())
_GRADE_WORDS = frozenset("gpa cgpa grade point average".split())


def _words(value: Any) -> List[str]:
    return re.findall(r"[a-z0-9]+", _text(value).lower())


def _school_lines(raw: Dict[str, Any]) -> List[str]:
    """What the resume writes under a school, each line as written.

    The model is asked for every line under a school that is not the school
    itself, and may hand back the school's own line as well: its town, its
    dates, the degree again. Such a line says nothing the entry does not,
    and printed under the school it would say it twice. A line is left out
    only when every word of it is in the school's other fields. "GPA:
    3.7/4.0" beside a grade of 3.7 says what it is out of, and stays.
    """
    given = _merge(_strings(raw.get("lines")), _strings(raw.get("description")))
    said = set(_SMALL_WORDS)
    for name in ("institution", "degree", "field_of_study", "start_date", "end_date", "location"):
        said.update(_words(raw.get(name)))
    grade = _words(raw.get("gpa"))
    if grade:
        said.update(grade)
        said.update(_GRADE_WORDS)
    return [line for line in given if set(_words(line)) - said]


def _education(raw: Dict[str, Any], text: str = "") -> Education:
    return Education(
        institution=_stated(raw.get("institution"), text) or None,
        degree=_text(raw.get("degree")) or None,
        field_of_study=_stated(raw.get("field_of_study"), text) or None,
        start_date=_text(raw.get("start_date")) or None,
        end_date=_text(raw.get("end_date")) or None,
        gpa=_gpa(raw.get("gpa")),
        location=_stated(raw.get("location"), text) or None,
        # A line to a line. The check looks each of them up on its own.
        description="\n".join(_school_lines(raw)) or None,
    )


def _whole_school_names(schools: List[Education], text: str) -> List[Education]:
    """Give a school the end of its name back where the page broke the name
    over two lines and the model filed the second as the school's town."""
    if not text or not schools:
        return schools
    try:
        whole = names_that_run_on(text, [{"institution": school.institution, "location": school.location} for school in schools])
        for index, name in whole.items():
            schools[index].institution = name
            schools[index].location = None
    except Exception as exc:  # noqa: BLE001 - the schools as the model gave them are still the schools
        logger.warning("Could not look for a school's name that runs on: %s", exc)
    return schools


def _certifications(data: Dict[str, Any], text: str = "") -> List[Certification]:
    out: List[Certification] = []
    seen = set()

    def add(name: Any, issuer: Any = None, date: Any = None) -> None:
        name = _text(name)
        if not name or _key(name) in seen:
            return
        seen.add(_key(name))
        out.append(Certification(name=name, issuer=_stated(issuer, text) or None, date=_stated(date, text) or None))

    for cert in data.get("certifications") or []:
        if isinstance(cert, str):
            add(cert)
        elif isinstance(cert, dict):
            add(
                _first(cert, "name", "title", "certification", "certificate"),
                _first(cert, "issuer", "issuing_organization", "issued_by", "organization", "authority", "provider"),
                _first(cert, "date", "year", "issued", "issue_date", "date_obtained", "date_earned"),
            )
    # The contract also lets the model list certifications under a school.
    for edu in data.get("education") or []:
        if isinstance(edu, dict):
            for cert in edu.get("certifications") or []:
                if isinstance(cert, str):
                    add(cert)
    if text and out:
        # "(trained)" after a certificate's name says what kind of claim it
        # is, and a model asked for the name leaves the brackets out.
        try:
            for index, name in certificates_with_what_stands_after_them(text, [cert.model_dump() for cert in out]).items():
                out[index].name = name
        except Exception as exc:  # noqa: BLE001 - the certificates as the model gave them are still the certificates
            logger.warning("Could not read what stands after a certificate's name: %s", exc)
    return out


def _projects(data: Dict[str, Any], text: str = "") -> List[Project]:
    """The projects, each with what its heading line writes beside its name.

    A town set against the right margin of a project's heading has no field
    to go in, and a model leaves it out. It is read from the page here and
    kept with the name, as a job's and a school's town are kept in theirs.
    """
    out = _projects_as_given(data)
    if not text:
        return out
    try:
        beside = names_with_what_stands_beside_them(text, [project.model_dump() for project in out])
        for index, name in beside.items():
            out[index].name = name
    except Exception as exc:  # noqa: BLE001 - the projects as the model gave them are still the projects
        logger.warning("Could not read what stands beside a project's name: %s", exc)
        return _projects_as_given(data)
    return out


def _projects_as_given(data: Dict[str, Any]) -> List[Project]:
    out: List[Project] = []
    for project in data.get("projects") or []:
        if isinstance(project, str):
            if project.strip():
                out.append(Project(name=project.strip()))
            continue
        if not isinstance(project, dict):
            continue
        name = _text(_first(project, "name", "title", "project_name"))
        description = _first(project, "description", "summary", "details")
        if not name and not description:
            continue
        technologies = project.get("technologies")
        out.append(Project(
            name=name or _text(description)[:80],
            description=_text(description) or None,
            start_date=_text(project.get("start_date")) or None,
            end_date=_text(project.get("end_date")) or None,
            highlights=_strings(project.get("highlights")) or None,
            url=_text(_first(project, "url", "link")) or None,
            technologies=[t for t in technologies if isinstance(t, str)] if isinstance(technologies, list) else None,
        ))
    return out


def _skills(data: Dict[str, Any], text: str = "") -> List[Skill]:
    """The skills, each with the label the resume puts over it.

    A table of skills may give a figure beside each ("6 | Python", years).
    A model keeps the skills and leaves the figures out, so each figure is
    read from the page here and put after its skill in brackets:
    "Python (6)". What the figure IS, the table says once, in its row of
    headings ("Years"). That heading is made the label of those skills,
    which is how a reader of the result learns that the 6 is years. A label
    the model gave that is not a heading of the table is kept.
    """
    out = _skills_as_given(data)
    if not text:
        return out
    try:
        figures = figures_beside_skills(text, [(skill.name, skill.group) for skill in out])
        for index, name in figures.items():
            out[index].name = name
        headings = headings_over_skill_cells(text, [skill.name for skill in out])
        for index, heading in headings.items():
            if heading and (not out[index].group or index in figures):
                out[index].group = heading
    except Exception as exc:  # noqa: BLE001 - the skills as the model gave them are still the skills
        logger.warning("Could not read the figures beside a table's skills: %s", exc)
        return _skills_as_given(data)
    return out


def _skills_as_given(data: Dict[str, Any]) -> List[Skill]:
    out = []
    for skill in data.get("skills") or []:
        if isinstance(skill, str) and skill.strip():
            out.append(Skill(name=skill.strip()))
        elif isinstance(skill, dict) and _text(skill.get("name")):
            # A label copied with its colon ("Languages:") is the same label.
            group = _text(skill.get("group")).rstrip(":").strip()
            out.append(Skill(name=_text(skill.get("name")), category=skill.get("category") or None, group=group or None))
    return out


_EXPERIENCE_HEADINGS = frozenset((
    "experience", "work experience", "professional experience", "employment", "employment history",
    "work history", "career history", "relevant experience", "professional history", "career experience",
))


def _line_key(line: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", line.lower()).strip()


def _stands_above_experience(heading: str, text: str, said: bool) -> bool:
    """Whether a section comes before the work experience in the resume.

    Read from the page, not taken on the model's word: asked the same
    question, the model put a "Core competencies" section that sits under the
    summary at the end. The first line that is the section's heading is
    compared with the first line that is a heading for work experience. When
    either cannot be found, the model's answer stands.
    """
    want = _line_key(heading)
    section_at = experience_at = None
    for number, line in enumerate((text or "").split("\n")):
        key = _line_key(line)
        if section_at is None and want and key == want:
            section_at = number
        if experience_at is None and key in _EXPERIENCE_HEADINGS:
            experience_at = number
    if section_at is None or experience_at is None:
        return said
    return section_at < experience_at


def _other_sections(data: Dict[str, Any], text: str = "") -> List[OtherSection]:
    """Sections the resume has that are none of the named ones, kept in the
    order the resume gives them. An entry or a section with nothing in it is
    left out; nothing else is."""
    out: List[OtherSection] = []
    for section in data.get("other_sections") or []:
        if not isinstance(section, dict):
            continue
        entries: List[OtherEntry] = []
        for raw in section.get("entries") or []:
            if isinstance(raw, str):
                raw = {"lines": [raw]}
            if not isinstance(raw, dict):
                continue
            entry = OtherEntry(
                title=_text(raw.get("title")) or None,
                organization=_text(_first(raw, "organization", "organisation", "company")) or None,
                location=_text(raw.get("location")) or None,
                start_date=_text(raw.get("start_date")) or None,
                end_date=_text(raw.get("end_date")) or None,
                lines=_merge(_strings(raw.get("lines")), _strings(raw.get("bullets")), _strings(raw.get("responsibilities"))),
            )
            if entry.title or entry.organization or entry.lines or entry.start_date or entry.end_date:
                entries.append(entry)
        heading = _text(section.get("heading")).rstrip(":").strip()
        if entries and text:
            # A heading in the model's own words, for a list the page heads
            # with a sentence: the sentence is the heading.
            try:
                heading = headings_over_lists(text, [{"heading": heading, "entries": [entry.model_dump() for entry in entries]}]).get(0, heading)
            except Exception as exc:  # noqa: BLE001 - the heading as the model gave it is still a heading
                logger.warning("Could not look for the line over a section's list: %s", exc)
        if entries or heading:
            above = _stands_above_experience(heading, text, bool(section.get("above_experience")))
            out.append(OtherSection(heading=heading, above_experience=above, entries=entries))
    return out


_LINE_END_HYPHEN = re.compile(r"(?<![\w-])([^\W\d_][\w]*-)[ \t]*\n[ \t]*([a-z][\w]*)")
# "short- and long-term" ends a line on a hyphen that belongs to no next word.
_NOT_A_SECOND_HALF = frozenset(("and", "or", "nor", "to", "through", "versus", "vs"))


def _broken_words(text: str) -> List[Any]:
    """Words the page broke at a hyphen because the line ran out.

    "cross-" at the end of one line and "functional" at the start of the next
    is one word, "cross-functional". Told to join a wrapped bullet's lines with
    a space, the model writes "cross- functional". Only a pair the page split
    is mended, and not when the resume also writes the two apart on one line.
    """
    found = []
    for head, tail in set(_LINE_END_HYPHEN.findall(text or "")):
        if tail in _NOT_A_SECOND_HALF:
            continue
        apart = re.compile(rf"(?<![\w-]){re.escape(head)} {re.escape(tail)}(?!\w)")
        if not any(apart.search(line) for line in text.split("\n")):
            found.append((apart, head + tail))
    return found


def _mend(value: Any, broken: List[Any]) -> Any:
    if isinstance(value, dict):
        return {key: _mend(item, broken) for key, item in value.items()}
    if isinstance(value, list):
        return [_mend(item, broken) for item in value]
    if isinstance(value, str):
        for apart, whole in broken:
            value = apart.sub(whole, value)
    return value


_SERVICE_DETAILS = ("clearances", "awards", "training", "deployments")


def _service_among_the_jobs(data: Dict[str, Any], text: str) -> Dict[str, Any]:
    """Put a military job the resume lists among its jobs back among them.

    The model is told that a military job with its own title, dates and
    duties is an entry in "experience", with the branch as the employer. It
    mostly does that. When it files one under "military" instead, the job
    leaves the work history and is printed after it, under a heading the
    resume does not have. An entry is moved only when every line of it
    stands, in the resume, under the heading over the jobs; one that stands
    under a heading of its own for the forces stays where the model put it.
    What is not part of the job (a rank beside a title, a unit, clearances,
    awards) stays under military service, so nothing is dropped.
    """
    military, jobs = data.get("military"), data.get("experience")
    if not isinstance(military, list) or not military:
        return data
    jobs = list(jobs) if isinstance(jobs, list) else []
    moves = [(index, before) for index, before in military_jobs_among_the_jobs(text, military, jobs)
             if not _text(military[index].get("description"))]
    if not moves:
        return data
    put: Dict[int, List[Dict[str, Any]]] = {}
    kept = list(military)
    for index, before in moves:
        entry = military[index]
        title, rank = _text(entry.get("title")), _text(entry.get("rank"))
        put.setdefault(before, []).append({
            "title": title or rank,
            "company": _text(entry.get("branch")) or _text(entry.get("organization")) or None,
            "location": entry.get("location"),
            "start_date": entry.get("start_date"),
            "end_date": entry.get("end_date"),
            "responsibilities": list(entry.get("responsibilities") or []),
        })
        rest = {key: entry.get(key) for key in ("branch", "organization", "unit") + _SERVICE_DETAILS if entry.get(key)}
        if title and rank and _key(rank) != _key(title):
            rest["rank"] = rank
        # The branch alone is the job's employer now, and says nothing more.
        kept[index] = rest if set(rest) - {"branch", "organization"} else None
    experience: List[Dict[str, Any]] = []
    for at, job in enumerate(jobs):
        experience += put.get(at, []) + [job]
    experience += put.get(len(jobs), [])
    return {**data, "experience": experience, "military": [entry for entry in kept if entry is not None]}


def _each(items: Any, build, label: str) -> List[Any]:
    """Build every entry it can. One bad entry costs that entry, not the resume."""
    out = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        try:
            out.append(build(item))
        except Exception as exc:
            logger.warning("Skipped one %s entry that did not validate: %s", label, exc)
    return out


def resume_from_extraction(data: Dict[str, Any], text: str) -> ResumeData:
    """``ResumeData`` from an extractor's result, keeping every section."""
    broken = _broken_words(text)
    if broken:
        data = _mend(data, broken)
    try:
        data = _service_among_the_jobs(data, text)
    except Exception as exc:  # noqa: BLE001 - the answer as the model gave it is still a resume
        logger.warning("Could not look for military jobs among the jobs: %s", exc)
    personal = data.get("personal_info") or {}
    if not isinstance(personal, dict):
        personal = {"name": str(personal)}
    languages = []
    for lang in data.get("languages") or []:
        if isinstance(lang, str) and lang.strip():
            languages.append(Language(name=lang.strip()))
        elif isinstance(lang, dict) and _text(lang.get("name")):
            languages.append(Language(name=_text(lang.get("name")), proficiency=lang.get("proficiency") or None))

    return ResumeData(
        personal_info=PersonalInfo(
            name=_text(personal.get("name")),
            email=_text(personal.get("email")),
            phone=_text(personal.get("phone")),
            location=_text(personal.get("location")),
            linkedin=_text(personal.get("linkedin") or personal.get("linkedin_url")),
            github=_text(personal.get("github")) or None,
            website=_text(personal.get("website")) or None,
            # The model extracts a summary; dropping it cost the candidate
            # their headline (and its industry signal in the search embedding).
            summary=_text(personal.get("summary")),
        ),
        education=_whole_school_names(_each(data.get("education"), lambda entry: _education(entry, text), "education"), text),
        experience=_notes_after_employers(_each(data.get("experience"), lambda entry: _experience(entry, text), "experience"), text),
        skills=_skills(data, text),
        projects=_projects(data, text),
        certifications=_certifications(data, text),
        languages=languages,
        military=_each(data.get("military"), lambda m: Military(**m), "military"),
        other_sections=_other_sections(data, text),
        raw_text=text,
    )


def is_empty(resume: ResumeData) -> bool:
    """True when an extractor returned a shell with nothing in it."""
    info = resume.personal_info
    has_person = bool(info and (info.name or info.email or info.phone))
    return not (
        has_person or resume.experience or resume.education or resume.skills
        or resume.military or resume.certifications or resume.projects or resume.other_sections
    )
