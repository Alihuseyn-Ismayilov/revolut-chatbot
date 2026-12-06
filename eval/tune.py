"""Tune lexical fusion + reranker choice on the golden set (no LLM).

    python eval/tune.py [embedding-model]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag.evaluate import evaluate, load_golden  # noqa: E402
from rag.retriever import Retriever  # noqa: E402

MODEL = sys.argv[1] if len(sys.argv) > 1 else "BAAI/bge-small-en-v1.5"
golden = load_golden()


def show(tag, m):
    print(f"{tag:<52} H@1={m['hit@1']:.3f} H@3={m['hit@3']:.3f} H@5={m['hit@5']:.3f} MRR={m['mrr']:.3f}", flush=True)


for strat in ("qa", "topic"):
    r = Retriever(strat, MODEL, "hybrid", False, fusion="linear")
    for w in (0.0, 0.02, 0.05, 0.1, 0.2):
        r.sparse_weight = w
        show(f"{strat} linear-fusion bm25_w={w}", evaluate(r, golden))
    r.sparse_weight = 0.0
    for rm in ("cross-encoder/ms-marco-MiniLM-L-6-v2",):
        r.rerank, r.rerank_model = True, rm
        show(f"{strat} dense + rerank {rm.split('/')[-1]}", evaluate(r, golden))
