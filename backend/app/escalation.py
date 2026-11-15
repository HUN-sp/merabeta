"""Cascading Trusted Family Circle escalation (CLAUDE.md Invariant 3).

Rule for every contact: call -> if no answer, send the full packet to their WhatsApp and, at the same time, call the
next person (the send is started first). We never wait for a WhatsApp reply.

Real providers can replace SimulatedTelephony: they only need place_call() and send_whatsapp().
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Awaitable, Callable, Protocol

from .family import Contact

Emit = Callable[[str, dict], Awaitable[None]]

WHATSAPP_GRACE_S = 2.0   # how long a WhatsApp send may take before the next call starts anyway


@dataclass
class CallResult:
    answered: bool
    detail: str = ""        # e.g. the pack line id explaining a simulated no-answer


class Telephony(Protocol):
    async def place_call(self, contact: Contact, packet: dict) -> CallResult: ...
    async def send_whatsapp(self, contact: Contact, packet: dict) -> None: ...


class SimulatedTelephony:
    """Scripted family phones. `answers` can be overridden per contact at run time."""

    def __init__(self, *, ring_scale: float = 1.0, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep):
        self.ring_scale = ring_scale
        self._sleep = sleep
        self.answer_overrides: dict[str, bool] = {}
        self.calls: list[str] = []          # contact ids, in order called
        self.whatsapps: list[str] = []      # contact ids, in order messaged

    async def place_call(self, contact: Contact, packet: dict) -> CallResult:
        self.calls.append(contact.id)
        await self._sleep(contact.sim.ring_seconds * self.ring_scale)
        answers = self.answer_overrides.get(contact.id, contact.sim.answers)
        return CallResult(answered=answers, detail="" if answers else contact.sim.no_answer_line)

    async def send_whatsapp(self, contact: Contact, packet: dict) -> None:
        self.whatsapps.append(contact.id)


def contact_view(contact: Contact, priority: int) -> dict:
    return {
        "id": contact.id, "name": contact.name, "role": contact.role,
        "number": contact.number, "priority": priority,
    }


class EscalationRouter:
    """`pause_after_missed` / `pause_after_packet` are display pacing only (seconds): they let a person
    (and a screen recording) SEE "missed call" and "packet arrived" before the next phone rings.
    The order of events never depends on them."""

    def __init__(self, telephony: Telephony, emit: Emit, *, pause_after_missed: float = 0.0,
                 pause_after_packet: float = 0.0, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep):
        self.telephony = telephony
        self.emit = emit
        self.pause_after_missed = pause_after_missed
        self.pause_after_packet = pause_after_packet
        self._sleep = sleep

    async def _pause(self, seconds: float) -> None:
        if seconds > 0:
            await self._sleep(seconds)

    async def run(self, contacts: list[Contact], packet: dict, briefing_for: Callable[[Contact], dict]) -> dict:
        """Returns {"outcome": "connected"|"nobody_answered", "contact": id|None}."""
        await self.emit(
            "escalation_started",
            {"packet_id": packet["packet_id"], "contacts": [contact_view(c, i + 1) for i, c in enumerate(contacts)]},
        )
        pending: list["asyncio.Task[None]"] = []
        for priority, contact in enumerate(contacts, 1):
            view = contact_view(contact, priority)
            await self.emit("call_started", {"contact": view, "ring_seconds": contact.sim.ring_seconds})
            result = await self.telephony.place_call(contact, packet)
            if result.answered:
                await self._finish(pending)
                await self.emit("call_connected", {"contact": view, **briefing_for(contact)})
                await self.emit("escalation_finished", {"outcome": "connected", "contact": view})
                return {"outcome": "connected", "contact": contact.id}
            await self.emit("call_no_answer", {"contact": view, "reason_line": result.detail})
            await self._pause(self.pause_after_missed)
            # The packet goes to this person's WhatsApp and the NEXT person's phone starts ringing at the same time: we
            # never wait for a WhatsApp reply, and a slow WhatsApp provider cannot hold up the next call (it gets
            # WHATSAPP_GRACE_S to dispatch first, which keeps the order "packet sent, then next call" whenever it is quick).
            task = asyncio.create_task(self._deliver(contact, view, packet))
            pending.append(task)
            await asyncio.wait({task}, timeout=WHATSAPP_GRACE_S)
            await self._pause(self.pause_after_packet)
        await self._finish(pending)
        await self.emit("escalation_finished", {"outcome": "nobody_answered", "contact": None})
        return {"outcome": "nobody_answered", "contact": None}

    async def _deliver(self, contact: Contact, view: dict, packet: dict) -> None:
        await self.telephony.send_whatsapp(contact, packet)
        await self.emit("whatsapp_sent", {"contact": view, "packet": packet})

    @staticmethod
    async def _finish(pending: list["asyncio.Task[None]"]) -> None:
        """Everyone who missed the call has their packet before the escalation ends (a failed send must not hide the rest)."""
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
