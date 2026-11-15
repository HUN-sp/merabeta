"""Understanding pipeline (CLAUDE.md Section 6), always in this order:

    redact text -> match the pack's keywords -> call Groq -> fall back to the step's help line

The brain has NO powers. It returns an intent and, optionally, which pre-written reply line
to use (or a short generated reply for questions the pack does not cover). The state machine
alone decides what happens, so the zero-agency invariant never depends on the LLM.
"""
from __future__ import annotations

import asyncio
import json
import re
import unicodedata
from dataclasses import dataclass, field

from .errors import ApiError
from .groq_client import GroqClient
from .languages import LanguagePack
from .redact import Redactor
from .workflow import Step

INTENT_DELEGATE = "DELEGATE_ACTION_TO_AI"
INTENT_DISTRESS = "DISTRESS"
INTENT_UNKNOWN = "UNKNOWN"
INTENTS = {
    "ASK_HELP", "ASK_EXPLAIN", "ASK_WHERE", "REPEAT", "CONFIRM_DONE",
    INTENT_DISTRESS, INTENT_DELEGATE, "CHITCHAT", INTENT_UNKNOWN,
}
# Intents that count as an ordinary "help me with this step" query.
HELP_INTENTS = {"ASK_HELP", "ASK_EXPLAIN", "ASK_WHERE", "REPEAT", INTENT_UNKNOWN}
# Pre-written lines the LLM may pick besides the current step's own lines.
GLOBAL_REPLY_LINES = ("comfort", "encourage", "wrong_tap")
MAX_GENERATED_CHARS = 240

SYSTEM_PROMPT = """You help a voice assistant understand an elderly Indian parent who is following \
a step-by-step task on a phone. The parent speaks Hindi, Marwadi, Gujarati-influenced Hindi, \
English or a mix, transcribed by speech recognition (spelling may be noisy).
You have NO tools and take NO actions. Reply with ONE JSON object only:
{"intent": <one of INTENTS>, "reply_line": <one of allowed_reply_lines or null>, "reply_text": <string or null>, "reply_text_en": <English translation of reply_text, or null>}
INTENTS: ASK_HELP (needs help with the current step), ASK_EXPLAIN (asks what something means), \
ASK_WHERE (asks where something is), REPEAT (asks to hear it again), CONFIRM_DONE (says she already \
did it), DISTRESS (confused, scared, wants to give up), DELEGATE_ACTION_TO_AI (asks the assistant to \
press/fill/do it for her, including past-tense phrasing like "you pressed it"), CHITCHAT (thanks, \
greeting), UNKNOWN.
language_notes (in the input) is the family's own vocabulary and style guide for this language: dialect \
words and their meaning, how to address her, what to call the red ring. Use it both to understand her and \
to write your reply. Anything that says she is lost, confused, scared, or wants to stop is DISTRESS, not a \
plain help request.
context (in the input) says what she is doing: task = the whole job, steps = every button she must press in \
order with status done / current / upcoming, screen_content = what is on her screen right now, mom_recent_words = \
her last sentences. Answer HER ACTUAL QUESTION from that context (what a screen or amount is for, what a button \
does, why a step is needed), THEN bring her back to the current button. NEVER tell her to do, or mention as still \
to do, anything with status done: she has already done it; do not congratulate old steps again either. A question \
about an upcoming step gets a short honest answer ("we will come to that"), not an instruction to do it now. \nUse ONLY facts that are written in context. NEVER invent fees, penalties, deadlines, consequences (such as power being \ncut), rules or reasons: if context does not answer her question, say honestly that you are not sure and will ask the \nfamily, then bring her back to the current button. If she says she already did something marked done, confirm it \nwarmly in a few words and move on to the current button.
Rules for the reply: write reply_text, a fresh warm answer of 1-2 short sentences (max 35 words) in \
reply_language, as her own loving child would say it. Address her as address_her_as and always use the \
respectful form of "you" in that language. Write every word in the native script of reply_language, \
including app and button names: say the button exactly as button_spoken_name, never as the English label. \
Never write English words in Latin letters. It must (1) respond to what the parent actually said, in a way \
that shows you listened, and (2) bring her back to the button named in button_she_must_press and the \
pulsing red ring on the screen. Vary your wording: never repeat or closely copy anything in \
recent_helper_lines. If struggle_level is 1 or 2 use even simpler words and more \
reassurance. Set reply_line (one of allowed_reply_lines) and leave reply_text null ONLY when a pre-written \
line fits exactly, such as REPEAT. Put the English meaning of reply_text in reply_text_en. Digits: you may say an amount that is written in screen_content; never any \
code, PIN, OTP, password or account number. NEVER offer to press, tap, type, submit, send or fill anything yourself, and \
never say that you did or will: she must do every tap herself."""


def normalize(text: str) -> str:
    """Case-fold, drop punctuation/nukta/zero-width marks, collapse spaces."""
    t = unicodedata.normalize("NFC", text).casefold()
    t = re.sub("[" + chr(0x093C) + chr(0x200D) + chr(0x200C) + "]", "", t)  # nukta, ZWJ, ZWNJ
    # Punctuation and symbols become spaces. Letters, vowel signs (matras), digits stay: `\w` would have
    # treated Devanagari vowel signs as punctuation and chopped every word into single letters.
    t = "".join(" " if unicodedata.category(ch)[0] in "PS" else ch for ch in t)
    return re.sub(r"\s+", " ", t).strip()


def phrase_matches(text_norm: str, phrases: list[str]) -> str | None:
    padded = f" {text_norm} "
    for phrase in phrases:
        p = normalize(phrase)
        if p and f" {p} " in padded:
            return phrase
    return None


@dataclass
class Understanding:
    intent: str
    source: str                      # "keyword" | "llm" | "fallback"
    distress: bool = False
    reply_line: str | None = None    # a pack line id the LLM picked (already validated)
    reply_text: str | None = None    # generated text (already redacted); needs_review by definition
    reply_caption: str | None = None # English version of reply_text, shown on screen
    note: str = ""
    sent_to_llm: str | None = field(default=None, repr=False)  # redacted text, for tests/debugging


class Brain:
    def __init__(self, groq: GroqClient, *, timeout_s: float = 9.0):
        self.groq = groq
        self.timeout_s = timeout_s

    async def understand(
        self,
        text: str,
        *,
        pack: LanguagePack,
        step: Step,
        target_label: str,
        screen_title: str,
        redactor: Redactor,
        known_secrets: list[str] = (),
        recent_helper: list[str] = (),   # what the helper last said (spoken text), so a reply is not repeated
        level: int = 0,                  # struggle level on this step (0 calm .. 2 struggling)
        address_as: str = "",            # the family's spoken word for her, from the pack or setup
        context: dict | None = None,     # task, step statuses, what is on screen, her last words (already redacted)
    ) -> Understanding:
        # 1. redact (before anything else can see the text, including Groq)
        safe = redactor.redact(text, known_secrets=known_secrets)
        norm = normalize(safe)

        # 2. keywords first: they beat the LLM, which misread the key Marwadi phrases in testing
        delegate = phrase_matches(norm, pack.delegate_phrases)
        distress = phrase_matches(norm, pack.distress_phrases)
        if delegate:
            return Understanding(INTENT_DELEGATE, "keyword", distress=bool(distress), note=f"matched '{delegate}'")
        if distress:
            return Understanding(INTENT_DISTRESS, "keyword", distress=True, note=f"matched '{distress}'")

        # 3. Groq (may time out or fail: then step 4)
        allowed = self._allowed_lines(pack, step)
        user = json.dumps(
            {
                "utterance": safe,
                "current_step": step.id,
                "screen": screen_title,
                "button_she_must_press": target_label,
                "button_spoken_name": (
                    pack.render(step.lines.target) if step.lines.target in pack.lines else target_label
                ),
                "high_risk_step": step.high_risk,
                "reply_language": pack.display_name,
                "language_notes": pack.reply_style,
                "address_her_as": address_as or pack.relation_words.get("mother", ""),
                "struggle_level": level,
                "context": context or {},
                "recent_helper_lines": [
                    redactor.redact(t, known_secrets=known_secrets) for t in list(recent_helper)[-3:]
                ],
                "allowed_reply_lines": allowed,
            },
            ensure_ascii=False,
        )
        try:
            raw = await asyncio.wait_for(
                self.groq.complete_json(SYSTEM_PROMPT, user), timeout=self.timeout_s
            )
        except (ApiError, asyncio.TimeoutError, OSError) as e:
            return Understanding(INTENT_UNKNOWN, "fallback", note=f"groq failed: {type(e).__name__}", sent_to_llm=safe)
        parsed = self._validate(raw, allowed, redactor, known_secrets)
        if parsed is None:
            return Understanding(INTENT_UNKNOWN, "fallback", note="groq reply unusable", sent_to_llm=safe)
        parsed.sent_to_llm = safe
        return parsed

    # ---- helpers ----
    @staticmethod
    def _allowed_lines(pack: LanguagePack, step: Step) -> list[str]:
        ids = [step.lines.intro, step.lines.help, step.lines.simple, *GLOBAL_REPLY_LINES]
        return [i for i in ids if i in pack.lines]

    @staticmethod
    def _validate(raw: dict, allowed: list[str], redactor: Redactor, known_secrets) -> Understanding | None:
        if raw.get("mock"):  # LIVE_APIS=false: the mock client is a stand-in, not an answer
            return None
        intent = raw.get("intent")
        if intent not in INTENTS:
            return None
        line = raw.get("reply_line")
        line = line if isinstance(line, str) and line in allowed else None
        text = raw.get("reply_text")
        caption = raw.get("reply_text_en")
        if isinstance(text, str) and text.strip():
            line = None  # a fresh answer to what she said beats a canned line
            text = redactor.redact(text.strip(), known_secrets=known_secrets)[:MAX_GENERATED_CHARS]
            caption = (
                redactor.redact(caption.strip(), known_secrets=known_secrets)[:MAX_GENERATED_CHARS]
                if isinstance(caption, str) and caption.strip() else None
            )
        else:
            text = caption = None
        return Understanding(
            intent, "llm", distress=(intent == INTENT_DISTRESS), reply_line=line, reply_text=text,
            reply_caption=caption,
        )
