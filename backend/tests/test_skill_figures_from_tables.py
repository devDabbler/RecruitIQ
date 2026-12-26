"""The figure beside a skill in a table: put after the skill in brackets,
with the table's own heading over it as the skills' label.

Seen on a real resume: a table of 21 skills, each with a number of years in
the cell beside it. Every skill was kept and not one figure. Telling the
model to keep them worked on made-up tables and not on the real one, so
the figure is read from the page in code: "6 | Python" makes the skill
"Python" into "Python (6)". What the 6 is, the table says once, in its row
of headings; that is read from the page too and made the label of those
skills.

No AI and no database. Everyone here is made up.
"""
import pytest

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract
from backend.utils.resume_parsing.fidelity import check_fidelity, figures_beside_skills, headings_over_skill_cells
from backend.utils.resume_parsing.result_builder import resume_from_extraction

HEAD = ["Priya Nandakumar", "Columbus, OH | priya.nandakumar@mailbox.test", ""]
JOB = ["EXPERIENCE", "Reporting Analyst | Scioto Freight | Mar 2019 - Present",
       "- Builds the weekly lane scorecards for four depots from the carrier data", ""]
FIRST = ["Years | Skill | Years | Skill", "6 | Python | 3 | Tableau", "4 | SQL Server | 2 | Airflow", "8 | Excel | 5 | Power BI",
         ".5 | Snowflake | 1 | dbt", "7+ | Access"]
AFTER = ["Skill | Years of Experience | Last Used", "Python | 6 | 2025", "SQL Server | 4 | 2025", "Crystal Reports | 3 | 2019",
         "Excel | 8 | 2025"]
LEVELS = ["Skill | Level", "Python | Advanced", "SQL Server | Advanced", "Tableau | Intermediate", "Airflow | Basic"]


def page(table):
    return "\n".join(HEAD + ["TECHNICAL SKILLS"] + list(table) + [""] + JOB) + "\n"


def answer(skills):
    return {
        "personal_info": {"name": "Priya Nandakumar", "email": "priya.nandakumar@mailbox.test", "location": "Columbus, OH"},
        "experience": [{"title": "Reporting Analyst", "company": "Scioto Freight", "start_date": "Mar 2019", "end_date": "Present",
                        "responsibilities": ["Builds the weekly lane scorecards for four depots from the carrier data"]}],
        "skills": [skill if isinstance(skill, dict) else {"name": skill} for skill in skills],
    }


def built(skills, text):
    return resume_from_extraction(ExtractionContract.model_validate(answer(skills)).model_dump(), text).to_dict()


def grouped(resume):
    return [(skill["name"], skill.get("group")) for skill in resume["skills"]]


BARE = ["Python", "Tableau", "SQL Server", "Airflow", "Excel", "Power BI", "Snowflake", "dbt", "Access"]
WITH = ["Python (6)", "Tableau (3)", "SQL Server (4)", "Airflow (2)", "Excel (8)", "Power BI (5)", "Snowflake (.5)", "dbt (1)",
        "Access (7+)"]


def test_a_skill_the_model_gave_bare_gets_the_figure_the_page_puts_beside_it():
    """What was seen: every skill of the table, and not one figure."""
    resume = built(BARE, page(FIRST))
    assert grouped(resume) == [(name, "Years") for name in WITH]
    report = check_fidelity(resume, page(FIRST))
    assert report["ok"] is True, report
    assert report["lost_from_tables"] == [] and report["skills_not_found"] == []


def test_a_figure_after_its_skill_and_a_year_after_that_go_in_together():
    resume = built(["Python", "SQL Server", "Crystal Reports", "Excel"], page(AFTER))
    assert grouped(resume) == [(name, "Years of Experience, Last Used") for name in
                               ("Python (6, 2025)", "SQL Server (4, 2025)", "Crystal Reports (3, 2019)", "Excel (8, 2025)")]
    assert check_fidelity(resume, page(AFTER))["ok"] is True


def test_a_table_of_figures_with_no_headings_still_gives_the_figures():
    resume = built(BARE[:6], page(FIRST[1:4]))
    assert grouped(resume) == [(name, None) for name in WITH[:6]]
    assert check_fidelity(resume, page(FIRST[1:4]))["ok"] is True


def test_the_same_skill_under_a_label_of_its_own_elsewhere_is_another_entry():
    text = page(FIRST) + "Languages: Python, VBA\n"
    skills = [{"name": "Python", "group": "Languages"}, {"name": "VBA", "group": "Languages"}] + BARE
    resume = built(skills, text)
    assert grouped(resume)[:3] == [("Python", "Languages"), ("VBA", "Languages"), ("Python (6)", "Years")]


def test_a_skill_the_model_put_under_the_tables_own_heading_gets_its_figure():
    resume = built([{"name": name, "group": "Years"} for name in BARE], page(FIRST))
    assert grouped(resume) == [(name, "Years") for name in WITH]


def test_a_skill_that_is_not_in_the_table_is_left_as_it_is():
    resume = built(BARE + ["Lane Scorecards"], page(FIRST))
    assert grouped(resume)[-1] == ("Lane Scorecards", None)


def test_a_figure_is_given_once():
    assert figures_beside_skills(page(FIRST), [("Python", None), ("Python", None)]) == {0: "Python (6)"}


def test_years_that_are_dates_are_not_figures():
    """Three jobs in a row with a year each side are not a table of skills."""
    text = "\n".join(HEAD + ["Planner | 2019 | 2021", "Analyst | 2016 | 2019", "Clerk | 2014 | 2016"]) + "\n"
    assert figures_beside_skills(text, [("Planner", None), ("Analyst", None), ("Clerk", None)]) == {}


def test_a_level_in_words_is_left_to_the_model():
    """"Advanced" could as well be another skill: code cannot tell."""
    assert figures_beside_skills(page(LEVELS), [("Python", None), ("SQL Server", None)]) == {}


def test_the_heading_over_the_figures_becomes_the_label_of_those_skills():
    names = ["Python (6)", "Tableau (3)", "SQL Server (4)", "Airflow (2)", "Excel (8)", "Power BI (5)", "Snowflake (.5)", "dbt (1)",
             "Access (7+)"]
    resume = built(names, page(FIRST))
    assert grouped(resume) == [(name, "Years") for name in names]
    report = check_fidelity(resume, page(FIRST))
    assert report["ok"] is True, report
    assert report["skills_not_found"] == [] and report["lost_from_tables"] == []


def test_two_columns_beside_a_skill_give_both_headings():
    names = ["Python (6, 2025)", "SQL Server (4, 2025)", "Crystal Reports (3, 2019)", "Excel (8, 2025)"]
    resume = built(names, page(AFTER))
    assert grouped(resume) == [(name, "Years of Experience, Last Used") for name in names]
    report = check_fidelity(resume, page(AFTER))
    assert report["ok"] is True, report


def test_a_level_in_the_next_cell_is_labelled_by_its_heading():
    names = ["Python (Advanced)", "SQL Server (Advanced)", "Tableau (Intermediate)", "Airflow (Basic)"]
    resume = built(names, page(LEVELS))
    assert grouped(resume) == [(name, "Level") for name in names]
    assert check_fidelity(resume, page(LEVELS))["ok"] is True


def test_a_table_with_no_row_of_headings_gives_no_label():
    resume = built(["Python (6)", "Tableau (3)", "SQL Server (4)", "Airflow (2)", "Excel (8)", "Power BI (5)"], page(FIRST[1:4]))
    assert {group for _name, group in grouped(resume)} == {None}
    assert check_fidelity(resume, page(FIRST[1:4]))["ok"] is True


def test_a_skill_that_already_has_a_label_keeps_it():
    skills = [{"name": "Python (6)", "group": "Languages"}, "Tableau (3)", "SQL Server (4)", "Airflow (2)", "Excel (8)", "Power BI (5)",
              "Snowflake (.5)", "dbt (1)", "Access (7+)"]
    text = page(FIRST) + "Languages: Python\n"
    resume = built(skills, text)
    assert grouped(resume)[0] == ("Python (6)", "Languages") and grouped(resume)[1] == ("Tableau (3)", "Years")


def test_a_skill_written_with_a_level_outside_any_table_is_left_alone():
    text = "\n".join(HEAD + ["SKILLS", "Python (advanced), Tableau (basic), Excel"] + [""] + JOB) + "\n"
    resume = built(["Python (advanced)", "Tableau (basic)", "Excel"], text)
    assert {group for _name, group in grouped(resume)} == {None}
    assert check_fidelity(resume, text)["ok"] is True


def test_a_figure_that_is_not_beside_the_skill_gives_no_label_and_is_not_on_the_page():
    """Python has 6 beside it, not 3."""
    resume = built(["Python (3)", "Tableau (3)", "SQL Server (4)", "Airflow (2)", "Excel (8)", "Power BI (5)", "Snowflake (.5)",
                    "dbt (1)", "Access (7+)"], page(FIRST))
    assert grouped(resume)[0] == ("Python (3)", None)
    report = check_fidelity(resume, page(FIRST))
    # 3 is on Python's line, so the name passes as words of that line; the
    # table check is the one that says the 6 is gone.
    assert [row["lost"] for entry in report["lost_from_tables"] for row in entry["rows"]] == [["6"]]


def test_a_figure_from_nowhere_is_a_skill_that_is_not_on_the_page():
    resume = built(["Python (9)", "Tableau (3)", "SQL Server (4)", "Airflow (2)", "Excel (8)", "Power BI (5)", "Snowflake (.5)",
                    "dbt (1)", "Access (7+)"], page(FIRST))
    assert check_fidelity(resume, page(FIRST))["skills_not_found"] == ["Python (9)"]


@pytest.mark.parametrize("table, names, want", [
    # A short last row under headings that repeat is read by its own width.
    (FIRST, ["Access (7+)"], {0: "Years"}),
    # A short row under headings that do not repeat could be one column out.
    (AFTER + ["Tableau | 2023"], ["Tableau (2023)"], {}),
    # A skill that is not in the table at all.
    (FIRST, ["COBOL (6)"], {}),
    # Nothing in brackets.
    (FIRST, ["Python"], {}),
])
def test_only_a_row_that_can_be_matched_to_its_headings_is_read(table, names, want):
    assert headings_over_skill_cells(page(table), names) == want


def test_a_grid_of_competencies_gives_no_labels():
    table = ["Lane Scorecards | Carrier Billing | Depot Planning", "Rate Audits | Fuel Surcharges | Dock Scheduling",
             "Claims Handling | Route Costing | Load Matching"]
    names = [cell for line in table for cell in line.split(" | ")]
    resume = built(names, page(table))
    assert {group for _name, group in grouped(resume)} == {None}
    assert check_fidelity(resume, page(table))["ok"] is True


def test_two_skills_that_differ_only_in_their_signs_each_get_their_own_figure():
    """"C#" and "C++" are one word once their signs are taken out."""
    table = ["Years | Skill | Years | Skill", "9 | C++ | 2 | C#", "4 | .NET | 6 | SQL", "3 | C | 1 | R"]
    resume = built(["C#", "C", "C++", "SQL", ".NET", "R"], page(table))
    assert grouped(resume) == [(name, "Years") for name in ("C# (2)", "C (3)", "C++ (9)", "SQL (6)", ".NET (4)", "R (1)")]
