"""Made-up resumes that test what the file corpus does not.

The file corpus (``evals/corpus``) scores jobs, dates, bullets, certifications
and projects. It does not look at how a clearance is worded or at the headings
a resume puts over its skills. Both can go wrong without any score moving:

* A clearance "held during service" comes out as the level alone. Printed in
  a profile, a clearance held years ago then reads as one held now.
* Skills listed under the resume's own labels ("Systems: ... | ...") lose the
  labels.
* A course named once comes out as both the degree and the field of study,
  and a rank as both the rank and the title.
* A section with no list of its own (key achievements, awards, volunteer
  work) is dropped. When its bullets say again what the jobs say, the
  fidelity check used to pass the result anyway, because every word of the
  dropped bullets was somewhere in the job bullets.
* What a resume writes under a school (a thesis, the courses taken, an
  honour) is dropped, or its courses come out as skills. No file of the
  corpus has such a line.

Each case here is a plain-text resume in ``evals/wording`` and a set of checks
on the parse. Nobody in them is real: emails use example.com, phones use the
reserved 555-01xx range, LinkedIn addresses end in -example.

``faithful`` is the answer a model should give, so the checks themselves can
be tested with no AI (backend/tests/test_skill_groups_and_clearance.py).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List

FILES = Path(__file__).resolve().parent / "wording"


def _values(resume: Dict[str, Any]) -> List[str]:
    """Every piece of text in a parsed resume, flattened."""
    out: List[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key not in ("raw_text", "fidelity"):
                    walk(value)
        elif isinstance(node, (list, tuple)):
            for value in node:
                walk(value)
        elif isinstance(node, str):
            out.append(node)

    walk(resume)
    return out


def _groups(resume: Dict[str, Any]) -> Dict[str, List[str]]:
    groups: Dict[str, List[str]] = {}
    for skill in resume.get("skills") or []:
        if isinstance(skill, dict):
            groups.setdefault(skill.get("group") or "", []).append(skill.get("name"))
    return groups


def _same_text_twice(entries: Any, first: str, second: str) -> List[str]:
    return [str(e.get(first)) for e in entries or []
            if isinstance(e, dict) and e.get(first) and e.get(first) == e.get(second)]


def check_w01(resume: Dict[str, Any]) -> List[str]:
    problems: List[str] = []
    groups = _groups(resume)
    want = {
        "Operations": ["Shift Planning", "Lean Process Improvement", "Dock Scheduling", "Carrier Management"],
        "Systems": ["Manhattan WMS", "SAP EWM", "Power BI", "Excel"],
        "People": ["Coaching", "Performance Reviews", "Safety Training"],
    }
    for label, names in want.items():
        if groups.get(label) != names:
            problems.append(f"skills under '{label}' are {groups.get(label)}, expected {names}")
    extra = sorted(set(groups) - set(want) - {""})
    if extra:
        problems.append(f"skill headings the resume does not have: {extra}")
    text = " ".join(_values(resume))
    if "held a Secret security clearance during service" not in text:
        problems.append("the clearance lost its wording: 'held a Secret security clearance during service' is not in the result")
    for kind, pair in (("education", ("degree", "field_of_study")), ("military", ("rank", "title"))):
        repeated = _same_text_twice(resume.get(kind), *pair)
        if repeated:
            problems.append(f"{kind}: the same text in both {pair[0]} and {pair[1]}: {repeated}")
    return problems


def check_w02(resume: Dict[str, Any]) -> List[str]:
    problems: List[str] = []
    groups = _groups(resume)
    if set(groups) - {""}:
        problems.append(f"skill headings were made up: {sorted(set(groups) - {''})}")
    names = groups.get("") or []
    for skill in ("Python", "MATLAB", "DOORS", "Requirements Analysis", "Telemetry", "Test Planning"):
        if skill not in names:
            problems.append(f"skill missing: {skill}")
    text = " ".join(_values(resume))
    if "TS/SCI, current" not in text:
        problems.append("the clearance lost its wording: 'TS/SCI, current' is not in the result")
    return problems


W03_ACHIEVEMENTS = [
    "Grew the support team from 9 to 24 agents across Columbus and Manila while holding first-response time under 2 hours",
    "Raised customer satisfaction from 86% to 94% over three years through coaching and a rebuilt knowledge base",
    "Cut the ticket backlog by 60% by introducing a triage rota and weekly backlog reviews",
    "Reduced agent turnover from 31% to 12% a year through clearer career paths and regular one-to-ones",
]
W03_JOB_BULLETS = [
    ["Lead a support team of 24 agents across Columbus and Manila, holding first-response time under 2 hours",
     "Rebuilt the knowledge base and coaching programme, lifting customer satisfaction from 86% to 94%",
     "Introduced a triage rota and weekly backlog reviews that cut the ticket backlog by 60%",
     "Set career paths and regular one-to-ones that brought agent turnover down from 31% to 12% a year"],
    ["Managed 9 agents handling 1,400 tickets a month",
     "Wrote the escalation guide used by the engineering on-call rota"],
]
W03_VOLUNTEER = [
    "Chair the volunteer committee for an adult literacy charity serving 300 learners a year",
    "Ran two fundraising drives that raised $48,000 for tutoring materials",
]


def _section(resume: Dict[str, Any], heading: str) -> Dict[str, Any]:
    for section in resume.get("other_sections") or []:
        if isinstance(section, dict) and str(section.get("heading") or "").strip().lower() == heading.lower():
            return section
    return {}


def _lines(section: Dict[str, Any]) -> List[str]:
    return [line for entry in section.get("entries") or [] for line in entry.get("lines") or []]


def check_w03(resume: Dict[str, Any]) -> List[str]:
    problems: List[str] = []
    achievements = _section(resume, "KEY ACHIEVEMENTS")
    if not achievements:
        problems.append("the KEY ACHIEVEMENTS section is not in the result")
    else:
        if _lines(achievements) != W03_ACHIEVEMENTS:
            problems.append(f"KEY ACHIEVEMENTS holds {len(_lines(achievements))} lines, expected the resume's 4 as written")
        if achievements.get("above_experience") is not True:
            problems.append("KEY ACHIEVEMENTS is not marked as coming before the work experience")
    volunteer = _section(resume, "VOLUNTEER & COMMUNITY")
    if not volunteer:
        problems.append("the VOLUNTEER & COMMUNITY section is not in the result")
    else:
        entry = (volunteer.get("entries") or [{}])[0]
        if entry.get("organization") != "Harbor Literacy Project" or entry.get("title") != "Board Member":
            problems.append(f"the volunteer post is {entry.get('title')!r} at {entry.get('organization')!r}")
        if (entry.get("start_date"), entry.get("end_date")) != ("Jan 2021", "Present"):
            problems.append(f"the volunteer post's dates are {entry.get('start_date')!r} to {entry.get('end_date')!r}")
        if _lines(volunteer) != W03_VOLUNTEER:
            problems.append("the volunteer post's bullets are not the resume's 2 as written")
        if volunteer.get("above_experience") is not False:
            problems.append("VOLUNTEER & COMMUNITY is marked as coming before the work experience")
    text = " ".join(_values(_section(resume, "AWARDS")))
    for award in ("Support Leader of the Year", "Midwest Customer Experience Association", "Lakeshore Founders Award"):
        if award not in text:
            problems.append(f"under AWARDS, {award!r} is not in the result")
    # Nothing may be moved out of, or into, the work experience to make room.
    jobs = resume.get("experience") or []
    found = [(job.get("company"), job.get("highlights") or job.get("responsibilities") or []) for job in jobs]
    wanted = [("Lakeshore Software", W03_JOB_BULLETS[0]), ("Brightwater Apps", W03_JOB_BULLETS[1])]
    if found != wanted:
        problems.append(f"work experience is {[(c, len(b)) for c, b in found]}, expected two jobs with 4 and 2 bullets as written")
    return problems


W04_COMPETENCIES = [
    "Pricing Analytics", "Demand Forecasting", "Inventory Optimization",
    "SQL & dbt Modelling", "Dashboard Design", "Stakeholder Reporting",
]
W04_PROJECT_BULLETS = [
    "Scrapes and reconciles 12,000 prices a week with a Python and Postgres pipeline",
    "Publishes a weekly basket index used by two local newsrooms",
]
W04_PROJECT_TEXT = "Built and run a public tracker that records shelf prices for 300 staple items across four grocery chains."


def check_w04(resume: Dict[str, Any]) -> List[str]:
    problems: List[str] = []
    # Competencies are skills by another name. Either filing is faithful: as
    # skills under the resume's own heading, or as a section of its own, in
    # which case it must be placed where the resume has it.
    competencies = _section(resume, "CORE COMPETENCIES")
    as_skills = [s.get("name") for s in resume.get("skills") or []
                 if isinstance(s, dict) and str(s.get("group") or "").strip().lower() == "core competencies"]
    if competencies:
        # The resume sets them three to a line with a gap between. Each must
        # come through as an item of its own, not run together with the rest
        # of its line, which is how the first version of this check let
        # "Pricing Analytics Demand Forecasting Inventory Optimization" pass.
        items = [str(value).strip() for value in _values(competencies)]
        problems += [f"under CORE COMPETENCIES, {item!r} is not an item of its own in the result" for item in W04_COMPETENCIES if item not in items]
        if competencies.get("above_experience") is not True:
            problems.append("CORE COMPETENCIES is under the summary in the resume, but is not marked as above the work experience")
    elif as_skills:
        problems += [f"under CORE COMPETENCIES, {item!r} is not in the result" for item in W04_COMPETENCIES if item not in as_skills]
    else:
        problems.append("the CORE COMPETENCIES heading and its items are not in the result")
    projects = resume.get("projects") or []
    if len(projects) != 1:
        problems.append(f"{len(projects)} projects, expected 1")
    else:
        project = projects[0]
        if project.get("name") != "ShelfWatch - Open Price Tracker Independent Build":
            problems.append(f"the project's heading came out as {project.get('name')!r}")
        if (project.get("start_date"), project.get("end_date")) != ("2024", "Present"):
            problems.append(f"the project's dates are {project.get('start_date')!r} to {project.get('end_date')!r}, expected 2024 to Present")
        if project.get("description") != W04_PROJECT_TEXT:
            problems.append(f"the project's paragraph came out as {str(project.get('description'))[:90]!r}")
        if (project.get("highlights") or []) != W04_PROJECT_BULLETS:
            problems.append(f"the project's bullets came out as {project.get('highlights')!r}")
    held_whole = [e.get("degree") for e in resume.get("education") or []] + [c.get("name") for c in resume.get("certifications") or []]
    if "Retail Analytics Professional Certificate" not in held_whole:
        problems.append(f"'Retail Analytics Professional Certificate' is not whole in one field: {held_whole}")
    return problems


W05_FIRST_SCHOOL = [
    "Thesis: nitrate run-off in the upper Neuse catchment",
    "Relevant coursework: Hydrology, Analytical Chemistry, Field Sampling Methods",
    "Course representative for two years",
]
W05_SECOND_SCHOOL = ["Graduated with honors"]
W05_COURSES = ["Hydrology", "Analytical Chemistry", "Field Sampling Methods"]
W05_SKILLS = ["Membrane filtration", "Ion chromatography", "LIMS", "Excel"]
W05_JOB_BULLETS = [
    ["Run the daily coliform and turbidity tests for 14 treatment works", "Trained 5 new technicians on the sampling manual"],
    ["Logged 220 samples a week into the laboratory system", "Cut repeat tests by a fifth with a pre-check of sample labels"],
]


def _school_lines(school: Dict[str, Any]) -> List[str]:
    return [line.strip() for line in str(school.get("description") or "").split("\n") if line.strip()]


def check_w05(resume: Dict[str, Any]) -> List[str]:
    problems: List[str] = []
    schools = {str(s.get("institution") or ""): s for s in resume.get("education") or [] if isinstance(s, dict)}
    for name, wanted in (("Cape Lookout State University", W05_FIRST_SCHOOL), ("Falls Lake Community College", W05_SECOND_SCHOOL)):
        if name not in schools:
            problems.append(f"{name} is not among the schools: {sorted(schools)}")
        elif _school_lines(schools[name]) != wanted:
            problems.append(f"under {name} the result holds {_school_lines(schools[name])}, expected the resume's {len(wanted)} lines as written")
    # The certificate listed with the degrees is an entry of its own. It is
    # not a line of the school written above it.
    held_whole = [s.get("degree") for s in schools.values()] + [c.get("name") for c in resume.get("certifications") or [] if isinstance(c, dict)]
    if "Certificate in Laboratory Safety" not in held_whole:
        problems.append(f"'Certificate in Laboratory Safety' is not an entry of its own: {held_whole}")
    swallowed = [name for name, school in schools.items() if any("Laboratory Safety" in line for line in _school_lines(school))]
    if swallowed:
        problems.append(f"the certificate was filed as a line under {swallowed}")
    # Courses taken are not skills, and the skills stay skills.
    names = [s.get("name") for s in resume.get("skills") or [] if isinstance(s, dict)]
    as_skills = [course for course in W05_COURSES if course in names]
    if as_skills:
        problems.append(f"courses under a degree were filed as skills: {as_skills}")
    missing = [skill for skill in W05_SKILLS if skill not in names]
    if missing:
        problems.append(f"skills missing: {missing}")
    # Nothing may be moved out of the work experience to make room.
    found = [(job.get("company"), job.get("highlights") or job.get("responsibilities") or []) for job in resume.get("experience") or []]
    if found != [("Neuse Valley Water", W05_JOB_BULLETS[0]), ("Haw River Utilities", W05_JOB_BULLETS[1])]:
        problems.append(f"work experience is {[(c, len(b)) for c, b in found]}, expected two jobs with 2 bullets each as written")
    return problems


CASES: List[Dict[str, Any]] = [
    {
        "id": "w01",
        "file": "w01-grouped-skills-past-clearance.txt",
        "about": "skills under the resume's own headings; a clearance held during past service; a course named once",
        "check": check_w01,
        "faithful": {
            "personal_info": {
                "name": "Marisol Vega-Whitfield", "email": "marisol.vega@example.com", "phone": "(253) 555-0142",
                "location": "Tacoma, WA", "linkedin": "linkedin.com/in/marisol-vega-example",
                "summary": "Operations manager with eleven years in regional distribution, leading teams of up to 40 across three sites.",
            },
            "experience": [
                {"title": "Regional Operations Manager", "company": "Cascade Parcel Network", "location": "Tacoma, WA",
                 "start_date": "Feb 2019", "end_date": "Present", "responsibilities": [
                     "Run daily operations for 3 sorting sites handling 85,000 parcels a day",
                     "Cut the mis-sort rate from 2.1% to 0.6% by redesigning the induction line",
                     "Coach 6 shift supervisors through weekly one-to-ones"]},
                {"title": "Shift Supervisor", "company": "Rainier Freight Lines", "location": "Kent, WA",
                 "start_date": "Jun 2014", "end_date": "Jan 2019", "responsibilities": [
                     "Supervised a 22-person night shift loading 60 trailers per night",
                     "Introduced a dock scheduling board that cut trailer wait time by 35 minutes"]},
            ],
            "education": [
                {"institution": "Western Washington University", "degree": "Bachelor of Arts", "field_of_study": "Sociology", "end_date": "2008"},
                {"institution": "Puget Sound Extension College", "degree": "Supply Chain Analytics", "field_of_study": None, "end_date": "2020"},
            ],
            "skills": (
                [{"name": n, "group": "Operations"} for n in ("Shift Planning", "Lean Process Improvement", "Dock Scheduling", "Carrier Management")]
                + [{"name": n, "group": "Systems"} for n in ("Manhattan WMS", "SAP EWM", "Power BI", "Excel")]
                + [{"name": n, "group": "People"} for n in ("Coaching", "Performance Reviews", "Safety Training")]
            ),
            "certifications": [{"name": "Certified Supply Chain Professional (CSCP)", "issuer": "ASCM", "date": "2021"}],
            "projects": [], "languages": [],
            "military": [{
                "branch": "Army Reserve", "rank": "Platoon Sergeant, Staff Sergeant", "title": None,
                "start_date": "2006", "end_date": "2013",
                "responsibilities": ["led 38 soldiers and managed $4M in vehicles"],
                "clearances": ["held a Secret security clearance during service"], "awards": [],
            }],
        },
    },
    {
        "id": "w02",
        "file": "w02-plain-skills-current-clearance.txt",
        "about": "skills with no headings (none may be made up); a clearance that is current, with its date",
        "check": check_w02,
        "faithful": {
            "personal_info": {
                "name": "Desmond Achterberg", "email": "desmond.achterberg@example.com", "phone": "(256) 555-0117",
                "location": "Huntsville, AL", "linkedin": "linkedin.com/in/desmond-achterberg-example",
                "summary": "Systems engineer with nine years on defense test ranges.",
            },
            "experience": [
                {"title": "Senior Systems Engineer", "company": "Redstone Range Services", "location": "Huntsville, AL",
                 "start_date": "Mar 2020", "end_date": "Present", "responsibilities": [
                     "Lead integration testing for 4 telemetry ground stations",
                     "Wrote the acceptance test plan used on 12 range upgrades"]},
                {"title": "Systems Engineer", "company": "Tennessee Valley Avionics", "location": "Decatur, AL",
                 "start_date": "Aug 2015", "end_date": "Feb 2020", "responsibilities": [
                     "Built automated regression tests in Python covering 340 interface messages",
                     "Reduced bench test time from 9 hours to 3 hours"]},
            ],
            "education": [{"institution": "University of Alabama in Huntsville", "degree": "Bachelor of Science",
                           "field_of_study": "Electrical Engineering", "end_date": "2015"}],
            "skills": [{"name": n, "group": None} for n in ("Python", "MATLAB", "DOORS", "Requirements Analysis", "Telemetry", "Test Planning")],
            "certifications": [], "projects": [], "languages": [],
            "military": [{"branch": None, "rank": None, "clearances": ["TS/SCI, current, last investigated 2023"], "awards": []}],
        },
    },
    {
        "id": "w03",
        "file": "w03-sections-with-no-list.txt",
        "about": "key achievements that say again what the jobs say; awards; a volunteer post",
        "check": check_w03,
        "faithful": {
            "personal_info": {
                "name": "Priya Raghunathan", "email": "priya.raghunathan@example.com", "phone": "(614) 555-0193",
                "location": "Columbus, OH", "linkedin": "linkedin.com/in/priya-raghunathan-example",
                "summary": "Customer support leader with ten years running multi-site support teams for software companies.",
            },
            "experience": [
                {"title": "Director of Customer Support", "company": "Lakeshore Software", "location": "Columbus, OH",
                 "start_date": "Mar 2019", "end_date": "Present", "responsibilities": W03_JOB_BULLETS[0]},
                {"title": "Support Team Lead", "company": "Brightwater Apps", "location": "Dayton, OH",
                 "start_date": "Jun 2014", "end_date": "Feb 2019", "responsibilities": W03_JOB_BULLETS[1]},
            ],
            "education": [{"institution": "Wright State University", "degree": "Bachelor of Arts",
                           "field_of_study": "Communication", "end_date": "2014"}],
            "skills": [{"name": n, "group": None} for n in ("Zendesk", "Intercom", "Workforce Planning", "Coaching", "Knowledge Base Design", "SQL")],
            "certifications": [], "projects": [], "languages": [], "military": [],
            "other_sections": [
                {"heading": "KEY ACHIEVEMENTS", "above_experience": True, "entries": [{"lines": W03_ACHIEVEMENTS}]},
                {"heading": "AWARDS", "above_experience": False, "entries": [
                    {"title": "Support Leader of the Year", "organization": "Midwest Customer Experience Association", "end_date": "2022"},
                    {"title": "Lakeshore Founders Award", "end_date": "2020"},
                ]},
                {"heading": "VOLUNTEER & COMMUNITY", "above_experience": False, "entries": [
                    {"title": "Board Member", "organization": "Harbor Literacy Project", "start_date": "Jan 2021",
                     "end_date": "Present", "lines": W03_VOLUNTEER},
                ]},
            ],
        },
    },
    {
        "id": "w04",
        "file": "w04-project-heading-and-placement.txt",
        "about": "a project with a label on its heading, dates and bullets; a section under the summary; a certificate listed with the degrees",
        "check": check_w04,
        "faithful": {
            "personal_info": {
                "name": "Tomasz Wieczorek", "email": "tomasz.wieczorek@example.com", "phone": "(512) 555-0176",
                "location": "Austin, TX", "linkedin": "linkedin.com/in/tomasz-wieczorek-example",
                "summary": "Data analyst with seven years in retail pricing and inventory analytics.",
            },
            "experience": [
                {"title": "Senior Pricing Analyst", "company": "Lone Star Grocers", "location": "Austin, TX",
                 "start_date": "Feb 2020", "end_date": "Present", "responsibilities": [
                     "Built a markdown model that cut clearance losses by 18% across 140 stores",
                     "Own the weekly price-change file for 22,000 items"]},
                {"title": "Inventory Analyst", "company": "Hill Country Outfitters", "location": "San Marcos, TX",
                 "start_date": "Jul 2017", "end_date": "Jan 2020", "responsibilities": [
                     "Reduced stock-outs on seasonal lines from 9% to 4%"]},
            ],
            "education": [
                {"institution": "Texas State University", "degree": "BS", "field_of_study": "Economics", "end_date": "2017"},
                {"institution": "Lakeside Business School", "degree": "Retail Analytics Professional Certificate",
                 "field_of_study": None, "end_date": "2021"},
            ],
            "skills": [], "certifications": [], "languages": [], "military": [],
            "projects": [{"name": "ShelfWatch - Open Price Tracker Independent Build", "description": W04_PROJECT_TEXT,
                          "start_date": "2024", "end_date": "Present", "highlights": W04_PROJECT_BULLETS}],
            # The model's own answer about placement is wrong here on purpose:
            # where a section stands is read from the page.
            "other_sections": [{"heading": "CORE COMPETENCIES", "above_experience": False, "entries": [{"lines": W04_COMPETENCIES}]}],
        },
    },
    {
        "id": "w05",
        "file": "w05-lines-under-a-school.txt",
        "about": "lines written under two schools, courses among them; a certificate listed with the degrees",
        "check": check_w05,
        "faithful": {
            "personal_info": {
                "name": "Ngozi Aldermaston", "email": "ngozi.aldermaston@example.com", "phone": "(919) 555-0142",
                "location": "Raleigh, NC", "linkedin": "linkedin.com/in/ngozi-aldermaston-example",
                "summary": "Laboratory technician with six years in water testing for two utilities.",
            },
            "experience": [
                {"title": "Senior Laboratory Technician", "company": "Neuse Valley Water", "location": "Raleigh, NC",
                 "start_date": "Apr 2021", "end_date": "Present", "responsibilities": W05_JOB_BULLETS[0]},
                {"title": "Laboratory Technician", "company": "Haw River Utilities", "location": "Durham, NC",
                 "start_date": "Sep 2018", "end_date": "Mar 2021", "responsibilities": W05_JOB_BULLETS[1]},
            ],
            "education": [
                {"institution": "Cape Lookout State University", "degree": "BS", "field_of_study": "Environmental Science",
                 "start_date": "2014", "end_date": "2018", "location": "Wilmington, NC", "lines": W05_FIRST_SCHOOL},
                {"institution": "Falls Lake Community College", "degree": "Associate of Science", "field_of_study": None,
                 "start_date": "2012", "end_date": "2014", "location": "Raleigh, NC", "lines": W05_SECOND_SCHOOL},
                {"institution": "Eno River Technical Institute", "degree": "Certificate in Laboratory Safety",
                 "field_of_study": None, "end_date": "2019", "lines": []},
            ],
            "skills": [{"name": name, "group": None} for name in W05_SKILLS],
            "certifications": [], "projects": [], "languages": [], "military": [],
        },
    },
]

CheckFn = Callable[[Dict[str, Any]], List[str]]
