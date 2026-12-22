# File-based parsing eval corpus

The original parsing eval (`evals/run_eval.py`) feeds 30 plain-text files
straight to the model prompt and checks eight summary fields. It never opens
a PDF or a Word file, and it does not look at dates or bullets. This corpus
tests the path an upload really takes: a file goes into
`ResumeParser.parse_resume`, and the `ResumeData` that comes out is checked
fact by fact.

## What is in it

Twelve made-up people (`personas.py`), each rendered as three to five file
types, 46 files in all (`files/`, listed in `manifest.json`):

| File type | Files | Why it is here |
|---|---|---|
| Plain text | 3 | Control: nothing can go wrong before the model |
| PDF, one column | 10 | Wrapped bullets and right-aligned dates |
| PDF with a sidebar | 5 | Reading straight across mixes the sidebar into the jobs |
| PDF with tables | 4 | Dates in one cell, the job in the next |
| Scanned PDF | 3 | Pictures of pages; there is no text to extract |
| Word, one column | 6 | The common case |
| Word with tables | 3 | Jobs in table cells |
| Word with a sidebar | 3 | The two-cell-table template many people use |
| Word with a page header | 1 | Name and contact details outside the body |
| Old Word `.doc` | 3 | Binary format from before 2007 |
| Phone photo (JPG) | 3 | Tilted page, uneven light |
| Screenshot (PNG) | 2 | Clean image of one page |

The people cover the cases a staffing agency sees: a software engineer with
projects and certifications, a nurse promoted within one hospital, a
warehouse lead with year-only dates, an accountant, two military resumes (one
in federal style with hours and supervisors), two people with a single job,
a contractor with seven short jobs over two pages, a sales manager with a gap
in employment, an electrician with licenses, and a customer service
representative who held the same title at two employers.

The wording is chosen to trip the faults found in the current parser:
employer names with inner capitals (BrightPath, McAllister, PeachTree),
bullets that begin "Led a team" or "Was a mentor", and bullets long enough
to wrap.

## Nothing here is real

Every person and employer is invented. Emails use `example.com`, phone
numbers use the reserved `555-01xx` range, and LinkedIn addresses end in
`-example`. `backend/tests/test_eval_corpus.py` enforces this in CI. Do not
add a real resume to this folder, even an anonymised one.

## How a file is scored

`evals/corpus_scorer.py` produces two scores per file.

**Facts that survive text extraction.** Each job title, employer, date range,
bullet, certification and project must appear in the text the parser hands to
the model as an unbroken run of words. "Leda team", "Bright Path" and a bullet
with sidebar words in the middle all fail. This costs nothing to measure and
shows which failures happen before any model is involved.

**Final result.** Jobs in the parse are paired one to one with the jobs in the
original, then each fact is right or wrong:

- Title and employer must match after ignoring case and punctuation. An
  employer followed by its location still counts.
- Dates must match on year, and on month when the original gives a month.
  "Present" must stay "Present".
- A bullet must be word for word, under the right job. Reworded, cut short,
  joined to its neighbour and filed under the wrong job are each counted
  separately, and none of them counts as correct.
- Certifications and projects are matched by name (common short forms such as
  "PMP" are accepted).
- Military service counts wherever the parser files it, under experience or
  under military. A summary of service with no position, dates or duties
  (branch, rank, clearance, awards) is not a job and is not counted as one.

Anything in the output that the original does not say is counted as
**invented**: extra jobs, bullets, certifications, projects and schools.

The headline number is the share of facts that are right across job titles,
employers, start dates, end dates, bullets, certifications and projects. A
file the parser cannot read counts as every fact missed. A file is "perfect"
only when every one of those facts is right and nothing was invented.

**The parser's own check.** After each parse the parser compares its result
with the text it read (`backend/utils/resume_parsing/fidelity.py`) and flags
values that are not there, values that were reworded, dates beside the wrong
job, and original lines missing from the result. The eval judges those flags
against the persona: how many wrong values were flagged, how many got through,
and how many flags landed on values that were right.

**Who read the pictures.** A scan, a photo or a screenshot has no text in it.
OCR on the server reads it, and in a `production` run the page picture is
also sent to the hosted model, whose reading is the one that gets parsed
(`backend/utils/resume_parsing/image_reading.py`). The report counts how many
picture files each reader read and how many places the two disagree. The
check above compares a result with the text that was read, so it cannot see
a misreading; the disagreement between two readers is what points at one.
The free modes have no hosted model, so they read pictures with OCR alone.

## Running it

```powershell
# free: AI switched off, shows text extraction and the non-AI backup path
poetry run python evals/run_corpus_eval.py --label baseline

# free: a stand-in model that always answers correctly. Whatever is still
# wrong was done by the parser's own code, so this is the ceiling a real
# model can reach.
poetry run python evals/run_corpus_eval.py --label baseline --mode perfect-model

# free: local Ollama model only
poetry run python evals/run_corpus_eval.py --label baseline --mode local

# paid: the hosted model production uses (prints an estimate, needs the flag).
# Scans and photos are sent to it as page pictures as well, as in production.
poetry run python evals/run_corpus_eval.py --label baseline --mode production --confirm-spend
```

To measure the hosted model with OCR as the only reader, set
`IMAGE_READING_ENABLED=false` for the run.

Each run is saved as `evals/corpus_results/<label>-<mode>.json`, and
`evals/corpus_results.md` is rebuilt with one column per saved run. Use a new
label after changing the parser so the baseline stays in the table.

`--only c03` or `--only pdf_two_column` runs a subset without saving it.

## Rebuilding the files

```powershell
poetry run python evals/corpus/build_corpus.py
poetry run python evals/corpus/build_corpus.py --legacy-doc   # needs Microsoft Word
```

The files are committed so every machine scores the same bytes. Rebuild only
when `personas.py` or a layout changes, and record the baseline again when
you do, because earlier scores no longer describe the same files.
