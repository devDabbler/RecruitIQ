"""File-based parsing eval: real files in, final parse out, every fact scored.

    poetry run python evals/run_corpus_eval.py --label baseline
    poetry run python evals/run_corpus_eval.py --label baseline --mode local
    poetry run python evals/run_corpus_eval.py --label baseline --mode production --confirm-spend

Each file in evals/corpus/files goes through ``ResumeParser.parse_resume``,
the same call an upload makes, and the ``ResumeData`` that comes back is
scored against the persona the file was rendered from (evals/corpus_scorer.py).

Modes
  no-ai       AI switched off. Costs nothing. Shows what text extraction and
              the non-AI backup extractors produce on their own.
  perfect-model
              A stand-in model that always returns the right answer. Costs
              nothing. Anything wrong in this run was done by the parser's own
              code around the model, so it is the ceiling a real model can reach.
  local       The local Ollama model only. Costs nothing, needs the box up.
  production  The provider order production uses for parsing. This calls a
              paid hosted model, so it refuses to run without --confirm-spend.
              Scans, photos and screenshots are also sent to that model as
              page pictures to be read, as production does, with OCR as the
              second reader; those calls are counted and priced with the rest.
              Set IMAGE_READING_ENABLED=false to measure OCR alone.

Results go to evals/corpus_results/<label>-<mode>.json, and
evals/corpus_results.md is rebuilt from every result file in that folder, so
a later run with a new label sits next to the baseline for comparison.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT.parent))

from evals import corpus_scorer as scorer  # noqa: E402
from evals.corpus import layout  # noqa: E402
from evals.corpus.personas import BY_ID, VARIANT_NOTES  # noqa: E402

CORPUS = ROOT / "corpus"
RESULTS = ROOT / "corpus_results"
REPORT = ROOT / "corpus_results.md"
PER_FILE_TIMEOUT_S = 300
MODE_ORDER = ["no-ai", "perfect-model", "local", "production"]
# Measured by evals/run_eval.py for the production parsing model; only used to
# print a rough figure before a paid run. The real cost is measured afterwards.
ROUGH_USD_PER_FILE = 0.002
# Extra for a scan, photo or screenshot: one call that reads the page picture
# (measured 2026-12-22 at under a tenth of a cent a page).
ROUGH_USD_PER_PICTURE_FILE = 0.001
PICTURE_VARIANTS = ("pdf_scan", "jpg_photo", "png_screenshot")

FIELD_LABELS = {
    "job_title": "Job titles",
    "job_employer": "Employers",
    "job_start": "Start dates",
    "job_end": "End dates",
    "bullets": "Bullets (exact wording, right job)",
    "certifications": "Certifications",
    "projects": "Projects",
    "contact": "Contact details",
    "education": "Education",
    "skills": "Skills",
}


class _NoAI:
    """Stands in for the LLM service and always fails, which is exactly what
    the parser sees when every provider is down."""

    model = "none"

    async def generate_structured(self, *_args, **_kwargs):
        raise RuntimeError("AI is switched off for this run")

    async def generate_text_async(self, *_args, **_kwargs):
        raise RuntimeError("AI is switched off for this run")


def perfect_answer(persona: Dict[str, Any]) -> Dict[str, Any]:
    """What a model that reads the resume perfectly would return, in the shape
    the extraction contract asks for."""
    style = persona["date_style"]
    return {
        "personal_info": {
            "name": persona["name"], "email": persona["email"], "phone": persona["phone"],
            "location": persona["location"], "linkedin": persona.get("linkedin"),
            "summary": persona.get("summary"),
        },
        "experience": [
            {
                "title": job["title"], "company": job["company"], "location": job.get("location"),
                "start_date": layout.fmt_date(job["start"], style),
                "end_date": layout.fmt_date(job["end"], style),
                # Federal-style lines under a job (grade, hours, supervisor)
                # have no field of their own; the prompt files them with the
                # job's bullets so they are not lost.
                "responsibilities": (layout.federal_lines(job) if persona.get("federal") else []) + list(job["bullets"]),
            }
            for job in persona["experience"]
        ],
        "education": [
            {"institution": e["institution"], "degree": e["degree"], "field_of_study": e.get("field"),
             "end_date": e.get("year")}
            for e in persona["education"]
        ],
        "skills": [{"name": s} for s in persona["skills"]],
        "certifications": [
            {"name": c["name"], "issuer": c.get("issuer"), "date": c.get("year")}
            for c in persona["certifications"]
        ],
        "projects": [{"name": p["name"], "description": p["description"]} for p in persona["projects"]],
        "languages": [],
        "military": [
            {"branch": mil["branch"], "rank": mil["rank"], "clearances": [mil["clearance"]],
             "awards": list(mil["awards"])}
            for mil in ([persona["military"]] if persona.get("military") else [])
        ],
    }


class _PerfectModel:
    """Stands in for the LLM service and returns the right answer for the file
    being parsed. The runner sets ``truth`` before each file."""

    model = "perfect"
    truth: Optional[Dict[str, Any]] = None

    async def generate_structured(self, *_args, **_kwargs):
        return perfect_answer(self.truth)

    async def generate_text_async(self, *_args, **_kwargs):
        return json.dumps(perfect_answer(self.truth))


PLACE_KEYS = ("lost_from_headings", "under_wrong_heading", "taken_from_elsewhere")


def check_stats(result: Optional[Dict[str, Any]], truth: Dict[str, Any]) -> Optional[Dict[str, int]]:
    """How the parser's own fidelity check did on this file, judged against
    the persona: which wrong values it flagged, which it let through, and how
    often it flagged a value that was right."""
    if not result or not result.get("fidelity"):
        return None
    from backend.utils.resume_parsing.fidelity import check_fidelity

    raw = result.get("raw_text") if isinstance(result.get("raw_text"), str) else ""
    mine = check_fidelity(result, raw, detail=True)
    real = check_fidelity(result, layout.canonical_text(truth), detail=True)
    stats = {"values": 0, "wrong": 0, "caught": 0, "slipped": 0, "false_alarms": 0,
             "missing_flags": len(mine["missing"]),
             # Findings about where things stand. With the perfect model the
             # answer is right, so every one of these is a false alarm.
             **{key: len(mine.get(key) or []) for key in PLACE_KEYS}}
    for a, b in zip(mine["items"], real["items"]):
        if a["kind"] == "skill":
            continue
        stats["values"] += 1
        flagged, wrong = a["status"] != "ok", b["status"] != "ok"
        stats["wrong"] += wrong
        stats["caught"] += flagged and wrong
        stats["slipped"] += wrong and not flagged
        stats["false_alarms"] += flagged and not wrong
    return stats


def _load_manifest(only: Optional[List[str]] = None, limit: Optional[int] = None) -> List[Dict[str, str]]:
    manifest = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))
    if only:
        manifest = [m for m in manifest if any(o in (m["persona"], m["variant"], m["file"]) for o in only)]
    return manifest[:limit] if limit else manifest


def _capture_text(parser, seen: Dict[str, Any]) -> None:
    """Record the text the parser hands to the model. Scoring it separately
    shows whether a bad result comes from text extraction or from a later
    step, and it is still available when a later step raises."""
    original = parser.structured_extractor.extract

    async def extract(raw_text, file_path=""):
        seen["text"] = raw_text
        return await original(raw_text, file_path)

    parser.structured_extractor.extract = extract


def _build_parser(mode: str, calls: List[Dict[str, Any]], seen: Dict[str, Any]):
    if mode == "local":
        os.environ["LLM_PROVIDER_ORDER_RESUME_PARSING"] = "ollama"
        # What a local-only install is told to set (README, "Running it
        # privately"): room for a long resume plus its answer, and time for a
        # small model to write it. Both can be overridden from the shell.
        os.environ.setdefault("OLLAMA_NUM_CTX", "8192")
        os.environ.setdefault("OLLAMA_CHAT_TIMEOUT", "120")
    from backend.utils.resume_parsing.resume_parser_main import ResumeParser

    if mode == "no-ai":
        parser = ResumeParser(llm_service=_NoAI())
        _capture_text(parser, seen)
        return parser, "none"
    if mode == "perfect-model":
        parser = ResumeParser(llm_service=_PerfectModel())
        _capture_text(parser, seen)
        return parser, "perfect"

    from backend.services.llm_service import get_llm_service

    service = get_llm_service()

    def record(chain, kind: str) -> None:
        original = chain.generate

        async def recording_generate(*args, **kwargs):
            result = await original(*args, **kwargs)
            calls.append({
                "kind": kind,
                "provider": result.provider,
                "model": result.model,
                "usage": (result.extra or {}).get("usage") or {},
            })
            return result

        chain.generate = recording_generate

    record(service.chain_for("resume_parsing"), "parse")
    # Production reads scans and photos from the page picture. Local mode has
    # no provider for that (pictures are never sent to the local model, and
    # the image chain is drawn from the parsing order set above), so it reads
    # them with OCR alone.
    if service.image_chain().providers:
        record(service.image_chain(), "image")
    order = getattr(service.settings, "llm_provider_order_resume_parsing", "") or service.settings.llm_provider_order
    parser = ResumeParser(llm_service=service)
    _capture_text(parser, seen)
    return parser, order


async def run(mode: str, label: str, only: Optional[List[str]], limit: Optional[int]) -> Dict[str, Any]:
    manifest = _load_manifest(only, limit)
    calls: List[Dict[str, Any]] = []
    seen: Dict[str, Any] = {}
    parser, provider_order = _build_parser(mode, calls, seen)
    logging.getLogger().setLevel(logging.CRITICAL)

    files: List[Dict[str, Any]] = []
    print(f"\n=== {label} / {mode}: {len(manifest)} files ===")
    for entry in manifest:
        truth = BY_ID[entry["persona"]]
        path = CORPUS / "files" / entry["file"]
        calls.clear()
        seen.clear()
        if mode == "perfect-model":
            parser.llm_service.truth = truth
        started = time.monotonic()
        result, error = None, None
        try:
            parsed = await asyncio.wait_for(parser.parse_resume(str(path)), PER_FILE_TIMEOUT_S)
            result = parsed.to_dict()
        except Exception as e:  # noqa: BLE001 - a failed parse is a result, not a crash
            # The message can carry the absolute path; keep only the file name
            # so a result file never records where someone's checkout lives.
            error = f"{type(e).__name__}: {e}".replace(str(path), entry["file"])[:300]
        seconds = time.monotonic() - started

        doc = scorer.score_document(result, truth)
        fidelity = (result or {}).get("fidelity") or {}
        extracted_text = seen.get("text") or (result or {}).get("raw_text") or ""
        text = scorer.score_text(extracted_text, truth)
        record = {
            **entry,
            "error": error,
            "seconds": round(seconds, 2),
            "text_chars": len(extracted_text) if isinstance(extracted_text, str) else 0,
            "name_returned": ((result or {}).get("personal_info") or {}).get("name"),
            "text": text,
            **doc,
            "ai_calls": list(calls),
            # None when the run has no real model; False when it has one and
            # every provider failed, so the score is the backup extractors'.
            # A call that only read the page picture is not an answer.
            "model_answered": (any(c.get("kind") != "image" for c in calls)
                               if mode in ("local", "production") else None),
            # How the file was read, and for a scan or photo who read it and
            # how many words the readers disagree on.
            "read_method": fidelity.get("read_method"),
            "readers": fidelity.get("readers") or [],
            "reader_disagreements": fidelity.get("reader_disagreement_count", 0),
            "check": check_stats(result, truth),
        }
        record["notes"] = record["notes"][:60]
        files.append(record)
        core = scorer.core_rate(doc["counts"])
        text_pct = scorer.text_rate(text)
        status = "FAILED: " + error if error else f"facts in text {text_pct:.0%}, final result {core:.0%}, invented {doc['invented_total']}"
        if record["model_answered"] is False and not error:
            status += "  [NO MODEL ANSWER]"
        print(f"  {entry['file']:<28} {status}")

    return {
        "label": label,
        "mode": mode,
        "provider_order": provider_order,
        "settings": {k: os.environ[k] for k in ("OLLAMA_NUM_CTX", "OLLAMA_CHAT_TIMEOUT") if mode == "local" and k in os.environ},
        "created": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "files": files,
    }


# ------------------------------------------------------------------ totals --

def summarise(files: List[Dict[str, Any]]) -> Dict[str, Any]:
    counts: Dict[str, List[int]] = scorer.empty_counts()
    text: Dict[str, List[int]] = {f: [0, 0] for f in scorer.TEXT_FIELDS}
    bullets = {k: 0 for k in scorer.BULLET_OUTCOMES}
    invented = {k: 0 for k in scorer.INVENTED_KINDS}
    for f in files:
        scorer.add_counts(counts, f["counts"])
        scorer.add_counts(text, f["text"])
        for k in bullets:
            bullets[k] += f["bullets"][k]
        for k in invented:
            invented[k] += f["invented"][k]
    return {
        "files": len(files),
        "failed": sum(1 for f in files if f["error"]),
        "perfect": sum(1 for f in files if f["perfect"]),
        "counts": counts,
        "text": text,
        "bullets": bullets,
        "invented": invented,
        "invented_total": sum(invented.values()),
        "invented_skills": sum(f["invented_skills"] for f in files),
        "core": scorer.core_rate(counts),
        "text_rate": scorer.text_rate(text),
        "seconds": sum(f["seconds"] for f in files),
        "no_answer": (sum(1 for f in files if f.get("model_answered") is False and not f["error"])
                      if any(f.get("model_answered") is not None for f in files) else None),
        "check": _sum_checks(files),
        "pictures": _picture_readers(files),
    }


def _picture_readers(files: List[Dict[str, Any]]) -> Dict[str, int]:
    """Who read the scans, photos and screenshots. A run recorded before the
    hosted model read page pictures has no reader list: that was OCR alone."""
    pictures = [f for f in files if f["variant"] in PICTURE_VARIANTS and not f["error"]]
    readers = [tuple(f.get("readers") or ["ocr"]) for f in pictures]
    return {
        "files": len(pictures),
        "both": sum(1 for r in readers if r == ("model", "ocr")),
        "model_only": sum(1 for r in readers if r == ("model",)),
        "ocr_only": sum(1 for r in readers if r == ("ocr",)),
        "disagreements": sum(f.get("reader_disagreements") or 0 for f in pictures),
        "perfect": sum(1 for f in pictures if f["perfect"]),
    }


def _sum_checks(files: List[Dict[str, Any]]) -> Optional[Dict[str, int]]:
    checks = [f["check"] for f in files if f.get("check")]
    if not checks:
        return None
    # A run recorded before a count existed does not have it.
    return {k: sum(c[k] for c in checks) for k in checks[0] if all(k in c for c in checks)}


def _cost(run_data: Dict[str, Any]) -> Dict[str, Any]:
    """Token totals and, where pricing is known, the measured cost."""
    tokens_in = tokens_out = n_calls = image_calls = 0
    by_model: Dict[str, List[int]] = {}
    # What the provider itself says each call cost. Used when every hosted
    # call reports it; otherwise the cost is worked out from token prices.
    reported: Optional[float] = 0.0
    image_usd = 0.0
    for f in run_data["files"]:
        for c in f["ai_calls"]:
            n_calls += 1
            if c["provider"] != "ollama":
                billed = c["usage"].get("cost")
                if billed is None:
                    reported = None
                elif reported is not None:
                    reported += float(billed)
            if c.get("kind") == "image":
                image_calls += 1
                image_usd += float(c["usage"].get("cost") or 0)
            i = int(c["usage"].get("prompt_tokens") or 0)
            o = int(c["usage"].get("completion_tokens") or 0)
            tokens_in += i
            tokens_out += o
            entry = by_model.setdefault(f"{c['provider']}:{c['model']}", [0, 0, 0])
            entry[0] += 1
            entry[1] += i
            entry[2] += o
    return {"calls": n_calls, "input_tokens": tokens_in, "output_tokens": tokens_out, "by_model": by_model,
            "image_calls": image_calls, "image_usd": image_usd, "usd_reported": reported}


def _price(cost: Dict[str, Any]) -> Optional[float]:
    hosted = {k: v for k, v in cost["by_model"].items() if not k.startswith("ollama")}
    if not hosted:
        return 0.0
    try:
        from backend.utils.config import get_settings
        from evals.run_eval import _fetch_openrouter_pricing

        pricing = _fetch_openrouter_pricing(get_settings().openrouter_api_key)
    except Exception:  # noqa: BLE001 - pricing is a nice-to-have
        return None
    total = 0.0
    for key, (_n, tokens_in, tokens_out) in hosted.items():
        model = key.split(":", 1)[1]
        if model not in pricing:
            return None
        total += tokens_in * pricing[model][0] + tokens_out * pricing[model][1]
    return total


# ------------------------------------------------------------------ report --

def _pct(value: Optional[float]) -> str:
    """Whole percent, except near the ends: 989 of 993 is 99.6%, not 100%,
    and a run with files still wrong must not read as perfect."""
    if value is None:
        return "n/a"
    if 0.995 <= value < 1 or 0 < value < 0.005:
        return f"{value:.1%}"
    return f"{value:.0%}"


def _frac(pair: List[int]) -> str:
    return f"{_pct(scorer.rate(pair))} ({pair[0]}/{pair[1]})"


def write_report() -> None:
    runs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(RESULTS.glob("*.json"))]
    if not runs:
        return
    # One block of columns per label (oldest label first), modes in a fixed
    # order inside it, so "baseline" and what came after read left to right.
    first_seen: Dict[str, str] = {}
    for r in runs:
        first_seen[r["label"]] = min(first_seen.get(r["label"], r["created"]), r["created"])
    runs.sort(key=lambda r: (first_seen[r["label"]], r["label"],
                             MODE_ORDER.index(r["mode"]) if r["mode"] in MODE_ORDER else len(MODE_ORDER)))
    names = [f"{r['label']} / {r['mode']}" for r in runs]
    totals = [summarise(r["files"]) for r in runs]

    lines = [
        "# File-based parsing eval",
        "",
        "Real files in (PDF, Word, scans, photos), final parse out, every fact",
        "checked against the made-up person the file was rendered from. Rebuilt by",
        "`evals/run_corpus_eval.py` from the result files in `evals/corpus_results/`.",
        "See `evals/corpus/README.md` for what is in the corpus and how scoring works.",
        "",
        "A column is one run. `no-ai` runs cost nothing and show what the parser",
        "does before any model is involved. `perfect-model` swaps the model for one",
        "that always answers correctly, so whatever is still wrong was done by the",
        "parser's own code. `production` uses the hosted model the live site uses",
        "for parsing.",
        "",
        "## Headline",
        "",
        "| | " + " | ".join(names) + " |",
        "|" + "---|" * (len(names) + 1),
        "| Recorded | " + " | ".join(r["created"] for r in runs) + " |",
        "| Files | " + " | ".join(str(t["files"]) for t in totals) + " |",
        "| Files the parser could not read at all | " + " | ".join(str(t["failed"]) for t in totals) + " |",
        "| Readable files the model gave no answer for | "
        + " | ".join("n/a" if t["no_answer"] is None else str(t["no_answer"]) for t in totals) + " |",
        "| Facts that survive text extraction | " + " | ".join(_pct(t["text_rate"]) for t in totals) + " |",
        "| **Final result: facts correct** | " + " | ".join(f"**{_pct(t['core'])}**" for t in totals) + " |",
        "| Items in the output that are not in the original | " + " | ".join(str(t["invented_total"]) for t in totals) + " |",
        "| Files with every fact right and nothing invented | "
        + " | ".join(f"{t['perfect']} of {t['files']}" for t in totals) + " |",
        "",
        "\"Facts\" are job titles, employers, start dates, end dates, bullets,",
        "certifications and projects. A file the parser could not read counts as",
        "every fact missed.",
        "",
        "## Final result by kind of fact",
        "",
        "| | " + " | ".join(names) + " |",
        "|" + "---|" * (len(names) + 1),
    ]
    for field in scorer.ALL_FIELDS:
        lines.append(f"| {FIELD_LABELS[field]} | " + " | ".join(_frac(t["counts"][field]) for t in totals) + " |")

    lines += [
        "",
        "## What happened to the bullets",
        "",
        "| | " + " | ".join(names) + " |",
        "|" + "---|" * (len(names) + 1),
    ]
    bullet_labels = {
        "exact": "Kept word for word, under the right job",
        "near": "Small wording or spelling change",
        "merged_or_split": "Joined to another bullet or cut in pieces",
        "wrong_job": "Filed under the wrong job",
        "changed": "Rewritten or damaged",
        "missing": "Missing",
    }
    for key in scorer.BULLET_OUTCOMES:
        lines.append(f"| {bullet_labels[key]} | " + " | ".join(str(t["bullets"][key]) for t in totals) + " |")

    lines += [
        "",
        "## Invented items (in the output, not in the original)",
        "",
        "| | " + " | ".join(names) + " |",
        "|" + "---|" * (len(names) + 1),
    ]
    for key in scorer.INVENTED_KINDS:
        lines.append(f"| {key.capitalize()} | " + " | ".join(str(t["invented"][key]) for t in totals) + " |")
    lines.append("| Skills (listed separately, not in the total) | " + " | ".join(str(t["invented_skills"]) for t in totals) + " |")

    if any(t["check"] for t in totals):
        def cell(t, fn):
            return fn(t["check"]) if t["check"] else "not run"

        lines += [
            "",
            "## The parser's own check",
            "",
            "After each parse the parser compares its result with the text it read",
            "and flags values that are not there, values that were reworded, dates",
            "beside the wrong job, and original lines missing from the result. This",
            "table judges those flags against the made-up person: a wrong value is",
            "one the original does not say. The check reads the same extracted text",
            "the model did, so it cannot see an OCR misreading; those are the wrong",
            "values it lets through. In a `perfect-model` run the same misreadings",
            "show up the other way round, as flags on values that were right: the",
            "answer is correct and the text it is compared with is not. Runs",
            "recorded before the check existed show",
            "\"not run\".",
            "",
            "| | " + " | ".join(names) + " |",
            "|" + "---|" * (len(names) + 1),
            "| Values checked | " + " | ".join(cell(t, lambda c: str(c["values"])) for t in totals) + " |",
            "| Wrong values in the output | " + " | ".join(cell(t, lambda c: str(c["wrong"])) for t in totals) + " |",
            "| Wrong values the check flagged | "
            + " | ".join(cell(t, lambda c: _frac([c["caught"], c["wrong"]]) if c["wrong"] else "none to flag") for t in totals) + " |",
            "| Wrong values it let through | " + " | ".join(cell(t, lambda c: str(c["slipped"])) for t in totals) + " |",
            "| Flags on values that were right | " + " | ".join(cell(t, lambda c: str(c["false_alarms"])) for t in totals) + " |",
            "| Original lines flagged as missing | " + " | ".join(cell(t, lambda c: str(c["missing_flags"])) for t in totals) + " |",
        ]
        place_rows = (("lost_from_headings", "Pieces of a job's heading the job does not keep"),
                      ("under_wrong_heading", "Bullets and entries under the wrong job or heading"),
                      ("taken_from_elsewhere", "Values given to an entry from elsewhere in the file"))
        if any(t["check"] and key in t["check"] for t in totals for key, _label in place_rows):
            lines += [
                "",
                "The check also looks at where things stand on the page. These",
                "findings are counted on their own: one finding can cover several",
                "values. In a `perfect-model` run the answer is right, so each one",
                "is a false alarm. Runs recorded before these checks existed show",
                "\"not run\".",
                "",
                "| | " + " | ".join(names) + " |",
                "|" + "---|" * (len(names) + 1),
            ]
            for key, label in place_rows:
                lines.append(f"| {label} | " + " | ".join(
                    str(t["check"][key]) if t["check"] and key in t["check"] else "not run" for t in totals) + " |")

    lines += [
        "",
        "## Scans, photos and screenshots",
        "",
        "These files have no text in them, only a picture of text. OCR on the",
        "server reads them and misreads the odd word. Where a hosted model that",
        "reads images is configured, the page picture is sent to it as well, its",
        "reading is the one that is parsed, and the words the two readers",
        "disagree on are recorded with the result. With one reader there is",
        "nothing to compare, and a misreading goes unseen.",
        "",
        "| | " + " | ".join(names) + " |",
        "|" + "---|" * (len(names) + 1),
        "| Picture files read | " + " | ".join(str(t["pictures"]["files"]) for t in totals) + " |",
        "| Read by the hosted model and OCR | " + " | ".join(str(t["pictures"]["both"]) for t in totals) + " |",
        "| Read by the hosted model alone | " + " | ".join(str(t["pictures"]["model_only"]) for t in totals) + " |",
        "| Read by OCR alone | " + " | ".join(str(t["pictures"]["ocr_only"]) for t in totals) + " |",
        "| Places the two readers disagree | "
        + " | ".join(str(t["pictures"]["disagreements"]) if t["pictures"]["both"] else "n/a" for t in totals) + " |",
        "| Picture files with every fact right | "
        + " | ".join(f"{t['pictures']['perfect']} of {t['pictures']['files']}" for t in totals) + " |",
    ]

    variants = list(VARIANT_NOTES)
    for r, name in zip(runs, names):
        lines += [
            "",
            f"## By file type: {name}",
            "",
            "| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |",
            "|---|---|---|---|---|---|---|",
        ]
        for v in variants:
            subset = [f for f in r["files"] if f["variant"] == v]
            if not subset:
                continue
            t = summarise(subset)
            lines.append(
                f"| {VARIANT_NOTES[v]} | {t['files']} | {t['failed']} | {_pct(t['text_rate'])} | "
                f"{_pct(t['core'])} | {t['invented_total']} | {t['perfect']} |"
            )
        failed = [f for f in r["files"] if f["error"]]
        if failed:
            lines += ["", "Files the parser could not read:", ""]
            lines += [f"- `{f['file']}`: {f['error']}" for f in failed]
        cost = r.get("cost") or {}
        if cost.get("calls"):
            price = cost.get("usd")
            price_text = "cost not priced" if price is None else f"${price:.4f}"
            models = ", ".join(f"{k} x{v[0]}" for k, v in cost["by_model"].items())
            pictures = ""
            if cost.get("image_calls"):
                pictures = (f" Of those, {cost['image_calls']} read page pictures"
                            f" (${cost.get('image_usd') or 0:.4f}).")
            lines += [
                "",
                f"AI calls: {cost['calls']} ({models}), {cost['input_tokens']:,} tokens in, "
                f"{cost['output_tokens']:,} out, {price_text}.{pictures} Provider order: `{r['provider_order']}`.",
            ]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"\nWrote {REPORT.relative_to(ROOT.parent)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--label", default="baseline", help="name for this run, e.g. baseline or after-fix")
    parser.add_argument("--mode", choices=["no-ai", "perfect-model", "local", "production"], default="no-ai")
    parser.add_argument("--confirm-spend", action="store_true", help="required for --mode production (paid AI calls)")
    parser.add_argument("--only", help="comma-separated persona ids, variants or file names")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--report-only", action="store_true", help="rebuild the report from saved results")
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass

    if args.report_only:
        write_report()
        return

    only = args.only.split(",") if args.only else None
    if args.mode == "production" and not args.confirm_spend:
        chosen = _load_manifest(only, args.limit)
        n = len(chosen)
        pictures = sum(1 for m in chosen if m["variant"] in PICTURE_VARIANTS)
        rough = n * ROUGH_USD_PER_FILE + pictures * ROUGH_USD_PER_PICTURE_FILE
        print(
            f"This run sends {n} files to a paid hosted model, {pictures} of them as page pictures "
            f"(roughly ${rough:.2f} at the rate last measured; the real cost is reported afterwards).\n"
            "Re-run with --confirm-spend to go ahead."
        )
        sys.exit(2)

    data = asyncio.run(run(args.mode, args.label, only, args.limit))
    cost = _cost(data)
    if not cost["calls"]:
        cost["usd"] = 0.0
    elif cost["usd_reported"] is not None:
        cost["usd"] = cost["usd_reported"]
    else:
        cost["usd"] = _price(cost)
    data["cost"] = cost
    total = summarise(data["files"])
    print(
        f"\n  files {total['files']}, could not read {total['failed']}, facts in text {_pct(total['text_rate'])}, "
        f"final result {_pct(total['core'])}, invented {total['invented_total']}, perfect {total['perfect']}"
    )
    if cost["calls"]:
        usd = "not priced" if cost["usd"] is None else f"${cost['usd']:.4f}"
        print(f"  AI calls {cost['calls']}, cost {usd}")
    if total["no_answer"]:
        print(f"  WARNING: the model gave no answer for {total['no_answer']} readable files; "
              "their scores are the backup extractors', not the model's.")
        if total["no_answer"] >= total["files"] - total["failed"]:
            print("  Every model call failed, so this run measured nothing and was not saved.")
            return

    if only or args.limit:
        print("  (partial run: not saved)")
        return
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"{args.label}-{args.mode}.json"
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"  saved {out.relative_to(ROOT.parent)}")
    write_report()


if __name__ == "__main__":
    main()
