"""The eval corpus stays synthetic, complete and in step with personas.py (CI)."""
import json
import re
from pathlib import Path

import pytest

from evals import corpus_scorer as scorer
from evals.corpus import layout
from evals.corpus.personas import BY_ID, EXTENSIONS, PERSONAS, VARIANT_NOTES, VARIANTS, file_name

CORPUS = Path(__file__).resolve().parents[2] / "evals" / "corpus"
MANIFEST = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))


def test_manifest_lists_exactly_the_planned_files():
    planned = {file_name(pid, v) for pid, variants in VARIANTS.items() for v in variants}
    assert {m["file"] for m in MANIFEST} == planned
    on_disk = {p.name for p in (CORPUS / "files").iterdir()}
    assert on_disk == planned


def test_every_file_type_and_every_person_is_covered():
    assert set(VARIANTS) == set(BY_ID)
    used = {v for variants in VARIANTS.values() for v in variants}
    assert used == set(EXTENSIONS) == set(VARIANT_NOTES)


@pytest.mark.parametrize("persona", PERSONAS, ids=[p["id"] for p in PERSONAS])
def test_people_are_made_up(persona):
    """No real resumes, ever: reserved example.com addresses and 555-01xx
    numbers, which cannot belong to anyone."""
    assert persona["email"].endswith("@example.com")
    assert re.fullmatch(r"\(\d{3}\) 555-01\d{2}", persona["phone"])
    if persona.get("linkedin"):
        assert persona["linkedin"].endswith("-example")
    for job in persona["experience"]:
        if job.get("supervisor"):
            assert "555-01" in job["supervisor"]


def test_file_names_do_not_trip_the_pii_ignore_rules():
    for m in MANIFEST:
        assert "resume" not in m["file"].lower()
        assert not m["file"].lower().startswith("cv")


@pytest.mark.parametrize("persona", PERSONAS, ids=[p["id"] for p in PERSONAS])
def test_bullets_are_unique_within_a_person(persona):
    bullets = [scorer.norm(b) for job in persona["experience"] for b in job["bullets"]]
    assert len(bullets) == len(set(bullets))


def _plain_text(path: Path) -> str:
    """Text read with a neutral reader (not the parser under test)."""
    if path.suffix == ".txt":
        return path.read_text(encoding="utf-8")
    if path.suffix == ".docx":
        import docx2txt

        return docx2txt.process(str(path))
    import pypdf

    return "\n".join(page.extract_text() or "" for page in pypdf.PdfReader(str(path)).pages)


TEXT_BEARING = [m for m in MANIFEST if m["variant"] not in ("pdf_scan", "jpg_photo", "png_screenshot", "doc_legacy")]


@pytest.mark.parametrize("entry", TEXT_BEARING, ids=[m["file"] for m in TEXT_BEARING])
def test_committed_file_still_matches_its_persona(entry):
    """Guards against personas.py changing without the files being rebuilt:
    every job title and employer must be readable in the committed file."""
    persona = BY_ID[entry["persona"]]
    squashed = scorer.norm(_plain_text(CORPUS / "files" / entry["file"])).replace(" ", "")
    assert scorer.norm(persona["name"]).replace(" ", "") in squashed
    for job in persona["experience"]:
        assert scorer.norm(job["title"]).replace(" ", "") in squashed, job["title"]
        assert scorer.norm(job["company"]).replace(" ", "") in squashed, job["company"]
        for bullet in job["bullets"]:
            assert scorer.norm(bullet).replace(" ", "") in squashed, bullet


def test_text_files_are_the_canonical_text():
    for m in MANIFEST:
        if m["variant"] == "txt":
            on_disk = (CORPUS / "files" / m["file"]).read_text(encoding="utf-8").replace("\r\n", "\n")
            assert on_disk == layout.canonical_text(BY_ID[m["persona"]])


def test_image_only_files_really_have_no_text():
    import pypdf

    for m in MANIFEST:
        if m["variant"] == "pdf_scan":
            reader = pypdf.PdfReader(str(CORPUS / "files" / m["file"]))
            assert "".join(page.extract_text() or "" for page in reader.pages).strip() == ""
