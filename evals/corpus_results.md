# File-based parsing eval

Real files in (PDF, Word, scans, photos), final parse out, every fact
checked against the made-up person the file was rendered from. Rebuilt by
`evals/run_corpus_eval.py` from the result files in `evals/corpus_results/`.
See `evals/corpus/README.md` for what is in the corpus and how scoring works.

A column is one run. `no-ai` runs cost nothing and show what the parser
does before any model is involved. `perfect-model` swaps the model for one
that always answers correctly, so whatever is still wrong was done by the
parser's own code. `production` uses the hosted model the live site uses
for parsing.

## Headline

| | baseline / no-ai | baseline / perfect-model | baseline / local | baseline / production | rebuild / no-ai | rebuild / perfect-model | rebuild / local | rebuild / production | image-reading / perfect-model | image-reading / production | wording / production | sections / perfect-model | sections / production | gaps / perfect-model | gaps / production | dates-and-people / production | summary-and-count / production | notes-and-towns / production | school-key / production |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Recorded | 2026-12-22 15:15 UTC | 2026-12-22 19:55 UTC | 2026-12-22 15:20 UTC | 2026-12-22 21:11 UTC | 2026-12-22 20:23 UTC | 2026-12-22 20:22 UTC | 2026-12-22 20:28 UTC | 2026-12-22 21:11 UTC | 2026-12-22 22:06 UTC | 2026-12-22 22:20 UTC | 2026-12-23 04:18 UTC | 2026-12-23 13:30 UTC | 2026-12-23 13:35 UTC | 2026-12-23 14:31 UTC | 2026-12-23 14:34 UTC | 2026-12-24 14:38 UTC | 2026-12-24 16:31 UTC | 2026-12-25 03:04 UTC | 2026-12-28 13:18 UTC |
| Files | 46 | 46 | 46 | 46 | 46 | 46 | 46 | 46 | 46 | 46 | 46 | 46 | 46 | 46 | 46 | 46 | 46 | 46 | 46 |
| Files the parser could not read at all | 26 | 11 | 11 | 11 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Readable files the model gave no answer for | n/a | n/a | n/a | 0 | n/a | n/a | n/a | 0 | n/a | 0 | 0 | n/a | 0 | n/a | 0 | 0 | 0 | 0 | 0 |
| Facts that survive text extraction | 60% | 60% | 60% | 60% | 99.5% | 99.5% | 99.5% | 99.5% | 99.5% | 100% | 100% | 99.5% | 100% | 99.5% | 100% | 100% | 100% | 100% | 100% |
| **Final result: facts correct** | **0%** | **64%** | **4%** | **49%** | **1%** | **100%** | **99.6%** | **99.6%** | **100%** | **100%** | **100%** | **100%** | **100%** | **100%** | **100%** | **100%** | **100%** | **100%** | **99.8%** |
| Items in the output that are not in the original | 33 | 11 | 264 | 15 | 19 | 0 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 1 | 2 |
| Files with every fact right and nothing invented | 0 of 46 | 3 of 46 | 0 of 46 | 2 of 46 | 0 of 46 | 46 of 46 | 41 of 46 | 41 of 46 | 46 of 46 | 46 of 46 | 46 of 46 | 46 of 46 | 46 of 46 | 46 of 46 | 46 of 46 | 46 of 46 | 45 of 46 | 45 of 46 | 43 of 46 |

"Facts" are job titles, employers, start dates, end dates, bullets,
certifications and projects. A file the parser could not read counts as
every fact missed.

## Final result by kind of fact

| | baseline / no-ai | baseline / perfect-model | baseline / local | baseline / production | rebuild / no-ai | rebuild / perfect-model | rebuild / local | rebuild / production | image-reading / perfect-model | image-reading / production | wording / production | sections / perfect-model | sections / production | gaps / perfect-model | gaps / production | dates-and-people / production | summary-and-count / production | notes-and-towns / production | school-key / production |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Job titles | 0% (0/146) | 73% (106/146) | 15% (22/146) | 64% (94/146) | 0% (0/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) |
| Employers | 0% (0/146) | 73% (106/146) | 6% (9/146) | 49% (71/146) | 5% (7/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) |
| Start dates | 0% (0/146) | 73% (106/146) | 1% (2/146) | 64% (94/146) | 0% (0/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) |
| End dates | 0% (0/146) | 73% (106/146) | 3% (5/146) | 64% (94/146) | 0% (0/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) | 100% (146/146) |
| Bullets (exact wording, right job) | 0% (0/311) | 69% (216/311) | 0% (0/311) | 43% (134/311) | 0% (0/311) | 100% (311/311) | 99% (307/311) | 99% (307/311) | 100% (311/311) | 100% (311/311) | 100% (311/311) | 100% (311/311) | 100% (311/311) | 100% (311/311) | 100% (311/311) | 100% (311/311) | 100% (311/311) | 100% (311/311) | 99% (309/311) |
| Certifications | 0% (0/80) | 0% (0/80) | 0% (0/80) | 0% (0/80) | 0% (0/80) | 100% (80/80) | 100% (80/80) | 100% (80/80) | 100% (80/80) | 100% (80/80) | 100% (80/80) | 100% (80/80) | 100% (80/80) | 100% (80/80) | 100% (80/80) | 100% (80/80) | 100% (80/80) | 100% (80/80) | 100% (80/80) |
| Projects | 0% (0/18) | 0% (0/18) | 0% (0/18) | 0% (0/18) | 0% (0/18) | 100% (18/18) | 100% (18/18) | 100% (18/18) | 100% (18/18) | 100% (18/18) | 100% (18/18) | 100% (18/18) | 100% (18/18) | 100% (18/18) | 100% (18/18) | 100% (18/18) | 100% (18/18) | 100% (18/18) | 100% (18/18) |
| Contact details | 29% (53/184) | 71% (131/184) | 37% (68/184) | 69% (127/184) | 70% (128/184) | 100% (184/184) | 99% (182/184) | 99% (182/184) | 100% (184/184) | 100% (184/184) | 100% (184/184) | 100% (184/184) | 100% (184/184) | 100% (184/184) | 100% (184/184) | 100% (184/184) | 100% (184/184) | 100% (184/184) | 100% (184/184) |
| Education | 0% (0/150) | 44% (66/150) | 4% (6/150) | 39% (58/150) | 0% (0/150) | 100% (150/150) | 98% (147/150) | 98% (147/150) | 100% (150/150) | 100% (150/150) | 100% (150/150) | 100% (150/150) | 100% (150/150) | 100% (150/150) | 100% (150/150) | 100% (150/150) | 98% (147/150) | 98% (147/150) | 98% (147/150) |
| Skills | 34% (93/275) | 74% (203/275) | 17% (46/275) | 68% (188/275) | 92% (253/275) | 100% (275/275) | 100% (275/275) | 100% (275/275) | 100% (275/275) | 100% (275/275) | 100% (275/275) | 100% (275/275) | 100% (275/275) | 100% (275/275) | 100% (275/275) | 100% (275/275) | 100% (275/275) | 100% (275/275) | 100% (275/275) |

## What happened to the bullets

| | baseline / no-ai | baseline / perfect-model | baseline / local | baseline / production | rebuild / no-ai | rebuild / perfect-model | rebuild / local | rebuild / production | image-reading / perfect-model | image-reading / production | wording / production | sections / perfect-model | sections / production | gaps / perfect-model | gaps / production | dates-and-people / production | summary-and-count / production | notes-and-towns / production | school-key / production |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Kept word for word, under the right job | 0 | 216 | 0 | 134 | 0 | 311 | 307 | 307 | 311 | 311 | 311 | 311 | 311 | 311 | 311 | 311 | 311 | 311 | 309 |
| Small wording or spelling change | 1 | 0 | 1 | 11 | 0 | 0 | 4 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2 |
| Joined to another bullet or cut in pieces | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Filed under the wrong job | 5 | 1 | 2 | 6 | 33 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Rewritten or damaged | 15 | 0 | 7 | 30 | 9 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Missing | 290 | 94 | 301 | 130 | 269 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## Invented items (in the output, not in the original)

| | baseline / no-ai | baseline / perfect-model | baseline / local | baseline / production | rebuild / no-ai | rebuild / perfect-model | rebuild / local | rebuild / production | image-reading / perfect-model | image-reading / production | wording / production | sections / perfect-model | sections / production | gaps / perfect-model | gaps / production | dates-and-people / production | summary-and-count / production | notes-and-towns / production | school-key / production |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Jobs | 26 | 11 | 40 | 12 | 18 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| Bullets | 7 | 0 | 193 | 3 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Certifications | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Projects | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Education | 0 | 0 | 31 | 0 | 0 | 0 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 1 | 1 |
| Skills (listed separately, not in the total) | 13 | 2 | 77 | 16 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## The parser's own check

After each parse the parser compares its result with the text it read
and flags values that are not there, values that were reworded, dates
beside the wrong job, and original lines missing from the result. This
table judges those flags against the made-up person: a wrong value is
one the original does not say. The check reads the same extracted text
the model did, so it cannot see an OCR misreading; those are the wrong
values it lets through. In a `perfect-model` run the same misreadings
show up the other way round, as flags on values that were right: the
answer is correct and the text it is compared with is not. Runs
recorded before the check existed show
"not run".

| | baseline / no-ai | baseline / perfect-model | baseline / local | baseline / production | rebuild / no-ai | rebuild / perfect-model | rebuild / local | rebuild / production | image-reading / perfect-model | image-reading / production | wording / production | sections / perfect-model | sections / production | gaps / perfect-model | gaps / production | dates-and-people / production | summary-and-count / production | notes-and-towns / production | school-key / production |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Values checked | not run | not run | not run | not run | 420 | 1802 | 1761 | 1806 | 1802 | 1804 | 1802 | 1802 | 1790 | 1802 | 1792 | 1781 | 1787 | 1803 | 1801 |
| Wrong values in the output | not run | not run | not run | not run | 10 | 0 | 5 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 2 | 0 | 4 |
| Wrong values the check flagged | not run | not run | not run | not run | 80% (8/10) | none to flag | 0% (0/5) | 0% (0/5) | none to flag | none to flag | none to flag | none to flag | none to flag | none to flag | 100% (1/1) | none to flag | 100% (2/2) | none to flag | 100% (4/4) |
| Wrong values it let through | not run | not run | not run | not run | 2 | 0 | 5 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Flags on values that were right | not run | not run | not run | not run | 0 | 6 | 0 | 0 | 6 | 0 | 0 | 6 | 0 | 6 | 0 | 0 | 0 | 0 | 0 |
| Original lines flagged as missing | not run | not run | not run | not run | 868 | 0 | 21 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

The check also looks at where things stand on the page. These
findings are counted on their own: one finding can cover several
values. In a `perfect-model` run the answer is right, so each one
is a false alarm. Runs recorded before these checks existed show
"not run".

| | baseline / no-ai | baseline / perfect-model | baseline / local | baseline / production | rebuild / no-ai | rebuild / perfect-model | rebuild / local | rebuild / production | image-reading / perfect-model | image-reading / production | wording / production | sections / perfect-model | sections / production | gaps / perfect-model | gaps / production | dates-and-people / production | summary-and-count / production | notes-and-towns / production | school-key / production |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Pieces of a job's heading the job does not keep | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | 0 | 0 |
| Bullets and entries under the wrong job or heading | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | 0 | 0 |
| Values given to an entry from elsewhere in the file | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | not run | 0 | 0 |

## Scans, photos and screenshots

These files have no text in them, only a picture of text. OCR on the
server reads them and misreads the odd word. Where a hosted model that
reads images is configured, the page picture is sent to it as well, its
reading is the one that is parsed, and the words the two readers
disagree on are recorded with the result. With one reader there is
nothing to compare, and a misreading goes unseen.

| | baseline / no-ai | baseline / perfect-model | baseline / local | baseline / production | rebuild / no-ai | rebuild / perfect-model | rebuild / local | rebuild / production | image-reading / perfect-model | image-reading / production | wording / production | sections / perfect-model | sections / production | gaps / perfect-model | gaps / production | dates-and-people / production | summary-and-count / production | notes-and-towns / production | school-key / production |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Picture files read | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 |
| Read by the hosted model and OCR | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 8 | 0 | 8 | 0 | 8 | 8 | 8 | 8 | 8 |
| Read by the hosted model alone | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Read by OCR alone | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 8 | 0 | 0 | 8 | 0 | 8 | 0 | 0 | 0 | 0 | 0 |
| Places the two readers disagree | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | 6 | 6 | n/a | 6 | n/a | 6 | 6 | 6 | 6 | 6 |
| Picture files with every fact right | 0 of 0 | 0 of 0 | 0 of 0 | 0 of 0 | 0 of 8 | 8 of 8 | 4 of 8 | 4 of 8 | 8 of 8 | 8 of 8 | 8 of 8 | 8 of 8 | 8 of 8 | 8 of 8 | 8 of 8 | 8 of 8 | 8 of 8 | 8 of 8 | 7 of 8 |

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

## By file type: baseline / perfect-model

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 90% | 1 | 1 |
| PDF, one column, dates right-aligned | 10 | 0 | 63% | 83% | 5 | 1 |
| PDF with a sidebar next to the job history | 5 | 0 | 50% | 72% | 2 | 0 |
| PDF where jobs sit in a table with borders | 4 | 0 | 63% | 90% | 0 | 0 |
| scanned PDF (pictures of pages, no text inside) | 3 | 3 | 0% | 0% | 0 | 0 |
| Word file, one column | 6 | 0 | 100% | 71% | 2 | 0 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 90% | 1 | 0 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 93% | 0 | 0 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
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

## By file type: baseline / production

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 56% | 0 | 1 |
| PDF, one column, dates right-aligned | 10 | 0 | 63% | 51% | 11 | 0 |
| PDF with a sidebar next to the job history | 5 | 0 | 50% | 52% | 2 | 0 |
| PDF where jobs sit in a table with borders | 4 | 0 | 63% | 81% | 0 | 0 |
| scanned PDF (pictures of pages, no text inside) | 3 | 3 | 0% | 0% | 0 | 0 |
| Word file, one column | 6 | 0 | 100% | 65% | 2 | 0 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 68% | 0 | 0 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 81% | 0 | 0 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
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

AI calls: 35 (openrouter:google/gemini-3.1-flash-lite x35), 232,379 tokens in, 27,524 out, $0.0994. Provider order: `openrouter:google/gemini-3.1-flash-lite`.

## By file type: rebuild / no-ai

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 2% | 0 | 0 |
| PDF, one column, dates right-aligned | 10 | 0 | 100% | 1% | 2 | 0 |
| PDF with a sidebar next to the job history | 5 | 0 | 100% | 0% | 2 | 0 |
| PDF where jobs sit in a table with borders | 4 | 0 | 100% | 0% | 7 | 0 |
| scanned PDF (pictures of pages, no text inside) | 3 | 0 | 99% | 1% | 0 | 0 |
| Word file, one column | 6 | 0 | 100% | 1% | 3 | 0 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 1% | 0 | 0 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 0% | 1 | 0 |
| Word file with contact details in the page header | 1 | 0 | 100% | 0% | 0 | 0 |
| old Word .doc file | 3 | 0 | 100% | 2% | 1 | 0 |
| phone photo of a printed page (JPG) | 3 | 0 | 98% | 0% | 3 | 0 |
| screenshot of a resume (PNG) | 2 | 0 | 91% | 0% | 0 | 0 |

## By file type: rebuild / perfect-model

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 100% | 0 | 3 |
| PDF, one column, dates right-aligned | 10 | 0 | 100% | 100% | 0 | 10 |
| PDF with a sidebar next to the job history | 5 | 0 | 100% | 100% | 0 | 5 |
| PDF where jobs sit in a table with borders | 4 | 0 | 100% | 100% | 0 | 4 |
| scanned PDF (pictures of pages, no text inside) | 3 | 0 | 99% | 100% | 0 | 3 |
| Word file, one column | 6 | 0 | 100% | 100% | 0 | 6 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
| old Word .doc file | 3 | 0 | 100% | 100% | 0 | 3 |
| phone photo of a printed page (JPG) | 3 | 0 | 98% | 100% | 0 | 3 |
| screenshot of a resume (PNG) | 2 | 0 | 91% | 100% | 0 | 2 |

## By file type: rebuild / local

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 100% | 0 | 3 |
| PDF, one column, dates right-aligned | 10 | 0 | 100% | 100% | 0 | 10 |
| PDF with a sidebar next to the job history | 5 | 0 | 100% | 100% | 1 | 4 |
| PDF where jobs sit in a table with borders | 4 | 0 | 100% | 100% | 0 | 4 |
| scanned PDF (pictures of pages, no text inside) | 3 | 0 | 99% | 99% | 0 | 2 |
| Word file, one column | 6 | 0 | 100% | 100% | 0 | 6 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
| old Word .doc file | 3 | 0 | 100% | 100% | 0 | 3 |
| phone photo of a printed page (JPG) | 3 | 0 | 98% | 98% | 0 | 2 |
| screenshot of a resume (PNG) | 2 | 0 | 91% | 92% | 0 | 0 |

AI calls: 46 (ollama:qwen3:8b x46), 0 tokens in, 0 out, $0.0000. Provider order: `ollama`.

## By file type: rebuild / production

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 100% | 0 | 3 |
| PDF, one column, dates right-aligned | 10 | 0 | 100% | 100% | 0 | 10 |
| PDF with a sidebar next to the job history | 5 | 0 | 100% | 100% | 1 | 4 |
| PDF where jobs sit in a table with borders | 4 | 0 | 100% | 100% | 0 | 4 |
| scanned PDF (pictures of pages, no text inside) | 3 | 0 | 99% | 99% | 0 | 2 |
| Word file, one column | 6 | 0 | 100% | 100% | 0 | 6 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
| old Word .doc file | 3 | 0 | 100% | 100% | 0 | 3 |
| phone photo of a printed page (JPG) | 3 | 0 | 98% | 98% | 0 | 2 |
| screenshot of a resume (PNG) | 2 | 0 | 91% | 92% | 0 | 0 |

AI calls: 46 (openrouter:google/gemini-3.1-flash-lite x46), 148,719 tokens in, 38,765 out, $0.0953. Provider order: `openrouter:google/gemini-3.1-flash-lite`.

## By file type: image-reading / perfect-model

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 100% | 0 | 3 |
| PDF, one column, dates right-aligned | 10 | 0 | 100% | 100% | 0 | 10 |
| PDF with a sidebar next to the job history | 5 | 0 | 100% | 100% | 0 | 5 |
| PDF where jobs sit in a table with borders | 4 | 0 | 100% | 100% | 0 | 4 |
| scanned PDF (pictures of pages, no text inside) | 3 | 0 | 99% | 100% | 0 | 3 |
| Word file, one column | 6 | 0 | 100% | 100% | 0 | 6 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
| old Word .doc file | 3 | 0 | 100% | 100% | 0 | 3 |
| phone photo of a printed page (JPG) | 3 | 0 | 98% | 100% | 0 | 3 |
| screenshot of a resume (PNG) | 2 | 0 | 91% | 100% | 0 | 2 |

## By file type: image-reading / production

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 100% | 0 | 3 |
| PDF, one column, dates right-aligned | 10 | 0 | 100% | 100% | 0 | 10 |
| PDF with a sidebar next to the job history | 5 | 0 | 100% | 100% | 0 | 5 |
| PDF where jobs sit in a table with borders | 4 | 0 | 100% | 100% | 0 | 4 |
| scanned PDF (pictures of pages, no text inside) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file, one column | 6 | 0 | 100% | 100% | 0 | 6 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
| old Word .doc file | 3 | 0 | 100% | 100% | 0 | 3 |
| phone photo of a printed page (JPG) | 3 | 0 | 100% | 100% | 0 | 3 |
| screenshot of a resume (PNG) | 2 | 0 | 100% | 100% | 0 | 2 |

AI calls: 54 (openrouter:google/gemini-3.1-flash-lite x54), 161,832 tokens in, 41,674 out, $0.1030. Of those, 8 read page pictures ($0.0066). Provider order: `openrouter:google/gemini-3.1-flash-lite,anthropic,ollama`.

## By file type: wording / production

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 100% | 0 | 3 |
| PDF, one column, dates right-aligned | 10 | 0 | 100% | 100% | 0 | 10 |
| PDF with a sidebar next to the job history | 5 | 0 | 100% | 100% | 0 | 5 |
| PDF where jobs sit in a table with borders | 4 | 0 | 100% | 100% | 0 | 4 |
| scanned PDF (pictures of pages, no text inside) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file, one column | 6 | 0 | 100% | 100% | 0 | 6 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
| old Word .doc file | 3 | 0 | 100% | 100% | 0 | 3 |
| phone photo of a printed page (JPG) | 3 | 0 | 100% | 100% | 0 | 3 |
| screenshot of a resume (PNG) | 2 | 0 | 100% | 100% | 0 | 2 |

AI calls: 54 (openrouter:google/gemini-3.1-flash-lite x54), 173,102 tokens in, 43,540 out, $0.1086. Of those, 8 read page pictures ($0.0066). Provider order: `openrouter:google/gemini-3.1-flash-lite,anthropic`.

## By file type: sections / perfect-model

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 100% | 0 | 3 |
| PDF, one column, dates right-aligned | 10 | 0 | 100% | 100% | 0 | 10 |
| PDF with a sidebar next to the job history | 5 | 0 | 100% | 100% | 0 | 5 |
| PDF where jobs sit in a table with borders | 4 | 0 | 100% | 100% | 0 | 4 |
| scanned PDF (pictures of pages, no text inside) | 3 | 0 | 99% | 100% | 0 | 3 |
| Word file, one column | 6 | 0 | 100% | 100% | 0 | 6 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
| old Word .doc file | 3 | 0 | 100% | 100% | 0 | 3 |
| phone photo of a printed page (JPG) | 3 | 0 | 98% | 100% | 0 | 3 |
| screenshot of a resume (PNG) | 2 | 0 | 91% | 100% | 0 | 2 |

## By file type: sections / production

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 100% | 0 | 3 |
| PDF, one column, dates right-aligned | 10 | 0 | 100% | 100% | 0 | 10 |
| PDF with a sidebar next to the job history | 5 | 0 | 100% | 100% | 0 | 5 |
| PDF where jobs sit in a table with borders | 4 | 0 | 100% | 100% | 0 | 4 |
| scanned PDF (pictures of pages, no text inside) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file, one column | 6 | 0 | 100% | 100% | 0 | 6 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
| old Word .doc file | 3 | 0 | 100% | 100% | 0 | 3 |
| phone photo of a printed page (JPG) | 3 | 0 | 100% | 100% | 0 | 3 |
| screenshot of a resume (PNG) | 2 | 0 | 100% | 100% | 0 | 2 |

AI calls: 54 (openrouter:google/gemini-3.1-flash-lite x54), 215,790 tokens in, 44,572 out, $0.1208. Of those, 8 read page pictures ($0.0066). Provider order: `openrouter:google/gemini-3.1-flash-lite,anthropic`.

## By file type: gaps / perfect-model

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 100% | 0 | 3 |
| PDF, one column, dates right-aligned | 10 | 0 | 100% | 100% | 0 | 10 |
| PDF with a sidebar next to the job history | 5 | 0 | 100% | 100% | 0 | 5 |
| PDF where jobs sit in a table with borders | 4 | 0 | 100% | 100% | 0 | 4 |
| scanned PDF (pictures of pages, no text inside) | 3 | 0 | 99% | 100% | 0 | 3 |
| Word file, one column | 6 | 0 | 100% | 100% | 0 | 6 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
| old Word .doc file | 3 | 0 | 100% | 100% | 0 | 3 |
| phone photo of a printed page (JPG) | 3 | 0 | 98% | 100% | 0 | 3 |
| screenshot of a resume (PNG) | 2 | 0 | 91% | 100% | 0 | 2 |

## By file type: gaps / production

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 100% | 0 | 3 |
| PDF, one column, dates right-aligned | 10 | 0 | 100% | 100% | 0 | 10 |
| PDF with a sidebar next to the job history | 5 | 0 | 100% | 100% | 0 | 5 |
| PDF where jobs sit in a table with borders | 4 | 0 | 100% | 100% | 0 | 4 |
| scanned PDF (pictures of pages, no text inside) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file, one column | 6 | 0 | 100% | 100% | 0 | 6 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
| old Word .doc file | 3 | 0 | 100% | 100% | 0 | 3 |
| phone photo of a printed page (JPG) | 3 | 0 | 100% | 100% | 0 | 3 |
| screenshot of a resume (PNG) | 2 | 0 | 100% | 100% | 0 | 2 |

AI calls: 54 (openrouter:google/gemini-3.1-flash-lite x54), 218,534 tokens in, 44,464 out, $0.1203. Of those, 8 read page pictures ($0.0066). Provider order: `openrouter:google/gemini-3.1-flash-lite,anthropic`.

## By file type: dates-and-people / production

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 100% | 0 | 3 |
| PDF, one column, dates right-aligned | 10 | 0 | 100% | 100% | 0 | 10 |
| PDF with a sidebar next to the job history | 5 | 0 | 100% | 100% | 0 | 5 |
| PDF where jobs sit in a table with borders | 4 | 0 | 100% | 100% | 0 | 4 |
| scanned PDF (pictures of pages, no text inside) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file, one column | 6 | 0 | 100% | 100% | 0 | 6 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
| old Word .doc file | 3 | 0 | 100% | 100% | 0 | 3 |
| phone photo of a printed page (JPG) | 3 | 0 | 100% | 100% | 0 | 3 |
| screenshot of a resume (PNG) | 2 | 0 | 100% | 100% | 0 | 2 |

AI calls: 54 (openrouter:google/gemini-3.1-flash-lite x54), 232,702 tokens in, 44,870 out, $0.1255. Of those, 8 read page pictures ($0.0066). Provider order: `openrouter:google/gemini-3.1-flash-lite,anthropic`.

## By file type: summary-and-count / production

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 100% | 0 | 3 |
| PDF, one column, dates right-aligned | 10 | 0 | 100% | 100% | 0 | 10 |
| PDF with a sidebar next to the job history | 5 | 0 | 100% | 100% | 1 | 4 |
| PDF where jobs sit in a table with borders | 4 | 0 | 100% | 100% | 0 | 4 |
| scanned PDF (pictures of pages, no text inside) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file, one column | 6 | 0 | 100% | 100% | 0 | 6 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
| old Word .doc file | 3 | 0 | 100% | 100% | 0 | 3 |
| phone photo of a printed page (JPG) | 3 | 0 | 100% | 100% | 0 | 3 |
| screenshot of a resume (PNG) | 2 | 0 | 100% | 100% | 0 | 2 |

AI calls: 54 (openrouter:google/gemini-3.1-flash-lite x54), 235,922 tokens in, 44,970 out, $0.1264. Of those, 8 read page pictures ($0.0066). Provider order: `openrouter:google/gemini-3.1-flash-lite,anthropic`.

## By file type: notes-and-towns / production

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 100% | 0 | 3 |
| PDF, one column, dates right-aligned | 10 | 0 | 100% | 100% | 0 | 10 |
| PDF with a sidebar next to the job history | 5 | 0 | 100% | 100% | 1 | 4 |
| PDF where jobs sit in a table with borders | 4 | 0 | 100% | 100% | 0 | 4 |
| scanned PDF (pictures of pages, no text inside) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file, one column | 6 | 0 | 100% | 100% | 0 | 6 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
| old Word .doc file | 3 | 0 | 100% | 100% | 0 | 3 |
| phone photo of a printed page (JPG) | 3 | 0 | 100% | 100% | 0 | 3 |
| screenshot of a resume (PNG) | 2 | 0 | 100% | 100% | 0 | 2 |

AI calls: 54 (openrouter:google/gemini-3.1-flash-lite x54), 242,730 tokens in, 45,909 out, $0.1295. Of those, 8 read page pictures ($0.0066). Provider order: `openrouter:google/gemini-3.1-flash-lite`.

## By file type: school-key / production

| File type | Files | Could not read | Facts in text | Final result | Invented | Perfect |
|---|---|---|---|---|---|---|
| plain text file | 3 | 0 | 100% | 100% | 0 | 3 |
| PDF, one column, dates right-aligned | 10 | 0 | 100% | 99.5% | 0 | 9 |
| PDF with a sidebar next to the job history | 5 | 0 | 100% | 100% | 1 | 4 |
| PDF where jobs sit in a table with borders | 4 | 0 | 100% | 100% | 0 | 4 |
| scanned PDF (pictures of pages, no text inside) | 3 | 0 | 100% | 99% | 1 | 2 |
| Word file, one column | 6 | 0 | 100% | 100% | 0 | 6 |
| Word file where jobs sit in a table | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with a sidebar (two-cell table) | 3 | 0 | 100% | 100% | 0 | 3 |
| Word file with contact details in the page header | 1 | 0 | 100% | 100% | 0 | 1 |
| old Word .doc file | 3 | 0 | 100% | 100% | 0 | 3 |
| phone photo of a printed page (JPG) | 3 | 0 | 100% | 100% | 0 | 3 |
| screenshot of a resume (PNG) | 2 | 0 | 100% | 100% | 0 | 2 |

AI calls: 54 (openrouter:google/gemini-3.1-flash-lite x54), 247,062 tokens in, 46,339 out, $0.1313. Of those, 8 read page pictures ($0.0066). Provider order: `openrouter:google/gemini-3.1-flash-lite,anthropic`.
