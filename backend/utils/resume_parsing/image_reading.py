"""
A second reader for pictures of text.

A scan, a phone photo or a screenshot has no text in it, only a picture of
text. OCR (text_extraction.py) reads such a page on this server, and it
misreads the odd word: "Led a team" comes out as "Leda team". The parsing
model then copies the misreading faithfully, and the fidelity check cannot see
it, because it compares the result with the same misread text.

So where a hosted model that accepts images is configured, the page picture is
sent to it to be transcribed, and that transcription is what gets parsed. OCR
still runs. The two readings are compared word by word and every disagreement
is recorded with the parse, so a person checking the result knows exactly
which words to look at in the original. The readers fail in different ways,
which is what makes the comparison worth having.

What leaves the server, and what does not:

* Only pages with no text layer are ever rendered and sent. A PDF or Word
  file with selectable text is never turned into a picture.
* Pictures go only to the providers ``build_image_chain`` allows: hosted
  providers already in the resume-parsing chain. Never the local Ollama model.
* A local-only install has no such provider, so it reads pictures with OCR
  alone, exactly as before. Nothing here needs to be switched off for that.

Fallbacks, none of them silent (each is written to the parse's read notes):

* no hosted image reader configured     -> OCR alone
* the hosted call fails or reads nothing -> OCR alone
* OCR is not installed                  -> the model alone, noted as one reader
* neither can read the file              -> UnreadableFileError for the uploader
"""
from __future__ import annotations

import asyncio
import base64
import io
import logging
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import replace
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .text_extraction import (
    SCANS_SKIPPED_NOTE,
    ExtractedText,
    UnreadableFileError,
    normalize_text,
    render_pdf_pages,
    sniff_kind,
)

logger = logging.getLogger(__name__)

# The picture settings below are the ones the paid test was run with
# (2026-12-22: 140 of 140 facts read correctly on the corpus's scans and
# photos). Change them only with a new measurement.
IMAGE_DPI = 200
MAX_PHOTO_SIDE = 2200
JPEG_QUALITY = 88
# Output budget: a dense page is under 1,500 tokens of text.
MIN_OUTPUT_TOKENS = 4000
OUTPUT_TOKENS_PER_PAGE = 3000
# A model reading with fewer than this share of the words OCR found has
# skipped part of the file (a page, a column). OCR's reading is used instead.
SHORT_READING_SHARE = 0.5
SHORT_READING_MIN_WORDS = 40
# Two lines are "the same line, read differently" above this word overlap.
SAME_LINE_OVERLAP = 0.5
# ...or, sharing no whole word, above this likeness letter by letter.
SAME_LINE_LETTERS = 0.8
MAX_LETTER_PAIRS = 4000
# Two leftover words this long or longer, alike letter by letter, are one
# word read two ways.
SAME_WORD_MIN_LETTERS = 3
# Disagreements kept with a parse. The count is always the full number.
MAX_DISAGREEMENTS = 100
ILLEGIBLE = "[illegible]"

TRANSCRIBE_PROMPT = (
    "Transcribe this resume page exactly as printed, in reading order.\n"
    "- Copy every word, number and punctuation mark exactly. Do not correct spelling, reword, summarise or skip anything.\n"
    "- Keep each printed line on its own line. Start each bullet with \"- \".\n"
    "- If the page has a sidebar or columns, write one column completely, then the next.\n"
    "- If a word cannot be read, write [illegible]. Never guess.\n"
    "- Output only the transcription, with no commentary and no code fences."
)


# ---------------------------------------------------------------------------
# Pictures
# ---------------------------------------------------------------------------
def page_pictures(path: Path, indexes: Sequence[int]) -> List[Any]:
    """The pictures to send: the given pages of a PDF, or the image itself."""
    if sniff_kind(path) == "pdf":
        return render_pdf_pages(path, indexes, IMAGE_DPI)
    from PIL import Image, ImageOps

    with Image.open(str(path)) as image:
        image.load()
        image = ImageOps.exif_transpose(image).convert("RGB")
    longest = max(image.size)
    if longest > MAX_PHOTO_SIDE:
        ratio = MAX_PHOTO_SIDE / longest
        image = image.resize((int(image.width * ratio), int(image.height * ratio)))
    return [image]


def to_data_url(image: Any) -> str:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=JPEG_QUALITY)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def clean_transcription(text: str) -> str:
    text = re.sub(r"^```\w*\n|\n```$", "", (text or "").strip())
    return normalize_text(text)


# ---------------------------------------------------------------------------
# The hosted reader
# ---------------------------------------------------------------------------
class ImageReader:
    """Asks the LLM service's image chain to transcribe page pictures.

    ``available`` is False for any service without an image chain (a
    local-only install, the stand-ins the tests and evals use), and the parser
    then reads pictures with OCR alone.
    """

    def __init__(self, llm_service: Any) -> None:
        self.llm_service = llm_service

    def providers(self) -> List[str]:
        chain = getattr(self.llm_service, "image_chain", None)
        if not callable(chain) or not callable(getattr(self.llm_service, "transcribe_images", None)):
            return []
        try:
            return [f"{p.name}:{p.model}" for p in chain().providers]
        except Exception as exc:  # a broken config must not cost the parse
            logger.warning("image chain unavailable: %s", type(exc).__name__)
            return []

    def available(self) -> bool:
        return bool(self.providers())

    async def transcribe(self, images: Sequence[Any]) -> Tuple[str, str]:
        """(transcription, "provider:model") for one or more page pictures."""
        urls = await asyncio.to_thread(lambda: [to_data_url(image) for image in images])
        budget = max(MIN_OUTPUT_TOKENS, OUTPUT_TOKENS_PER_PAGE * len(urls))
        result = await self.llm_service.transcribe_images(TRANSCRIBE_PROMPT, urls, max_tokens=budget)
        return result.text, f"{result.provider}:{result.model}"


def _runs(indexes: Sequence[int]) -> List[List[int]]:
    """Consecutive page numbers grouped: [0, 1, 3] -> [[0, 1], [3]]."""
    runs: List[List[int]] = []
    for i in sorted(indexes):
        if runs and i == runs[-1][-1] + 1:
            runs[-1].append(i)
        else:
            runs.append([i])
    return runs


def _word_count(text: str) -> int:
    return len(re.findall(r"\w+", text or ""))


def _ocr_alone(extracted: ExtractedText, why: str) -> ExtractedText:
    """What the parse proceeds with when the model's reading cannot be used."""
    if extracted.ocr_ran:
        return replace(extracted, notes=[*extracted.notes, f"{why}; read with OCR alone"])
    # OCR is not installed either, so nobody has read the picture pages.
    if not extracted.text.strip():
        raise UnreadableFileError(
            "This file is a scan or a photo and it could not be read just now. Try again "
            "in a minute, or upload a PDF or Word file with selectable text."
        )
    return replace(extracted, method="pdf-text", notes=[*extracted.page_notes, why, SCANS_SKIPPED_NOTE])


async def read_pictures(file_path: str, extracted: ExtractedText, reader: ImageReader) -> ExtractedText:
    """Have the hosted model read the picture pages of a file.

    ``extracted`` is what ``extract_text`` returned. Pages with a text layer
    are left exactly as they are and are not sent anywhere. Returns a new
    ExtractedText whose picture pages hold the model's transcription, with
    the readers and their disagreements recorded; or, when the model's
    reading cannot be used, the OCR reading with a note saying why.
    """
    if not extracted.picture_pages:
        return extracted
    path = Path(file_path)
    model_pages: Dict[int, str] = {}
    label = ""
    try:
        # One call per run of consecutive picture pages, so a fully scanned
        # file is a single call and the text pages of a mixed file stay in
        # their place between the runs.
        for run in _runs(extracted.picture_pages):
            images = await asyncio.to_thread(page_pictures, path, run)
            raw, label = await reader.transcribe(images)
            model_pages[run[0]] = clean_transcription(raw)
        model_text = "\n\n".join(t for t in model_pages.values() if t)
        if not _word_count(model_text):
            raise ValueError("the transcription was empty")
    except Exception as exc:  # noqa: BLE001 - any failure falls back to OCR, and says so
        # The message is a provider error (status code, provider's reply),
        # never resume content.
        logger.warning("image reading failed: %s: %s", type(exc).__name__, str(exc)[:300])
        return _ocr_alone(extracted, "the hosted model could not read the page images")

    ocr_text = ""
    if extracted.ocr_ran:
        ocr_text = "\n\n".join(extracted.pages[i] for i in extracted.picture_pages if extracted.pages[i])
        ocr_words = _word_count(ocr_text)
        if ocr_words >= SHORT_READING_MIN_WORDS and _word_count(model_text) < SHORT_READING_SHARE * ocr_words:
            logger.warning("image reading returned far less text than OCR; using OCR")
            return _ocr_alone(
                extracted, "the hosted model's reading of the page images was much shorter than OCR's"
            )

    pages = list(extracted.pages)
    for i in extracted.picture_pages:
        pages[i] = model_pages.get(i, "")
    count = len(extracted.picture_pages)
    notes = [*extracted.page_notes, f"{count} page(s) read from the page image by a hosted model ({label})"]

    disagreements: List[Dict[str, str]] = []
    if extracted.ocr_ran:
        disagreements = await asyncio.to_thread(compare_readings, ocr_text, model_text)
        if disagreements:
            notes.append(
                f"OCR read the same page(s); the two readers disagree in {len(disagreements)} place(s)"
            )
        else:
            notes.append("OCR read the same page(s) and agrees on every word")
    else:
        notes.append("OCR is not installed, so there was no second reader to compare with")
    illegible = model_text.count(ILLEGIBLE)
    if illegible:
        notes.append(f"the model marked {illegible} word(s) as illegible")

    if sniff_kind(path) != "pdf":
        method = "image-model"
    elif all(not p for i, p in enumerate(extracted.pages) if i not in extracted.picture_pages):
        method = "pdf-model"
    else:
        method = "pdf-mixed-model"
    return ExtractedText(
        "\n\n".join(p for p in pages if p), method, notes,
        pages=pages, picture_pages=list(extracted.picture_pages), ocr_ran=extracted.ocr_ran,
        page_notes=list(extracted.page_notes),
        readers=["model", "ocr"] if extracted.ocr_ran else ["model"],
        reading_model=label, reader_disagreements=disagreements,
        tables=list(extracted.tables), table_cells=list(extracted.table_cells),
        unsure_lines=list(extracted.unsure_lines), line_facts=list(extracted.line_facts),
        pages_differ=list(extracted.pages_differ),
    )


# ---------------------------------------------------------------------------
# Comparing two readings
# ---------------------------------------------------------------------------
_EDGES = re.compile(r"^[^\w]+|[^\w]+$", re.UNICODE)

Token = Tuple[str, str]  # the word as read, and the form it is compared in


def _key(word: str) -> str:
    """A word without the punctuation around it, in lower case. Accents and
    the punctuation inside a word are kept: "Tomas" is not "Tomás" and
    "jamal edwards@" is not "jamal.edwards@"."""
    return _EDGES.sub("", unicodedata.normalize("NFC", word)).lower()


def _lines(text: str) -> List[Tuple[str, List[Token]]]:
    out: List[Tuple[str, List[Token]]] = []
    for raw in (text or "").split("\n"):
        tokens = [(word, _key(word)) for word in raw.split()]
        tokens = [t for t in tokens if t[1]]
        if tokens:
            out.append((raw.strip(), tokens))
    return out


def compare_readings(ocr_text: str, model_text: str) -> List[Dict[str, str]]:
    """Every place two readings of the same pages disagree on a word.

    Returns ``[{"ocr": ..., "model": ..., "line": ...}]``: what each reader
    saw, and the line it is on (the model's line, or OCR's when only OCR read
    the words). One side is empty when only the other reader saw anything.

    What is not a disagreement: the order of lines and columns, where a line
    is wrapped, capital letters, and the punctuation around a word (bullet
    marks, quotes, a trailing comma). A missing space is one: "Leda" against
    "Led a" is exactly the error this exists to catch.
    """
    a_lines, b_lines = _lines(ocr_text), _lines(model_text)

    # 1. Lines both readers read the same way, wherever they sit on the page.
    b_exact: Dict[Tuple[str, ...], List[int]] = defaultdict(list)
    for j, (_, tokens) in enumerate(b_lines):
        b_exact[tuple(k for _, k in tokens)].append(j)
    a_left: List[int] = []
    b_taken = set()
    for i, (_, tokens) in enumerate(a_lines):
        same = b_exact.get(tuple(k for _, k in tokens))
        if same:
            b_taken.add(same.pop(0))
        else:
            a_left.append(i)
    b_left = [j for j in range(len(b_lines)) if j not in b_taken]

    # 2. Pair what is left: the same printed line, read differently.
    b_words: Dict[str, set] = defaultdict(set)
    b_bags = {j: Counter(k for _, k in b_lines[j][1]) for j in b_left}
    for j, bag in b_bags.items():
        for key in bag:
            b_words[key].add(j)
    scored: List[Tuple[float, float, int, int]] = []
    for i in a_left:
        bag = Counter(k for _, k in a_lines[i][1])
        size = sum(bag.values())
        for j in set().union(*(b_words.get(key, ()) for key in bag)):
            shared = sum((bag & b_bags[j]).values())
            overlap = 2 * shared / (size + sum(b_bags[j].values()))
            if overlap >= SAME_LINE_OVERLAP:
                drift = abs(i / max(1, len(a_lines)) - j / max(1, len(b_lines)))
                scored.append((-overlap, drift, i, j))
    pairs: List[Tuple[int, int]] = []
    a_paired, b_paired = set(), set()
    for _, _, i, j in sorted(scored):
        if i not in a_paired and j not in b_paired:
            a_paired.add(i)
            b_paired.add(j)
            pairs.append((i, j))

    # A short line can be misread so that no whole word survives ("jamal
    # edwards@" for "jamal.edwards@"). Pair those by their letters instead.
    a_loose = [i for i in a_left if i not in a_paired]
    b_loose = [j for j in b_left if j not in b_paired]
    if a_loose and b_loose and len(a_loose) * len(b_loose) <= MAX_LETTER_PAIRS:
        letters_a = {i: "".join(k for _, k in a_lines[i][1]) for i in a_loose}
        letters_b = {j: "".join(k for _, k in b_lines[j][1]) for j in b_loose}
        close: List[Tuple[float, int, int]] = []
        for i in a_loose:
            for j in b_loose:
                matcher = SequenceMatcher(None, letters_a[i], letters_b[j], autojunk=False)
                if matcher.quick_ratio() >= SAME_LINE_LETTERS and matcher.ratio() >= SAME_LINE_LETTERS:
                    close.append((-matcher.ratio(), i, j))
        for _, i, j in sorted(close):
            if i not in a_paired and j not in b_paired:
                a_paired.add(i)
                b_paired.add(j)
                pairs.append((i, j))

    found: List[Tuple[float, Dict[str, str]]] = []
    # Words one reader has and the other does not, on that line. Held back
    # until the end: a line wrapped at a different word puts the same word in
    # both lists, and that is not a disagreement.
    a_only: List[Tuple[int, int, Token]] = []
    b_only: List[Tuple[int, int, Token]] = []

    # Where the readers have different words in the same place on a line.
    replaced: List[Tuple[int, int, int, int, List[Token], List[Token]]] = []

    for i, j in pairs:
        a_tokens, b_tokens = a_lines[i][1], b_lines[j][1]
        matcher = SequenceMatcher(None, [k for _, k in a_tokens], [k for _, k in b_tokens], autojunk=False)
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "replace":
                replaced.append((i, j, i1, j1, a_tokens[i1:i2], b_tokens[j1:j2]))
            elif tag == "delete":
                a_only.extend((i, n, a_tokens[n]) for n in range(i1, i2))
            elif tag == "insert":
                b_only.extend((j, n, b_tokens[n]) for n in range(j1, j2))
    for i in a_left:
        if i not in a_paired:
            a_only.extend((i, n, token) for n, token in enumerate(a_lines[i][1]))
    for j in b_left:
        if j not in b_paired:
            b_only.extend((j, n, token) for n, token in enumerate(b_lines[j][1]))

    # 3. A reader that runs two printed lines together (a certificate and the
    # body that issued it, set against the right margin) has the second line's
    # words where the other reader has the end of the first. Those words are
    # on the other reader's list as a line nobody matched. That is the same
    # words on different lines, not a disagreement, and it used to be reported
    # twice: once as words read differently, once as a line one reader lost.
    #
    # So when every word on one side of such a place is on the other reader's
    # one-sided list, those words are taken off both, and what the other
    # reader has there is a word only it read. It is all of one side or
    # nothing, and never both sides, so dates the readers put beside
    # different jobs are still reported as they were.
    def held_elsewhere(tokens: List[Token], others: List[Tuple[int, int, Token]]) -> Optional[List[int]]:
        taken: List[int] = []
        for token in tokens:
            hit = next((k for k, entry in enumerate(others) if k not in taken and entry[2][1] == token[1]), None)
            if hit is None:
                return None
            taken.append(hit)
        return taken

    a_late: List[Tuple[int, int, Token]] = []
    b_late: List[Tuple[int, int, Token]] = []
    for i, j, i1, j1, a_part, b_part in replaced:
        a_hits = held_elsewhere(a_part, b_only)
        b_hits = held_elsewhere(b_part, a_only)
        if (a_hits is None) == (b_hits is None):
            found.append((j / max(1, len(b_lines)), {
                "ocr": " ".join(w for w, _ in a_part),
                "model": " ".join(w for w, _ in b_part),
                "line": b_lines[j][0],
            }))
        elif a_hits is not None:
            for k in sorted(a_hits, reverse=True):
                del b_only[k]
            b_late.extend((j, j1 + n, token) for n, token in enumerate(b_part))
        else:
            for k in sorted(b_hits, reverse=True):
                del a_only[k]
            a_late.extend((i, i1 + n, token) for n, token in enumerate(a_part))
    a_only.extend(a_late)
    b_only.extend(b_late)

    # 4. Cancel the words that are on both lists.
    both = Counter(t[1] for _, _, t in a_only) & Counter(t[1] for _, _, t in b_only)

    def left_over(entries: List[Tuple[int, int, Token]]) -> List[Tuple[int, int, Token]]:
        budget = Counter(both)
        kept = []
        for line, n, token in sorted(entries):
            if budget[token[1]] > 0:
                budget[token[1]] -= 1
            else:
                kept.append((line, n, token))
        return kept

    a_kept, b_kept = left_over(a_only), left_over(b_only)

    # 5. One word read two ways that the readers also put on different lines
    # ("IIBA," on a line of its own for one, "IBA," at the end of the line
    # above for the other) is one disagreement with both readings in it, not
    # two words each reader is said to have missed. Short words are left
    # alone: two letters are too few to say they are the same word.
    close: List[Tuple[float, int, int]] = []
    if len(a_kept) * len(b_kept) <= MAX_LETTER_PAIRS:
        for x, (_, _, a_token) in enumerate(a_kept):
            for y, (_, _, b_token) in enumerate(b_kept):
                if min(len(a_token[1]), len(b_token[1])) < SAME_WORD_MIN_LETTERS:
                    continue
                matcher = SequenceMatcher(None, a_token[1], b_token[1], autojunk=False)
                if matcher.quick_ratio() >= SAME_LINE_LETTERS and matcher.ratio() >= SAME_LINE_LETTERS:
                    close.append((-matcher.ratio(), x, y))
    a_same, b_same = set(), set()
    for _, x, y in sorted(close):
        if x not in a_same and y not in b_same:
            a_same.add(x)
            b_same.add(y)
            line = b_kept[y][0]
            found.append((line / max(1, len(b_lines)), {
                "ocr": a_kept[x][2][0], "model": b_kept[y][2][0], "line": b_lines[line][0],
            }))

    # 6. Report what only one reader has. Neighbouring words on one line are
    # one finding.
    def one_sided(kept: List[Tuple[int, int, Token]], taken: set, lines, side: str) -> None:
        group: List[Tuple[int, int, str]] = []
        rest = [(line, n, token[0]) for at, (line, n, token) in enumerate(kept) if at not in taken]
        for entry in rest + [(-1, -1, "")]:
            if group and (entry[0] != group[-1][0] or entry[1] != group[-1][1] + 1):
                line = group[0][0]
                words = " ".join(w for _, _, w in group)
                found.append((line / max(1, len(lines)), {
                    "ocr": words if side == "ocr" else "",
                    "model": words if side == "model" else "",
                    "line": lines[line][0],
                }))
                group = []
            group.append(entry)

    one_sided(a_kept, a_same, a_lines, "ocr")
    one_sided(b_kept, b_same, b_lines, "model")
    found.sort(key=lambda item: item[0])
    return [entry for _, entry in found]
