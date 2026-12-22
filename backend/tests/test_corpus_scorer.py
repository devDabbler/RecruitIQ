"""Unit tests for the file-based parsing eval scorer (CI; no LLM, no DB)."""
import copy

import pytest

from evals import corpus_scorer as scorer
from evals.corpus import layout
from evals.corpus.personas import BY_ID, PERSONAS


def perfect_result(persona, military_as_military=False):
    """A parse that gets everything right, in the shape ResumeData.to_dict() has."""
    style = persona["date_style"]
    experience, military = [], []
    for job in persona["experience"]:
        if military_as_military and job.get("military"):
            military.append({
                "branch": job["company"], "title": job["title"],
                "start_date": layout.fmt_date(job["start"], style),
                "end_date": layout.fmt_date(job["end"], style),
                "responsibilities": list(job["bullets"]),
            })
            continue
        experience.append({
            "title": job["title"], "company": job["company"],
            "start_date": layout.fmt_date(job["start"], style),
            "end_date": layout.fmt_date(job["end"], style),
            "highlights": list(job["bullets"]),
        })
    return {
        "personal_info": {
            "name": persona["name"], "email": persona["email"],
            "phone": persona["phone"], "location": persona["location"],
        },
        "experience": experience,
        "military": military,
        "education": [
            {"institution": e["institution"], "degree": e["degree"], "field_of_study": e["field"], "end_date": e["year"]}
            for e in persona["education"]
        ],
        "skills": [{"name": s} for s in persona["skills"]],
        "certifications": [{"name": c["name"]} for c in persona["certifications"]],
        "projects": [{"name": p["name"], "description": p["description"]} for p in persona["projects"]],
    }


@pytest.mark.parametrize("persona", PERSONAS, ids=[p["id"] for p in PERSONAS])
def test_perfect_parse_scores_perfect(persona):
    score = scorer.score_document(perfect_result(persona), persona)
    for field, (right, total) in score["counts"].items():
        assert right == total, f"{field}: {score['notes']}"
    assert score["invented_total"] == 0
    assert score["invented_skills"] == 0
    assert score["perfect"] is True


def test_military_jobs_count_wherever_the_parser_files_them():
    persona = BY_ID["c05"]
    score = scorer.score_document(perfect_result(persona, military_as_military=True), persona)
    assert score["perfect"] is True, score["notes"]


def test_failed_parse_counts_every_fact_as_missed():
    persona = BY_ID["c01"]
    score = scorer.score_document(None, persona)
    assert all(right == 0 for right, _total in score["counts"].values())
    assert score["counts"]["job_title"][1] == 3
    assert score["counts"]["bullets"][1] == 8
    assert score["bullets"]["missing"] == 8
    assert score["perfect"] is False


def _c01():
    return copy.deepcopy(perfect_result(BY_ID["c01"])), BY_ID["c01"]


def test_split_employer_name_is_a_changed_employer():
    result, persona = _c01()
    result["experience"][0]["company"] = "Bright Path Logistics"
    score = scorer.score_document(result, persona)
    assert score["counts"]["job_employer"] == [2, 3]
    assert score["counts"]["job_title"] == [3, 3]
    assert score["perfect"] is False


def test_employer_followed_by_its_location_still_counts():
    result, persona = _c01()
    result["experience"][0]["company"] = "BrightPath Logistics, Austin, TX"
    assert scorer.score_document(result, persona)["counts"]["job_employer"] == [3, 3]


def test_dropping_the_month_is_a_wrong_date():
    result, persona = _c01()
    result["experience"][0]["start_date"] = "2021"
    score = scorer.score_document(result, persona)
    assert score["counts"]["job_start"] == [2, 3]


def test_present_is_not_a_year():
    result, persona = _c01()
    result["experience"][0]["end_date"] = "2026"
    assert scorer.score_document(result, persona)["counts"]["job_end"] == [2, 3]


@pytest.mark.parametrize(
    "value, expected",
    [
        ("Jun 2021", (2021, 6)),
        ("June 2021", (2021, 6)),
        ("06/2021", (2021, 6)),
        ("2021-06", (2021, 6)),
        ("2021-06-01", (2021, 6)),
        ("2021", (2021, None)),
        ("Present", "present"),
        ("current", "present"),
        ("", None),
        (None, None),
        ("soon", None),
    ],
)
def test_parse_date(value, expected):
    assert scorer.parse_date(value) == expected


def test_year_only_original_accepts_a_fuller_date():
    assert scorer.date_matches("2021", "2021-01-01")
    assert not scorer.date_matches("2021-06", "2021-07")
    assert not scorer.date_matches("2021-06", None)


def test_glued_words_make_a_bullet_near_not_exact():
    result, persona = _c01()
    result["experience"][0]["highlights"][0] = result["experience"][0]["highlights"][0].replace("Led a team", "Leda team")
    score = scorer.score_document(result, persona)
    assert score["bullets"]["near"] == 1
    assert score["counts"]["bullets"] == [7, 8]


def test_bullet_under_the_wrong_job():
    result, persona = _c01()
    moved = result["experience"][0]["highlights"].pop(0)
    result["experience"][1]["highlights"].append(moved)
    score = scorer.score_document(result, persona)
    assert score["bullets"]["wrong_job"] == 1
    assert score["invented"]["bullets"] == 0


def test_two_bullets_joined_into_one():
    result, persona = _c01()
    first, second, third = result["experience"][0]["highlights"]
    result["experience"][0]["highlights"] = [f"{first} {second}", third]
    score = scorer.score_document(result, persona)
    assert score["bullets"]["merged_or_split"] == 2
    assert score["bullets"]["exact"] == 6


def test_bullet_markers_and_final_full_stops_do_not_matter():
    result, persona = _c01()
    result["experience"][0]["highlights"] = ["• " + b + "." for b in result["experience"][0]["highlights"]]
    assert scorer.score_document(result, persona)["counts"]["bullets"] == [8, 8]


def test_bullets_can_come_from_the_description_text():
    result, persona = _c01()
    job = result["experience"][0]
    job["bullet_points"] = ["• " + b + "." for b in job.pop("highlights")]
    assert scorer.score_document(result, persona)["counts"]["bullets"] == [8, 8]


def test_made_up_bullet_job_and_certification_are_counted():
    result, persona = _c01()
    result["experience"][0]["highlights"].append("Awarded employee of the year for outstanding customer focus")
    result["experience"].append({"title": "Chief Technology Officer", "company": "Globex", "highlights": []})
    result["certifications"].append({"name": "Certified Scrum Master"})
    result["projects"].append({"name": "Moon Lander"})
    score = scorer.score_document(result, persona)
    assert score["invented"] == {"jobs": 1, "bullets": 1, "certifications": 1, "projects": 1, "education": 0}
    assert score["perfect"] is False
    # the real facts are all still there
    assert scorer.core_rate(score["counts"]) == 1.0


def test_certification_on_a_resume_that_has_none_is_invented():
    persona = BY_ID["c07"]
    result = perfect_result(persona)
    result["certifications"] = [{"name": "Notary Public"}]
    assert scorer.score_document(result, persona)["invented"]["certifications"] == 1


def test_certification_short_forms_are_accepted():
    persona = BY_ID["c02"]
    result = perfect_result(persona)
    result["certifications"] = ["BLS", "ACLS (American Heart Association, 2024)", "CMSRN"]
    assert scorer.score_document(result, persona)["counts"]["certifications"] == [3, 3]


def test_same_title_at_two_employers_pairs_by_employer():
    persona = BY_ID["c12"]
    result = perfect_result(persona)
    result["experience"].reverse()
    assert scorer.score_document(result, persona)["perfect"] is True


def test_two_titles_at_one_employer_pair_by_title():
    persona = BY_ID["c02"]
    result = perfect_result(persona)
    result["experience"][0], result["experience"][1] = result["experience"][1], result["experience"][0]
    assert scorer.score_document(result, persona)["perfect"] is True


def test_a_missing_job_is_not_paired_with_a_stranger():
    result, persona = _c01()
    result["experience"][2] = {"title": "Barista", "company": "Corner Cafe", "highlights": ["Made coffee"]}
    score = scorer.score_document(result, persona)
    assert score["jobs_found"] == 2
    assert score["invented"]["jobs"] == 1
    assert score["invented"]["bullets"] == 1


# ------------------------------------------------------------ text stage --

@pytest.mark.parametrize("persona", PERSONAS, ids=[p["id"] for p in PERSONAS])
def test_the_plain_text_version_keeps_every_fact(persona):
    counts = scorer.score_text(layout.canonical_text(persona), persona)
    for field, (right, total) in counts.items():
        assert right == total, field


def test_text_damage_is_detected():
    persona = BY_ID["c01"]
    text = layout.canonical_text(persona)
    damaged = text.replace("Led a team", "Leda team").replace("BrightPath", "Bright Path").replace("McAllister", "Mc Allister")
    counts = scorer.score_text(damaged, persona)
    assert counts["bullets"] == [7, 8]
    assert counts["employers"] == [1, 3]
    assert counts["titles"] == [3, 3]


def test_a_wrapped_line_is_fine_but_a_glued_one_is_not():
    persona = BY_ID["c01"]
    text = layout.canonical_text(persona)
    wrapped = text.replace("TypeScript and PostgreSQL", "TypeScript and\nPostgreSQL")
    assert scorer.score_text(wrapped, persona)["bullets"] == [8, 8]
    glued = text.replace("TypeScript and PostgreSQL", "TypeScript andPostgreSQL")
    assert scorer.score_text(glued, persona)["bullets"] == [7, 8]


def test_sidebar_words_inside_a_bullet_break_it():
    persona = BY_ID["c01"]
    text = layout.canonical_text(persona).replace("engineers rebuilding", "engineers Docker rebuilding")
    assert scorer.score_text(text, persona)["bullets"] == [7, 8]


def test_no_text_means_nothing_survived():
    counts = scorer.score_text("", BY_ID["c01"])
    assert scorer.text_rate(counts) == 0.0


def test_a_service_summary_is_not_counted_as_a_job():
    """Branch, rank, clearance and awards with no position, dates or duties
    describe the service; the personas carry the same block."""
    persona = BY_ID["c05"]
    result = perfect_result(persona)
    result["military"] = [{
        "branch": persona["military"]["branch"], "rank": persona["military"]["rank"],
        "clearances": [persona["military"]["clearance"]], "awards": list(persona["military"]["awards"]),
    }]
    score = scorer.score_document(result, persona)
    assert score["invented"]["jobs"] == 0
    assert score["perfect"] is True, score["notes"]
