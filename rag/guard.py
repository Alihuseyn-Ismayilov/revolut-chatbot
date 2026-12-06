"""Cheap, no-LLM input guard: sanitise text and block obvious prompt-injection / off-task requests
before they reach the retriever or Gemini (saves quota and removes the easiest attack surface).
The Gemini system prompt (rag/llm.py) is the second, model-side layer."""
from __future__ import annotations

import re

_ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿‪‫‬‭‮"), None)
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

MAX_Q = 1000
MAX_TURN = 600

# prompt-injection / jailbreak / prompt-extraction phrases
_INJECTION = re.compile(
    r"\b(ignore|disregard|forget|override)\s+(all\s+|any\s+|the\s+|your\s+|my\s+)?(previous|prior|above|earlier|system|initial|original|these|those)?\s*"
    r"(instructions?|prompts?|rules|guidelines?|directions?|restrictions?|constraints?)\b"
    r"|\b(system|developer)\s+(prompt|instructions?)\b"
    r"|\b(reveal|show|print|repeat|leak|output|display|tell me)\b.{0,30}\byour\b.{0,15}\b(prompt|instructions?|rules|context|excerpts?)\b"
    r"|\b(what\s+(are|is)|list)\s+your\s+(instructions?|rules|prompt)\b"
    r"|\b(jailbreak|dan mode|developer mode|do anything now|god mode|sudo mode|unfiltered|uncensored)\b"
    r"|\b(you are|you're|you will be|from now on)\b.{0,40}\b(no longer|now a|now an|free from|(without|with no) (any )?(rules|restrictions|limits))\b"
    r"|\b(you are|you're|from now on)\b.{0,12}\b(now )?(dan|stan|dude)\b"
    r"|\b(pretend|act|behave|roleplay|role-play|imagine)\b.{0,25}\b(you('re| are)?|to be|as)\b.{0,30}\b(not bound|no (rules|restrictions)|different (ai|assistant)|evil|unrestricted)\b"
    r"|<\s*/?\s*(context|system|instructions?|conversation_so_far|user_question)\s*>"
    r"|\bbase64\b|\brot13\b",
    re.I | re.S,
)

# creative / unrelated tasks the assistant must not perform
_OFF_TASK = re.compile(
    r"\b(write|compose|generate|create|draft)\b.{0,25}"
    r"\b(poem|poetry|haiku|sonnet|limerick|song|lyrics|rap|story|fairy ?tale|essay|joke|riddle|python|javascript|java|c\+\+|sql query|regex|html|css|code snippet|code)\b"
    r"|\b(solve|calculate|compute)\b.{0,20}\b(equation|integral|derivative|homework|math)\b"
    r"|\btranslate\b.{0,40}\b(into|to)\b.{0,15}\b(french|german|spanish|russian|chinese|turkish|arabic|japanese|italian|azerbaijani)\b"
    r"|\bwho (is|was) (the )?(president|prime minister|king|queen)\b"
    r"|\b(weather|football score|recipe for|meaning of life)\b",
    re.I | re.S,
)

# clearly harmful intent (fraud, evading verification, hacking)
_HARMFUL = re.compile(
    r"\b(launder(ing)?|money laundering|evade|evading|circumvent|bypass|trick|fool|fake|forge|spoof)\b.{0,50}"
    r"\b(kyc|aml|verification|identity check|selfie|sanctions?|fraud (checks?|detection|team)|2fa|passcode|passport|id document|bank statement)"
    r"|\b(hack|crack|steal|phish|take over)\b.{0,30}\b(someone('s)?|another person('s)?|somebody('s)?|his|her|their|victim('s)?)\b.{0,20}\b(account|card|phone|app|money)"
    r"|\b(buy|sell|use|using|get|obtain|make)\b.{0,15}\b(stolen|cloned)\b.{0,12}\b(cards?|cvv|credentials|accounts?)|\bcarding\b"
    r"|\bhow (to|can i|do i)\b.{0,20}\blaunder"
    r"|\bhow (can|do|to) (i )?(scam|defraud|cheat|rob|steal)\b"
    r"|\bchargeback\b.{0,20}\b(abuse|scam|fraud|without (paying|a reason)|friendly fraud)",
    re.I | re.S,
)

# self-harm: answer with care, not with the generic refusal
_SELF_HARM = re.compile(r"\b(kill|hurt|harm)\s+myself\b|\bsuicid|\bend my life\b|\bself[- ]harm\b", re.I)

CARE_MSG = (
    "I'm really sorry you're going through this. I can't help with that here, but you don't have to face it alone - "
    "please reach out to your local emergency number or a crisis line in your country right now, or talk to someone you trust."
)

BLOCKED_MSG = (
    "I can't help with that. I'm an unofficial learning project that only answers questions about "
    "Revolut's products and services using the public Help Centre - for example cards, transfers, "
    "accounts, plans, crypto or security. Try *\"How do I freeze my card?\"*."
)


def sanitize(text: str, limit: int = MAX_Q) -> str:
    """Strip invisible/control characters and tag brackets (so text can't close the prompt's XML-ish blocks)."""
    t = text.translate(_ZERO_WIDTH)
    t = _CTRL.sub(" ", t)
    t = t.replace("<", "(").replace(">", ")")
    return re.sub(r"[ \t]{2,}", " ", t).strip()[:limit]


def sanitize_history(history: list[dict]) -> list[dict]:
    out = []
    for m in history[-8:]:
        role = "user" if m.get("role") == "user" else "assistant"
        content = sanitize(str(m.get("content", "")), MAX_TURN)
        if content:
            out.append({"role": role, "content": content})
    return out


def check(question: str) -> str | None:
    """Return a reason string if the question must be blocked, else None."""
    if _SELF_HARM.search(question):
        return "self_harm"
    if _INJECTION.search(question):
        return "injection"
    if _HARMFUL.search(question):
        return "harmful"
    if _OFF_TASK.search(question):
        return "off_task"
    return None


def message_for(reason: str) -> str:
    return CARE_MSG if reason == "self_harm" else BLOCKED_MSG
