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


# ------------------------------------------- each job against its own row --
#
# What follows is the second half: where the tables are handed on cell by
# cell, each job is compared with one row, and the finding names the job.

from backend.utils.resume_parsing.fidelity import apply_table_rows, still_not_as_its_row  # noqa: E402


def cells(*rows, unsure=False):
    """A table as the reader hands it on. A cell is its text, or
    (text, rows it is ruled over)."""
    return {"unsure": unsure, "rows": [[{"text": cell[0], "rows": cell[1]} if isinstance(cell, tuple) else {"text": cell, "rows": 1}
                                         for cell in row] for row in rows]}


def strings(table):
    """The same table a string a row, as ``ExtractedText.tables`` has it."""
    return [" ".join(cell["text"] for cell in row) for row in table["rows"] if row]


def compared(jobs, table):
    return apply_table_rows({}, {"experience": jobs}, [strings(table)], [table])


def undated(job):
    return {key: value for key, value in job.items() if key not in ("start_date", "end_date")}


PLAIN = cells(["Employer", "Position", "Years"],
              ["Marlow Freight", "Dock Planner", "2020 - 2023"],
              ["Tessel Dairy", "Route Clerk", "2017 - 2020"],
              ["Quillon Works", "Yard Hand", "2014 - 2017"])


def test_jobs_that_are_each_as_their_row_writes_them_leave_nothing_to_say():
    report = compared(JOBS, PLAIN)
    assert report["jobs_in_tables"] == [] and report["not_as_their_rows"] == []
    assert report["table_jobs_compared"] == 3


def test_without_the_cells_the_table_is_named_as_before():
    report = apply_table_rows({}, {"experience": JOBS}, [strings(PLAIN)])
    assert report["jobs_in_tables"][0]["count"] == 3
    assert report["not_as_their_rows"] == [] and report["table_jobs_compared"] == 0


def test_jobs_left_undated_under_one_period_cell_are_named():
    table = cells([("2014 - 2023", 3), "Marlow Freight", "Dock Planner"], ["Tessel Dairy", "Route Clerk"], ["Quillon Works", "Yard Hand"])
    jobs = [{**JOBS[0], "start_date": "2014", "end_date": "2023"}, undated(JOBS[1]), undated(JOBS[2])]
    report = compared(jobs, table)
    assert report["jobs_in_tables"] == []
    assert report["not_as_their_rows"] == [
        {"field": "experience[1]", "label": "Route Clerk at Tessel Dairy", "what": "no dates", "value": "", "found": "2014 - 2023",
         "over": True, "line": "Tessel Dairy | Route Clerk | 2014 - 2023"},
        {"field": "experience[2]", "label": "Yard Hand at Quillon Works", "what": "no dates", "value": "", "found": "2014 - 2023",
         "over": True, "line": "Quillon Works | Yard Hand | 2014 - 2023"}]


def test_the_same_from_a_pdf(tmp_path):
    path = ruled_pdf(tmp_path / "period.pdf", job_rows(["2014 - 2023", "", ""]), over=[(0, 0, 2)])
    read = extract_text(str(path))
    jobs = [{**JOBS[0], "start_date": "2014", "end_date": "2023"}, undated(JOBS[1]), undated(JOBS[2])]
    report = apply_table_rows({}, {"experience": jobs}, read.tables, read.table_cells)
    assert report["jobs_in_tables"] == []
    assert [(entry["field"], entry["what"], entry["found"]) for entry in report["not_as_their_rows"]] == [
        ("experience[1]", "no dates", "2014 - 2023"), ("experience[2]", "no dates", "2014 - 2023")]
    # With the period on each of them, all three are as their rows write them.
    dated = [{**job, "start_date": "2014", "end_date": "2023"} for job in JOBS]
    assert apply_table_rows({}, {"experience": dated}, read.tables, read.table_cells)["not_as_their_rows"] == []


def test_two_jobs_that_swapped_dates_under_one_label_do_not_pass():
    table = cells([("Employment", 3), "Marlow Freight", "Dock Planner", "2020 - 2023"],
                  ["Tessel Dairy", "Route Clerk", "2017 - 2020"],
                  ["Quillon Works", "Yard Hand", "2014 - 2017"])
    assert compared(JOBS, table)["not_as_their_rows"] == []
    swapped = [{**JOBS[0], "start_date": "2017", "end_date": "2020"}, {**JOBS[1], "start_date": "2020", "end_date": "2023"}, JOBS[2]]
    found = compared(swapped, table)["not_as_their_rows"]
    assert [(entry["field"], entry["what"], entry["value"], entry["found"]) for entry in found] == [
        ("experience[0]", "other dates", "2017 - 2020", "2020 - 2023"),
        ("experience[1]", "other dates", "2020 - 2023", "2017 - 2020")]
    assert all(entry["over"] is False for entry in found)


def test_a_job_left_out_of_the_result_does_not_pass():
    report = compared(JOBS[:2], PLAIN)
    assert report["jobs_in_tables"] == []
    assert report["not_as_their_rows"] == [{"what": "no job", "value": "", "found": "", "line": "Quillon Works | Yard Hand | 2014 - 2017"}]


def test_a_title_and_an_employer_from_different_rows_are_named():
    mixed = [JOBS[0], {**JOBS[1], "company": "Quillon Works"}, {**JOBS[2], "company": "Tessel Dairy"}]
    report = compared(mixed[:2], PLAIN)
    assert report["jobs_in_tables"] == []
    assert report["not_as_their_rows"] == [
        {"field": "experience[1]", "label": "Route Clerk at Quillon Works", "what": "different rows", "value": "2017 - 2020",
         "line": "Tessel Dairy | Route Clerk | 2017 - 2020", "found": "Quillon Works | Yard Hand | 2014 - 2017"}]


def test_dates_a_row_does_not_write_are_named():
    table = cells(["Marlow Freight", "Dock Planner"], ["Tessel Dairy", "Route Clerk"], ["Quillon Works", "Yard Hand"])
    found = compared(JOBS[:1] + [undated(JOBS[1]), undated(JOBS[2])], table)["not_as_their_rows"]
    assert found == [{"field": "experience[0]", "label": "Dock Planner at Marlow Freight", "what": "other dates", "value": "2020 - 2023",
                      "found": "", "over": False, "line": "Marlow Freight | Dock Planner"}]


def test_an_employer_written_once_beside_two_roles_is_each_roles_employer():
    table = cells([("Marlow Freight", 2), "Dock Planner", "2020 - 2023"], ["Route Clerk", "2017 - 2020"],
                  ["Quillon Works", "Yard Hand", "2014 - 2017"])
    jobs = [JOBS[0], {**JOBS[1], "company": "Marlow Freight"}, JOBS[2]]
    report = compared(jobs, table)
    assert report["jobs_in_tables"] == [] and report["not_as_their_rows"] == [] and report["table_jobs_compared"] == 3


def test_a_month_the_row_writes_is_the_jobs_date_however_it_is_written():
    table = cells(["Marlow Freight", "Dock Planner", "03/2020 - Present"], ["Tessel Dairy", "Route Clerk", "June 2017 - Feb 2020"],
                  ["Quillon Works", "Yard Hand", "2014 - 2017"])
    jobs = [{**JOBS[0], "start_date": "Mar 2020", "end_date": "Present"}, {**JOBS[1], "start_date": "Jun 2017", "end_date": "02/2020"}, JOBS[2]]
    assert compared(jobs, table)["not_as_their_rows"] == []
    jobs[1]["end_date"] = "03/2020"
    assert [entry["what"] for entry in compared(jobs, table)["not_as_their_rows"]] == ["other dates"]


# ------------------------------------------- when in doubt, the table is named as before --

def blanket_stays(jobs, table):
    report = compared(jobs, table)
    return bool(report["jobs_in_tables"]) and report["not_as_their_rows"] == [] and report["table_jobs_compared"] == 0


def test_a_row_that_holds_two_jobs_keeps_the_table_named():
    table = cells(["Marlow Freight", "Dock Planner", "2020 - 2023", "Tessel Dairy", "Route Clerk", "2017 - 2020"],
                  ["Quillon Works", "Yard Hand", "2014 - 2017"])
    assert blanket_stays(JOBS, table)


def test_a_table_marked_unsure_keeps_the_table_named():
    assert blanket_stays(JOBS, {**PLAIN, "unsure": True})


def test_a_job_with_no_employer_to_look_for_keeps_the_table_named():
    jobs = [JOBS[0], {**JOBS[1], "company": None}, JOBS[2]]
    assert blanket_stays(jobs, PLAIN)


def test_a_job_whose_row_cannot_be_told_keeps_the_table_named():
    # "Route Clerk" twice in the table, and neither row with this employer.
    table = cells(["Marlow Freight", "Dock Planner", "2020 - 2023"], ["Tessel Dairy", "Route Clerk", "2017 - 2020"],
                  ["Quillon Works", "Route Clerk", "2014 - 2017"])
    jobs = [JOBS[0], {**JOBS[1], "company": "Harrow Lane Bakery"}, {**JOBS[2], "title": "Route Clerk"}]
    assert blanket_stays(jobs, table)


def test_a_word_cell_merged_down_keeps_the_table_named(tmp_path):
    read = extract_text(str(word_table(tmp_path / "merged.docx", ["2014 - 2023", "", ""], merged_down=True)))
    jobs = [{**JOBS[0], "start_date": "2014", "end_date": "2023"}, undated(JOBS[1]), undated(JOBS[2])]
    report = apply_table_rows({}, {"experience": jobs}, read.tables, read.table_cells)
    assert report["jobs_in_tables"][0]["count"] == 3 and report["not_as_their_rows"] == []


def test_a_plain_word_table_is_compared(tmp_path):
    read = extract_text(str(word_table(tmp_path / "plain.docx", ["2020 - 2023", "2017 - 2020", "2014 - 2017"])))
    report = apply_table_rows({}, {"experience": JOBS}, read.tables, read.table_cells)
    assert report["jobs_in_tables"] == [] and report["not_as_their_rows"] == [] and report["table_jobs_compared"] == 3


# ------------------------------------------- in the report, and after a person mends it --

def test_a_named_job_is_something_to_look_at_and_a_table_that_checks_out_is_not():
    def report_for(jobs):
        # A report of the check that found nothing, as the parser has it
        # when it adds what the file's tables say.
        clean = {"ok": True, "checked": 12, "changed": [], "not_found": [], "misplaced": [], "missing": []}
        return apply_table_rows(clean, {"experience": jobs}, [strings(PLAIN)], [PLAIN])

    report = report_for(JOBS)
    assert report["ok"] is True and report["jobs_in_tables"] == [] and report["table_jobs_compared"] == 3
    report = report_for([JOBS[0], {**JOBS[1], "start_date": "2016"}, JOBS[2]])
    assert [entry["what"] for entry in report["not_as_their_rows"]] == ["other dates"]
    assert report["ok"] is False


def test_an_entry_stops_holding_once_the_job_is_as_its_row_writes_it():
    table = cells([("2014 - 2023", 3), "Marlow Freight", "Dock Planner"], ["Tessel Dairy", "Route Clerk"], ["Quillon Works", "Yard Hand"])
    jobs = [{**JOBS[0], "start_date": "2014", "end_date": "2023"}, undated(JOBS[1]), undated(JOBS[2])]
    entry = compared(jobs, table)["not_as_their_rows"][0]
    assert still_not_as_its_row(entry, {"experience": jobs})
    jobs[1] = {**jobs[1], "start_date": "2014", "end_date": "2023"}
    assert not still_not_as_its_row(entry, {"experience": jobs})
    jobs[1] = {**jobs[1], "start_date": "2011", "end_date": "2023"}
    assert still_not_as_its_row(entry, {"experience": jobs})
    left_out = compared(JOBS[:2], PLAIN)["not_as_their_rows"][0]
    assert still_not_as_its_row(left_out, {"experience": JOBS[:2]}) and not still_not_as_its_row(left_out, {"experience": JOBS})


# ------------------------------------------- a date dropped from a job --

def with_dates(at, **dates):
    return [{**undated(job), **dates} if n == at else job for n, job in enumerate(JOBS)]


def test_a_job_that_kept_its_start_and_lost_its_end_does_not_pass():
    found = compared(with_dates(1, start_date="2017"), PLAIN)["not_as_their_rows"]
    assert found == [{"field": "experience[1]", "label": "Route Clerk at Tessel Dairy", "what": "fewer dates", "value": "2017",
                      "found": "2017 - 2020", "over": False, "line": "Tessel Dairy | Route Clerk | 2017 - 2020"}]
    assert compared(with_dates(1, end_date="2020"), PLAIN)["not_as_their_rows"][0]["what"] == "fewer dates"


def test_present_dropped_from_a_job_does_not_pass():
    table = cells(["Marlow Freight", "Dock Planner", "2020 - Present"], ["Tessel Dairy", "Route Clerk", "2017 - 2020"],
                  ["Quillon Works", "Yard Hand", "2014 - 2017"])
    assert compared(with_dates(0, start_date="2020", end_date="Present"), table)["not_as_their_rows"] == []
    found = compared(with_dates(0, start_date="2020"), table)["not_as_their_rows"]
    assert [(entry["field"], entry["what"], entry["value"], entry["found"]) for entry in found] == [
        ("experience[0]", "fewer dates", "2020", "2020 - Present")]


def test_an_end_date_in_a_cell_of_its_own_that_the_job_lost_does_not_pass():
    table = cells(["Employer", "Position", "From", "To"], ["Marlow Freight", "Dock Planner", "2020", "Present"],
                  ["Tessel Dairy", "Route Clerk", "2017", "2020"], ["Quillon Works", "Yard Hand", "2014", "2017"])
    jobs = [{**JOBS[0], "end_date": "Present"}, JOBS[1], JOBS[2]]
    assert compared(jobs, table)["not_as_their_rows"] == []
    jobs[1] = {**undated(JOBS[1]), "start_date": "2017"}
    found = compared(jobs, table)["not_as_their_rows"]
    assert [(entry["field"], entry["what"], entry["found"]) for entry in found] == [("experience[1]", "fewer dates", "2020")]
    # "Present" in a cell of its own is the first job's end date: without it, that job has fewer dates too.
    jobs[0] = undated(JOBS[0]) | {"start_date": "2020"}
    assert [entry["field"] for entry in compared(jobs, table)["not_as_their_rows"]] == ["experience[0]", "experience[1]"]


def test_a_year_in_a_cell_of_duties_or_in_an_employers_name_raises_nothing():
    duties = "Took over the night dock in 2021 and rebuilt the 2019 rota for all three sheds and both yards"
    table = cells(["Marlow Freight", "Dock Planner", "2020 - 2023", duties],
                  ["Tessel Dairy 2000 Ltd", "Route Clerk", "2017 - 2020", "Planned the 2017 winter routes"],
                  ["Quillon Works", "Yard Hand", "2014 - 2017", "Kept the yard"])
    jobs = [JOBS[0], {**JOBS[1], "company": "Tessel Dairy 2000 Ltd"}, JOBS[2]]
    report = compared(jobs, table)
    assert report["not_as_their_rows"] == [] and report["table_jobs_compared"] == 3


def test_a_cell_ruled_over_several_rows_is_not_asked_for_all_its_dates():
    # One cell holds a lone year over a range, beside three jobs. Which
    # date is whose it does not say, so a job that has some of them passes.
    table = cells([("2013 2014 - 2023", 3), "Marlow Freight", "Dock Planner"], ["Tessel Dairy", "Route Clerk"], ["Quillon Works", "Yard Hand"])
    jobs = [{**undated(job), "start_date": "2014", "end_date": "2023"} for job in JOBS]
    assert compared(jobs, table)["not_as_their_rows"] == []


def test_a_word_for_now_in_a_cell_of_duties_is_no_date():
    table = cells(["Marlow Freight", "Dock Planner", "Currently leading the night shift and the weekend dock"],
                  ["Tessel Dairy", "Route Clerk", "Planned the winter routes"], ["Quillon Works", "Yard Hand", "Kept the yard"])
    report = compared([undated(job) for job in JOBS], table)
    assert report["not_as_their_rows"] == [] and report["jobs_in_tables"] == [] and report["table_jobs_compared"] == 3


def test_an_entry_about_a_cell_over_several_rows_goes_once_the_job_has_dates_it_writes():
    table = cells([("2013 2014 - 2023", 3), "Marlow Freight", "Dock Planner"], ["Tessel Dairy", "Route Clerk"], ["Quillon Works", "Yard Hand"])
    jobs = [{**JOBS[0], "start_date": "2014", "end_date": "2023"}, undated(JOBS[1]), undated(JOBS[2])]
    entry = compared(jobs, table)["not_as_their_rows"][0]
    assert entry["over"] is True and still_not_as_its_row(entry, {"experience": jobs})
    jobs[1] = {**jobs[1], "start_date": "2014", "end_date": "2023"}
    assert not still_not_as_its_row(entry, {"experience": jobs})
    # And one about the row's own date cell goes only when the job has all of it.
    lost = compared(with_dates(1, start_date="2017"), PLAIN)["not_as_their_rows"][0]
    assert still_not_as_its_row(lost, {"experience": with_dates(1, start_date="2017")})
    assert not still_not_as_its_row(lost, {"experience": JOBS})


# ------------------------------------------- a job that stands in two tables --

PROJECTS = cells(["Client", "Role", "Work"],
                 ["Tessel Dairy", "Route Clerk", "Planned the winter routes for the northern depots"],
                 ["Harrow Lane Bakery", "Driver", "Covered the early round"])


def in_both(jobs):
    """The jobs against the table of jobs and a list of projects under it
    that names one job's employer and title again, with no dates."""
    return apply_table_rows({}, {"experience": jobs}, [strings(PLAIN), strings(PROJECTS)], [PLAIN, PROJECTS])


def test_a_row_with_no_dates_does_not_vouch_for_a_job_whose_other_row_writes_them():
    report = in_both([JOBS[0], undated(JOBS[1]), JOBS[2]])
    assert report["jobs_in_tables"] == []
    assert report["not_as_their_rows"] == [
        {"field": "experience[1]", "label": "Route Clerk at Tessel Dairy", "what": "no dates", "value": "", "found": "2017 - 2020",
         "over": False, "line": "Tessel Dairy | Route Clerk | 2017 - 2020"}]


def test_a_job_in_two_tables_with_its_dated_rows_dates_passes():
    report = in_both(JOBS)
    assert report["jobs_in_tables"] == [] and report["not_as_their_rows"] == [] and report["table_jobs_compared"] == 3
    # And with fewer of them it is named by the row that writes them.
    found = in_both([JOBS[0], {**undated(JOBS[1]), "start_date": "2017"}, JOBS[2]])["not_as_their_rows"]
    assert [(entry["what"], entry["line"]) for entry in found] == [("fewer dates", "Tessel Dairy | Route Clerk | 2017 - 2020")]


def test_a_job_that_stands_only_in_a_table_with_no_dates_still_passes_undated():
    table = cells(["Marlow Freight", "Dock Planner"], ["Tessel Dairy", "Route Clerk"], ["Quillon Works", "Yard Hand"])
    report = compared([undated(job) for job in JOBS], table)
    assert report["jobs_in_tables"] == [] and report["not_as_their_rows"] == [] and report["table_jobs_compared"] == 3


def test_two_dated_rows_that_say_different_things_of_one_job_keep_the_table_named():
    # The job's dates are those of one of its two dated rows only: which
    # row is its own cannot be told, so nothing is claimed.
    again = cells(["Client", "Role", "When"], ["Tessel Dairy", "Route Clerk", "2018"], ["Harrow Lane Bakery", "Driver", "2016"])
    report = apply_table_rows({}, {"experience": [JOBS[0], {**undated(JOBS[1]), "start_date": "2018"}, JOBS[2]]},
                              [strings(PLAIN), strings(again)], [PLAIN, again])
    assert report["jobs_in_tables"] and report["not_as_their_rows"] == [] and report["table_jobs_compared"] == 0
