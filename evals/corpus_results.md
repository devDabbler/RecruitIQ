# File-based parsing eval

Real files in (PDF, Word, scans, photos), final parse out, every fact
checked against the made-up person the file was rendered from. Rebuilt by
`evals/run_corpus_eval.py` from the result files in `evals/corpus_results/`.
See `evals/corpus/README.md` for what is in the corpus and how scoring works.

A column is one run. `no-ai` runs cost nothing and show what the parser
does before any model is involved. `production` uses the hosted model the
live site uses for parsing.

## Headline

| | baseline / no-ai | baseline / local |
|---|---|---|
| Recorded | 2026-12-22 15:15 UTC | 2026-12-22 15:20 UTC |
| Files | 46 | 46 |
| Files the parser could not read at all | 26 | 11 |
| Facts that survive text extraction | 60% | 60% |
| **Final result: facts correct** | **0%** | **4%** |
| Items in the output that are not in the original | 33 | 264 |
| Files with every fact right and nothing invented | 0 of 46 | 0 of 46 |

"Facts" are job titles, employers, start dates, end dates, bullets,
certifications and projects. A file the parser could not read counts as
every fact missed.

## Final result by kind of fact

| | baseline / no-ai | baseline / local |
|---|---|---|
| Job titles | 0% (0/146) | 15% (22/146) |
| Employers | 0% (0/146) | 6% (9/146) |
| Start dates | 0% (0/146) | 1% (2/146) |
| End dates | 0% (0/146) | 3% (5/146) |
| Bullets (exact wording, right job) | 0% (0/311) | 0% (0/311) |
| Certifications | 0% (0/80) | 0% (0/80) |
| Projects | 0% (0/18) | 0% (0/18) |
| Contact details | 29% (53/184) | 37% (68/184) |
| Education | 0% (0/150) | 4% (6/150) |
| Skills | 34% (93/275) | 17% (46/275) |

## What happened to the bullets

| | baseline / no-ai | baseline / local |
|---|---|---|
| Kept word for word, under the right job | 0 | 0 |
| Small wording or spelling change | 1 | 1 |
| Joined to another bullet or cut in pieces | 0 | 0 |
| Filed under the wrong job | 5 | 2 |
| Rewritten or damaged | 15 | 7 |
| Missing | 290 | 301 |

## Invented items (in the output, not in the original)

| | baseline / no-ai | baseline / local |
|---|---|---|
| Jobs | 26 | 40 |
| Bullets | 7 | 193 |
| Certifications | 0 | 0 |
| Projects | 0 | 0 |
| Education | 0 | 31 |
| Skills (listed separately, not in the total) | 13 | 77 |

## By file type: baseline / no-ai

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 1 | 100% | 0% | 0 | 0 |
| PDF, one column, dates right-aligned | 10 | 4 | 63% | 0% | 20 | 0 |
| PDF with a sidebar next to the job history | 5 | 2 | 50% | 0% | 5 | 0 |
| PDF where jobs sit in a table with borders | 4 | 2 | 63% | 0% | 8 | 0 |
| scanned PDF (pictures of pages, no text inside) | 3 | 3 | 0% | 0% | 0 | 0 |
| Word file, one column | 6 | 4 | 100% | 0% | 0 | 0 |
| Word file where jobs sit in a table | 3 | 1 | 100% | 0% | 0 | 0 |
| Word file with a sidebar (two-cell table) | 3 | 1 | 100% | 0% | 0 | 0 |
| Word file with contact details in the page header | 1 | 0 | 100% | 0% | 0 | 0 |
| old Word .doc file | 3 | 3 | 0% | 0% | 0 | 0 |
| phone photo of a printed page (JPG) | 3 | 3 | 0% | 0% | 0 | 0 |
| screenshot of a resume (PNG) | 2 | 2 | 0% | 0% | 0 | 0 |

Files the parser could not read:

- `c01-pdf-scan.pdf`: ValueError: Failed to parse resume: Insufficient text extracted from file: 0 characters
- `c03-pdf-single.pdf`: ValueError: Failed to parse resume: cannot access free variable 'Military' where it is not associated with a value in enclosing scope
- `c03-docx.docx`: ValueError: Failed to parse resume: cannot access free variable 'Military' where it is not associated with a value in enclosing scope
- `c03-jpg-photo.jpg`: ValueError: Failed to parse resume: Unsupported file type: c03-jpg-photo.jpg
- `c03-doc-legacy.doc`: ValueError: Failed to parse resume: "There is no item named 'word/document.xml' in the archive"
- `c04-pdf-two-column.pdf`: ValueError: Failed to parse resume: cannot access free variable 'Military' where it is not associated with a value in enclosing scope
- `c04-docx-two-column.docx`: ValueError: Failed to parse resume: cannot access free variable 'Military' where it is not associated with a value in enclosing scope
- `c04-pdf-table.pdf`: ValueError: Failed to parse resume: cannot access free variable 'Military' where it is not associated with a value in enclosing scope
- `c05-txt.txt`: ValueError: Failed to parse resume: cannot access free variable 'Military' where it is not associated with a value in enclosing scope
- `c05-pdf-single.pdf`: ValueError: Failed to parse resume: cannot access free variable 'Military' where it is not associated with a value in enclosing scope
- `c05-docx.docx`: ValueError: Failed to parse resume: cannot access free variable 'Military' where it is not associated with a value in enclosing scope
- `c05-pdf-scan.pdf`: ValueError: Failed to parse resume: Insufficient text extracted from file: 0 characters
- `c06-pdf-single.pdf`: ValueError: Failed to parse resume: cannot access free variable 'Military' where it is not associated with a value in enclosing scope
- `c06-docx-table.docx`: ValueError: Failed to parse resume: cannot access free variable 'Military' where it is not associated with a value in enclosing scope
- `c06-doc-legacy.doc`: ValueError: Failed to parse resume: "There is no item named 'word/document.xml' in the archive"
- `c07-png-screenshot.png`: ValueError: Failed to parse resume: Unsupported file type: c07-png-screenshot.png
- `c08-pdf-single.pdf`: ValueError: Failed to parse resume: cannot access free variable 'Military' where it is not associated with a value in enclosing scope
- `c08-pdf-two-column.pdf`: ValueError: Failed to parse resume: cannot access free variable 'Military' where it is not associated with a value in enclosing scope
- `c08-docx.docx`: ValueError: Failed to parse resume: cannot access free variable 'Military' where it is not associated with a value in enclosing scope
- `c08-jpg-photo.jpg`: ValueError: Failed to parse resume: Unsupported file type: c08-jpg-photo.jpg
- `c09-pdf-scan.pdf`: ValueError: Failed to parse resume: Insufficient text extracted from file: 0 characters
- `c10-doc-legacy.doc`: ValueError: Failed to parse resume: "There is no item named 'word/document.xml' in the archive"
- `c11-docx.docx`: ValueError: Failed to parse resume: cannot access free variable 'Military' where it is not associated with a value in enclosing scope
- `c11-pdf-table.pdf`: ValueError: Failed to parse resume: cannot access free variable 'Military' where it is not associated with a value in enclosing scope
- `c11-jpg-photo.jpg`: ValueError: Failed to parse resume: Unsupported file type: c11-jpg-photo.jpg
- `c12-png-screenshot.png`: ValueError: Failed to parse resume: Unsupported file type: c12-png-screenshot.png

## By file type: baseline / local

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 15% | 18 | 0 |
| PDF, one column, dates right-aligned | 10 | 0 | 63% | 5% | 90 | 0 |
| PDF with a sidebar next to the job history | 5 | 0 | 50% | 2% | 29 | 0 |
| PDF where jobs sit in a table with borders | 4 | 0 | 63% | 2% | 28 | 0 |
| scanned PDF (pictures of pages, no text inside) | 3 | 3 | 0% | 0% | 0 | 0 |
| Word file, one column | 6 | 0 | 100% | 7% | 35 | 0 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 1% | 34 | 0 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 4% | 25 | 0 |
| Word file with contact details in the page header | 1 | 0 | 100% | 24% | 5 | 0 |
| old Word .doc file | 3 | 3 | 0% | 0% | 0 | 0 |
| phone photo of a printed page (JPG) | 3 | 3 | 0% | 0% | 0 | 0 |
| screenshot of a resume (PNG) | 2 | 2 | 0% | 0% | 0 | 0 |

Files the parser could not read:

- `c01-pdf-scan.pdf`: ValueError: Failed to parse resume: Insufficient text extracted from file: 0 characters
- `c03-jpg-photo.jpg`: ValueError: Failed to parse resume: Unsupported file type: c03-jpg-photo.jpg
- `c03-doc-legacy.doc`: ValueError: Failed to parse resume: "There is no item named 'word/document.xml' in the archive"
- `c05-pdf-scan.pdf`: ValueError: Failed to parse resume: Insufficient text extracted from file: 0 characters
- `c06-doc-legacy.doc`: ValueError: Failed to parse resume: "There is no item named 'word/document.xml' in the archive"
- `c07-png-screenshot.png`: ValueError: Failed to parse resume: Unsupported file type: c07-png-screenshot.png
- `c08-jpg-photo.jpg`: ValueError: Failed to parse resume: Unsupported file type: c08-jpg-photo.jpg
- `c09-pdf-scan.pdf`: ValueError: Failed to parse resume: Insufficient text extracted from file: 0 characters
- `c10-doc-legacy.doc`: ValueError: Failed to parse resume: "There is no item named 'word/document.xml' in the archive"
- `c11-jpg-photo.jpg`: ValueError: Failed to parse resume: Unsupported file type: c11-jpg-photo.jpg
- `c12-png-screenshot.png`: ValueError: Failed to parse resume: Unsupported file type: c12-png-screenshot.png

AI calls: 35 (ollama:qwen3:8b x35), 0 tokens in, 0 out, $0.0000. Provider order: `ollama`.
