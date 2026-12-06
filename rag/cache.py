"""Exact-question answer cache (normalised text -> recorded event stream), persisted as JSON.
A hit replays the stored answer instantly with no embedding, retrieval or Gemini call."""
from __future__ import annotations

import hashlib
import json
import re
import threading
from collections import OrderedDict

from . import config as C
from . import llm

PATH = C.ROOT / "data" / "cache" / "answers.json"
MAX_ENTRIES = 500


def normalise(q: str) -> str:
    q = re.sub(r"\s+", " ", q.lower()).strip()
    return q.strip(" ?!.,;:'\"")


def _version() -> str:
    """Cache entries are only valid for the same prompt, model and retrieval settings."""
    raw = f"{llm.SYSTEM_PROMPT}|{C.GEMINI_MODEL}|{C.MIN_SCORE}|{C.EMBED_MODEL}|{C.CHUNK_STRATEGY}|{C.TOP_K}"
    return hashlib.sha1(raw.encode()).hexdigest()[:10]


class AnswerCache:
    def __init__(self, path=PATH, max_entries: int = MAX_ENTRIES):
        self.path, self.max = path, max_entries
        self.version = _version()
        self.lock = threading.Lock()
        self.data: OrderedDict[str, dict] = OrderedDict()
        self.hits = self.misses = 0
        try:
            blob = json.loads(self.path.read_text(encoding="utf-8"))
            if blob.get("version") == self.version:
                self.data = OrderedDict(blob.get("items", {}))
        except Exception:
            pass

    def __len__(self) -> int:
        return len(self.data)

    def get(self, question: str) -> dict | None:
        key = normalise(question)
        with self.lock:
            hit = self.data.get(key)
            if hit:
                self.data.move_to_end(key)
                self.hits += 1
            else:
                self.misses += 1
            return hit

    def put(self, question: str, entry: dict) -> None:
        key = normalise(question)
        if not key:
            return
        with self.lock:
            self.data[key] = entry
            self.data.move_to_end(key)
            while len(self.data) > self.max:
                self.data.popitem(last=False)
            self._save()

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"version": self.version, "items": self.data}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass  # cache is best-effort

    def stats(self) -> dict:
        return {"entries": len(self.data), "hits": self.hits, "misses": self.misses}
