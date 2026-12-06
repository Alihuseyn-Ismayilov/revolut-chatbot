"""Step 1 - cleaning. Raw scraped FAQ sheet -> data/processed/cleaned.jsonl.

Findings that drive the rules:
  * `category1` is the help-centre section path, `category3` is the article title,
    `question` is the FAQ heading inside the article. `category2` is a scraping
    artifact (one constant value per section, unrelated to the row) -> dropped.
  * Text has typographic quotes/dashes, zero-width chars, NBSPs.
  * Some answers end with "visit this FAQ" - the hyperlink was lost during
    scraping so the sentence is a dead reference -> removed.
"""
from __future__ import annotations

import json
import re
import unicodedata

import pandas as pd

from .config import CLEAN_PATH, PROCESSED_DIR, RAW_XLSX

SECTION_NAMES = {
    "profile-and-plan": "Profile & Account Settings",
    "plans-and-benefits": "Plans & Benefits",
    "security-logging-in": "Security & Logging In",
    "cards": "Cards",
    "card-payments-withdrawals": "Card Payments & Withdrawals",
    "accounts": "Accounts",
    "transfers": "Transfers",
    "crypto": "Crypto",
    "adding-money": "Adding Money",
    "wealth": "Wealth & Investing",
}

_REPL = {
    "’": "'", "‘": "'", "“": '"', "”": '"',
    "–": "-", "—": " - ", "‑": "-", " ": " ",
    "→": "->", "¹": "",
}
_ZERO_WIDTH = re.compile("[​‌‍⁠﻿­]")
# sentence/line that points at a link the scraper dropped ("visit this FAQ")
_DEAD_REF = re.compile(
    r"^[^\n]*\b(visit|see|check|read|go to|refer to|find|in|on|via)\b[^\n.]*\b(this|the|our|these)\s+(FAQs?|page|article|guide|link)\b[^\n]*$",
    re.I,
)


# ...but keep sentences that carry real instructions next to the dead link
_KEEP = re.compile(r"\b(tap|select|steps? below|bottom of|first|must|need to|in-app profile)\b", re.I)


def _is_dead(p: str, limit: int) -> bool:
    return bool(_DEAD_REF.match(p)) and len(p) < limit and not _KEEP.search(p)


def clean_text(s: str) -> str:
    s = unicodedata.normalize("NFC", str(s))
    s = _ZERO_WIDTH.sub("", s)
    for a, b in _REPL.items():
        s = s.replace(a, b)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r" *\n *", "\n", s)
    s = re.sub(r"\n{2,}", "\n", s)
    return s.strip()


def drop_dead_refs(answer: str) -> str:
    """Remove sentences (or whole lines) that only point to a lost hyperlink."""
    out_lines = []
    for line in answer.split("\n"):
        if _is_dead(line, 160):
            continue
        parts = re.split(r"(?<=[.!?]) (?=[A-Z])", line)
        parts = [p for p in parts if not _is_dead(p, 140)]
        line = " ".join(parts).strip()
        if line:
            out_lines.append(line)
    return "\n".join(out_lines)


def run() -> pd.DataFrame:
    raw = pd.read_excel(RAW_XLSX)
    stats = {"raw_rows": len(raw)}

    df = raw.rename(columns={"Unnamed: 0": "row_id"})
    df = df.drop(columns=["category2"])                      # scraping artifact
    df = df.dropna(subset=["question", "answer"])
    stats["after_null_drop"] = len(df)

    for c in ["question", "answer", "category3"]:
        df[c] = df[c].map(clean_text)
    pre = df.answer.copy()
    df["answer"] = df.answer.map(drop_dead_refs).map(clean_text)
    stats["answers_with_dead_refs_removed"] = int((df.answer != pre).sum())

    df["section_slug"] = df.category1.str.strip("/").str.split("/").str[-1]
    df["section"] = df.section_slug.map(SECTION_NAMES).fillna(df.section_slug)
    df = df.rename(columns={"category3": "topic"}).drop(columns=["category1"])

    df = df[df.answer.str.len() >= 15]
    stats["after_too_short_drop"] = len(df)
    df = df.drop_duplicates(["section_slug", "topic", "question", "answer"])
    stats["after_exact_dedupe"] = len(df)

    df = df.reset_index(drop=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    with open(CLEAN_PATH, "w", encoding="utf8") as f:
        for r in df.to_dict("records"):
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    stats["topics"] = int(df.topic.nunique())
    stats["mean_answer_chars"] = round(df.answer.str.len().mean())
    print("cleaning:", json.dumps(stats, indent=2))
    return df


def load_clean() -> pd.DataFrame:
    if not CLEAN_PATH.exists():          # fresh checkout / new deploy: build it from the raw spreadsheet
        return run()
    return pd.read_json(CLEAN_PATH, lines=True)


if __name__ == "__main__":
    run()
