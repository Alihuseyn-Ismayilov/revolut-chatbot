"""Show the confidence-gate behaviour: best cosine per query for in-scope vs out-of-scope questions."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag import config as C  # noqa: E402
from rag.evaluate import load_golden  # noqa: E402
from rag.retriever import Retriever  # noqa: E402

r = Retriever(C.CHUNK_STRATEGY, C.EMBED_MODEL, C.RETRIEVAL_MODE, C.USE_RERANK)
g = load_golden()
ins = sorted((r.top_dense_score(i["query"]), i["query"]) for i in g if not i["oos"])
oos = sorted((r.top_dense_score(i["query"]), i["query"]) for i in g if i["oos"])
print("lowest in-scope:")
for s, q in ins[:8]:
    print(f"  {s:.3f}  {q}")
print("out-of-scope:")
for s, q in oos:
    print(f"  {s:.3f}  {q}")
for t in (0.55, 0.58, 0.60, 0.62, 0.65):
    fr = sum(s < t for s, _ in ins) / len(ins)
    ok = sum(s < t for s, _ in oos) / len(oos)
    print(f"threshold {t}: false-refusal {fr:.1%} | off-topic blocked {ok:.1%}")
