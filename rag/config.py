"""Central configuration for the Revolut RAG chatbot."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

RAW_XLSX = ROOT / "data" / "scraped_revolut_personal_data.xlsx"
PROCESSED_DIR = ROOT / "data" / "processed"
CLEAN_PATH = PROCESSED_DIR / "cleaned.jsonl"
INDEX_DIR = ROOT / "data" / "index"
GOLDEN_PATH = ROOT / "eval" / "golden_set.json"
RESULTS_DIR = ROOT / "eval" / "results"

# --- retrieval defaults (chosen from eval/run_eval.py results) ---
CHUNK_STRATEGY = os.getenv("CHUNK_STRATEGY", "qa")
EMBED_MODEL = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")
RERANK_MODEL = os.getenv("RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
USE_RERANK = os.getenv("USE_RERANK", "0") == "1"
TOP_K = int(os.getenv("TOP_K", "5"))
CANDIDATES = 30            # per retriever, before fusion
RRF_K = 60
# Golden-set results (eval/results): BM25 fusion lowered hit@3 at every weight and the
# MS-MARCO cross-encoder did not help, so production = dense only. Kept switchable.
RETRIEVAL_MODE = os.getenv("RETRIEVAL_MODE", "dense")       # dense | bm25 | hybrid
FUSION = os.getenv("FUSION", "linear")                      # "rrf" | "linear" (hybrid only)
SPARSE_WEIGHT = float(os.getenv("SPARSE_WEIGHT", "0.05"))   # BM25 weight (dense = 1.0)
# Below this best-dense-cosine the question is refused without calling the LLM.
# bge cosine scores are compressed (golden set: lowest in-scope query 0.66, off-topic median
# 0.60), so the gate is deliberately conservative - 0% false refusals there, ~65% of
# off-topic blocked (python eval/gate.py). Borderline questions reach the LLM, whose prompt
# tells it to say when the excerpts don't cover the question.
MIN_SCORE = float(os.getenv("MIN_SCORE", "0.64"))

# Extra browser origins allowed to call the API (comma separated), e.g. your Cloudflare Pages URL.
ALLOWED_ORIGINS = [o.strip().rstrip("/") for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]

# Optional access code for /api/chat (set it before exposing the app through a public tunnel).
APP_PASSWORD = os.getenv("APP_PASSWORD", "")

# --- LLM ---
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "") or os.getenv("GOOGLE_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

# Known query prefixes for embedding models that expect them.
QUERY_PREFIX = {
    "BAAI/bge-small-en-v1.5": "Represent this sentence for searching relevant passages: ",
    "BAAI/bge-base-en-v1.5": "Represent this sentence for searching relevant passages: ",
    "intfloat/e5-base-v2": "query: ",
}
DOC_PREFIX = {"intfloat/e5-base-v2": "passage: "}
