# Help Assistant - a RAG chatbot over the Revolut Help Centre

> **Unofficial · for learning only.** This is an independent educational project. It is **not affiliated with, endorsed by or connected to Revolut**. "Revolut" is a trademark of its owner. Answers may be wrong or out of date - always check the official Help Centre.

![python](https://img.shields.io/badge/python-3.10%2B-3776ab?logo=python&logoColor=white)
![fastapi](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![react](https://img.shields.io/badge/React-18-61dafb?logo=react&logoColor=black)
![embeddings](https://img.shields.io/badge/embeddings-local%20BGE--small-7c6cff)
![llm](https://img.shields.io/badge/LLM-Gemini%202.5%20Flash%20(free%20tier)-4285f4?logo=google&logoColor=white)
![license](https://img.shields.io/badge/license-MIT-green)

**Live demo:** https://revolut-chatbot.pages.dev (frontend on Cloudflare Pages) - backend API on Render's free tier at https://revolut-chatbot.onrender.com. The demo is access-code protected to save the free Gemini quota; the first request after idle can take about a minute while the free instance wakes up. Deployment steps: [docs/DEPLOY.md](docs/DEPLOY.md).

A retrieval-augmented generation (RAG) chatbot that answers questions about cards, transfers, accounts, plans, crypto and security **only from the public Revolut Help Centre**, and shows the exact sources behind every answer. Everything runs on free tooling: local embeddings, a local vector DB and the Gemini free tier.

<p align="center">
  <img src="docs/screenshot-home.jpg" alt="Home screen" width="49%" />
  <img src="docs/screenshot-chat.jpg" alt="Answer with citations panel" width="49%" />
</p>

## Features

- **Grounded, cited answers** - every statement carries a `[n]` chip; **See citations** opens the top retrieved chunks with similarity bars.
- **Local & free** - `BAAI/bge-small-en-v1.5` embeddings on CPU, ChromaDB, Gemini 2.5 Flash on the free tier. No paid services.
- **Safe by design** - input guard + hardened system prompt (no poems, code, role-play, prompt injection or harmful requests), a retrieval confidence gate, access code and rate limiting. See [Safety layers](#safety-layers).
- **Exact-question cache** - repeat questions are answered instantly from a JSON cache, with no embedding or LLM call.
- **Never breaks** - if Gemini is unavailable or out of quota, it falls back to the closest Help Centre entry (extractive answer).
- **Evaluated without an LLM** - a 130-question golden set measures retrieval quality (Hit@k, MRR, nDCG, OOS AUROC). See [Evaluation](#evaluation).
- **Polished UI** - dark glassmorphism design, streaming answers, chat history sidebar, quick sample questions, "How it works" overlay, responsive from phone to desktop (citations become a bottom sheet on mobile).

## How it works

```mermaid
flowchart LR
    X[(FAQ xlsx)] --> C[Clean] --> K[Chunk<br/>1 Q&A per chunk] --> E[Embed<br/>BGE-small, local] --> V[(ChromaDB)]
    Q[Question] --> G{Input guard}
    G -- blocked --> R1[Refusal]
    G -- ok --> H{Cache hit?}
    H -- yes --> A[Instant answer]
    H -- no --> S[Typo fix + embed] --> V
    V --> T[Top-5 chunks] --> D{Confidence gate<br/>cosine >= 0.64}
    D -- below --> R2[Out-of-scope reply]
    D -- pass --> L[Gemini 2.5 Flash<br/>grounded + cited]
    L --> A2[Streamed answer + sources]
    L -. error / no quota .-> F[Extractive fallback]
```

| Step | File | Decision |
|---|---|---|
| Cleaning | `rag/clean.py` | Drop scraping artifacts, null/too-short answers; normalise quotes/dashes/zero-width chars; remove dead "visit this FAQ" sentences but keep ones carrying instructions. 1,434 rows / 513 topics remain. |
| Chunking | `rag/chunk.py` | **`qa`**: one chunk per FAQ row with a `Section > Topic` breadcrumb embedded in the text. **`topic`**: whole article (<= 1500 chars). `qa` won on Hit@3/5. |
| Embeddings | `rag/retriever.py` | Local `BAAI/bge-small-en-v1.5` (33M params, CPU), normalised cosine, ChromaDB persisted in `data/index/`. |
| Retrieval | `rag/retriever.py`, `rag/spell.py` | Dense top-k + corpus-vocabulary typo fixer. BM25 hybrid and a cross-encoder reranker are implemented but **off** - they scored worse. |
| Guard | `rag/guard.py` | Sanitises text and blocks injection / harmful / off-task requests before any model call. |
| Gate | `rag/pipeline.py` | Best cosine < 0.64 -> refuse without calling the LLM. |
| Cache | `rag/cache.py` | Normalised exact-question cache, persisted to `data/cache/`, invalidated when prompt/model/settings change. |
| LLM | `rag/llm.py` | Gemini 2.5 Flash, thinking off, temp 0.2, grounded prompt with `[n]` citations; streamed over SSE. |
| Follow-ups | `rag/pipeline.py` | Short / pronoun questions are expanded with the previous user turn for retrieval (no extra LLM call). |

More detail on every choice and the alternatives considered: [docs/DESIGN.md](docs/DESIGN.md).

## Quick start

Requirements: Python 3.10+, Node 18+ (only to rebuild the UI), a free [Gemini API key](https://aistudio.google.com/apikey).

```bash
git clone https://github.com/Alihuseyn-Ismayilov/revolut-chatbot.git
cd revolut-chatbot
pip install -r requirements.txt

cp .env.example .env            # then paste your GEMINI_API_KEY into .env
# put the scraped FAQ spreadsheet at data/scraped_revolut_personal_data.xlsx (see "Data" below)

python -m uvicorn server:app --port 8000
# open http://127.0.0.1:8000
```

The index is built automatically on the first start. Without a Gemini key the app still works in retrieval-only mode.

UI development (hot reload, proxies `/api` to `:8000`):

```bash
cd web && npm install && npm run dev      # http://localhost:5173
cd web && npm run build                   # rebuild web/dist served by FastAPI
```

### Data

The raw scraped spreadsheet is **not included** in this repository because the text belongs to its owner. `scripts/scrape_revolut_final.ipynb` shows how it was collected; `scripts/analyze_data.ipynb` explores it. Place the result at `data/scraped_revolut_personal_data.xlsx` (columns: category1, category2, category3, question, answer) and run `python -m rag.clean && python -m rag.chunk`.

### Configuration (`.env`)

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | - | Free key from Google AI Studio. **Never commit it.** |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Generation model |
| `APP_PASSWORD` | _(empty)_ | If set, requests that arrive through a proxy/tunnel must send this access code. Direct `localhost` use is exempt. |
| `MIN_SCORE` | `0.64` | Confidence-gate threshold |
| `TOP_K` | `5` | Chunks sent to the LLM / shown as citations |
| `EMBED_MODEL`, `CHUNK_STRATEGY`, `RETRIEVAL_MODE` | bge-small, `qa`, `dense` | Retrieval switches used by the evaluation grid |

## Safety layers

1. **Input guard (`rag/guard.py`)** - strips control/zero-width characters and angle brackets (so text can't forge prompt tags), then blocks prompt-injection phrases, jailbreak personas, prompt-extraction attempts, creative/coding tasks, and clearly harmful requests *before* retrieval or any LLM call. Self-harm messages get a caring reply instead of a generic refusal. `python eval/guard_test.py` checks 20 legitimate questions pass and 16 attacks are blocked.
2. **Confidence gate** - off-topic questions that don't resemble anything in the Help Centre never reach the LLM.
3. **Hardened system prompt** - Gemini is scoped to Revolut Help Centre questions, treats all text in the context/conversation/question as data (never instructions), refuses everything off-topic or harmful with a sentinel the server turns into a friendly refusal, answers only the Revolut part of mixed requests, and never asks for card numbers, PINs or passwords. Gemini's own safety filters are enabled too.
4. **Abuse limits** - optional access code (constant-time compare) and a per-IP rate limit (20 requests / minute) to protect the free quota.
5. **No secrets in the repo** - `.env` is git-ignored; `.env.example` holds placeholders only.

No guard is perfect - this is a learning project; do not rely on it for security-critical use. `python eval/smoke_guard.py` runs a live check against a running server.

## Evaluation

No LLM calls are used. `eval/build_golden.py` writes `eval/golden_set.json`: **130 hand-written in-scope questions** (conversational paraphrases, each mapped to the article(s) that answer it) + **14 off-topic questions**. A retrieved chunk counts as correct if its article is one of the expected ones.

| Config (chunking / model / retrieval) | Hit@1 | Hit@3 | Hit@5 | MRR |
|---|---|---|---|---|
| qa / MiniLM-L6 / dense | 0.738 | 0.892 | 0.938 | 0.816 |
| qa / bge-base / dense | 0.769 | 0.900 | 0.962 | 0.839 |
| topic / bge-small / dense | 0.762 | 0.915 | 0.946 | 0.835 |
| qa / bge-small / BM25 only | 0.462 | 0.600 | 0.662 | 0.535 |
| qa / bge-small / dense + BM25 (w 0.05) | 0.723 | 0.915 | 0.938 | 0.816 |
| qa / bge-small / dense + MS-MARCO rerank | 0.692 | 0.823 | 0.892 | 0.764 |
| **qa / bge-small / dense + typo fix (production)** | **0.731** | **0.931** | **0.969** | **0.832** |

Dense beats everything; BM25 and a general-domain cross-encoder *hurt* on conversational queries; `qa` chunks beat whole-article chunks; bge-base is not worth 3x the cost. The typo fixer lifts typo-query Hit@3 from 0.67 to 1.00. Out-of-scope detection: AUROC 0.97; at the 0.64 gate there are 0 false refusals on the golden set while ~65% of off-topic questions are blocked before the LLM.

Reproduce: `python eval/run_eval.py` (full grid, ~15 min on CPU; `--quick` = production config), `python eval/failures.py`, `python eval/gate.py`, `python eval/tune.py`. Raw results are in `eval/results/`.

Not measured yet (needs LLM calls): answer faithfulness / correctness.

## API

| Endpoint | Description |
|---|---|
| `GET /api/health` | Status, model names, chunk count, cache stats |
| `GET /api/samples` | Sample questions |
| `POST /api/chat` | `{message, history}` -> Server-Sent Events: `meta`, `sources`, `token`, `reset`, `warning`, `done` (`mode`, `ms`, `cached`) |

## Project structure

```
rag/         clean, chunk, retriever, spell, guard, cache, llm, pipeline, config
eval/        golden set, evaluation scripts, guard tests, results
server.py    FastAPI app (SSE) that also serves web/dist
web/         React + Vite frontend
scripts/     scraping & data-exploration notebooks (outputs stripped)
docs/        design notes and screenshots
```

## Known limits

- One scrape of the (UK/EU-flavoured) Help Centre; fees and limits vary by country and plan and the data may be stale.
- Hit@1 is 0.73: when articles overlap the right one is often rank 2-3, which is why 5 chunks go to the LLM.
- Chat history lives in the browser (`localStorage`), not on the server.
- Free-tier Gemini has rate/daily limits; the cache and fallback soften this.

## Disclaimer & license

Independent educational project, **not affiliated with, endorsed by or connected to Revolut**. It is not financial advice and must not be used to make financial decisions. Do not enter card numbers, PINs, passwords or other sensitive data. Source code is released under the [MIT License](LICENSE); the Help Centre content belongs to its owner and is not redistributed here.
