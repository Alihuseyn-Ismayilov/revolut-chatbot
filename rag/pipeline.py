"""End-to-end RAG: contextualise query -> retrieve -> confidence gate -> generate."""
from __future__ import annotations

import re
import time
from typing import Iterator

from . import config as C
from . import guard, llm
from .cache import AnswerCache
from .retriever import Retriever

OUT_OF_SCOPE_MSG = (
    "I can only help with Revolut questions - things like cards, transfers, accounts, plans, "
    "crypto, security or investing. I couldn't find anything about that in the Help Centre. "
    "Try rephrasing, or ask me something like *\"How do I freeze my card?\"*."
)
_NOTE_TAIL = " This is the closest Help Centre entry instead.)_"
LLM_DOWN_NOTES = {
    "quota": "\n\n_(The free Gemini quota is used up for now, so the AI can't write an answer." + _NOTE_TAIL,
    "timeout": "\n\n_(Gemini took too long to reply - the free tier can be slow when many people use it. Please try again." + _NOTE_TAIL,
    "overloaded": "\n\n_(Gemini is overloaded or unreachable right now." + _NOTE_TAIL,
    "empty": "\n\n_(Gemini returned no answer (overload or its safety filter)." + _NOTE_TAIL,
    "nokey": "\n\n_(No Gemini key is configured on this server." + _NOTE_TAIL,
    "error": "\n\n_(AI answer generation is unavailable right now." + _NOTE_TAIL,
}
_RARE_DF = 8          # a product word found in <= this many Help Centre rows counts as "barely covered"
# Financial-product words people ask about that a payments Help Centre may not document. Only flagged when the data
# really is thin on them (document frequency check) and none of the retrieved chunks mention them.
_WATCH = {"loan", "mortgage", "overdraft", "borrow", "lend", "lending", "pension", "payday", "credit score", "annuity"}

_FOLLOWUP = re.compile(r"^(and|but|also|what about|how about|why|so|then|ok|okay)\b|\b(it|that|this|they|them|those|these|there)\b", re.I)

SAMPLE_QUESTIONS = [
    "How do I freeze my card?",
    "What are the fees for ATM withdrawals?",
    "Why is my transfer still pending?",
    "How do I verify my identity?",
    "What's included in the Metal plan?",
    "How do I dispute a card payment?",
    "Is my money safe if Revolut goes bankrupt?",
    "How do I buy and sell crypto?",
    "What is a Revtag?",
    "How do I set up a Direct Debit?",
]


def contextualise(question: str, history: list[dict]) -> str:
    """Cheap follow-up handling (no LLM call): prepend the previous user turn to short/pronoun questions."""
    prev = [m["content"] for m in history if m["role"] == "user"]
    if prev and (len(question.split()) <= 6 or _FOLLOWUP.search(question)) and len(question.split()) <= 12:
        return f"{prev[-1]} {question}"
    return question


class RagPipeline:
    def __init__(self):
        self.retriever = Retriever(C.CHUNK_STRATEGY, C.EMBED_MODEL, C.RETRIEVAL_MODE, C.USE_RERANK)
        self.cache = AnswerCache()

    def retrieve(self, question: str, history: list[dict] | None = None, k: int = C.TOP_K):
        q = contextualise(question, history or [])
        conf = self.retriever.top_dense_score(q)
        # follow-up contextualisation can drag a fresh topic down; keep the better of the two
        if q != question:
            conf = max(conf, self.retriever.top_dense_score(question))
        return q, conf, self.retriever.search(q, k)

    def _thin_terms(self, question: str, chunks: list[dict]) -> list[str]:
        """Question words that the knowledge base barely covers and that none of the top chunks mention."""
        from .retriever import tokenize
        bm = self.retriever.bm25
        seen = {t for c in chunks for t in tokenize(c["text"])}
        out = []
        for w in re.findall(r"[a-z]{4,}", question.lower()):
            t = tokenize(w)
            if w.rstrip("s") in _WATCH or w in _WATCH:
                if t and bm.df.get(t[0], 0) <= _RARE_DF and t[0] not in seen and w not in out:
                    out.append(w)
        return out[:2]

    def stream(self, question: str, history: list[dict] | None = None) -> Iterator[dict]:
        """Yields events; the last is always `done` (with mode, latency and a cached flag)."""
        t0 = time.perf_counter()
        question = guard.sanitize(question)
        history = guard.sanitize_history(history or [])
        ms = lambda: int((time.perf_counter() - t0) * 1000)  # noqa: E731

        reason = guard.check(question)
        if reason:                                   # injection / harmful / off-task: no retrieval, no LLM call
            yield {"type": "meta", "retrieval_query": question, "confidence": None, "in_scope": False, "blocked": reason}
            yield {"type": "token", "text": guard.message_for(reason)}
            yield {"type": "done", "mode": "blocked", "ms": ms(), "cached": False}
            return

        # standalone questions (not follow-ups) can be answered from the exact-question cache
        standalone = contextualise(question, history) == question
        if standalone and (hit := self.cache.get(question)):
            yield from hit["events"]
            yield {"type": "done", "mode": hit["mode"], "ms": ms(), "cached": True}
            return

        events: list[dict] = []                      # recorded for the cache

        def emit(ev: dict) -> dict:
            events.append(ev)
            return ev

        q, conf, chunks = self.retrieve(question, history)
        if conf < C.MIN_SCORE:
            yield emit({"type": "meta", "retrieval_query": q, "confidence": conf, "in_scope": False})
            yield emit({"type": "token", "text": OUT_OF_SCOPE_MSG})
            if standalone:
                self.cache.put(question, {"mode": "refusal", "events": events})
            yield {"type": "done", "mode": "refusal", "ms": ms(), "cached": False}
            return

        yield emit({"type": "meta", "retrieval_query": q, "confidence": conf, "in_scope": True})
        sources = [_public(c) for c in chunks]
        yield emit({"type": "sources", "sources": sources})
        if (missing := self._thin_terms(question, chunks)):
            terms = ", ".join(f"“{t}”" for t in missing)
            yield emit({"type": "notice", "text": f"The Help Centre data I have barely covers {terms}, so the sources below are only loosely related."})
        mode, text, held = "llm", "", ""
        try:
            if not llm.llm_available():
                raise RuntimeError("no GEMINI_API_KEY configured")
            refused = False
            for t in llm.stream_answer(question, chunks, history):
                if refused:
                    continue
                if not text and len(held + t) < len(llm.REFUSE) + 1 and llm.REFUSE.startswith((held + t).strip()):
                    held += t                        # might be the refusal sentinel: hold the first few chars back
                    continue
                t, held = held + t, ""
                if not text and t.lstrip().startswith(llm.REFUSE):
                    refused = True
                    continue
                text += t
                yield {"type": "token", "text": t}   # raw tokens are not cached; the joined text is
            if held and not text and held.strip().startswith(llm.REFUSE):
                refused = True
            if held and not refused:
                text += held
                yield {"type": "token", "text": held}
            if not refused and not text.strip():     # no text at all = Gemini overload/safety block, not a real refusal
                raise llm.EmptyAnswer("empty response")
            if refused:                              # the model itself declined (off-topic / injection)
                yield emit({"type": "reset"})
                yield emit({"type": "sources", "sources": []})
                yield emit({"type": "token", "text": OUT_OF_SCOPE_MSG})
                if standalone:
                    self.cache.put(question, {"mode": "refusal", "events": events})
                yield {"type": "done", "mode": "refusal", "ms": ms(), "cached": False}
                return
            events.append({"type": "token", "text": text})
        except Exception as e:  # quota, network, safety block, missing key ...
            yield {"type": "reset"}                  # drop any partial LLM text already streamed
            code = llm.classify_error(e)
            yield {"type": "token", "text": llm.extractive_answer(chunks) + LLM_DOWN_NOTES.get(code, LLM_DOWN_NOTES["error"])}
            yield {"type": "warning", "code": code, "text": f"{type(e).__name__}: {str(e)[:200]}"}
            yield {"type": "done", "mode": "extractive", "code": code, "ms": ms(), "cached": False}
            return
        if standalone and re.search(r"\[\d{1,2}\]", text):   # cache only grounded, cited answers (never "no info" ones)
            self.cache.put(question, {"mode": mode, "events": events})
        yield {"type": "done", "mode": mode, "ms": ms(), "cached": False}


def _public(c: dict) -> dict:
    return {
        "rank": c["rank"], "chunk_id": c["chunk_id"], "section": c["section"], "topic": c["topic"],
        "question": c["question"], "answer": c["answer"],
        "score": round(c["dense_score"], 3) if c.get("dense_score") is not None else None,
        "bm25": round(c["bm25_score"], 2) if c.get("bm25_score") is not None else None,
        "rerank": round(c["rerank_score"], 3) if c.get("rerank_score") is not None else None,
    }
