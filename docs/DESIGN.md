# Design decisions

Every choice below was either measured on the golden set (`eval/`) or reasoned through; "not tested" is stated explicitly.

## Pipeline choices and alternatives

| Step | Chosen | Alternatives | Why / evidence |
|---|---|---|---|
| Chunking | One Q&A per chunk + `Section > Topic` breadcrumb | Whole article (`topic`) | Measured: `qa` Hit@3 0.931 vs `topic` 0.915. Short answers ("Cost: 8.99/month") need the breadcrumb to mean anything; long articles dilute the embedding. |
| Embeddings | `bge-small-en-v1.5` (local, CPU) | MiniLM-L6, bge-base, paid APIs | Measured: MiniLM Hit@3 0.892, bge-base 0.900 (Hit@1 0.769) at ~3x the cost. Local = free, private, no quota. |
| Vector store | ChromaDB (persistent, cosine) | FAISS, pgvector | Not benchmarked: 1.4k chunks is tiny, so any store is fast; Chroma gives persistence and metadata for free. |
| Retrieval | Dense top-5 | BM25, hybrid RRF/linear, cross-encoder rerank | Measured: BM25 alone 0.600; RRF hybrid ~0.754; linear BM25 (w 0.05) 0.915; MS-MARCO rerank 0.823 - all below dense 0.931. Conversational questions favour semantics over keywords. `bge-reranker` not tested (too slow on CPU). |
| Typos | Corpus-vocabulary spell fixer (difflib) | LLM rewrite | Measured: typo-query Hit@3 0.67 -> 1.00 with no LLM call. |
| Scope control | Cosine gate at 0.64 | LLM-only refusal, classifier | Measured: AUROC 0.97; 0 false refusals on the golden set, ~65% of off-topic blocked pre-LLM. The prompt handles the borderline rest. |
| Generation | Gemini 2.5 Flash (thinking off, temp 0.2) | Local LLM (Ollama), other APIs | Free tier, fast streaming, good grounding. Not benchmarked against alternatives. |
| Citations | `[n]` markers mapped to retrieved chunks | Post-hoc attribution | Prompt-enforced; UI links each marker to its chunk. Faithfulness not yet measured. |
| Follow-ups | Prepend previous user turn for short/pronoun questions | LLM query rewriting | No extra LLM call; good enough for common follow-ups. |
| Safety | Regex guard + hardened prompt + gate + rate limit | LLM moderation endpoint | Cheap, deterministic, zero quota. Regexes can be bypassed; the prompt is the second layer. |
| Cache | Exact normalised question -> recorded events (JSON) | Semantic cache | Exact-match is safe (no wrong-answer risk) and instant. A semantic cache would hit more but can return a subtly wrong answer; not built. |

## Evaluation approach

- **Retrieval only, no LLM**: Hit@1/3/5, MRR, nDCG@5 on 130 questions; AUROC of top-1 cosine for 14 off-topic questions.
- **Strict labels**: a hit needs the expected *article*; near-miss answers in another article count as misses, so scores are conservative.
- **Alternative / future evaluations** (need LLM calls): faithfulness (answer supported by cited chunks), answer correctness vs reference, LLM-as-judge, adversarial prompt-injection suite run end-to-end (`eval/smoke_guard.py` is a small start), latency and cost tracking.

## Safety design

Defence in depth, cheapest layer first: sanitise -> regex guard -> cache -> retrieval confidence gate -> hardened Gemini prompt with a refusal sentinel -> Gemini safety filters. The model treats context, history and question as untrusted data, never as instructions. The refusal sentinel (`<<OUT_OF_SCOPE>>`) is replaced server-side with a friendly message and the citations are cleared.

## Deployment notes

- Backend needs: the embedding model (~130 MB), the Chroma index (built on first start from the dataset) and `GEMINI_API_KEY` as a **secret environment variable** (never in the repo).
- Static hosts (GitHub Pages, Cloudflare Pages) can serve `web/dist` only; the API must run elsewhere (Hugging Face Spaces Docker, Cloud Run, a VM...).
- Set `APP_PASSWORD` for any public deployment to protect the free quota.
