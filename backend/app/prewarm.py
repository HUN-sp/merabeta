"""Fill the audio cache so the whole demo can run with the network OFF (offline demo mode).

Collects every line the helper can speak:
  1. every pack line without placeholders the backend fills in (relation words are filled from the pack)
  2. every line spoken while playing the scripted stories in scripts/stories (these include the lines with
     names, buttons and the family briefing)
and then either
  mock : writes generated beeps into data/audio_cache_mock (never the real cache), or
  live : synthesises the real voice through GnaniClient (spends credits; counted by the live-call guard).
Lines already cached cost nothing.
"""
from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

from .brain import Brain
from .config import Settings
from .family import load_family_circle
from .gnani import GnaniClient
from .groq_client import GroqClient
from .languages import LanguagePack, load_all
from .mock import make_wav
from .session import Session
from .workflow import load_all_workflows

_SPEAKABLE_PREFIXES_SKIPPED = ("ui.", "family.", "packet.")
_PLACEHOLDER = re.compile(r"\{[a-z_]+\}")


def static_lines(pack: LanguagePack) -> list[str]:
    """Rendered text of every speakable line that needs no values from the running session."""
    out = []
    for line_id in pack.lines:
        if line_id.startswith(_SPEAKABLE_PREFIXES_SKIPPED):
            continue
        text = pack.render(line_id)
        if not _PLACEHOLDER.search(text):
            out.append(text)
    return out


def parse_story(text: str) -> list[tuple[str, str]]:
    commands = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        cmd, _, rest = line.partition(" ")
        commands.append((cmd, rest))
    return commands


async def story_texts(settings: Settings, pack_id: str, story_file: Path, *, nobody_answers: bool = False) -> list[str]:
    """Play a story file in mock mode (no network) and return every line spoken, in order."""
    mock_settings = replace(settings, live_apis=False, offline_demo=False, ring_seconds_scale=0.0,
                            conversation_log=False)  # a scripted story is not a real conversation
    packs = load_all(settings.languages_dir)
    workflows = load_all_workflows(settings.workflows_dir)
    family = load_family_circle(settings.family_circle_path)
    spoken: list[str] = []

    def sink(event: dict) -> None:
        if event["type"] == "speak":
            spoken.append(event["text"])

    session = Session(
        packs=packs, workflows=workflows, family=family, brain=Brain(GroqClient(mock_settings)),
        gnani=GnaniClient(mock_settings), settings=mock_settings, sink=sink, pack_id=pack_id,
    )
    if nobody_answers:
        session.telephony.answer_overrides.update({c.id: False for c in family.contacts})  # type: ignore[attr-defined]
    await session.start()
    for cmd, rest in parse_story(story_file.read_text(encoding="utf-8")):
        if cmd == "say":
            await session.handle({"type": "utterance", "text": rest})
        elif cmd == "tap":
            await session.handle({"type": "tap", "element_id": None if rest in ("", "none") else rest})
        elif cmd == "type":
            el, _, value = rest.partition(" ")
            await session.handle({"type": "input", "element_id": el, "value": value})
        elif cmd == "hesitate":
            await session.handle({"type": "hesitate", "seconds": 20})
        elif cmd == "resume":
            if nobody_answers:
                break
            await session.handle({"type": "resume"})
        elif cmd == "wait":
            await session.wait_escalation()
    await session.wait_escalation()
    await session.close_tasks()
    return spoken


def named_lines(settings: Settings, pack: LanguagePack) -> list[str]:
    """Lines with a family member's name or a task in them, for EVERY contact and task (the stories reach only some):
    who is calling next, who is on the phone, and the child's greeting when they send a task (REVIEW P1 #5/#8)."""
    family = load_family_circle(settings.family_circle_path)
    workflows = load_all_workflows(settings.workflows_dir)
    out = []
    for c in family.contacts:
        for line_id in ("calling_next", "family_connected", "gate_waiting", "gate_approved", "gate_declined", "explain.sent"):
            if line_id in pack.lines:
                out.append(pack.render(line_id, name=c.name))
        if "greeting_child_sent" in pack.lines:
            for w in workflows.values():
                if w.title_line in pack.lines:
                    out.append(pack.render("greeting_child_sent", name=c.name, task=pack.render(w.title_line)))
    return out


async def collect_texts(settings: Settings, pack_ids: list[str] | None = None) -> list[str]:
    """Every distinct line to cache, in a stable order."""
    packs = load_all(settings.languages_dir)
    stories_dir = settings.family_circle_path.parents[1] / "scripts" / "stories"
    seen: dict[str, None] = {}
    for pack_id in pack_ids or list(packs):
        for text in static_lines(packs[pack_id]):
            seen.setdefault(text)
        for text in named_lines(settings, packs[pack_id]):
            seen.setdefault(text)
        story = stories_dir / f"mom_story.{pack_id}.txt"
        if story.is_file():
            for nobody in (False, True):
                for text in await story_texts(settings, pack_id, story, nobody_answers=nobody):
                    seen.setdefault(text)
    return list(seen)


def plan(gnani: GnaniClient, texts: list[str]) -> tuple[list[str], list[str]]:
    """(already cached, still missing)."""
    cached = [t for t in texts if gnani.is_cached(t)]
    missing = [t for t in texts if not gnani.is_cached(t)]
    return cached, missing


def write_mock(gnani: GnaniClient, texts: list[str]) -> int:
    """Write generated beeps (clearly not real speech) to the mock cache. Returns how many were written."""
    written = 0
    for text in texts:
        key = gnani.speech_cache_key(text)
        if gnani.cache.get(key) is None and gnani.mock_cache.get(key) is None:
            gnani.mock_cache.put(key, make_wav(text, 16000))
            written += 1
    return written


async def synthesize_live(gnani: GnaniClient, texts: list[str]) -> tuple[int, list[str]]:
    """Real synthesis (spends credits). Stops at the first failure. Returns (done, failures)."""
    done = 0
    for text in texts:
        try:
            await gnani.speak(text)
            done += 1
        except Exception as e:  # noqa: BLE001
            return done, [f"{type(e).__name__}: {text[:40]}"]
    return done, []
