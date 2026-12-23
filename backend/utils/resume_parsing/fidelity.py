"""
Compare a parsed resume with the text it was parsed from.

A parser that is right 98% of the time still leaves a person rereading every
resume, because nothing tells them which 2% to look at. This check does: it
walks every job title, employer, date, bullet, school, certification and
project in the result and looks for it in the original text, then walks the
original looking for lines the result does not account for.

Three kinds of flag:

``not_found``  the result says something the original does not (invented)
``changed``    the original says something close, worded differently
``misplaced``  a date that is on the page, but not next to the job it is given to
``missing``    a line of the original that is nowhere in the result, or a
               heading the resume puts over a group of skills that the result
               did not keep

The comparison ignores case, punctuation, line wrapping and date format
("Jun 2021" and "2021-06" are the same date). It is made against the text the
file reader produced, so it cannot see a reading error (OCR turning "Led a"
into "Leda"). For a scan or a photo the parser therefore records, next to this
report, who read the page (``readers``) and every word two readers disagree on
(``reader_disagreements``, from image_reading.py). With one reader, or where
both misread the same word, a reading error is still invisible here.

No model is involved. The check is deterministic and costs nothing to run.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

# How alike a result value and a stretch of the original must be to count as
# "the same line, reworded" instead of "not in the original at all".
CHANGED_THRESHOLD = 0.72
# Share of an original line's meaningful words that must appear in the result.
COVERED_THRESHOLD = 0.7
# A job's dates sit on or beside its heading. A date further than this many
# characters from every mention of the job's title and employer belongs to
# something else on the page.
DATE_WINDOW = 300

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_MONTH_WORDS = {
    1: ("jan", "january"), 2: ("feb", "february"), 3: ("mar", "march"),
    4: ("apr", "april"), 5: ("may",), 6: ("jun", "june"), 7: ("jul", "july"),
    8: ("aug", "august"), 9: ("sep", "sept", "september"), 10: ("oct", "october"),
    11: ("nov", "november"), 12: ("dec", "december"),
}
_PRESENT_RE = re.compile(r"\b(present|current|currently|now|ongoing|to date|today)\b", re.IGNORECASE)
_MONTH_NAME = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DATE_PATTERNS = [
    # Jun 2021, June, 2021, Jun. 2021, Jun '21 is deliberately not read
    (re.compile(rf"\b({_MONTH_NAME})\.?,?\s+((?:19|20)\d\d)\b", re.IGNORECASE), "name"),
    # 06/2021, 6-2021, 06.2021
    (re.compile(r"(?<![\d/.-])(0?[1-9]|1[0-2])(?:\s?/\s?|[.-])((?:19|20)\d\d)(?!\d)"), "mm_yyyy"),
    # 2021-06, 2021/06. No spaces, and not the middle of a range: in
    # "10/2018 - 12/2019" the text "2018 - 12" is not December 2018.
    (re.compile(r"(?<![\d/.-])((?:19|20)\d\d)[/-](0[1-9]|1[0-2])(?![\d/])"), "yyyy_mm"),
]
_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d\d)(?!\d)")

_STOPWORDS = frozenset((
    "a an the and or of in on for to with at by from as is was were be been are that this "
    "it its into per up out over under than then via"
).split())
_HEADINGS = frozenset((
    "experience", "work experience", "professional experience", "employment", "employment history",
    "work history", "career history", "relevant experience", "education", "education and training",
    "skills", "technical skills", "core skills", "key skills", "core competencies", "competencies",
    "certifications", "licenses", "licenses and certifications", "certifications and licenses",
    "certificates", "projects", "selected projects", "personal projects", "summary",
    "professional summary", "profile", "objective", "career objective", "about", "about me",
    "contact", "contact information", "military service", "military experience", "awards",
    "honors", "languages", "references", "references available upon request", "interests",
    "volunteer experience", "publications", "training", "additional information",
))


# Words beside a clearance that say it is not, or may not be, held today. A
# result that keeps "Secret" and drops "held ... during service" still passes
# a word-for-word check, and then reads as a clearance the person has now.
_CLEARANCE_LIMITS = frozenset((
    "held", "during", "former", "formerly", "previously", "prior", "inactive", "expired", "lapsed",
    "until", "interim", "eligible", "eligibility",
))
# How many words either side of the clearance are read as being about it.
_CLEARANCE_BEFORE, _CLEARANCE_AFTER = 4, 5


# Column headings of a table ("Dates | Position"). They label the page, they
# are not content, so their absence from the result is not a missing line.
_HEADER_CELLS = frozenset((
    "date", "dates", "year", "years", "from", "to", "period", "duration", "position", "positions",
    "title", "job title", "role", "employer", "company", "organization", "organisation", "location",
    "qualification", "qualifications", "degree", "school", "institution", "university", "college",
    "certification", "certifications", "certificate", "license", "issued by", "issuer", "issued",
    "skill", "skills", "level", "proficiency", "language", "languages", "project", "projects",
    "description", "details", "responsibilities", "duties", "award", "awards", "name", "course",
    "field", "field of study", "major", "subject", "grade", "gpa", "experience",
))


def _is_table_header(line: str) -> bool:
    if "|" not in line:
        return False
    cells = [_norm(c) for c in line.split("|")]
    cells = [c for c in cells if c]
    return len(cells) >= 2 and all(c in _HEADER_CELLS or c in _HEADINGS for c in cells)


def _norm(value: Any) -> str:
    s = unicodedata.normalize("NFKC", str(value or "")).lower()
    s = re.sub(r"[^\w]+", " ", s.replace("_", " "), flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip()


class _Source:
    """The original text, indexed for lookups."""

    def __init__(self, text: str) -> None:
        self.text = text or ""
        self.tokens: List[str] = []
        self.spans: List[Tuple[int, int]] = []
        for match in re.finditer(r"\w+", self.text.replace("_", " "), flags=re.UNICODE):
            token = unicodedata.normalize("NFKC", match.group()).lower()
            self.tokens.append(token)
            self.spans.append(match.span())
        self.norm = " " + " ".join(self.tokens) + " "
        self.vocab: Set[str] = set(self.tokens)
        self.digits = re.sub(r"\D", "", self.text)
        self.squashed = re.sub(r"\s+", "", self.text.lower())
        self.dates, self.years = _dates_in(self.text)
        self.has_present = bool(_PRESENT_RE.search(self.text))
        self.date_mentions = _date_mentions(self.text)

    def positions(self, value: str) -> List[int]:
        """Character offsets of every place the words of ``value`` appear."""
        want = _norm(value).split()
        if not want:
            return []
        n = len(want)
        return [self.spans[i][0] for i in range(len(self.tokens) - n + 1) if self.tokens[i:i + n] == want]

    def date_near(self, parsed: Any, anchors: List[int]) -> bool:
        """Is this date written within DATE_WINDOW characters of an anchor?"""
        for pos, year, month in self.date_mentions:
            if parsed == "present":
                if year is not None:
                    continue
            elif year != parsed[0] or (parsed[1] is not None and month not in (None, parsed[1])):
                continue
            if any(abs(pos - a) <= DATE_WINDOW for a in anchors):
                return True
        return False

    def has(self, value: str) -> bool:
        n = _norm(value)
        return bool(n) and f" {n} " in self.norm

    def limited_clearance(self, value: str) -> str:
        """The original's wording around a clearance, where it says the
        clearance was held in the past or is otherwise limited and ``value``
        leaves that out. Empty when there is nothing of the kind."""
        want = _norm(value).split()
        if not want or _CLEARANCE_LIMITS & set(want):
            return ""
        n = len(want)
        for i in range(len(self.tokens) - n + 1):
            if self.tokens[i:i + n] != want:
                continue
            lo, hi = max(0, i - _CLEARANCE_BEFORE), min(len(self.tokens), i + n + _CLEARANCE_AFTER)
            # The words must be on the clearance's own line or sentence.
            stretch = self.text[self.spans[lo][0]:self.spans[hi - 1][1]]
            left = self.text[self.spans[lo][0]:self.spans[i][0]]
            right = self.text[self.spans[i + n - 1][1]:self.spans[hi - 1][1]]
            for mark in (".", ";", "\n\n"):
                left = left.rsplit(mark, 1)[-1]
                right = right.split(mark, 1)[0]
            nearby = set(_norm(left).split()) | set(_norm(right).split())
            if _CLEARANCE_LIMITS & nearby:
                start = self.spans[i][0] - len(left)
                stop = self.spans[i + n - 1][1] + len(right)
                return re.sub(r"\s+", " ", self.text[start:stop]).strip() or re.sub(r"\s+", " ", stretch).strip()
        return ""

    def closest(self, value: str) -> Tuple[float, str]:
        """Best-matching stretch of the original for a value that is not in it
        word for word: (similarity, the original wording)."""
        want = _norm(value).split()
        if not want or not self.tokens:
            return 0.0, ""
        # The model often spells out what the page abbreviates, or drops a
        # word. Compare with the punctuation and spacing taken out, so
        # "AWS Certified" still lines up with "AWS-Certified".
        want_set = set(want)
        # Enough shared words to be worth a search, or the same letters with
        # the spaces in different places ("Bright Path" for "BrightPath").
        respaced = "".join(want) in self.norm.replace(" ", "")
        if len(want_set & self.vocab) / len(want_set) < 0.4 and not respaced:
            return 0.0, ""
        want_text = " ".join(want)
        best = (0.0, 0, 0)
        n = len(want)
        sizes = sorted({max(1, n - max(1, n // 4)), n, n + max(1, n // 4)})
        # Only start a window where at least one of its words is wanted.
        starts = [i for i, tok in enumerate(self.tokens) if tok in want_set]
        if respaced:
            joined = "".join(want)
            starts += [i for i, tok in enumerate(self.tokens) if len(tok) >= 3 and tok in joined]
        seen_starts = set()
        for anchor in starts:
            for back in (0, 1, 2):
                start = anchor - back
                if start < 0 or start in seen_starts:
                    continue
                seen_starts.add(start)
                for size in sizes:
                    window = self.tokens[start:start + size]
                    if not window:
                        continue
                    score = SequenceMatcher(None, want_text, " ".join(window), autojunk=False).ratio()
                    if score > best[0]:
                        best = (score, start, min(start + size, len(self.tokens)))
        score, start, stop = best
        if not score:
            return 0.0, ""
        # Tighten the edges: a window that starts a word early or stops a word
        # short scores nearly as well, and the reviewer is shown this text.
        for lo in range(max(0, start - 3), min(len(self.tokens), start + 4)):
            for hi in range(max(lo + 1, stop - 3), min(len(self.tokens), stop + 8) + 1):
                trial = SequenceMatcher(None, want_text, " ".join(self.tokens[lo:hi]), autojunk=False).ratio()
                if trial > score:
                    score, start, stop = trial, lo, hi
        snippet = self.text[self.spans[start][0]:self.spans[stop - 1][1]]
        return score, re.sub(r"\s+", " ", snippet).strip()


def _dates_in(text: str) -> Tuple[Set[Tuple[int, int]], Set[int]]:
    """Every (year, month) and every year mentioned in a text."""
    dates: Set[Tuple[int, int]] = set()
    for pattern, kind in _DATE_PATTERNS:
        for match in pattern.finditer(text):
            if kind == "name":
                dates.add((int(match.group(2)), _MONTHS[match.group(1).lower()]))
            elif kind == "mm_yyyy":
                dates.add((int(match.group(2)), int(match.group(1))))
            else:
                dates.add((int(match.group(1)), int(match.group(2))))
    years = {int(m.group(1)) for m in _YEAR_RE.finditer(text)}
    return dates, years


def _date_mentions(text: str) -> List[Tuple[int, Any, Any]]:
    """Where each date is written: (offset, year, month). A bare year has
    month None; a word meaning "now" has year None."""
    found: List[Tuple[int, Any, Any]] = []
    for pattern, kind in _DATE_PATTERNS:
        for match in pattern.finditer(text):
            if kind == "name":
                found.append((match.start(), int(match.group(2)), _MONTHS[match.group(1).lower()]))
            elif kind == "mm_yyyy":
                found.append((match.start(), int(match.group(2)), int(match.group(1))))
            else:
                found.append((match.start(), int(match.group(1)), int(match.group(2))))
    found += [(m.start(), int(m.group(1)), None) for m in _YEAR_RE.finditer(text)]
    found += [(m.start(), None, None) for m in _PRESENT_RE.finditer(text)]
    return found


def _parse_date(value: str) -> Any:
    """'present', (year, month), (year, None), or None when it is not a date."""
    s = str(value or "").strip()
    if not s:
        return None
    if _PRESENT_RE.search(s):
        return "present"
    dates, years = _dates_in(s)
    if dates:
        return sorted(dates)[0]
    if years:
        return (sorted(years)[0], None)
    return None


# ---------------------------------------------------------------------------
# Walking the result
# ---------------------------------------------------------------------------
def _items(resume: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every checkable value in a parsed resume: field path, kind, value, and a
    plain-language label a reviewer can read."""
    out: List[Dict[str, Any]] = []

    def add(field: str, kind: str, value: Any, label: str, near: Any = None) -> None:
        if value is None:
            return
        text = str(value).strip()
        if text:
            item = {"field": field, "kind": kind, "value": text, "label": label}
            if near:
                item["near"] = [str(n) for n in near if n]
            out.append(item)

    info = resume.get("personal_info") or {}
    if isinstance(info, dict):
        add("personal_info.name", "name", info.get("name"), "Name")
        add("personal_info.email", "email", info.get("email"), "Email")
        add("personal_info.phone", "phone", info.get("phone"), "Phone")
        add("personal_info.location", "text", info.get("location"), "Location")
        add("personal_info.linkedin", "link", info.get("linkedin"), "LinkedIn")
        add("personal_info.summary", "summary", info.get("summary"), "Summary")

    for i, job in enumerate(resume.get("experience") or []):
        if not isinstance(job, dict):
            continue
        where = " at ".join(p for p in (job.get("title"), job.get("company")) if p) or f"job {i + 1}"
        base = f"experience[{i}]"
        add(f"{base}.title", "text", job.get("title"), f"Job title ({where})")
        add(f"{base}.company", "text", job.get("company"), f"Employer ({where})")
        add(f"{base}.location", "text", job.get("location"), f"Job location ({where})")
        heading = (job.get("title"), job.get("company"))
        add(f"{base}.start_date", "date", job.get("start_date"), f"Start date ({where})", near=heading)
        add(f"{base}.end_date", "date", job.get("end_date"), f"End date ({where})", near=heading)
        for j, bullet in enumerate(job.get("highlights") or []):
            add(f"{base}.highlights[{j}]", "bullet", bullet, f"Bullet under {where}")

    for i, mil in enumerate(resume.get("military") or []):
        if not isinstance(mil, dict):
            continue
        where = " ".join(p for p in (mil.get("title") or mil.get("rank"), mil.get("branch")) if p) or f"service {i + 1}"
        base = f"military[{i}]"
        add(f"{base}.branch", "text", mil.get("branch"), f"Branch ({where})")
        add(f"{base}.rank", "text", mil.get("rank"), f"Rank ({where})")
        add(f"{base}.title", "text", mil.get("title"), f"Military title ({where})")
        add(f"{base}.location", "text", mil.get("location"), f"Service location ({where})")
        add(f"{base}.start_date", "date", mil.get("start_date"), f"Service start ({where})")
        add(f"{base}.end_date", "date", mil.get("end_date"), f"Service end ({where})")
        for name, label in (("responsibilities", "Bullet"), ("awards", "Award"),
                            ("clearances", "Clearance"), ("training", "Training"),
                            ("deployments", "Deployment")):
            for j, entry in enumerate(mil.get(name) or []):
                add(f"{base}.{name}[{j}]", "bullet" if name == "responsibilities" else "text",
                    entry, f"{label} under {where}")

    for i, edu in enumerate(resume.get("education") or []):
        if not isinstance(edu, dict):
            continue
        where = edu.get("institution") or edu.get("degree") or f"entry {i + 1}"
        base = f"education[{i}]"
        add(f"{base}.institution", "text", edu.get("institution"), f"School ({where})")
        add(f"{base}.degree", "text", edu.get("degree"), f"Degree ({where})")
        add(f"{base}.field_of_study", "text", edu.get("field_of_study"), f"Field of study ({where})")
        add(f"{base}.start_date", "date", edu.get("start_date"), f"Education start ({where})")
        add(f"{base}.end_date", "date", edu.get("end_date"), f"Education end ({where})")

    for i, cert in enumerate(resume.get("certifications") or []):
        if not isinstance(cert, dict):
            continue
        where = cert.get("name") or f"certification {i + 1}"
        base = f"certifications[{i}]"
        add(f"{base}.name", "text", cert.get("name"), f"Certification ({where})")
        add(f"{base}.issuer", "text", cert.get("issuer"), f"Certification issuer ({where})")
        add(f"{base}.date", "date", cert.get("date"), f"Certification date ({where})")

    for i, project in enumerate(resume.get("projects") or []):
        if not isinstance(project, dict):
            continue
        where = project.get("name") or f"project {i + 1}"
        base = f"projects[{i}]"
        add(f"{base}.name", "text", project.get("name"), f"Project ({where})")
        add(f"{base}.description", "bullet", project.get("description"), f"Project description ({where})")
        add(f"{base}.start_date", "date", project.get("start_date"), f"Project start ({where})", near=(project.get("name"),))
        add(f"{base}.end_date", "date", project.get("end_date"), f"Project end ({where})", near=(project.get("name"),))
        for j, bullet in enumerate(project.get("highlights") or []):
            add(f"{base}.highlights[{j}]", "bullet", bullet, f"Bullet under project {where}")

    for i, skill in enumerate(resume.get("skills") or []):
        name = skill.get("name") if isinstance(skill, dict) else skill
        add(f"skills[{i}]", "skill", name, "Skill")
    # Languages are looked up like skills. Leaving them out of this walk made
    # every "Languages: English, Spanish" line count as missing from a result
    # that had both.
    for i, language in enumerate(resume.get("languages") or []):
        if isinstance(language, dict):
            add(f"languages[{i}]", "skill", language.get("name"), "Language")
            add(f"languages[{i}].proficiency", "skill", language.get("proficiency"), "Language level")
        else:
            add(f"languages[{i}]", "skill", language, "Language")
    # A skill's group is the resume's own heading for it, so it is a fact
    # like any other: a heading that is not on the page was made up.
    groups: List[str] = []
    for skill in resume.get("skills") or []:
        group = skill.get("group") if isinstance(skill, dict) else None
        if group and _norm(group) and _norm(group) not in {_norm(g) for g in groups}:
            groups.append(str(group))
    for i, group in enumerate(groups):
        add(f"skills.group[{i}]", "text", group, f"Heading over skills ({group})")

    # Sections the resume has that are none of the named ones.
    for i, section in enumerate(resume.get("other_sections") or []):
        if not isinstance(section, dict):
            continue
        heading = section.get("heading") or f"section {i + 1}"
        base = f"other_sections[{i}]"
        add(f"{base}.heading", "text", section.get("heading"), f"Section heading ({heading})")
        for j, entry in enumerate(section.get("entries") or []):
            if not isinstance(entry, dict):
                continue
            where = " at ".join(p for p in (entry.get("title"), entry.get("organization")) if p) or heading
            item = f"{base}.entries[{j}]"
            add(f"{item}.title", "text", entry.get("title"), f"Title under {heading}")
            add(f"{item}.organization", "text", entry.get("organization"), f"Organisation under {heading}")
            add(f"{item}.location", "text", entry.get("location"), f"Location under {heading}")
            near = (entry.get("title"), entry.get("organization"))
            add(f"{item}.start_date", "date", entry.get("start_date"), f"Start date ({where})", near=near)
            add(f"{item}.end_date", "date", entry.get("end_date"), f"End date ({where})", near=near)
            for k, line in enumerate(entry.get("lines") or []):
                add(f"{item}.lines[{k}]", "bullet", line, f"Line under {where}")
    return out


def _check_item(item: Dict[str, Any], source: _Source) -> Dict[str, Any]:
    kind, value = item["kind"], item["value"]
    result = dict(item)

    if kind == "email":
        result["status"] = "ok" if re.sub(r"\s+", "", value.lower()) in source.squashed else "not_found"
        return result
    if kind == "phone":
        digits = re.sub(r"\D", "", value)
        core = digits[-10:] if len(digits) >= 10 else digits
        result["status"] = "ok" if core and core in source.digits else "not_found"
        return result
    if kind == "link":
        bare = re.sub(r"^(https?://)?(www\.)?", "", re.sub(r"\s+", "", value.lower())).rstrip("/")
        result["status"] = "ok" if bare and bare in source.squashed else "not_found"
        if result["status"] != "ok" and source.has(value):
            result["status"] = "ok"
        return result

    if kind == "date":
        parsed = _parse_date(value)
        if parsed is None:
            result["status"] = "ok" if source.has(value) else "not_found"
        elif parsed == "present":
            result["status"] = "ok" if source.has_present else "not_found"
        else:
            year, month = parsed
            if month is not None and (year, month) in source.dates:
                result["status"] = "ok"
            elif month is None and year in source.years:
                result["status"] = "ok"
            elif year in source.years:
                # The year is on the page; the month the result gives is not.
                result["status"] = "changed"
                result["closest"] = str(year)
            else:
                result["status"] = "not_found"
        if result["status"] == "ok" and parsed is not None and item.get("near"):
            anchors = [pos for name in item["near"] for pos in source.positions(name)]
            # Only judged when the job itself is on the page; if its title and
            # employer are not, those are flagged and say enough.
            if anchors and not source.date_near(parsed, anchors):
                result["status"] = "misplaced"
        return result

    if source.has(value):
        result["status"] = "ok"
        if ".clearances[" in item["field"]:
            limited = source.limited_clearance(value)
            if limited:
                result["status"] = "changed"
                result["closest"] = limited
        return result
    score, snippet = source.closest(value)
    if score >= CHANGED_THRESHOLD:
        result["status"] = "changed"
        result["closest"] = snippet
    else:
        result["status"] = "not_found"
        if snippet and score >= 0.5:
            result["closest"] = snippet
    return result


# ---------------------------------------------------------------------------
# Walking the original
# ---------------------------------------------------------------------------
# A value this short (a name, an employer, a skill, a date) vouches for each
# of its words on its own. A longer value vouches only for words that stand
# together in it.
_SHORT_VALUE = 3


def _content(tokens: Sequence[str]) -> List[str]:
    return [t for t in tokens if t not in _STOPWORDS]


class _Result:
    """The result, indexed for the question "does it hold this line?".

    A line of the original used to count as covered when most of its words
    appeared anywhere in the result. A resume says the same things in more
    than one place (a "Key achievements" section and the jobs under it), so a
    section the result dropped entirely passed: its words were all in the job
    bullets. A word of a line now counts in one of three ways only:

    * it is a word of a short value (a name, an employer, a skill, a date),
      which is how a heading line built from several values is covered;
    * it lies in a whole value that the line contains, which is how a line
      listing several long skills is covered;
    * it lies in the one longest stretch the line shares with a single value,
      which is how a bullet wrapped over two lines is covered, each line
      being a stretch of the same bullet.

    Words borrowed from here and there in some other bullet no longer add up
    to a line. Dates contribute every way of writing them, so a reformatted
    date still covers the line it came from.
    """

    def __init__(self, items: Iterable[Dict[str, Any]]) -> None:
        parts: List[str] = []
        self.values: List[List[str]] = []
        self.alone: Set[str] = set()
        self.words: Set[str] = set()
        self.by_pair: Dict[Tuple[str, str], Set[int]] = {}
        seen: Set[Tuple[str, ...]] = set()
        for item in items:
            n = _norm(item["value"])
            parts.append(n)
            self.words.update(n.split())
            words = _content(n.split())
            if len(words) <= _SHORT_VALUE:
                self.alone.update(words)
            if item["kind"] == "date":
                self.alone.update(n.split())
                parsed = _parse_date(item["value"])
                if parsed == "present":
                    self.alone.update(("present", "current", "currently", "now", "ongoing", "date", "today"))
                elif parsed:
                    year, month = parsed
                    self.alone.add(str(year))
                    if month:
                        self.alone.update(_MONTH_WORDS[month])
                        self.alone.update((str(month), f"{month:02d}"))
            if len(words) >= 2 and tuple(words) not in seen:
                seen.add(tuple(words))
                for pair in zip(words, words[1:]):
                    self.by_pair.setdefault(pair, set()).add(len(self.values))
                self.values.append(words)
        self.blob = " " + "  ".join(parts) + " "

    def present(self, content: Sequence[str]) -> List[bool]:
        """Which words of a line the result accounts for."""
        found = [word in self.alone for word in content]
        candidates: Set[int] = set()
        for pair in zip(content, content[1:]):
            candidates |= self.by_pair.get(pair, set())
        best = (0, 0)
        size = len(content)
        for index in candidates:
            value = self.values[index]
            match = SequenceMatcher(None, content, value, autojunk=False).find_longest_match(0, size, 0, len(value))
            if match.size == len(value):
                # The whole value is in the line. Mark every place it stands.
                for start in range(size - len(value) + 1):
                    if list(content[start:start + len(value)]) == value:
                        found[start:start + len(value)] = [True] * len(value)
            elif match.size > best[0]:
                best = (match.size, match.a)
        if best[0] >= 2:
            found[best[1]:best[1] + best[0]] = [True] * best[0]
        return found

    def lost(self, content: Sequence[str], found: Sequence[bool]) -> List[str]:
        """The longest run of neighbouring words of a line that the result
        does not account for and does not hold anywhere, in any value.

        "Northgate Foods (Chilled Distribution) | 2019 - 2022" with the
        employer cut to "Northgate Foods" is three quarters covered, which is
        enough to pass as a line. The two words in brackets are in no value at
        all, and that is a piece of the line gone, not a stray word.
        """
        best: List[str] = []
        run: List[str] = []
        for word, held in zip(content, found):
            if not held and word not in self.words:
                run.append(word)
                if len(run) > len(best):
                    best = list(run)
            else:
                run = []
        return best


_LEAD_MARK = re.compile(r"^[\s\u2022\u2013\u2014*+\-]+(?=\S)")


_NOT_THE_RESUME = frozenset(("raw_text", "fidelity", "file_name", "file_type", "parser_version"))


def _every_word(node: Any, out: Set[str]) -> Set[str]:
    """Every word the result holds, in any field, checked or not."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key not in _NOT_THE_RESUME:
                _every_word(value, out)
    elif isinstance(node, (list, tuple)):
        for value in node:
            _every_word(value, out)
    elif isinstance(node, str):
        out.update(_norm(node).split())
    return out


def _missing_lines(source: _Source, items: List[Dict[str, Any]], resume: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    result = _Result(items)
    # Not every field is one of the checked items (a school's city is not),
    # so "nowhere in the result" is asked of the result itself.
    _every_word(resume or {}, result.words)
    blob = result.blob
    missing: List[Dict[str, Any]] = []
    for raw in source.text.split("\n"):
        line = raw.strip()
        n = _norm(line)
        if not n or n in _HEADINGS or _is_table_header(line):
            continue
        tokens = n.split()
        if len(tokens) < 2:
            continue
        if f" {n} " in blob:
            continue
        content = _content(tokens) or tokens
        found = result.present(content)
        # A label that opens the line ("Military Leadership: ...") is a
        # heading in all but place. Whether one was dropped is looked at on
        # its own (_dropped_skill_headings), not counted as a cut piece here.
        labelled = _LABELLED_LINE.match(line)
        label = len(_content(_norm(labelled.group(1)).split())) if labelled and content is not tokens else 0
        absent = [word for word, held in zip(content, found) if not held]
        covered = 1 - len(absent) / len(content)
        if len(tokens) == 2:
            if len(absent) < 2:
                continue
        elif (not any(_YEAR_RE.fullmatch(word) for word in absent)
              and len(result.lost(content[label:], found[label:])) < 2
              and (covered >= COVERED_THRESHOLD or len(absent) < 2)):
            # A line with one stray word unaccounted for is let through. A
            # year is not a stray word: "ShelfWatch | 2024 - Present" with the
            # name kept and the dates dropped is missing its dates. Nor are
            # two words side by side that the result holds nowhere at all.
            continue
        # A short all-capitals line is a section heading we do not know.
        letters = [c for c in line if c.isalpha()]
        if len(tokens) <= 4 and letters and all(c.isupper() for c in letters):
            continue
        missing.append({"text": _LEAD_MARK.sub("", line), "covered": round(covered, 2)})
    return missing


# "Languages: Python, Go" or "Operations: Shift Planning | Dock Scheduling": a short
# label, a colon, and what it labels.
_LABELLED_LINE = re.compile(r"^[\s\u2022*+\-]*([^:|\n]{2,40}):\s*(\S.*)$")


def _dropped_skill_headings(source: _Source, resume: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Headings the resume puts over its skills that the result did not keep.

    The words of such a line are nearly all skills, and the skills are in the
    result, so the line counts as covered and the lost heading would go
    unreported. A heading is looked for only where it labels at least two of
    the skills the result lists.
    """
    names = [_norm(s.get("name") if isinstance(s, dict) else s) for s in resume.get("skills") or []]
    names = [n for n in names if n]
    kept = {_norm(s.get("group")) for s in resume.get("skills") or [] if isinstance(s, dict) and s.get("group")}
    dropped: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for raw in source.text.split("\n"):
        match = _LABELLED_LINE.match(raw)
        if not match:
            continue
        label = match.group(1).strip()
        key = _norm(label)
        if not key or key in _HEADINGS or key in kept or key in seen:
            continue
        listed = " " + _norm(match.group(2)) + " "
        if sum(1 for name in names if f" {name} " in listed) < 2:
            continue
        seen.add(key)
        dropped.append({"text": f"{label}:", "covered": 0.0, "note": "a heading the resume puts over a group of skills"})
    return dropped


def check_fidelity(resume: Dict[str, Any], original_text: str, detail: bool = False) -> Dict[str, Any]:
    """Compare a parsed resume (``ResumeData.to_dict()``) with its source text.

    Returns a report::

        {
          "ok": bool,                 # nothing flagged
          "checked": int,             # values looked up in the original
          "verbatim": int,            # found as written
          "changed":   [{field, label, value, closest}],
          "not_found": [{field, label, value}],
          "misplaced": [{field, label, value}],   # dates beside the wrong job
          "missing":   [{text}],      # lines of the original not in the result
        }

    ``detail=True`` adds ``items``: every value with its status.
    """
    source = _Source(original_text or "")
    checked = [_check_item(item, source) for item in _items(resume)]

    def slim(entry: Dict[str, Any]) -> Dict[str, Any]:
        keep = {k: entry[k] for k in ("field", "label", "value") if k in entry}
        if entry.get("closest"):
            keep["closest"] = entry["closest"]
        return keep

    # Skills are routinely reworded or inferred by a model; they are checked,
    # but a skill that is not on the page is reported apart from the facts.
    facts = [c for c in checked if c["kind"] != "skill"]
    skills = [c for c in checked if c["kind"] == "skill"]
    changed = [slim(c) for c in facts if c["status"] == "changed"]
    not_found = [slim(c) for c in facts if c["status"] == "not_found"]
    misplaced = [slim(c) for c in facts if c["status"] == "misplaced"]
    skills_not_found = [c["value"] for c in skills if c["status"] != "ok"]
    missing = _missing_lines(source, checked, resume) + _dropped_skill_headings(source, resume)

    report: Dict[str, Any] = {
        "ok": not (changed or not_found or misplaced or missing),
        "checked": len(facts),
        "verbatim": sum(1 for c in facts if c["status"] == "ok"),
        "changed": changed,
        "not_found": not_found,
        "misplaced": misplaced,
        "missing": missing,
        "skills_not_found": skills_not_found,
    }
    if detail:
        report["items"] = checked
    return report
