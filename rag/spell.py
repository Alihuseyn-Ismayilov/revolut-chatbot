"""Tiny typo fixer for queries, built from the knowledge-base vocabulary (no LLM, no extra deps).

Only words that never occur in the corpus are touched, and only when a near-identical
corpus word exists - so "frezee my crd" -> "freeze my card" but domain words are left alone.
"""
from __future__ import annotations

import re
from collections import Counter
from difflib import get_close_matches


class SpellFixer:
    def __init__(self, texts: list[str], min_freq: int = 3, cutoff: float = 0.8):
        counts = Counter(w for t in texts for w in re.findall(r"[a-z]+", t.lower()))
        self.known = set(counts)
        self.vocab = [w for w, c in counts.items() if c >= min_freq and len(w) >= 3]
        self.cutoff = cutoff

    def fix(self, query: str) -> str:
        def sub(m: re.Match) -> str:
            w = m.group(0)
            lw = w.lower()
            if len(lw) < 3 or lw in self.known:
                return w
            cand = get_close_matches(lw, self.vocab, n=1, cutoff=self.cutoff)
            return cand[0] if cand else w

        return re.sub(r"[A-Za-z]+", sub, query)
