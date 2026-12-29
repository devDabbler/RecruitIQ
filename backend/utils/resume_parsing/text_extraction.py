"""
Turn an uploaded resume file into text.

This is the first stage of parsing and the one every later stage depends on:
a fact that is broken here cannot be recovered by a model. The rules:

* Never "repair" words. The reader reports what the file says; it does not
  join, split or respell anything.
* Read a page the way a person would: side-by-side columns one after the
  other, ruled tables row by row, never straight across unrelated blocks.
* A file with no text layer (a scan, a photo, a screenshot) is read with OCR.
  ``image_reading.py`` adds a hosted model as a second reader of those pages
  where one is configured; nothing in this module sends anything anywhere.
* The file's content decides how it is read, not its extension. A ``.doc``
  that is really RTF, HTML or a renamed ``.docx`` is common in staffing.

Entry point: :func:`extract_text`.
"""
from __future__ import annotations

import html.parser
import logging
import os
import re
import shutil
import statistics
import struct
import threading
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

logger = logging.getLogger(__name__)

# A page with fewer characters than this in its text layer is treated as a scan.
MIN_PAGE_CHARS = 40
# Text pushed to the right margin: lines that end within RIGHT_EDGE points of
# the right-hand edge and start more than RAGGED_START points apart. That is
# wider than a bullet's indent, so a column of justified bullets is not taken
# for it. A page is not two columns when PUSHED_SHARE of what is on its right
# is such text.
RIGHT_EDGE = 3.0
RAGGED_START = 24.0
PUSHED_SHARE = 0.6
# Narrowest empty vertical band, in points, that can separate two columns.
MIN_GUTTER = 10.0
# A gap on one line this many line-heights wide is not a space between words.
# Measured on the corpus and on real resumes: a space is under half a line
# height, the indent after a bullet is about one, and the empty band between
# two items set side by side (a grid of competencies, a heading and the dates
# against the right margin) is three or more. Nothing falls between 1.5 and 2.
WIDE_GAP = 2.0
# What the reader writes where the page leaves such a gap. Table cells have
# always been written this way, and the extraction prompt says what it means.
GAP_MARK = " | "
# OCR is slow and memory-hungry; a resume longer than this is not a resume.
MAX_OCR_PAGES = 8
OCR_DPI = 300
# Longest side, in pixels, an image is allowed to keep before OCR.
MAX_IMAGE_SIDE = 4200
# A phone photograph, set right before OCR reads it (`_set_right`). tesseract
# loses whole lines of a page shot a few degrees off level or lit unevenly: on
# a made-up resume photographed 3.5 degrees off level on a desk it read 108 of
# about 230 words, and the comparison with the hosted model's reading then
# listed 22 disagreements for a page the model had read correctly. Set right,
# it read 228 words and 4 disagreements were left (2026-12-23).
#
# The tilt is measured at this width, in quarter degrees out to NEAR_TILT and
# whole degrees beyond it out to MAX_TILT. A turn must beat the level page by
# TILT_MARGIN, or the page is level and the "best" angle is noise from a
# shadow or the edge of a desk. A far turn is a large change to the page and
# needs an unmistakable peak: twice the level page and half again the best
# near angle.
TILT_WIDTH = 500
NEAR_TILT = 5.0
MAX_TILT = 20.0
TILT_STEP = 0.25
TILT_MARGIN = 1.15
FAR_TILT_MARGIN = 2.0
FAR_OVER_NEAR = 1.5
# The paper's brightness differs by more than this many grey levels (of 255)
# across the picture: a shadow, a dim corner, or a desk around the page.
UNEVEN_LIGHT = 40
# A tilt smaller than this is left alone: tesseract reads a flatbed scan half
# a degree off level as well turned as not (measured on the corpus's scans).
WORTH_TURNING = 1.0
# tesseract's confidence, out of 100, in a word it is sure of.
SURE_WORD = 60.0
# The reading of the page set right replaces the first only when it holds this
# many times the words tesseract is sure of. On the corpus's photographs, which
# tesseract already reads well, the two readings are within a word of each
# other and one swap lost a date; on the photograph above it was 222 words
# against 103.
CLEARLY_MORE = 1.1

SCANS_SKIPPED_NOTE = "some pages are scans and were skipped: OCR is not installed"

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png")
SUPPORTED_EXTENSIONS = (".pdf", ".docx", ".doc", ".rtf", ".txt") + IMAGE_EXTENSIONS


class UnreadableFileError(ValueError):
    """The file cannot be turned into text. The message is safe to show a user."""


class OcrUnavailableError(UnreadableFileError):
    """The file needs OCR and no OCR engine is installed on this machine."""


@dataclass
class ExtractedText:
    text: str
    # How the text was obtained: pdf-text, pdf-ocr, pdf-mixed, image-ocr, docx,
    # doc, rtf, html, txt. When a hosted model read the page images
    # (image_reading.py) the picture methods become pdf-model, pdf-mixed-model
    # and image-model.
    method: str
    notes: List[str] = field(default_factory=list)
    # The text of each page, for a PDF or a single picture. Empty otherwise.
    pages: List[str] = field(default_factory=list)
    # Indexes into ``pages`` of the pages that are pictures of text (no text
    # layer). These are the only pages a second reader is ever shown.
    picture_pages: List[int] = field(default_factory=list)
    # False when the picture pages were left unread because OCR is not
    # installed here (only possible with ``require_ocr=False``).
    ocr_ran: bool = True
    # Notes that are not about who read the picture pages.
    page_notes: List[str] = field(default_factory=list)
    # Who read the picture pages, first the reader whose text is used:
    # ["ocr"], ["model", "ocr"] or ["model"]. Empty for a file with none.
    readers: List[str] = field(default_factory=list)
    # The hosted model that read the page images, as "provider:model".
    reading_model: Optional[str] = None
    # Every word the two readers disagree on: {"ocr", "model", "line"}.
    reader_disagreements: List[Dict[str, str]] = field(default_factory=list)
    # The tables the file holds, each as the text of its rows. A ruled table
    # of a PDF, any table of a .docx. Only what stands in them is kept, to
    # tell afterwards whether the jobs of the resume do (fidelity.py,
    # ``jobs_in_tables``). Empty for other kinds of file.
    tables: List[List[str]] = field(default_factory=list)
    # The same tables cell by cell, one entry a table: "rows" is its rows,
    # each a list of the cells that begin in it and hold words, a cell as
    # {"text": ..., "rows": n} where n is how many rows it is ruled over (1
    # for an ordinary cell). A row with no such cell is an empty list, so a
    # cell of n rows covers its own row and the n - 1 after it. "unsure" is
    # true when the rows cannot be relied on: the table stands inside
    # another or holds one, or it is a Word table with a cell merged down.
    # ``tables`` cannot say any of this: a row there is one string.
    table_cells: List[Dict[str, Any]] = field(default_factory=list)
    # Lines of the text that a second reader of the same PDF does not bear
    # out: they hold words it does not have. Such a line may be two lines of
    # the page run together. It is still in ``text``, since leaving it out
    # would lose whatever it does hold, but nothing may quote it to a person
    # as what the resume says.
    unsure_lines: List[str] = field(default_factory=list)
    # Pages of a PDF whose text here holds clearly fewer or clearly more
    # letters than a second reader finds on the page: {"page", "read",
    # "in_the_file"}. Fewer is text lost before anything read it; more is
    # text written twice.
    pages_differ: List[Dict[str, int]] = field(default_factory=list)
    # What the file itself says about a line, beyond its words, for telling
    # a heading or a page number from content: {"text", "page", "size",
    # "bold", "upper", "band"} for a line of a PDF ("band" is "top" or
    # "bottom" when it stands in the outer fourteenth of the page), and
    # {"text", "style", "part"} for a paragraph of a .docx ("part" is
    # "header", "footer" or "body"). Empty for other kinds of file.
    line_facts: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def used_ocr(self) -> bool:
        return "ocr" in self.method or self.method == "pdf-mixed"


# ---------------------------------------------------------------------------
# Text normalisation: only changes that cannot alter a word
# ---------------------------------------------------------------------------
_LIGATURES = {
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi",
    "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st",
}
_BULLETS = "\u2022\u2023\u25e6\u2043\u2219\u25aa\u25ab\u25cf\u25cb\u25a0\u25a1\u27a2\u2794\u2756\u2666\u2713\u2714"
_SPACES_RE = re.compile("[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]")
_INVISIBLE_RE = re.compile("[\u00ad\u200b-\u200f\u2060\ufeff]")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
# Glyphs the PDF could not map to a character, e.g. "(cid:127)".
_CID_RE = re.compile(r"\(cid:\d+\)")
# Private-use characters: Symbol and Wingdings bullets land here.
_PRIVATE_RE = re.compile("[\ue000-\uf8ff]")
_BULLET_RE = re.compile(f"[{_BULLETS}]")


# In a Word or text file the same empty band is a tab, or a run of spaces. Two
# spaces are how some people end a sentence, so it takes three.
_WIDE_SPACE = re.compile(r"(?<=\S)(?: *\t[ \t]*| {3,})(?=\S)")
# A wide gap inside running text is how somebody spaced a sentence, not a
# column: three spaces after a full stop, a justified line pulled wide round a
# comma. Marked, the mark was copied into the result, and a bar nobody wrote
# was printed in the middle of a bullet (seen on two real resumes). A gap is
# running text when what stands before it, back to the gap before that, is
# PROSE_WORDS words or more and ends a clause. "Northgate Foods Inc." before
# its dates is three words and still set apart.
PROSE_WORDS = 5
_ENDS_A_CLAUSE = (".", "!", "?", ";", ",")
_ONLY_PUNCTUATION = re.compile(r"[.,;:!?]+")


def _mark_wide_spaces(line: str) -> str:
    """Write ``GAP_MARK`` where a line sets two things apart with a tab or a
    run of spaces, the way :func:`_line_text` does for a gap measured on a
    PDF page. The same three are left as a plain space: the indent after a
    bullet or a number, the space after a label's colon, and a place where
    the file already wrote a separator of its own. So is a gap inside
    running text."""
    def mark(match: "re.Match[str]") -> str:
        left, right = line[:match.start()], line[match.end():]
        if left.endswith((":", "|")) or right.startswith("|") or _is_list_mark(left.strip()):
            return " "
        piece = _WIDE_SPACE.split(left)[-1]
        if piece.endswith(_ENDS_A_CLAUSE) and len(piece.split()) >= PROSE_WORDS:
            return " "
        return GAP_MARK
    return _WIDE_SPACE.sub(mark, line) if ("\t" in line or "   " in line) else line


def normalize_text(text: str) -> str:
    """Tidy characters and whitespace without touching any word."""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_RE.sub("", text)
    for lig, plain in _LIGATURES.items():
        text = text.replace(lig, plain)
    text = _SPACES_RE.sub(" ", text)
    text = _INVISIBLE_RE.sub("", text)

    lines = []
    for line in text.split("\n"):
        stripped = line.lstrip()
        # An unmapped or symbol-font glyph at the start of a line is a bullet.
        lead = _CID_RE.match(stripped) or _PRIVATE_RE.match(stripped)
        if lead:
            stripped = "\u2022 " + stripped[lead.end():].lstrip()
        stripped = _CID_RE.sub(" ", stripped)
        stripped = _PRIVATE_RE.sub(" ", stripped)
        stripped = _BULLET_RE.sub("\u2022", stripped)
        stripped = _mark_wide_spaces(stripped.rstrip()).replace("\t", " ")
        stripped = re.sub(r" {2,}", " ", stripped).rstrip()
        lines.append(stripped)
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ---------------------------------------------------------------------------
# Page layout: words with positions -> text in reading order
# ---------------------------------------------------------------------------
Word = Dict[str, Any]  # x0, x1, top, bottom, text


def _group_lines(words: Sequence[Word]) -> List[Dict[str, Any]]:
    """Cluster words into visual lines by vertical position."""
    lines: List[Dict[str, Any]] = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        mid = (w["top"] + w["bottom"]) / 2
        height = w["bottom"] - w["top"]
        best = None
        for line in lines[-8:]:
            reach = 0.4 * max(line["height"], height)
            dist = abs(mid - line["mid"])
            if dist <= reach and (best is None or dist < best[0]):
                best = (dist, line)
        if best is None:
            lines.append({"mid": mid, "height": height, "top": w["top"],
                          "bottom": w["bottom"], "words": [w]})
        else:
            line = best[1]
            line["words"].append(w)
            n = len(line["words"])
            line["mid"] += (mid - line["mid"]) / n
            line["height"] = max(line["height"], height)
            line["top"] = min(line["top"], w["top"])
            line["bottom"] = max(line["bottom"], w["bottom"])
    for line in lines:
        line["words"].sort(key=lambda w: w["x0"])
        line["x0"] = line["words"][0]["x0"]
        line["x1"] = max(w["x1"] for w in line["words"])
    lines.sort(key=lambda ln: ln["mid"])
    return lines


_LIST_MARK = re.compile(r"\(?(?:\d{1,3}|[A-Za-z])[.)]|\(cid:\d+\)")


def _is_list_mark(text: str) -> bool:
    """A bullet, a dash or a "1." that leads a line: the space after it is an
    indent, however wide."""
    return not any(ch.isalnum() for ch in text) or bool(_LIST_MARK.fullmatch(text))


def _line_text(line: Dict[str, Any], mark_gaps: bool = False) -> str:
    """The words of one line. With ``mark_gaps``, a wide empty band between
    two of them is written as ``GAP_MARK``. Without that, three competencies
    set side by side read as one run-on phrase and nothing downstream can
    tell where one ends."""
    words = line["words"]
    if not mark_gaps or len(words) < 2:
        return " ".join(w["text"] for w in words)
    wide = WIDE_GAP * max(line.get("height") or 0, 1.0)
    out = [words[0]["text"]]
    since = 1   # words since the last mark, or the start of the line
    for number, (a, b) in enumerate(zip(words, words[1:])):
        marked = (
            (b["x0"] - a["x1"]) >= wide
            and not (number == 0 and _is_list_mark(a["text"]))
            # A label already ends in its own separator, and a separator the
            # page wrote itself needs no second one beside it.
            and not a["text"].endswith(":")
            and "|" not in (a["text"], b["text"])
            # Running text, pulled wide: a comma or a full stop standing
            # alone between two gaps, or a gap after the end of a clause.
            and not _ONLY_PUNCTUATION.fullmatch(a["text"]) and not _ONLY_PUNCTUATION.fullmatch(b["text"])
            and not (since >= PROSE_WORDS and a["text"].endswith(_ENDS_A_CLAUSE))
        )
        since = 1 if marked else since + 1
        out.append((GAP_MARK if marked else " ") + b["text"])
    return "".join(out)


def _crosses(line: Dict[str, Any], x: float) -> Optional[bool]:
    """None if the line sits wholly on one side of ``x``; True if ``x`` cuts
    through running text; False if ``x`` falls in a wide gap in the line."""
    ws = line["words"]
    if line["x1"] <= x or line["x0"] >= x:
        return None
    for a, b in zip(ws, ws[1:]):
        if a["x1"] <= x <= b["x0"]:
            return (b["x0"] - a["x1"]) < MIN_GUTTER
    return True


def _emptiest_middle(lines: Sequence[Dict[str, Any]], lo: float, hi: float) -> float:
    """Where in a band to put the line between two columns: the middle of the
    widest stretch that the fewest lines run through.

    A band is allowed a few lines running through it, so it can reach into
    the edge of a column where one or two long lines end. Its plain middle
    then falls inside those lines. A long line of a sidebar that sat level
    with a line of the main text was taken for running text and moved,
    whole, into the main column. The stretch nothing runs through is the
    real space between the columns.
    """
    counts: List[Tuple[float, int]] = []
    x = lo
    while x <= hi:
        counts.append((x, sum(1 for ln in lines if _crosses(ln, x))))
        x += 1.0
    least = min(count for _, count in counts)
    best: Optional[Tuple[float, float]] = None
    start = last = None
    for x, count in counts + [(hi + 1.0, least + 1)]:
        if count == least:
            start = x if start is None else start
            last = x
        elif start is not None:
            if best is None or last - start > best[1] - best[0]:
                best = (start, last)
            start = None
    if best is not None and best[1] - best[0] >= MIN_GUTTER - 2:
        return (best[0] + best[1]) / 2
    return (lo + hi) / 2


def _holds_two_columns(lines: Sequence[Dict[str, Any]], gx: float) -> bool:
    """Whether each side of ``gx`` carries a real share of the page: a tenth
    of its letters and five lines of its own."""
    left_chars = right_chars = left_lines = right_lines = total = 0
    starts: List[float] = []
    ends: List[float] = []
    for ln in lines:
        lc = sum(len(w["text"]) for w in ln["words"] if (w["x0"] + w["x1"]) / 2 < gx)
        rc = sum(len(w["text"]) for w in ln["words"] if (w["x0"] + w["x1"]) / 2 >= gx)
        total += lc + rc
        # A line that runs through the band is running text. It is no
        # sign of a column on either side. Counted as one, the few long
        # lines of a nearly empty last page made two columns out of a
        # centred heading and some short lines.
        if _crosses(ln, gx):
            continue
        left_chars += lc
        right_chars += rc
        left_lines += 1 if lc else 0
        right_lines += 1 if rc else 0
        if rc:
            right = [w for w in ln["words"] if (w["x0"] + w["x1"]) / 2 >= gx]
            starts.append(min(w["x0"] for w in right))
            ends.append(max(w["x1"] for w in right))
    if not total:
        return False
    # A column of text starts every line at the same place. Text that ends
    # at the right margin and starts somewhere different each time is pushed
    # there: the dates beside each job, the school beside each degree.
    # However many such lines a page has, they are the ends of the lines to
    # their left and not a column of their own. When most of what is on the
    # right is of that kind, the page is not two columns.
    if ends:
        edge = max(ends)
        pushed = [start for start, end in zip(starts, ends) if edge - end <= RIGHT_EDGE]
        if len(pushed) >= 3 and len(pushed) >= PUSHED_SHARE * len(ends) and max(pushed) - min(pushed) > RAGGED_START:
            return False
    return min(left_chars, right_chars) / total >= 0.10 and min(left_lines, right_lines) >= 5


def _find_gutter(lines: Sequence[Dict[str, Any]]) -> Optional[float]:
    """The x position of an empty band that separates two columns, if any.

    A band counts when almost no line runs through it and each side carries a
    real share of the page. That second test is what keeps a single column
    with right-aligned dates from being read as two columns.
    """
    if len(lines) < 6:
        return None
    x_min = min(ln["x0"] for ln in lines)
    x_max = max(ln["x1"] for ln in lines)
    width = x_max - x_min
    if width < 200:
        return None
    allowed = max(3, int(0.12 * len(lines)))

    runs: List[Tuple[float, float]] = []
    start = None
    x = x_min + 0.15 * width
    stop = x_min + 0.85 * width
    last_ok = None
    while x <= stop:
        crossing = sum(1 for ln in lines if _crosses(ln, x))
        if crossing <= allowed:
            if start is None:
                start = x
            last_ok = x
        elif start is not None:
            runs.append((start, last_ok))
            start = None
        x += 1.0
    if start is not None:
        runs.append((start, last_ok))

    for lo, hi in sorted(runs, key=lambda r: r[0] - r[1]):
        if hi - lo < MIN_GUTTER - 2:
            continue
        # The band must stand as a split between columns at its plain middle,
        # as it always had to, and also where the split is finally put. The
        # second test can only turn a page down, never let another one in.
        middle = (lo + hi) / 2
        if not _holds_two_columns(lines, middle):
            continue
        gx = _emptiest_middle(lines, lo, hi)
        if gx != middle and not _holds_two_columns(lines, gx):
            continue
        return gx
    return None


def _render_lines(lines: Sequence[Dict[str, Any]], mark_gaps: bool = False) -> str:
    """Lines to text, with a blank line wherever the page leaves a clear gap."""
    out: List[str] = []
    prev = None
    for line in lines:
        if "block" in line:
            if out and out[-1] != "":
                out.append("")
            out.extend(line["block"])
            out.append("")
            prev = None
            continue
        if prev is not None and (line["top"] - prev["bottom"]) > 0.9 * line["height"]:
            if out and out[-1] != "":
                out.append("")
        out.append(_line_text(line, mark_gaps))
        prev = line
    return "\n".join(out).strip("\n")


def layout_text(words: Sequence[Word], blocks: Sequence[Dict[str, Any]] = (), mark_gaps: bool = False) -> str:
    """Reading-order text for one page.

    ``blocks`` are pre-rendered regions (ruled tables) that take the place of
    the words inside them: ``{"top", "bottom", "x0", "x1", "block": [lines]}``.

    ``mark_gaps`` writes ``GAP_MARK`` where a line leaves a wide empty band
    between two words. It is for a text layer, whose word positions are
    exact; OCR boxes are not steady enough to measure a gap by.
    """
    lines = _group_lines(words)
    gutter = _find_gutter(lines)

    def with_blocks(flow: List[Dict[str, Any]], mine: Sequence[Dict[str, Any]]):
        merged = list(flow)
        for b in mine:
            merged.append({**b, "mid": (b["top"] + b["bottom"]) / 2, "height": 0})
        merged.sort(key=lambda ln: ln["mid"])
        return merged

    if gutter is None:
        return _render_lines(with_blocks(lines, blocks), mark_gaps)

    # Lines at the top that run across the gutter are a page-wide header.
    header: List[Dict[str, Any]] = []
    body_start = 0
    for i, line in enumerate(lines):
        if _crosses(line, gutter):
            header.append(line)
            body_start = i + 1
        else:
            break

    left: List[Word] = []
    right: List[Word] = []
    for line in lines[body_start:]:
        if _crosses(line, gutter):
            # Running text that pokes through the gutter stays in one piece.
            lc = sum(len(w["text"]) for w in line["words"] if (w["x0"] + w["x1"]) / 2 < gutter)
            rc = sum(len(w["text"]) for w in line["words"]) - lc
            (left if lc >= rc else right).extend(line["words"])
        else:
            for w in line["words"]:
                (left if (w["x0"] + w["x1"]) / 2 < gutter else right).append(w)

    left_blocks = [b for b in blocks if (b["x0"] + b["x1"]) / 2 < gutter]
    right_blocks = [b for b in blocks if (b["x0"] + b["x1"]) / 2 >= gutter]
    parts = [
        _render_lines(header, mark_gaps),
        _render_lines(with_blocks(_group_lines(left), left_blocks), mark_gaps),
        _render_lines(with_blocks(_group_lines(right), right_blocks), mark_gaps),
    ]
    return "\n\n".join(p for p in parts if p)


def _cells_from_words(table: Any, words: Sequence[Word]) -> List[List[str]]:
    """What ``table.extract()`` gives, read from words already taken from
    the page: each row a list of its cells, a cell's lines parted by a new
    line. pdfplumber reads a cell from the page's letters by its own rules,
    and so reads two lines as one wherever the page's words had to be read
    again from their baselines (:func:`_lines_kept_apart`). There the cells
    are built from those words."""
    def within(word: Word, box: Sequence[float]) -> bool:
        x, y = (word["x0"] + word["x1"]) / 2, (word["top"] + word["bottom"]) / 2
        return box[0] <= x <= box[2] and box[1] <= y <= box[3]

    rows: List[List[str]] = []
    for row in table.rows:
        cells: List[str] = []
        for box in row.cells:
            held = [word for word in words if box is not None and within(word, box)]
            cells.append("\n".join(_line_text(line) for line in _group_lines(held)))
        rows.append(cells)
    return rows


def _table_block(table: Any, words: Optional[Sequence[Word]] = None) -> Optional[Dict[str, Any]]:
    """A ruled table as rows of ``cell | cell``. Returns None for boxes and
    single-column frames, which read correctly as ordinary text. With
    ``words``, the cells are read from them and not from the page's letters."""
    rows = _cells_from_words(table, words) if words is not None else table.extract()
    rows = [[(c or "").strip() for c in row] for row in rows if row]
    if len(rows) < 1 or max((len(r) for r in rows), default=0) < 2:
        return None
    if sum(1 for r in rows for c in r if c) < 2:
        return None
    out: List[str] = []
    for row in rows:
        cells = [c for c in row if c]
        if not cells:
            continue
        if max(c.count("\n") for c in cells) <= 1:
            out.append(" | ".join(" ".join(c.split("\n")) for c in cells))
        else:
            # A cell holding a paragraph or a list: keep its lines, one cell
            # after another, so bullets stay bullets.
            for c in cells:
                out.extend(c.split("\n"))
    if not out:
        return None
    x0, top, x1, bottom = table.bbox
    return {"x0": x0, "x1": x1, "top": top, "bottom": bottom, "block": out}


def _in_box(word: Word, box: Sequence[float]) -> bool:
    x, y = (word["x0"] + word["x1"]) / 2, (word["top"] + word["bottom"]) / 2
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _table_rows(table: Any, words: Sequence[Word]) -> List[str]:
    """The words that stand in each row of a ruled table, a row to a string.
    Empty for a frame round a single word.

    A row's words are those in the cells that begin in it. They used to be
    those in the row's box, and the box of a row with a cell ruled over
    several rows (a label down the side, one period beside three jobs)
    reaches to the foot of that cell: the first such row then held the
    words of every row under it, and a table of jobs read as a frame round
    the page with all the jobs in one row."""
    held = [word for word in words if _in_box(word, table.bbox)]
    if len(held) < 2:
        return []
    rows: List[str] = []
    for row in getattr(table, "rows", None) or []:
        boxes = [box for box in getattr(row, "cells", None) or [] if box is not None]
        text = " ".join(word["text"] for word in held if any(_in_box(word, box) for box in boxes))
        if text:
            rows.append(text)
    return rows or [" ".join(word["text"] for word in held)]


def _table_cells(table: Any, words: Sequence[Word], others: Sequence[Any] = ()) -> Optional[Dict[str, Any]]:
    """A ruled table cell by cell (``ExtractedText.table_cells``): each
    cell in the row it begins in, with how many rows it is ruled over.
    None for a frame round a single word."""
    if sum(1 for word in words if _in_box(word, table.bbox)) < 2:
        return None
    lines = [row.bbox for row in getattr(table, "rows", None) or []]
    rows: List[List[Dict[str, Any]]] = []
    for row in getattr(table, "rows", None) or []:
        cells: List[Dict[str, Any]] = []
        for box in getattr(row, "cells", None) or []:
            if box is None:
                continue
            held = [word for word in words if _in_box(word, box)]
            text = " ".join(_line_text(line) for line in _group_lines(held)).strip()
            if text:
                # Ruled over every row that begins inside it.
                over = sum(1 for other in lines if box[1] - 1 <= other[1] < box[3] - 1)
                cells.append({"text": text, "rows": max(1, over)})
        rows.append(cells)
    if not any(rows):
        return None

    def inside(a: Sequence[float], b: Sequence[float]) -> bool:
        return a != b and b[0] - 1 <= a[0] and b[1] - 1 <= a[1] and a[2] <= b[2] + 1 and a[3] <= b[3] + 1

    nested = any(other is not table and (inside(table.bbox, other.bbox) or inside(other.bbox, table.bbox)) for other in others)
    return {"rows": rows, "unsure": nested}


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
# Two ways a PDF's letters come out as the wrong words, both seen on a real
# resume, and neither the candidate's doing:
#
# * A space character written into the middle of a word. It takes no room
#   on the page (the letters either side of it touch), so the eye reads
#   "responsible" and the text says "resp onsible".
# * Letters spaced out for show. A name set as "J A N E   D O E" comes out
#   as seven one-letter words.
#
# Both are put right only where a second reader of the same page (pdfium,
# which works from the same file by other rules) has the joined word. Two
# readers that agree are not guessing; where they differ the words are left
# as they were read.
#
# Pieces whose letters are closer than this share of their height touch.
NO_ROOM = 0.03
# A run of at least this many one-letter words may be spaced-out letters.
SPACED_RUN = 4
# A gap this many times the usual one in such a run parts two words.
_WIDER = 1.6
_WORD_RE = re.compile(r"[^\W_]+")


# pdfium may be used by one thread at a time, and what is opened in it must
# be closed in order: the text of a page, then the page, then the file. Left
# open, a page is closed later by Python's own tidying, on whatever thread
# that runs, after its file is gone. That was harmless while pdfium was asked
# about one page in a thousand. Asked about every page of every PDF, and from
# two reads of one file at the same moment, it brought the whole program
# down, or left pdfium unable to open the next file: found on the first paid
# trial of reading a file twice, and then made to happen at will with two
# threads and a made-up file. Every use of pdfium here goes through this lock,
# and whatever else uses pdfium in the same program should take it too.
PDFIUM_LOCK = threading.Lock()


def _other_readers_text(path: Path) -> List[str]:
    """The text pdfium reads on each page. Raises what pdfium raises."""
    import pypdfium2

    texts: List[str] = []
    with PDFIUM_LOCK:
        pdf = pypdfium2.PdfDocument(str(path))
        try:
            for index in range(len(pdf)):
                page = pdf[index]
                try:
                    textpage = page.get_textpage()
                    try:
                        texts.append(textpage.get_text_bounded())
                    finally:
                        textpage.close()
                finally:
                    page.close()
        finally:
            pdf.close()
    return texts


def _other_readers_words(path: Path) -> List[Set[str]]:
    """The words pdfium reads on each page, in small letters. Empty when it
    cannot read the file: nothing is then joined."""
    try:
        return [set(_WORD_RE.findall(text.lower())) for text in _other_readers_text(path)]
    except Exception as exc:  # noqa: BLE001 - a second opinion we can do without
        logger.warning("pdfium could not read the page text (%s); words are left as read", type(exc).__name__)
        return []


def _same_line(a: Word, b: Word) -> bool:
    return abs((a["top"] + a["bottom"]) / 2 - (b["top"] + b["bottom"]) / 2) <= 0.5 * max(a["bottom"] - a["top"], b["bottom"] - b["top"])


def _joined(parts: Sequence[Word]) -> Word:
    return {**parts[0], "text": "".join(w["text"] for w in parts), "x1": parts[-1]["x1"],
            "top": min(w["top"] for w in parts), "bottom": max(w["bottom"] for w in parts)}


def _touches(a: Word, b: Word) -> bool:
    """Is ``b`` written straight after ``a``, with no room between them?"""
    if not _same_line(a, b):
        return False
    height = max(a["bottom"] - a["top"], b["bottom"] - b["top"])
    return -0.3 * height < b["x0"] - a["x1"] < NO_ROOM * height


def _join_touching(words: Sequence[Word], known: Set[str]) -> List[Word]:
    """Join pieces of a word that a space with no room cut apart, where the
    other reader has the whole word."""
    def one_word(parts: Sequence[Word]) -> bool:
        """Do these touching pieces make one word that the other reader
        has? The word runs from the last letters of the first piece to the
        first letters of the last, through every piece between."""
        head, tail = _WORD_RE.findall(parts[0]["text"]), _WORD_RE.findall(parts[-1]["text"])
        if not head or not tail or not parts[0]["text"].endswith(head[-1]) or not parts[-1]["text"].startswith(tail[0]):
            return False
        middle = [w["text"] for w in parts[1:-1]]
        if any(_WORD_RE.fullmatch(text) is None for text in middle):
            return False
        return (head[-1] + "".join(middle) + tail[0]).lower() in known

    out: List[Word] = []
    at = 0
    while at < len(words):
        # Every piece that touches the one before it. A word may be cut in
        # three, and its first two pieces need not be a word themselves, so
        # the longest stretch that makes a word is taken first.
        stop = at + 1
        while stop < len(words) and _touches(words[stop - 1], words[stop]):
            stop += 1
        while at < stop:
            end = next((end for end in range(stop, at + 1, -1) if one_word(words[at:end])), at + 1)
            out.append(_joined(words[at:end]) if end > at + 1 else words[at])
            at = end
    return out


def _join_spaced_letters(words: Sequence[Word], known: Set[str]) -> List[Word]:
    """Put back together words whose letters are spaced out for show.

    A run of SPACED_RUN or more one-letter words on one line, evenly spaced,
    is parted where a gap is clearly wider than the usual one, which is where
    the page puts the space between a first name and a surname. A part is
    made a word only when the other reader has that word.
    """
    out: List[Word] = []
    run: List[Word] = []

    def close() -> None:
        if len(run) >= SPACED_RUN:
            gaps = [b["x0"] - a["x1"] for a, b in zip(run, run[1:])]
            usual = sorted(gaps)[len(gaps) // 2]
            height = max(w["bottom"] - w["top"] for w in run)
            # Letters a line-height apart are a table or a list, not a word.
            if 0 < usual <= 1.2 * height:
                parts: List[List[Word]] = [[run[0]]]
                for gap, word in zip(gaps, run[1:]):
                    if gap > _WIDER * usual:
                        parts.append([word])
                    else:
                        parts[-1].append(word)
                for part in parts:
                    whole = "".join(w["text"] for w in part)
                    if len(part) > 1 and whole.lower() in known:
                        out.append(_joined(part))
                    else:
                        out.extend(part)
                run.clear()
                return
        out.extend(run)
        run.clear()

    for word in words:
        letter = len(word.get("text", "")) == 1 and word["text"].isalpha()
        if letter and (not run or (_same_line(run[-1], word) and word["x0"] >= run[-1]["x1"])):
            run.append(word)
            continue
        close()
        if letter:
            run.append(word)
        else:
            out.append(word)
    close()
    return out


def _mend_words(words: List[Word], known: Callable[[], Set[str]]) -> List[Word]:
    """The words of a page with cut words joined and spaced-out letters put
    together. The other reader is asked only when there is something to ask
    about, which on most pages there is not."""
    ordered = [word for line in _group_lines(words) for word in line["words"]]
    cut = any(_touches(a, b) and a["text"][-1:].isalnum() and b["text"][:1].isalnum() for a, b in zip(ordered, ordered[1:]))
    run = longest = 0
    for a in ordered:
        run = run + 1 if len(a["text"]) == 1 and a["text"].isalpha() else 0
        longest = max(longest, run)
    if not cut and longest < SPACED_RUN:
        return words
    have = known()
    if not have:
        return words
    return _join_spaced_letters(_join_touching(ordered, have), have)


# A third way, seen on a real resume: two lines read as one, their letters
# shuffled together from left to right. A letter's box is taken from its
# font, and some fonts (a bold face, mostly) claim far more room above the
# letter than it uses. Such a line's box reaches up into the line over it,
# the two are taken for one line, and "Team Lead" under "Leeds" comes out as
# "TLeeeadms Lead". The line a letter stands on is not in doubt: the file
# gives its baseline. A letter whose baseline does not even run through its
# own box has a box that cannot be believed. A page with such letters is
# read a second time with their boxes drawn from the baseline, and that
# reading is kept when it holds fewer words the other reader does not have.
# On a page where the two readings agree with pdfium equally well, nothing
# changes; on a page whose boxes are sound, nothing is even asked.
#
# A box drawn from the baseline: this share of the letter's size above it
# and this share below, which is where a Latin letter's ink is. The size is
# that of the page's sound letters when the unsound box is taller than they
# are, since a box that is wrong in place is wrong in height too.
_ABOVE_BASELINE, _BELOW_BASELINE = 0.8, 0.2
_TALLER = 1.25
# Words this short are in any reader by chance.
_TELLING_LETTERS = 4


def _chars_from_baselines(page: Any) -> Optional[List[Dict[str, Any]]]:
    """The page's letters, those whose box the baseline does not run through
    given a box drawn from it. None when every box is sound, or on a page
    that is turned or cut out of a larger one, where the baseline the file
    gives is not measured the way the boxes are."""
    if getattr(page, "rotation", 0) or tuple(getattr(page, "bbox", (0, 0))[:2]) != (0, 0):
        return None
    height = float(page.height)
    bases: List[Optional[float]] = []
    sound: List[float] = []
    for char in page.chars:
        matrix = char.get("matrix")
        tall = char["bottom"] - char["top"]
        # A space is a letter here: left where its box puts it while the
        # words either side of it move, it parts nothing and they run together.
        if not matrix or tall <= 0 or not char.get("upright", True):
            bases.append(None)
            continue
        base = height - float(matrix[5])
        if char["top"] - 1 <= base <= char["bottom"] + 1:
            sound.append(tall)
            bases.append(None)
        else:
            bases.append(base)
    if not any(base is not None for base in bases):
        return None
    usual = statistics.median(sound) if sound else None
    moved: List[Dict[str, Any]] = []
    for char, base in zip(page.chars, bases):
        if base is None:
            moved.append(char)
            continue
        tall = char["bottom"] - char["top"]
        size = min(tall, _TALLER * usual) if usual else tall
        top = base - _ABOVE_BASELINE * size
        moved.append({**char, "top": top, "bottom": base + _BELOW_BASELINE * size,
                      "doctop": char.get("doctop", char["top"]) - char["top"] + top})
    return moved


def _unknown_words(words: Sequence[Word], known: Set[str]) -> int:
    """How many words of some length the other reader does not have."""
    return sum(1 for word in words for piece in _WORD_RE.findall(str(word.get("text", "")).lower())
               if len(piece) >= _TELLING_LETTERS and not piece.isdigit() and piece not in known)


def _lines_kept_apart(page: Any, words: List[Word], known: Callable[[], Set[str]]) -> List[Word]:
    """The words of a page, read again from the letters' baselines when that
    takes apart lines that were run together."""
    try:
        moved = _chars_from_baselines(page)
        if moved is None:
            return words
        have = known()
        before = _unknown_words(words, have) if have else 0
        if not before:
            return words
        from pdfplumber.utils import extract_words

        again = extract_words(moved, x_tolerance=3, y_tolerance=3)
        return again if _unknown_words(again, have) < before else words
    except Exception as exc:  # noqa: BLE001 - the first reading is still a reading
        logger.warning("Could not read the page again from its baselines (%s); words are left as read", type(exc).__name__)
        return words


# Whatever the cause, a line that holds words the second reader does not
# have is not passed on as sound. Scrambled lines are made of real letters,
# so no test of the text alone finds them (the tests other tools use look
# for broken characters, and these have none); two readers that work by
# different rules disagreeing does. One word may differ for a small reason
# (a hyphen, a ligature), so it takes two, or one long word on a line that
# holds little else.
UNSURE_WORDS = 2
UNSURE_LONG_WORD = 6
UNSURE_FEW_WORDS = 2
# The outer share of a page's height that a running header or footer
# stands in.
PAGE_BAND = 0.07
# The last gate is the plainest. A page's text is the page's letters, however
# its lines and columns were made out, so the text handed on must hold as
# many letters and digits as the second reader finds on the page. Fewer, and
# part of the page was lost before anything read it (a table's last row,
# once). More, and part was written twice (tables found one inside another,
# each written out, gave the reader a quarter of a real resume twice over).
# Either way the page is named, with both counts, and whoever shows the
# result can say that this page must be compared by eye. A page may differ
# by a few letters for small reasons (a bullet read as a letter), so it
# takes PAGE_LETTERS of them and PAGE_SHARE of the page.
PAGE_LETTERS = 40
PAGE_SHARE = 0.03


def _letters(text: str) -> int:
    return sum(1 for ch in text if ch.isalnum())


def _other_readers_letters(path: Path) -> List[int]:
    """How many letters and digits pdfium reads on each page. Empty when it
    cannot read the file: nothing is then compared."""
    try:
        return [_letters(text) for text in _other_readers_text(path)]
    except Exception as exc:  # noqa: BLE001 - a second opinion we can do without
        logger.warning("pdfium could not read the page text (%s); pages are not compared", type(exc).__name__)
        return []


def _outermost(tables: Sequence[Any]) -> List[Any]:
    """The tables that stand inside no other. A table found within a cell of
    another is part of that cell, and is written out with it; written out
    again on its own account, its text is in the result twice."""
    def inside(inner: Any, outer: Any) -> bool:
        a, b = inner.bbox, outer.bbox
        return inner is not outer and a != b and b[0] - 1 <= a[0] and b[1] - 1 <= a[1] and a[2] <= b[2] + 1 and a[3] <= b[3] + 1

    kept: List[Any] = []
    for table in tables:
        if any(inside(table, other) for other in tables):
            continue
        if any(table.bbox == other.bbox for other in kept):
            continue        # the same table, found twice
        kept.append(table)
    return kept


def _unsure_lines(text: str, known: Set[str]) -> List[str]:
    """The lines of a page's text that the second reader does not bear out."""
    if not known:
        return []
    found = []
    for line in text.split("\n"):
        words = [piece for piece in _WORD_RE.findall(line.lower()) if len(piece) >= _TELLING_LETTERS and not piece.isdigit()]
        unknown = [piece for piece in words if piece not in known]
        if len(unknown) >= UNSURE_WORDS or (unknown and len(words) <= UNSURE_FEW_WORDS and len(unknown[0]) >= UNSURE_LONG_WORD):
            found.append(line.strip())
    return found


def _line_facts(page: Any, words: Sequence[Word], number: int, sound: bool) -> List[Dict[str, Any]]:
    """Each line of a page with the size and weight of its letters and where
    on the page it stands. On a page whose letters' boxes could not be
    believed (``sound`` is false) the size is still the font's, but which
    letters a line holds is not known from their boxes, and no size is given."""
    facts: List[Dict[str, Any]] = []
    height = float(page.height) or 1.0
    chars = [c for c in page.chars if str(c.get("text", "")).strip()] if sound else []
    for line in _group_lines(words):
        text = " ".join(w["text"] for w in line["words"])
        if not text.strip():
            continue
        fact: Dict[str, Any] = {"text": text, "page": number + 1}
        mid = (line["top"] + line["bottom"]) / 2
        if mid <= PAGE_BAND * height:
            fact["band"] = "top"
        elif mid >= (1 - PAGE_BAND) * height:
            fact["band"] = "bottom"
        mine = [c for c in chars if line["top"] - 1 <= (c["top"] + c["bottom"]) / 2 <= line["bottom"] + 1
                and line["x0"] - 1 <= c["x0"] <= line["x1"] + 1]
        if mine:
            sizes = [round(float(c.get("size") or 0) * 2) / 2 for c in mine]
            fact["size"] = max(set(sizes), key=sizes.count)
            fact["bold"] = sum("bold" in str(c.get("fontname", "")).lower() for c in mine) > 0.6 * len(mine)
        letters = [ch for ch in text if ch.isalpha()]
        fact["upper"] = bool(letters) and all(ch.isupper() for ch in letters)
        facts.append(fact)
    return facts


def _pdf_pages(path: Path, tables: Optional[List[List[str]]] = None, more: Optional[Dict[str, List[Any]]] = None) -> List[str]:
    """Text-layer text per page, in reading order ('' for image-only pages).
    ``tables``, when given, is filled with the ruled tables found: each as
    the text of its rows. ``more``, when given, is filled with "unsure" (the
    lines the second reader does not bear out) and "lines" (what the file
    says about each line)."""
    import pdfplumber

    pages: List[str] = []
    others: List[List[Set[str]]] = []
    letters: List[List[int]] = []

    def other_reader(index: int) -> Set[str]:
        if not others:
            others.append(_other_readers_words(path))
        return others[0][index] if index < len(others[0]) else set()

    with pdfplumber.open(str(path)) as pdf:
        for number, page in enumerate(pdf.pages):
            try:
                first = page.extract_words(x_tolerance=3, y_tolerance=3)
                words = _lines_kept_apart(page, first, lambda number=number: other_reader(number))
                # Read again from the baselines: a table's cells must then be
                # read from these words too, or they are scrambled as before.
                again = words is not first
                words = _mend_words(words, lambda number=number: other_reader(number))
            except Exception as exc:  # a damaged page should not sink the file
                logger.warning("pdf page text failed: %s", exc)
                pages.append("")
                continue
            if more is not None:
                try:
                    more.setdefault("lines", []).extend(_line_facts(page, words, number, sound=not again))
                except Exception as exc:  # noqa: BLE001 - the text is read; only what is known about its lines is lost
                    logger.warning("Could not note the size and place of a page's lines: %s", type(exc).__name__)
            blocks: List[Dict[str, Any]] = []
            try:
                found = page.find_tables()
                for table in found:
                    if tables is not None:
                        rows = _table_rows(table, words)
                        if rows:
                            tables.append(rows)
                    if more is not None:
                        cells = _table_cells(table, words, found)
                        if cells:
                            more.setdefault("table_cells", []).append(cells)
                for table in _outermost(found):
                    block = _table_block(table, words if again else None)
                    if block:
                        blocks.append(block)
            except Exception as exc:
                logger.warning("pdf table detection failed: %s", exc)
            if blocks:
                def inside(w: Word) -> bool:
                    cx, cy = (w["x0"] + w["x1"]) / 2, (w["top"] + w["bottom"]) / 2
                    return any(b["x0"] <= cx <= b["x1"] and b["top"] <= cy <= b["bottom"]
                               for b in blocks)
                words = [w for w in words if not inside(w)]
            text = layout_text(words, blocks, mark_gaps=True)
            pages.append(text)
            if more is not None and len(text) >= MIN_PAGE_CHARS:
                tidy = normalize_text(text)     # as it is handed on: a bullet the file could not name is a bullet, not letters
                more.setdefault("unsure", []).extend(_unsure_lines(tidy, other_reader(number)))
                if not letters:
                    letters.append(_other_readers_letters(path))
                theirs = letters[0][number] if number < len(letters[0]) else 0
                ours = _letters(tidy)
                if theirs and abs(ours - theirs) > max(PAGE_LETTERS, PAGE_SHARE * theirs):
                    more.setdefault("pages", []).append({"page": number + 1, "read": ours, "in_the_file": theirs})
    return pages


def _pdf_text_fallback(path: Path) -> List[str]:
    import pypdf

    reader = pypdf.PdfReader(str(path))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            raise UnreadableFileError("This PDF is password protected.")
    return [(page.extract_text() or "") for page in reader.pages]


def _read_pdf(path: Path, require_ocr: bool = True) -> ExtractedText:
    tables: List[List[str]] = []
    more: Dict[str, List[Any]] = {}
    read = _read_pdf_text(path, require_ocr, tables, more)
    read.tables = tables
    read.table_cells = list(more.get("table_cells") or [])
    read.unsure_lines = list(dict.fromkeys(more.get("unsure") or []))
    read.line_facts = list(more.get("lines") or [])
    read.pages_differ = list(more.get("pages") or [])
    return read


def _read_pdf_text(path: Path, require_ocr: bool, tables: List[List[str]], more: Dict[str, List[Any]]) -> ExtractedText:
    notes: List[str] = []
    try:
        pages = _pdf_pages(path, tables, more)
    except Exception as exc:
        logger.warning("pdfplumber failed (%s); trying pypdf", type(exc).__name__)
        notes.append("layout reader failed; used the plain reader")
        try:
            pages = _pdf_text_fallback(path)
        except UnreadableFileError:
            raise
        except Exception:
            raise UnreadableFileError("This PDF could not be opened. It may be damaged or password protected.")

    pages = [normalize_text(p) for p in pages]
    blank = [i for i, p in enumerate(pages) if len(p) < MIN_PAGE_CHARS]
    if not blank:
        return ExtractedText("\n\n".join(pages), "pdf-text", notes, pages=pages)

    # Pages without a text layer are pictures of text.
    todo = blank[:MAX_OCR_PAGES]
    if len(blank) > len(todo):
        notes.append(f"only the first {MAX_OCR_PAGES} scanned pages were read")
    page_notes = list(notes)
    all_pictures = len(blank) == len(pages)

    if not ocr_available():
        if not require_ocr:
            # The caller has another reader for the picture pages. They are
            # left empty here; it reads them or reports that nobody could.
            return ExtractedText(
                "\n\n".join(p for p in pages if p), "pdf-ocr" if all_pictures else "pdf-mixed",
                notes, pages=pages, picture_pages=todo, ocr_ran=False, page_notes=page_notes,
            )
        if all_pictures:
            _require_ocr()
        notes.append(SCANS_SKIPPED_NOTE)
        return ExtractedText("\n\n".join(p for p in pages if p), "pdf-text", notes, pages=pages)

    images = render_pdf_pages(path, todo, OCR_DPI)
    for index, image in zip(todo, images):
        pages[index] = _ocr_image(image, dpi=OCR_DPI)
    method = "pdf-ocr" if all_pictures else "pdf-mixed"
    notes.append(f"{len(todo)} page(s) read with OCR")
    return ExtractedText(
        "\n\n".join(p for p in pages if p), method, notes,
        pages=pages, picture_pages=todo, page_notes=page_notes, readers=["ocr"],
    )


def render_pdf_pages(path: Path, indexes: Sequence[int], dpi: int) -> List[Any]:
    """The given pages as grayscale pictures."""
    import pypdfium2

    images = []
    with PDFIUM_LOCK:
        pdf = pypdfium2.PdfDocument(str(path))
        try:
            for i in indexes:
                page = pdf[i]
                try:
                    images.append(page.render(scale=dpi / 72, grayscale=True).to_pil())
                finally:
                    page.close()
        finally:
            pdf.close()
    return images


# ---------------------------------------------------------------------------
# OCR
# ---------------------------------------------------------------------------
_OCR_LOCK = threading.Lock()
_WINDOWS_TESSERACT =r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def tesseract_path() -> Optional[str]:
    cmd = os.environ.get("TESSERACT_CMD") or shutil.which("tesseract")
    if not cmd and os.name == "nt" and os.path.exists(_WINDOWS_TESSERACT):
        cmd = _WINDOWS_TESSERACT
    return cmd


def ocr_available() -> bool:
    if not tesseract_path():
        return False
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False
    return True


def _require_ocr() -> None:
    if not ocr_available():
        raise OcrUnavailableError(
            "This file is a scan or a photo, and text recognition (OCR) is not "
            "installed on this server. Upload a PDF or Word file with selectable text."
        )


def _prepare_image(image: Any) -> Any:
    from PIL import ImageOps

    image = ImageOps.exif_transpose(image)
    if image.mode not in ("L", "RGB"):
        image = image.convert("RGB")
    image = image.convert("L")
    longest = max(image.size)
    if longest > MAX_IMAGE_SIDE:
        ratio = MAX_IMAGE_SIDE / longest
        image = image.resize((int(image.width * ratio), int(image.height * ratio)))
    elif longest < 1800:
        # Small screenshots: tesseract wants capital letters around 30px tall.
        ratio = min(3.0, 2400 / longest)
        image = image.resize((int(image.width * ratio), int(image.height * ratio)))
    return ImageOps.autocontrast(image)


def _ocr_words(image: Any) -> Tuple[List[Word], Dict[Tuple[int, int, int], List[Word]]]:
    import pytesseract

    pytesseract.pytesseract.tesseract_cmd = tesseract_path()
    # tesseract starts one thread per core unless told otherwise. On a server
    # shared with other software a scan must not take every core, so it gets
    # one (OCR_THREADS to change), and one page is read at a time per worker.
    os.environ.setdefault("OMP_THREAD_LIMIT", os.environ.get("OCR_THREADS", "1"))
    with _OCR_LOCK:
        data = pytesseract.image_to_data(image, config="--psm 3", output_type=pytesseract.Output.DICT)
    words: List[Word] = []
    by_line: Dict[Tuple[int, int, int], List[Word]] = {}
    for i, raw in enumerate(data["text"]):
        text = (raw or "").strip()
        if not text:
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        if conf < 0:
            continue
        left, top = data["left"][i], data["top"][i]
        w = {"x0": float(left), "x1": float(left + data["width"][i]),
             "top": float(top), "bottom": float(top + data["height"][i]), "text": text, "conf": conf}
        words.append(w)
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        by_line.setdefault(key, []).append(w)
    return words, by_line


def _skew(by_line: Dict[Tuple[int, int, int], List[Word]], width: float) -> float:
    """Slope of the text lines (rise per pixel), from the lines tesseract found."""
    slopes = []
    for ws in by_line.values():
        if len(ws) < 5:
            continue
        xs = [(w["x0"] + w["x1"]) / 2 for w in ws]
        if max(xs) - min(xs) < 0.25 * width:
            continue
        ys = [w["bottom"] for w in ws]
        mx, my = statistics.fmean(xs), statistics.fmean(ys)
        den = sum((x - mx) ** 2 for x in xs)
        if den:
            slopes.append(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den)
    return statistics.median(slopes) if len(slopes) >= 3 else 0.0


def _ink(image: Any) -> Any:
    """The page's ink as white on black, at a small working size. Ink is what
    is darker than the paper around it, so a shadow or a table is not ink."""
    from PIL import Image, ImageChops, ImageFilter

    small = image.resize((TILT_WIDTH, max(1, round(image.height * TILT_WIDTH / image.width))), Image.BILINEAR)
    around = small.filter(ImageFilter.GaussianBlur(12))
    return ImageChops.subtract(around, small).point(lambda v: 255 if v > 40 else 0)


def _tilt(image: Any) -> float:
    """How far the lines of text are from level, as the angle in degrees to
    turn the picture by. 0.0 for a level page.

    The ink is turned through the range and added up row by row. Lines of
    text give the sharpest peaks and troughs when they lie flat.
    """
    from PIL import Image, ImageStat

    if min(image.size) < 64:
        return 0.0
    ink = _ink(image)

    def score(angle: float) -> float:
        turned = ink.rotate(angle, resample=Image.BILINEAR, fillcolor=0)
        return ImageStat.Stat(turned.resize((1, turned.height), Image.BOX)).var[0]

    level = score(0.0)
    best, best_score = 0.0, level
    steps = int(round(NEAR_TILT / TILT_STEP))
    for n in range(-steps, steps + 1):
        s = score(n * TILT_STEP)
        if s > best_score:
            best, best_score = n * TILT_STEP, s
    far, far_score = None, best_score
    for sign in (-1, 1):
        for n in range(1, int(round(MAX_TILT - NEAR_TILT)) + 1):
            s = score(sign * (NEAR_TILT + n))
            if s > far_score:
                far, far_score = sign * (NEAR_TILT + n), s
    if far is not None and far_score >= FAR_TILT_MARGIN * level and far_score >= FAR_OVER_NEAR * best_score:
        best, best_score = far, far_score
        for n in range(-3, 4):
            angle = far + n * TILT_STEP
            if abs(angle) <= MAX_TILT:
                s = score(angle)
                if s > best_score:
                    best, best_score = angle, s
    if abs(best) >= MAX_TILT or best_score < TILT_MARGIN * level:
        return 0.0
    return best


def _paper(image: Any) -> Any:
    """How bright the paper is around each point of the page, at an eighth of
    the size: the brightest thing nearby, smoothed."""
    from PIL import Image, ImageFilter

    small = image.resize((max(1, image.width // 8), max(1, image.height // 8)), Image.BILINEAR)
    return small.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(6))


def _light_is_uneven(paper: Any) -> bool:
    counts = paper.histogram()
    total = sum(counts)

    def level_at(share: float) -> int:
        seen = 0
        for value, count in enumerate(counts):
            seen += count
            if seen >= share * total:
                return value
        return 255

    return level_at(0.95) - level_at(0.05) > UNEVEN_LIGHT


def _set_right(image: Any) -> Optional[Any]:
    """A photograph made easier for tesseract: its light evened out and its
    lines of text turned level. None for a page that is level and evenly lit
    already, which is every clean scan and screenshot.

    Only the copy OCR reads is changed. No word is touched, and the picture a
    hosted model is sent (image_reading.py) is the one that was uploaded.
    """
    from PIL import Image, ImageChops, ImageOps, ImageStat

    paper = _paper(image)
    uneven = _light_is_uneven(paper)
    angle = _tilt(image)
    if abs(angle) < WORTH_TURNING:
        angle = 0.0
    if not uneven and not angle:
        return None
    fill = 255
    if uneven:
        # Each point against the paper around it: a shadow, a dim corner and
        # the desk the page lies on all come out white.
        image = ImageChops.invert(ImageChops.subtract(paper.resize(image.size, Image.BILINEAR), image))
    else:
        edge = image.crop((0, 0, image.width, max(1, image.height // 40)))
        fill = int(ImageStat.Stat(edge).median[0])
    if angle:
        # The canvas grows to hold the turned page, so nothing at its edge is lost.
        image = image.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=fill)
    return ImageOps.autocontrast(image)


def _sure_words(words: Sequence[Word]) -> int:
    return sum(1 for w in words if w.get("conf", 0.0) >= SURE_WORD)


def _ocr_image(image: Any, dpi: Optional[int] = None) -> str:
    _require_ocr()
    image = _prepare_image(image)
    words, by_line = _ocr_words(image)
    # A photograph is read a second time set right, and that reading is kept
    # only when it is clearly the fuller one. The first reading is how every
    # picture was read before, so a picture tesseract already read well comes
    # out exactly as it did.
    again = _set_right(image)
    if again is not None:
        words_again, by_line_again = _ocr_words(again)
        if _sure_words(words_again) > CLEARLY_MORE * _sure_words(words):
            image, words, by_line = again, words_again, by_line_again
    if not words:
        return ""
    slope = _skew(by_line, image.width)
    # Work in points so the layout thresholds mean the same as for a PDF.
    scale = (72.0 / dpi) if dpi else (612.0 / image.width)
    cx = image.width / 2
    for w in words:
        shift = slope * ((w["x0"] + w["x1"]) / 2 - cx)
        w["top"] = (w["top"] - shift) * scale
        w["bottom"] = (w["bottom"] - shift) * scale
        w["x0"] *= scale
        w["x1"] *= scale
    return normalize_text(layout_text(words))


def _read_image(path: Path, require_ocr: bool = True) -> ExtractedText:
    have_ocr = ocr_available()
    if require_ocr:
        _require_ocr()
    from PIL import Image

    try:
        with Image.open(str(path)) as image:
            image.load()
            text = _ocr_image(image) if have_ocr else ""
    except UnreadableFileError:
        raise
    except Exception:
        raise UnreadableFileError("This image could not be opened.")
    if not have_ocr:
        return ExtractedText("", "image-ocr", [], pages=[""], picture_pages=[0], ocr_ran=False)
    return ExtractedText(text, "image-ocr", ["read with OCR"], pages=[text], picture_pages=[0], readers=["ocr"])


# ---------------------------------------------------------------------------
# Word .docx
# ---------------------------------------------------------------------------
# A table in a Word file was read one cell to a line, in the order the file
# holds them. For a table that lays the page out (a sidebar beside the main
# text, a job with its bullets in a cell) that is the right order and it is
# kept. For a grid of short things it is the wrong shape: "Python | 6" and
# "Excel | 3" came out as four lines, a skill and a figure with nothing to
# say which belongs to which, and on a real resume a third of such a table's
# skills, and every figure in it, were then left out with nothing to say so.
# A grid's rows are written ``cell | cell``, as a ruled table in a PDF is
# (:func:`_table_block`).
#
# A row of a grid: two or more cells with text, each no more than GRID_LINES
# paragraphs and GRID_WORDS words. A table is a grid when it holds no table
# inside it and has GRID_ROWS such rows, so a one-row table that sets a name
# beside an address, or a heading beside a paragraph, reads as it always has.
GRID_ROWS = 3
GRID_LINES = 2
GRID_WORDS = 10
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_DOCX_PARTS = (re.compile(r"word/header[0-9]*.xml"), re.compile(r"word/document.xml"), re.compile(r"word/footer[0-9]*.xml"))


def _docx_cell_lines(cell: Any) -> List[str]:
    """The paragraphs of one table cell that hold text, each on one line."""
    lines: List[str] = []
    for paragraph in cell.iter(_W + "p"):
        parts = [(node.text or "") if node.tag == _W + "t" else " "
                 for node in paragraph.iter() if node.tag in (_W + "t", _W + "tab", _W + "br", _W + "cr")]
        line = " ".join("".join(parts).split())
        if line:
            lines.append(line)
    return lines


def _docx_grid_rows(table: Any) -> Dict[int, str]:
    """The rows of a table that are rows of a grid, each as ``cell | cell``,
    by the row's own element. Empty when the table is not a grid."""
    if any(inner is not table for inner in table.iter(_W + "tbl")):
        return {}
    rows: Dict[int, str] = {}
    for row in table.iter(_W + "tr"):
        cells = [lines for lines in (_docx_cell_lines(cell) for cell in row.iter(_W + "tc")) if lines]
        if len(cells) >= 2 and all(len(lines) <= GRID_LINES and len(" ".join(lines).split()) <= GRID_WORDS for lines in cells):
            rows[id(row)] = GAP_MARK.join(" ".join(lines) for lines in cells)
    return rows if len(rows) >= GRID_ROWS else {}


def _docx_part_text(xml: bytes) -> str:
    """The text of one part of a Word file: every paragraph in the order the
    file holds them, each after a blank line, a tab as a tab and a line break
    as a new line, which is what ``docx2txt`` gave. A row of a grid is one
    line."""
    import xml.etree.ElementTree as ET

    out: List[str] = []

    def walk(node: Any, grid: Dict[int, str]) -> None:
        tag = node.tag
        if tag == _W + "tbl":
            grid = _docx_grid_rows(node)
        elif tag == _W + "tr" and id(node) in grid:
            out.append("\n\n" + grid[id(node)])
            return
        elif tag == _W + "t":
            out.append(node.text or "")
        elif tag == _W + "tab":
            out.append("\t")
        elif tag in (_W + "br", _W + "cr"):
            out.append("\n")
        elif tag == _W + "p":
            out.append("\n\n")
        for child in node:
            walk(child, grid)

    walk(ET.fromstring(xml), {})
    return "".join(out)


def _docx_text(path: Path) -> str:
    """A Word file's headers, then its body, then its footers."""
    with zipfile.ZipFile(str(path)) as archive:
        names = archive.namelist()
        archive.getinfo("word/document.xml")    # not a Word file without one
        return "".join(_docx_part_text(archive.read(name)) for part in _DOCX_PARTS for name in names if part.match(name)).strip()


def _docx_tables(path: Path) -> List[List[str]]:
    """Every table of a Word file's body, each as the text of its rows. A
    table inside a cell is a table of its own; its text is also part of the
    row that holds it."""
    import xml.etree.ElementTree as ET

    tables: List[List[str]] = []
    with zipfile.ZipFile(str(path)) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    for table in root.iter(_W + "tbl"):
        rows = [" ".join(line for cell in row.iter(_W + "tc") for line in _docx_cell_lines(cell))
                for row in table.findall(_W + "tr")]
        rows = [row for row in rows if row]
        if rows:
            tables.append(rows)
    return tables


def _docx_table_cells(path: Path) -> List[Dict[str, Any]]:
    """Every table of a Word file's body cell by cell
    (``ExtractedText.table_cells``). A cell merged down is written in the
    file once, in its first row, with an empty cell marked as its
    continuation in each row under it; it is given the rows it covers, and
    the table is marked unsure, as is a table that holds another or stands
    in one."""
    import xml.etree.ElementTree as ET

    out: List[Dict[str, Any]] = []
    with zipfile.ZipFile(str(path)) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    inner = {id(table) for outer in root.iter(_W + "tbl") for table in outer.iter(_W + "tbl") if table is not outer}
    for table in root.iter(_W + "tbl"):
        rows: List[List[Dict[str, Any]]] = []
        open_cells: Dict[int, Dict[str, Any]] = {}      # by column: the cell merged down that is still running
        merged = False
        for row in table.findall(_W + "tr"):
            cells: List[Dict[str, Any]] = []
            column = 0
            for cell in row.findall(_W + "tc"):
                props = cell.find(_W + "tcPr")
                span = props.find(_W + "gridSpan") if props is not None else None
                down = props.find(_W + "vMerge") if props is not None else None
                wide = int(span.get(_W + "val") or 1) if span is not None and (span.get(_W + "val") or "").isdigit() else 1
                if down is not None and (down.get(_W + "val") or "continue") != "restart":
                    merged = True
                    if column in open_cells:
                        open_cells[column]["rows"] += 1
                else:
                    open_cells.pop(column, None)
                    text = " ".join(_docx_cell_lines(cell))
                    entry = {"text": text, "rows": 1}
                    if down is not None:
                        merged = True
                        open_cells[column] = entry
                    if text:
                        cells.append(entry)
                column += wide
            rows.append(cells)
        if any(rows):
            holds_one = any(other is not table for other in table.iter(_W + "tbl"))
            out.append({"rows": rows, "unsure": merged or holds_one or id(table) in inner})
    return out


def _read_docx(path: Path) -> ExtractedText:
    try:
        text = _docx_text(path)
    except Exception:
        raise UnreadableFileError("This Word file could not be opened. It may be damaged.")
    read = ExtractedText(normalize_text(text or ""), "docx")
    try:
        read.tables = _docx_tables(path)
        read.table_cells = _docx_table_cells(path)
        read.line_facts = _docx_line_facts(path)
    except Exception as exc:  # noqa: BLE001 - the text is read; only the note of its tables is lost
        logger.warning("Could not list the tables of a Word file: %s", type(exc).__name__)
    return read


def _docx_line_facts(path: Path) -> List[Dict[str, Any]]:
    """Each paragraph of a Word file with the style its writer gave it and
    the part of the file it is in: the page header, the page footer or the
    body. A file says which paragraphs are its headings; nothing has to be
    guessed from how they look."""
    import xml.etree.ElementTree as ET

    facts: List[Dict[str, Any]] = []
    with zipfile.ZipFile(str(path)) as archive:
        for name in archive.namelist():
            part = ("header" if _DOCX_PARTS[0].match(name) else "body" if _DOCX_PARTS[1].match(name)
                    else "footer" if _DOCX_PARTS[2].match(name) else None)
            if part is None:
                continue
            for paragraph in ET.fromstring(archive.read(name)).iter(_W + "p"):
                pieces = [(node.text or "") if node.tag == _W + "t" else " "
                          for node in paragraph.iter() if node.tag in (_W + "t", _W + "tab", _W + "br", _W + "cr")]
                text = " ".join("".join(pieces).split())
                if not text:
                    continue
                fact: Dict[str, Any] = {"text": text, "part": part}
                properties = paragraph.find(_W + "pPr")
                if properties is not None:
                    style = properties.find(_W + "pStyle")
                    if style is not None and style.get(_W + "val"):
                        fact["style"] = style.get(_W + "val")
                    level = properties.find(_W + "outlineLvl")
                    if level is not None and str(level.get(_W + "val", "")).isdigit() and int(level.get(_W + "val")) <= 8:
                        fact["outline"] = int(level.get(_W + "val"))
                facts.append(fact)
    return facts


# ---------------------------------------------------------------------------
# Word 97-2003 .doc (binary)
# ---------------------------------------------------------------------------
def _doc_strip_fields(text: str) -> str:
    """Drop field instructions (between 0x13 and 0x14), keep field results."""
    out: List[str] = []
    stack: List[bool] = []  # True while inside a field's instruction part
    for ch in text:
        if ch == "\x13":
            stack.append(True)
        elif ch == "\x14":
            if stack:
                stack[-1] = False
        elif ch == "\x15":
            if stack:
                stack.pop()
        elif not any(stack):
            out.append(ch)
    return "".join(out)


def _doc_clean(text: str) -> str:
    text = _doc_strip_fields(text)
    text = text.replace("\x07\x07", "\n").replace("\x07", " | ")
    text = text.replace("\x0b", "\n").replace("\x0c", "\n")
    text = text.replace("\x1e", "-").replace("\x1f", "")
    text = text.replace("\r", "\n")
    return text


def _read_doc(path: Path) -> ExtractedText:
    try:
        import olefile
    except ImportError:
        raise UnreadableFileError("Old Word (.doc) files are not supported on this server. Save the file as .docx or PDF.")

    try:
        ole = olefile.OleFileIO(str(path))
    except Exception:
        raise UnreadableFileError("This Word file could not be opened. It may be damaged.")
    try:
        if not ole.exists("WordDocument"):
            raise UnreadableFileError("This file is not a Word document.")
        wd = ole.openstream("WordDocument").read()
        if len(wd) < 0x1AA:
            raise UnreadableFileError("This Word file is damaged.")
        n_fib = struct.unpack_from("<H", wd, 2)[0]
        flags = struct.unpack_from("<H", wd, 0x0A)[0]
        if flags & 0x0100:
            raise UnreadableFileError("This Word file is password protected.")
        if n_fib < 0x00C1:
            raise UnreadableFileError("This Word file is in a pre-1997 format. Save it as .docx or PDF.")
        table_name = "1Table" if flags & 0x0200 else "0Table"
        if not ole.exists(table_name):
            raise UnreadableFileError("This Word file is damaged.")
        table = ole.openstream(table_name).read()
    finally:
        ole.close()

    # Character counts of each story, in the order they are stored.
    ccp_text, ccp_ftn, ccp_hdd, ccp_mcr, ccp_atn, ccp_edn, ccp_txbx, ccp_hdr_txbx = struct.unpack_from("<8i", wd, 0x4C)
    fc_clx, lcb_clx = struct.unpack_from("<Ii", wd, 0x01A2)
    clx = table[fc_clx:fc_clx + lcb_clx]

    plc = None
    pos = 0
    while pos < len(clx):
        kind = clx[pos]
        if kind == 1:
            pos += 3 + struct.unpack_from("<H", clx, pos + 1)[0]
        elif kind == 2:
            size = struct.unpack_from("<I", clx, pos + 1)[0]
            plc = clx[pos + 5:pos + 5 + size]
            break
        else:
            break
    if not plc or len(plc) < 16:
        raise UnreadableFileError("This Word file is damaged.")

    count = (len(plc) - 4) // 12
    cps = struct.unpack_from(f"<{count + 1}i", plc, 0)
    chunks: List[str] = []
    for i in range(count):
        fc_raw = struct.unpack_from("<I", plc, 4 * (count + 1) + 8 * i + 2)[0]
        length = cps[i + 1] - cps[i]
        if length <= 0:
            continue
        fc = fc_raw & 0x3FFFFFFF
        if fc_raw & 0x40000000:
            start = fc // 2
            chunks.append(wd[start:start + length].decode("cp1252", "replace"))
        else:
            chunks.append(wd[fc:fc + 2 * length].decode("utf-16-le", "replace"))
    full = "".join(chunks)

    def story(start: int, length: int) -> str:
        return _doc_clean(full[start:start + max(length, 0)])

    offset = 0
    main = story(offset, ccp_text)
    offset += ccp_text
    footnotes = story(offset, ccp_ftn)
    offset += ccp_ftn
    headers = story(offset, ccp_hdd)
    offset += ccp_hdd + ccp_mcr + ccp_atn
    endnotes = story(offset, ccp_edn)
    offset += ccp_edn
    boxes = story(offset, ccp_txbx)
    offset += ccp_txbx
    header_boxes = story(offset, ccp_hdr_txbx)

    # A page header often carries the name and contact line, so it goes first.
    parts = [headers, header_boxes, main, boxes, footnotes, endnotes]
    text = normalize_text("\n\n".join(p for p in parts if p.strip()))
    return ExtractedText(text, "doc")


# ---------------------------------------------------------------------------
# RTF and HTML (both are often saved with a .doc extension)
# ---------------------------------------------------------------------------
_RTF_TOKEN = re.compile(
    r"\\([a-z]{1,32})(-?\d{1,10})?[ ]?|\\'([0-9a-f]{2})|\\([^a-z])|([{}])|[\r\n]+|(.)",
    re.IGNORECASE,
)
_RTF_SKIP = frozenset((
    "fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "header", "footer",
    "headerl", "headerr", "headerf", "footerl", "footerr", "footerf", "footnote",
    "generator", "listtable", "listoverridetable", "revtbl", "rsidtbl", "themedata",
    "colorschememapping", "latentstyles", "datastore", "xmlnstbl", "fldinst", "filetbl",
    "pgdsctbl", "nonshppict", "shppict", "author", "operator", "title", "company",
    "template", "mmathPr", "wgrffmtfilter", "panose", "falt", "bkmkstart", "bkmkend",
))
_RTF_CHARS = {
    "par": "\n", "sect": "\n\n", "page": "\n\n", "line": "\n", "tab": "\t",
    "emdash": "\u2014", "endash": "\u2013", "emspace": " ", "enspace": " ",
    "qmspace": " ", "bullet": "\u2022", "lquote": "\u2018", "rquote": "\u2019",
    "ldblquote": "\u201c", "rdblquote": "\u201d", "cell": " | ", "row": "\n",
}


def rtf_to_text(rtf: str) -> str:
    stack: List[Tuple[int, bool]] = []
    ignorable = False
    uc_skip = 1
    cur_skip = 0
    out: List[str] = []
    for match in _RTF_TOKEN.finditer(rtf):
        word, arg, hexa, char, brace, tchar = match.groups()
        if brace:
            cur_skip = 0
            if brace == "{":
                stack.append((uc_skip, ignorable))
            elif stack:
                uc_skip, ignorable = stack.pop()
        elif char:
            cur_skip = 0
            if char == "~":
                if not ignorable:
                    out.append(" ")
            elif char in "{}\\":
                if not ignorable:
                    out.append(char)
            elif char == "*":
                ignorable = True
            elif char == "_":
                if not ignorable:
                    out.append("-")
        elif word:
            cur_skip = 0
            if word in _RTF_SKIP:
                ignorable = True
            elif ignorable:
                pass
            elif word in _RTF_CHARS:
                out.append(_RTF_CHARS[word])
            elif word == "uc":
                uc_skip = int(arg or 1)
            elif word == "u" and arg:
                code = int(arg)
                if code < 0:
                    code += 0x10000
                out.append(chr(code))
                cur_skip = uc_skip
        elif hexa:
            if cur_skip > 0:
                cur_skip -= 1
            elif not ignorable:
                out.append(bytes([int(hexa, 16)]).decode("cp1252", "replace"))
        elif tchar:
            if cur_skip > 0:
                cur_skip -= 1
            elif not ignorable:
                out.append(tchar)
    return "".join(out)


class _HtmlText(html.parser.HTMLParser):
    _BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol", "section"}
    _SKIP = {"script", "style", "head", "title"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self._skip += 1
        elif tag in self._BLOCK:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("\u2022 ")
        elif tag in ("td", "th"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in self._SKIP and self._skip:
            self._skip -= 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    parser = _HtmlText()
    parser.feed(markup)
    lines = [re.sub(r"\s+", " ", line).strip() for line in "".join(parser.parts).split("\n")]
    return "\n".join(lines)


def _decode(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def sniff_kind(path: Path) -> str:
    """What the file actually is, from its first bytes, then its extension."""
    with open(path, "rb") as handle:
        head = handle.read(2048)
    ext = path.suffix.lower()
    if b"%PDF-" in head[:1024]:
        return "pdf"
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(str(path)) as archive:
                if "word/document.xml" in archive.namelist():
                    return "docx"
        except zipfile.BadZipFile:
            pass
        return "unknown"
    if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "doc"
    if head.lstrip().startswith(b"{\\rtf"):
        return "rtf"
    if head.startswith(b"\xff\xd8\xff") or head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image"
    if b"\x00" in head and not head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "unknown"
    lowered = head.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if lowered.startswith((b"<!doctype html", b"<html")) or (
        ext in (".doc", ".docx", ".htm", ".html") and b"<body" in head.lower()
    ):
        return "html"
    if ext in (".txt", ".doc", ".rtf", ""):
        return "txt"
    return "unknown"


def extract_text(file_path: str, require_ocr: bool = True) -> ExtractedText:
    """Read a resume file and return its text in reading order.

    Raises :class:`UnreadableFileError` with a message that is safe to show
    the person who uploaded the file. Messages never include the file path.

    ``require_ocr=False`` is for a caller that has another reader for
    pictures of text (image_reading.py). Where OCR is not installed, the
    picture pages then come back unread (``ocr_ran`` is False) instead of the
    file being refused.
    """
    path = Path(file_path)
    if not path.is_file():
        raise UnreadableFileError("The uploaded file could not be found.")
    if path.stat().st_size == 0:
        raise UnreadableFileError("The uploaded file is empty.")

    kind = sniff_kind(path)
    if kind == "pdf":
        return _read_pdf(path, require_ocr)
    if kind == "docx":
        return _read_docx(path)
    if kind == "doc":
        return _read_doc(path)
    if kind == "image":
        return _read_image(path, require_ocr)
    if kind == "rtf":
        return ExtractedText(normalize_text(rtf_to_text(_decode(path.read_bytes()))), "rtf")
    if kind == "html":
        return ExtractedText(normalize_text(html_to_text(_decode(path.read_bytes()))), "html")
    if kind == "txt":
        return ExtractedText(normalize_text(_decode(path.read_bytes())), "txt")
    raise UnreadableFileError(
        "This file type is not supported. Upload a PDF, a Word file (.docx or .doc), "
        "a text file, or a JPG or PNG image."
    )
