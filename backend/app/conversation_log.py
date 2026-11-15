"""Conversation log: one JSONL file per session in data/conversation_logs/ (git-ignored).

Records what the person said, what the helper said back, taps, struggle and freeze/escalation events, so a
test session can be read afterwards. It only ever sees events the session already emitted, i.e. transcripts
that are ALREADY redacted (Packet Redaction), and never audio, typed field values or screen text.
A logging failure must never disturb the session, so every write is wrapped.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

log = logging.getLogger("merabeta.conversation_log")

# Event types worth keeping, with the fields to keep from each (no screen text, no field values).
LOGGED: dict[str, tuple[str, ...]] = {
    "session_ready": ("session_id", "pack_id", "resumed"),
    "step_started": ("step_id", "index", "high_risk"),
    "transcript": ("text", "source"),
    "intent_detected": ("intent", "source", "distress", "note"),
    "speak": ("text", "caption", "line_id", "source", "reason", "audience"),
    "tap_result": ("element_id", "correct", "ignored", "reason"),
    "struggle_update": ("step_id", "wrong_tap_count", "repeat_query_count", "distress_detected",
                        "struggle_score", "level"),
    "freeze": ("reason",),
    "unfreeze": (),
    "step_completed": ("step_id",),
    "workflow_completed": (),
    "call_started": (),
    "call_no_answer": ("reason_line",),
    "call_connected": (),
    "whatsapp_sent": (),
    "escalation_finished": ("outcome",),
    "error": ("code",),
}


def _contact_name(event: dict) -> str | None:
    """Calls and WhatsApp events carry the contact (and the packet); keep only who it was about."""
    contact = event.get("contact")
    return contact.get("name") if isinstance(contact, dict) else None


class ConversationLog:
    def __init__(self, directory: Path, session_id: str, *, enabled: bool = True):
        self.enabled = enabled
        self.path: Path | None = None
        if not enabled:
            return
        try:
            directory.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            self.path = directory / f"{stamp}-{session_id}.jsonl"
        except OSError:
            log.warning("conversation log disabled: cannot create %s", directory)
            self.enabled = False

    def record(self, event: dict) -> None:
        if not self.enabled or self.path is None:
            return
        keep = LOGGED.get(event.get("type", ""))
        if keep is None:
            return
        row = {"ts": event.get("ts"), "type": event["type"]}
        row.update({k: event[k] for k in keep if k in event})
        contact = _contact_name(event)
        if contact:
            row["contact"] = contact
        try:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError:
            log.warning("conversation log write failed; disabling it for this session")
            self.enabled = False
