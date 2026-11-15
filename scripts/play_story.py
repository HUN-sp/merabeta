"""Play the whole Mom story from typed input, in mock mode, with no UI.

  python scripts/play_story.py                       # scripted story, Marwadi-Hindi pack
  python scripts/play_story.py --pack hindi          # same story, Hindi pack (no code change)
  python scripts/play_story.py --nobody-answers      # nobody picks up: packets reach all phones
  python scripts/play_story.py --interactive         # type commands yourself

Commands: say <text> | tap <element_id|none> | type <element_id> <value> | hesitate | resume | wait | quit
Never calls Gnani or Groq (LIVE_APIS is forced off).
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["LIVE_APIS"] = "false"

from app.brain import Brain  # noqa: E402
from app.config import Settings  # noqa: E402
from app.family import load_family_circle  # noqa: E402
from app.gnani import GnaniClient  # noqa: E402
from app.groq_client import GroqClient  # noqa: E402
from app.languages import load_all, validate_pack_for_workflows  # noqa: E402
from app.session import Session  # noqa: E402
from app.workflow import load_all_workflows  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass

HIDDEN_KEYS = {"type", "seq", "ts", "caused_by", "screen", "contacts", "strings", "workflow", "stt"}


def show(event: dict, verbose: bool) -> None:
    t = event["type"]
    n = f"{event['seq']:>3}"
    if t == "speak":
        who = "MOM" if event["audience"] == "mom" else f"-> {event['audience']}"
        print(f"{n}  SPEAK [{who}] {event['text']}")
    elif t == "screen_changed":
        s = event["screen"]
        print(f"{n}  SCREEN  {s['title']}  ({', '.join(e['id'] for e in s['elements'])})")
    elif t == "step_started":
        risk = "  [HIGH RISK]" if event["high_risk"] else ""
        print(f"{n}  STEP    {event['index'] + 1}/{event['total']} {event['step_id']}{risk}")
    elif t == "pointer_pulse":
        print(f"{n}  POINTER ring on {event['target_element_id']} size={event['size']} ({event['reason']})")
    elif t == "tap_result":
        if event["ignored"]:
            verdict = "ignored (" + event["reason"] + ")"
        elif event["correct"]:
            verdict = "correct"
        else:
            verdict = "ok, harmless" if event.get("neutral") else "WRONG"
        print(f"{n}  TAP     {event['element_id']} -> {verdict}")
    elif t == "struggle_update":
        print(f"{n}  STRUGGLE score={event['struggle_score']} (wrong={event['wrong_tap_count']}, "
              f"repeat={event['repeat_query_count']}, distress={event['distress_detected']})")
    elif t == "transcript":
        print(f"{n}  HEARD   {event['text']}")
    elif t == "freeze":
        print(f"{n}  FREEZE  [{event['reason']}] {event['title']} - {event['body']}")
    elif t == "call_started":
        c = event["contact"]
        print(f"{n}  CALL    #{c['priority']} {c['name']} {c['number']} ringing...")
    elif t == "call_no_answer":
        print(f"{n}  CALL    {event['contact']['name']}: no answer")
    elif t == "whatsapp_sent":
        print(f"{n}  WHATSAPP packet sent to {event['contact']['name']}:")
        for line in event["packet"]["text"].splitlines():
            print(f"            | {line}")
    elif t == "call_connected":
        print(f"{n}  CALL    {event['contact']['name']} CONNECTED")
    elif t in ("intent_detected", "session_ready", "escalation_started", "pong") and not verbose:
        return
    else:
        extra = {k: v for k, v in event.items() if k not in HIDDEN_KEYS}
        print(f"{n}  {t.upper():<9} {extra if extra else ''}")


async def run(args: argparse.Namespace) -> int:
    settings = replace(Settings.from_env(), live_apis=False, escalate_after_s=0.0, ring_seconds_scale=1.0 if args.realtime else 0.0,
                       conversation_log=False)  # a scripted story is not a real conversation
    packs = load_all(settings.languages_dir)
    workflows = load_all_workflows(settings.workflows_dir)
    for p in packs.values():
        for w in workflows.values():
            validate_pack_for_workflows(p, w.required_line_ids())
    family = load_family_circle(settings.family_circle_path)
    gnani, groq = GnaniClient(settings), GroqClient(settings)
    session = Session(
        packs=packs, workflows=workflows, family=family, brain=Brain(groq), gnani=gnani, settings=settings,
        sink=lambda e: show(e, args.verbose), pack_id=args.pack,
    )
    if args.nobody_answers:
        session.telephony.answer_overrides.update({c.id: False for c in family.contacts})
    print(f"=== MeraBeta story | pack={args.pack} | mock mode (no Gnani, no Groq) ===")
    await session.start()

    if args.interactive:
        print("type commands: say/tap/type/hesitate/resume/wait/quit")
        lines = iter(lambda: sys.stdin.readline(), "")
    else:
        story = Path(args.story or ROOT / "scripts" / "stories" / f"mom_story.{args.pack}.txt")
        lines = iter(story.read_text(encoding="utf-8").splitlines())

    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        cmd, _, rest = line.partition(" ")
        print(f"\n>>> {line}")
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
            if args.nobody_answers:
                print("(nobody answered: the screen stays safely frozen, so the story stops here)")
                break
            await session.handle({"type": "resume"})
        elif cmd == "wait":
            await session.wait_escalation()
        elif cmd == "quit":
            break
        else:
            print(f"unknown command {cmd!r}")
    await session.wait_escalation()
    await session.close_tasks()
    await gnani.aclose()
    await groq.aclose()

    print(f"\n=== finished: workflow completed={session.completed}, screen frozen={session.frozen}, "
          f"events={len(session.events)} ===")
    if args.nobody_answers:
        return 0 if (session.frozen and session.freeze_phase == "informed") else 1
    return 0 if session.completed else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pack", default="marwadi-hindi")
    ap.add_argument("--story", help="story file (default: scripts/stories/mom_story.<pack>.txt)")
    ap.add_argument("--interactive", action="store_true")
    ap.add_argument("--nobody-answers", action="store_true")
    ap.add_argument("--realtime", action="store_true", help="really wait the ring seconds")
    ap.add_argument("--verbose", action="store_true")
    return asyncio.run(run(ap.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
