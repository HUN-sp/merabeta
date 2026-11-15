"""Automated Context Handover Packet (CLAUDE.md Invariant 3.3 and 3.4).

Sent on WhatsApp to anyone who misses the call, and spoken to whoever connects. It leaves
Mom's phone, so EVERYTHING in it is redacted: the snapshot, the transcripts and the
rendered text. The final pass re-redacts the whole packet as a last line of defence.
"""
from __future__ import annotations

import uuid
from typing import Iterable

from .languages import LanguagePack
from .redact import MASK, Redactor
from .struggle import StepStruggle
from .workflow import Step, Workflow

MAX_TRANSCRIPTS = 3


def screen_snapshot(workflow: Workflow, step: Step, field_values: dict[str, str]) -> dict:
    screen = workflow.screens[step.screen]
    elements = []
    for el in screen.elements:
        item = {"id": el.id, "kind": el.kind, "label": el.label, "target": el.id == step.target}
        if el.kind == "input":
            typed = field_values.get(el.id, "")
            item["filled"] = bool(typed)
            if typed:
                item["value"] = MASK if el.secret else typed
        elements.append(item)
    return {"screen_id": screen.id, "title": screen.title, "elements": elements}


def snapshot_text(snapshot: dict) -> str:
    parts = [snapshot["title"]]
    for el in snapshot["elements"]:
        mark = ">>" if el["target"] else "-"
        value = f" = {el['value']}" if el.get("value") else ""
        parts.append(f"{mark} [{el['kind']}] {el['label']}{value}")
    return "\n".join(parts)


def build_packet(
    *,
    pack: LanguagePack,
    workflow: Workflow,
    step: Step,
    step_index: int,
    struggle: StepStruggle,
    transcripts: Iterable[str],
    field_values: dict[str, str],
    reason: str,                       # "struggle" | "high_risk"
    redactor: Redactor,
    known_secrets: Iterable[str] = (),
    relation_overrides: dict[str, str] | None = None,
) -> dict:
    secrets = list(known_secrets) + [v for v in field_values.values() if v]
    target_el = next(e for e in workflow.screens[step.screen].elements if e.id == step.target)

    def render(line_id: str, **kw: str) -> str:
        """The packet is a WRITTEN message, so it uses the English captions."""
        return pack.render_caption(line_id, relation_overrides, **kw)

    workflow_name = render(workflow.title_line)
    button_spoken = pack.render(step.lines.target, relation_overrides)   # how it is said aloud (family's language)
    button_name = render(step.lines.target)                             # how it is written (English)
    last = list(transcripts)[-MAX_TRANSCRIPTS:]
    snap = screen_snapshot(workflow, step, field_values)
    reason_text = render("packet.reason.high_risk" if reason == "high_risk" else "packet.reason.struggle")

    lines = [
        render("packet.title"),
        f"{render('packet.workflow')}: {workflow_name}",
        f"{render('packet.reason')}: {reason_text}",
        f"{render('packet.stuck')}: {button_name} ({target_el.label})",
        f"{render('packet.screen')}:",
        snapshot_text(snap),
        *([f"{render('packet.said')}:", *[f"{i}. {t}" for i, t in enumerate(last, 1)]] if last else []),
        render("packet.footer"),
    ]
    packet = {
        "packet_id": uuid.uuid4().hex[:12],
        "reason": reason,
        "workflow": {"id": workflow.workflow_id, "name": workflow_name},
        "step": {"id": step.id, "index": step_index, "total": len(workflow.steps), "high_risk": step.high_risk},
        "stuck_on": {"element_id": target_el.id, "label": target_el.label, "spoken_name": button_spoken,
                     "display_name": button_name},
        "screen_snapshot": snap,
        "last_transcripts": last,
        "struggle": struggle.as_dict(step.id),
        "text": "\n".join(lines),
        "briefing_args": {                       # for the SPOKEN briefing (family's language)
            "workflow": pack.render(workflow.title_line, relation_overrides),
            "button": button_spoken,
            "screen": snap["title"],
            "said": last[-1] if last else "",
        },
        "briefing_caption_args": {               # for the WRITTEN (English) version of the same briefing
            "workflow": workflow_name,
            "button": button_name,
            "screen": snap["title"],
            "said": last[-1] if last else "",
        },
    }
    # Last line of defence: redact every string in the packet again, including the rendered text.
    return redactor.redact_obj(packet, known_secrets=secrets)


def briefing_text(
    pack: LanguagePack, packet: dict, contact_name: str, relation_overrides: dict[str, str] | None = None,
    *, caption: bool = False,
) -> str:
    """What is spoken to whoever picks up the call (caption=True: the English text shown on their phone)."""
    args = packet["briefing_caption_args"] if caption else packet["briefing_args"]
    # Mom has not said anything yet: do not end with a blank "She just said:" (pack line without the clause).
    line = "family.briefing_quiet" if not args.get("said") and "family.briefing_quiet" in pack.lines else "family.briefing"
    if caption:
        return pack.render_caption(line, relation_overrides, name=contact_name, **args)
    return pack.render(line, relation_overrides, name=contact_name, **args)
