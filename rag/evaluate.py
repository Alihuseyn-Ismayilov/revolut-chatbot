"""Retrieval evaluation against the golden set. Pure retrieval metrics - no LLM calls."""
from __future__ import annotations

import json
import math
import re

import numpy as np

from .config import GOLDEN_PATH
from .retriever import Retriever


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def load_golden() -> list[dict]:
    return json.loads(GOLDEN_PATH.read_text(encoding="utf8"))


def is_relevant(chunk: dict, item: dict) -> bool:
    if norm(chunk["topic"]) not in {norm(t) for t in item["expected_topics"]}:
        return False
    rx = item.get("must_contain")
    return not rx or re.search(rx, chunk["text"]) is not None


def validate_golden(retriever: Retriever, golden: list[dict]) -> list[str]:
    """Every expected topic must exist, and every item must have >=1 relevant chunk."""
    problems = []
    topics = {norm(c["topic"]) for c in retriever.chunks}
    for it in golden:
        if it["oos"]:
            continue
        for t in it["expected_topics"]:
            if norm(t) not in topics:
                problems.append(f"{it['id']}: unknown topic '{t}'")
        if not any(is_relevant(c, it) for c in retriever.chunks):
            problems.append(f"{it['id']}: no relevant chunk exists ({it['query']})")
    return problems


def auroc(pos: list[float], neg: list[float]) -> float:
    """P(score(in-scope) > score(out-of-scope))."""
    if not pos or not neg:
        return float("nan")
    return float(np.mean([(p > n) + 0.5 * (p == n) for p in pos for n in neg]))


def evaluate(retriever: Retriever, golden: list[dict], k: int = 5) -> dict:
    ins = [g for g in golden if not g["oos"]]
    oos = [g for g in golden if g["oos"]]
    hits1 = hits3 = hits5 = 0
    rr, ndcg, cover = [], [], []
    per_tag: dict[str, list[int]] = {}
    fails = []
    in_scores = []
    for it in ins:
        res = retriever.search(it["query"], k)
        rel = [is_relevant(c, it) for c in res]
        first = next((i for i, r in enumerate(rel) if r), None)
        hits1 += first is not None and first < 1
        hits3 += first is not None and first < 3
        hits5 += first is not None and first < 5
        rr.append(1 / (first + 1) if first is not None else 0.0)
        dcg = sum(r / math.log2(i + 2) for i, r in enumerate(rel))
        n_rel_total = sum(is_relevant(c, it) for c in retriever.chunks)
        idcg = sum(1 / math.log2(i + 2) for i in range(min(k, n_rel_total)))
        ndcg.append(dcg / idcg if idcg else 0.0)
        exp = {norm(t) for t in it["expected_topics"]}
        cover.append(len({norm(c["topic"]) for c, r in zip(res, rel) if r}) / min(len(exp), k))
        per_tag.setdefault(it["tag"], []).append(int(first is not None and first < 3))
        in_scores.append(retriever.top_dense_score(it["query"]))
        if first is None or first >= 3:
            fails.append({"id": it["id"], "query": it["query"], "expected": it["expected_topics"],
                          "got": [f"{c['topic']} | {c['question'][:40]}" for c in res[:3]],
                          "first_rel_rank": None if first is None else first + 1})
    n = len(ins)
    oos_scores = [retriever.top_dense_score(it["query"]) for it in oos]
    # best gate threshold = maximises balanced accuracy
    cands = sorted(set(in_scores + oos_scores))
    best = max(((np.mean([s >= t for s in in_scores]) + np.mean([s < t for s in oos_scores])) / 2, t) for t in cands) if oos else (0, 0)
    return {
        "n_in_scope": n, "n_oos": len(oos),
        "hit@1": hits1 / n, "hit@3": hits3 / n, "hit@5": hits5 / n,
        "mrr": float(np.mean(rr)), "ndcg@5": float(np.mean(ndcg)), "topic_recall@5": float(np.mean(cover)),
        "hit@3_by_tag": {t: round(float(np.mean(v)), 3) for t, v in per_tag.items()},
        "oos_auroc": auroc(in_scores, oos_scores),
        "gate_best_threshold": float(best[1]), "gate_balanced_acc": float(best[0]),
        "in_scope_score_min/median": [round(min(in_scores), 3), round(float(np.median(in_scores)), 3)],
        "oos_score_median/max": [round(float(np.median(oos_scores)), 3), round(max(oos_scores), 3)] if oos else None,
        "failures": fails,
    }
