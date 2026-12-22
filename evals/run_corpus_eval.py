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
  local       The local Ollama model only. Costs nothing, needs the box up.
  production  The provider order production uses for parsing. This calls a
              paid hosted model, so it refuses to run without --confirm-spend.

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
from evals.corpus.personas import BY_ID, VARIANT_NOTES  # noqa: E402

CORPUS = ROOT / "corpus"
RESULTS = ROOT / "corpus_results"
REPORT = ROOT / "corpus_results.md"
PER_FILE_TIMEOUT_S = 300
# Measured by evals/run_eval.py for the production parsing model; only used to
# print a rough figure before a paid run. The real cost is measured afterwards.
ROUGH_USD_PER_FILE = 0.002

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
    from backend.utils.resume_parsing.resume_parser_main import ResumeParser

    if mode == "no-ai":
        parser = ResumeParser(llm_service=_NoAI())
        _capture_text(parser, seen)
        return parser, "none"

    from backend.services.llm_service import get_llm_service

    service = get_llm_service()
    chain = service.chain_for("resume_parsing")
    original = chain.generate

    async def recording_generate(*args, **kwargs):
        result = await original(*args, **kwargs)
        calls.append({
            "provider": result.provider,
            "model": result.model,
            "usage": (result.extra or {}).get("usage") or {},
        })
        return result

    chain.generate = recording_generate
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
        }
        record["notes"] = record["notes"][:60]
        files.append(record)
        core = scorer.core_rate(doc["counts"])
        text_pct = scorer.text_rate(text)
        status = "FAILED: " + error if error else f"facts in text {text_pct:.0%}, final result {core:.0%}, invented {doc['invented_total']}"
        print(f"  {entry['file']:<28} {status}")

    return {
        "label": label,
        "mode": mode,
        "provider_order": provider_order,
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
    }


def _cost(run_data: Dict[str, Any]) -> Dict[str, Any]:
    """Token totals and, where pricing is known, the measured cost."""
    tokens_in = tokens_out = n_calls = 0
    by_model: Dict[str, List[int]] = {}
    for f in run_data["files"]:
        for c in f["ai_calls"]:
            n_calls += 1
            i = int(c["usage"].get("prompt_tokens") or 0)
            o = int(c["usage"].get("completion_tokens") or 0)
            tokens_in += i
            tokens_out += o
            entry = by_model.setdefault(f"{c['provider']}:{c['model']}", [0, 0, 0])
            entry[0] += 1
            entry[1] += i
            entry[2] += o
    return {"calls": n_calls, "input_tokens": tokens_in, "output_tokens": tokens_out, "by_model": by_model}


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
    return "n/a" if value is None else f"{value:.0%}"


def _frac(pair: List[int]) -> str:
    return f"{_pct(scorer.rate(pair))} ({pair[0]}/{pair[1]})"


def write_report() -> None:
    runs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(RESULTS.glob("*.json"))]
    if not runs:
        return
    runs.sort(key=lambda r: (r["created"], r["label"], r["mode"]))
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
        "does before any model is involved. `production` uses the hosted model the",
        "live site uses for parsing.",
        "",
        "## Headline",
        "",
        "| | " + " | ".join(names) + " |",
        "|" + "---|" * (len(names) + 1),
        "| Recorded | " + " | ".join(r["created"] for r in runs) + " |",
        "| Files | " + " | ".join(str(t["files"]) for t in totals) + " |",
        "| Files the parser could not read at all | " + " | ".join(str(t["failed"]) for t in totals) + " |",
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
            lines += [
                "",
                f"AI calls: {cost['calls']} ({models}), {cost['input_tokens']:,} tokens in, "
                f"{cost['output_tokens']:,} out, {price_text}. Provider order: `{r['provider_order']}`.",
            ]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"\nWrote {REPORT.relative_to(ROOT.parent)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--label", default="baseline", help="name for this run, e.g. baseline or after-fix")
    parser.add_argument("--mode", choices=["no-ai", "local", "production"], default="no-ai")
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
        n = len(_load_manifest(only, args.limit))
        print(
            f"This run sends {n} files to a paid hosted model (roughly ${n * ROUGH_USD_PER_FILE:.2f} "
            "at the rate last measured; the real cost is reported afterwards).\n"
            "Re-run with --confirm-spend to go ahead."
        )
        sys.exit(2)

    data = asyncio.run(run(args.mode, args.label, only, args.limit))
    cost = _cost(data)
    cost["usd"] = _price(cost) if cost["calls"] else 0.0
    data["cost"] = cost
    total = summarise(data["files"])
    print(
        f"\n  files {total['files']}, could not read {total['failed']}, facts in text {_pct(total['text_rate'])}, "
        f"final result {_pct(total['core'])}, invented {total['invented_total']}, perfect {total['perfect']}"
    )
    if cost["calls"]:
        usd = "not priced" if cost["usd"] is None else f"${cost['usd']:.4f}"
        print(f"  AI calls {cost['calls']}, cost {usd}")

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
