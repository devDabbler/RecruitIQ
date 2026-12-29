"""Jobs that stand in a table, read cell by cell.

A cell ruled over several rows (a label down the side, one period beside
three jobs) used to hide a table of jobs: the row it begins in was handed
on with the words of every row under it, the jobs then all stood "in one
row", and the table was taken for a frame round the page. Nothing said the
jobs were in a table at all.

No AI and no database. Every person, employer, title and date here is made
up, and none is taken from a real resume.
"""
from backend.utils.resume_parsing.fidelity import jobs_in_tables
from backend.utils.resume_parsing.text_extraction import extract_text

JOBS = [
    {"title": "Dock Planner", "company": "Marlow Freight", "start_date": "2020", "end_date": "2023"},
    {"title": "Route Clerk", "company": "Tessel Dairy", "start_date": "2017", "end_date": "2020"},
    {"title": "Yard Hand", "company": "Quillon Works", "start_date": "2014", "end_date": "2017"},
]
XS = (72, 200, 370, 540)
TOPS = (700, 670, 640, 610)


def ruled_pdf(path, rows, over=(), xs=XS, tops=TOPS, name="Ines Varga"):
    """A one-page PDF with one ruled table. ``rows`` is a list of rows, each
    a list of cell texts by column ("" for none). ``over`` lists the cells
    ruled over several rows as (column, first row, last row): no line is
    drawn across them, and their text is set level with their middle."""
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    page = canvas.Canvas(str(path), pagesize=letter)
    page.setFont("Helvetica", 10)
    page.drawString(72, 740, name)
    for x in xs:
        page.line(x, tops[0], x, tops[len(rows)])
    for at in range(len(rows) + 1):
        for column in range(len(xs) - 1):
            if any(c == column and first < at <= last for c, first, last in over):
                continue
            page.line(xs[column], tops[at], xs[column + 1], tops[at])
    for at, row in enumerate(rows):
        for column, text in enumerate(row):
            last = next((last for c, first, last in over if c == column and first == at), at)
            middle = (tops[at] + tops[last + 1]) / 2
            if text:
                page.drawString(xs[column] + 6, middle - 4, text)
    page.save()
    return path


def job_rows(first_column):
    return [[first, job["company"], job["title"]] for first, job in zip(first_column, JOBS)]


# ------------------------------------------- the reader, cell by cell --

def test_a_row_under_a_cell_ruled_over_it_keeps_its_own_words(tmp_path):
    path = ruled_pdf(tmp_path / "label.pdf", job_rows(["Employment", "", ""]), over=[(0, 0, 2)])
    read = extract_text(str(path))
    # The label is set level with the middle of its cell, so it is read after the first row's own line.
    assert read.tables == [["Marlow Freight Dock Planner Employment", "Tessel Dairy Route Clerk", "Quillon Works Yard Hand"]]
    assert read.table_cells == [{"unsure": False, "rows": [
        [{"text": "Employment", "rows": 3}, {"text": "Marlow Freight", "rows": 1}, {"text": "Dock Planner", "rows": 1}],
        [{"text": "Tessel Dairy", "rows": 1}, {"text": "Route Clerk", "rows": 1}],
        [{"text": "Quillon Works", "rows": 1}, {"text": "Yard Hand", "rows": 1}]]}]


def test_a_plain_table_reads_as_it_always_did(tmp_path):
    path = ruled_pdf(tmp_path / "plain.pdf", job_rows(["2020 - 2023", "2017 - 2020", "2014 - 2017"]))
    read = extract_text(str(path))
    assert read.tables == [["2020 - 2023 Marlow Freight Dock Planner", "2017 - 2020 Tessel Dairy Route Clerk",
                            "2014 - 2017 Quillon Works Yard Hand"]]
    assert [[cell["rows"] for cell in row] for row in read.table_cells[0]["rows"]] == [[1, 1, 1]] * 3
    assert read.table_cells[0]["unsure"] is False


# ------------------------------------------- the flag must not go silent --

def test_a_label_down_the_side_does_not_hide_a_table_of_jobs(tmp_path):
    path = ruled_pdf(tmp_path / "label.pdf", job_rows(["Employment", "", ""]), over=[(0, 0, 2)])
    found = jobs_in_tables({"experience": JOBS}, extract_text(str(path)).tables)
    assert found and found[0]["count"] == 3 and found[0]["of"] == 3


def test_one_period_beside_three_jobs_does_not_hide_a_table_of_jobs(tmp_path):
    path = ruled_pdf(tmp_path / "period.pdf", job_rows(["2014 - 2023", "", ""]), over=[(0, 0, 2)])
    found = jobs_in_tables({"experience": JOBS}, extract_text(str(path)).tables)
    assert found and found[0]["fields"] == ["experience[0]", "experience[1]", "experience[2]"]


def test_a_plain_table_of_jobs_is_still_named(tmp_path):
    path = ruled_pdf(tmp_path / "plain.pdf", job_rows(["2020 - 2023", "2017 - 2020", "2014 - 2017"]))
    assert jobs_in_tables({"experience": JOBS}, extract_text(str(path)).tables)[0]["count"] == 3


def test_a_frame_round_the_page_is_still_no_table_of_jobs(tmp_path):
    # One ruled box round everything: every job really is in the one cell.
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    path = tmp_path / "frame.pdf"
    page = canvas.Canvas(str(path), pagesize=letter)
    page.setFont("Helvetica", 10)
    page.rect(60, 560, 492, 200)
    page.line(200, 560, 200, 760)
    page.drawString(66, 740, "Ines Varga")
    page.drawString(66, 720, "Forklift licence")
    for at, job in enumerate(JOBS):
        page.drawString(206, 740 - 40 * at, f"{job['title']}, {job['company']}")
        page.drawString(206, 726 - 40 * at, f"{job['start_date']} - {job['end_date']}")
    page.save()
    read = extract_text(str(path))
    assert len(read.tables) == 1 and len(read.tables[0]) == 1
    assert jobs_in_tables({"experience": JOBS}, read.tables) == []


# ------------------------------------------- Word --

def word_table(path, first_column, merged_down=False):
    import docx

    document = docx.Document()
    document.add_paragraph("Ines Varga")
    table = document.add_table(rows=3, cols=3)
    for row, first, job in zip(table.rows, first_column, JOBS):
        for cell, value in zip(row.cells, (first, job["company"], job["title"])):
            cell.text = value
    if merged_down:
        table.cell(0, 0).merge(table.cell(2, 0))
    document.save(str(path))
    return path


def test_a_word_cell_merged_down_does_not_hide_a_table_of_jobs(tmp_path):
    # Word writes such a cell in its first row and leaves an empty cell,
    # marked as its continuation, in each row under it: the rows were
    # always handed on apart, and the flag shows.
    path = word_table(tmp_path / "merged.docx", ["Employment", "", ""], merged_down=True)
    read = extract_text(str(path))
    assert read.tables == [["Employment Marlow Freight Dock Planner", "Tessel Dairy Route Clerk", "Quillon Works Yard Hand"]]
    assert jobs_in_tables({"experience": JOBS}, read.tables)[0]["count"] == 3


def test_a_word_cell_merged_down_is_told_and_marks_its_table_unsure(tmp_path):
    read = extract_text(str(word_table(tmp_path / "merged.docx", ["Employment", "", ""], merged_down=True)))
    assert read.table_cells == [{"unsure": True, "rows": [
        [{"text": "Employment", "rows": 3}, {"text": "Marlow Freight", "rows": 1}, {"text": "Dock Planner", "rows": 1}],
        [{"text": "Tessel Dairy", "rows": 1}, {"text": "Route Clerk", "rows": 1}],
        [{"text": "Quillon Works", "rows": 1}, {"text": "Yard Hand", "rows": 1}]]}]
    plain = extract_text(str(word_table(tmp_path / "plain.docx", ["2020 - 2023", "2017 - 2020", "2014 - 2017"])))
    assert plain.table_cells[0]["unsure"] is False
    assert [len(row) for row in plain.table_cells[0]["rows"]] == [3, 3, 3]
