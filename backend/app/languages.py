"""Language pack loader + validator. All spoken content lives in languages/<pack_id>.json;
application code must never contain spoken lines, distress phrases or dialect words."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

STT_LANGS = {"bn-IN", "en-IN", "gu-IN", "hi-IN", "kn-IN", "ml-IN", "mr-IN", "pa-IN", "ta-IN", "te-IN"}
REQUIRED_RELATIONS = {"mother", "father"}

# Line IDs every pack must define (IDs only; the text lives in the pack). Workflow line IDs
# (e.g. "parent_leave.open_sms.help") are listed in the workflow files and checked by
# validate_pack_for_workflows().
SYSTEM_LINE_IDS = (
    # spoken to Mom
    "greeting", "refusal", "wrong_tap", "comfort", "encourage", "all_done",
    "freeze_title", "freeze_body", "calling_next", "family_informed", "family_connected",
    # Mom's phone UI strings
    "ui.hold_to_talk", "ui.listening", "ui.thinking", "ui.speaking", "ui.type_placeholder",
    "ui.send", "ui.connection_lost", "ui.reconnecting",
    # family phones
    "family.sim_label", "family.incoming_call", "family.ringing", "family.no_answer",
    "family.connected", "family.answer", "family.decline", "family.chat_title",
    "family.sim_in_lecture", "family.sim_busy", "family.briefing",
    "family.missed_call", "family.packet_sent", "family.idle", "family.call_ended", "family.resume",
    # Context Handover Packet labels
    "packet.title", "packet.workflow", "packet.stuck", "packet.screen", "packet.said",
    "packet.reason", "packet.reason.struggle", "packet.reason.high_risk", "packet.footer",
)
REQUIRED_LINES = set(SYSTEM_LINE_IDS)
# {placeholders} a line may use, besides the pack's own relation_words keys.
EXTRA_PLACEHOLDERS = {"name", "workflow", "button", "said", "screen", "role", "task"}


class LanguagePackError(Exception):
    """Raised for an unreadable or invalid pack. Message lists every problem found."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Line(_Strict):
    text: str = Field(min_length=1)                     # what is SPOKEN (in the family's language)
    caption: str | None = Field(default=None, min_length=1)   # what is SHOWN on screen (English); defaults to `text`
    needs_review: bool  # required on purpose: every line must say whether a speaker checked it


class SubstitutionRule(_Strict):
    patterns: list[str] = Field(min_length=1)
    replacement: str = Field(min_length=1)

    @field_validator("patterns")
    @classmethod
    def _patterns_nonblank(cls, v: list[str]) -> list[str]:
        if any(not p.strip() for p in v):
            raise ValueError("patterns must not be blank")
        return v

    @field_validator("replacement")
    @classmethod
    def _clean_replacement(cls, v: str) -> str:
        # A gloss such as "word (meaning)" would stop distress phrases from matching.
        if re.search(r"[()\[\]{}]", v):
            raise ValueError("replacement must be a clean spelling, not a gloss")
        return v


class SttConfig(_Strict):
    language_code: str
    format: Literal["transcribe", "verbatim", "codemix", "transliterate"] = "transcribe"
    keyterms: list[str] = Field(default_factory=list, max_length=200)
    substitution_map: list[SubstitutionRule] = Field(default_factory=list, max_length=10)

    @field_validator("language_code")
    @classmethod
    def _codes(cls, v: str) -> str:
        codes = [c.strip() for c in v.split(",")]
        if codes == ["indic-auto"]:
            return v
        if not 1 <= len(codes) <= 4:
            raise ValueError("language_code needs 1-4 comma-separated codes")
        bad = [c for c in codes if c not in STT_LANGS]
        if bad:
            raise ValueError(f"unsupported STT language code(s): {bad}")
        return v


class RedactionConfig(_Strict):
    """Language-specific redaction help: spoken digit words and 'secret' words."""
    digit_words: list[str] = Field(default_factory=list)
    secret_words: list[str] = Field(default_factory=list)


class LanguagePack(_Strict):
    pack_id: str = Field(pattern=r"^[a-z0-9-]+$")
    display_name: str = Field(min_length=1)
    kind: Literal["supported", "dialect"]
    stt: SttConfig
    relation_words: dict[str, str]
    distress_phrases: list[str] = Field(min_length=1)
    delegate_phrases: list[str] = Field(min_length=1)
    redaction: RedactionConfig = Field(default_factory=RedactionConfig)
    # Style guide for the LLM when it writes a fresh reply in this language (dialect words, how to address her,
    # what the red ring is called). Data, not code: a new language brings its own.
    reply_style: str = ""
    lines: dict[str, Line]

    @field_validator("distress_phrases", "delegate_phrases")
    @classmethod
    def _phrases_nonblank(cls, v: list[str]) -> list[str]:
        if any(not p.strip() for p in v):
            raise ValueError("phrases must not be blank")
        return v

    @model_validator(mode="after")
    def _required(self) -> "LanguagePack":
        missing_rel = REQUIRED_RELATIONS - self.relation_words.keys()
        if missing_rel:
            raise ValueError(f"relation_words missing: {sorted(missing_rel)}")
        missing = REQUIRED_LINES - self.lines.keys()
        if missing:
            raise ValueError(f"lines missing required ids: {sorted(missing)}")
        allowed = set(self.relation_words) | EXTRA_PLACEHOLDERS
        for line_id, line in self.lines.items():
            unknown = set(_PLACEHOLDER.findall(line.text + " " + (line.caption or ""))) - allowed
            if unknown:
                raise ValueError(f"line '{line_id}' uses unknown placeholder(s) {sorted(unknown)}")
        return self

    def render(self, line_id: str, relation_overrides: dict[str, str] | None = None, **values: str) -> str:
        """Text of a line with {mother}/{name}/... filled in. Missing values stay visible
        as {name} so a bug is obvious rather than silently spoken as empty."""
        relations = {**self.relation_words, **(relation_overrides or {})}
        merged = _KeepMissing({**relations, **values})
        return self.lines[line_id].text.format_map(merged)

    def render_caption(self, line_id: str, relation_overrides: dict[str, str] | None = None, **values: str) -> str:
        """The on-screen (English) version of a line. Falls back to the spoken text if the pack has no caption.
        Captions never use relation words (they say "Mom"), so only the other placeholders are filled."""
        line = self.lines[line_id]
        if line.caption is None:
            return self.render(line_id, relation_overrides, **values)
        return line.caption.format_map(_KeepMissing({**self.relation_words, **values}))

    def needs_review_count(self) -> int:
        return sum(1 for ln in self.lines.values() if ln.needs_review)


_PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")


class _KeepMissing(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def validate_pack_for_workflows(pack: "LanguagePack", required_line_ids: set[str]) -> None:
    """Every line a workflow refers to must exist in the pack (checked at startup)."""
    missing = sorted(required_line_ids - pack.lines.keys())
    if missing:
        raise LanguagePackError(f"{pack.pack_id}.json: missing workflow line ids {missing}")


def load_pack(path: Path) -> LanguagePack:
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise LanguagePackError(f"{path.name}: file not found") from e
    except ValueError as e:
        raise LanguagePackError(f"{path.name}: not valid JSON ({e})") from e
    try:
        pack = LanguagePack.model_validate(raw)
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(map(str, err['loc'])) or '<root>'}: {err['msg']}" for err in e.errors())
        raise LanguagePackError(f"{path.name}: {problems}") from e
    if pack.pack_id != path.stem:
        raise LanguagePackError(f"{path.name}: pack_id '{pack.pack_id}' must match the file name")
    return pack


def load_all(directory: Path) -> dict[str, LanguagePack]:
    """Load every pack; any broken pack raises (fail loudly rather than serve half a language)."""
    return {p.stem: load_pack(p) for p in sorted(Path(directory).glob("*.json"))}
