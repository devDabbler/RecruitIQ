"""Two ways a PDF's letters come out as the wrong words: a space that takes no
room, written into the middle of a word, and letters spaced out for show.
Both are put right only where a second reader of the same page has the whole
word. No AI and no database. Everyone here is made up.
"""
import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from backend.utils.resume_parsing import text_extraction as te

FONT, SIZE = "Helvetica", 10


def word(text, x0, x1, top=100.0, height=10.0):
    return {"text": text, "x0": x0, "x1": x1, "top": top, "bottom": top + height}


def texts(words):
    return [w["text"] for w in words]


# ------------------------------------------------- a space that takes no room --

def test_two_touching_pieces_are_joined_when_the_other_reader_has_the_word():
    words = [word("Was", 72, 90), word("resp", 93, 113), word("onsible,", 113.1, 150), word("for", 153, 165)]
    joined = te._join_touching(words, {"was", "responsible", "for"})
    assert texts(joined) == ["Was", "responsible,", "for"]
    assert (joined[1]["x0"], joined[1]["x1"]) == (93, 150)


def test_they_are_left_as_read_when_the_other_reader_has_them_apart():
    words = [word("data", 72, 92), word("base", 92.1, 112)]
    assert texts(te._join_touching(words, {"data", "base"})) == ["data", "base"]


def test_pieces_with_room_between_them_are_two_words_whatever_the_other_reader_has():
    words = [word("in", 72, 80), word("to", 83, 91)]
    assert texts(te._join_touching(words, {"into"})) == ["in", "to"]


def test_pieces_on_different_lines_are_never_joined():
    words = [word("resp", 93, 113, top=100), word("onsible", 113.1, 150, top=114)]
    assert texts(te._join_touching(words, {"responsible"})) == ["resp", "onsible"]


def test_a_word_cut_in_three_is_joined_though_its_first_two_pieces_are_no_word():
    """Two words on a real resume were each cut in three. Joined a pair at
    a time, they stayed cut: the first two pieces together are not a word."""
    words = [word("Did", 50, 68), word("sched", 72, 95), word("ul", 95.1, 103), word("ing,", 103.1, 117), word("daily", 120, 140)]
    assert texts(te._join_touching(words, {"did", "scheduling", "daily"})) == ["Did", "scheduling,", "daily"]


def test_of_three_touching_pieces_only_those_that_make_a_word_are_joined():
    words = [word("sched", 72, 95), word("ule", 95.1, 108), word("d", 108.1, 113)]
    assert texts(te._join_touching(words, {"schedule"})) == ["schedule", "d"]
    assert texts(te._join_touching(words, {"uled"})) == ["sched", "uled"]
    assert texts(te._join_touching(words, {"other"})) == ["sched", "ule", "d"]


def test_punctuation_between_the_pieces_is_not_joined_over():
    words = [word("resp.", 93, 113), word("onsible", 113.1, 150)]
    assert texts(te._join_touching(words, {"responsible"})) == ["resp.", "onsible"]


# ------------------------------------------------------ letters spaced out --

def spaced(letters, x=72.0, width=8.0, gap=5.0, wide_before=(), height=16.0):
    out = []
    for at, ch in enumerate(letters):
        if at in wide_before:
            x += 2 * gap
        out.append(word(ch, x, x + width, height=height))
        x += width + gap
    return out


def test_spaced_out_letters_are_put_together_and_parted_at_the_wider_gap():
    words = spaced("DANAWHITCOMBE", wide_before=(4,))
    joined = te._join_spaced_letters(words, {"dana", "whitcombe"})
    assert texts(joined) == ["DANA", "WHITCOMBE"]
    assert joined[0]["x0"] == words[0]["x0"] and joined[0]["x1"] == words[3]["x1"]


def test_a_part_the_other_reader_does_not_have_is_left_as_letters():
    joined = te._join_spaced_letters(spaced("DANAWHITCOMBE", wide_before=(4,)), {"dana"})
    assert texts(joined) == ["DANA"] + list("WHITCOMBE")


@pytest.mark.parametrize("letters", ["JRR", "AB"])
def test_a_few_initials_are_not_a_word(letters):
    assert texts(te._join_spaced_letters(spaced(letters), {letters.lower()})) == list(letters)


def test_single_letters_a_line_height_apart_are_a_table_not_a_word():
    words = spaced("YNYN", gap=40.0)
    assert texts(te._join_spaced_letters(words, {"ynyn"})) == list("YNYN")


def test_letters_on_different_lines_are_not_one_run():
    words = spaced("DANA")
    words[2]["top"], words[2]["bottom"] = 140.0, 156.0
    words[3]["top"], words[3]["bottom"] = 140.0, 156.0
    assert texts(te._join_spaced_letters(words, {"dana"})) == list("DANA")


# ------------------------------------------------------ when the other reader is asked --

def test_the_other_reader_is_not_asked_about_an_ordinary_page():
    asked = []
    words = [word("Ran", 72, 90), word("the", 93, 108), word("second", 111, 140), word("shift", 143, 165)]
    assert te._mend_words(words, lambda: asked.append(1) or {"ranthe"}) is words
    assert asked == []


def test_nothing_is_joined_when_the_other_reader_cannot_read_the_page():
    words = [word("resp", 93, 113), word("onsible", 113.1, 150)]
    assert te._mend_words(words, lambda: set()) is words


# ------------------------------------------------------------- a whole file --

def page_with(tmp_path, draw):
    path = tmp_path / "made-up.pdf"
    sheet = canvas.Canvas(str(path), pagesize=letter)
    draw(sheet)
    sheet.save()
    return path


def body(sheet):
    """A sentence in which two words carry a space that takes no room: the
    space is written, and the next letters are set back over it."""
    back = round(stringWidth(" ", FONT, SIZE) / SIZE * 1000)
    line = sheet.beginText(72, 680)
    line.setFont(FONT, SIZE)
    line._code.append(f"[(Was resp ) {back} (onsible for the weekly sched ) {back} (ule of three filling lines)] TJ")
    sheet.drawText(line)
    line = sheet.beginText(72, 660)
    line.setFont(FONT, SIZE)
    line.textOut("Ran the second shift on the glass line with fourteen operators")
    sheet.drawText(line)


def name(sheet):
    line = sheet.beginText(72, 720)
    line.setFont(FONT, 16)
    line.setCharSpace(5)
    line.textOut("DANA")
    line.moveCursor(stringWidth("DANA", FONT, 16) + 4 * 5 + 14, 0)
    line.textOut("WHITCOMBE")
    line.setCharSpace(0)
    sheet.drawText(line)


def test_a_name_with_spaced_out_letters_is_read_as_a_name(tmp_path):
    path = page_with(tmp_path, lambda sheet: (name(sheet), body(sheet)))
    text = te.extract_text(str(path)).text
    assert text.split("\n")[0] == "DANA WHITCOMBE"
    assert "Ran the second shift on the glass line with fourteen operators" in text


def test_words_cut_by_a_space_with_no_room_are_whole_when_the_other_reader_has_them_whole(tmp_path, monkeypatch):
    path = page_with(tmp_path, body)
    # As the page library gives them, the two words are cut.
    assert "Was resp onsible for the weekly sched ule of three filling lines" in te._pdf_pages(path)[0]
    whole = set("was responsible for the weekly schedule of three filling lines ran second shift on glass line with fourteen operators".split())
    monkeypatch.setattr(te, "_other_readers_words", lambda _path: [whole])
    assert "Was responsible for the weekly schedule of three filling lines" in te._pdf_pages(path)[0]


def test_they_stay_as_read_when_the_other_reader_reads_them_cut_as_well(tmp_path):
    """pdfium reads this made-up page the way the page library does, so the
    two readers do not agree on a whole word and nothing is changed."""
    path = page_with(tmp_path, body)
    assert {"resp", "onsible"} <= te._other_readers_words(path)[0]
    assert "Was resp onsible for the weekly sched ule" in te.extract_text(str(path)).text


def test_an_ordinary_page_reads_exactly_as_before(tmp_path, monkeypatch):
    def plain(sheet):
        line = sheet.beginText(72, 700)
        line.setFont(FONT, SIZE)
        line.textOut("Plans three filling lines a week ahead from the order book")
        sheet.drawText(line)

    path = page_with(tmp_path, plain)
    monkeypatch.setattr(te, "_other_readers_words", lambda _path: pytest.fail("the other reader was asked about an ordinary page"))
    assert te._pdf_pages(path)[0].strip() == "Plans three filling lines a week ahead from the order book"
