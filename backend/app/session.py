"""One Mom session: the state machine that decides everything.

The LLM, the browser and the family phones never decide what happens. This module does:
  - a step completes ONLY on a real `tap` of its target
  - the AI never clicks, submits or fills anything (there is no code path that could)
  - struggle is tracked per step (Invariant 2) and a score of 3, or hesitation on a
    high-risk step, freezes the screen and starts family escalation (Invariant 3)
  - everything that leaves the phone is redacted first
"""
from __future__ import annotations

import asyncio
import hashlib
import inspect
import logging
import time
import uuid
from typing import Awaitable, Callable

from .audio_input import inspect_wav
from .brain import HELP_INTENTS, INTENT_DELEGATE, INTENT_DISTRESS, Brain, Understanding
from .cleanup import clean_wav
from .config import Settings
from .conversation_log import ConversationLog
from .errors import ApiError
from .escalation import EscalationRouter, SimulatedTelephony, Telephony
from .explain import find_signals, load_signals, readable_text, summarise
from .family import Contact, FamilyCircle
from .gnani import GnaniClient
from .languages import LanguagePack
from .packet import briefing_text, build_packet, screen_snapshot
from .protocol import CLIENT_MESSAGES
from .redact import Redactor
from .struggle import ESCALATION_THRESHOLD, StruggleTracker
from .workflow import Workflow

Sink = Callable[[dict], Awaitable[None] | None]
log = logging.getLogger("merabeta.session")

# Events that rebuild what Mom's screen and the family phones show after a dropped connection.
_ESCALATION_TYPES = {"escalation_started", "call_started", "call_no_answer", "whatsapp_sent", "call_connected",
                     "escalation_finished", "freeze_update", "unfreeze", "family_view", "call_taken_over"}


# Lines with {placeholders} that only make sense once rendered with values (never sent raw in session_ready.strings).
TEMPLATE_LINES = {"family.briefing", "family.briefing_quiet", "family.taken_over"}


class Session:
    def __init__(
        self,
        *,
        packs: dict[str, LanguagePack],
        workflows: dict[str, Workflow],
        family: FamilyCircle,
        brain: Brain,
        gnani: GnaniClient,
        settings: Settings,
        sink: Sink,
        telephony: Telephony | None = None,
        speech_registry: dict[str, str] | None = None,
        pack_id: str | None = None,
        workflow_id: str | None = None,
        session_id: str | None = None,
        relation_overrides: dict[str, str] | None = None,
    ):
        self.session_id = session_id or uuid.uuid4().hex[:12]
        self.packs, self.workflows, self.family = packs, workflows, family
        self.brain, self.gnani, self.settings = brain, gnani, settings
        self.sink = sink
        self.conversation_log = ConversationLog(
            settings.conversation_log_dir, self.session_id, enabled=settings.conversation_log)
        self.observers: list[Sink] = []      # read-only watchers (e.g. the laptop stage while a real phone owns the session)
        self.client = "web"                  # "phone" when the Android helper owns this session
        self.conn_token: str | None = None   # which WebSocket currently owns this session (set by the server)
        self.telephony: Telephony = telephony or SimulatedTelephony(ring_scale=settings.ring_seconds_scale)
        self.speech_registry = speech_registry if speech_registry is not None else {}
        self.events: list[dict] = []
        self._seq = 0
        self._cause = "session_start"
        self._lock = asyncio.Lock()
        self._escalation_task: asyncio.Task | None = None
        self._tasks: set[asyncio.Task] = set()
        self.pack_id = pack_id or settings.default_pack_id
        self.workflow_id = workflow_id or settings.default_workflow_id
        self.relation_overrides: dict[str, str] = dict(relation_overrides or {})
        self.contact_order: list[str] | None = None
        # Child-started tasks (REVIEW P1 #5): with ?start=child the session waits on the home screen until the child
        # sends a task from their phone. The child vouches that the task is genuine, and Mom need not know how to start it.
        self.child_mode = False
        self.waiting = False
        self.started_by: Contact | None = None
        self._reset_state()

    # ------------------------------------------------------------------ state
    def _reset_state(self) -> None:
        if self.pack_id not in self.packs:
            raise KeyError(f"unknown language pack '{self.pack_id}'")
        if self.workflow_id not in self.workflows:
            raise KeyError(f"unknown workflow '{self.workflow_id}'")
        self.pack = self.packs[self.pack_id]
        self.workflow = self.workflows[self.workflow_id]
        self.redactor = Redactor(self.pack.redaction.secret_words, self.pack.redaction.digit_words)
        self.tracker = StruggleTracker()
        self.step_index = 0
        self.history: list[str] = []             # Mom's transcripts, ALREADY redacted
        self.helper_lines: list[str] = []        # what the helper last said to Mom (spoken text), newest last
        self.field_values: dict[str, str] = {}
        self.known_secrets: list[str] = []       # typed secret values; masked everywhere
        self.frozen = False
        self.completed = False
        self.freeze_phase: str | None = None
        self.last_packet: dict | None = None
        self.step_started_at = time.monotonic()  # for the escalation time window
        self._window_task: asyncio.Task | None = None
        self.connected_contact: Contact | None = None   # who answered the family call
        self.guide: Contact | None = None               # family member guiding Mom's screen remotely (REVIEW P1 #9)
        self.ring_on: str | None = None                 # where the ring is right now
        self.gate_pending: str | None = None            # risky step waiting for the child's approval (REVIEW P2)
        self._said: set[str] = set()                    # pack lines already spoken on THIS step (never repeat them)

    @property
    def step(self):
        return self.workflow.steps[self.step_index]

    @property
    def screen(self):
        return self.workflow.screens[self.step.screen]

    def _render(self, line_id: str, **kw: str) -> str:
        """Spoken text of a line (the family's language)."""
        return self.pack.render(line_id, self.relation_overrides, **kw)

    def _caption(self, line_id: str, **kw: str) -> str:
        """On-screen text of a line (English)."""
        return self.pack.render_caption(line_id, self.relation_overrides, **kw)

    # ------------------------------------------------------------------ events
    async def _emit(self, type_: str, data: dict | None = None, *, cause: str | None = None,
                    store: bool = True) -> dict:
        self._seq += 1
        event = {
            "type": type_,
            "seq": self._seq,
            "ts": round(time.time(), 3),
            "caused_by": cause or self._cause,
            **(data or {}),
        }
        if store:
            self.events.append(event)
        self.conversation_log.record(event)
        result = self.sink(event)
        if inspect.isawaitable(result):
            await result
        for observer in list(self.observers):
            try:
                seen = observer(event)
                if inspect.isawaitable(seen):
                    await seen
            except Exception:  # noqa: BLE001 - a broken watcher must never disturb Mom's session
                self.observers.remove(observer)
        return event

    async def _speak_text(self, text: str, *, reason: str, line_id: str | None = None,
                          needs_review: bool = True, audience: str = "mom", cause: str | None = None,
                          caption: str | None = None) -> None:
        speech_id = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        self.speech_registry[speech_id] = text
        if audience == "mom":
            self.helper_lines = [*self.helper_lines, text][-4:]
        await self._emit(
            "speak",
            {
                "speech_id": speech_id,
                # `v` keeps the browser cache apart per voice mode: a beep fetched in mock mode must never be replayed
                # once the real voice is on (the id is a hash of the text only).
                "audio_url": f"/api/speech/{speech_id}?v={'live' if self.settings.live else 'offline' if self.settings.offline_demo else 'mock'}",
                "line_id": line_id,
                "source": "pack" if line_id else "generated",
                "needs_review": needs_review,
                "text": text,                    # SPOKEN, in the family's language (the audio says exactly this)
                "caption": caption or text,      # SHOWN on screen, in English
                "reason": reason,
                "audience": audience,
            },
            cause=cause,
        )

    async def _speak_line(self, line_id: str, *, reason: str, audience: str = "mom",
                          cause: str | None = None, **vars_: str) -> None:
        if audience == "mom":
            self._said.add(line_id)
        await self._speak_text(
            self._render(line_id, **vars_), reason=reason, line_id=line_id,
            needs_review=self.pack.lines[line_id].needs_review, audience=audience, cause=cause,
            caption=self._caption(line_id, **vars_),
        )

    def _will_answer(self, contact: Contact) -> bool:
        if isinstance(self.telephony, SimulatedTelephony):
            return self.telephony.answer_overrides.get(contact.id, contact.sim.answers)
        return True

    def _level_line(self) -> str:
        level = self.tracker.get(self.step.id).level
        return self.step.lines.simple if level >= 2 else self.step.lines.help

    def _fresh_help_line(self) -> str:
        """A help line she has NOT heard yet on this step: the one for her level first, then the other, and once both
        have been said a short encouragement. The same sentence is never read to her twice in a row by a nudge, a wrong
        tap or a fallback; only a direct request to repeat (or a failed recording) repeats it."""
        s = self.step.lines
        order = [s.simple, s.help] if self.tracker.get(self.step.id).level >= 2 else [s.help, s.simple]
        for line_id in order:
            if line_id not in self._said:
                return line_id
        return "encourage" if "encourage" in self.pack.lines else order[0]

    def _brain_context(self) -> dict:
        """What the brain may know about the job: the task, which buttons are done / current / upcoming, what is on
        her screen, and her last words. Everything is redacted like the handover packet (secret fields never appear)."""
        secrets = list(self.known_secrets) + [v for v in self.field_values.values() if v]

        def red(text: str) -> str:
            return self.redactor.redact(text, known_secrets=secrets)

        steps = []
        for i, st in enumerate(self.workflow.steps):
            el = next((e for e in self.workflow.screens[st.screen].elements if e.id == st.target), None)
            status = "done" if (self.completed or i < self.step_index) else "current" if i == self.step_index else "upcoming"
            steps.append({"she_presses": red(el.label if el else st.target), "status": status})
        screen = []
        for e in self.screen.elements:
            item = {"kind": e.kind, "label": red(e.label)}
            if e.kind == "input":
                item["filled"] = bool(self.field_values.get(e.id))
            screen.append(item)
        return {
            "task": self._caption(self.workflow.title_line),
            "steps": steps,
            "screen_title": red(self.screen.title),
            "screen_content": screen,
            "mom_recent_words": self.history[-4:],
        }

    def _pointer_target(self) -> str:
        """Where the ring goes: an empty text box she must fill first (OTP, PIN, message), else the step's button.
        (REVIEW P1 #7: ringing 'Verify' while the OTP box is still empty told her to press it too early.)
        Only the RING moves; the step still completes only on a real tap of `step.target`."""
        for el_id in self.step.allow_taps:
            el = self.workflow.element(self.screen, el_id)
            if el is not None and el.kind == "input" and not self.field_values.get(el.id):
                return el.id
        return self.step.target

    async def _pulse(self, reason: str, target: str | None = None, extra: dict | None = None) -> None:
        s = self.tracker.get(self.step.id)
        self.ring_on = target or self._pointer_target()
        await self._emit(
            "pointer_pulse",
            {"target_element_id": self.ring_on, "size": s.pointer_size, "level": s.level,
             "arrow": True, "reason": reason, **(extra or {})},
        )
        await self._family_view()

    async def _family_view(self, *, ended: bool = False, viewer: Contact | None = None, paused: bool = False) -> None:
        """The family member's live view of Mom's screen: the SAME redaction as the handover packet
        (secret fields masked, every string re-redacted). Sent while someone guides (`paused: false`) and, read-only,
        to whoever just connected while her screen is still frozen (`paused: true`)."""
        who = viewer or self.guide
        if who is None:
            return
        if ended:
            await self._emit("family_view", {"contact_id": who.id, "active": False, "snapshot": None,
                                             "ring_on": None, "step": None, "paused": False})
            return
        secrets = list(self.known_secrets) + [v for v in self.field_values.values() if v]
        snap = self.redactor.redact_obj(screen_snapshot(self.workflow, self.step, self.field_values),
                                        known_secrets=secrets)
        await self._emit("family_view", {
            "contact_id": who.id, "active": True, "paused": paused, "snapshot": snap, "ring_on": self.ring_on,
            "step": {"index": self.step_index, "total": len(self.workflow.steps),
                     "name": self._caption(self.workflow.title_line)},
        })

    async def _struggle_update(self) -> None:
        await self._emit("struggle_update", self.tracker.get(self.step.id).as_dict(self.step.id))

    def _strings(self) -> dict[str, str]:
        return {
            lid: self._caption(lid)
            for lid in self.pack.lines
            if lid.startswith(("ui.", "family.", "packet.")) and lid not in TEMPLATE_LINES
        }

    # ------------------------------------------------------------------ lifecycle
    def _ready_payload(self, *, resumed: bool = False) -> dict:
        return {
            "session_id": self.session_id,
            "resumed": resumed,
            "pack_id": self.pack.pack_id,
            "pack_kind": self.pack.kind,
            "workflow": {
                "id": self.workflow.workflow_id,
                "title": self._caption(self.workflow.title_line),
                "title_spoken": self._render(self.workflow.title_line),   # for ?mom_text=family on Mom's own screen
                "steps": [{"id": s.id, "high_risk": s.high_risk} for s in self.workflow.steps],
            },
            "live_apis": self.settings.live,
            "offline_demo": self.settings.offline_demo,
            "strings": self._strings(),
            "contacts": [
                {"id": c.id, "name": c.name, "role": c.role, "number": c.number, "priority": i + 1,
                 "answers": self._will_answer(c)}      # simulation setting, for the demo control panel
                for i, c in enumerate(self.family.ordered(self.contact_order))
            ],
            "stt": {"language_code": self.pack.stt.language_code},
            "waiting": self.waiting,
            "started_by": ({"id": self.started_by.id, "name": self.started_by.name, "role": self.started_by.role}
                           if self.started_by else None),
            "tasks": [{"id": wid, "title": self._caption(w.title_line)} for wid, w in self.workflows.items()],
        }

    async def start(self, cause: str = "session_start") -> None:
        async with self._lock:
            self._cause = cause
            await self._emit("session_ready", self._ready_payload())
            if self.waiting:
                # Just her phone's home screen: no step, no ring, no voice until the child sends a task.
                await self._emit("screen_changed", {"screen": self.workflow.screens[self.workflow.steps[0].screen].model_dump()})
                return
            await self._begin_step(first=True)

    async def resume_after_reconnect(self) -> None:
        """The browser's connection dropped and came back: bring it up to date WITHOUT restarting the story.

        Sends `session_ready` (resumed: true) and then the latest screen / step / struggle / pointer, plus the
        freeze and family-escalation events since the last freeze, so the stage looks exactly as it did.
        Replayed events are marked `replayed: true`, are not stored again, and no speech is replayed. Nothing
        here can complete a step: only a real tap does that (the zero-agency scan covers `self.events`)."""
        async with self._lock:
            self._cause = "reconnect"
            await self._emit("session_ready", self._ready_payload(resumed=True), store=False)
            events = self.events
            start = max((i for i, e in enumerate(events) if e["type"] == "session_ready"), default=0)
            story = events[start:]

            def last(*types: str) -> dict | None:
                return next((e for e in reversed(story) if e["type"] in types), None)

            to_replay: list[dict] = []
            for ev in (last("screen_changed"), last("step_started"), last("struggle_update")):
                if ev:
                    to_replay.append(ev)
            if self.completed:
                if done := last("workflow_completed"):
                    to_replay.append(done)
            elif pointer := last("pointer_pulse"):
                to_replay.append(pointer)
            freeze_at = max((i for i, e in enumerate(story) if e["type"] == "freeze"), default=None)
            if freeze_at is not None:
                to_replay.append(story[freeze_at])
                to_replay += [e for e in story[freeze_at + 1:] if e["type"] in _ESCALATION_TYPES]
            for ev in to_replay:
                copy = {k: v for k, v in ev.items() if k not in ("seq", "ts", "caused_by", "type")}
                await self._emit(ev["type"], {**copy, "replayed": True}, cause="reconnect", store=False)

    async def attach_observer(self, sink: "Sink") -> None:
        """Add a read-only watcher: first the story so far (no speech, marked `replayed`), then every new event.
        Both happen under the session lock, so the watcher can neither miss nor double an event."""
        async with self._lock:
            events = self.events
            start = max((i for i, e in enumerate(events) if e["type"] == "session_ready"), default=0)
            first = True
            for ev in events[start:]:
                if ev["type"] == "speak":
                    continue
                data = {k: v for k, v in ev.items() if k != "type"}
                data["replayed"] = True
                if first and ev["type"] == "session_ready":
                    data["resumed"] = True
                first = False
                out = sink({"type": ev["type"], **data})
                if inspect.isawaitable(out):
                    await out
            self.observers.append(sink)

    # ------------------------------------------------------------------ escalation time window
    def _escalation_due(self) -> bool:
        """Score >= 3 AND (a high-risk step, or Mom has been on this step for the whole window)."""
        if self.guide is not None:
            return False   # the family is already with her, guiding her screen
        if self.tracker.get(self.step.id).score < ESCALATION_THRESHOLD:
            return False
        if self.step.high_risk:
            return True
        return time.monotonic() - self.step_started_at >= self.settings.escalate_after_s

    def _cancel_window(self) -> None:
        if self._window_task is not None and not self._window_task.done():
            self._window_task.cancel()
        self._window_task = None

    def _arm_window(self) -> None:
        """Score reached 3 too early on an ordinary step: freeze by itself when the window ends, if she is still stuck."""
        if self._window_task is not None and not self._window_task.done():
            return
        step_index = self.step_index
        wait = max(0.0, self.settings.escalate_after_s - (time.monotonic() - self.step_started_at))

        async def later() -> None:
            await asyncio.sleep(wait)
            async with self._lock:
                if self.frozen or self.completed or self.step_index != step_index or not self._escalation_due():
                    return
                self._cause = "escalation"
                await self._freeze("struggle")

        task = asyncio.create_task(later())
        self._window_task = task
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _begin_step(self, *, first: bool = False) -> None:
        self._cancel_window()
        self._said = set()
        self.step_started_at = time.monotonic()
        await self._emit("screen_changed", {"screen": self.screen.model_dump()})
        started = {
            "step_id": self.step.id, "index": self.step_index, "total": len(self.workflow.steps),
            "high_risk": self.step.high_risk, "target_element_id": self.step.target,
        }
        if self.step.real is not None:  # how the Android helper finds the button on a real screen
            started["real"] = self.step.real.model_dump()
        await self._emit("step_started", started)
        await self._struggle_update()
        if self._needs_gate():
            await self._open_gate(first=first)
            return
        await self._pulse("intro")
        if first and self.started_by is not None and "greeting_child_sent" in self.pack.lines:
            title = self.workflow.title_line
            await self._speak_text(
                self._render("greeting_child_sent", name=self.started_by.name, task=self._render(title)),
                reason="greeting", line_id="greeting_child_sent",
                needs_review=self.pack.lines["greeting_child_sent"].needs_review,
                caption=self._caption("greeting_child_sent", name=self.started_by.name, task=self._caption(title)),
            )
        elif first:
            await self._speak_line("greeting", reason="greeting")
        await self._speak_line(self.step.lines.intro, reason="step_intro")

    async def restart(self, *, cause: str = "restart") -> None:
        await self.close_tasks()
        async with self._lock:
            self._reset_state()
        await self.start(cause=cause)

    async def configure(self, *, pack_id: str | None = None, relation_words: dict[str, str] | None = None,
                        contact_order: list[str] | None = None, answers: dict[str, bool] | None = None) -> None:
        if pack_id is not None:
            if pack_id not in self.packs:
                raise KeyError(f"unknown language pack '{pack_id}'")
            self.pack_id = pack_id
        if relation_words is not None:
            self.relation_overrides = {k: v for k, v in relation_words.items() if isinstance(v, str) and v.strip()}
        if contact_order is not None:
            self.family.ordered(contact_order)  # validates ids
            self.contact_order = contact_order
        if answers is not None and isinstance(self.telephony, SimulatedTelephony):
            self.telephony.answer_overrides.update({k: bool(v) for k, v in answers.items()})
        await self.restart(cause="configure")

    async def start_task(self, workflow_id: str, contact_id: str) -> None:
        """The child sent Mom a task from their phone. Allowed only while the session waits for one."""
        if not self.waiting:
            raise ValueError("a task is already running; reset the demo first")
        if workflow_id not in self.workflows:
            raise KeyError(f"unknown workflow '{workflow_id}'")
        contact = next((c for c in self.family.contacts if c.id == contact_id), None)
        if contact is None:
            raise KeyError(f"unknown contact '{contact_id}'")
        self.workflow_id, self.started_by, self.waiting = workflow_id, contact, False
        await self.restart(cause="configure")   # a navigation cause the zero-agency rules allow, like configure

    async def reset_demo(self) -> None:
        """Demo control: forget any 'who answers' choices and start the story again from step 1."""
        if isinstance(self.telephony, SimulatedTelephony):
            self.telephony.answer_overrides.clear()
        if self.child_mode:   # back to waiting for the child to send a task
            self.waiting, self.started_by = True, None
        await self.restart(cause="restart")

    async def wait_escalation(self) -> None:
        """Wait until the current escalation run (if any) has finished. For the CLI and tests."""
        task = self._escalation_task
        if task is not None and not task.done():
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def close_tasks(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        for task in list(self._tasks):
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        self._tasks.clear()
        self._escalation_task = None

    # ------------------------------------------------------------------ dispatcher
    async def handle(self, message: dict) -> None:
        """Entry point for one client message (already JSON-decoded)."""
        kind = message.get("type")
        if kind not in CLIENT_MESSAGES:
            await self._emit("error", {"code": "unknown_message", "message": f"unknown message type {kind!r}"}, cause="client")
            return
        try:
            if kind == "tap":
                await self.on_tap(message.get("element_id"))
            elif kind == "utterance":
                await self.on_utterance(str(message.get("text", "")), source=str(message.get("source", "typed")))
            elif kind == "input":
                await self.on_input(message.get("element_id"), str(message.get("value", "")))
            elif kind == "hesitate":
                await self.on_hesitate(float(message.get("seconds", 0) or 0))
            elif kind == "resume":
                await self.on_resume()
            elif kind == "restart":
                await self.restart()
            elif kind == "reset_demo":
                await self.reset_demo()
            elif kind == "configure":
                await self.configure(
                    pack_id=message.get("pack_id"), relation_words=message.get("relation_words"),
                    contact_order=message.get("contact_order"), answers=message.get("answers"),
                )
            elif kind == "family_guide":
                await self.on_family_guide(str(message.get("contact_id", "")))
            elif kind == "family_point":
                await self.on_family_point(str(message.get("contact_id", "")), message.get("element_id"))
            elif kind == "gate_answer":
                await self.on_gate_answer(str(message.get("contact_id", "")), message.get("ok") is True)
            elif kind == "explain":
                await self.on_explain()
            elif kind == "start_task":
                await self.start_task(str(message.get("workflow_id", "")), str(message.get("contact_id", "")))
            elif kind == "ping":
                await self._emit("pong", {}, cause="ping")
        except (KeyError, ValueError, TypeError) as e:
            await self._emit("error", {"code": "bad_request", "message": str(e)}, cause="client")

    async def handle_audio(self, wav: bytes) -> None:
        """Binary frame: WAV from the browser. Speech-to-text, then treated like an utterance.

        Hardened: empty / silent / unreadable audio never costs a call, a clip over 30 s is cut to its first
        30 s, and ANY speech-to-text failure (timeout, HTTP error, offline, call limit, a bug) ends in the
        same calm result: an `error` event and the current step's help line again."""
        settings = self.settings
        check = inspect_wav(wav, max_seconds=settings.max_audio_seconds, max_bytes=settings.max_audio_bytes)
        if not check.ok:
            await self._audio_problem(check.problem or "audio_invalid")
            return
        if check.trimmed:
            await self._emit("error", {"code": "audio_trimmed",
                                       "message": f"recording was {check.original_seconds:.0f}s; only the first "
                                                  f"{check.seconds:.0f}s were used"}, cause="audio")
        audio = check.wav
        if settings.audio_cleanup:  # optional, OFF by default; Session 6 decides from real measurements
            try:
                audio = clean_wav(audio)
            except Exception:  # noqa: BLE001 - cleanup must never break the call; send the original
                log.warning("audio cleanup failed; sending the recording unchanged")
        pack = self.pack
        try:
            text = await asyncio.wait_for(
                self.gnani.transcribe(
                    audio, pack.stt.language_code,
                    keyterms=pack.stt.keyterms or None,
                    substitution_map=[r.model_dump() for r in pack.stt.substitution_map] or None,
                    fmt=pack.stt.format,
                ),
                timeout=settings.gnani_stt_timeout_s + 3.0,
            )
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - ApiError, timeout, network, even a bug: stay calm
            if not isinstance(e, (ApiError, asyncio.TimeoutError, OSError)):
                log.exception("unexpected error during speech-to-text")
            await self._audio_problem("stt_failed", detail=type(e).__name__)
            return
        if not text.strip():
            await self._audio_problem("stt_empty")   # heard nothing usable: ask her patiently to try again
            return
        await self.on_utterance(text, source="voice")

    async def _audio_problem(self, code: str, detail: str | None = None) -> None:
        """Tell the UI, then repeat the current help line (never leave Mom in silence)."""
        async with self._lock:
            self._cause = "audio"
            await self._emit("error", {"code": code, "message": detail or code})
            if not (self.frozen or self.completed):
                await self._pulse("stt_failed")
                await self._speak_line(self._level_line(), reason="stt_failed")

    # ------------------------------------------------------------------ taps
    async def on_tap(self, element_id: str | None) -> None:
        async with self._lock:
            self._cause = "tap"
            if self.completed or self.frozen or self.waiting or self.gate_pending:
                await self._emit("tap_result", {
                    "element_id": element_id, "correct": False, "ignored": True,
                    "reason": "frozen" if self.frozen else "waiting" if self.waiting
                    else "awaiting_approval" if self.gate_pending else "completed"})
                return
            step = self.step
            if element_id == step.target:
                await self._complete_step(element_id)
                return
            if element_id in step.allow_taps:
                await self._emit("tap_result", {"element_id": element_id, "correct": False, "ignored": False,
                                                "neutral": True, "reason": "allowed"})
                return
            # A tap outside the target.
            s = self.tracker.wrong_tap(step.id)
            await self._emit("tap_result", {"element_id": element_id, "correct": False, "ignored": False,
                                            "neutral": False, "reason": "wrong_tap"})
            await self._struggle_update()
            if self._escalation_due():
                await self._freeze("struggle")
                return
            if s.score >= ESCALATION_THRESHOLD:
                self._arm_window()
            await self._pulse("wrong_tap")
            await self._speak_line("wrong_tap", reason="wrong_tap")
            await self._speak_line(self._fresh_help_line(), reason="wrong_tap_help")

    async def _complete_step(self, element_id: str) -> None:
        step = self.step
        await self._emit("tap_result", {"element_id": element_id, "correct": True, "ignored": False})
        self.tracker.reset(step.id)  # struggle resets when the step is completed
        await self._emit("step_completed", {"step_id": step.id, "index": self.step_index})
        if self.step_index + 1 < len(self.workflow.steps):
            self.step_index += 1
            await self._speak_line(step.lines.done, reason="step_done")
            await self._begin_step()
        else:
            self.completed = True
            await self._emit("screen_changed", {"screen": self.workflow.done_screen.model_dump()})
            await self._emit("workflow_completed", {"workflow_id": self.workflow.workflow_id})
            await self._family_view(ended=True)
            self.guide = None
            await self._speak_line(step.lines.done, reason="step_done")
            await self._speak_line(self.workflow.finish_line, reason="workflow_done")
            await self._speak_line("all_done", reason="workflow_done")

    # ------------------------------------------------------------------ typing
    async def on_input(self, element_id: str | None, value: str) -> None:
        async with self._lock:
            self._cause = "input"
            if self.completed or self.frozen or self.waiting or self.gate_pending:
                return
            el = self.workflow.element(self.screen, element_id)
            if el is None or el.kind != "input":
                await self._emit("error", {"code": "bad_input_target", "message": "not a text field on this screen"})
                return
            pointed_at = self._pointer_target()
            self.field_values[el.id] = value
            if el.secret and value and value not in self.known_secrets:
                self.known_secrets.append(value)
            # The value itself is never sent back out: only whether the box is filled.
            await self._emit("field_state", {"element_id": el.id, "filled": bool(value), "length": len(value),
                                             "secret": el.secret})
            if self._pointer_target() != pointed_at:   # box filled (or emptied): move the ring on
                await self._pulse("next")
            else:
                await self._family_view()

    # ------------------------------------------------------------------ speech
    async def on_utterance(self, text: str, source: str = "typed") -> None:
        async with self._lock:
            self._cause = "utterance"
            redacted = self.redactor.redact(text, known_secrets=self.known_secrets)
            if not redacted.strip():
                return
            self.history.append(redacted)
            await self._emit("transcript", {"text": redacted, "source": source})
            if self.completed or self.frozen or self.waiting or self.gate_pending:
                return  # the safety freeze stays calm and silent while the family is being reached
            step = self.step
            u: Understanding = await self.brain.understand(
                text,
                pack=self.pack, step=step,
                target_label=next(e.label for e in self.screen.elements if e.id == step.target),
                screen_title=self.screen.title,
                redactor=self.redactor, known_secrets=self.known_secrets,
                recent_helper=self.helper_lines, level=self.tracker.get(step.id).level,
                address_as=self.relation_overrides.get("mother", ""),
                context=self._brain_context(),
            )
            await self._emit("intent_detected", {"intent": u.intent, "source": u.source,
                                                 "distress": u.distress, "note": u.note})
            # ---- struggle accounting (Invariant 2)
            if u.distress:
                self.tracker.distress(step.id)
            if u.intent == INTENT_DELEGATE:
                self.tracker.delegate_request(step.id)       # counts as a repeat query
            elif u.intent in HELP_INTENTS:
                self.tracker.help_request(step.id)
            s = self.tracker.get(step.id)
            await self._struggle_update()
            # ---- safety escalation
            if self._escalation_due():
                if u.intent == INTENT_DELEGATE:
                    # Refuse first (nothing is ever done for her), then protect her.
                    await self._refuse()
                await self._freeze("struggle")
                return
            if s.score >= ESCALATION_THRESHOLD:
                self._arm_window()   # still inside the time window: keep helping, freeze later if still stuck
            if step.high_risk and u.distress and u.intent != INTENT_DELEGATE and self.guide is None:
                await self._freeze("high_risk")                # scared on an OTP/financial screen
                return
            await self._reply(u)

    async def _refuse(self) -> None:
        """DELEGATE_ACTION_TO_AI: refusal line + pointer pulse, and NOTHING else."""
        await self._pulse("refusal")
        await self._speak_line("refusal", reason="refusal")

    async def _reply(self, u: Understanding) -> None:
        if u.intent == INTENT_DELEGATE:
            await self._refuse()
            return
        await self._pulse("help")
        if u.intent == INTENT_DISTRESS:
            await self._speak_line("comfort", reason="comfort")
            if u.reply_text:   # a fresh answer to what she said (Groq-understood distress)
                await self._speak_text(u.reply_text, reason="generated_answer", needs_review=True,
                                       caption=u.reply_caption)
            else:
                await self._speak_line(self._fresh_help_line(), reason="help")
        elif u.intent == "CHITCHAT":
            await self._speak_line("encourage", reason="encourage")
        elif u.reply_text:
            await self._speak_text(u.reply_text, reason="generated_answer", needs_review=True,
                                   caption=u.reply_caption)
        elif u.reply_line:
            await self._speak_line(u.reply_line, reason="llm_choice")
        else:
            await self._speak_line(self._fresh_help_line(), reason="help")  # also the Groq-failure fallback

    # ------------------------------------------------------------------ hesitation
    async def on_hesitate(self, seconds: float) -> None:
        async with self._lock:
            self._cause = "hesitate"
            if self.completed or self.frozen or self.waiting or self.gate_pending:
                return
            if self.step.high_risk and self.guide is None:
                await self._freeze("high_risk")
                return
            await self._pulse("nudge")                      # patient gentle nudge, never counted
            await self._speak_line(self._fresh_help_line(), reason="nudge")

    # ------------------------------------------------------------------ freeze + escalation
    async def _freeze(self, reason: str) -> None:
        if self.frozen:
            return
        self._cancel_window()
        self.frozen = True
        self.freeze_phase = "calling"
        packet = build_packet(
            pack=self.pack, workflow=self.workflow, step=self.step, step_index=self.step_index,
            struggle=self.tracker.get(self.step.id), transcripts=self.history,
            field_values=self.field_values, reason=reason, redactor=self.redactor,
            known_secrets=self.known_secrets, relation_overrides=self.relation_overrides,
        )
        self.last_packet = packet
        await self._emit("freeze", {
            "reason": reason, "phase": "calling", "packet_id": packet["packet_id"],
            "title": self._caption("freeze_title"), "body": self._caption("freeze_body"),
            "title_spoken": self._render("freeze_title"), "body_spoken": self._render("freeze_body"),
        })
        await self._speak_line("freeze_body", reason="freeze")
        task = asyncio.create_task(self._escalate(packet))
        self._escalation_task = task
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _escalate(self, packet: dict) -> None:
        contacts = self.family.ordered(self.contact_order)

        async def router_emit(type_: str, data: dict) -> None:
            await self._emit(type_, data, cause="escalation")
            if type_ == "call_started" and data["contact"]["priority"] > 1:
                await self._speak_line("calling_next", reason="calling_next", cause="escalation",
                                       name=data["contact"]["name"])

        def briefing_for(contact: Contact) -> dict:
            return {
                "briefing_text": briefing_text(self.pack, packet, contact.name, self.relation_overrides),
                "briefing_caption": briefing_text(self.pack, packet, contact.name, self.relation_overrides, caption=True),
            }

        scale = self.settings.ring_seconds_scale
        router = EscalationRouter(
            self.telephony, router_emit,
            pause_after_missed=self.settings.pause_after_missed_s * scale,
            pause_after_packet=self.settings.pause_after_packet_s * scale,
        )
        result = await router.run(contacts, packet, briefing_for)
        # Finish under the session lock: Mom's resume / the family's guide may arrive while the router was calling,
        # and these events must not interleave with them (code review). If she was already unlocked, say nothing.
        async with self._lock:
            if not self.frozen or self.freeze_phase != "calling":
                return
            if result["outcome"] == "connected":
                contact = next(c for c in contacts if c.id == result["contact"])
                self.connected_contact = contact
                self.freeze_phase = "connected"
                # REVIEW P1 #8: Mom's frozen screen says WHO is on the phone (it used to keep saying "calling...").
                await self._emit("freeze_update", {
                    "phase": "connected", "contact_id": contact.id,
                    "contact": {"id": contact.id, "name": contact.name, "role": contact.role},
                    "title": self._caption("family.connected"),
                    "body": self._caption("family_connected", name=contact.name),
                    "title_spoken": self._render("family.connected"),
                    "body_spoken": self._render("family_connected", name=contact.name),
                }, cause="escalation")
                await self._family_view(viewer=contact, paused=True)       # Neha sees where Mom is stuck, read-only
                if "family.taken_over" in self.pack.lines:                     # Vinay (and anyone who missed it) is told
                    await self._emit("call_taken_over", {
                        "contact": {"id": contact.id, "name": contact.name, "role": contact.role},
                        "text": self._caption("family.taken_over", name=contact.name),
                    }, cause="escalation")
                briefing = briefing_for(contact)
                await self._speak_text(briefing["briefing_text"], reason="briefing", audience=contact.id,
                                       cause="escalation", caption=briefing["briefing_caption"])
                await self._speak_line("family_connected", reason="family_connected", cause="escalation", name=contact.name)
            else:
                self.freeze_phase = "informed"
                await self._emit("freeze_update", {
                    "phase": "informed", "contact_id": None, "contact": None,
                    "title": self._caption("freeze_title"), "body": self._caption("family_informed"),
                    "title_spoken": self._render("freeze_title"), "body_spoken": self._render("family_informed"),
                }, cause="escalation")
                await self._speak_line("family_informed", reason="family_informed", cause="escalation")

    async def on_resume(self) -> None:
        async with self._lock:
            self._cause = "resume"
            if not self.frozen:
                return
            if self._escalation_task and not self._escalation_task.done():
                self._escalation_task.cancel()
            self.frozen = False
            self.freeze_phase = None
            self.tracker.reset(self.step.id)   # a fresh start on this step after the family helped
            self.step_started_at = time.monotonic()
            await self._emit("unfreeze", {})
            await self._struggle_update()
            await self._pulse("resume")
            await self._speak_line(self.step.lines.help, reason="resume")

    # ------------------------------------------------------------------ remote pointer (REVIEW P1 #9)
    async def on_family_guide(self, contact_id: str) -> None:
        """The family member who answered unlocks Mom's screen and guides it from their phone: they see a redacted
        live view and can move the RING. They can never tap, type or submit anything on her phone."""
        async with self._lock:
            self._cause = "resume"
            contact = self.connected_contact
            if not self.frozen or self.freeze_phase != "connected" or contact is None or contact.id != contact_id:
                raise ValueError("only the family member on the call can guide, while the call is connected")
            if self._escalation_task and not self._escalation_task.done():
                self._escalation_task.cancel()
            self.frozen = False
            self.freeze_phase = None
            self.tracker.reset(self.step.id)
            self.step_started_at = time.monotonic()
            self.guide = contact
            await self._emit("unfreeze", {"guided_by": {
                "id": contact.id, "name": contact.name,
                "chip": self._caption("guiding_chip", name=contact.name) if "guiding_chip" in self.pack.lines else "",
                "chip_spoken": self._render("guiding_chip", name=contact.name) if "guiding_chip" in self.pack.lines else "",
            }})
            await self._struggle_update()
            await self._pulse("resume")
            await self._speak_line(self.step.lines.help, reason="resume")

    async def on_family_point(self, contact_id: str, element_id: object) -> None:
        """Move the ring to what the guiding family member tapped on THEIR view. Visual only: no step can complete."""
        async with self._lock:
            self._cause = "client"
            if self.guide is None or self.guide.id != contact_id or self.frozen or self.completed:
                raise ValueError("nobody is guiding Mom's screen right now")
            el = self.workflow.element(self.screen, element_id if isinstance(element_id, str) else None)
            if el is None:
                raise ValueError("that is not on Mom's screen")
            await self._pulse("family", target=el.id, extra={"by": {"id": self.guide.id, "name": self.guide.name}})

    # ------------------------------------------------------------------ approval gate (REVIEW P2)
    def _needs_gate(self) -> bool:
        """Before a risky step (OTP, PIN, money) of a task the CHILD sent, the child confirms it is genuine first.
        Without a sender (the operator's task picker) there is nobody to ask, so there is no gate."""
        return (self.step.high_risk and self.started_by is not None and self.guide is None
                and "gate_waiting" in self.pack.lines)

    async def _open_gate(self, *, first: bool = False) -> None:
        assert self.started_by is not None
        self.gate_pending = self.step.id
        self._cancel_window()
        name = self.started_by.name
        target = self._caption(self.step.lines.target) if self.step.lines.target in self.pack.lines else self.step.target
        await self._emit("gate", {"phase": "waiting", "contact": {"id": self.started_by.id, "name": name},
                                  "title": self._caption("gate_title", name=name),
                                  "body": self._caption("gate_waiting", name=name),
                                  "title_spoken": self._render("gate_title", name=name),
                                  "body_spoken": self._render("gate_waiting", name=name)})
        await self._emit("approval_requested", {
            "contact_id": self.started_by.id,
            "workflow": {"id": self.workflow.workflow_id, "name": self._caption(self.workflow.title_line)},
            "step": {"id": self.step.id, "index": self.step_index, "total": len(self.workflow.steps), "button": target},
        })
        if first:
            await self._speak_line("greeting", reason="greeting")
        await self._speak_line("gate_waiting", reason="gate", name=name)

    async def on_gate_answer(self, contact_id: str, ok: bool) -> None:
        async with self._lock:
            self._cause = "client"
            if not self.gate_pending or self.started_by is None or self.started_by.id != contact_id:
                raise ValueError("there is no approval waiting for this person")
            name = self.started_by.name
            self.gate_pending = None
            if ok:
                self.step_started_at = time.monotonic()
                await self._emit("gate", {"phase": "approved", "contact": {"id": self.started_by.id, "name": name}})
                await self._speak_line("gate_approved", reason="gate", name=name)
                await self._pulse("intro")
                await self._speak_line(self.step.lines.intro, reason="step_intro")
                return
            # The child says it is NOT genuine: stop here and keep her safe. The child already knows, so no calls.
            await self._emit("gate", {"phase": "declined", "contact": {"id": self.started_by.id, "name": name}})
            self.frozen = True
            self.freeze_phase = "declined"
            await self._emit("freeze", {"reason": "declined", "phase": "declined", "packet_id": None,
                                        "title": self._caption("freeze_title"),
                                        "body": self._caption("gate_declined", name=name),
                                        "title_spoken": self._render("freeze_title"),
                                        "body_spoken": self._render("gate_declined", name=name)})
            await self._speak_line("gate_declined", reason="freeze", name=name)

    # ------------------------------------------------------------------ explain this message (REVIEW P2)
    async def on_explain(self) -> None:
        """Read the message on Mom's screen to her, warn about scam signs, and send it to her child to check.
        Only speech and a simulated message to the child: nothing on her phone is touched."""
        async with self._lock:
            self._cause = "client"
            if self.waiting or self.frozen or self.gate_pending:
                raise ValueError("nothing to explain right now")
            screen = self.workflow.done_screen if self.completed else self.screen
            secrets = list(self.known_secrets) + [v for v in self.field_values.values() if v]
            text = self.redactor.redact(readable_text(screen), known_secrets=secrets)
            if not text:
                await self._speak_line("explain.nothing", reason="explain")
                return
            signals = find_signals(text, load_signals(self.settings.family_circle_path.parent / "scam_signals.json"))
            await self._speak_line("explain.start", reason="explain")
            summary, summary_en = await summarise(
                self.brain.groq, self.pack, text, self.relation_overrides.get("mother", "")
                or self.pack.relation_words.get("mother", ""), self.brain.timeout_s)
            if summary:
                await self._speak_text(self.redactor.redact(summary, known_secrets=secrets), reason="explain",
                                       needs_review=True,
                                       caption=self.redactor.redact(summary_en, known_secrets=secrets) if summary_en else None)
            for signal in signals:
                await self._speak_line(f"explain.signal.{signal}", reason="explain")
            if not signals:
                await self._speak_line("explain.no_signal", reason="explain")
            contacts = self.family.ordered(self.contact_order)
            child = self.started_by or next((c for c in contacts if c.role == "son"), contacts[0])
            await self._emit("message_forwarded", {
                "contact": {"id": child.id, "name": child.name, "role": child.role},
                "message": {"from": self.redactor.redact(screen.title, known_secrets=secrets), "text": text,
                            "signals": signals},
            })
            await self._speak_line("explain.sent", reason="explain", name=child.name)

