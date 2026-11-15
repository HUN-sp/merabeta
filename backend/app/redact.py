"""Packet Redaction (CLAUDE.md Invariant 3.4 and Section 6 Privacy).

Anything that leaves Mom's phone (WhatsApp packet, spoken briefing, text sent to Groq,
event timeline) must pass through here first. OTPs, passwords, PINs and account/card
numbers are masked. Redaction is deliberately aggressive: a masked order number is a
small loss, a leaked OTP is a safety failure.

No spoken lines live here. Language-specific spoken digit words and "secret" words come
from the active language pack (`redaction` section); the English defaults below are
technical terms, not dialect words.
"""
from __future__ import annotations

import re
from typing import Iterable

MASK = "••••"

# Technical words that precede a secret value in any language.
DEFAULT_SECRET_WORDS = (
    "otp", "pin", "password", "passcode", "passwd", "cvv", "cvc", "upi pin", "mpin",
    "card", "account", "a/c", "acct", "policy", "aadhaar", "aadhar", "pan",
)

# Digit runs: 4+ digits, optionally split by single spaces/hyphens/dots (e.g. "1234 5678 9012").
# \d also matches Devanagari and other Unicode digits.
_DIGIT_RUN = re.compile(r"(?<!\d)\d(?:[ \-.]?\d){3,}(?!\d)")


def _keyword_pattern(words: Iterable[str]) -> re.Pattern[str]:
    alts = "|".join(re.escape(w) for w in sorted({w.strip() for w in words if w.strip()}, key=len, reverse=True))
    # keyword, optional filler like "is"/":"/"#"/"number", then a value token containing a digit
    # or (for password-like words) any single token.
    return re.compile(rf"(?i)\b({alts})\b(\s*(?:number|no\.?|is|:|=|#|-)?\s*)([^\s,;]+)")


def _digit_word_pattern(digit_words: Iterable[str]) -> re.Pattern[str] | None:
    words = sorted({w.strip() for w in digit_words if w.strip()}, key=len, reverse=True)
    if not words:
        return None
    alt = "|".join(re.escape(w) for w in words)
    # four or more spoken digits in a row (the words come from the pack)
    return re.compile(rf"(?:{alt})(?:\s+(?:{alt})){{3,}}")


class Redactor:
    def __init__(self, secret_words: Iterable[str] = (), digit_words: Iterable[str] = ()):
        words = list(DEFAULT_SECRET_WORDS) + list(secret_words)
        self._kw = _keyword_pattern(words)
        self._dw = _digit_word_pattern(digit_words)

    def redact(self, text: str, *, known_secrets: Iterable[str] = ()) -> str:
        if not text:
            return text
        out = text
        # 1. exact values we know are secret (e.g. what Mom typed into the OTP box)
        for secret in sorted({s for s in known_secrets if s and len(s.strip()) >= 3}, key=len, reverse=True):
            out = out.replace(secret, MASK)
            compact = re.sub(r"[\s\-.]", "", secret)
            if compact and compact != secret:
                out = out.replace(compact, MASK)
            if compact.isdigit() and len(compact) > 1:
                # also the spaced-out spoken form "4 8 2 9 1 6"
                spaced = r"[\s\-.]*".join(re.escape(ch) for ch in compact)
                out = re.sub(spaced, MASK, out)
        # 2. "OTP 482916", "password: hunter2", "account number 1234..."
        out = self._kw.sub(self._mask_keyword_value, out)
        # 3. any long digit run (OTP, card, account, phone, Aadhaar, PIN)
        out = _DIGIT_RUN.sub(MASK, out)
        # 4. spoken digit words from the pack
        if self._dw is not None:
            out = self._dw.sub(MASK, out)
        return out

    @staticmethod
    def _mask_keyword_value(m: re.Match[str]) -> str:
        word, sep, value = m.group(1), m.group(2), m.group(3)
        low = word.lower()
        secretish = low in {"otp", "pin", "password", "passcode", "passwd", "cvv", "cvc", "upi pin", "mpin"}
        explicit = bool(re.search(r"(?i)(?:^|\s)is(?:\s|$)|[:=#]", sep))  # "password is X", "pin: X"
        if any(ch.isdigit() for ch in value) or (secretish and explicit):
            if value == MASK:
                return m.group(0)
            return f"{word}{sep}{MASK}"
        return m.group(0)

    def redact_obj(self, obj, *, known_secrets: Iterable[str] = ()):
        """Recursively redact every string in a JSON-like structure."""
        if isinstance(obj, str):
            return self.redact(obj, known_secrets=known_secrets)
        if isinstance(obj, list):
            return [self.redact_obj(x, known_secrets=known_secrets) for x in obj]
        if isinstance(obj, dict):
            return {k: self.redact_obj(v, known_secrets=known_secrets) for k, v in obj.items()}
        return obj


def mask_value(value: str) -> str:
    """Mask a typed field value completely (length is hidden too)."""
    return MASK if value else ""
