"""Parse the wording cases and check the wording came through.

    poetry run python evals/run_wording_eval.py --mode faithful
    poetry run python evals/run_wording_eval.py --mode production --confirm-spend

``faithful`` runs the checks against the answer a model should give. It calls
no model and shows the checks themselves work.

``production`` parses each case with the production parser and provider
order. That is a paid hosted model: two short resumes, well under a cent. It
refuses to run without ``--confirm-spend``.

The cases, and why they exist, are in ``evals/wording_cases.py``.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.utils.resume_parsing.contracts.extraction_contract import ExtractionContract  # noqa: E402
from backend.utils.resume_parsing.fidelity import check_fidelity  # noqa: E402
from backend.utils.resume_parsing.result_builder import resume_from_extraction  # noqa: E402
from evals.wording_cases import CASES, FILES  # noqa: E402


def _flags(report: Dict[str, Any]) -> List[str]:
    lines = []
    for kind in ("changed", "not_found", "misplaced"):
        lines += [f"{kind}: {e.get('label')}: {e.get('value')!r}" for e in report.get(kind) or []]
    lines += [f"missing: {e.get('text')!r}" for e in report.get("missing") or []]
    return lines


async def _run(mode: str) -> int:
    calls: List[Dict[str, Any]] = []
    parser = None
    if mode == "production":
        from backend.services.llm_service import get_llm_service
        from backend.utils.resume_parsing.resume_parser_main import ResumeParser

        service = get_llm_service()
        chain = service.chain_for("resume_parsing")
        original = chain.generate

        async def recording_generate(*args, **kwargs):
            result = await original(*args, **kwargs)
            calls.append({"provider": result.provider, "model": result.model,
                          "usage": (result.extra or {}).get("usage") or {}})
            return result

        chain.generate = recording_generate
        parser = ResumeParser(llm_service=service)
        order = getattr(service.settings, "llm_provider_order_resume_parsing", "") or service.settings.llm_provider_order
        print(f"provider order: {order}")

    failed = 0
    for case in CASES:
        path = FILES / case["file"]
        text = path.read_text(encoding="utf-8")
        if parser is not None:
            resume = (await parser.parse_resume(str(path))).to_dict()
            report = resume.get("fidelity") or check_fidelity(resume, text)
        else:
            answer = ExtractionContract.model_validate(case["faithful"]).model_dump()
            resume = resume_from_extraction(answer, text).to_dict()
            report = check_fidelity(resume, text)
        problems = case["check"](resume) + _flags(report)
        failed += bool(problems)
        print(f"{'PASS' if not problems else 'FAIL'}  {case['id']}  {case['about']}")
        print(f"      facts word for word: {report.get('verbatim')} of {report.get('checked')}")
        for problem in problems:
            print(f"      - {problem}")

    if calls:
        reported = [c["usage"].get("cost") for c in calls]
        cost = f"${sum(float(c) for c in reported):.4f}" if all(c is not None for c in reported) else "not reported by the provider"
        models = sorted({f"{c['provider']}:{c['model']}" for c in calls})
        print(f"AI calls: {len(calls)} ({', '.join(models)}), cost {cost}")
    print(f"{len(CASES) - failed} of {len(CASES)} cases pass")
    return 1 if failed else 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--mode", choices=["faithful", "production"], default="faithful")
    parser.add_argument("--confirm-spend", action="store_true", help="required for --mode production (paid AI calls)")
    args = parser.parse_args()
    if args.mode == "production" and not args.confirm_spend:
        print(f"This parses {len(CASES)} short resumes with a paid hosted model (well under a cent).\n"
              "Re-run with --confirm-spend to go ahead.")
        raise SystemExit(2)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    raise SystemExit(asyncio.run(_run(args.mode)))


if __name__ == "__main__":
    main()
