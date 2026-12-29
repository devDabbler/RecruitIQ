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

Those four ask whether the words are there. Three more ask where they are,
because a result can be wrong with every word of it on the page:

``lost_from_headings``    a piece of a job's own heading ("(Contract)" beside
                          its dates) that the job in the result does not
                          keep, though the word is elsewhere in the result
``under_wrong_heading``   a bullet printed under one job that stands under
                          another, or under a heading before the jobs; a
                          project that stands under an employer; a military
                          entry that stands under Education, or one with
                          duties of its own that stands among the jobs
``taken_from_elsewhere``  a location, title, employer, issuer or school that
                          is on the page, but not beside the entry it is
                          given to

They need to know where each job stands on the page, and say nothing about a
job they cannot place for certain. A finding made in several places (the same
note lost from seven jobs) is one entry with a count.

Two more read the result against itself and against what the original claims:

``dates_contradicted``    a job headed with one pair of dates whose own first
                          line gives another (a role given its client's dates)
``limits_dropped``        a word that grades or limits a claim ("familiar
                          with", "expected", "client") that the original has
                          more often than the result

And five look for signs of a fault that the result carries in itself:

``printed_twice``         the same job, twice over
``made_from_own_words``   an employer that is words of the job's own title,
                          or an issuer that is words of the certificate's
                          own name, written nowhere else on the page
``undated_jobs``          jobs with no dates among jobs that have them
``open_ended_dates``      a job that began "since" a date, printed with that
                          date alone
``letters_spaced_out``    a name or heading printed as separate letters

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

import logging
import re
import unicodedata
from bisect import bisect_right
from difflib import SequenceMatcher
from typing import Any, Collection, Dict, Iterable, List, Optional, Sequence, Set, Tuple

logger = logging.getLogger(__name__)

# How alike a result value and a stretch of the original must be to count as
# "the same line, reworded" instead of "not in the original at all".
CHANGED_THRESHOLD = 0.72
# Share of an original line's meaningful words that must appear in the result.
COVERED_THRESHOLD = 0.7
# A job's dates sit on or beside its heading. A date further than this many
# characters from every mention of the job's title and employer belongs to
# something else on the page.
DATE_WINDOW = 300

# A value that is not on the page word for word is looked for in its closest
# wording. The full search compares it, letter by letter, with every stretch
# of the page that starts on one of its words. That is right and affordable
# for a job title on a short page. For a paragraph of a thousand letters on a
# long page it took an hour, so the search is given room, in milliseconds as
# worked out from the sizes involved (not measured, so the same resume gets
# the same report on any machine):
#
# * a full search is made while it fits in FULL_SEARCH_ONE_MS and the full
#   searches of one check fit in FULL_SEARCH_MS together;
# * otherwise a shorter search is made: the few places that share the most
#   words with the value, lined up word by word;
# * once all the searches of one check have used SEARCH_MS, no more are
#   made. A value is then reported as not found, marked "searched": False,
#   and the report counts them in "search_cut_short".
FULL_SEARCH_ONE_MS = 120
FULL_SEARCH_MS = 300
SEARCH_MS = 1000
# What one comparison costs: by letters, for each pair of letters; by words,
# for each word of the value; and for each word of the page passed over.
_LETTER_PAIR_MS = 30e-6
_WORD_MS = 4e-3
_PAGE_WORD_MS = 6e-4
# The shorter search looks at this many places. A value up to SMALL_LETTERS
# long is compared by letters at each of them and has its edges settled by
# letters. A longer one, up to SCORED_LETTERS, gets its final score by
# letters at the best two. Longer still, it is scored by the words that
# line up, each counted at its length.
SHORT_SEARCH_PLACES = 6
SHORT_SEARCH_FINE = 2
SMALL_LETTERS = 80
SCORED_LETTERS = 600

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
    # Jun 2021, June, 2021, Jun. 2021, Jun '21 is deliberately not read.
    # "March of 2019" too: a job written as a paragraph says when it began
    # in a sentence, and the month a result gave it was called changed.
    (re.compile(rf"\b({_MONTH_NAME})\.?,?\s+(?:of\s+)?((?:19|20)\d\d)\b", re.IGNORECASE), "name"),
    # 06/2021, 6-2021, 06.2021
    (re.compile(r"(?<![\d/.-])(0?[1-9]|1[0-2])(?:\s?/\s?|[.-])((?:19|20)\d\d)(?!\d)"), "mm_yyyy"),
    # The end of a range written with no space after its dash: in
    # "8/2015-5/2016" and "8/2015 -5/2016" the second date stands straight
    # after a dash, where the pattern above will not start. Only after a
    # year, and only with a stroke between month and year, so that
    # "3-5-2015" is still not read as May 2015.
    (re.compile(r"(?:(?<=(?:19|20)\d\d[-\u2013\u2014])|(?<=(?:19|20)\d\d\s[-\u2013\u2014]))"
                r"(0?[1-9]|1[0-2])\s?/\s?((?:19|20)\d\d)(?!\d)"), "mm_yyyy"),
    # 2021-06, 2021/06. No spaces, and not the middle of a range: in
    # "10/2018 - 12/2019" the text "2018 - 12" is not December 2018.
    (re.compile(r"(?<![\d/.-])((?:19|20)\d\d)[/-](0[1-9]|1[0-2])(?![\d/])"), "yyyy_mm"),
]
_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d\d)(?!\d)")
# "Jan - Jun 2004", "March to June 2019": the first month has the year the
# second is written with. Read without this, a result that says "Jan 2004"
# was reported as worded differently from an original that says just that.
_MONTH_RANGE = re.compile(
    rf"\b({_MONTH_NAME})\.?\s*(?:-|\u2013|\u2014|to|through|until)\s*(?:{_MONTH_NAME})\.?,?\s+((?:19|20)\d\d)\b", re.IGNORECASE)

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


# The words those headings are made of, and a few more that only ever join
# them. "Years of Experience | Skill Name" is a row of headings although
# neither cell is in the list above.
_HEADER_WORDS = frozenset(word for cell in _HEADER_CELLS for word in cell.split()) | frozenset((
    "of", "in", "and", "no", "number", "total", "last", "used", "exp", "yrs", "months", "technology", "technologies",
    "tool", "tools", "software", "area", "areas", "competency", "competencies", "rating", "type", "category",
))


# Lines of a resume that are not its content, and were reported as missing
# all the same: on nine real resumes, headings, labels and page numbers were
# 16 of 44 false alarms, and a length of time a job site works out after a
# date range was most of the false alarms of one whole run.
#
# Nothing here is dropped. A missing line of one of these kinds is still
# reported, with ``kind`` saying which, so that whoever shows the report can
# count such lines in one place and keep them out of the things to look at.
#
# A heading is told by its words. Parsers that publish their rules do the
# same: a list of the nouns headings are made of, and the few words that go
# in front of them ("Selected Highlights", "Summary of Qualifications",
# "Key Responsibilities:"). Every word of the line must be one or the
# other, and one at least a noun of the list.
_HEADING_NOUNS = frozenset((
    "highlights summary profile overview objective qualifications achievements accomplishments competencies "
    "expertise strengths skills experience background snapshot history employment education training "
    "certifications certificates licenses licences projects interests activities awards honors honours "
    "publications languages references volunteering leadership contact declaration synopsis introduction "
    "biography credentials specialties specialities tools technologies capabilities proficiencies affiliations "
    "memberships courses coursework responsibilities duties details information statement hobbies research "
    "teaching presentations patents deliverables environment "
    # "Trainings and certificates" over a list of courses was called a missing line.
    "trainings seminars workshops conferences accreditations competences"
).split())
_HEADING_MODIFIERS = frozenset((
    "career professional key core selected technical personal executive relevant additional other major notable "
    "recent work job academic educational area areas of and in my the a main primary related extracurricular "
    "volunteer community special"
).split())
# "Page 2", "Page 2 of 3", "2 / 3", alone on a line.
_PAGE_LINE = re.compile(r"^(?:page\s*)?\d{1,3}(?:\s*(?:of|/)\s*\d{1,3})?$", re.IGNORECASE)
# "(2 yrs 3 mos)", "1 year 2 months", "less than a year": a length of time.
_DURATION = re.compile(
    r"\(?\b(?:\d{1,2}\+?\s*(?:years?|yrs?|months?|mos?)\b\.?(?:\s*,?\s*(?:and\s+)?\d{1,2}\s*(?:months?|mos?)\b\.?)?"
    r"|less than a year)\)?", re.IGNORECASE)


def reads_as_heading(line: str) -> bool:
    """Whether a line is a heading or a label by its words alone. A few
    words that end in a colon are not taken for a label on that alone: on
    nineteen real resumes four such lines were flagged as missing, and two
    of the four were real losses (a sub-heading that parted a job's work)."""
    text = str(line or "").strip().rstrip(":").strip()
    if not text or any(ch.isdigit() for ch in text) or text.endswith((".", ",", ";")) or "|" in text:
        return False
    words = _norm(text).split()
    return (1 <= len(words) <= 5 and any(word in _HEADING_NOUNS for word in words)
            and all(word in _HEADING_NOUNS or word in _HEADING_MODIFIERS for word in words))


def _is_table_header(line: str) -> bool:
    if "|" not in line:
        return False
    cells = [_norm(c) for c in line.split("|")]
    cells = [c for c in cells if c]
    return len(cells) >= 2 and all(c in _HEADER_CELLS or c in _HEADINGS or all(word in _HEADER_WORDS for word in c.split())
                                   for c in cells)


# Column headings that name what a table is about, which no list of them can
# hold: "Business Area | Description" over a table of skills, "Project
# Summary | Role / Responsibilities" over the projects. Both were called
# missing lines on a real resume. Each cell is a few words with no figure
# and has a word that headings are made of, with one other word at most;
# and the row stands right under the heading of a section, or is that same
# row written again where the table runs on to the next page. A job's line
# under "Experience" has an employer in it, which is no heading's word.
_COLUMN_WORDS = (_HEADER_WORDS | _HEADING_NOUNS) - _STOPWORDS - frozenset(("no",))
COLUMN_CELL_WORDS = 4


def _reads_as_column_headings(line: str) -> bool:
    if "|" not in line or re.search(r"\d", line):
        return False
    cells = [cell for cell in (_norm(part) for part in line.split("|")) if cell]
    if len(cells) < 2:
        return False
    for cell in cells:
        words = cell.split()
        other = [word for word in words if word not in _COLUMN_WORDS and word not in _HEADING_MODIFIERS and word not in _STOPWORDS]
        if len(words) > COLUMN_CELL_WORDS or len(other) > 1 or not any(word in _COLUMN_WORDS for word in words):
            return False
    return True


def _rows_of_column_headings(lines: Sequence[str]) -> Set[str]:
    """The rows of column headings of a text, as ``_norm`` writes them."""
    found: Set[str] = set()
    before = ""
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if _reads_as_column_headings(line) and (_norm(before) in _HEADINGS or reads_as_heading(before)):
            found.add(_norm(line))
        before = line
    return found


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
        self.where: Dict[str, List[int]] = {}
        for index, token in enumerate(self.tokens):
            self.where.setdefault(token, []).append(index)
        self.digits = re.sub(r"\D", "", self.text)
        self.squashed = re.sub(r"\s+", "", self.text.lower())
        self.dates, self.years = _dates_in(self.text)
        self.has_present = bool(_PRESENT_RE.search(self.text))
        # Room left for the searches for a closest wording, and how many
        # were not made for want of it.
        self.full_left = float(FULL_SEARCH_MS)
        self.search_left = float(SEARCH_MS)
        self.cut_short = 0
        self._joined: Optional[str] = None
        self._figures: Optional[Set[float]] = None
        self.date_mentions = _date_mentions(self.text)

    def find(self, value: Any) -> List[int]:
        """The index of the first word of every place the words of ``value``
        appear, in the order they are written."""
        want = _norm(value).split()
        if not want:
            return []
        n = len(want)
        return [i for i in self.where.get(want[0], ()) if self.tokens[i:i + n] == want]

    def positions(self, value: str) -> List[int]:
        """Character offsets of every place the words of ``value`` appear."""
        return [self.spans[i][0] for i in self.find(value)]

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

    @property
    def figures(self) -> Set[float]:
        """Every figure the page writes that could be a grade, as a number:
        "3.70" and "3,7" are 3.7. Never digits out of a longer number."""
        if self._figures is None:
            self._figures = {number for number in (_as_number(found) for found in re.findall(_GRADE_FIGURE, self.text))
                             if number is not None}
        return self._figures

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
        word for word: (similarity, the original wording). When there is no
        room left to search, (0.0, "") and ``cut_short`` goes up by one."""
        want = _norm(value).split()
        if not want or not self.tokens:
            return 0.0, ""
        # The model often spells out what the page abbreviates, or drops a
        # word. Compare with the punctuation and spacing taken out, so
        # "AWS Certified" still lines up with "AWS-Certified".
        want_set = set(want)
        # Enough shared words to be worth a search, or the same letters with
        # the spaces in different places ("Bright Path" for "BrightPath").
        if self._joined is None:
            self._joined = self.norm.replace(" ", "")
        respaced = "".join(want) in self._joined
        if len(want_set & self.vocab) / len(want_set) < 0.4 and not respaced:
            return 0.0, ""
        want_text = " ".join(want)
        n = len(want)
        sizes = sorted({max(1, n - max(1, n // 4)), n, n + max(1, n // 4)})
        pair = len(want_text) ** 2 * _LETTER_PAIR_MS
        room = min(FULL_SEARCH_ONE_MS, self.full_left, self.search_left)
        # At least one window in three of those a full search would make,
        # counted without listing them: enough to rule most of them out.
        if (sum(len(self.where.get(word, ())) for word in want_set) * len(sizes) + 77) * pair <= room or respaced:
            # Only start a window where at least one of its words is wanted.
            anchors = [i for i, tok in enumerate(self.tokens) if tok in want_set]
            if respaced:
                joined = "".join(want)
                anchors += [i for i, tok in enumerate(self.tokens) if len(tok) >= 3 and tok in joined]
            starts: List[int] = []
            seen_starts: Set[int] = set()
            for anchor in anchors:
                for back in (0, 1, 2):
                    start = anchor - back
                    if start >= 0 and start not in seen_starts:
                        seen_starts.add(start)
                        starts.append(start)
            full = (len(starts) * len(sizes) + 77) * pair
            if full <= room:
                self.full_left -= full
                self.search_left -= full
                return self._full_search(want_text, starts, sizes)
        short = len(self.tokens) * _PAGE_WORD_MS + SHORT_SEARCH_PLACES * n * _WORD_MS
        if short > self.search_left:
            self.cut_short += 1
            return 0.0, ""
        self.search_left -= short
        return self._short_search(want, want_text, respaced)

    def _full_search(self, want_text: str, starts: Sequence[int], sizes: Sequence[int]) -> Tuple[float, str]:
        """Every stretch that starts on a word of the value, by letters."""
        best = (0.0, 0, 0)
        for start in starts:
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
        return score, self._wording(start, stop)

    def _wording(self, start: int, stop: int) -> str:
        return re.sub(r"\s+", " ", self.text[self.spans[start][0]:self.spans[stop - 1][1]]).strip()

    def _short_search(self, want: List[str], want_text: str, respaced: bool) -> Tuple[float, str]:
        """The places that share the most words with the value, each lined up
        with it word by word. Far cheaper than the full search, and it finds
        the same stretch whenever the value is the page's wording with words
        changed, dropped or added. What it can miss is a value whose words
        are mostly different ones from the page's."""
        n, total = len(want), len(self.tokens)
        pad = max(2, n // 4)
        # How many of the value's words each stretch holds. A stretch is a
        # little longer than the value, so a value that left a word out
        # still has all its words in one.
        reach = n + max(1, n // 4)
        need: Dict[str, int] = {}
        for word in want:
            need[word] = need.get(word, 0) + 1
        have: Dict[str, int] = {}
        shared = 0
        scored: List[Tuple[int, int]] = []
        for i, token in enumerate(self.tokens):
            if token in need:
                have[token] = have.get(token, 0) + 1
                shared += have[token] <= need[token]
            if i >= reach and self.tokens[i - reach] in need:
                gone = self.tokens[i - reach]
                shared -= have[gone] <= need[gone]
                have[gone] -= 1
            if shared and (i >= reach - 1 or i == total - 1):
                scored.append((-shared, max(0, i - reach + 1)))
        scored.sort()
        places: List[int] = []
        # One place for each part of the page, not the same few words
        # counted from a word earlier and a word later.
        apart = reach if n <= 6 else n // 2
        for _shared, start in scored:
            if all(abs(start - other) >= apart for other in places):
                places.append(start)
                if len(places) == SHORT_SEARCH_PLACES:
                    break
        if respaced:
            joined = "".join(want)
            places += [i for i, tok in enumerate(self.tokens) if len(tok) >= 3 and tok in joined][:SHORT_SEARCH_PLACES]

        # Line each place up with the value, word by word, and keep the
        # stretch from the first word that lines up to the last.
        by_words = SequenceMatcher(None, autojunk=False)
        by_words.set_seq2(want)
        # (how alike, first word, one past the last, and how many words of
        # the value come before and after the ones that lined up)
        found: List[Tuple[float, int, int, int, int]] = []
        for place in places:
            lo, hi = max(0, place - pad), min(total, place + reach + pad)
            window = self.tokens[lo:hi]
            by_words.set_seq1(window)
            blocks = [block for block in by_words.get_matching_blocks() if block.size]
            # A stray "the" or "of" some words off at either end is not
            # where the value starts or stops.
            while (len(blocks) > 1 and blocks[1].a - blocks[0].a - blocks[0].size > 2
                   and all(t in _STOPWORDS for t in window[blocks[0].a:blocks[0].a + blocks[0].size])):
                blocks.pop(0)
            while (len(blocks) > 1 and blocks[-1].a - blocks[-2].a - blocks[-2].size > 2
                   and all(t in _STOPWORDS for t in window[blocks[-1].a:blocks[-1].a + blocks[-1].size])):
                blocks.pop()
            if not blocks:
                found.append((0.0, place, min(total, place + max(1, n - 1)), 0, 0))
                continue
            start, stop = lo + blocks[0].a, lo + blocks[-1].a + blocks[-1].size
            lined_up = sum(len(window[at]) + 1 for block in blocks for at in range(block.a, block.a + block.size))
            there = sum(len(token) + 1 for token in self.tokens[start:stop])
            found.append((2 * lined_up / (len(want_text) + 1 + there), start, stop,
                          blocks[0].b, n - blocks[-1].b - blocks[-1].size))
        if not found:
            return 0.0, ""
        found.sort(key=lambda entry: (-entry[0], entry[1]))

        # By letters, as the full search scores, where the value is short
        # enough for that: the final score, and the edges of the stretch.
        if len(want_text) > SCORED_LETTERS:
            score, start, stop = found[0][:3]
            return score, self._wording(start, stop)
        pair = len(want_text) ** 2 * _LETTER_PAIR_MS

        def by_letters(start: int, stop: int) -> float:
            self.search_left -= pair
            return SequenceMatcher(None, want_text, " ".join(self.tokens[start:stop]), autojunk=False).ratio()

        best = (0.0, 0, 0)
        # A short value shares few words with any place, so the words that
        # line up say little about which place is best or where it starts
        # and stops: try every place, and settle the edges by letters.
        fine = found if respaced or len(want_text) <= SMALL_LETTERS else found[:SHORT_SEARCH_FINE]
        for _score, start, stop, before, after in fine:
            score = by_letters(start, stop)
            if len(want_text) <= SMALL_LETTERS and (want[0] != self.tokens[start] or want[-1] != self.tokens[stop - 1]):
                # An edge of the value did not line up with a word: move
                # each edge a word at a time for as long as that helps.
                for _step in range(8):
                    trials = [(start - 1, stop), (start + 1, stop), (start, stop + 1), (start, stop - 1)]
                    better = [(by_letters(lo, hi), lo, hi) for lo, hi in trials if 0 <= lo < hi <= total]
                    top = max(better, default=(0.0, 0, 0))
                    if top[0] <= score:
                        break
                    score, start, stop = top
            else:
                # The value's first or last words lined up with nothing: a
                # word changed, or two run together, at the edge. The page's
                # wording has about as many words there as the value does.
                first, last = start, stop
                if before:
                    for lo in (first - before, first - before - 1, first - before + 1):
                        trial = by_letters(lo, stop) if 0 <= lo < first else 0.0
                        if trial > score:
                            score, start = trial, lo
                if after:
                    for hi in (last + after, last + after + 1, last + after - 1):
                        trial = by_letters(start, hi) if last < hi <= total else 0.0
                        if trial > score:
                            score, stop = trial, hi
            if score > best[0]:
                best = (score, start, stop)
        score, start, stop = best
        return (score, self._wording(start, stop)) if score else (0.0, "")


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
    for match in _MONTH_RANGE.finditer(text):
        dates.add((int(match.group(2)), _MONTHS[match.group(1).lower()]))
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
    found += [(m.start(), int(m.group(2)), _MONTHS[m.group(1).lower()]) for m in _MONTH_RANGE.finditer(text)]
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
        for j, note in enumerate(job.get("notes") or []):
            add(f"{base}.notes[{j}]", "text", note, f"Note beside job ({where})")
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
        # Not looked up before, so a town the model made up passed.
        add(f"{base}.location", "text", edu.get("location"), f"School location ({where})")
        add(f"{base}.start_date", "date", edu.get("start_date"), f"Education start ({where})")
        add(f"{base}.end_date", "date", edu.get("end_date"), f"Education end ({where})")
        # The one thing said about a school that was never looked up: a
        # grade misread or made up passed with nothing to say so.
        add(f"{base}.gpa", "grade", edu.get("gpa"), f"Grade ({where})")
        # What the resume writes under a school: when the course ends, the
        # courses taken, an honour. These were not looked up at all, so a
        # line kept there was still called missing and a made-up one would
        # have passed. Each line is looked up on its own. They share one
        # field, because the description is one text, a line to a line.
        for line in _text(edu.get("description")).split("\n"):
            add(f"{base}.description", "bullet", line, f"Line under school ({where})")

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


# A skill out of a table is written with the figure or level that stood in
# the cells beside it: the row "6 | Python" is the skill "Python (6)". Those
# words are on the page, on one line, in another order.
_SKILL_WITH_CELLS = re.compile(r"^(.*\S)\s*\(([^()]+)\)$")


def _skill_with_its_cells(value: str, source: _Source) -> bool:
    """Is this a skill and, in brackets, things that stand on the same line
    of the original as the skill does?"""
    match = _SKILL_WITH_CELLS.match(value.strip())
    if not match or not _norm(match.group(1)):
        return False
    parts = [part for part in (_norm(part) for part in match.group(2).split(",")) if part]
    if not parts:
        return False
    for start in source.positions(match.group(1)):
        first = source.text.rfind("\n", 0, start) + 1
        last = source.text.find("\n", start)
        line = f" {_norm(source.text[first:last if last >= 0 else len(source.text)])} "
        if all(f" {part} " in line for part in parts):
            return True
    return False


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

    if kind == "grade":
        # Held as a number, so looked up as one: "3.70/4.0" on the page is
        # 3.7 and "85%" is 85.0. A grade held as it is written is looked up
        # as written first.
        number = _as_number(value)
        on_the_page = source.has(value) or (number is not None and number in source.figures
                                            and not re.search(r"[^\W\d_]", value))
        result["status"] = "ok" if on_the_page else "not_found"
        return result
    if kind == "skill" and not source.has(value) and _skill_with_its_cells(value, source):
        result["status"] = "ok"
        return result
    if source.has(value):
        result["status"] = "ok"
        if ".clearances[" in item["field"]:
            limited = source.limited_clearance(value)
            if limited:
                result["status"] = "changed"
                result["closest"] = limited
        return result
    unsearched = source.cut_short
    score, snippet = source.closest(value)
    if source.cut_short > unsearched:
        # Not on the page as written, and whether it is close to something
        # on the page was not looked into.
        result["status"] = "not_found"
        result["searched"] = False
    elif score >= CHANGED_THRESHOLD:
        result["status"] = "changed"
        result["closest"] = snippet
    else:
        result["status"] = "not_found"
        if snippet and score >= 0.5:
            result["closest"] = snippet
    return result


# ---------------------------------------------------------------------------
# A sentence that runs over the foot of a page
# ---------------------------------------------------------------------------
# A page of a PDF ends in the middle of a sentence, and the text then has the
# page's number, or its running header, between two lines of that sentence:
#
#     - Runs the grain berth through the shipping season with two crews and
#     Page 2
#     keeps the loading plan for every vessel that calls
#
# A result that copies the sentence whole copied it right, and was reported
# as worded differently from the page, with the first line alone given as
# the page's wording. Such a value is the page's own when it is two
# stretches of the page and nothing else, and every line between them is a
# page number or the running header with the person's name.
#
# Tight on purpose, because a value that takes in a line from further down
# the page is the fault this report exists to show:
#
# * one break only, with OVER_A_PAGE_LINES lines between at most;
# * each stretch is OVER_A_PAGE_WORDS words or more;
# * the first stretch runs to the end of its line and does not end a
#   sentence there;
# * the second begins its line, with no bullet mark or anything else before
#   its first word, and with a small letter. A new bullet, a heading and a
#   job's first line begin otherwise;
# * nothing else may stand between. A line of the resume's own words there,
#   even one the result holds elsewhere, leaves the value as it was: the
#   text cannot tell a line read across from a line taken in.
OVER_A_PAGE_WORDS = 2
OVER_A_PAGE_LINES = 3
_RUNNING_HEADER_WORDS = frozenset(("page", "resume", "cv", "curriculum", "vitae", "continued", "of"))
_CLOSES = "\"')]\u201d\u2019"


def _over_page_breaks(checked: List[Dict[str, Any]], source: _Source, resume: Dict[str, Any]) -> List[Dict[str, Any]]:
    """``checked`` with every bullet and summary that runs over the foot of
    a page, and is otherwise the page's own words, found as written."""
    info = resume.get("personal_info") if isinstance(resume.get("personal_info"), dict) else {}
    name = frozenset(_norm(info.get("name")).split())
    page: Optional[_Page] = None
    out = []
    for item in checked:
        if item["kind"] in ("bullet", "summary") and item["status"] in ("changed", "not_found"):
            page = page or _Page(source)
            if _runs_over_a_page_break(page, item["value"], name):
                item = {key: value for key, value in item.items() if key not in ("closest", "searched")}
                item["status"] = "ok"
        out.append(item)
    return out


def _runs_over_a_page_break(page: _Page, value: str, name: Collection[str]) -> bool:
    """Whether ``value`` is two stretches of the page with nothing between
    them but a page number or the running header, by the rules above.
    ``name`` is the words of the person's name."""
    source = page.source
    tokens, text = source.tokens, source.text
    want = _norm(value).split()
    if len(want) < 2 * OVER_A_PAGE_WORDS:
        return False
    for start in source.where.get(want[0], ()):
        size = 0
        while size < len(want) and start + size < len(tokens) and tokens[start + size] == want[size]:
            size += 1
        stop = start + size
        rest = want[size:]
        if size < OVER_A_PAGE_WORDS or len(rest) < OVER_A_PAGE_WORDS or stop >= len(tokens):
            continue
        row = page.row_of[stop - 1]
        if page.row_of[stop] == row:
            continue        # it stops in the middle of a line: other words, not a break
        tail = text[source.spans[stop - 1][1]:page.line_chars(row)[1]].strip().rstrip(_CLOSES)
        if tail.endswith(_ENDS_A_SENTENCE):
            continue
        for after in range(row + 1, min(len(page.rows), row + 2 + OVER_A_PAGE_LINES)):
            first = page.rows[after][0]
            if after > row + 1 and tokens[first:first + len(rest)] == rest:
                begins = source.spans[first][0]
                if not text[page.line_chars(after)[0]:begins].strip() and text[begins:begins + 1].islower():
                    return True
                break
            if not _is_page_furniture(page, after, name):
                break
    return False


def _is_page_furniture(page: _Page, row: int, name: Collection[str]) -> bool:
    """A line that is a page number ("Page 2", "2 / 3") or the running
    header: the person's name, with nothing beside it but such words as
    "Resume", "continued" and the page's number. An initial is a word of
    the name, and is not enough of it to make a line the header."""
    shown = page.row_text(row).strip(" \t-\u2013\u2014|")
    if _PAGE_LINE.match(shown):
        return True
    words = page.source.tokens[page.rows[row][0]:page.rows[row][1]]
    return (any(len(word) >= 2 and word in name for word in words)
            and all(word in name or word in _RUNNING_HEADER_WORDS or (word.isdigit() and len(word) <= 3) for word in words))


# ---------------------------------------------------------------------------
# Walking the original
# ---------------------------------------------------------------------------
# A value this short (a name, an employer, a skill, a date) vouches for each
# of its words on its own. A longer value vouches only for words that stand
# together in it.
_SHORT_VALUE = 3
# The fewest words a line must have to be looked for running on through
# values that stand one after the other in the result.
RUN_ON_WORDS = 4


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
        # Every value's words, one value after the other as the result
        # holds them, and where each word stands in that.
        self.stream: List[str] = []
        self.stream_at: Dict[str, List[int]] = {}
        seen: Set[Tuple[str, ...]] = set()
        for item in items:
            n = _norm(item["value"])
            parts.append(n)
            self.words.update(n.split())
            words = _content(n.split())
            for word in words:
                self.stream_at.setdefault(word, []).append(len(self.stream))
                self.stream.append(word)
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
        return [word in self.alone or held for word, held in zip(content, self.solid(content))]

    def solid(self, content: Sequence[str]) -> List[bool]:
        """Which words of a line stand in the result as part of a run of
        words, not merely as a word some short value happens to hold.

        A line of the page ends where the page does. When a paragraph is
        printed a sentence to a bullet, a line holds the end of one bullet
        and the start of the next, and the one longest stretch covers only
        one of them: such a line was reported missing with both halves
        printed. So a line also counts, whole, when its words run on
        unbroken through values that stand one after the other in the
        result, in the result's order. That is the same text in the same
        order, which words borrowed from two bullets somewhere are not.
        """
        found = [False] * len(content)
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
        if size >= RUN_ON_WORDS and not all(found):
            words = list(content)
            if any(self.stream[at:at + size] == words for at in self.stream_at.get(words[0], ())):
                found = [True] * size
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
    lines = source.text.split("\n")
    column_headings = _rows_of_column_headings(lines)
    found_missing: List[Dict[str, Any]] = []
    for at, raw in enumerate(lines):
        line = raw.strip()
        kind = ""
        if _DURATION.search(line):
            rest = " ".join(_DURATION.sub(" ", line).split())
            if not _norm(rest):
                # Nothing but a length of time: what a site works out for a
                # job, or for all the jobs under one employer.
                kind = "computed"
            elif _YEAR_RE.search(rest) or _PRESENT_RE.search(rest):
                # Beside the dates it was worked out from. The line is
                # judged, and shown, without it.
                line = rest.strip(" \\u00b7|-\\u2013\\u2014,")
        n = _norm(line)
        if not n or n in _HEADINGS or _is_table_header(line):
            continue
        tokens = n.split()
        if len(tokens) < 2:
            continue
        if f" {n} " in blob:
            continue
        if not kind:
            kind = "page" if _PAGE_LINE.match(line) else "heading" if reads_as_heading(line) or n in column_headings else ""
        content = _content(tokens) or tokens
        solid = result.solid(content)
        found = [word in result.alone or held for word, held in zip(content, solid)]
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
        if kind:
            # Not in the result, and not content either. Reported with its
            # kind, only where it would have been reported at all.
            found_missing.append({"at": at, "last": at, "lines": [_LEAD_MARK.sub("", line)], "covered": covered,
                                  "marks": [[None] * len(_LINE_WORD.findall(_LEAD_MARK.sub("", line)))], "kind": kind})
            continue
        # Which of the line's words the result accounts for: True, False,
        # or None for a word that says nothing either way ("of", "the").
        # "solid" for a word that stands in the result in a run of words,
        # True for one a short value vouches for on its own.
        graded: List[Any] = ["solid" if firm else held for held, firm in zip(found, solid)]
        if content is tokens:
            marks: List[Any] = graded
        else:
            each = iter(graded)
            marks = [None if word in _STOPWORDS else next(each) for word in tokens]
        found_missing.append({"at": at, "last": at, "lines": [_LEAD_MARK.sub("", line)], "covered": covered, "marks": [marks]})
    return [_as_reported(entry, blob) for entry in _sentences(found_missing, lines)]


# A line of the original is a line of the page, and a sentence does not end
# where the page does. A sentence the result lacks was reported once for
# each line it ran over, the second time as a fragment of three words
# that nobody could place. Lines that are one sentence are one
# finding. The next line carries on the one before it when that one stops
# without ending a sentence, the next is no new bullet, no row of cells and
# no labelled line ("Tools: ..."), and the next begins with a small letter.
# A line that only runs to the edge of the page is not enough: ten lines of
# tools by category each do that, and they are ten things.
_ENDS_A_SENTENCE = (".", "!", "?", ":", ";")
# The most words on the line after a missing one that are taken to be the
# end of its sentence without having been reported themselves.
TAIL_WORDS = 4
# How much of a stretch of a line must be unaccounted for, for the stretch
# to be shown as the part that is not in the result, and how many words of
# the line must stand in the result, in a run, outside it. The word either
# side of the part must be one of those too. A word that only some short
# value vouches for (a town, a year, a word of a name) says nothing firm
# about its line: beside such a word the part named was found to be too
# small, or to cut a name in two, and then the whole line is shown, as it
# always was.
PART_ABSENT = 0.75
PART_KEPT_WORDS = 3
_LINE_WORD = re.compile(r"[^\W_]+")


def _sentences(found: List[Dict[str, Any]], lines: List[str]) -> List[Dict[str, Any]]:
    """Missing lines that are one sentence, as one entry."""
    def carries_on(before: str, after: str) -> bool:
        before, after = before.strip(), after.strip()
        if not before or not after or "|" in before or "|" in after or _LEAD_MARK.match(after) or _LABELLED_LINE.match(after):
            return False
        return not before.endswith(_ENDS_A_SENTENCE) and after[:1].islower()

    out: List[Dict[str, Any]] = []
    for entry in found:
        last = out[-1] if out else None
        if (last is not None and not last.get("kind") and not entry.get("kind") and entry["at"] == last["last"] + 1
                and carries_on(lines[last["last"]], lines[entry["at"]])):
            last["last"] = entry["last"]
            last["lines"] += entry["lines"]
            last["marks"] += entry["marks"]
            last["covered"] = min(last["covered"], entry["covered"])
        else:
            out.append(entry)
    for entry in out:
        if entry.get("kind"):
            continue
        # The few words a sentence ends on, alone on the next line, may not
        # have been reported: one word is never looked at as a line, and
        # three may each be a word some short value holds. They are still
        # the end of the sentence shown, and a sentence shown without its
        # end reads as a different sentence.
        after = lines[entry["last"] + 1].strip() if entry["last"] + 1 < len(lines) else ""
        words = _norm(after).split()
        if 1 <= len(words) <= TAIL_WORDS and carries_on(lines[entry["last"]], after):
            entry["lines"].append(_LEAD_MARK.sub("", after))
            entry["marks"].append([None] * len(words))
    return out


def _as_reported(entry: Dict[str, Any], blob: str = "") -> Dict[str, Any]:
    """One missing line, or sentence, as the report gives it: its text, the
    lines of the page it is, and, when most of it IS in the result, the part
    that is not. ``blob`` is every value of the result: a part whose very
    words are printed somewhere, in that order, is not named as missing (a
    note in the margin, read on to the ends of two lines and printed whole
    under one of them)."""
    text = " ".join(entry["lines"])
    # "at" and "last": the first and last line of the original it is, counted
    # from 0 with blank lines counted. Two findings on neighbouring lines are
    # one loss to whoever reads them, and can be shown as one.
    reported: Dict[str, Any] = {"text": text, "covered": round(entry["covered"], 2), "at": entry["at"], "last": entry["last"]}
    if entry.get("kind"):
        # Not content: a heading, a page number, a length of time worked out
        # from dates. Reported so that it can be counted, and shown apart.
        reported["kind"] = entry["kind"]
        return reported
    if len(entry["lines"]) > 1:
        reported["lines"] = list(entry["lines"])
    spans = [match.span() for match in _LINE_WORD.finditer(text)]
    marks = [mark for line in entry["marks"] for mark in line]
    if len(spans) != len(marks):
        return reported
    said = [at for at, mark in enumerate(marks) if mark is not None]
    absent = [at for at in said if marks[at] is False]
    if not absent:
        return reported
    first, last = absent[0], absent[-1]
    inside = [at for at in said if first <= at <= last]
    outside = [at for at in said if not first <= at <= last]
    beside = [at for at in (max((at for at in outside if at < first), default=None),
                            min((at for at in outside if at > last), default=None)) if at is not None]
    if (sum(1 for at in outside if marks[at] == "solid") < PART_KEPT_WORDS or any(marks[at] != "solid" for at in beside)
            or sum(1 for at in inside if marks[at] is False) / len(inside) < PART_ABSENT):
        return reported
    piece = text[spans[first][0]:len(text) if last == said[-1] else spans[last][1]]
    piece = piece.strip().strip(",;:|-\u2013\u2014").strip()
    if piece and piece != text and f" {_norm(piece)} " not in blob:
        reported["lost"] = piece
    return reported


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


# ---------------------------------------------------------------------------
# Where things stand
# ---------------------------------------------------------------------------
# Everything above asks whether the words of a value are in the original. The
# checks below ask where. Each speaks only about values the original holds
# word for word, which is exactly what the comparison above passes:
#
# * a piece of a job's own heading lines that the job in the result does not
#   keep, though the same words are somewhere else in the result;
# * a bullet printed under one job that stands under another on the page, a
#   project that stands under an employer, a military entry that stands
#   under Education;
# * a location, title, employer, issuer or school that is on the page, but
#   not beside the entry it is given to.
#
# A job is first found on the page: its title and employer together, its
# dates nearby. A job that cannot be found for certain is left alone, and so
# is everything under it. No place, no opinion.

# A job's title and employer stand within this many characters, and this many
# lines, of each other.
HEAD_WINDOW = 250
HEAD_LINES = 2
# Two places for one job whose fit differs by fewer characters than this are
# as good as each other, and the job is then placed at neither.
AS_GOOD = 40
# A title or an employer written in more places than this is looked for in
# the first of them only, so a one-word title cannot make the search slow.
MOST_PLACES = 40
# How far a heading can run on when nothing printed under it is found.
ZONE_AFTER = 400
# An employer written once, this far at most above the first position held there.
GROUP_REACH = 600
# A value this long, found on the page, marks the place as a bullet's.
MARK_WORDS = 3
# A school stands within this many lines of its degree, further when it is
# written once over several degrees.
SCHOOL_LINES = 4
SHARED_SCHOOL_LINES = 8
# An issuer stands within this many lines of its certification.
ISSUER_LINES = 2
# A school's town stands within this many lines of the school or its degree.
TOWN_LINES = 2
# A line of a heading that holds only its dates is no longer than this.
DATE_LINE_WORDS = 10

# Words on a heading line that are not a piece of the heading: ways of
# writing a date or a length of time, what follows a company's name, and the
# parts of a web address.
_NOT_A_PIECE = frozenset(_MONTHS) | frozenset((
    "present current currently now ongoing date today till until since year years yr yrs month months mo mos "
    "inc incorporated llc ltd limited corp corporation co company plc gmbh llp pllc lp pvt pty "
    "www http https com org net page"
).split())
_JOINS_DATES = frozenset("through thru upto onward onwards".split())
# Headings that end the list of jobs: sections of their own that stand in the
# main text. Skills, education, certifications and languages are left out on
# purpose. A page with a sidebar is read a page at a time, so when the last
# job runs over a page break the sidebar's headings stand between its
# bullets, and taking one of them for the end of the jobs would report
# bullets that are exactly where they belong.
_AFTER_THE_JOBS = frozenset((
    "projects", "selected projects", "personal projects", "military service", "volunteer experience",
    "publications", "references", "references available upon request", "additional information",
))
# Words that make a heading a military one.
_OF_THE_FORCES = frozenset("military service army navy naval marine marines air force guard reserve veteran".split())
_OPENERS, _CLOSERS = "([{", ")]}"
_CELL_LABEL = re.compile(r"^[\s\u2022*+\-]*([^:\n]{2,40}):(?:\s|$)")


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _lines_of(value: Any) -> List[Tuple[int, str]]:
    """The lines of a list field, each with its index in the list."""
    if not isinstance(value, (list, tuple)):
        return []
    return [(index, str(line).strip()) for index, line in enumerate(value)
            if line is not None and str(line).strip()]


def _job_label(job: Dict[str, Any], index: int) -> str:
    return " at ".join(str(p) for p in (job.get("title"), job.get("company")) if p) or f"job {index + 1}"


class _Page:
    """The original as lines of words. A place is the index of a word; a
    stretch is (first word, one past the last)."""

    def __init__(self, source: _Source) -> None:
        self.source = source
        text = source.text
        breaks = [match.start() for match in re.finditer("\n", text)]
        self.row_of: List[int] = []                 # the line each word is on, blank lines not counted
        self.rows: List[List[int]] = []             # each line's first word and one past its last
        self._row_line: List[int] = []
        self._line_starts = [0] + [b + 1 for b in breaks]
        self._line_ends = breaks + [len(text)]
        line, last = 0, -1
        for index, (start, _stop) in enumerate(source.spans):
            while line < len(breaks) and breaks[line] < start:
                line += 1
            if line != last:
                self.rows.append([index, index + 1])
                self._row_line.append(line)
                last = line
            else:
                self.rows[-1][1] = index + 1
            self.row_of.append(len(self.rows) - 1)
        self._word_ends = [span[1] for span in source.spans]
        self._hits: Dict[str, List[Tuple[int, int]]] = {}

    def hits(self, value: Any) -> List[Tuple[int, int]]:
        """Every stretch of the original that is ``value``, word for word."""
        key = _norm(value) if isinstance(value, str) else ""
        if not key:
            return []
        if key not in self._hits:
            size = len(key.split())
            self._hits[key] = [(i, i + size) for i in self.source.find(key)]
        return self._hits[key]

    def chars(self, stretch: Tuple[int, int]) -> Tuple[int, int]:
        return self.source.spans[stretch[0]][0], self.source.spans[stretch[1] - 1][1]

    def span_rows(self, stretch: Tuple[int, int]) -> Tuple[int, int]:
        return self.row_of[stretch[0]], self.row_of[stretch[1] - 1]

    def line_chars(self, row: int) -> Tuple[int, int]:
        line = self._row_line[row]
        return self._line_starts[line], self._line_ends[line]

    def row_text(self, row: int) -> str:
        start, stop = self.line_chars(row)
        return self.source.text[start:stop].strip()

    def shown(self, row: int) -> str:
        return _LEAD_MARK.sub("", self.row_text(row))

    def word_at(self, char: int) -> int:
        """The word at or after a character offset."""
        return bisect_right(self._word_ends, char)

    def is_heading(self, row: int) -> bool:
        """A section heading the check knows, or a short line in capitals."""
        text = self.row_text(row)
        if _LEAD_MARK.match(text):
            return False
        n = _norm(text)
        if n in _HEADINGS or reads_as_heading(text):
            return True
        letters = [c for c in text if c.isalpha()]
        return bool(letters) and len(n.split()) <= 4 and all(c.isupper() for c in letters) and not any(c.isdigit() for c in text)

    def may_be_heading(self, row: int) -> bool:
        """Looser: any short line that reads like a heading. Used only to
        hold back a flag, never to raise one."""
        if self.is_heading(row):
            return True
        text = self.row_text(row)
        if _LEAD_MARK.match(text) or "|" in text or any(c.isdigit() for c in text):
            return False
        head = text.rstrip().rstrip(":").strip()
        if ":" in head or head.endswith((".", ",", ";")):
            return False
        # "Technical projects", "What I built": headings are as often
        # written like a sentence as in capitals.
        return 1 <= len(head.split()) <= 5 and head[0].isupper()


def _matching_dates(source: _Source, parsed: Any) -> List[int]:
    """Where a date is written on the page, in any form."""
    places = []
    for pos, year, month in source.date_mentions:
        if parsed == "present":
            if year is None:
                places.append(pos)
        elif year == parsed[0] and (parsed[1] is None or month in (None, parsed[1])):
            places.append(pos)
    return places


def _dates_beside(page: _Page, written: List[List[int]], parts: Sequence[Tuple[int, int]]) -> Tuple[int, int]:
    """How many of a job's dates are written near its title or employer at
    this place, and how far off in all. Measured from the two names, not
    from the stretch between them, or a stretch that takes in the job above
    would always look best."""
    ends = [page.chars(part) for part in parts]
    near = total = 0
    for places in written:
        gap = min((max(0, lo - p, p - hi) for p in places for lo, hi in ends), default=None)
        if gap is not None and gap <= DATE_WINDOW:
            near, total = near + 1, total + gap
    return near, total


def _find_jobs(page: _Page, jobs: List[Dict[str, Any]]) -> Dict[int, Tuple[int, int]]:
    """Where each job's heading stands: the stretch that holds its title and
    employer. A job is placed by its title and employer standing together,
    or by one of them with its dates beside it. Two places that fit equally
    well, or two jobs that fit one place, are left unplaced."""
    source = page.source
    found: Dict[int, Tuple[int, int]] = {}
    for index, job in enumerate(jobs):
        titles, companies = page.hits(_text(job.get("title")))[:MOST_PLACES], page.hits(_text(job.get("company")))[:MOST_PLACES]
        dates = [d for d in (_parse_date(job.get("start_date")), _parse_date(job.get("end_date"))) if d]
        written = [_matching_dates(source, d) for d in dates]

        # (dates not found near, how spread out, first word, one past the last)
        candidates: List[Tuple[int, int, int, int]] = []
        for title in titles:
            for company in companies:
                first, second = sorted((title, company))
                apart = page.row_of[second[0]] - page.row_of[first[1] - 1]
                gap = max(0, page.chars(second)[0] - page.chars(first)[1])
                if apart <= HEAD_LINES and gap <= HEAD_WINDOW:
                    near, total = _dates_beside(page, written, (title, company))
                    candidates.append((-near, gap + total, first[0], max(first[1], second[1])))
        if not candidates:
            singles = titles + companies
            for stretch in singles:
                near, total = _dates_beside(page, written, (stretch,))
                if near or (not dates and len(singles) == 1):
                    candidates.append((-near, total, stretch[0], stretch[1]))
        if not candidates:
            continue
        candidates.sort()
        best = candidates[0]
        rival = next((c for c in candidates[1:] if c[2] >= best[3] or c[3] <= best[2]), None)
        if rival and rival[0] == best[0] and rival[1] - best[1] < AS_GOOD:
            continue
        found[index] = (best[2], best[3])
    taken: Dict[Tuple[int, int], List[int]] = {}
    for index, stretch in found.items():
        taken.setdefault(stretch, []).append(index)
    return {index: stretch for index, stretch in found.items() if len(taken[stretch]) == 1}


class _Places:
    """Where the jobs of the result stand in the original, and which job each
    stretch of the page belongs to."""

    def __init__(self, page: _Page, resume: Dict[str, Any]) -> None:
        self.page = page
        experience = resume.get("experience")
        self.jobs: List[Dict[str, Any]] = [job if isinstance(job, dict) else {} for job in
                                           (experience if isinstance(experience, (list, tuple)) else [])]
        self.labels = [_job_label(job, i) for i, job in enumerate(self.jobs)]
        self.spots = _find_jobs(page, self.jobs)
        size = len(page.source.tokens)
        # Which job's bullet each word is part of (-1: none), and which job's
        # heading (-1: none).
        self.in_bullet = [-1] * size
        self.in_heading = [-1] * size
        marks: Set[int] = set()
        for index, job in enumerate(self.jobs):
            texts = [line for _n, line in _lines_of(job.get("highlights"))] + [_text(job.get("description"))]
            for text in texts:
                if len(_norm(text).split()) < MARK_WORDS:
                    continue
                for lo, hi in page.hits(text):
                    marks.add(lo)
                    self.in_bullet[lo:hi] = [index] * (hi - lo)
        for index, (lo, hi) in self.spots.items():
            for name in ("title", "company"):
                for a, b in page.hits(_text(self.jobs[index].get(name))):
                    if lo <= a and b <= hi:
                        self.in_heading[a:b] = [index] * (b - a)
        self.marks = sorted(marks)
        # Headings with nothing found between them share what follows: a page
        # that lists two positions and then the duties of both.
        self.order = sorted(self.spots, key=lambda i: self.spots[i])
        self.group_of: Dict[int, int] = {}
        self.group_starts: List[int] = []
        self.groups: List[List[int]] = []
        previous: Optional[int] = None
        for index in self.order:
            lo = self.spots[index][0]
            if previous is None or self._mark_between(previous, lo):
                self.group_starts.append(lo)
                self.groups.append([])
            self.groups[-1].append(index)
            self.group_of[index] = len(self.groups) - 1
            previous = lo
        self.spot_starts = [self.spots[i][0] for i in self.order]
        self.end = self._where_the_jobs_end()

    def _mark_between(self, lo: int, hi: int) -> bool:
        at = bisect_right(self.marks, lo)
        return at < len(self.marks) and self.marks[at] < hi

    def _where_the_jobs_end(self) -> int:
        """The first heading after the last job that ends the jobs: Projects,
        Volunteer experience and the like (_AFTER_THE_JOBS). Any other
        heading ends nothing, so "KEY ACHIEVEMENTS" under the last job stays
        part of it."""
        page = self.page
        if not self.order:
            return len(page.row_of)
        for row in range(page.row_of[self.spots[self.order[-1]][1] - 1] + 1, len(page.rows)):
            text = page.row_text(row)
            if not _LEAD_MARK.match(text) and _norm(text) in _AFTER_THE_JOBS:
                return page.rows[row][0]
        return len(page.row_of)

    def owner(self, place: int) -> Optional[int]:
        """The group of jobs a place on the page stands under: None before
        the first of them, and one more than the last group after the
        heading that ends them."""
        if place >= self.end:
            return len(self.groups)
        at = bisect_right(self.group_starts, place) - 1
        return at if at >= 0 else None

    def job_before(self, place: int) -> Optional[int]:
        at = bisect_right(self.spot_starts, place) - 1
        return self.order[at] if at >= 0 else None

    def zone(self, index: int) -> Tuple[int, int]:
        """A job's heading and what stands with it: back to the end of
        whatever is found before it, on to the first thing found after."""
        spans = self.page.source.spans
        lo, hi = self.spots[index]
        start, stop = lo, hi
        while (start > 0 and self.in_bullet[start - 1] < 0 and self.in_heading[start - 1] in (-1, index)
               and spans[lo][0] - spans[start - 1][0] <= HEAD_WINDOW):
            start -= 1
        while (stop < len(spans) and self.in_bullet[stop] < 0 and self.in_heading[stop] in (-1, index)
               and spans[stop][1] - spans[hi - 1][1] <= ZONE_AFTER):
            stop += 1
        return start, stop

    def stands_under(self, place: int) -> str:
        """Words for where a place on the page stands: the heading over it,
        or the job it is under."""
        page = self.page
        group = self.owner(place)
        row = page.row_of[place]
        jobs = self.groups[group] if group is not None and group < len(self.groups) else []
        floor = max((page.row_of[self.spots[i][1] - 1] for i in jobs if self.spots[i][0] <= place), default=-1)
        for above in range(row - 1, max(floor, row - 80), -1):
            if page.is_heading(above):
                return page.row_text(above).rstrip(":").strip()
        if jobs:
            return " / ".join(self.labels[i] for i in jobs)
        return "before the first job" if group is None else "after the last job"


def _grouped(found: List[Dict[str, Any]], key: Sequence[str], gather: Sequence[str]) -> List[Dict[str, Any]]:
    """One entry per finding, however many places it was made: the first
    stands for the rest, with a count and the places gathered into lists."""
    out: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
    for entry in found:
        mark = tuple(_norm(entry[k]) for k in key)
        if mark not in out:
            out[mark] = {**{k: v for k, v in entry.items() if k not in gather}, "count": 0, **{k: [] for k in gather}}
        kept = out[mark]
        kept["count"] += 1
        for k in gather:
            kept[k].append(entry[k])
    return list(out.values())


def _bullets_under_the_wrong_job(places: _Places) -> List[Dict[str, Any]]:
    """A bullet printed under one job whose words stand, on the page, under
    another job or before the first of them."""
    page, found = places.page, []
    judged: Set[int] = set()
    astray: Set[int] = set()
    for index in places.order:
        for n, bullet in _lines_of(places.jobs[index].get("highlights")):
            hits = page.hits(bullet)
            if len(_norm(bullet).split()) < 2 or not hits:
                continue
            judged.add(index)
            if places.group_of[index] in {places.owner(lo) for lo, _hi in hits}:
                continue
            astray.add(index)
            found.append({"label": f"Bullets under {places.labels[index]}",
                          "found_under": places.stands_under(hits[0][0]),
                          "fields": f"experience[{index}].highlights[{n}]", "values": bullet})
    # One job with bullets from elsewhere is a finding. Most jobs with their
    # bullets somewhere else means the page is not laid out the way this
    # reads it (duties ahead of their headings, columns read out of order),
    # and then nothing it could say is to be trusted.
    if len(astray) >= 2 and len(astray) * 3 > len(judged) * 2:
        return []
    return _grouped(found, ("label", "found_under"), ("fields", "values"))


def _projects_under_a_job(places: _Places, resume: Dict[str, Any]) -> List[Dict[str, Any]]:
    """A project the result lists on its own whose every mention on the page
    stands under a job, with no heading of its own over it."""
    page, found = places.page, []
    projects = [p if isinstance(p, dict) else {} for p in resume.get("projects") or []]
    names: Set[int] = set()
    for project in projects:
        for lo, hi in page.hits(_text(project.get("name"))):
            names.update(range(page.row_of[lo], page.row_of[hi - 1] + 1))

    written: Dict[str, int] = {}
    for row in range(len(page.rows)):
        key = _norm(page.row_text(row))
        written[key] = written.get(key, 0) + 1

    def job_over(place: int) -> Optional[int]:
        """The job a place stands under, when no heading of its own stands
        between. A heading written once ("PROJECTS") may open a section,
        even between two jobs: a sidebar is read between the pages of the
        work history. A heading the page repeats ("Key Projects:" under
        each employer) is part of the jobs."""
        job = places.job_before(place)
        if job is None:
            return None
        between = range(page.row_of[places.spots[job][1] - 1] + 1, page.row_of[place])
        headings = [row for row in between if row not in names and page.may_be_heading(row)]
        return job if all(written[_norm(page.row_text(row))] > 1 for row in headings) else None

    for index, project in enumerate(projects):
        name = _text(project.get("name"))
        texts = [name] if len(_norm(name)) >= 5 else []
        texts += [t for t in [_text(project.get("description"))] + [line for _n, line in _lines_of(project.get("highlights"))]
                  if len(_norm(t).split()) >= MARK_WORDS]
        hits = [hit for text in texts for hit in page.hits(text)]
        over = [job_over(lo) for lo, _hi in hits]
        if not hits or any(job is None for job in over):
            continue
        found.append({"label": "Projects", "found_under": places.labels[over[0]],
                      "fields": f"projects[{index}]", "values": name or texts[0]})
    return _grouped(found, ("label", "found_under"), ("fields", "values"))


def _military_under_education(page: _Page, resume: Dict[str, Any]) -> List[Dict[str, Any]]:
    """A military entry whose every line stands, on the page, under the
    Education heading: a course, or a school given by name only, printed
    as service. Its branch, rank and title are looked at as well as its
    lists, since a school's name can be put in any of them."""
    found = []
    # A school's name in capitals on a line of its own looks like a heading.
    # A line that holds a school or degree the result lists under education
    # is not one.
    schooling: Set[int] = set()
    for entry in resume.get("education") or []:
        for name in ("institution", "degree"):
            for hit in page.hits(_text(entry.get(name)) if isinstance(entry, dict) else ""):
                schooling.update(range(page.row_of[hit[0]], page.row_of[hit[1] - 1] + 1))

    def section(place: int, own: Set[int]) -> str:
        """The heading a place stands under, looking up from the line above
        it and past the entry's own lines. Any line on the way that reads
        like a heading and names the forces ("Military training", "Army
        schools:") is taken for the heading, whatever its letters."""
        for row in range(page.row_of[place] - 1, -1, -1):
            if row in schooling or row in own:
                continue
            if page.is_heading(row) or (page.may_be_heading(row) and _OF_THE_FORCES & set(_norm(page.row_text(row)).split())):
                return page.row_text(row).rstrip(":").strip()
        return ""

    for index, entry in enumerate(resume.get("military") or []):
        if not isinstance(entry, dict):
            continue
        # One word ("Army") is on too many lines to say where it came from.
        texts = [_text(entry.get(name)) for name in ("title", "branch", "rank")]
        for name in ("responsibilities", "awards", "training", "deployments"):
            texts += [line for _n, line in _lines_of(entry.get(name))]
        texts = [text for text in texts if len(_norm(text).split()) >= 2 and page.hits(text)]
        hits = [hit for text in texts for hit in page.hits(text)]
        own = {row for hit in hits for row in range(page.row_of[hit[0]], page.row_of[hit[1] - 1] + 1)}
        over = [section(lo, own) for lo, _hi in hits]
        words = [set(_norm(heading).split()) for heading in over]
        if not over or not all({"education", "academic"} & w and not (_OF_THE_FORCES | {"training"}) & w for w in words):
            continue
        found.append({"label": "Military service", "found_under": over[0], "fields": f"military[{index}]", "values": texts[0]})
    return _grouped(found, ("label", "found_under"), ("fields", "values"))


# Headings a resume puts over its jobs.
_OVER_THE_JOBS = frozenset((
    "experience", "work experience", "professional experience", "employment", "employment history", "work history",
    "career history", "relevant experience", "professional history", "career experience",
))


def _among_the_jobs(page: _Page, entry: Any) -> Optional[Tuple[str, int]]:
    """For a military entry with a title and duties of its own, every line
    of which stands, on the page, under the heading over the jobs: that
    heading, and the first word of its duties. None for any other entry. An
    entry that holds only a branch, a rank, a clearance or awards is not a
    job, wherever it stands."""
    if not isinstance(entry, dict):
        return None
    duties = [line for _n, line in _lines_of(entry.get("responsibilities")) if len(_norm(line).split()) >= MARK_WORDS]
    title = _text(entry.get("title")) or _text(entry.get("rank"))
    # Where it stands is read from its duties. A title alone can be
    # written anywhere, in a summary as easily as over a job.
    if not title or not any(page.hits(duty) for duty in duties):
        return None
    texts = [text for text in duties + ([title] if len(_norm(title).split()) >= 2 else []) if page.hits(text)]
    over = []
    for text in texts:
        for lo, _hi in page.hits(text):
            row = next((row for row in range(page.row_of[lo] - 1, -1, -1) if page.is_heading(row)), None)
            over.append(page.row_text(row).rstrip(":").strip() if row is not None else "")
    if not over or not all(_norm(heading) in _OVER_THE_JOBS for heading in over):
        return None
    return over[0], min(lo for duty in duties for lo, _hi in page.hits(duty))


def _military_job_among_the_jobs(page: _Page, resume: Dict[str, Any]) -> List[Dict[str, Any]]:
    """A job the resume lists among the others, taken out of them and
    printed as service (see ``_among_the_jobs``)."""
    found = []
    for index, entry in enumerate(resume.get("military") or []):
        stands = _among_the_jobs(page, entry)
        if stands:
            found.append({"label": "Military service", "found_under": stands[0], "fields": f"military[{index}]",
                          "values": _text(entry.get("title")) or _text(entry.get("rank"))})
    return _grouped(found, ("label", "found_under"), ("fields", "values"))


def military_jobs_among_the_jobs(original_text: str, military: Any, jobs: Any) -> List[Tuple[int, int]]:
    """Military entries that are jobs the resume lists among its jobs, each
    with its place there: (index in ``military``, index in ``jobs`` of the
    job it stands before; the number of jobs when it stands after them all).

    Told that a military job is a job like any other, the model still files
    one under military service now and then, and the result then prints it
    after all the jobs under a heading the resume does not have. Where each
    job stands is taken from its bullets: the first job whose bullets begin
    further down the page than the entry's duties is the one it stands
    before. A job whose bullets are not on the page is passed over."""
    page = _Page(_Source(original_text or ""))
    places: List[Optional[int]] = []
    for job in jobs if isinstance(jobs, (list, tuple)) else []:
        lines = (_lines_of(job.get("responsibilities")) + _lines_of(job.get("highlights"))) if isinstance(job, dict) else []
        hits = [lo for _n, line in lines if len(_norm(line).split()) >= MARK_WORDS for lo, _hi in page.hits(line)]
        places.append(min(hits) if hits else None)
    out = []
    for index, entry in enumerate(military if isinstance(military, (list, tuple)) else []):
        stands = _among_the_jobs(page, entry)
        if stands:
            before = next((i for i, place in enumerate(places) if place is not None and place > stands[1]), len(places))
            out.append((index, before))
    return out


def _written_once_above(places: _Places, index: int, name: str, hit: Tuple[int, int]) -> bool:
    """Is this the title or employer of job ``index``, written once above the
    positions it covers? Nothing but jobs with the same title or employer may
    stand between. An employer may also stand alone a little above its
    first position, with a paragraph about it between."""
    page, lo = places.page, places.spots[index][0]
    if hit[0] >= lo:
        return False
    between = [i for i in places.order if i != index and places.spots[i][1] > hit[0] and places.spots[i][0] < lo]
    if not between:
        return name == "company" and page.chars((lo, lo + 1))[0] - page.chars(hit)[1] <= GROUP_REACH
    return all(_norm(places.jobs[i].get(name)) == _norm(places.jobs[index].get(name)) for i in between)


# A label over a group: "Harbourline ACE certification (claims core
# systems):" with three certificates listed under it. The three were given
# the issuer the label names, and that was reported as an issuer taken from
# another entry, because the label had been kept as a certificate as well.
# A line that ends in a colon speaks for the lines under it, as far as the
# next such line or the next heading, and no further than GROUP_ROWS lines.
GROUP_ROWS = 12


def _labels_a_group(page: _Page, label: int, row: int) -> bool:
    """Does line ``label`` end in a colon and stand over line ``row``, with
    no heading and no other such label between them?"""
    if not 0 < row - label <= GROUP_ROWS or not page.row_text(label).rstrip().endswith(":"):
        return False
    return not any(page.is_heading(between) or page.row_text(between).rstrip().endswith(":") for between in range(label + 1, row))


def _issuer_beside(page: _Page, named: Tuple[int, int], issued: Tuple[int, int], others: Set[int]) -> bool:
    """Is an issuer written beside this certification? ``others`` are the
    lines that hold the names of other certifications."""
    first, last = page.span_rows(named)
    top, bottom = page.span_rows(issued)
    if top <= last and bottom >= first:
        return True         # on the certification's own line
    if bottom < first and _labels_a_group(page, bottom, first):
        return True         # in the label over the group this one is listed in
    if any(row in others for row in range(top, bottom + 1)):
        return False        # on the line of another certification
    between = range(last + 1, top) if top > last else range(bottom + 1, first)
    if len(between) < ISSUER_LINES and not any(row in others for row in between):
        return True         # a line or two off, with no other certification between
    # Written once over a list: nothing but other certifications between.
    return bottom < first and all(row in others for row in between)


def _school_with_degree(page: _Page, rows: Tuple[int, int], anchor: Tuple[int, int], reach: int, barriers: Set[int]) -> bool:
    """Is a school, on lines ``rows``, written with the degree on lines
    ``anchor``? ``barriers`` are the lines of other entries' degrees."""
    if rows[0] <= anchor[1] and rows[1] >= anchor[0]:
        return True         # on the degree's own line
    if rows[0] > anchor[1] + reach or rows[1] < anchor[0] - reach:
        return False
    # From the degree to the school, the school's own lines included: a
    # school on the line of another entry's degree is that entry's.
    passed = range(anchor[1] + 1, rows[1] + 1) if rows[0] > anchor[1] else range(rows[0], anchor[0])
    return not any(row in barriers or page.is_heading(row) for row in passed)


def _values_from_elsewhere(places: _Places, resume: Dict[str, Any], status: Dict[str, str]) -> List[Dict[str, Any]]:
    """A value the page holds, but not beside the entry the result gives it
    to: a job's location, title or employer away from the job's heading, an
    issuer away from its certification, a school away from its degree."""
    page, found = places.page, []

    def loose(value: str) -> List[Tuple[int, int]]:
        """The places a value is written outside the bullets of any job."""
        return [hit for hit in page.hits(value) if places.in_bullet[hit[0]] < 0]

    def report(label: str, value: str, field: str, where: str) -> None:
        hits = page.hits(value)
        found.append({"label": label, "value": value, "found": page.shown(page.row_of[hits[0][0]]),
                      "fields": field, "where": where})

    for index in places.order:
        job = places.jobs[index]
        start, stop = places.zone(index)
        company = _text(job.get("company"))
        for name, label in (("location", "Job location"), ("title", "Job title"), ("company", "Employer")):
            value = _text(job.get(name))
            field = f"experience[{index}].{name}"
            if not value or status.get(field) != "ok" or not page.hits(value):
                continue
            if any(start <= hit[0] < stop for hit in page.hits(value)):
                continue
            if name == "location":
                # Written once beside the employer's name, for every position held there.
                beside = {row + step for hit in loose(company) for row in page.span_rows(hit) for step in (-1, 0, 1)}
                if any(page.row_of[hit[0]] in beside for hit in loose(value)):
                    continue
            elif any(_written_once_above(places, index, name, hit) for hit in loose(value)):
                continue
            report(label, value, field, places.labels[index])
        # A note stands beside its own job's title or employer: in the
        # job's heading, or on a line that names either of them, which is
        # where it is when one employer is written once over two positions.
        # A line that is another job's heading does not count, unless that
        # job is with the same employer.
        named: Set[int] = set()
        for name in ("title", "company"):
            for hit in loose(_text(job.get(name))):
                other = places.in_heading[hit[0]]
                if other in (-1, index) or (name == "company" and _norm(places.jobs[other].get("company")) == _norm(company)):
                    named.update(range(page.span_rows(hit)[0], page.span_rows(hit)[1] + 1))
        for n, note in _lines_of(job.get("notes")):
            field = f"experience[{index}].notes[{n}]"
            if status.get(field) != "ok" or not page.hits(note):
                continue
            if any(start <= hit[0] < stop or page.row_of[hit[0]] in named for hit in page.hits(note)):
                continue
            report("Note beside job", note, field, places.labels[index])

    certifications = [c if isinstance(c, dict) else {} for c in resume.get("certifications") or []]
    name_rows = []
    for cert in certifications:
        rows: Set[int] = set()
        for hit in page.hits(_text(cert.get("name"))):
            first, last = page.span_rows(hit)
            rows.update(range(first, last + 1))
        name_rows.append(rows)
    for index, cert in enumerate(certifications):
        name, issuer = _text(cert.get("name")), _text(cert.get("issuer"))
        if not page.hits(name) or not page.hits(issuer) or status.get(f"certifications[{index}].issuer") != "ok":
            continue
        others: Set[int] = set().union(*(rows for i, rows in enumerate(name_rows) if _norm(certifications[i].get("name")) != _norm(name)))
        if not any(_issuer_beside(page, named, issued, others) for named in page.hits(name) for issued in page.hits(issuer)):
            report("Certification issuer", issuer, f"certifications[{index}].issuer", name)

    education = [e if isinstance(e, dict) else {} for e in resume.get("education") or []]
    for index, entry in enumerate(education):
        school, degree, subject = _text(entry.get("institution")), _text(entry.get("degree")), _text(entry.get("field_of_study"))
        if not page.hits(school) or not page.hits(degree) or status.get(f"education[{index}].institution") != "ok":
            continue
        anchors = [page.span_rows(hit) for hit in page.hits(degree)]
        anchors += [rows for rows in (page.span_rows(hit) for hit in page.hits(subject))
                    if any(rows[0] <= last + 1 and rows[1] >= first - 1 for first, last in anchors)]
        # A school written once over several degrees reaches further, and
        # past the other degrees. Otherwise another entry's degree, or a
        # section heading, between the two means the school is not this
        # entry's. An employer's name is not a school's.
        shared = sum(1 for other in education if _norm(other.get("institution")) == _norm(school)) > 1
        reach = SHARED_SCHOOL_LINES if shared else SCHOOL_LINES
        # A school written once over several degrees reaches past the
        # degrees it is given to, and no further: the degree of an entry
        # with ANOTHER school between the two still ends it. Without that, a
        # run of courses that names no school took the university written
        # three lines below, past two other schools' degrees.
        barriers = {row for i, other in enumerate(education)
                    if i != index and not (shared and _norm(other.get("institution")) == _norm(school))
                    for hit in page.hits(_text(other.get("degree"))) for row in page.span_rows(hit)}
        rows = [page.span_rows(hit) for hit in loose(school) if places.in_heading[hit[0]] < 0]
        if any(_school_with_degree(page, found_at, anchor, reach, barriers) for found_at in rows for anchor in anchors):
            continue
        report("School", school, f"education[{index}].institution", degree)

    # A school's town is written beside the school or its degree. The home
    # town from the top of the page, given to a school that names no town,
    # is on the page and nowhere near.
    for index, entry in enumerate(education):
        town = _text(entry.get("location"))
        named = [page.span_rows(hit) for name in ("institution", "degree") for hit in page.hits(_text(entry.get(name)))]
        if not page.hits(town) or not named or status.get(f"education[{index}].location") != "ok":
            continue
        rows = [page.span_rows(hit) for hit in page.hits(town)]
        if not any(top <= last + TOWN_LINES and bottom >= first - TOWN_LINES for top, bottom in rows for first, last in named):
            report("School location", town, f"education[{index}].location",
                   _text(entry.get("institution")) or _text(entry.get("degree")))

    for index, line, under in _lines_under_another_school(page, education):
        entry = education[index]
        report("Line under school", line, f"education[{index}].description",
               " at ".join(part for part in (_text(entry.get("degree")), _text(entry.get("institution"))) if part))
        # The line that does say it is the line itself. What tells a person
        # where it belongs is the entry it stands under.
        found[-1]["under"] = under
    return _grouped(found, ("label", "value"), ("fields", "where"))


def _lines_under_another_school(page: _Page, education: List[Dict[str, Any]]) -> List[Tuple[int, str, str]]:
    """Lines a school is given that stand, in the original, under another
    school of the result: (the school's place in ``education``, the line,
    the original's own line for the entry it stands under).

    A line is under the entry whose own line is the nearest above it. An
    entry's own lines are its degree's and its school's. Two degrees at one
    school may each write the school, so a school's name on the line of
    another entry's degree is that entry's line and not this one's. A line
    written under both schools is each one's own. A line above every entry,
    and an entry the page does not name as the result does, are not judged:
    there is nothing to go by, and a name that is not on the page is flagged
    itself.
    """
    def rows_of(value: Any) -> Set[int]:
        rows: Set[int] = set()
        for hit in page.hits(_text(value)):
            first, last = page.span_rows(hit)
            rows.update(range(first, last + 1))
        return rows

    degrees = [rows_of(entry.get("degree")) for entry in education]
    heads: List[Set[int]] = []
    for index, entry in enumerate(education):
        of_others: Set[int] = set().union(*(rows for other, rows in enumerate(degrees) if other != index))
        heads.append(degrees[index] | (rows_of(entry.get("institution")) - of_others))

    def owners(row: int) -> Tuple[int, Set[int]]:
        nearest, who = -1, set()
        for index, rows in enumerate(heads):
            above = max((own for own in rows if own <= row), default=-1)
            if above > nearest:
                nearest, who = above, {index}
            elif above == nearest and above >= 0:
                who.add(index)
        return nearest, who

    found: List[Tuple[int, str, str]] = []
    for index, entry in enumerate(education):
        if not heads[index]:
            continue
        for line in _text(entry.get("description")).split("\n"):
            under = [owners(page.span_rows(hit)[0]) for hit in page.hits(line.strip())]
            stands = [head for head, who in under if who]
            if stands and not any(index in who for _head, who in under):
                found.append((index, line.strip(), page.shown(stands[0])))
    return found


_BESIDE_WORDS = 4


def _made_of(words: Tuple[str, ...], values: Set[Tuple[str, ...]]) -> bool:
    """Is a run of words nothing but whole values, one after another?"""
    at = 0
    while at < len(words):
        if words[at] in _STOPWORDS or words[at].isdigit():
            at += 1
            continue
        size = next((n for n in range(min(_BESIDE_WORDS, len(words) - at), 0, -1) if words[at:at + n] in values), 0)
        if not size:
            return False
        at += size
    return True


def _lost_from_headings(places: _Places, resume: Dict[str, Any], status: Dict[str, str],
                        missing: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Pieces of a job's own heading lines that the job in the result does not
    hold. The line check passes a heading whose missing word is somewhere in
    the result, so "(Contract)" kept beside one job covered every job that
    lost it. Here a heading is accounted for by its own job only."""
    page, source = places.page, places.page.source
    tokens, spans, text = source.tokens, source.spans, source.text
    reported = {line for entry in missing for line in [entry.get("text")] + list(entry.get("lines") or [])}
    # A page header that falls between the lines of a heading, and a sidebar
    # read straight across, put words on a heading's line that are no piece
    # of it: the person's name and contact details, and skills the result
    # holds as skills.
    info = resume.get("personal_info") if isinstance(resume.get("personal_info"), dict) else {}
    own: Set[str] = set()
    for name in ("name", "email", "phone", "linkedin", "github", "website"):
        own.update(_norm(info.get(name)).split())
    beside: Set[Tuple[str, ...]] = set()
    for name in ("skills", "languages"):
        for entry in resume.get(name) or []:
            words = tuple(_norm(entry.get("name") if isinstance(entry, dict) else entry).split())
            if 1 <= len(words) <= _BESIDE_WORDS:
                beside.add(words)
    found = []
    for index in places.order:
        job = places.jobs[index]
        fields = [f"experience[{index}].{name}" for name in ("title", "company", "location", "start_date", "end_date")]
        if any(status.get(field, "ok") != "ok" for field in fields):
            continue        # already flagged, and what the heading lost is part of that flag
        lo, hi = places.spots[index]
        start, stop = places.zone(index)
        first, last = page.span_rows((lo, hi))

        heading = set(range(first, last + 1))
        # Its dates, where they are on a line of their own beside the
        # heading: a short line, not the start of a bullet that happens to
        # name a year of the job.
        beside_it = [row for row in range(first - HEAD_LINES, last + HEAD_LINES + 1)
                     if 0 <= row < len(page.rows) and page.rows[row][0] >= start and page.rows[row][1] <= stop
                     and page.rows[row][1] - page.rows[row][0] <= DATE_LINE_WORDS and not _LEAD_MARK.match(page.row_text(row))]
        for parsed in (_parse_date(job.get("start_date")), _parse_date(job.get("end_date"))):
            rows = {page.row_of[min(page.word_at(p), len(tokens) - 1)] for p in _matching_dates(source, parsed)} if parsed else set()
            if not heading & rows:
                heading.update(sorted(rows.intersection(beside_it), key=lambda row, top=first: abs(row - top))[:1])

        # What the job holds of its heading. Its title, employer and location
        # count where they are written, so "(Medical Records)" after an
        # employer is not covered by the title "Records Clerk". Its other
        # short values count word by word, wherever the note was put.
        held: Set[int] = set()
        claimed: Set[str] = set()
        for key, value in job.items():
            if key in ("title", "company", "location"):
                for a, b in page.hits(_text(value)):
                    held.update(range(a, b))
            elif isinstance(value, str) and key != "description":
                claimed.update(_norm(value).split())
            for _n, line in _lines_of(value):
                words = _norm(line).split()
                if key == "notes" or len(_content(words)) <= _SHORT_VALUE:
                    claimed.update(words)

        for row in sorted(heading):
            if page.shown(row) in reported:
                continue
            a, b = page.rows[row]
            # A label ("Client:", "Duration:") and a column heading are not a
            # piece of the heading, however often they are left out.
            labels: Set[int] = set()
            offset, line_end = page.line_chars(row)
            for cell in text[offset:line_end].split("|"):
                label = _CELL_LABEL.match(cell)
                whole = _norm(cell)
                for at in range(a, b):
                    if not offset <= spans[at][0] < offset + len(cell):
                        continue
                    if whole in _HEADER_CELLS or whole in _HEADINGS or (label and spans[at][1] <= offset + label.end(1)):
                        labels.add(at)
                offset += len(cell) + 1
            run: List[int] = []
            runs: List[List[int]] = []
            for at in range(a, b + 1):
                token = tokens[at] if at < b else ""
                neutral = at < b and (token in _STOPWORDS or token.isdigit())
                kept = at < b and not neutral and (
                    at in held or token in claimed or token in _NOT_A_PIECE or token in own or at in labels
                    or len(token) < 2 or places.in_bullet[at] >= 0 or places.in_heading[at] not in (-1, index))
                if at == b or kept:
                    while run and (tokens[run[-1]] in _STOPWORDS or tokens[run[-1]].isdigit()):
                        run.pop()
                    # A word that only joins two dates ("2019 through 2021",
                    # printed "2019 - 2021") is no piece of the heading. It
                    # stays part of a longer piece: "(through Example
                    # Staffing)" is still reported whole.
                    if (run and any(len(tokens[i]) >= 3 and tokens[i].isalpha() for i in run)
                            and not all(tokens[i] in _JOINS_DATES for i in run)
                            and not _made_of(tuple(tokens[i] for i in run), beside)):
                        runs.append(run)
                    run = []
                elif run or not neutral:
                    run.append(at)
            for run in runs:
                left, right = spans[run[0]][0], spans[run[-1]][1]
                if left > 0 and right < len(text) and text[left - 1] in _OPENERS and text[right] in _CLOSERS:
                    left, right = left - 1, right + 1
                found.append({"text": text[left:right], "fields": f"experience[{index}]",
                              "where": places.labels[index], "lines": page.shown(row)})
    return _grouped(found, ("text",), ("fields", "where", "lines"))


# ---------------------------------------------------------------------------
# What the result says against itself, and what it says more firmly
# ---------------------------------------------------------------------------
# Two more ways a result is wrong with every word of it on the page.
#
# * A job is headed with one pair of dates and its own first line gives
#   another. A resume that lists several roles under one client writes the
#   client's dates on the heading and each role's own dates at the start of
#   the role. Given the client's dates, every role is dated wrongly, and both
#   pairs of dates are on the page beside the job.
# * A word that grades or limits a claim is in the original more often than
#   in the result: "familiar with" before a list of tools, "(expected)" beside
#   a degree, "client" beside a firm. The line still counts as kept, because
#   one stray word is let through, and what is left claims more.

_ONE_DATE = (rf"(?:\b(?:{_MONTH_NAME})\.?,?\s+(?:19|20)\d\d|(?:0?[1-9]|1[0-2])\s?[/.]\s?(?:19|20)\d\d"
             r"|(?:19|20)\d\d[-/](?:0[1-9]|1[0-2])(?!\d)|(?:19|20)\d\d)")
_NOW = r"(?:present|current|now|today|ongoing|to date)"
_RANGE_RE = re.compile(
    rf"(?<![\d/])({_ONE_DATE})\s*(?:-|\u2013|\u2014|\u2012|\u2212|~|\bto\b|\buntil\b|\bthrough\b)+\s*({_ONE_DATE}|{_NOW})(?![\d/])",
    re.IGNORECASE)


def _same_date(a: Any, b: Any) -> bool:
    if a == "present" or b == "present":
        return a == b
    return a[0] == b[0] and (a[1] is None or b[1] is None or a[1] == b[1])


def _dates_contradicted(resume: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Jobs whose first line gives a range of dates that is not the range
    the job is headed with."""
    found = []
    experience = resume.get("experience")
    for index, job in enumerate(experience if isinstance(experience, (list, tuple)) else []):
        if not isinstance(job, dict):
            continue
        heading = (_parse_date(job.get("start_date")), _parse_date(job.get("end_date")))
        if not all(heading):
            continue
        bullets = [line for _n, line in _lines_of(job.get("highlights"))]
        if not bullets:
            continue
        written = [(match.group(0), (_parse_date(match.group(1)), _parse_date(match.group(2))))
                   for match in _RANGE_RE.finditer(re.sub(r"\s+", " ", bullets[0]))]
        written = [(text, pair) for text, pair in written if all(pair)]
        if not written or any(_same_date(heading[0], pair[0]) and _same_date(heading[1], pair[1]) for _text_, pair in written):
            continue
        found.append({"field": f"experience[{index}]", "label": _job_label(job, index),
                      "value": " - ".join(str(job.get(name)).strip() for name in ("start_date", "end_date")),
                      "found": written[0][0], "line": bullets[0]})
    return found


# Words that grade or limit a claim. Each is counted as written here, after
# case and punctuation are taken out ("part-time" is "part time").
_LIMITS = (
    "proficient", "proficiency", "familiar", "familiarity", "basic", "beginner", "beginners", "intermediate", "advanced",
    "expert", "novice", "working knowledge", "some experience", "exposure to", "limited", "fluent", "native",
    "conversational", "elementary", "in progress", "expected", "anticipated", "pursuing", "ongoing", "incomplete",
    "not completed", "coursework", "candidate for", "trained", "training only", "certified", "expired", "inactive",
    "lapsed", "former", "formerly", "acting", "interim", "volunteer", "part time", "contract", "contractor",
    "temporary", "internship", "intern", "freelance", "client", "on behalf of",
    # What kind of credential a line of education names. "Supply Chain
    # Analytics Certificate" under a degree, with its last word left out,
    # was printed as that degree's second subject.
    "certificate", "diploma", "minor",
    # Study that was begun and not finished at a school. "(transferred)"
    # beside two years at one, left out, reads as a qualification gained there.
    "transferred", "withdrew", "did not complete", "no degree",
)
# Fields the application fills in for itself, which are not the resume's words.
_NOT_ITS_WORDS = frozenset(("category", "keywords", "bullet_points", "bullet_count"))


def _said(node: Any, out: List[str]) -> List[str]:
    """Every piece of text the result holds, each on its own."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key not in _NOT_THE_RESUME and key not in _NOT_ITS_WORDS:
                _said(value, out)
    elif isinstance(node, (list, tuple)):
        for value in node:
            _said(value, out)
    elif isinstance(node, str):
        if _norm(node):
            out.append(_norm(node))
    return out


def _limits_dropped(source: _Source, resume: Dict[str, Any], told: Sequence[str]) -> List[Dict[str, Any]]:
    """Words that grade or limit a claim and are in the original more often
    than in the result. ``told`` is what the other lists already show the
    reviewer of the original: a word in one of those is not reported twice."""
    page = _Page(source)
    # A heading over skills is written once on the page and held by every
    # skill under it. Counted once, or five skills would hide four drops.
    skills = [skill for skill in resume.get("skills") or [] if isinstance(skill, dict)]
    headings = list(dict.fromkeys(_norm(skill.get("group")) for skill in skills if _norm(skill.get("group"))))
    values = _said({**resume, "skills": [{**skill, "group": None} if isinstance(skill, dict) else skill
                                         for skill in resume.get("skills") or []]}, []) + headings
    # Two spaces between values, so that no run of words spans two of them.
    said = "  " + "  ".join(values) + "  "
    shown = "  " + "  ".join(_norm(text) for text in told if text) + "  "
    held = [value.split() for value in values]
    found = []
    for limit in _LIMITS:
        # A heading, or a row of a table's headings, makes no claim to limit.
        places = [place for place in source.find(limit)
                  if not page.is_heading(page.row_of[place]) and not _is_table_header(page.row_text(page.row_of[place]))]
        if not places:
            continue
        want = limit.split()
        size = len(want)
        short = len(places) - sum(1 for words in held for at in range(len(words) - size + 1) if words[at:at + size] == want)
        if short <= 0:
            continue
        loose: List[int] = []
        unplaced: List[int] = []
        for place in places:
            before = source.tokens[place - 1] if place else ""
            after = source.tokens[place + size] if place + size < len(source.tokens) else ""
            with_before, with_after = f" {before} {limit} ", f" {limit} {after} "
            if (before and with_before in shown) or (after and with_after in shown):
                short -= 1      # the reviewer is already shown this one
            elif (before and with_before in said) or (after and with_after in said):
                unplaced.append(place)
            else:
                loose.append(place)
        if short <= 0:
            continue
        # The ones the result holds with neither neighbour are the ones it
        # dropped. When every one has a neighbour (the same phrase written
        # twice and kept once), any of them may be the one.
        lines = list(dict.fromkeys(page.shown(page.row_of[place]) for place in (loose or unplaced)))
        found.append({"word": limit, "count": min(short, len(loose)) if loose else short, "lines": lines})
    return found


# ---------------------------------------------------------------------------
# A table that lost cells
# ---------------------------------------------------------------------------
# A table of short things ("6 | Python | 3 | Excel", "Spanish | Fluent") is
# where a result loses most with least to show for it. Seen on a real
# resume: a table of 21 skills, each with a figure for years, came back as
# 14 skills and no figure, and the only lines reported missing were the
# table's own headings. A line is looked at as a whole, and a row that kept
# three of its four words is a line that was kept; a figure is "in the
# result" when any date has that number for its month.
#
# So a table is looked at cell by cell. A row is a line of two or more
# short cells set apart by " | "; TABLE_ROWS rows one after another, blank
# lines not counted, are a table. A cell is kept when the result holds it
# as a value, or in a short value that is not a sentence of a job or of the
# summary, where one word of twelve is no evidence of anything. A figure is
# kept only together with the cell it belongs to, which is the cell after
# it when the table's rows begin with a figure and the cell before it
# otherwise. A row whose cells all stand in one value, of any length, was
# kept as that value: a row copied out as a line, or a grid's headings run
# into the paragraph above them. Each table is reported once, with its rows
# that lost something, and those rows are then not also listed as missing
# lines.
TABLE_ROWS = 3
TABLE_CELL_WORDS = 10
TABLE_VALUE_WORDS = 12
_CELL_SPLIT = re.compile(r"\s\|\s")
_FIGURE_CELL = re.compile(r"^[<>~]?\s*(?:\d{1,2}(?:[.,]\d+)?|[.,]\d+)(?:\s*[-\u2013]\s*\d{1,2})?\s*\+?\s*(?:years?|yrs?|months?|mos?)?\.?\+?$",
                          re.IGNORECASE)
_PROSE_FIELD = re.compile(r"\.(?:highlights|responsibilities)\[|\.description$|\.summary$")


def _tables(text: str) -> List[List[Tuple[str, List[str]]]]:
    """The tables of the original: each a list of rows, a row being the line
    as shown and its cells."""
    tables: List[List[Tuple[str, List[str]]]] = []
    run: List[Tuple[str, List[str]]] = []
    for raw in text.split("\n") + ["."]:
        line = raw.strip()
        if not line:
            continue
        shown = _LEAD_MARK.sub("", line)
        cells = [cell.strip() for cell in _CELL_SPLIT.split(shown)]
        cells = [cell for cell in cells if _norm(cell)]
        if len(cells) >= 2 and all(len(cell.split()) <= TABLE_CELL_WORDS for cell in cells):
            run.append((shown, cells))
            continue
        if len(run) >= TABLE_ROWS:
            tables.append(run)
        run = []
    return tables


def _as_written(value: Any) -> str:
    """A cell or a name with its signs kept, so that "C#" is not "C++".
    Without them the two are one word, and one would be given the other's
    figure."""
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).lower().split())


def figures_beside_skills(original_text: str, skills: Sequence[Tuple[str, Optional[str]]]) -> Dict[int, str]:
    """Skills that a table of the original gives a figure for, each with
    that figure put after its name in brackets: "Python" becomes
    "Python (6)" where the page has the row "6 | Python". By the skill's
    place in ``skills``, which is (name, label) for each.

    A model keeps the skills of such a table and leaves the figures out. It
    was told to keep them, did so on made-up tables and did not on the real
    one, so they are read from the page here, where nothing is left to
    chance: the figure is the cell's own text, and the skill is one the
    result already holds under exactly the cell's words.

    The figure belongs to the cell after it when the table's rows begin
    with a figure, and to the cell before it otherwise, as the check of
    tables has it. A year in the next cell again ("Python | 6 | 2024") goes
    with the figure. A skill is given a figure once, and only a skill with
    no label, or one whose label is a heading of this table: the same word
    under "Languages:" somewhere else on the page is another entry.
    """
    out: Dict[int, str] = {}
    by_name: Dict[str, List[int]] = {}
    for index, (name, _label) in enumerate(skills):
        by_name.setdefault(_as_written(name), []).append(index)

    def is_figure(cell: str) -> bool:
        return bool(_FIGURE_CELL.match(cell.strip())) and not _YEAR_RE.search(cell)

    def is_year(cell: str) -> bool:
        return bool(_YEAR_RE.fullmatch(cell.strip()))

    for table in _tables(original_text or ""):
        rows = [(line, cells) for line, cells in table if not _is_table_header(line)]
        if not any(is_figure(cell) for _line, cells in rows for cell in cells):
            continue
        heads = {_norm(cell) for cell in table[0][1]} if _is_table_header(table[0][0]) else set()
        figure_first = sum(1 for _line, cells in rows if is_figure(cells[0])) * 2 > len(rows)
        for _line, cells in rows:
            for at, cell in enumerate(cells):
                if is_figure(cell) or is_year(cell):
                    continue
                # The cells beside it that are its figures, nearest first.
                beside: List[str] = []
                step = -1 if figure_first else 1
                near = at + step
                while 0 <= near < len(cells) and (is_figure(cells[near]) or (beside and is_year(cells[near]))):
                    beside.append(cells[near].strip())
                    near += step
                if not beside:
                    continue
                if figure_first:
                    beside.reverse()
                for index in by_name.get(_as_written(cell), ()):
                    label = _norm(skills[index][1])
                    if index not in out and (not label or label in heads):
                        out[index] = f"{str(skills[index][0]).strip()} ({', '.join(beside)})"
                        break
    return out


def headings_over_skill_cells(original_text: str, names: Sequence[str]) -> Dict[int, str]:
    """For skills written with the cells that stood beside them in a table
    ("Python (6)", "Excel (8, 2024)"): the heading the table puts over those
    cells, by the skill's place in ``names``. "Years" for the first,
    "Years, Last Used" for the second.

    Only a table whose first row is a row of headings is read, and only a
    row whose cells can be matched to their headings: one as wide as the
    row of headings, or a shorter one under headings that repeat with the
    row's width ("Years | Skill | Years | Skill" over "7 | Access"). A cell
    with nothing in it leaves no trace in the text, so a short row under any
    other headings could be read one column out, and is left alone.
    """
    found: Dict[int, str] = {}
    wanted = []
    for index, name in enumerate(names):
        match = _SKILL_WITH_CELLS.match(str(name or "").strip())
        if match:
            parts = [part for part in (_norm(part) for part in match.group(2).split(",")) if part]
            if _norm(match.group(1)) and parts:
                wanted.append((index, _as_written(match.group(1)), parts))
    if not wanted:
        return found
    for table in _tables(original_text or ""):
        top, heads = table[0]
        if not _is_table_header(top):
            continue
        # The cells that belong to a skill stand after it or before it, the
        # same way down the whole table. Which, is what most of its skills
        # say: in "6 | Python | 3 | Tableau" a 3 stands after Python too.
        after: Dict[int, str] = {}
        before: Dict[int, str] = {}
        for _line, cells in table[1:]:
            width = len(cells)
            if width > len(heads) or (width < len(heads) and any(_norm(heads[at]) != _norm(heads[at % width]) for at in range(len(heads)))):
                continue
            normed = [_norm(cell) for cell in cells]
            written = [_as_written(cell) for cell in cells]
            for index, skill, parts in wanted:
                if index in found:
                    continue
                for at in (at for at, cell in enumerate(written) if cell == skill):
                    for side, places in ((after, range(at + 1, at + 1 + len(parts))), (before, range(at - len(parts), at))):
                        if index not in side and places.start >= 0 and places.stop <= width and [normed[i] for i in places] == parts:
                            side[index] = ", ".join(dict.fromkeys(heads[i].strip() for i in places))
        found.update(after if len(after) >= len(before) else before)
    return found


CAMPUS_WORDS = 3


def names_that_run_on(original_text: str, schools: Sequence[Any]) -> Dict[int, str]:
    """Schools whose name the page breaks over two lines, each with its
    whole name: "University of Harlan Valley" with the town "Eastgate" is
    "University of Harlan Valley Eastgate" where the page has "Eastgate"
    alone on the line under the name. By the school's place in ``schools``.

    The instructions say such a line is the end of the school's name. A
    model does it on some reads and not on others, and files the line as
    the school's town instead: one made-up file came back that way on one
    read in three, and on four of four once a sentence was added to the
    same rule. Here nothing is left to chance. The line must be the very
    next one, hold the town the result gives and nothing else, and be a
    place of a few words with no comma, no figure and so no state, country
    or postcode after it. A town beside the school, a town with its state,
    and a town the model read elsewhere on the page stay the town.
    """
    lines = [_LEAD_MARK.sub("", raw.strip()) for raw in (original_text or "").split("\n")]
    cells = [{_norm(cell) for cell in _CELL_SPLIT.split(line)} - {""} for line in lines]
    out: Dict[int, str] = {}
    for index, school in enumerate(schools):
        if not isinstance(school, dict):
            continue
        name, town = _text(school.get("institution")), _text(school.get("location"))
        words = _norm(town).split()
        if not _norm(name) or not 1 <= len(words) <= CAMPUS_WORDS or re.search(r"[\d,;:|/()]", town):
            continue
        for at in range(len(lines) - 1):
            if _norm(name) in cells[at] and _norm(lines[at + 1]) == _norm(town):
                out[index] = f"{name} {town}"
                break
    return out


HEADING_CELLS = 3


_WHEN_WORDS = re.compile(rf"\b(?:{_MONTH_NAME}|spring|summer|fall|autumn|winter|to|through|until|till|since|from)\b\.?", re.IGNORECASE)


def _says_when(cell: str) -> bool:
    """A cell that says when: it holds a year ("Mar 2021 - Present", "Team
    lead, 2021"), or nothing but months, seasons and words for now ("Jan -
    Jun", "Present"). The first cut looked for whole dates only, and on a
    real resume took "Jan - Jun" with one year after it for a place."""
    if _YEAR_RE.search(cell):
        return True
    rest = _WHEN_WORDS.sub(" ", _PRESENT_RE.sub(" ", cell))
    return bool(_norm(cell)) and not re.search(r"[^\W\d_]", rest)


def names_with_what_stands_beside_them(original_text: str, projects: Sequence[Any]) -> Dict[int, str]:
    """Projects whose heading line writes something beside the name that the
    project does not hold, each with that put after its name: "Towpath
    Levels Archive" becomes "Towpath Levels Archive, Carlow, MN" where the
    page has "Towpath Levels Archive | Carlow, MN". By the project's place
    in ``projects``.

    The reader writes " | " where the page leaves a wide gap, which is how a
    town set against the right margin reaches the text. A model is told
    that the bar is part of no value and has no place to put a project's
    town, so it drops the town. A job and a school have a field for theirs
    and keep it. The name is asked for as "the whole heading line", so the
    piece goes with it, joined by a comma and in the order of the line.

    Only where nothing is left to chance: the line has two or three cells,
    one of them is exactly the name, and the others neither say when (dates
    have their own fields) nor are another project's name (two projects
    side by side) nor words the project already holds. A row of a table is
    left as it is.
    """
    text = original_text or ""
    if " | " not in text:
        return {}
    in_a_table = {shown for table in _tables(text) for shown, _cells in table}
    rows: List[List[str]] = []
    for raw in text.split("\n"):
        shown = _LEAD_MARK.sub("", raw.strip())
        cells = [cell.strip() for cell in _CELL_SPLIT.split(shown)]
        cells = [cell for cell in cells if _norm(cell)]
        if 2 <= len(cells) <= HEADING_CELLS and shown not in in_a_table:
            rows.append(cells)
    names = [_norm(_text(project.get("name"))) if isinstance(project, dict) else "" for project in projects]
    out: Dict[int, str] = {}
    for index, name in enumerate(names):
        if not name:
            continue
        others = {other for at, other in enumerate(names) if at != index and other}
        held = [f" {said} " for said in _said(projects[index], [])]
        for cells in rows:
            keys = [_norm(cell) for cell in cells]
            if keys.count(name) != 1:
                continue
            beside = [(cell, key) for cell, key in zip(cells, keys) if key != name]
            if not any(key in others for _cell, key in beside):
                new = {key for cell, key in beside if not _says_when(cell) and not any(f" {key} " in said for said in held)}
                if new:
                    out[index] = ", ".join(_text(projects[index].get("name")) if key == name else cell.strip(" ,;")
                                           for cell, key in zip(cells, keys) if key == name or key in new)
            break
    return out


# Two more things a model leaves out or makes up where the page settles it,
# seen together on a real resume.
#
# A list under a sentence that ends in a colon ("During the study of
# statistics completed among other classes:") has no heading of its own. A
# model makes a section of the list and gives it a heading in its own words,
# "Coursework", which the page does not write, and leaves the sentence out:
# two things to look at for one list. The sentence is the list's heading.
#
# A word in brackets after a certificate's name ("Scrum Foundations
# (trained)", "Green Belt (certified)") says what kind of claim it is. The
# name is asked for and the brackets are dropped.
HEADING_OVER_WORDS = 14
AFTER_A_NAME_WORDS = 6
_AFTER_A_NAME = re.compile(r"^(?P<name>.*?\S)\s*\((?P<said>[^()]{1,60})\)\s*[:.;,]?$")


def headings_over_lists(original_text: str, sections: Sequence[Any]) -> Dict[int, str]:
    """Sections whose heading the page does not write, each with the line
    that stands over its list on the page, less the colon that line ends
    in. By the section's place in ``sections``.

    Only where nothing is left to chance: the heading is nowhere on the
    page, the section's first line is on the page once, and the line right
    over it (blank lines apart) ends in a colon, is no bullet and is a
    sentence of a few words. A bullet that ends in a colon is one of the
    list.
    """
    text = original_text or ""
    if not text.strip():
        return {}
    page = f" {_norm(text)} "
    lines = [(raw.strip(), _LEAD_MARK.sub("", raw.strip())) for raw in text.split("\n")]
    out: Dict[int, str] = {}
    for index, section in enumerate(sections):
        if not isinstance(section, dict):
            continue
        heading = _norm(_text(section.get("heading")))
        if not heading or f" {heading} " in page:
            continue
        first = ""
        for entry in section.get("entries") or []:
            said = [entry] if isinstance(entry, str) else ([_text(entry.get("title"))] + [line for _n, line in _lines_of(entry.get("lines"))]
                                                           if isinstance(entry, dict) else [])
            first = next((_norm(line) for line in said if _norm(line)), "")
            if first:
                break
        rows = [at for at, (_raw, shown) in enumerate(lines) if first and _norm(shown) == first]
        if len(rows) != 1:
            continue
        over = next((at for at in range(rows[0] - 1, -1, -1) if lines[at][0]), None)
        if over is None:
            continue
        raw, shown = lines[over]
        if raw != shown or not shown.endswith(":") or not 2 <= len(_norm(shown).split()) <= HEADING_OVER_WORDS:
            continue
        out[index] = shown.rstrip(":").rstrip()
    return out


def certificates_with_what_stands_after_them(original_text: str, certifications: Sequence[Any]) -> Dict[int, str]:
    """Certificates whose line writes something in brackets after the name
    that the certificate does not hold, each with that kept after its name:
    "Scrum Foundations" becomes "Scrum Foundations (trained)". By the
    certificate's place in ``certifications``.

    Only where nothing is left to chance: the line is the name and the
    brackets and nothing else, the name is one certificate's and stands so
    on the page once, and what the brackets hold is a few words that are no
    date, no web address, and not the issuer or anything else the
    certificate holds already.
    """
    text = original_text or ""
    if "(" not in text:
        return {}
    after: Dict[str, List[str]] = {}
    for raw in text.split("\n"):
        found = _AFTER_A_NAME.match(_LEAD_MARK.sub("", raw.strip()))
        if found and _norm(found.group("name")):
            after.setdefault(_norm(found.group("name")), []).append(found.group("said").strip())
    names = [_norm(_text(cert.get("name"))) if isinstance(cert, dict) else "" for cert in certifications]
    out: Dict[int, str] = {}
    for index, name in enumerate(names):
        if not name or names.count(name) != 1 or len(after.get(name, ())) != 1:
            continue
        said = after[name][0]
        words = _norm(said).split()
        if not words or len(words) > AFTER_A_NAME_WORDS or _says_when(said) or re.search(r"https?://|www\.|@", said, re.IGNORECASE):
            continue
        held = set(" ".join(_said(certifications[index], [])).split())
        if all(word in held for word in words):
            continue
        out[index] = f"{_text(certifications[index].get('name'))} ({said})"
    return out


# What a page writes in brackets straight after an employer's name is a
# note about the job: "(Contract)", the firm the work was done through,
# what the company is part of. A model keeps a bracket of a word or two,
# which is what the examples it is shown look like, and mostly leaves a
# longer one out: it is no note of that kind to it, and no bullet either.
# The longer one has the same place all the same, the job's notes, and the
# page says which job it stands beside.
AFTER_AN_EMPLOYER_WORDS = 30
_EMPLOYER_THEN_BRACKETS = re.compile(r"^(?P<name>[^()]*?\S)\s*\((?P<said>[^()]{1,300})\)(?P<rest>.*)$")


def notes_that_stand_after_employers(original_text: str, jobs: Sequence[Any]) -> Dict[int, str]:
    """Jobs whose employer the page follows with something in brackets that
    the job does not hold, each with those brackets as the page writes
    them: the job at "Brackwater Freight" gets "(the chilled haulage arm of
    Dunmore Holdings)" where the page has "Brackwater Freight (the chilled
    haulage arm of Dunmore Holdings) | 2019 - 2022". By the job's place in
    ``jobs``.

    Only where nothing is left to chance. Anything else is left as the
    model gave it, and the check reports a piece of a heading that a job
    lost:

    * a cell of a line begins with the employer's name, and the brackets
      follow it with nothing between;
    * the employer is one job's alone, in the result and on the page: no
      other job names it, and that cell is the only one on the page that
      begins with it. A page that names an employer over two roles does
      not say which of them the brackets are about, and a result can name
      one of the two differently;
    * the line is in the job's own place on the page: its heading or within
      HEAD_LINES of it, with no other job's heading between;
    * the brackets hold words, AFTER_AN_EMPLOYER_WORDS at most, that say no
      date and no length of time and are no web or email address;
    * the job does not hold them yet: not in its heading, not as a line of
      its own, and no note it has is a piece of them;
    * whatever follows the brackets in that cell is the job's own: its
      dates, its town.
    """
    text = original_text or ""
    if "(" not in text or not jobs:
        return {}
    names = [_norm(_text(job.get("company"))) if isinstance(job, dict) else "" for job in jobs]
    wanted = {name for name in names if name and names.count(name) == 1}
    if not wanted:
        return {}
    page = _Page(_Source(text))
    # Every cell of the page that begins with one of those names: the line
    # it is on, and the brackets when they stand straight after the name.
    begins: Dict[str, List[Tuple[int, Any]]] = {}
    for row in range(len(page.rows)):
        for cell in _CELL_SPLIT.split(page.shown(row)):
            key = _norm(cell)
            for name in wanted:
                if key == name or key.startswith(name + " "):
                    found = _EMPLOYER_THEN_BRACKETS.match(cell.strip())
                    begins.setdefault(name, []).append((row, found if found and _norm(found.group("name")) == name else None))
    spots: Optional[Dict[int, Tuple[int, int]]] = None
    out: Dict[int, str] = {}
    for index, name in enumerate(names):
        cells = begins.get(name, ())
        if name not in wanted or len(cells) != 1 or cells[0][1] is None:
            continue
        row, found = cells[0]
        said, rest = found.group("said").strip(), found.group("rest")
        words = _norm(said).split()
        if (not words or len(words) > AFTER_AN_EMPLOYER_WORDS or not re.search(r"[^\W\d_]{2}", said) or _says_when(said)
                or _DURATION.search(said) or re.search(r"https?://|www\.|@", said, re.IGNORECASE)):
            continue
        job = jobs[index]
        notes = [_norm(note).split() for _n, note in _lines_of(job.get("notes"))]
        heading = {key: job.get(key) for key in ("title", "company", "location", "start_date", "end_date")}
        held = set(" ".join(_said(heading, [])).split()) | {word for note in notes for word in note}
        if (all(word in held for word in words) or any(note and set(note) <= set(words) for note in notes)
                or " ".join(words) in _said(job, [])):
            continue
        if [word for word in _norm(rest).split()
                if word not in held and word not in _NOT_A_PIECE and word not in _STOPWORDS and not word.isdigit()]:
            continue
        if spots is None:
            spots = _find_jobs(page, [one if isinstance(one, dict) else {} for one in jobs])
        if index not in spots:
            continue
        first, last = page.span_rows(spots[index])
        if not first - HEAD_LINES <= row <= last + HEAD_LINES:
            continue
        low, high = min(row, first), max(row, last)
        others = [page.span_rows(spot) for other, spot in spots.items() if other != index]
        if any(top <= high and bottom >= low for top, bottom in others):
            continue
        out[index] = f"({said})"
    return out


# Labels in a table are not what the table holds. Two were counted as cells
# the result left out, on a real resume whose schools stand in a table, with
# nothing left out:
#
# * a school's grade in a cell with its label, "GPA: 3.4" after the degree.
#   A cell is looked for by its words and a grade is held as a number, so
#   the cell counted as left out with the grade printed. The label, its
#   figure, a percent sign and the scale the figure is out of are read as
#   one;
# * the heading of the section, written into the table's first column and
#   broken over two lines: "Education &" in a cell with the first school,
#   and the rest of it a cell of the second row.
# A grade's figure: "3.4", "85", never part of a longer number such as a year.
_GRADE_FIGURE = r"(?<![\d.,])\d{1,3}(?:[.,]\d+)?(?!\d)"
_GRADE_OUT_OF = rf"(?:\s*%)?(?:\s*(?:/|out\s+of)\s*{_GRADE_FIGURE})?"
_GRADE_IN_CELL = re.compile(
    rf"\b(?:c?gpa|grade\s+point\s+average)\b\s*(?:[:=–—-]\s*)?({_GRADE_FIGURE}){_GRADE_OUT_OF}"
    rf"|({_GRADE_FIGURE}){_GRADE_OUT_OF}\s*\bc?gpa\b",
    re.IGNORECASE)
# The part of the result a heading names. What stands after a heading in
# its cell must be kept there: "Education Coordinator" cut to "Coordinator"
# is a job title that lost a word, not the heading "Education" and a value.
_HEADING_NAMES = {
    "education": ("education",), "educational": ("education",), "academic": ("education",), "academics": ("education",),
    "qualifications": ("education", "certifications"), "training": ("education", "certifications"),
    "experience": ("experience", "military"), "employment": ("experience", "military"), "history": ("experience", "military"),
    "skills": ("skills",), "competencies": ("skills",), "expertise": ("skills",), "technologies": ("skills",), "tools": ("skills",),
    "certifications": ("certifications",), "certificates": ("certifications",), "licenses": ("certifications",),
    "licences": ("certifications",), "credentials": ("certifications",),
    "projects": ("projects",), "languages": ("languages",),
}
_JOINS_A_HEADING = frozenset(("&", "and"))
# A word that names a field of the result, written into a cell before what
# the field holds: "University of Ouachita, Faculty of Economic Science
# Specialization: Quantitative Finance", with the school kept as the school
# and the subject as the field of study. The cell was counted as left out
# of the table for the word "Specialization" alone, on a real resume whose
# schools stand in a table. Only these words: "Hydrometry: River
# Engineering" with no "hydrometry" in the result has lost a word.
_FIELD_LABELS = (frozenset(word for cell in _HEADER_CELLS for word in cell.split()) - _STOPWORDS) | frozenset((
    "specialization", "specialisation", "specialty", "speciality", "concentration", "focus", "emphasis", "track", "thesis",
    "dissertation", "minor", "honours", "honors", "advisor", "supervisor",
))
_FIELD_LABEL_IN_CELL = re.compile(r"(?<![^\s(,;])([^\W\d_]+)\s*:(?=\s|$)")


def _as_number(value: Any) -> Optional[float]:
    found = re.search(_GRADE_FIGURE, str(value if value is not None else ""))
    try:
        return float(found.group().replace(",", ".")) if found else None
    except ValueError:
        return None


def _lost_from_tables(source: _Source, resume: Dict[str, Any], checked: List[Dict[str, Any]],
                      read_past: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
    """The cells of the original's tables that the result left out, a table
    to an entry. ``read_past`` is given the rows with nothing left out in
    which a label was read past: a line of the page that is all kept, which
    the count of a line's words would still call missing for the label's
    sake."""
    tables = _tables(source.text)
    if not tables:
        return []
    result = _Result(checked)
    # The values a cell may be kept in: every one that is not a sentence.
    short: List[List[str]] = []
    part_of: List[str] = []
    for item in checked:
        words = _norm(item["value"]).split()
        if words and len(words) <= TABLE_VALUE_WORDS and not _PROSE_FIELD.search(item["field"]):
            short.append(words)
            part_of.append(re.split(r"[.\[]", item["field"], maxsplit=1)[0])
    grades = [grade for grade in (_as_number(school.get("gpa")) for school in resume.get("education") or [] if isinstance(school, dict))
              if grade is not None]
    by_word: Dict[str, List[int]] = {}
    for index, words in enumerate(short):
        for word in set(words):
            by_word.setdefault(word, []).append(index)

    whole: List[List[str]] = [words for words in (_norm(item["value"]).split() for item in checked) if words]
    whole_by_word: Dict[str, List[int]] = {}
    for index, words in enumerate(whole):
        for word in set(words):
            whole_by_word.setdefault(word, []).append(index)

    def holds(value: Sequence[str], run: Sequence[str]) -> bool:
        return any(list(value[at:at + len(run)]) == list(run) for at in range(len(value) - len(run) + 1))

    def together(run: Sequence[str], words: Sequence[str] = ()) -> bool:
        """Does one short value hold this run of words, and each of these
        other words somewhere in it?"""
        return any(holds(short[index], run) and all(word in short[index] for word in words) for index in by_word.get(run[0], ()))

    def as_one_value(cells: Sequence[str]) -> bool:
        """Is the whole row in one value of the result?"""
        runs = [run for run in (_norm(cell).split() for cell in cells) if run]
        return bool(runs) and any(all(holds(whole[index], run) for run in runs) for index in whole_by_word.get(runs[0][0], ()))

    def is_figure(cell: str) -> bool:
        return bool(_FIGURE_CELL.match(cell.strip())) and not _YEAR_RE.search(cell)

    def is_label(cell: str) -> bool:
        n = _norm(cell)
        return n in _HEADER_CELLS or n in _HEADINGS or all(word in _HEADER_WORDS for word in n.split())

    def less_a_grade(cell: str) -> str:
        """The cell without a grade and its label, when the result gives a
        school that grade, and without a word that names a field of the
        result before a colon ("Specialization:"). Any other grade stays,
        and is looked for, and so does what stands after such a word."""
        def cut(match: "re.Match[str]") -> str:
            figure = _as_number(match.group(1) or match.group(2))
            return " " if figure is not None and any(abs(figure - grade) < 1e-9 for grade in grades) else match.group(0)
        # The grade first: its label is one of those words, and goes with it.
        cell = _GRADE_IN_CELL.sub(cut, cell) if grades else cell
        return _FIELD_LABEL_IN_CELL.sub(lambda match: " " if _norm(match.group(1)) in _FIELD_LABELS else match.group(0), cell)

    def kept(cell: str) -> bool:
        label = _CELL_LABEL.match(cell)
        words = _norm(cell[label.end():] if label else cell).split()
        if not words:
            return True
        content = _content(words) or words
        return together(words) or all(result.present(content))

    def after_a_heading(cell: str) -> Optional[bool]:
        """Does the cell begin with the heading of a section, with what
        follows kept in the part of the result that heading names? Then
        whether the heading is unfinished, ending in "and". None if not.

        What follows must be kept as it stands: two words or more in one
        value, or a value whole."""
        tokens = cell.split()
        for cut in range(len(tokens) - 1, 0, -1):
            unfinished = tokens[cut - 1].lower() in _JOINS_A_HEADING
            heading = " ".join(tokens[:cut - 1] if unfinished else tokens[:cut])
            names = {part for word in _norm(heading).split() for part in _HEADING_NAMES.get(word, ())}
            if not names or not (_norm(heading) in _HEADINGS or reads_as_heading(heading)):
                continue
            rest = _norm(" ".join(tokens[cut:])).split()
            if rest and any(part_of[index] in names and holds(short[index], rest) and (len(rest) >= 2 or short[index] == rest)
                            for index in by_word.get(rest[0], ())):
                return unfinished
        return None

    found: List[Dict[str, Any]] = []
    for table in tables:
        rows = [(line, cells) for line, cells in table if not _is_table_header(line)]
        # Which cell a figure belongs to, for the whole table.
        figure_first = sum(1 for _line, cells in rows if is_figure(cells[0])) * 2 > len(rows)
        lost_rows: List[Dict[str, Any]] = []
        cells_in_all = cells_lost = figures_lost = 0
        # A heading written beside the table's first row, when it ends in
        # "and": the first cell of the second row is then the rest of it.
        heading_goes_on = False
        for number, (line, cells) in enumerate(rows):
            lost: List[str] = []
            label_read_past = False
            in_one = as_one_value([cell for cell in cells if not is_label(cell)])
            for at, cell in enumerate(cells):
                if is_label(cell):
                    continue
                if at == 0 and number == 1 and heading_goes_on and reads_as_heading(cell):
                    label_read_past = True
                    continue
                cells_in_all += 1
                if in_one:
                    continue
                if not is_figure(cell):
                    bare = less_a_grade(cell)
                    if kept(bare):
                        label_read_past = label_read_past or bare != cell
                        continue
                    begun = after_a_heading(bare) if at == 0 and number == 0 else None
                    if begun is None:
                        lost.append(cell)
                        cells_lost += 1
                    else:
                        heading_goes_on = begun
                        label_read_past = True
                    continue
                partner = at + 1 if figure_first else at - 1
                beside = cells[partner] if 0 <= partner < len(cells) and not is_figure(cells[partner]) else ""
                digits = re.findall(r"\d+", _norm(cell))
                if beside and not is_label(beside):
                    held = together(digits, _content(_norm(beside).split()) or _norm(beside).split())
                else:
                    held = together(digits) or all(digit in result.alone for digit in digits)
                if not held:
                    lost.append(cell)
                    figures_lost += 1
            if lost:
                lost_rows.append({"line": line, "lost": lost})
            elif label_read_past and read_past is not None:
                read_past.add(line)
        if lost_rows:
            found.append({"count": cells_lost + figures_lost, "of": cells_in_all, "cells": cells_lost, "figures": figures_lost,
                          "rows": lost_rows, "lines": [row["line"] for row in lost_rows]})
    return found


# ---------------------------------------------------------------------------
# Signs of a fault that need no second opinion
# ---------------------------------------------------------------------------
# Five more ways a result is wrong with every word of it on the page, each
# seen on real resumes with nothing to say so, and each leaving a sign that
# can be looked for without a model:
#
# * the same job printed twice;
# * an employer made of words of the job's own title, or an issuer made of
#   words of the certificate's own name, when the page writes those words
#   nowhere else: two roles under one employer each given an "employer"
#   lifted from its title, a certificate given an issuer it does not name;
# * a job with no dates among jobs that have them, which is what a role
#   looks like when its dates stand once over several roles;
# * a job that began "since" a month, printed with that month alone, so that
#   it reads as a single date and no longer as a job still held;
# * a name or a heading printed as separate letters, because the file spaces
#   its letters out and they were read as words.

# Words before a job's one date that say it is where the job began and that
# the job goes on, and what may follow such a date to the same end.
# A month may stand between the word and the place the date is found: in
# "from Mar-2021" the date found is the year.
_OPENS_BEFORE = re.compile(
    rf"\b(since|from|as of|starting|started|beginning|began|effective)\W{{0,3}}(?:(?:{_MONTH_NAME})\W{{0,3}})?$", re.IGNORECASE)
_OPENS_AFTER = re.compile(r"^\W{0,3}(?:(?:-|\u2013|\u2014|\bto\b)\s*(?:$|[|)\]])|\b(onwards?|forward)\b)", re.IGNORECASE)
_SPACED_OUT = re.compile(r"(?<![^\W\d_])[^\W\d_](?:[ \t\u00a0]+[^\W\d_](?![^\W\d_])){3,}")
# A value this short is in too many places to say where it came from.
OWN_WORDS_LETTERS = 3
# How many characters either side of a date are read as being about it.
OPEN_REACH = 24


def _inside(hit: Tuple[int, int], others: Sequence[Tuple[int, int]]) -> bool:
    return any(lo <= hit[0] and hit[1] <= hi for lo, hi in others)


def _printed_twice(page: _Page, resume: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Jobs the result holds twice over: the same title, employer, dates and
    bullets. Left alone when the page itself writes the job's bullets twice."""
    found, seen = [], {}
    experience = resume.get("experience")
    for index, job in enumerate(experience if isinstance(experience, (list, tuple)) else []):
        if not isinstance(job, dict):
            continue
        bullets = tuple(_norm(line) for _n, line in _lines_of(job.get("highlights")))
        key = (_norm(job.get("title")), _norm(job.get("company")), _norm(job.get("start_date")), _norm(job.get("end_date")), bullets)
        if not (key[0] or key[1]):
            continue
        if key not in seen:
            seen[key] = index
            continue
        marks = [line for _n, line in _lines_of(job.get("highlights")) if len(_norm(line).split()) >= MARK_WORDS and page.hits(line)]
        twice_on_the_page = (all(len(page.hits(line)) >= 2 for line in marks) if marks
                             else len(page.hits(_text(job.get("title")))) != 1)
        if twice_on_the_page:
            continue
        found.append({"label": _job_label(job, index), "fields": [f"experience[{seen[key]}]", f"experience[{index}]"]})
    return found


def _made_from_own_words(page: _Page, resume: Dict[str, Any], status: Dict[str, str]) -> List[Dict[str, Any]]:
    """An employer that is words of its job's own title, or an issuer that is
    words of its certificate's own name, where the page does not also write
    those words on their own beside that title or name. The same words in a
    bullet or a list of skills further off are not the employer or the
    issuer being named."""
    found = []

    def look(label: str, value: str, whole: str, field: str, where: str, reach: Optional[int],
             alike: List[Tuple[int, int]]) -> None:
        small, big = _norm(value), _norm(whole)
        if len(small.replace(" ", "")) < OWN_WORDS_LETTERS or small == big or f" {small} " not in f" {big} ":
            return
        if status.get(field, "ok") != "ok":
            return
        hits, within = page.hits(value), page.hits(whole)
        if not hits or not within:
            return
        rows = [page.span_rows(hit) for hit in within]
        # Written on its own: not inside this title or name, nor inside the
        # title of the job below or the name of the next certificate in the
        # list. Four certificates that all begin with the same word do not
        # name that word as their issuer. With a ``reach`` it must also
        # stand within that many lines.
        alone = [hit for hit in hits if not _inside(hit, alike)
                 and (reach is None or any(first - reach <= page.row_of[hit[0]] <= last + reach for first, last in rows))]
        if alone:
            return
        found.append({"label": label, "value": value, "from": whole, "field": field, "where": where,
                      "line": page.shown(page.row_of[within[0][0]])})

    experience = resume.get("experience")
    jobs = [job for job in (experience if isinstance(experience, (list, tuple)) else [])]
    titles = [hit for job in jobs if isinstance(job, dict) for hit in page.hits(_text(job.get("title")))]
    # An employer is often written once, some way above the roles held
    # there, so anywhere on the page counts: only the words inside a job's
    # title or one of its bullets are not an employer being named.
    bullets = [hit for job in jobs if isinstance(job, dict) for _n, line in _lines_of(job.get("highlights"))
               for hit in page.hits(line)]
    for index, job in enumerate(jobs):
        if isinstance(job, dict):
            look("Employer", _text(job.get("company")), _text(job.get("title")), f"experience[{index}].company",
                 _job_label(job, index), None, titles + bullets)
    certifications = resume.get("certifications") or []
    names = [hit for cert in certifications if isinstance(cert, dict) for hit in page.hits(_text(cert.get("name")))]
    for index, cert in enumerate(certifications):
        if isinstance(cert, dict):
            look("Certification issuer", _text(cert.get("issuer")), _text(cert.get("name")), f"certifications[{index}].issuer",
                 _text(cert.get("name")), ISSUER_LINES, names)
    return found


def _undated_jobs(page: _Page, resume: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Jobs with no dates at all, when at least two other jobs have them and
    the page gives a reason to think these had some: a dated job stands
    above them, or a date is written just above their title, which is where
    a range that covers several roles stands. A job the resume itself leaves
    undated, at the head of the list with no date over it, is left alone, and
    so is one that cannot be found on the page. One entry for all of them."""
    source = page.source
    experience = resume.get("experience")
    jobs = [(index, job) for index, job in enumerate(experience if isinstance(experience, (list, tuple)) else [])
            if isinstance(job, dict) and (_text(job.get("title")) or _text(job.get("company")))]
    dated = [(index, job) for index, job in jobs if _text(job.get("start_date")) or _text(job.get("end_date"))]
    if len(dated) < 2 or len(dated) == len(jobs):
        return []

    def place(job: Dict[str, Any]) -> Optional[int]:
        """Where a job begins on the page: its title, when that is written
        once, otherwise the first of its bullets."""
        titles = source.positions(_text(job.get("title")))
        if len(titles) == 1:
            return titles[0]
        lines = [pos for _n, line in _lines_of(job.get("highlights")) if len(_norm(line).split()) >= MARK_WORDS
                 for pos in source.positions(line)]
        return min(lines) if lines else None

    heads = [at for at in (place(job) for _index, job in dated) if at is not None]
    bare = []
    for index, job in jobs:
        if _text(job.get("start_date")) or _text(job.get("end_date")):
            continue
        at = place(job)
        if at is None:
            continue
        under_a_dated_job = any(head < at for head in heads)
        date_just_above = any(0 < at - pos <= DATE_WINDOW for pos, year, _month in source.date_mentions if year is not None)
        if under_a_dated_job or date_just_above:
            bare.append((index, job))
    if not bare:
        return []
    return [{"count": len(bare), "fields": [f"experience[{index}]" for index, _job in bare],
             "where": [_job_label(job, index) for index, job in bare]}]


def _dates_on(line: str) -> List[Tuple[int, int, Any]]:
    """Every date written on a line: where it starts and stops, and what it is."""
    found: List[Tuple[int, int, Any]] = []
    for pattern, _kind in _DATE_PATTERNS:
        for match in pattern.finditer(line):
            found.append((match.start(), match.end(), _parse_date(match.group())))
    for match in _YEAR_RE.finditer(line):
        if not any(start <= match.start() < stop for start, stop, _d in found):
            found.append((match.start(), match.end(), (int(match.group(1)), None)))
    return found


def _written_as_going_on(page: _Page, job: Dict[str, Any], parsed: Any) -> str:
    """The line of the page that, beside a job, writes a date as the start
    of something still going on: "since March 2021", "from 2019", "March
    2021 onwards", or the date and a dash with nothing after. "" when the
    page writes it no such way."""
    source = page.source
    anchors = [pos for name in ("title", "company") for pos in source.positions(_text(job.get(name)))]
    if not anchors:
        return ""
    rows = sorted({page.row_of[min(page.word_at(pos), len(source.tokens) - 1)] for pos in _matching_dates(source, parsed)
                   if any(abs(pos - anchor) <= DATE_WINDOW for anchor in anchors)})
    for row in rows:
        line = page.row_text(row)
        for at, stop, written in _dates_on(line):
            if not written or written == "present" or not _same_date(written, parsed):
                continue
            before, after = line[max(0, at - OPEN_REACH):at], line[stop:stop + OPEN_REACH]
            # Another date or a word for "now" straight after it makes
            # a range, and the result should then have two dates.
            if _dates_on(after) or _PRESENT_RE.search(after):
                continue
            if _OPENS_BEFORE.search(before) or _OPENS_AFTER.search(after):
                return _LEAD_MARK.sub("", line)
    return ""


def _open_ended_dates(page: _Page, resume: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Jobs given one date where the page, beside the job, writes that date
    as the start of something still going on: "since March 2021", "from
    2019", "March 2021 onwards", or the date and a dash with nothing after."""
    found = []
    experience = resume.get("experience")
    for index, job in enumerate(experience if isinstance(experience, (list, tuple)) else []):
        if not isinstance(job, dict):
            continue
        start, end = _text(job.get("start_date")), _text(job.get("end_date"))
        if bool(start) == bool(end):
            continue
        parsed = _parse_date(start or end)
        if not parsed or parsed == "present":
            continue
        line = _written_as_going_on(page, job, parsed)
        if line:
            found.append({"field": f"experience[{index}]", "label": _job_label(job, index), "value": start or end, "found": line})
    return found


def _present_beside_an_open_start(checked: List[Dict[str, Any]], source: _Source, resume: Dict[str, Any]) -> None:
    """ "Present" as the end of a job the page says began and gives no end
    for: "Depot Planner | Harlan Freight | since March 2021", printed as
    March 2021 to Present.

    The page has no word for now beside that job, so the end date was
    called not found, or, when another job further up the page does say
    "Present", a date beside the wrong job: something to look at, for the
    one thing the page's own words mean. It is as written when the page
    writes the job's start as going on, by the very test that reports the
    job when it is printed with that start alone (``open_ended_dates``). A
    "Present" beside a job the page gives an end, or a start it does not
    leave open, is judged as before. Changes the statuses in place."""
    experience = resume.get("experience")
    jobs = {f"experience[{index}].end_date": job
            for index, job in enumerate(experience if isinstance(experience, (list, tuple)) else [])
            if isinstance(job, dict) and _text(job.get("start_date")) and _parse_date(job.get("end_date")) == "present"}
    page: Optional[_Page] = None
    for item in checked:
        job = jobs.get(item["field"])
        if job is None or item.get("status") not in ("misplaced", "not_found"):
            continue
        parsed = _parse_date(job.get("start_date"))
        if not parsed or parsed == "present":
            continue
        page = page or _Page(source)
        if _written_as_going_on(page, job, parsed):
            item["status"] = "ok"


def _letters_spaced_out(checked: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A name, title, employer, school or heading that is a run of single
    letters: "J A N E  D O E"."""
    return [{"field": item["field"], "label": item["label"], "value": item["value"]}
            for item in checked if item["kind"] in ("name", "text") and _SPACED_OUT.search(item["value"])]


# ---------------------------------------------------------------------------
# Said twice, and the line under the name
# ---------------------------------------------------------------------------
# Two more things a result does with every word of it on the page, both seen
# on real resumes and neither reported by anything above.
#
# * A list is printed twice. The reader files the same lines under two
#   headings: an opening list of highlights as the summary and again as a
#   section of its own (it added nearly two pages), a list of specialties as
#   a section and again among the skills, early jobs as jobs and again as a
#   list. Every line is in the original, so nothing else notices. Lines are
#   compared part by part: the summary, each job's bullets, the skills, the
#   certifications, the projects, each other section. Lines the original
#   itself writes twice are left alone.
# * The line under the name is gone. A resume opens with the name and, under
#   it, what the person is: "Senior Claims Analyst, Property and Casualty".
#   There is no field for that line, so it is dropped, and because its words
#   are usually a job title's too, the line check passes it.
#
# The fewest lines two parts must share, each of SAID_TWICE_WORDS words or
# more, and the share of them the original must hold once only.
SAID_TWICE = 4
SAID_TWICE_LONG, SAID_TWICE_LONG_WORDS = 2, 8
SAID_TWICE_WORDS = 2
ONCE_ON_THE_PAGE = 0.75
# How many lines under the name are looked at, how long a headline can be,
# and how far down the page the name may stand.
HEADLINE_ROWS = 3
HEADLINE_WORDS = 14
NAME_ROWS = 6
_CONTACT_IN_LINE = re.compile(r"@|https?://|www\.|linkedin|github|\d{3}[\s.\-)]*\d{3,4}", re.IGNORECASE)
_NOT_A_HEADLINE = frozenset(("resume", "curriculum vitae", "cv", "confidential", "page"))
_PIECES = re.compile("\\s*[|,;/\\u2022\\u00b7\\u2013\\u2014]\\s*|\\s+-\\s+|\\s+at\\s+|\\s+and\\s+|\\s*&\\s*")


def _parts(resume: Dict[str, Any]) -> List[Tuple[str, str, List[str]]]:
    """The parts of the result that hold lines: (field, what to call it,
    its lines)."""
    def strings(value: Any) -> List[str]:
        if isinstance(value, str):
            return [_LEAD_MARK.sub("", line.strip()) for line in value.split("\n") if line.strip()]
        return [line for _n, line in _lines_of(value)]

    def listed(name: str) -> List[Dict[str, Any]]:
        value = resume.get(name)
        return [entry if isinstance(entry, dict) else {} for entry in (value if isinstance(value, (list, tuple)) else [])]

    info = resume.get("personal_info") if isinstance(resume.get("personal_info"), dict) else {}
    parts: List[Tuple[str, str, List[str]]] = [("personal_info.summary", "the summary", strings(info.get("summary")))]
    for index, job in enumerate(listed("experience")):
        parts.append((f"experience[{index}]", _job_label(job, index), strings(job.get("highlights")) + strings(job.get("description"))))
    parts.append(("skills", "the skills", [_text(skill.get("name")) for skill in listed("skills")]))
    parts.append(("certifications", "the certifications", [_text(cert.get("name")) for cert in listed("certifications")]))
    lines: List[str] = []
    for project in listed("projects"):
        lines += [_text(project.get("name"))] + strings(project.get("description")) + strings(project.get("highlights"))
    parts.append(("projects", "the projects", lines))
    for index, section in enumerate(listed("other_sections")):
        lines = []
        for entry in section.get("entries") if isinstance(section.get("entries"), (list, tuple)) else []:
            if isinstance(entry, dict):
                lines += [" ".join(p for p in (_text(entry.get("title")), _text(entry.get("organization"))) if p)]
                lines += strings(entry.get("lines"))
        heading = _text(section.get("heading"))
        parts.append((f"other_sections[{index}]", f"\"{heading}\"" if heading else "a section of its own", lines))
    return [(field, label, [line for line in lines if line]) for field, label, lines in parts if any(lines)]


def _said_twice(page: _Page, resume: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Lines the result holds under two of its parts and the original holds
    once. One finding for each pair of parts."""
    parts = _parts(resume)
    joined = [" " + " ".join(_norm(line) for line in lines) + " " for _field, _label, lines in parts]
    # A short line is the same line only as a whole line of the other part,
    # or as one of the things a line of it lists: "Process improvement" is
    # in many a bullet without being printed twice. A long one may also be a
    # sentence of a paragraph.
    wholes = [{_norm(piece) for line in lines for piece in [line] + re.split(r"[,;|•·]", line)} for _f, _l, lines in parts]
    found: List[Dict[str, Any]] = []

    def shared(a: int, b: int) -> List[str]:
        out, seen = [], set()
        for line in parts[a][2]:
            key = _norm(line)
            size = len(key.split())
            if size < SAID_TWICE_WORDS or key in seen:
                continue
            if key in wholes[b] or (size >= SAID_TWICE_LONG_WORDS and f" {key} " in joined[b]):
                seen.add(key)
                out.append(line)
        return out

    for a in range(len(parts)):
        for b in range(a + 1, len(parts)):
            lines = max(shared(a, b), shared(b, a), key=len)
            long = [line for line in lines if len(_norm(line).split()) >= SAID_TWICE_LONG_WORDS]
            if len(lines) < SAID_TWICE and len(long) < SAID_TWICE_LONG:
                continue
            once = [line for line in lines if len(page.hits(line)) <= 1]
            if len(once) < ONCE_ON_THE_PAGE * len(lines):
                continue
            found.append({"label": parts[a][1], "also": parts[b][1], "count": len(once),
                          "fields": [parts[a][0], parts[b][0]], "values": once[:6]})
    # Jobs listed a second time as lines of another section.
    jobs = [job if isinstance(job, dict) else {} for job in (resume.get("experience") if isinstance(resume.get("experience"), (list, tuple)) else [])]
    for at, (field, label, lines) in enumerate(parts):
        if not field.startswith("other_sections"):
            continue
        again = []
        for index, job in enumerate(jobs):
            title, company = _norm(job.get("title")), _norm(job.get("company"))
            if (title and company and len(page.hits(company)) <= 1
                    and any(f" {title} " in f" {_norm(line)} " and f" {company} " in f" {_norm(line)} " for line in lines)):
                again.append(_job_label(job, index))
        if len(again) >= 2:
            found.append({"label": "the jobs", "also": label, "count": len(again), "fields": ["experience", field], "values": again[:6]})
    return found


def _headline_dropped(page: _Page, resume: Dict[str, Any], told: Set[str]) -> List[Dict[str, Any]]:
    """The line under the name, when no part of the result holds it. A line
    that is only things the result prints one by one (a title a job also
    has, a town, skills set side by side) is left alone, and so is one that
    another finding already shows."""
    info = resume.get("personal_info") if isinstance(resume.get("personal_info"), dict) else {}
    hits = page.hits(_text(info.get("name")))
    if not hits:
        return []
    top = page.span_rows(hits[0])[1]
    if top >= NAME_ROWS:
        return []
    values = _said(resume, [])
    whole = "  " + "  ".join(values) + "  "
    alone = {value for value in values}
    own: Set[str] = set()
    for name in ("email", "phone", "location", "address", "linkedin", "github", "website"):
        own.update(_norm(info.get(name)).split())
    for row in range(top + 1, min(top + 1 + HEADLINE_ROWS, len(page.rows))):
        text = page.row_text(row)
        if page.is_heading(row) or _LEAD_MARK.match(text):
            break
        cells = [cell.strip() for cell in text.split("|") if _norm(cell)]
        kept = [cell for cell in cells
                if not _CONTACT_IN_LINE.search(cell) and not set(_norm(cell).split()) <= own
                and _norm(cell) not in _NOT_A_HEADLINE and not any(ch.isdigit() for ch in cell)]
        if not kept:
            continue        # the contact line; a headline may stand under it
        words = _norm(" ".join(kept)).split()
        if not 2 <= len(words) <= HEADLINE_WORDS or text.rstrip().endswith((".", ":")):
            break
        if page.shown(row) in told:
            break
        if all(f" {_norm(cell)} " in whole for cell in kept):
            break           # printed, whole, somewhere
        pieces = [_norm(piece) for cell in kept for piece in _PIECES.split(cell) if _norm(piece)]
        if all(piece in alone for piece in pieces):
            break           # every piece of it is a value of its own
        return [{"text": " | ".join(kept) if len(kept) < len(cells) else page.shown(row)}]
    return []


# A word on a degree's own line, or alone on the line under it, that says
# the degree is not finished. "(Current)" under a degree's name, dropped,
# leaves a degree that reads as held. The words that grade a claim are
# counted over the whole page above; "current" cannot be, because every
# resume says it of a job. Here it is looked for beside a degree only.
_DEGREE_STATUS = ("in progress", "current", "currently", "present", "ongoing", "pursuing", "continuing", "expected",
                  "anticipated", "incomplete", "not completed", "till date", "to date", "discontinued")
_STILL_GOING = frozenset(("current", "currently", "present", "ongoing", "till date", "to date", "continuing"))
STATUS_LINE_WORDS = 3
DEGREE_LINE_WORDS = 14


def _degree_status_dropped(page: _Page, resume: Dict[str, Any]) -> List[Dict[str, Any]]:
    found = []
    education = resume.get("education")
    for index, entry in enumerate(education if isinstance(education, (list, tuple)) else []):
        if not isinstance(entry, dict):
            continue
        hits = page.hits(_text(entry.get("degree")))
        if len(hits) != 1:
            continue
        row = page.span_rows(hits[0])[1]
        held = "  " + "  ".join(_said(entry, [])) + "  "
        goes_on = _parse_date(entry.get("end_date")) == "present"
        for near in (row, row + 1):
            if near >= len(page.rows):
                break
            line = _norm(page.row_text(near))
            # The degree's own line when it is a heading and not a sentence,
            # and the line under it when that holds next to nothing else.
            if len(line.split()) > (STATUS_LINE_WORDS if near > row else DEGREE_LINE_WORDS):
                break
            for word in _DEGREE_STATUS:
                if f" {word} " in f" {line} " and f" {word} " not in held.replace("  ", " ") and not (goes_on and word in _STILL_GOING):
                    found.append({"word": word, "count": 1, "lines": [page.shown(near)], "field": f"education[{index}]"})
                    break
    return found


# ---------------------------------------------------------------------------
# Jobs that stand in a table
# ---------------------------------------------------------------------------
# A resume whose jobs are rows of a table is read worse than any other kind,
# and the faults are of the kind nothing above can see: a row dropped, an
# employer moved up a row, a date cell that three rows share given to one.
# On two real resumes of nine, all eight serious problems that no finding
# pointed at were in the two built this way. What can be said for certain is
# the shape, and that is said: one finding, naming the jobs that stand in a
# table, so that whoever sends the result compares those jobs by eye.
#
# The tables are the reader's (``ExtractedText.tables``): a ruled table of a
# PDF or any table of a Word file, each as the text of its rows. A job
# stands in a table when its title and its employer are both in one table,
# or one of them is and is two words or more: in just such a table the
# reader gets a title or an employer wrong, and a job should not escape the
# finding by having been misread. Two jobs at least, and not all of them in
# one row: a table that only lays the page out (a sidebar beside the main
# text, a frame round the page) holds every job in a single row, and reads
# like any other resume.
def jobs_in_tables(resume: Dict[str, Any], tables: Sequence[Sequence[str]]) -> List[Dict[str, Any]]:
    held: List[Tuple[str, List[str]]] = []
    for rows in tables or []:
        texts = [_norm(row) for row in rows if _norm(row)]
        if texts:
            held.append((" " + " ".join(texts) + " ", [f" {text} " for text in texts]))
    experience = resume.get("experience")
    where, fields = [], []
    names: List[List[str]] = []
    total = 0
    for index, job in enumerate(experience if isinstance(experience, (list, tuple)) else []):
        if not isinstance(job, dict):
            continue
        total += 1
        title, company = _norm(job.get("title")), _norm(job.get("company"))
        for whole, _rows in held:
            has_title, has_company = bool(title) and f" {title} " in whole, bool(company) and f" {company} " in whole
            if (has_title and has_company) or (has_title and len(title.split()) >= 2) or (has_company and len(company.split()) >= 2):
                where.append(_job_label(job, index))
                fields.append(f"experience[{index}]")
                names.append([f" {name} " for name, there in ((title, has_title), (company, has_company)) if there])
                break
    one_row = any(all(all(name in row for name in mine) for mine in names) for _whole, rows in held for row in rows)
    if len(where) < 2 or one_row:
        return []
    return [{"count": len(where), "of": total, "fields": fields, "where": where}]


# ---------------------------------------------------------------------------
# Each job of a table against its own row
# ---------------------------------------------------------------------------
# "The jobs are laid out in a table" says where to look and nothing of what
# is wrong. Where the reader hands the tables on cell by cell
# (``ExtractedText.table_cells``) more can be said, because a row of a table
# of jobs is one job: its title, its employer and its dates stand together
# in it. Each job the result holds is looked up in one row, and what that
# row writes is compared with what the job was given.
#
# A job is as its row writes it when its title and its employer stand in
# one row that holds no other job's, and every date the job has is a date
# that row writes. A job with no dates is as its row writes it when the row
# writes none.
#
# A cell ruled over several rows (one period beside three jobs, an employer
# written once beside two roles, a label down the side) is part of each row
# it covers, for what it says and nothing more. Rows under one such cell
# are still rows of their own: two jobs that swapped dates under a label
# that covers both are each compared with their own row, and neither passes.
#
# What comes of it is one of three things:
#
# * every job is as its row writes it and no row that reads as a job is
#   left over: nothing to say, and the finding of ``jobs_in_tables`` goes;
# * a job is not as its row writes it, or a row that reads as a job is no
#   job of the result: ``not_as_their_rows`` names each, and the finding of
#   ``jobs_in_tables`` goes, since what it asked a person to do was done;
# * the rows cannot be told apart for certain: the finding of
#   ``jobs_in_tables`` stays as it was. That is so when a row holds two
#   jobs' titles and employers (a table that lays the page out), when the
#   table is marked unsure (a table inside a table, a Word cell merged
#   down), when a job has no title or no employer to look for, or when it
#   stands in no row and its title and its employer are not each in one.
#
# Only the title, the employer and the dates are compared. The lines under
# a job are not: a bullet printed under the wrong job is not seen here.
#
# And the other way round, so that a date dropped from a job is not passed
# over: where a cell of the job's own row is its dates, every date that
# cell writes must be a date the job has. "2019" for a row that writes
# "2019 - 2021", or "2019 - Present", is not as its row writes it. Which
# cell is the job's dates is taken narrowly: a cell that writes dates and
# nothing else, or a cell of a few words in which one of the job's dates
# was found. A cell of duties that names a year, and a cell ruled over
# several rows, which may hold the dates of several jobs, are neither.
def _dates_written(texts: Sequence[str]) -> List[Any]:
    """Every date a list of cells writes. A word for "now" counts where the
    cell also writes a date ("2019 - Present") or says nothing else (the
    cell "Present" of a column of end dates). "Currently leading the night
    shift" in a cell of duties is no date."""
    found: List[Any] = []
    for text in texts:
        dates = [date for _start, _stop, date in _dates_on(text) if date]
        found += dates
        if _PRESENT_RE.search(text) and (dates or len(_norm(text).split()) <= 2):
            found.append("present")
    return found


_BETWEEN_DATES = frozenset(_MONTHS) | _JOINS_DATES | frozenset("to from since until till".split())


def _only_dates(cell: str) -> bool:
    """Whether a cell writes dates and nothing else."""
    if not _dates_written([cell]):
        return False
    left = cell
    for pattern, _kind in _DATE_PATTERNS:
        left = pattern.sub(" ", left)
    left = _PRESENT_RE.sub(" ", _YEAR_RE.sub(" ", left))
    return not [word for word in _norm(left).split() if word not in _BETWEEN_DATES]


def _rows_of(table: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Each row of a table read cell by cell: "own" is the cells of that
    row alone, "over" the cells ruled over it and other rows, "line" the
    row as a person would copy it out."""
    rows: List[Dict[str, Any]] = []
    running: List[Tuple[str, int]] = []
    for at, cells in enumerate(table.get("rows") or []):
        own: List[str] = []
        for cell in cells if isinstance(cells, (list, tuple)) else []:
            text = _text(cell.get("text")) if isinstance(cell, dict) else ""
            if not _norm(text):
                continue
            covers = cell.get("rows")
            if isinstance(covers, int) and not isinstance(covers, bool) and covers > 1:
                running.append((text, at + covers - 1))
            else:
                own.append(text)
        over = [text for text, last in running if last >= at]
        running = [(text, last) for text, last in running if last > at]
        rows.append({"own": own, "over": over, "line": " | ".join(own + over)})
    return rows


def _in_cells(name: str, cells: Sequence[str]) -> bool:
    return bool(name) and any(f" {name} " in f" {_norm(cell)} " for cell in cells)


def _dates_as_given(job: Dict[str, Any]) -> str:
    return " - ".join(part for part in (_text(job.get("start_date")), _text(job.get("end_date"))) if part)


def _against_its_row(job: Dict[str, Any], row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """What a row writes otherwise than the job it holds, or None."""
    own, over = _dates_written(row["own"]), _dates_written(row["over"])
    says = [cell for cell in row["own"] + row["over"] if _dates_written([cell])]
    given = [_text(job.get(key)) for key in ("start_date", "end_date") if _text(job.get(key))]
    if not given:
        if not own and not over:
            return None
        return {"what": "no dates", "value": "", "found": " | ".join(says), "over": not own}
    held = [date for date in (_parse_date(value) for value in given) if date is not None]
    for value in given:
        date = _parse_date(value)
        if date is None:
            if not _in_cells(_norm(value), row["own"] + row["over"]):
                break
        elif not any(_same_date(date, written) for written in own + over):
            break
    else:
        # Every date the job has is in its row. Now the other way round:
        # the cells of its own row that are its dates, and every date they
        # write.
        names = [name for name in (_text(job.get("title")), _text(job.get("company"))) if name]
        fuller = []
        for cell in row["own"]:
            bare = cell
            for name in names:          # a year in an employer's name is no date of the job
                bare = re.sub(re.escape(name), " ", bare, flags=re.IGNORECASE)
            written = _dates_written([bare])
            its_dates = _only_dates(bare) or (len(_norm(bare).split()) <= DATE_LINE_WORDS
                                              and any(_same_date(date, one) for date in held for one in written))
            if its_dates and not all(any(_same_date(date, one) for date in held) for one in written):
                fuller.append(cell)
        if not fuller:
            return None
        return {"what": "fewer dates", "value": _dates_as_given(job), "found": " | ".join(fuller), "over": False}
    return {"what": "other dates", "value": _dates_as_given(job), "found": " | ".join(says), "over": bool(says) and not own}


def _jobs_row_by_row(resume: Dict[str, Any], fields: Sequence[str], table_cells: Sequence[Any]) -> Optional[Tuple[List[Dict[str, Any]], int]]:
    """The jobs named in ``fields``, each against its row: what is not as
    its row writes it, and how many jobs were compared. None when the rows
    cannot be told apart for certain."""
    experience = resume.get("experience")
    jobs = [job if isinstance(job, dict) else {} for job in (experience if isinstance(experience, (list, tuple)) else [])]
    names = [(_norm(job.get("title")), _norm(job.get("company"))) for job in jobs]
    wanted = [int(field[len("experience["):-1]) for field in fields if re.fullmatch(r"experience\[\d+\]", str(field))]
    if not wanted or any(index >= len(jobs) or not all(names[index]) for index in wanted):
        return None
    rows: List[Dict[str, Any]] = []
    for number, table in enumerate(table for table in table_cells or [] if isinstance(table, dict)):
        mine = _rows_of(table)
        cells = [cell for row in mine for cell in row["own"] + row["over"]]
        if not any(_in_cells(name, cells) for index in wanted for name in names[index]):
            continue                    # no job stands in this table
        if table.get("unsure"):
            return None
        rows += [{**row, "table": number} for row in mine]
    if not rows:
        return None
    for row in rows:
        says = row["own"] + row["over"]
        row["jobs"] = [index for index, (title, company) in enumerate(names) if title and company and _in_cells(title, says)
                       and _in_cells(company, says) and (_in_cells(title, row["own"]) or _in_cells(company, row["own"]))]
        if len(row["jobs"]) > 1:
            return None                 # a row that holds two jobs is no job's row
    found: List[Dict[str, Any]] = []
    claimed: List[int] = []
    compared = 0
    for index in wanted:
        job, (title, company) = jobs[index], names[index]
        mine = [at for at, row in enumerate(rows) if row["jobs"] == [index]]
        if not mine:
            titled = [at for at, row in enumerate(rows) if _in_cells(title, row["own"])]
            employed = [at for at, row in enumerate(rows) if _in_cells(company, row["own"])]
            if len(titled) != 1 or len(employed) != 1 or titled == employed:
                return None             # it cannot be placed for certain
            found.append({"field": f"experience[{index}]", "label": _job_label(job, index), "what": "different rows",
                          "value": _dates_as_given(job), "line": rows[titled[0]]["line"], "found": rows[employed[0]]["line"]})
            claimed += titled + employed
            continue
        compared += 1
        claimed += mine
        # The same title and employer can stand in a second table (a list
        # of projects under the jobs), in a row that writes no dates. Such
        # a row can vouch for nothing about dates when another of the job's
        # rows writes them: a job that lost its dates would pass on it. So
        # where any of its rows writes dates, the job is compared with
        # those alone.
        dated = [at for at in mine if _dates_written(rows[at]["own"] + rows[at]["over"])]
        mine = dated or mine
        said = [_against_its_row(job, rows[at]) for at in mine]
        if all(one is None for one in said):
            continue
        if any(one is None for one in said):
            return None                 # two rows that write dates, and it is as one of them only: which is its row?
        found.append({"field": f"experience[{index}]", "label": _job_label(job, index), **said[0], "line": rows[mine[0]]["line"]})
    # A row that reads as a job and is no job of the result: in a table
    # where two rows or more are jobs, a row with as many cells of its own
    # as one of them, that writes dates if they all do, and is no row of
    # column headings.
    for number in sorted({rows[at]["table"] for at in claimed}):
        here = [at for at, row in enumerate(rows) if row["table"] == number]
        taken = [at for at in here if at in claimed]
        if len(taken) < 2:
            continue
        shapes = {len(rows[at]["own"]) for at in taken}
        dated = all(_dates_written(rows[at]["own"] + rows[at]["over"]) for at in taken)
        for at in here:
            row = rows[at]
            if at in claimed or row["jobs"] or len(row["own"]) < 2 or len(row["own"]) not in shapes:
                continue
            line = " | ".join(row["own"])
            if _reads_as_column_headings(line) or _is_table_header(line) or (dated and not _dates_written(row["own"] + row["over"])):
                continue
            found.append({"what": "no job", "value": "", "found": "", "line": row["line"]})
    return found, compared


def apply_table_rows(report: Dict[str, Any], resume: Dict[str, Any], tables: Sequence[Sequence[str]],
                     table_cells: Sequence[Any] = ()) -> Dict[str, Any]:
    """Mark a report with what the file's tables say of the jobs (see
    above): ``jobs_in_tables`` as it always was, unless the jobs could be
    compared row by row, and then ``not_as_their_rows``::

        [{"field": "experience[2]",        # absent for a row that is no job of the result
          "label": "Route Clerk at Tessel Dairy",
          "what":  "no dates",             # the job has none and its row writes some
                                           # "other dates": it has dates its row does not write
                                           # "fewer dates": its row's own date cell writes a date it lacks
                                           # "different rows": its title and its employer are in two rows
                                           # "no job": a row that reads as a job, and no job of the result is it
          "value": "",                     # the job's dates as the result gives them
          "found": "2017 - 2020",          # the dates its row writes; for "different rows" the employer's row
          "over":  True,                   # "found" stands in a cell ruled over several rows
          "line":  "Tessel Dairy | Route Clerk | 2017 - 2020"}]   # the row, cell by cell

    ``table_jobs_compared`` is how many jobs were compared with a row
    (0: none could be, and ``jobs_in_tables`` stands). Without
    ``table_cells`` nothing is compared. Changes the report in place and
    returns it."""
    blanket = jobs_in_tables(resume, tables)
    report["jobs_in_tables"] = blanket
    report["not_as_their_rows"] = []
    report["table_jobs_compared"] = 0
    if blanket and table_cells:
        try:
            compared = _jobs_row_by_row(resume, blanket[0]["fields"], table_cells)
        except Exception:  # noqa: BLE001 - the finding that was always made still stands
            logger.warning("The jobs of a table could not be compared row by row; the table is named as before", exc_info=True)
            compared = None
        if compared is not None:
            report["jobs_in_tables"] = []
            report["not_as_their_rows"], report["table_jobs_compared"] = compared
    if "checked" in report:
        report["ok"] = not _seen(report)
    return report


def still_not_as_its_row(entry: Dict[str, Any], resume: Dict[str, Any]) -> bool:
    """Whether an entry of ``not_as_their_rows`` still holds for a resume
    that was changed since (a person typed the dates in). Worked out from
    the entry alone, for whoever keeps the report and not the file."""
    experience = resume.get("experience")
    jobs = [job for job in (experience if isinstance(experience, (list, tuple)) else []) if isinstance(job, dict)]
    line = [_text(entry.get("line"))]
    if entry.get("what") == "no job":
        return not any(_in_cells(_norm(job.get("title")), line) and _in_cells(_norm(job.get("company")), line) for job in jobs)
    match = re.fullmatch(r"experience\[(\d+)\]", _text(entry.get("field")))
    if not match or int(match.group(1)) >= len(jobs):
        return False                    # the job it was about is gone
    job = jobs[int(match.group(1))]
    if entry.get("what") == "different rows":
        return not (_in_cells(_norm(job.get("title")), line) and _in_cells(_norm(job.get("company")), line))
    # What the row writes is in the entry. A cell ruled over several rows
    # is looked at as one: it may hold more dates than this job's.
    found = [_text(entry.get("found"))]
    return _against_its_row(job, {"own": [], "over": found} if entry.get("over") else {"own": found, "over": []}) is not None


# ---------------------------------------------------------------------------
# Fewer languages than the resume lists
# ---------------------------------------------------------------------------
# A list of one-word things is where a result loses most quietly: the check
# of lines never looks at a line of one word, and "German" dropped from the
# languages is still "in the result" when a bullet somewhere says "German
# market". Seen on a real resume: two of four languages gone, with nothing
# to say so. So the languages the resume lists under its own heading are
# counted against the languages the result holds as languages (or as
# skills: "Languages: Python, Go" is a heading over skills as often as not).
_LANGUAGE_HEADINGS = frozenset((
    "languages", "language", "language skills", "languages known", "languages spoken", "language proficiency",
    "spoken languages", "foreign languages",
))
# Only what is certainly a language is counted. The first cut took every
# short thing under the heading for one, and on real resumes reported a
# level ("communicative"), a tool and half a sentence as languages lost.
_LANGUAGE_NAMES = frozenset((
    "english german french spanish italian portuguese dutch polish russian ukrainian czech slovak hungarian romanian "
    "bulgarian serbian croatian slovenian greek turkish arabic hebrew persian farsi hindi urdu bengali punjabi tamil "
    "telugu marathi gujarati kannada malayalam nepali sinhala chinese mandarin cantonese japanese korean vietnamese thai "
    "indonesian malay tagalog filipino swahili amharic yoruba hausa zulu afrikaans swedish norwegian danish finnish "
    "icelandic estonian latvian lithuanian catalan irish welsh"
).split())
LANGUAGE_ROWS = 8


def _fewer_than_listed(page: _Page, resume: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The languages the original names under a heading for them that the
    result holds neither as a language nor as a skill. One entry, or none."""
    held: Set[str] = set()
    for name in ("languages", "skills"):
        value = resume.get(name)
        for entry in value if isinstance(value, (list, tuple)) else []:
            held.update(_norm(entry.get("name") if isinstance(entry, dict) else entry).split())
    for row in range(len(page.rows)):
        text = page.row_text(row)
        label = _LABELLED_LINE.match(text)
        if _norm(text.rstrip(":")) in _LANGUAGE_HEADINGS and not _LEAD_MARK.match(text):
            rows = []
            for under in range(row + 1, min(row + 1 + LANGUAGE_ROWS, len(page.rows))):
                if page.is_heading(under):
                    break
                rows.append(page.shown(under))
        elif label and _norm(label.group(1)) in _LANGUAGE_HEADINGS:
            rows = [label.group(2)]
        else:
            continue
        listed = list(dict.fromkeys(word for line in rows for word in _norm(line).split() if word in _LANGUAGE_NAMES))
        missing = [name for name in listed if name not in held]
        if missing:
            return [{"label": text.rstrip(":").strip() if not label else label.group(1).strip(),
                     "listed": len(listed), "held": len(listed) - len(missing), "missing": missing,
                     "lines": [line for line in rows if any(word in _LANGUAGE_NAMES for word in _norm(line).split())]}]
    return []


# ---------------------------------------------------------------------------
# What the file itself says about a line
# ---------------------------------------------------------------------------
# The check works from the text. The reader of the file knows more: which
# lines a second reader of the same PDF does not bear out, how large each
# line's letters are and where on the page it stands, which paragraphs a
# Word file styles as headings and which are in its page header. That is
# used here, after the check, for two things only.
#
# * A line that cannot be trusted is never quoted. A finding that would
#   show it is marked ``unsure`` and the lines are listed once in
#   ``unsure_lines``, so that whoever shows the report can say "this part
#   of the page could not be read" and not print letters that are no words.
# * A missing line that the file says is a heading or page furniture is
#   given its ``kind``, as the lines told by their words already are.
#
# A heading by its look is a line set the way the file sets a heading we
# know by its words, where that way is larger than the body text or in
# capitals. Bold at the size of the body is how job titles and employers
# are set, so it tells nothing. A Word file's own heading styles are taken
# as they are.
BODY_LARGER = 1.1
HEADING_LOOK_WORDS = 6
HEADING_LOOK_SHARE = 0.15
_CONTACT_LIKE = re.compile(r"@|https?://|www\.|\d{3}[\s.\-)]*\d{3,4}", re.IGNORECASE)
_DIGITS = re.compile(r"\d+")


def kinds_from_the_file(line_facts: Sequence[Dict[str, Any]]) -> Dict[str, str]:
    """Lines the file itself marks as not content: normalised text to
    "heading" or "page"."""
    kinds: Dict[str, str] = {}
    facts = [fact for fact in line_facts or [] if isinstance(fact, dict) and _norm(fact.get("text"))]
    # A Word file: its own styles and parts.
    for fact in facts:
        text = str(fact["text"])
        if fact.get("part") in ("header", "footer") and not _CONTACT_LIKE.search(text):
            kinds[_norm(text)] = "page"
        elif str(fact.get("style", "")).lower().startswith(("heading", "title", "subtitle")) or isinstance(fact.get("outline"), int):
            if len(_norm(text).split()) <= HEADING_LOOK_WORDS * 2:
                kinds.setdefault(_norm(text), "heading")
    # A PDF: page furniture is in the outer band of a page and is a page
    # number, or is there again on another page with only its digits changed.
    banded = [fact for fact in facts if fact.get("band") and not _CONTACT_LIKE.search(str(fact["text"]))]
    seen: Dict[str, Set[Any]] = {}
    for fact in banded:
        seen.setdefault(_DIGITS.sub("#", _norm(fact["text"])), set()).add(fact.get("page"))
    for fact in banded:
        text = str(fact["text"]).strip()
        if _PAGE_LINE.match(text) or len(seen[_DIGITS.sub("#", _norm(text))]) >= 2:
            kinds[_norm(text)] = "page"
    # A PDF: headings by their look.
    sized = [fact for fact in facts if fact.get("size")]
    if sized:
        weight: Dict[float, int] = {}
        for fact in sized:
            weight[fact["size"]] = weight.get(fact["size"], 0) + len(str(fact["text"]))
        body = max(weight, key=lambda size: weight[size])
        def looks(fact: Dict[str, Any]) -> List[Tuple[Any, ...]]:
            """The ways a line is set apart from the body text: by its
            size, whatever its case, and by capitals at its size."""
            found: List[Tuple[Any, ...]] = []
            if fact["size"] >= BODY_LARGER * body:
                found.append(("larger", fact["size"], bool(fact.get("bold"))))
            if fact.get("upper"):
                found.append(("capitals", fact["size"], bool(fact.get("bold"))))
            return found

        known = {style for fact in sized if _norm(fact["text"]) in _HEADINGS or reads_as_heading(str(fact["text"]))
                 for style in looks(fact)}
        for style in known:
            twins = [fact for fact in sized if style in looks(fact)]
            if len(twins) > max(12, HEADING_LOOK_SHARE * len(sized)):
                continue        # too many lines are set this way for it to mark a heading
            for fact in twins:
                text = str(fact["text"]).strip()
                if (len(_norm(text).split()) <= HEADING_LOOK_WORDS and not any(ch.isdigit() for ch in text)
                        and not text.endswith((".", ",", ";")) and not fact.get("band")):
                    kinds.setdefault(_norm(text), "heading")
    return kinds


# One fault, one finding. A long bullet with one word misread ("NTLK" for
# "NLTK") was reported as worded differently from the original, which it is,
# and the line it stands for was reported as missing from the result as
# well, which it is not: a line counts by its one longest run of words in a
# value, and the wrong word cut the run in two. The reviewer is shown the
# original's wording beside the result's in the first finding. A line is
# taken as said there only when the two are the same words, give or take
# one: the same stray word the count of a line's words lets through. A
# line that holds more than that wording has more to be looked for (a note
# in the margin read on to the end of a bullet's line); a short line
# somewhere inside a long passage that was reworded is still a line of its
# own (five such, inside one passage of 400 words, on a real resume); and a
# date's "closest" is a year, which is no line.
SAID_AS_CHANGED = 1


def _said_as_changed(entry: Dict[str, Any], changed: Sequence[Dict[str, Any]]) -> bool:
    if entry.get("kind"):
        return False
    line = _norm(entry.get("text")).split()
    if len(line) < 2:
        return False
    whole = f" {' '.join(line)} "
    for one in changed:
        words = _norm(one.get("closest")).split()
        if len(words) < 2:
            continue
        wording = f" {' '.join(words)} "
        if (wording in whole or whole in wording) and abs(len(words) - len(line)) <= SAID_AS_CHANGED:
            return True
    return False


def _seen(report: Dict[str, Any]) -> bool:
    """Whether a report leaves anything to look at. A missing line that is
    not content is not something to look at."""
    lists = ("changed", "not_found", "misplaced", "lost_from_headings", "under_wrong_heading", "taken_from_elsewhere",
             "dates_contradicted", "limits_dropped", "printed_twice", "made_from_own_words", "undated_jobs",
             "open_ended_dates", "letters_spaced_out", "said_twice", "headline_dropped", "fewer_than_listed",
             "lost_from_tables", "jobs_in_tables", "not_as_their_rows", "pages_differ")
    return any(report.get(name) for name in lists) or any(not entry.get("kind") for entry in report.get("missing") or [])


def apply_file_facts(report: Dict[str, Any], unsure_lines: Sequence[str] = (), line_facts: Sequence[Dict[str, Any]] = (),
                     pages_differ: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """Mark a report with what the reader of the file knows about its lines
    (see above), and with the pages whose text holds clearly fewer or more
    letters than a second reader finds on them (``pages_differ``: text lost
    before it was read, or written twice). Changes the report in place and
    returns it."""
    report["pages_differ"] = [dict(page) for page in pages_differ or [] if isinstance(page, dict)]
    unsure = [str(line).strip() for line in unsure_lines or [] if _norm(line)]
    wanted = {_norm(line) for line in unsure}
    kinds = kinds_from_the_file(line_facts)

    def quoted(entry: Dict[str, Any]) -> List[str]:
        return [str(line) for line in [entry.get("text")] + list(entry.get("lines") or []) if line]

    for entry in report.get("missing") or []:
        lines = quoted(entry)
        if wanted and any(_norm(line) in wanted or any(key and key in _norm(line) for key in wanted) for line in lines):
            entry["unsure"] = True
        if not entry.get("kind") and not entry.get("lost") and len(lines) == 1 and _norm(lines[0]) in kinds:
            # Not at the top of the page: what a person calls themselves
            # under their name is set as large as any heading.
            if kinds[_norm(lines[0])] == "heading" and entry.get("under") in ("before the first job", "the name, at the top"):
                continue
            entry["kind"] = kinds[_norm(lines[0])]
    # The line under the name: a heading by the file's own styles is no
    # headline. The look of a PDF's line is not used for this, since a
    # headline is often set as large as a heading.
    styled = {_norm(fact.get("text")) for fact in line_facts or [] if isinstance(fact, dict)
              and (str(fact.get("style", "")).lower().startswith("heading") or isinstance(fact.get("outline"), int))}
    if report.get("headline_dropped"):
        report["headline_dropped"] = [entry for entry in report["headline_dropped"] if _norm(entry.get("text")) not in styled]
    report["unsure_lines"] = unsure
    report["ok"] = not _seen(report)
    return report


def _check_signs(source: _Source, resume: Dict[str, Any], checked: List[Dict[str, Any]],
                 missing: Sequence[Dict[str, Any]] = ()) -> Dict[str, List[Dict[str, Any]]]:
    page = _Page(source)
    status = {item["field"]: item["status"] for item in checked}
    told = {line for entry in missing for line in [entry.get("text")] + list(entry.get("lines") or [])}
    return {
        "printed_twice": _printed_twice(page, resume),
        "made_from_own_words": _made_from_own_words(page, resume, status),
        "undated_jobs": _undated_jobs(page, resume),
        "open_ended_dates": _open_ended_dates(page, resume),
        "letters_spaced_out": _letters_spaced_out(checked),
        "said_twice": _said_twice(page, resume),
        "headline_dropped": _headline_dropped(page, resume, told),
        "fewer_than_listed": _fewer_than_listed(page, resume),
    }


def _check_places(source: _Source, resume: Dict[str, Any], checked: List[Dict[str, Any]],
                  missing: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    page = _Page(source)
    places = _Places(page, resume)
    status = {item["field"]: item["status"] for item in checked}
    # Where each missing line stands: the heading over it or the job it is
    # under. A line shown with nothing to say where it was cannot be put back.
    # "row" and "last_row" count the lines that hold words, so that two
    # findings are known to follow one another with nothing printed between.
    # A line just under the name is said to be there: "before the first
    # job" is half the page.
    info = resume.get("personal_info") if isinstance(resume.get("personal_info"), dict) else {}
    named = page.hits(_text(info.get("name")))
    name_row = page.span_rows(named[0])[1] if named else None
    for entry in missing:
        if isinstance(entry.get("at"), int) and 0 <= entry["at"] < len(page._line_starts):
            place = page.word_at(page._line_starts[entry["at"]])
            if place < len(page.row_of):
                entry["under"] = places.stands_under(place)
                entry["row"] = page.row_of[place]
                top = entry["under"] == "before the first job"
                if top and name_row is not None and name_row < NAME_ROWS and 0 < entry["row"] - name_row <= HEADLINE_ROWS:
                    entry["under"] = "the name, at the top"
                # A line straight under the name that reads like a heading
                # may be what the person calls themselves ("Research and
                # Training Professional"). It stays something to look at.
                # Further down the top of the page a line made only of
                # heading words is a heading: on nineteen real resumes three
                # such lines were, and none was a headline.
                if entry["under"] == "the name, at the top" and entry.get("kind") == "heading":
                    del entry["kind"]
                last = entry.get("last", entry["at"])
                end = page.word_at(page._line_starts[last]) if 0 <= last < len(page._line_starts) else place
                entry["last_row"] = page.row_of[end] if end < len(page.row_of) else entry["row"]
    return {
        "lost_from_headings": _lost_from_headings(places, resume, status, missing),
        "under_wrong_heading": (_bullets_under_the_wrong_job(places) + _projects_under_a_job(places, resume)
                                + _military_under_education(page, resume) + _military_job_among_the_jobs(page, resume)),
        "taken_from_elsewhere": _values_from_elsewhere(places, resume, status),
    }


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
          "missing":   [{text, lines, lost}],
                                      # lines of the original not in the result. A sentence that runs over
                                      # several lines of the page is one entry, with them in "lines". When
                                      # most of the entry IS in the result, "lost" is the part that is not.

          # Where things stand. None of these repeats an entry of the lists
          # above. One entry per finding, with a count and the places it
          # was made.
          "lost_from_headings": [{
              "text":  "(Contract)",          # the piece, as the original writes it
              "count": 2,                     # how many jobs lost it
              "fields": [field, field],       # "experience[3]", ...
              "where":  [job, job],           # "Analyst at Redfern Mutual", ...
              "lines":  [line, line],         # each job's heading line in the original
          }],
          "under_wrong_heading": [{
              "label":       "Bullets under Analyst at Redfern Mutual",   # or "Projects", "Military service"
              "found_under": "AREAS OF EXPERTISE",   # the heading or job it stands under in the original
              "count":  3,
              "fields": [field, ...],         # "experience[0].highlights[2]", "projects[1]", "military[0]"
              "values": [text, ...],          # the bullets, or the names of the projects
          }],
          "taken_from_elsewhere": [{
              "label": "Job location",        # or "Job title", "Employer", "Certification issuer", "School",
                                              # "School location", "Note beside job", "Line under school"
              "value": "Wichita, KS",
              "found": line,                  # a line of the original that does say it
              "count": 6,
              "fields": [field, ...],         # "experience[0].location", "certifications[1].issuer", ...
              "where":  [entry, ...],         # the job, certification or degree it was given to
              "under": line,                  # "Line under school" only: the original's own line for the
                                              # entry the line stands under
          }],
          # What the result says against itself, and what it says more
          # firmly than the original.
          "dates_contradicted": [{
              "field": "experience[2]",
              "label": "Analyst at Redfern Mutual",
              "value": "Jan 2019 - Dec 2022",   # the dates the job is headed with
              "found": "Mar 2020 - Aug 2021",   # the dates its own first line gives
              "line":  text,                    # that line
          }],
          "limits_dropped": [{
              "word":  "familiar",            # a word that grades or limits a claim
              "count": 1,                     # how many more times the original has it
              "lines": [line, ...],           # the lines of the original that have it and the result does not
          }],
          # Signs of a fault that the result carries in itself.
          "printed_twice": [{"label": job, "fields": ["experience[1]", "experience[2]"]}],
          "made_from_own_words": [{
              "label": "Employer",            # or "Certification issuer"
              "value": "Field Operations",    # what the result gives
              "from":  "Lead, Field Operations",   # the title or certificate name it is part of
              "field": "experience[3].company",
              "where": job,                   # the job, or the certificate
              "line":  line,                  # the line of the original that holds it
          }],
          "undated_jobs": [{"count": 2, "fields": [field, field], "where": [job, job]}],
          "open_ended_dates": [{
              "field": "experience[0]", "label": job,
              "value": "March 2021",          # the one date the result gives the job
              "found": "Since March 2021",    # the line of the original that says it goes on
          }],
          "letters_spaced_out": [{"field": "personal_info.name", "label": "Name", "value": "J A N E  D O E"}],
          "said_twice": [{
              "label": "the summary",         # one part of the result
              "also":  "\"Key achievements\"",  # the other part that holds the same lines
              "count": 12,                    # lines in both that the original writes once
              "fields": ["personal_info.summary", "other_sections[0]"],
              "values": [line, ...],          # the first few of them
          }],
          "headline_dropped": [{"text": line}],   # the line under the name, in no part of the result
          "fewer_than_listed": [{
              "label": "Languages",           # the heading in the original
              "listed": 4, "held": 2,         # how many it lists, and how many of them the result holds
              "missing": ["german", "hindi"],
              "lines": [line, ...],           # the lines under the heading
          }],
          # A table of short cells, looked at cell by cell.
          "lost_from_tables": [{
              "count": 9,                     # cells of the table the result does not hold
              "of": 42,                       # cells the table has, its headings not counted
              "cells": 2, "figures": 7,       # how many of the lost are text, how many a figure beside one
              "rows": [{"line": "6 | Python | 3 | Excel", "lost": ["6", "3"]}],
              "lines": [line, ...],           # the same rows, each as the original writes it
          }],
          "place_checked": bool,      # False: some of the lists from "lost_from_headings" on could not be worked out and are empty
          "search_cut_short": int,    # values in not_found marked "searched": False (see below)
        }

    A value that is not in the original word for word is looked for in its
    closest wording, which decides between ``changed`` and ``not_found``.
    That search has a fixed amount of room (SEARCH_MS). On a resume with a
    great many such values it can run out; the values left are then listed
    in ``not_found`` with ``"searched": False`` and no ``closest``, and
    ``search_cut_short`` counts them. Such a value is not on the page as
    written; it may still be a rewording of something that is.

    A missing line also says where it stands: ``at`` and ``last`` (its first
    and last line in the original, from 0), ``row`` and ``last_row`` (the
    same, counting only lines that hold words) and ``under`` (the heading
    over it, or the job it is under). An entry of ``limits_dropped`` found beside
    a degree carries that degree's ``field``.

    A missing line that is not content carries ``kind``: "heading" (a
    heading or a label, told by its words), "page" (a page number) or
    "computed" (a length of time worked out from dates). It is reported so
    that it can be counted and shown apart; it is not something to look at.

    ``jobs_in_tables`` is not part of this report: it needs the tables of
    the file, which the text does not hold. The parser adds it, and
    ``not_as_their_rows`` where the jobs of a table could be compared each
    with its own row (:func:`apply_table_rows`), and marks the report with what else the file
    says about its lines (:func:`apply_file_facts`): ``unsure`` on a
    missing line that a second reader of the file does not bear out, with
    those lines in ``unsure_lines``, and ``kind`` where the file's own
    styles say a line is a heading or page furniture.

    ``ok`` is false when any list has an entry that is something to look at.
    ``detail=True`` adds ``items``: every value with its status.
    """
    source = _Source(original_text or "")
    checked = [_check_item(item, source) for item in _items(resume)]
    try:
        checked = _over_page_breaks(checked, source, resume)
    except Exception:  # noqa: BLE001 - a fault in a newer check must not cost the report
        logger.warning("The look for sentences that run over a page break failed; the rest of the report stands", exc_info=True)
    try:
        _present_beside_an_open_start(checked, source, resume)
    except Exception:  # noqa: BLE001 - a fault in a newer check must not cost the report
        logger.warning("The look at \"Present\" beside a job that began failed; the report stands", exc_info=True)

    def slim(entry: Dict[str, Any]) -> Dict[str, Any]:
        keep = {k: entry[k] for k in ("field", "label", "value") if k in entry}
        if entry.get("closest"):
            keep["closest"] = entry["closest"]
        if entry.get("searched") is False:
            keep["searched"] = False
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
    missing = [entry for entry in missing if not _said_as_changed(entry, changed)]
    place: Dict[str, List[Dict[str, Any]]] = {"lost_from_headings": [], "under_wrong_heading": [], "taken_from_elsewhere": []}
    place_checked = True
    # A table is reported once, cell by cell, and its rows are then not
    # also listed one by one as missing lines.
    tables: List[Dict[str, Any]] = []
    try:
        read_past: Set[str] = set()
        tables = _lost_from_tables(source, resume, checked, read_past)
        # Nor is a row with nothing left out whose label the table check
        # read past: its words are counted there, cell by cell.
        in_a_table = {line for entry in tables for line in entry["lines"]} | read_past
        missing = [entry for entry in missing if not any(line in in_a_table for line in entry.get("lines") or [entry.get("text")])]
    except Exception:  # noqa: BLE001 - a fault in the newer checks must not cost the report
        place_checked = False
        logger.warning("The check of tables failed; the rest of the report stands", exc_info=True)
    try:
        place = _check_places(source, resume, checked, missing)
    except Exception:  # noqa: BLE001 - a fault in the newer checks must not cost the report
        place_checked = False
        logger.warning("The check of where things stand failed; the rest of the report stands", exc_info=True)
    said: Dict[str, List[Dict[str, Any]]] = {"dates_contradicted": [], "limits_dropped": []}
    try:
        told = [entry.get("text") for entry in missing]
        told += [entry.get("closest") for entry in changed + not_found]
        told += [line for entry in place["lost_from_headings"] for line in entry.get("lines") or []]
        told += [line for entry in tables for line in entry["lines"]]
        said = {"dates_contradicted": _dates_contradicted(resume), "limits_dropped": _limits_dropped(source, resume, told)}
        # A degree's own status word, where the count over the whole page
        # did not already report that word.
        shown = "  " + "  ".join(_norm(text) for text in told if text) + "  "
        named = {entry["word"] for entry in said["limits_dropped"]}
        said["limits_dropped"] += [entry for entry in _degree_status_dropped(_Page(source), resume)
                                   if entry["word"] not in named and f" {_norm(entry['lines'][0])} " not in shown]
    except Exception:  # noqa: BLE001 - the same: these two must not cost the report either
        place_checked = False
        logger.warning("The check of dates and limiting words failed; the rest of the report stands", exc_info=True)

    signs: Dict[str, List[Dict[str, Any]]] = {"printed_twice": [], "made_from_own_words": [], "undated_jobs": [],
                                              "open_ended_dates": [], "letters_spaced_out": [], "said_twice": [],
                                              "headline_dropped": [], "fewer_than_listed": []}
    try:
        signs = _check_signs(source, resume, checked, missing)
    except Exception:  # noqa: BLE001 - the same: these must not cost the report either
        place_checked = False
        logger.warning("The check for signs of a fault failed; the rest of the report stands", exc_info=True)

    report: Dict[str, Any] = {
        # A missing line that is not content (a heading, a page number) is
        # reported, and is not something to look at.
        "ok": not (changed or not_found or misplaced or any(not entry.get("kind") for entry in missing)
                   or any(place.values()) or any(said.values()) or any(signs.values()) or tables),
        "checked": len(facts),
        "verbatim": sum(1 for c in facts if c["status"] == "ok"),
        "changed": changed,
        "not_found": not_found,
        "misplaced": misplaced,
        "missing": missing,
        "skills_not_found": skills_not_found,
        **place,
        **said,
        **signs,
        "lost_from_tables": tables,
        "place_checked": place_checked,
        "search_cut_short": sum(1 for c in facts if c.get("searched") is False),
    }
    if detail:
        report["items"] = checked
    return report
