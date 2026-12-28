"""
The shape a model is asked to fill in when it reads a resume.

Kept apart from ``ResumeV2`` on purpose. ``ResumeV2`` describes a stored
resume; as an answer format it had three problems:

* Every field was optional in the JSON schema, so a model decoding against
  the schema (Ollama ``format``) took the shortest legal answer: no dates, no
  bullets, no skills.
* Dates were ``string or date``, certifications and projects were free-form
  objects. Small models skip what they cannot see the shape of.
* A job title or employer could not be empty, so one job the resume itself
  left incomplete failed validation and lost the whole parse.

Here every key is **required in the advertised schema** (the model must write
it, as a value, ``null`` or ``[]``) while validation stays lenient (a missing
key gets its default), so a hosted model that leaves one out still parses.

``raw_text`` is deliberately absent: the model must never be asked to retype
the resume (see MODEL_EXCLUDED_FIELDS in structured_extractor).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _require_every_key(schema: Dict[str, Any]) -> None:
    schema["required"] = list(schema.get("properties", {}))


class _Answer(BaseModel):
    model_config = ConfigDict(json_schema_extra=_require_every_key, extra="ignore")


def _as_text(value: Any) -> Any:
    """Models return a year as a number and a missing value as ''."""
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(int(value)) if float(value).is_integer() else str(value)
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _as_list(value: Any) -> Any:
    if value is None:
        return []
    if isinstance(value, str):
        return [line.strip() for line in value.split("\n") if line.strip()]
    if isinstance(value, list):
        return [str(v).strip() for v in value if isinstance(v, (str, int, float)) and str(v).strip()]
    return []


class _TextFields(_Answer):
    """Every plain field accepts a number or '' and stores text or None."""

    @field_validator("*", mode="before")
    @classmethod
    def _clean(cls, value: Any, info) -> Any:
        annotation = str(cls.model_fields[info.field_name].annotation)
        if annotation.startswith(("typing.List[str]", "List[str]", "list[str]")):
            return _as_list(value)
        if "List" in annotation or "list" in annotation:
            return [] if value is None else value
        return _as_text(value)


class PersonalInfoAnswer(_TextFields):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    linkedin: Optional[str] = None
    github: Optional[str] = None
    website: Optional[str] = None
    summary: Optional[str] = None


class ExperienceAnswer(_TextFields):
    title: Optional[str] = None
    company: Optional[str] = None
    # What the resume writes beside the title or the employer that is neither:
    # "(Contract)", the firm the work was done through, what the company is
    # now part of. With nowhere to put it the model, told that "company" is
    # the employer name only, dropped it. Kept in the same place here and in
    # the sketch the model is shown (OUTPUT_SHAPE).
    notes: List[str] = Field(default_factory=list)
    location: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    responsibilities: List[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _one_note(cls, value: Any) -> Any:
        """A model that writes "note": "(Contract)" meant the same thing."""
        if isinstance(value, dict) and value.get("notes") in (None, "", []) and value.get("note") not in (None, "", []):
            value = {**value, "notes": value["note"]}
        return value


class EducationAnswer(_TextFields):
    institution: Optional[str] = None
    degree: Optional[str] = None
    field_of_study: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    gpa: Optional[str] = None
    location: Optional[str] = None
    # What the resume writes under the school: a thesis, the courses taken,
    # an honour, when the course ends. With nowhere to put them the model
    # left them out on every read, and a key it wrote on its own was thrown
    # away with every other key this class does not have. Last here and
    # last in the sketch the model is shown (OUTPUT_SHAPE).
    lines: List[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _other_names(cls, value: Any) -> Any:
        """A model reaches for the name it would use for these. Keep what it
        wrote under one instead of ignoring an unknown key."""
        if isinstance(value, dict) and value.get("lines") in (None, "", []):
            for other in ("details", "description", "notes", "coursework", "honors", "highlights", "bullets"):
                if value.get(other) not in (None, "", []):
                    return {**value, "lines": value[other]}
        return value


class SkillAnswer(_TextFields):
    name: Optional[str] = None
    # The label the resume itself puts over this skill ("Languages: Python,
    # Go"), or None. Never a category the model thought up.
    group: Optional[str] = None


class CertificationAnswer(_TextFields):
    name: Optional[str] = None
    issuer: Optional[str] = None
    date: Optional[str] = None


class ProjectAnswer(_TextFields):
    name: Optional[str] = None
    description: Optional[str] = None
    # Without these a project's dates were dropped and its bullets were run
    # together into the description.
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    highlights: List[str] = Field(default_factory=list)


class LanguageAnswer(_TextFields):
    name: Optional[str] = None
    proficiency: Optional[str] = None


class MilitaryAnswer(_TextFields):
    branch: Optional[str] = None
    rank: Optional[str] = None
    title: Optional[str] = None
    location: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    responsibilities: List[str] = Field(default_factory=list)
    clearances: List[str] = Field(default_factory=list)
    awards: List[str] = Field(default_factory=list)


class OtherEntryAnswer(_TextFields):
    """One item of a section the shape has no list for: a volunteer post, an
    award, or simply the bullets of a "Key achievements" section."""

    title: Optional[str] = None
    organization: Optional[str] = None
    location: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    lines: List[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _other_names(cls, value: Any) -> Any:
        """Models reach for the names they use for a job. Keep what they
        wrote under them instead of ignoring an unknown key."""
        if not isinstance(value, dict):
            return value
        value = dict(value)
        for wanted, others in (("organization", ("organisation", "company", "issuer")),
                               ("lines", ("bullets", "responsibilities", "highlights", "description"))):
            if value.get(wanted) in (None, "", []):
                for other in others:
                    if value.get(other) not in (None, "", []):
                        value[wanted] = value[other]
                        break
        return value


class OtherSectionAnswer(_Answer):
    """A section of the resume that is none of the named ones. Without a
    place for it the model, told to leave nothing out, could only drop it."""

    heading: Optional[str] = None
    above_experience: bool = False
    entries: List[OtherEntryAnswer] = Field(default_factory=list)

    @field_validator("heading", mode="before")
    @classmethod
    def _heading(cls, value: Any) -> Any:
        return _as_text(value)

    @field_validator("above_experience", mode="before")
    @classmethod
    def _above(cls, value: Any) -> Any:
        return bool(value) if not isinstance(value, str) else value.strip().lower() in ("true", "yes", "1")

    @field_validator("entries", mode="before")
    @classmethod
    def _entries(cls, value: Any) -> Any:
        # A section given as a plain list of lines is one entry holding them.
        # Anything that is neither a line nor an entry is left out, so one
        # odd item does not cost the whole resume.
        if not isinstance(value, list):
            return []
        lines = [v for v in value if isinstance(v, str) and v.strip()]
        entries = [v for v in value if isinstance(v, dict)]
        return ([{"lines": lines}] if lines else []) + entries


def _objects(value: Any, key: str = "name") -> Any:
    """Lists of objects also arrive as lists of plain strings."""
    if value is None:
        return []
    if isinstance(value, list):
        return [{key: v} if isinstance(v, str) else v for v in value if v not in (None, "", {})]
    return value


# What the reader is asked about the FILE, not about the person. These are
# part of the answer and are not fields of a stored resume.
ANSWER_ONLY_FIELDS = ("people_count",)


class ExtractionContract(_Answer):
    personal_info: PersonalInfoAnswer = Field(default_factory=PersonalInfoAnswer)
    experience: List[ExperienceAnswer] = Field(default_factory=list)
    education: List[EducationAnswer] = Field(default_factory=list)
    skills: List[SkillAnswer] = Field(default_factory=list)
    projects: List[ProjectAnswer] = Field(default_factory=list)
    certifications: List[CertificationAnswer] = Field(default_factory=list)
    languages: List[LanguageAnswer] = Field(default_factory=list)
    military: List[MilitaryAnswer] = Field(default_factory=list)
    other_sections: List[OtherSectionAnswer] = Field(default_factory=list)
    # How many people's resumes the text holds, as the reader counts them.
    # None when it did not say. A file of two people came back as one
    # resume holding both people's jobs, and comparing that with the file
    # passes it: every value is in the file. Only the reader can tell.
    # Asked last and kept last, here and in the sketch the model is shown
    # (OUTPUT_SHAPE): the two must agree on where it goes.
    people_count: Optional[int] = None

    @field_validator("people_count", mode="before")
    @classmethod
    def _people(cls, value: Any) -> Any:
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return int(value) if value >= 1 else None
        if isinstance(value, str) and value.strip().isdigit():
            return int(value.strip()) or None
        return None

    @field_validator("personal_info", mode="before")
    @classmethod
    def _person(cls, value: Any) -> Any:
        return {} if value is None else value

    @field_validator("experience", "education", "military", mode="before")
    @classmethod
    def _lists(cls, value: Any) -> Any:
        return [] if value is None else value

    @field_validator("other_sections", mode="before")
    @classmethod
    def _sections(cls, value: Any) -> Any:
        return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []

    @field_validator("skills", "projects", "certifications", "languages", mode="before")
    @classmethod
    def _named(cls, value: Any) -> Any:
        return _objects(value)
