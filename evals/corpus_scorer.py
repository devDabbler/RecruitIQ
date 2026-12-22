"""Scoring for the file-based parsing eval (evals/run_corpus_eval.py).

The older scorer (evals/scorer.py) checks eight summary fields. This one
checks what a resume formatter has to get right: every job's title, employer,
start date, end date and bullets, plus certifications and projects, and it
counts anything in the parser's output that is not in the original.

Two things are scored for each file:

``score_text``      did the facts survive text extraction? Each title,
                    employer, date range and bullet must appear in the
                    extracted text unbroken. "Leda team", "Bright Path" and a
                    bullet with sidebar words in the middle all fail.
``score_document``  is the final parse right? Jobs are paired with the truth
                    one to one, then each field is right or wrong. Wording
                    counts: a bullet that was reworded, cut short, merged with
                    its neighbour or filed under the wrong job is not correct.

Matching ignores case, punctuation and spacing between words. Nothing else is
forgiven, because the product promise is that the output matches the original.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Optional, Tuple

from evals.corpus import layout

# Fields that make up the headline number, in report order.
CORE_FIELDS = ["job_title", "job_employer", "job_start", "job_end", "bullets", "certifications", "projects"]
OTHER_FIELDS = ["contact", "education", "skills"]
ALL_FIELDS = CORE_FIELDS + OTHER_FIELDS
TEXT_FIELDS = ["titles", "employers", "dates", "bullets", "certifications", "projects"]
INVENTED_KINDS = ["jobs", "bullets", "certifications", "projects", "education"]
BULLET_OUTCOMES = ["exact", "near", "merged_or_split", "wrong_job", "changed", "missing"]

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_BULLET_MARK = re.compile(r"^[\s•‣◦⁃∙·▪●\-\*\+o]{1,3}\s+(?=\S)")


# ------------------------------------------------------------ normalising --

def norm(value: Any) -> str:
    """Lowercase words separated by single spaces; punctuation dropped."""
    s = unicodedata.normalize("NFKC", str(value or "")).lower()
    s = re.sub(r"[^\w]+", " ", s.replace("_", " "), flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip()


def ratio(a: Any, b: Any) -> float:
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return 0.0
    return SequenceMatcher(None, na, nb).ratio()


def contains(haystack: Any, needle: Any) -> bool:
    """True when the words of ``needle`` appear, in order and unbroken, in ``haystack``."""
    n = norm(needle)
    return bool(n) and f" {n} " in f" {norm(haystack)} "


def parse_date(value: Any) -> Any:
    """'present', (year, month), (year, None) or None."""
    if value is None:
        return None
    s = str(value).strip().lower()
    if not s:
        return None
    if re.search(r"present|current|now|ongoing|to date|today", s):
        return "present"
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s+((?:19|20)\d{2})\b", s)
    if m:
        return int(m.group(2)), _MONTHS[m.group(1)]
    m = re.search(r"\b((?:19|20)\d{2})[-/.](\d{1,2})(?:[-/.]\d{1,2})?\b", s)
    if m and 1 <= int(m.group(2)) <= 12:
        return int(m.group(1)), int(m.group(2))
    m = re.search(r"\b(\d{1,2})[-/.](?:\d{1,2}[-/.])?((?:19|20)\d{2})\b", s)
    if m and 1 <= int(m.group(1)) <= 12:
        return int(m.group(2)), int(m.group(1))
    m = re.search(r"\b((?:19|20)\d{2})\b", s)
    if m:
        return int(m.group(1)), None
    return None


def date_matches(truth: str, got: Any) -> bool:
    """The year must match, and the month too when the original gives one."""
    want, have = parse_date(truth), parse_date(got)
    if want is None or have is None:
        return False
    if want == "present" or have == "present":
        return want == have
    if want[0] != have[0]:
        return False
    return want[1] is None or want[1] == have[1]


def _strip_mark(text: Any) -> str:
    return _BULLET_MARK.sub("", str(text or "")).strip()


def _as_list(value: Any) -> List[str]:
    if not value:
        return []
    if isinstance(value, str):
        return [_strip_mark(line) for line in value.split("\n") if _strip_mark(line)]
    return [_strip_mark(v) for v in value if isinstance(v, str) and _strip_mark(v)]


def _name_of(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("name") or item.get("title") or "")
    return str(item or "")


# ------------------------------------------------------ reading the result --

def extracted_jobs(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every job in the final parse, civilian and military, in one shape."""
    jobs: List[Dict[str, Any]] = []
    for e in result.get("experience") or []:
        if not isinstance(e, dict):
            continue
        bullets = _as_list(e.get("highlights")) or _as_list(e.get("bullet_points")) or _as_list(e.get("description"))
        jobs.append({
            "title": e.get("title") or "", "company": e.get("company") or "",
            "start": e.get("start_date"), "end": e.get("end_date"), "bullets": bullets, "source": "experience",
        })
    for m in result.get("military") or []:
        if not isinstance(m, dict):
            continue
        bullets = _as_list(m.get("responsibilities")) or _as_list(m.get("description"))
        if not (m.get("title") or m.get("start_date") or m.get("end_date") or bullets):
            # Branch, rank, clearance and awards with no position, dates or
            # duties: a summary of service, which the personas also have. It
            # is not a job and must not be counted as an invented one.
            continue
        jobs.append({
            "title": m.get("title") or m.get("rank") or "",
            "company": m.get("branch") or m.get("organization") or "",
            "start": m.get("start_date"), "end": m.get("end_date"), "bullets": bullets, "source": "military",
        })
    return [j for j in jobs if norm(j["title"]) or norm(j["company"]) or j["bullets"]]


def _field_matches(got: Any, wanted: Iterable[str], optional: str = "") -> bool:
    """Exact after normalising, or the wanted words followed or preceded only
    by words from ``optional`` (a job's location, so "Acme, Austin, TX" still
    counts as the employer "Acme")."""
    g = norm(got)
    if not g:
        return False
    allowed = set(norm(optional).split())
    for w in wanted:
        wn = norm(w)
        if not wn:
            continue
        if g == wn:
            return True
        if f" {wn} " in f" {g} ":
            rest = f" {g} ".replace(f" {wn} ", " ", 1).split()
            if rest and all(tok in allowed for tok in rest):
                return True
    return False


def _pair_jobs(truth_jobs: List[Dict[str, Any]], got_jobs: List[Dict[str, Any]]) -> Dict[int, int]:
    """One-to-one pairing of truth jobs with parsed jobs, best matches first.
    A pair needs real evidence: the title or the employer has to be close."""
    candidates: List[Tuple[float, int, int]] = []
    for ti, t in enumerate(truth_jobs):
        titles = [t["title"], *t.get("title_aliases", [])]
        companies = [t["company"], *t.get("company_aliases", [])]
        for gi, g in enumerate(got_jobs):
            ts = max(ratio(x, g["title"]) for x in titles)
            cs = max(ratio(x, g["company"]) for x in companies)
            if any(contains(g["company"], x) for x in companies):
                cs = max(cs, 0.95)
            if ts < 0.75 and cs < 0.75:
                continue
            score = ts + cs
            if date_matches(t["start"], g["start"]):
                score += 0.3
            if date_matches(t["end"], g["end"]):
                score += 0.1
            if score >= 1.0:
                candidates.append((score, ti, gi))
    pairs: Dict[int, int] = {}
    used: set = set()
    for _score, ti, gi in sorted(candidates, reverse=True):
        if ti in pairs or gi in used:
            continue
        pairs[ti] = gi
        used.add(gi)
    return pairs


def _bullet_outcome(truth_bullet: str, own: List[str], elsewhere: List[str]) -> str:
    tn = norm(truth_bullet)
    own_n = [norm(b) for b in own]
    if tn in own_n:
        return "exact"
    best_own = max((SequenceMatcher(None, tn, b).ratio() for b in own_n), default=0.0)
    if best_own >= 0.9:
        return "near"
    if any(f" {tn} " in f" {b} " for b in own_n) or f" {tn} " in f" {' '.join(own_n)} ":
        return "merged_or_split"
    else_n = [norm(b) for b in elsewhere]
    if any(tn == b or f" {tn} " in f" {b} " or SequenceMatcher(None, tn, b).ratio() >= 0.9 for b in else_n):
        return "wrong_job"
    best_any = max((SequenceMatcher(None, tn, b).ratio() for b in own_n + else_n), default=0.0)
    return "changed" if best_any >= 0.6 else "missing"


def _source_lines(truth: Dict[str, Any]) -> List[str]:
    return [line.lstrip("- ").strip() for line in layout.canonical_text(truth).split("\n") if line.strip()]


def _supported(text: str, source_norm: str, source_lines: List[str]) -> bool:
    """Is this piece of output something the original says? Unbroken presence
    in the source counts, and so does being a recognisable (damaged or merged)
    version of one of its lines. Anything else was made up."""
    n = norm(text)
    if not n:
        return True
    if f" {n} " in f" {source_norm} ":
        return True
    return any(SequenceMatcher(None, n, norm(line)).ratio() >= 0.6 for line in source_lines)


# ------------------------------------------------------------ final result --

def empty_counts() -> Dict[str, List[int]]:
    return {f: [0, 0] for f in ALL_FIELDS}


def score_document(result: Optional[Dict[str, Any]], truth: Dict[str, Any]) -> Dict[str, Any]:
    """Score one final parse (``ResumeData.to_dict()``) against its persona.

    Returns counts as [correct, total] per field, a breakdown of what happened
    to each bullet, counts of invented items, and plain-English notes on every
    miss. ``result=None`` means the parser raised: everything counts as missed.
    """
    result = result or {}
    counts = empty_counts()
    bullets = {k: 0 for k in BULLET_OUTCOMES}
    invented = {k: 0 for k in INVENTED_KINDS}
    invented_skills = 0
    notes: List[str] = []

    source_lines = _source_lines(truth)
    source_norm = norm(layout.canonical_text(truth))

    # jobs ------------------------------------------------------------------
    truth_jobs = truth["experience"]
    got_jobs = extracted_jobs(result)
    pairs = _pair_jobs(truth_jobs, got_jobs)
    for ti, t in enumerate(truth_jobs):
        label = f"{t['title']} at {t['company']}"
        for f in ("job_title", "job_employer", "job_start", "job_end"):
            counts[f][1] += 1
        counts["bullets"][1] += len(t["bullets"])
        if ti not in pairs:
            notes.append(f"job missing: {label}")
            elsewhere = [b for g in got_jobs for b in g["bullets"]]
            for b in t["bullets"]:
                outcome = _bullet_outcome(b, [], elsewhere)
                bullets[outcome] += 1
            continue
        g = got_jobs[pairs[ti]]
        if _field_matches(g["title"], [t["title"], *t.get("title_aliases", [])]):
            counts["job_title"][0] += 1
        else:
            notes.append(f"title changed: {t['title']!r} -> {g['title']!r}")
        if _field_matches(g["company"], [t["company"], *t.get("company_aliases", [])], optional=t.get("location", "")):
            counts["job_employer"][0] += 1
        else:
            notes.append(f"employer changed for {t['title']}: {t['company']!r} -> {g['company']!r}")
        for field, key in (("job_start", "start"), ("job_end", "end")):
            if date_matches(t[key], g[key]):
                counts[field][0] += 1
            else:
                notes.append(f"{key} date wrong for {label}: {t[key]!r} -> {str(g[key])!r}")
        elsewhere = [b for gi, other in enumerate(got_jobs) if gi != pairs[ti] for b in other["bullets"]]
        for b in t["bullets"]:
            outcome = _bullet_outcome(b, g["bullets"], elsewhere)
            bullets[outcome] += 1
            if outcome == "exact":
                counts["bullets"][0] += 1
            else:
                notes.append(f"bullet {outcome.replace('_', ' ')} ({t['title']}): {b[:70]}")

    paired_got = set(pairs.values())
    for gi, g in enumerate(got_jobs):
        if gi not in paired_got:
            invented["jobs"] += 1
            notes.append(f"extra job not in the original: {g['title']!r} at {g['company']!r}")
        for b in g["bullets"]:
            if not _supported(b, source_norm, source_lines):
                invented["bullets"] += 1
                notes.append(f"bullet not in the original: {b[:70]}")

    # certifications and projects ---------------------------------------------
    for field, key in (("certifications", "certifications"), ("projects", "projects")):
        wanted = truth[key]
        got_names = [n for n in (_name_of(x) for x in result.get(key) or []) if norm(n)]
        matched: set = set()
        for w in wanted:
            counts[field][1] += 1
            aliases = [w["name"], *w.get("aliases", [])]
            # A very short alias ("A+" normalises to "a") must match the whole
            # name; longer ones may sit inside it ("PMP" in "PMP, 2023").
            hit = next(
                (i for i, n in enumerate(got_names)
                 if i not in matched
                 and any(norm(n) == norm(a) or (len(norm(a)) >= 3 and contains(n, a)) for a in aliases)),
                None,
            )
            if hit is None:
                notes.append(f"{field[:-1]} missing: {w['name']}")
            else:
                matched.add(hit)
                counts[field][0] += 1
        for i, n in enumerate(got_names):
            if i not in matched:
                invented[key] += 1
                notes.append(f"extra {field[:-1]} not in the original: {n!r}")

    # education ---------------------------------------------------------------
    got_edu = [e for e in result.get("education") or [] if isinstance(e, dict) and norm(e.get("institution"))]
    matched_edu: set = set()
    for w in truth["education"]:
        counts["education"][1] += 3
        hit = next(
            (i for i, e in enumerate(got_edu)
             if i not in matched_edu and (contains(e.get("institution"), w["institution"]) or ratio(e.get("institution"), w["institution"]) >= 0.9)),
            None,
        )
        if hit is None:
            notes.append(f"education missing: {w['institution']}")
            continue
        matched_edu.add(hit)
        e = got_edu[hit]
        counts["education"][0] += 1
        degree_text = norm(f"{e.get('degree') or ''} {e.get('field_of_study') or ''}").replace(" ", "")
        if any(norm(a).replace(" ", "") in degree_text for a in w["degree_aliases"]):
            counts["education"][0] += 1
        else:
            notes.append(f"degree wrong for {w['institution']}: {w['degree']!r} -> {e.get('degree')!r}")
        years = {d[0] for d in (parse_date(e.get("end_date")), parse_date(e.get("start_date"))) if isinstance(d, tuple)}
        if int(w["year"]) in years:
            counts["education"][0] += 1
        else:
            notes.append(f"year wrong for {w['institution']}: {w['year']} -> {e.get('end_date')!r}")
    for i, e in enumerate(got_edu):
        if i not in matched_edu:
            invented["education"] += 1
            notes.append(f"extra education not in the original: {e.get('institution')!r}")

    # contact -----------------------------------------------------------------
    personal = result.get("personal_info") or {}
    checks = [
        ("name", norm(personal.get("name")) == norm(truth["name"])),
        ("email", str(personal.get("email") or "").strip().lower() == truth["email"]),
        ("phone", re.sub(r"\D", "", str(personal.get("phone") or ""))[-10:] == re.sub(r"\D", "", truth["phone"])),
        ("location", contains(personal.get("location"), truth["location"])),
    ]
    for what, ok in checks:
        counts["contact"][1] += 1
        if ok:
            counts["contact"][0] += 1
        else:
            notes.append(f"{what} wrong: {truth[what]!r} -> {personal.get(what)!r}")

    # skills ------------------------------------------------------------------
    got_skills = [n for n in (_name_of(s) for s in result.get("skills") or []) if norm(n)]
    for w in truth["skills"]:
        counts["skills"][1] += 1
        if any(norm(g) == norm(w) or contains(g, w) or contains(w, g) for g in got_skills):
            counts["skills"][0] += 1
        else:
            notes.append(f"skill missing: {w}")
    for g in got_skills:
        if f" {norm(g)} " not in f" {source_norm} ":
            invented_skills += 1

    core_right = sum(counts[f][0] for f in CORE_FIELDS)
    core_total = sum(counts[f][1] for f in CORE_FIELDS)
    return {
        "counts": counts,
        "bullets": bullets,
        "invented": invented,
        "invented_total": sum(invented.values()),
        "invented_skills": invented_skills,
        "jobs_found": len(pairs),
        "jobs_expected": len(truth_jobs),
        "perfect": core_right == core_total and sum(invented.values()) == 0,
        "notes": notes,
    }


# ---------------------------------------------------------- extracted text --

def score_text(raw_text: Any, truth: Dict[str, Any]) -> Dict[str, List[int]]:
    """How many of the facts reach the model unbroken, as [intact, total].

    This needs no AI and costs nothing: it reads the text the parser pulled
    out of the file and looks for each title, employer, date range and bullet
    as an unbroken run of words.
    """
    if isinstance(raw_text, dict):
        raw_text = "\n".join(str(v) for v in raw_text.values())
    text = norm(raw_text)
    counts = {f: [0, 0] for f in TEXT_FIELDS}

    def check(field: str, value: str) -> None:
        counts[field][1] += 1
        if f" {norm(value)} " in f" {text} ":
            counts[field][0] += 1

    for job in truth["experience"]:
        check("titles", job["title"])
        check("employers", job["company"])
        check("dates", layout.date_range(job, truth))
        for b in job["bullets"]:
            check("bullets", b)
    for c in truth["certifications"]:
        check("certifications", c["name"])
    for p in truth["projects"]:
        check("projects", p["name"])
    return counts


# -------------------------------------------------------------- aggregates --

def add_counts(total: Dict[str, List[int]], part: Dict[str, List[int]]) -> None:
    for field, (right, of) in part.items():
        total.setdefault(field, [0, 0])
        total[field][0] += right
        total[field][1] += of


def rate(pair: List[int]) -> Optional[float]:
    return pair[0] / pair[1] if pair[1] else None


def core_rate(counts: Dict[str, List[int]]) -> Optional[float]:
    right = sum(counts[f][0] for f in CORE_FIELDS if f in counts)
    total = sum(counts[f][1] for f in CORE_FIELDS if f in counts)
    return right / total if total else None


def text_rate(counts: Dict[str, List[int]]) -> Optional[float]:
    right = sum(v[0] for v in counts.values())
    total = sum(v[1] for v in counts.values())
    return right / total if total else None
