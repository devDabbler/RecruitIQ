"""Two made-up resumes that test wording the file corpus does not.

The file corpus (``evals/corpus``) scores jobs, dates, bullets, certifications
and projects. It does not look at how a clearance is worded or at the headings
a resume puts over its skills. Both can go wrong without any score moving:

* A clearance "held during service" comes out as the level alone. Printed in
  a profile, a clearance held years ago then reads as one held now.
* Skills listed under the resume's own labels ("Systems: ... | ...") lose the
  labels.
* A course named once comes out as both the degree and the field of study,
  and a rank as both the rank and the title.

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
]

CheckFn = Callable[[Dict[str, Any]], List[str]]
