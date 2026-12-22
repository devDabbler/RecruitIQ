# File-based parsing eval

Real files in (PDF, Word, scans, photos), final parse out, every fact
checked against the made-up person the file was rendered from. Rebuilt by
`evals/run_corpus_eval.py` from the result files in `evals/corpus_results/`.
See `evals/corpus/README.md` for what is in the corpus and how scoring works.

A column is one run. `no-ai` runs cost nothing and show what the parser
does before any model is involved. `production` uses the hosted model the
live site uses for parsing.

## Headline

| | baseline / no-ai |
|---|---|
| Recorded | 2026-12-22 15:15 UTC |
| Files | 46 |
| Files the parser could not read at all | 26 |
| Facts that survive text extraction | 60% |
| **Final result: facts correct** | **0%** |
| Items in the output that are not in the original | 33 |
| Files with every fact right and nothing invented | 0 of 46 |

"Facts" are job titles, employers, start dates, end dates, bullets,
certifications and projects. A file the parser could not read counts as
every fact missed.

## Final result by kind of fact

| | baseline / no-ai |
|---|---|
| Job titles | 0% (0/146) |
| Employers | 0% (0/146) |
| Start dates | 0% (0/146) |
| End dates | 0% (0/146) |
| Bullets (exact wording, right job) | 0% (0/311) |
| Certifications | 0% (0/80) |
| Projects | 0% (0/18) |
| Contact details | 29% (53/184) |
| Education | 0% (0/150) |
| Skills | 34% (93/275) |

## What happened to the bullets

| | baseline / no-ai |
|---|---|
| Kept word for word, under the right job | 0 |
| Small wording or spelling change | 1 |
| Joined to another bullet or cut in pieces | 0 |
| Filed under the wrong job | 5 |
| Rewritten or damaged | 15 |
| Missing | 290 |

## Invented items (in the output, not in the original)

| | baseline / no-ai |
|---|---|
| Jobs | 26 |
| Bullets | 7 |
| Certifications | 0 |
| Projects | 0 |
| Education | 0 |
| Skills (listed separately, not in the total) | 13 |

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
