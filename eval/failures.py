"""Print golden-set failures (relevant chunk not in top-3) and out-of-scope gate stats for one config.

    python eval/failures.py [qa|topic] [model]
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag import config as C  # noqa: E402
from rag.evaluate import evaluate, load_golden  # noqa: E402
from rag.retriever import Retriever  # noqa: E402

strat = sys.argv[1] if len(sys.argv) > 1 else C.CHUNK_STRATEGY
model = sys.argv[2] if len(sys.argv) > 2 else C.EMBED_MODEL
r = Retriever(strat, model, C.RETRIEVAL_MODE, C.USE_RERANK)
m = evaluate(r, load_golden())
fails = m.pop("failures")
print(json.dumps(m, indent=1))
for x in fails:
    print(f"\n{x['id']} {x['query']!r}  first relevant rank: {x['first_rel_rank']}")
    print("   expected:", x["expected"][:3])
    for g in x["got"]:
        print("   got     :", g)
