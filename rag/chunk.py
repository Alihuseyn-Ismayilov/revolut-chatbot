"""Step 2 - chunking.

Two strategies are built so the golden set can pick the better one:

  qa     one chunk per FAQ row (question + answer). Precise, but many answers are
         short and meaningless alone ("Plan cost" -> "costs 3.99"), so every chunk
         carries a "Section > Topic" breadcrumb that is embedded with the text.
  topic  all FAQ rows of one help article joined together (rows are consecutive
         sub-questions of the same article). Windows of <= MAX_CHARS split at FAQ
         boundaries so no answer is cut mid-sentence.
"""
from __future__ import annotations

import json

import pandas as pd

from .clean import load_clean
from .config import INDEX_DIR

MAX_CHARS = 1500


def _crumb(section: str, topic: str) -> str:
    return f"{section} > {topic}"


def qa_chunks(df: pd.DataFrame) -> list[dict]:
    out = []
    for i, r in enumerate(df.to_dict("records")):
        out.append({
            "chunk_id": f"qa{i:04d}",
            "section": r["section"], "section_slug": r["section_slug"], "topic": r["topic"],
            "question": r["question"], "answer": r["answer"],
            "text": f"{_crumb(r['section'], r['topic'])}\nQ: {r['question']}\nA: {r['answer']}",
            "row_ids": [int(r["row_id"])],
        })
    return out


def topic_chunks(df: pd.DataFrame) -> list[dict]:
    out: list[dict] = []
    for (slug, topic), g in df.groupby(["section_slug", "topic"], sort=False):
        section = g.section.iloc[0]
        cur: list[str] = []
        cur_len = 0
        cur_rows: list[int] = []

        def flush():
            nonlocal cur, cur_len, cur_rows
            if not cur:
                return
            body = "\n\n".join(cur)
            out.append({
                "chunk_id": f"tp{len(out):04d}", "section": section, "section_slug": slug,
                "topic": topic, "question": "", "answer": body,
                "text": f"{_crumb(section, topic)}\n{body}", "row_ids": cur_rows,
            })
            cur, cur_len, cur_rows = [], 0, []

        for r in g.to_dict("records"):
            block = f"Q: {r['question']}\nA: {r['answer']}"
            if cur and cur_len + len(block) > MAX_CHARS:
                flush()
            cur.append(block)
            cur_len += len(block)
            cur_rows.append(int(r["row_id"]))
        flush()
    return out


STRATEGIES = {"qa": qa_chunks, "topic": topic_chunks}


def chunks_path(strategy: str):
    return INDEX_DIR / f"chunks_{strategy}.jsonl"


def save_chunks(strategy: str) -> list[dict]:
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    chunks = STRATEGIES[strategy](load_clean())
    with open(chunks_path(strategy), "w", encoding="utf8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    lens = pd.Series([len(c["text"]) for c in chunks])
    print(f"[{strategy}] {len(chunks)} chunks | chars mean={lens.mean():.0f} p95={lens.quantile(.95):.0f} max={lens.max()}")
    return chunks


def load_chunks(strategy: str) -> list[dict]:
    with open(chunks_path(strategy), encoding="utf8") as f:
        return [json.loads(line) for line in f]


if __name__ == "__main__":
    for s in STRATEGIES:
        save_chunks(s)
