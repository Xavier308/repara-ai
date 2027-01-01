# Repara AI

English | [Español](README.es.md)

**Ask a machine's manual what's wrong, and get the fix with the page it came from.**

Live at **[repara.xavierjcruz.dev](https://repara.xavierjcruz.dev)**. Enter as a guest, no email needed. If nobody has used it for a while, the first load takes a few seconds while the server wakes up.

![A machine's page: nameplate, assistant, signed repair log and known issues](docs/machine.png)

## The problem

When a machine stops, the answer is usually somewhere in a manual hundreds of pages long, or in the head of whoever fixed it last time. Repara AI puts both in one place: the manuals, the known issues, and a signed record of what was done.

It works in English and Spanish, and on a phone.

## What it does

- **Answers with sources.** Ask in English or Spanish. The assistant searches the manual, reads the pages it needs, and cites them. Each citation opens the PDF at that page.
- **Reads the manuals you upload**, scanned ones included.
- **Works by voice.** Tap the microphone, talk, and hear a short summary while the full answer stays on screen.
- **Keeps a signed repair log.** Entries lock after 24 hours; after that you can only add notes. The assistant can read it: "when was this last replaced?"
- **Supports teams**, with admin, technician and learner roles, and an activity log.
- **Tracks training**: signed competency checklists that expire, plus review questions drawn from the manual.
- **Prints QR labels** that open a machine's page when scanned.
- **Shows what needs attention**: unsolved repairs, expired training, recurring issues.

To see it with data, enter as a guest and pick a clinical lab, a 3D print farm or a biopharma plant on Home.

![Dashboard with unsolved repairs, expired training and work per week](docs/dashboard.png)

## Does the assistant get it right?

The repo includes [40 test questions](backend/repara/evaluation/questions.json) written from the manuals of six example machines. 34 have a known answer and page. The other 6 ask for something the manual doesn't say, such as how to connect an espresso machine to WiFi, where the right answer is to admit it.

| Measure | Result |
|---|---|
| Correct answers | 34 of 34 |
| Cited a page that contains the answer | 34 of 34 |
| Admitted the manual doesn't cover it | 6 of 6 |
| Time per answer | 4.9 s median, 10.4 s at the 95th percentile |
| Cost per answer | $0.0022 |

First run, December 31, 2026, with `mistralai/mistral-5-flash`. The [live report](https://repara.xavierjcruz.dev/api/evaluation) has every question and answer.

How to read these numbers:

- They are factual questions with one clear answer. They don't measure open-ended diagnosis, which is harder.
- Citations are checked by code. Correctness is graded by a different model against a reference answer.
- In two cases the assistant cited a page that wasn't on the expected list. The manual repeats the same answer there, so those pages were added. Before that fix the score was 32 of 34.
- 40 questions is a small set: a perfect score here doesn't mean it never fails.

## How it works

```
React (static) ──► FastAPI + background jobs ──► Postgres (data, vectors, job queue)
                          │        │
                          │        └──► S3 bucket (photos and manuals)
                          └──► OpenRouter (language and speech models)
```

**Reading a manual.** A background job extracts the text of every page and runs OCR on the scanned ones. A model then builds an outline with page ranges and short summaries.

**Answering.** The model gets the outline and read-only tools limited to that machine: search the manual, read pages, search known issues, read the repair log. The server removes any citation to a page the model was never shown.

## Decisions worth explaining

| Decision | Why |
|---|---|
| The model navigates the manual instead of receiving pre-selected chunks | It reads whole pages in context, and every citation can be checked against what it actually saw |
| One service and one database: no Redis, no separate vector store | Postgres handles the data, the vectors and the job queue. Less to run and to pay for |
| No activity when idle | No polling and no open connections, so Railway can put the app to sleep instead of billing compute around the clock |
| PDFs open in a separate process with a memory limit and no secrets | A damaged or malicious file can't take down the app |
| Example machines are copy-on-write | Customizing one creates a single row, and later improvements still reach everyone |
| Known issues are searched three ways: words, spelling and meaning | A Spanish question finds an issue written in English, and an exact error code always comes first |
| Signed records keep a copy of the name, email and issue | The log stays true even if someone leaves or the issue is edited |

## Stack

**Backend:** Python 3.13, FastAPI, SQLAlchemy 2 (async), Alembic, Postgres with pgvector and pg_trgm, ONNX Runtime for local embeddings, pypdfium2, Tesseract.
**Frontend:** React, TypeScript, Vite, TanStack Query.
**Infrastructure:** Docker, Railway, defined as code in [`.railway/railway.ts`](.railway/railway.ts).

The backend has more than 260 tests, which run against a real Postgres. They cover permissions, query counts and the assistant's citations.

## Run it locally

With [Docker Desktop](https://www.docker.com/products/docker-desktop/) running:

```bash
docker compose up --build
```

Open http://localhost:8000. The assistant and voice need an `OPENROUTER_API_KEY` in your environment, and using them spends credits. The rest of the app works without it.

Development setup, tests, deployment and a longer tour of each feature are in the [Spanish README](README.es.md).

## Background

Repara AI is a rebuild of [RepairMate](https://github.com/Xavier308/RepairMate_2025), a capstone project. Built by Xavier Cruz.
