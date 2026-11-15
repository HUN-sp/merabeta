"""'Explain this message' (REVIEW P2): read the message on Mom's screen to her, warn about scam signs, tell the child.

The helper never acts on the message. It reads the (already redacted) text, looks for warning signs from
config/scam_signals.json (links, codes/PINs, money, pressure to hurry), and optionally asks Groq for a short
summary in the family's language. All spoken words come from the language pack, except that optional summary.
"""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ApiError
from .groq_client import GroqClient
from .languages import LanguagePack
from .workflow import Screen

READABLE_KINDS = ("text", "banner", "link")
SIGNAL_ORDER = ("link", "code", "money", "urgent")

EXPLAIN_PROMPT = """You help an elderly Indian parent understand ONE message on her phone. You have NO tools and take \
NO actions. Reply with ONE JSON object only: {"summary": <string>, "summary_en": <string>}.
summary: 1-2 short, calm sentences (max 30 words) in reply_language, in its native script, that say who the message \
is from and what it is about, as her own loving child would explain it. Address her as address_her_as with the \
respectful form of "you". Do NOT tell her to click, pay, reply or share anything, and never include digits, codes, \
amounts or links. summary_en: the same in English."""


@dataclass
class Explanation:
    text: str                          # what was read (redacted)
    signals: list[str] = field(default_factory=list)
    summary: str | None = None         # generated, in the family's language (needs_review)
    summary_en: str | None = None


def load_signals(path: Path) -> dict[str, list[str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    signals = data.get("signals", {})
    return {k: [str(w).lower() for w in v] for k, v in signals.items() if k in SIGNAL_ORDER}


def readable_text(screen: Screen) -> str:
    """The message itself: the words of the screen's text/banner/link elements (not its buttons)."""
    return " ".join(el.label for el in screen.elements if el.kind in READABLE_KINDS).strip()


def find_signals(text: str, signals: dict[str, list[str]]) -> list[str]:
    low = f" {text.lower()} "
    found = []
    for name in SIGNAL_ORDER:
        for word in signals.get(name, []):
            # whole word or phrase; words that end in punctuation (".com", "rs.") match as written
            pattern = re.escape(word) if not word[-1].isalnum() or not word[0].isalnum() else rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])"
            if re.search(pattern, low):
                found.append(name)
                break
    return found


async def summarise(groq: GroqClient, pack: LanguagePack, text: str, address_as: str, timeout_s: float) -> tuple[str | None, str | None]:
    """Optional Groq summary. Any failure (mock mode, timeout, bad JSON) means no summary: the pack lines still play."""
    user = json.dumps({"message": text, "reply_language": pack.display_name, "language_notes": pack.reply_style,
                       "address_her_as": address_as}, ensure_ascii=False)
    try:
        raw = await asyncio.wait_for(groq.complete_json(EXPLAIN_PROMPT, user), timeout=timeout_s)
    except (ApiError, asyncio.TimeoutError, OSError):
        return None, None
    summary, summary_en = raw.get("summary"), raw.get("summary_en")
    if not isinstance(summary, str) or not summary.strip() or len(summary) > 300 or re.search(r"\d", summary):
        return None, None
    return summary.strip(), (summary_en.strip() if isinstance(summary_en, str) and summary_en.strip() else None)
