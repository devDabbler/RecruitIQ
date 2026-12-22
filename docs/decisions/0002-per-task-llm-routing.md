# ADR 0002: Per-task LLM routing, chosen by eval

**Date:** 2026-08-27 · **Status:** Accepted (Phase 2c)

## Context

ADR 0001 made the chain order configuration so routing could be decided from
eval results rather than assertion. The eval (spec §7) is 30 synthetic resumes
with hand-written labels, scored field-by-field, sending exactly what
production sends — the same prompt (`create_extraction_prompt`), the same
schema (`ExtractionContract`), the same token budget (`EXTRACTION_MAX_TOKENS`).

Definitive run (`evals/results.md`, 2026-08-27):

| | overall | median latency | $/1k resumes |
|---|---|---|---|
| regex baseline | 49% | 0.03s | $0 |
| `qwen3:8b` (local) | 86% | 6.5s | $0 |
| **`google/gemini-2.5-flash-lite`** | **99%** | **2.6s** | **$0.83** |
| `openai/gpt-5-nano` | 100% | 25.6s | $1.89 |
| `qwen/qwen3-32b` | 95% | 31.8s | $0.81 |

gpt-5-nano is the accuracy winner but spends most of its budget (and wall
clock) on reasoning tokens — 10× gemini's latency at 2.3× the cost. An
earlier run scored it 53%; that number was an artifact of a provider bug that
reported truncated completions as successes, not a measurement. qwen3-32b is
accurate but its latency is erratic (18s–185s on identical work). The local
tier's 86% is dragged down by skills extraction (F1 0.36); it stays excellent
for latency-tolerant chat.

## Decision

Routing is per task type: `llm_provider_order_<task_type>` overrides the
default chain, and an entry may pin a model (`openrouter:<model-id>` — the
same spec syntax as `evals/run_eval.py --providers`, so an eval winner is
pasted into config verbatim).

- **Resume parsing** (low-volume, schema-critical):
  `openrouter:google/gemini-2.5-flash-lite,anthropic,ollama` — best
  accuracy-per-second wins; Claude as schema-guaranteed fallback; local as the
  $0 floor.
- **Chat and everything else** (higher-volume, forgiving): unchanged
  local-first `ollama,openrouter,anthropic` per ADR 0001.

## Amendment, 2026-12-22: the parsing model is now `gemini-3.1-flash-lite`

Resume parsing routes to
`openrouter:google/gemini-3.1-flash-lite,anthropic,ollama`.

`gemini-2.5-flash-lite` has no zero-data-retention endpoint on OpenRouter.
The OpenRouter account behind the live site allows only zero-data-retention
endpoints, so every parsing call to it came back HTTP 404 ("0 endpoints
available matching your data policy") and the chain fell through to the
local model without anyone being told. The file-based eval found it: two
paid runs scored exactly what the run with AI switched off scores.

The replacement was chosen the way the original was, by measurement, on the
harder file-based eval (`evals/corpus_results.md`, 46 files):

| | facts correct | files fully right | invented | cost for 46 files |
|---|---|---|---|---|
| `google/gemini-3.1-flash-lite`, rebuilt parser | 99.6% | 41 of 46 | 1 | $0.095 |
| `google/gemini-3.1-flash-lite`, old parser | 49% | 2 of 46 | 15 | $0.099 |
| local `qwen3:8b`, rebuilt parser | 99.6% | 41 of 46 | 1 | $0 |

That is about $2 per thousand resumes. The benchmark table above is the
August 2026 measurement on the earlier, plain-text eval with the earlier
prompt, and it is kept as the record of the original decision.

The eval runner now reports any readable file the model gave no answer for,
and refuses to save a run in which every model call failed.

## Amendment, 2026-12-22: scans and photos are read from the page picture

A scan, a photo or a screenshot has no text to send. OCR read those pages on
the server and misread the odd word ("Led a team" as "Leda team"); the model
copied the misreading and the accuracy check, which compares the result with
the same text, could not see it. Four of the eight picture files in the
file-based eval were imperfect for that reason alone.

Pages with no text layer are now sent to the hosted parsing model as
pictures, and its transcription is what gets parsed. OCR still runs as a
second reader, and every word the two disagree on is stored with the parse.

This is the first time anything but text leaves the server, so the routing
rule is narrower than for text (`build_image_chain`):

- A picture goes only to a hosted provider that is already in the
  resume-parsing order. Nobody receives a picture who would not receive the
  resume's text anyway, and an install whose parsing order is `ollama` sends
  none, with no further setting.
- Never to Ollama, wherever it sits in the order. A local-only install reads
  scans with OCR alone.
- Only the OpenAI-compatible provider is built to send pictures. Claude
  stays in the parsing order as a text fallback and is not sent pictures.
- `IMAGE_READING_ENABLED=false` turns it off without touching the order.

A failed picture call falls back to OCR, and the parse records that it did.
The earlier lesson applies: a hosted model that stops answering must not be
replaced by something else without anyone being told.

No new model was chosen. `gemini-3.1-flash-lite` accepts images and is on
OpenRouter's zero-data-retention list (checked 2026-12-22).

Measured on the same 46 files, hosted run before and after:

| | facts correct | files fully right | scans and photos fully right | invented | cost for 46 files |
|---|---|---|---|---|---|
| OCR alone | 99.6% | 41 of 46 | 4 of 8 | 1 | $0.095 |
| model reads the picture, OCR second | 100% | 46 of 46 | 8 of 8 | 0 | $0.103 |

The eight picture calls cost $0.0066 together. The two readers disagreed in
six places, and each one was an OCR misreading. The fifth file that used to
be wrong was a school name wrapped onto two lines in a narrow sidebar; the
parsing instructions now say how to read that.

## Consequences

- A parsed resume is stored permanently, so the 13-point accuracy gap over
  local justifies leaving the $0 tier — at $0.83 per thousand resumes.
- Routing changes are config edits backed by a published benchmark; the next
  model debate is settled by `run_eval.py`, not opinion.
- Building the eval paid beyond routing: it surfaced four production bugs
  (truncated completions reported as success, the JSON-repair layer mangling
  already-valid JSON, the model being asked to echo `raw_text` back, and a
  delisted default OpenRouter model failing every call).
