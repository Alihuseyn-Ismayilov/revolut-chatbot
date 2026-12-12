"""Steps 3 & 4 - embeddings, vector index and retrieval.

Dense   : local sentence-transformers model -> ChromaDB (cosine, persistent).
Sparse  : BM25 implemented here (no extra dependency) - catches exact terms such as
          "Revtag", "SEPA", "3D Secure", "CIFAS" that small embedders blur.
Fusion  : Reciprocal Rank Fusion of both ranked lists.
Rerank  : optional local cross-encoder over the fused candidates.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache

import numpy as np

from . import config as C
from .chunk import load_chunks, save_chunks, chunks_path
from .spell import SpellFixer

_STOP = set("""a an the and or of to in on for with is are was were be been it its this that these those
i me my we our you your do does did can could should would will how what why when where which who whom
if at by from as about into than then so not no am has have had""".split())


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)]
    return w


def tokenize(text: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP]


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.dl = np.array([len(d) for d in docs], dtype=float)
        self.avg = self.dl.mean()
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self.df = df
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: list[str]) -> np.ndarray:
        s = np.zeros(len(self.tf))
        for t in set(query):
            idf = self.idf.get(t)
            if idf is None:
                continue
            for i, tf in enumerate(self.tf):
                f = tf.get(t)
                if f:
                    s[i] += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.dl[i] / self.avg))
        return s


def _slug(model: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "-", model).strip("-")[-40:]


@lru_cache(maxsize=4)
def get_embedder(model: str):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(model, device="cpu")


@lru_cache(maxsize=2)
def get_reranker(model: str):
    from sentence_transformers import CrossEncoder
    return CrossEncoder(model, device="cpu")


def embed_docs(model: str, texts: list[str]) -> np.ndarray:
    pre = C.DOC_PREFIX.get(model, "")
    return get_embedder(model).encode([pre + t for t in texts], batch_size=32,
                                      normalize_embeddings=True, show_progress_bar=False)


def embed_query(model: str, q: str) -> np.ndarray:
    pre = C.QUERY_PREFIX.get(model, "")
    return get_embedder(model).encode([pre + q], normalize_embeddings=True)[0]


def _client():
    import chromadb
    C.INDEX_DIR.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(C.INDEX_DIR / "chroma"))


def collection_name(strategy: str, model: str) -> str:
    return f"{strategy}_{_slug(model)}"


def build_index(strategy: str, model: str, rebuild: bool = False):
    if rebuild or not chunks_path(strategy).exists():
        save_chunks(strategy)
    chunks = load_chunks(strategy)
    client = _client()
    name = collection_name(strategy, model)
    if not rebuild:
        try:
            col = client.get_collection(name)
            if col.count() == len(chunks):
                return col
        except Exception:
            pass
    try:
        client.delete_collection(name)
    except Exception:
        pass
    col = client.create_collection(name, metadata={"hnsw:space": "cosine"})
    vecs = embed_docs(model, [c["text"] for c in chunks])
    for i in range(0, len(chunks), 256):
        sl = slice(i, i + 256)
        col.add(
            ids=[c["chunk_id"] for c in chunks[sl]],
            embeddings=vecs[sl].tolist(),
            documents=[c["text"] for c in chunks[sl]],
            metadatas=[{"section": c["section"], "topic": c["topic"]} for c in chunks[sl]],
        )
    print(f"indexed {len(chunks)} chunks -> {name}")
    return col


class Retriever:
    def __init__(self, strategy: str = C.CHUNK_STRATEGY, model: str = C.EMBED_MODEL,
                 mode: str = "hybrid", rerank: bool = C.USE_RERANK, rerank_model: str = C.RERANK_MODEL,
                 sparse_weight: float = C.SPARSE_WEIGHT, fusion: str = C.FUSION, spell: bool = True):
        self.strategy, self.model, self.mode = strategy, model, mode
        self.sparse_weight, self.fusion = sparse_weight, fusion
        self.rerank, self.rerank_model = rerank, rerank_model
        self.chunks = load_chunks(strategy) if chunks_path(strategy).exists() else (save_chunks(strategy))
        self.by_id = {c["chunk_id"]: c for c in self.chunks}
        self.col = build_index(strategy, model)
        # BM25 sees breadcrumb + question + answer, so topic words count.
        self.bm25 = BM25([tokenize(c["text"]) for c in self.chunks])
        self.speller = SpellFixer([c["text"] for c in self.chunks]) if spell else None

    # -- individual retrievers -------------------------------------------------
    def prep(self, query: str) -> str:
        return self.speller.fix(query) if self.speller else query

    def dense(self, query: str, n: int) -> list[tuple[str, float]]:
        query = self.prep(query)
        res = self.col.query(query_embeddings=[embed_query(self.model, query).tolist()], n_results=n)
        return [(i, 1.0 - d) for i, d in zip(res["ids"][0], res["distances"][0])]

    def sparse(self, query: str, n: int) -> list[tuple[str, float]]:
        query = self.prep(query)
        s = self.bm25.scores(tokenize(query))
        top = np.argsort(-s)[:n]
        return [(self.chunks[i]["chunk_id"], float(s[i])) for i in top if s[i] > 0]

    # -- public ----------------------------------------------------------------
    def search(self, query: str, k: int = C.TOP_K) -> list[dict]:
        query = self.prep(query)
        n = C.CANDIDATES
        dense = self.dense(query, n) if self.mode in ("dense", "hybrid") else []
        sparse = self.sparse(query, n) if self.mode in ("bm25", "hybrid") else []
        dense_score = dict(dense)
        bm_score = dict(sparse)
        if self.mode == "dense":
            order = [i for i, _ in dense]
            fused = {i: s for i, s in dense}
        elif self.mode == "bm25":
            order = [i for i, _ in sparse]
            fused = bm_score
        elif self.fusion == "linear":
            # dense cosine + small lexical bonus (BM25 normalised to [0,1]) on the dense candidates
            allb = self.bm25.scores(tokenize(query))
            mx = allb.max() or 1.0
            idx = {c["chunk_id"]: j for j, c in enumerate(self.chunks)}
            fused = {i: s + self.sparse_weight * float(allb[idx[i]]) / mx for i, s in dense}
            order = sorted(fused, key=fused.get, reverse=True)
        else:
            fused = {}
            for ranked, w in ((dense, 1.0), (sparse, self.sparse_weight)):
                for r, (i, _) in enumerate(ranked):
                    fused[i] = fused.get(i, 0.0) + w / (C.RRF_K + r + 1)
            order = sorted(fused, key=fused.get, reverse=True)

        if self.rerank:
            cand = order[:20]
            ce = get_reranker(self.rerank_model).predict([(query, self.by_id[i]["text"]) for i in cand])
            ranked = sorted(zip(cand, ce), key=lambda x: -x[1])
            order = [i for i, _ in ranked]
            rr = {i: float(s) for i, s in ranked}
        else:
            rr = {}

        out = []
        for rank, i in enumerate(order[:k]):
            c = self.by_id[i]
            out.append({
                **c, "rank": rank + 1, "score": fused.get(i, 0.0),
                "dense_score": dense_score.get(i), "bm25_score": bm_score.get(i), "rerank_score": rr.get(i),
            })
        return out

    def top_dense_score(self, query: str) -> float:
        """Best cosine similarity in the whole index - used as an in-scope confidence signal."""
        d = self.dense(query, 1)
        return d[0][1] if d else 0.0
