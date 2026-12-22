"""How a persona's facts are worded on the page.

Shared by the file builder and the scorer so both agree on, for example, how
"2021-06" is printed for a given person ("Jun 2021", "06/2021", "June 2021").
"""
from __future__ import annotations

from typing import Any, Dict, List

MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTH = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def fmt_date(value: str, style: str) -> str:
    if value == "present":
        return "Present"
    if "-" not in value:
        return value
    year, month = value.split("-")
    m = int(month)
    if style == "mon_yyyy":
        return f"{MON[m - 1]} {year}"
    if style == "month_yyyy":
        return f"{MONTH[m - 1]} {year}"
    if style == "mm/yyyy":
        return f"{m:02d}/{year}"
    return year


def date_range(job: Dict[str, Any], persona: Dict[str, Any]) -> str:
    style = persona["date_style"]
    return f"{fmt_date(job['start'], style)}{persona['date_sep']}{fmt_date(job['end'], style)}"


def contact_items(p: Dict[str, Any]) -> List[str]:
    items = [p["location"], p["phone"], p["email"]]
    if p.get("linkedin"):
        items.append(p["linkedin"])
    return items


def degree_text(edu: Dict[str, Any]) -> str:
    degree, field = edu["degree"], edu.get("field") or ""
    if field and field.lower() not in degree.lower():
        return f"{degree} in {field}"
    return degree


def edu_line(edu: Dict[str, Any]) -> str:
    return f"{degree_text(edu)}, {edu['institution']}, {edu['year']}"


def cert_line(cert: Dict[str, Any]) -> str:
    parts = [cert["name"]]
    if cert.get("issuer"):
        parts.append(cert["issuer"])
    parts.append(cert["year"])
    return ", ".join(parts)


def project_line(project: Dict[str, Any]) -> str:
    return f"{project['name']}: {project['description']}"


def military_lines(p: Dict[str, Any]) -> List[str]:
    mil = p.get("military")
    if not mil:
        return []
    return [
        f"Branch: {mil['branch']}",
        f"Rank: {mil['rank']}",
        f"Clearance: {mil['clearance']}",
        "Awards: " + "; ".join(mil["awards"]),
    ]


def federal_lines(job: Dict[str, Any]) -> List[str]:
    """Extra lines a federal-style resume carries under each job."""
    lines = []
    if job.get("grade"):
        lines.append(f"Series and grade: {job['grade']}")
    if job.get("hours"):
        lines.append(f"Hours per week: {job['hours']}")
    if job.get("supervisor"):
        lines.append(f"Supervisor: {job['supervisor']}")
    return lines


def experience_heading(p: Dict[str, Any]) -> str:
    return "PROFESSIONAL EXPERIENCE" if p.get("military") else "EXPERIENCE"


def canonical_text(p: Dict[str, Any]) -> str:
    """The plain-text version of the resume. It is the .txt file in the
    corpus, and it is also what the scorer treats as "the original" when it
    asks whether a piece of parser output appears anywhere in the source."""
    out: List[str] = [p["name"], " | ".join(contact_items(p)), "", "SUMMARY", p["summary"], ""]
    if p.get("military"):
        out += ["MILITARY SERVICE", *military_lines(p), ""]
    out.append(experience_heading(p))
    for job in p["experience"]:
        out.append(f"{job['title']}, {job['company']}, {job['location']}")
        out.append(date_range(job, p))
        out += federal_lines(job)
        out += [f"- {b}" for b in job["bullets"]]
        out.append("")
    out.append("EDUCATION")
    out += [edu_line(e) for e in p["education"]]
    out.append("")
    if p["certifications"]:
        out.append("CERTIFICATIONS")
        out += [cert_line(c) for c in p["certifications"]]
        out.append("")
    if p["projects"]:
        out.append("PROJECTS")
        out += [project_line(pr) for pr in p["projects"]]
        out.append("")
    out.append("SKILLS")
    out.append(", ".join(p["skills"]))
    return "\n".join(out) + "\n"
