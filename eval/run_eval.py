"""Compare chunking x embedding x retrieval-mode configs on the golden set (no LLM).

    python eval/run_eval.py            # full comparison grid
    python eval/run_eval.py --quick    # only the production config
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag import config as C  # noqa: E402
from rag.chunk import save_chunks  # noqa: E402
from rag.evaluate import evaluate, load_golden, validate_golden  # noqa: E402
from rag.retriever import Retriever  # noqa: E402

MODELS = ["sentence-transformers/all-MiniLM-L6-v2", "BAAI/bge-small-en-v1.5", "BAAI/bge-base-en-v1.5"]


def row(name, m, secs):
    return (f"{name:<58} H@1={m['hit@1']:.3f} H@3={m['hit@3']:.3f} H@5={m['hit@5']:.3f} "
            f"MRR={m['mrr']:.3f} nDCG@5={m['ndcg@5']:.3f} | OOS AUROC={m['oos_auroc']:.3f} ({secs:.0f}s)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--rebuild", action="store_true")
    a = ap.parse_args()
    golden = load_golden()
    C.RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    grid = []
    if a.quick:
        grid.append((C.CHUNK_STRATEGY, C.EMBED_MODEL, C.RETRIEVAL_MODE, C.USE_RERANK))
    else:
        for strat in ("qa", "topic"):
            grid.append((strat, MODELS[1], "bm25", False))
            for m in MODELS:
                grid.append((strat, m, "dense", False))
                grid.append((strat, m, "hybrid", False))
        for strat in ("qa", "topic"):
            grid.append((strat, MODELS[1], "hybrid", True))
            grid.append((strat, MODELS[2], "hybrid", True))

    for s in ("qa", "topic"):
        if a.rebuild or not (C.INDEX_DIR / f"chunks_{s}.jsonl").exists():
            save_chunks(s)

    results, validated = {}, False
    for strat, model, mode, rerank in grid:
        t = time.time()
        r = Retriever(strat, model, mode, rerank)
        if not validated:
            probs = validate_golden(r, golden)
            if probs:
                print("GOLDEN SET PROBLEMS:\n  " + "\n  ".join(probs))
            validated = True
        m = evaluate(r, golden)
        name = f"{strat:<5}| {model.split('/')[-1]:<22}| {mode:<6}{'+rerank' if rerank else ''}"
        print(row(name, m, time.time() - t), flush=True)
        results[name] = m

    out = C.RESULTS_DIR / ("quick.json" if a.quick else "grid.json")
    out.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf8")
    print("saved", out)


if __name__ == "__main__":
    main()
