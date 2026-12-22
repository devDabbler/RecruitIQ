# RecruitIQ

**Live demo: [recruitiq.io](https://recruitiq.io)** - no signup, you land
in the product as a read-only demo user.

**Your ATS is a graveyard of qualified candidates you already paid to source.**

Every agency and in-house team I have worked on sits on thousands of resumes
that were good enough to interview and never got called again. The candidate
was real, the skills were real, the money to source them was already spent.
Then the req closed and they vanished into a search index that only matches on
keywords.

RecruitIQ is my attempt to fix that: parse what is already in the pile,
represent it properly, and match against live roles semantically instead of by
string.

I am a recruiter, not a software engineer by training. I have been building
toward this problem for two years.

---

## The lineage

This repository is the eleventh iteration. The arc matters more than any single
repo:

| # | Repo | What it added |
|---|---|---|
| 1 | `py_to_mysql_resparser` (Mar 2024) | Regex parsing into MySQL |
| 2 | `RezParser` | Structured extraction |
| 3 | `Resume-Cupidv1` | First matching attempt |
| 4 | `Resume-Cupid-RAG-Test` | Retrieval-augmented matching |
| 5 | `Resume_Cupid_CrewAI_HF_Llama3` | Multi-agent orchestration |
| 6 | `Resume-Cupid_Multi-Option-LLM` | Provider abstraction |
| 7 | `Resume-Cupid-Full-Stack` | End-to-end application |
| 8 | `Resumatch-AI` | Matching as the product |
| 9 | `Recruiter-Dashboard` | Recruiter-facing workflow |
| 10 | `Recruiting-Dashboard` | Pipeline management |
| 11 | **RecruitIQ** | Graph + vector matching, agent framework |

MySQL regex parser to CrewAI to RAG to a graph-backed platform. Each one taught
me what the previous one got wrong.

---

## What is actually here

A FastAPI backend (92 routes) and a Next.js front end, backed by a single
PostgreSQL database with `pgvector`. The browser only ever talks to Next, which
holds the session cookie and calls FastAPI server-side - so the API listens on
loopback and there is no CORS configuration anywhere.

**The resume parsing pipeline** was rebuilt in December 2026, after a harder
test showed how much the old one got wrong. A file reader turns the upload
into text without respelling anything: sidebars are read one column at a
time, ruled tables row by row, old `.doc` and RTF files natively, and scans,
phone photos and screenshots through OCR. A scanned page is also sent, as a
picture, to the hosted model, whose reading is the one that gets parsed; the
words it and OCR disagree on are stored with the result (a private install
sends no picture and reads scans with OCR alone). A model then copies that text into
a fixed answer format, word for word, and nothing rewrites its answer
afterwards. spaCy and regex extractors run only when the model returns
nothing usable. Last, a check with no model in it compares every job title,
employer, date and bullet in the result with the original text and flags
what was reworded, what is not in the original, dates beside the wrong job,
and original lines that are missing from the result.

**Candidate-job matching** scores role fit, skill overlap and experience
independently, then applies cross-domain penalties. A pre-K teacher does not
rank for a Data Engineer role just because both mention "leadership".

**Scoring transparency** is a screen every visitor can open
([recruitiq.io/transparency](https://recruitiq.io/transparency)) that shows how
every ranking and search is computed, read from the same code that computes it.
The demo dataset is fully synthetic and the traces carry no contact details, so
there was no reason to hide it behind a login - and a transparency page you
have to ask permission to see would undercut its own point. It lists the
two candidate fields the ranker reads (current title, skills) and the thirteen
it never reads (name, email, location, notes, company, status...), and that
second list is enforced by a test that rewrites every one of those fields and
asserts the score does not move. Pick a role and it traces every candidate,
including the ones below the threshold, step by step: skill overlap, the
cross-domain discount, role fit, seniority, the weighting tier, each penalty,
and the final number the Matching screen shows. No language model ranks
anyone; if the embedding endpoint is down the page says the similarities are
placeholders rather than passing them off as signal.

**Semantic search** embeds every candidate and job as a 768-dimension vector
(`nomic-embed-text`, served by an Ollama instance I already run for another
project) and ranks by cosine similarity in `pgvector`. "Machine learning
engineer with python" surfaces the NLP Engineers first - no keyword overlap
required.

**The AI assistant** is native LLM tool calling: the model reads the
conversation and picks from 8 tool definitions (semantic candidate search,
job matching, match explanation, salary benchmarks, pipeline stats...), each a
thin wrapper over the same services the REST API uses. This replaced a
4,338-line hand-written regex intent processor - the single largest deletion
in the codebase's history, and the code works better.

**The LLM provider chain** runs local-first: a `qwen3:8b` on my own GPU
(best-effort, hard 20-second cap so a demo visitor can never queue work behind
my other project's inference), falling through to OpenRouter, then Claude.
Structured outputs are schema-enforced where the provider supports it (Ollama
`format`, Claude `messages.parse`) and JSON-repaired where it does not - the
repair layer is scoped to exactly the tier that needs it.

**Which model parses resumes is decided by benchmark, not vibes.** The eval
harness (`evals/`) runs 30 synthetic hand-labeled resumes through the exact
production prompt, schema, and token budget, and scores field-by-field.
That benchmark starts from plain text and checks eight summary fields, so it
measures the model, not the parser. A second, harder eval
(`evals/corpus/README.md`, results in `evals/corpus_results.md`) sends 46
made-up PDF, Word, scanned and photographed files through the full upload
path and checks every job title, employer, date and bullet. The parser
rebuild was measured against that one:

| | old parser | rebuilt parser |
|---|---|---|
| Files it could not read | 11 of 46 | 0 of 46 |
| Facts that survive text extraction | 60% | 99.5% |
| Facts correct, given a perfect model | 64% | 100% |
| Facts correct, local `qwen3:8b` | 4% | 99.6% |
| Facts correct, hosted `gemini-3.1-flash-lite` | 49% | 99.6% |
| Invented items, hosted `gemini-3.1-flash-lite` | 15 | 1 |
| Invented items, local `qwen3:8b` | 264 | 1 |

What was still wrong after the rebuild was almost all OCR: a scan read as
"Leda team" for "Led a team" was copied faithfully, and the check could not
see it because it compares against the same misread text. Scanned pages are
now also read by the hosted model from the page picture, and OCR is kept as a
second reader whose disagreements are stored with the result. With that, and
an instruction about school names that wrap in a narrow column, the recorded
hosted run gets all 46 files fully right with nothing invented (41 before),
and the eight scans and photos go from 4 fully right to 8. Reading the
picture costs under a tenth of a cent a page and adds about two seconds to a
scan. The local-model rows were measured before this and read scans with OCR
alone, which is also what a private install does.

What that run cannot show: a scan where both readers misread the same word,
a scanned PDF that carries its own (possibly wrong) text layer, which is
trusted as text and never looked at as a picture, and anything about real
resumes, since every file in the corpus is made up.

The model benchmark below is older than the rebuild: it was measured in
August 2026 with the previous prompt and has not been re-run with the
current one.

| | overall | median latency | $/1k resumes |
|---|---|---|---|
| regex baseline | 49% | 0.03s | $0 |
| `qwen3:8b` (local) | 86% | 6.5s | $0 |
| **`gemini-2.5-flash-lite`** | **99%** | **2.6s** | **$0.83** |
| `gpt-5-nano` | 100% | 25.6s | $1.89 |
| `qwen3-32b` | 95% | 31.8s | $0.81 |

So resume parsing - low-volume and schema-critical - went to
`gemini-2.5-flash-lite`, while chat stays on the free local tier
([ADR 0002](docs/decisions/0002-per-task-llm-routing.md)). It now goes to
its successor, `gemini-3.1-flash-lite`: the older model has no
zero-data-retention endpoint, the account behind the demo allows nothing
else, and every parsing call had been failing over to the local model
without saying so. The file-based eval is what caught it. gpt-5-nano is the
accuracy winner but spends 10× the wall clock thinking; a first run scored it
53% because a provider bug reported truncated completions as successes -
building the eval found that bug and three others in production code, which
is most of why it was worth building.

---

## Honest status

This is a portfolio piece under active renovation, not a product. Being
specific about what is broken is more useful to you than a feature list:

- **Neo4j is gone.** It held 48 nodes and its vector indexes were
  misconfigured - 384-dimension indexes against 1536-dimension stored vectors -
  so the "graph layer" was concept, not capability. Phase 1b deleted it
  (~5,400 lines net, 31 packages including LangChain and the entire PyTorch
  stack) and rebuilt the vector layer on Postgres + `pgvector`: 768-dimension
  embeddings, working semantic search. `docker compose up -d db` is now the
  whole database story.
- **The AI layer was rebuilt in Phase 2.** The dead Nebius provider (HTTP 401
  on the primary path) and the 4,338-line regex intent processor are both
  gone, replaced by the provider chain and tool calling described above.
  Net across Phase 2: roughly 10,000 lines of provider spaghetti,
  intent regex, and their tests deleted.
- **The Streamlit app is gone.** Phase 3 replaced it with Next.js: eight
  screens, JWT in an httpOnly cookie, visitors auto-signed-in as a read-only
  demo user so a link from my résumé lands in a working product rather than a
  login form. TypeScript types are generated from the committed `openapi.json`,
  so a screen reading a field the API no longer returns fails the build instead
  of rendering a blank card. Deleting the old app also dropped nine declared
  dependencies nothing outside it imported - `streamlit` and its two add-ons,
  `pandas`, `scipy`, `plotly`, `altair`, `matplotlib`, `pyperclip` - which is
  27 packages once transitives are counted.
- **The test suite:** 269 passing Python tests plus 36 front-end unit tests and
  a Playwright journey through all eight screens. CI runs ruff, pytest against
  a pgvector service container, and typecheck/lint/test/build for the web app
  on every PR. See [documentation/TESTING.md](documentation/TESTING.md).

Full assessment and plan:
[docs/superpowers/specs/2026-08-26-recruitiq-portfolio-revival-design.md](docs/superpowers/specs/2026-08-26-recruitiq-portfolio-revival-design.md).

---

## Running it

Requires **Python 3.11+**, Poetry, Node 20+ and Docker. Redis and MinIO are
optional - the app degrades gracefully without them.

```bash
poetry install
cp .env.example .env        # fill in POSTGRES_* at minimum
docker compose up -d db     # pgvector Postgres on :5433
cd backend && poetry run alembic upgrade head && cd ..
npm --prefix web install
```

```bash
# Terminal 1 - API on :8010, loopback only
poetry run python -m uvicorn main:app --host 127.0.0.1 --port 8010 --app-dir backend

# Terminal 2 - the app on :3000
npm --prefix web run dev
```

Open `http://localhost:3000`; API docs are at `http://localhost:8010/docs`.
For a populated demo: `poetry run python scripts/seed_demo.py`, then
`poetry run python scripts/backfill_embeddings.py` to embed it for semantic
search.

The first matching request takes a few seconds while embeddings and matcher
caches warm; after that, requests are under 100 ms. (The infamous 27-second
cold start died with the Nebius provider in Phase 2.)

### Running it privately

The public demo sends resume prompts to a hosted model (de-identified after
the parse; see `/transparency`). A private install keeps everything on its own
hardware with two settings and an Ollama it runs:

```bash
LLM_PROVIDER_ORDER=ollama
LLM_PROVIDER_ORDER_RESUME_PARSING=ollama
OLLAMA_BASE_URL=http://<your-ollama-host>:11434
OLLAMA_NUM_CTX=8192
OLLAMA_CHAT_TIMEOUT=120
```

The last two are for parsing. Ollama's default context window is 4,096
tokens, and it drops the start of anything longer without saying so; a small
model also needs more than 20 seconds to write out a long resume.

Scans and photos need nothing further. A picture of a page is only ever sent
to a hosted provider that is in the parsing order, and never to Ollama, so
with the settings above no picture leaves the server and scans are read with
OCR (`tesseract`) on it. `IMAGE_READING_ENABLED=false` turns picture reading
off on an install that does use a hosted model.

Embeddings already run on Ollama. The transparency page reads this
configuration and reports when no resume text leaves the server. The only
other outbound calls are the market and salary web searches, which send a job
title, a place or an employer name, never candidate data, and are off when no
search key is set.
The trade-off used to be parse accuracy. On the file-based eval the local 8b
model now matches the hosted one: it gets 99.6% of facts right with those settings
(`evals/corpus_results.md`). It is slower, around 30 seconds a resume
against 3 for the hosted model.

An install that holds real candidates also sets `DEPLOYMENT_MODE=internal`
for both the API and the web process. That turns off the credential-less
demo sign-in and anonymous reads: every page and every API route except
sign-in, health, the OpenAPI pages and candidate status links needs a staff
session, and the shell stops describing itself as a demo. The default,
`public`, is what recruitiq.io runs.

Set `RETENTION_DAYS` (at least 30) to erase candidates nobody has worked on
for that long. A daily systemd timer runs `scripts/retention.py`, which uses
the same complete erasure as an admin's delete and records each one in the
audit log. Anyone with an application still in progress is held, never
erased. It only erases in internal mode; `--dry-run` lists what would go.

---

## Data

All candidate data in this repository is **synthetic**. Real resumes are
excluded by `.gitignore` and are never committed.

## License

[MIT](LICENSE)
