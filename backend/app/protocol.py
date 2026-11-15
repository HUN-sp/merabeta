"""Message types of the session WebSocket. Documented in docs/API_CONTRACT.md.

Zero-agency (CLAUDE.md Invariant 1) is enforced structurally: every server message type is
registered here with an `effect`, and the registry has NO effect that acts on the parent's
behalf (no click / submit / fill / press). tests/test_zero_agency.py scans this registry and
also replays sessions to prove that screen changes only ever follow a real `tap`.
"""
from __future__ import annotations

# ---- client -> server --------------------------------------------------------------------
CLIENT_MESSAGES = {
    "tap": "Mom really tapped element_id (null = tapped empty space). The ONLY way a step completes.",
    "utterance": "Mom said/typed something (text). Binary WebSocket frames are WAV audio instead.",
    "input": "Mom typed value into a text field (element_id, value). Never echoed back.",
    "hesitate": "Mom has been idle on the screen (seconds). On a high-risk step this freezes the screen.",
    "resume": "Release the safety freeze (family finished helping / demo control).",
    "restart": "Start the story again from step 1.",
    "reset_demo": "Demo control: clear 'who answers' choices and start again from step 1.",
    "configure": "Change pack_id / relation_words / contact_order / answers, then restart.",
    "ping": "Keep-alive.",
    "family_guide": "The family member on the call unlocks Mom's screen and starts guiding it (contact_id). Only while connected.",
    "family_point": "The guiding family member points at an element (contact_id, element_id): the RING moves there. Nothing is tapped.",
    "gate_answer": "The child who sent the task answers the gate before a risky step (contact_id, ok: bool): go ahead, or stop her.",
    "explain": "Mom asks the helper to read and explain the message on her screen. The helper only talks.",
    "start_task": "The child sends Mom a task from their phone (workflow_id, contact_id). Only while the session waits for one.",
}

# ---- server -> client --------------------------------------------------------------------
# effect values describe what the message can do on the client. None of them acts for Mom.
#   display      : show information
#   speech       : play the helper's voice
#   visual_hint  : pulse a ring/arrow on an element (never a click)
#   navigation   : show another screen / step; only ever follows a real tap (or a restart)
#   overlay      : protective freeze overlay
#   simulation   : simulated family phones (calls, WhatsApp)
SERVER_MESSAGES: dict[str, str] = {
    "session_ready": "display",
    "screen_changed": "navigation",
    "step_started": "navigation",
    "step_completed": "navigation",
    "workflow_completed": "navigation",
    "tap_result": "display",
    "field_state": "display",
    "transcript": "display",
    "intent_detected": "display",
    "struggle_update": "display",
    "speak": "speech",
    "pointer_pulse": "visual_hint",
    "freeze": "overlay",
    "freeze_update": "overlay",
    "unfreeze": "overlay",
    "escalation_started": "simulation",
    "call_started": "simulation",
    "call_no_answer": "simulation",
    "call_connected": "simulation",
    "whatsapp_sent": "simulation",
    "escalation_finished": "simulation",
    "error": "display",
    "pong": "display",
    "approval_requested": "display",   # on the child's phone: Mom is about to do a risky step, is this genuine?
    "gate": "overlay",                 # on Mom's phone: calm "checking with your son" screen; taps blocked
    "message_forwarded": "simulation",   # the message Mom asked about, sent (redacted) to the child's phone
    "call_taken_over": "simulation",   # to the family phones that missed the call: someone else is already helping Mom
    "family_view": "display",   # redacted live view of Mom's screen, for the guiding family member's phone only
}

ALLOWED_EFFECTS = {"display", "speech", "visual_hint", "navigation", "overlay", "simulation"}

# Navigation may only be caused by a real tap, or by the session (re)starting.
NAVIGATION_CAUSES = {"tap", "session_start", "restart", "configure"}
# Completing a step or the whole workflow may ONLY be caused by a real tap.
PROGRESS_TYPES = {"step_completed", "workflow_completed"}
