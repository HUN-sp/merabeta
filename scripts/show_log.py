"""Print a conversation log as a readable chat.

  python scripts/show_log.py             latest session
  python scripts/show_log.py --list      all sessions, newest first
  python scripts/show_log.py FILE        a specific .jsonl file
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parents[1] / "data" / "conversation_logs"


def render(row: dict) -> str | None:
    t = row.get("type")
    if t == "transcript":
        return f"MOM ({row.get('source')}): {row.get('text')}"
    if t == "speak":
        who = "HELPER" if row.get("audience", "mom") == "mom" else f"HELPER->{row.get('audience')}"
        return f"{who}: {row.get('text')}\n          [{row.get('caption')}]"
    if t == "intent_detected":
        extra = " DISTRESS" if row.get("distress") else ""
        return f"  . understood: {row.get('intent')} via {row.get('source')}{extra}"
    if t == "tap_result":
        verdict = "ignored" if row.get("ignored") else ("CORRECT" if row.get("correct") else "wrong")
        return f"  . tap {row.get('element_id')!s}: {verdict}"
    if t == "step_started":
        return f"--- step {row.get('step_id')}{' (HIGH RISK)' if row.get('high_risk') else ''}"
    if t == "struggle_update":
        return (f"  . struggle {row.get('struggle_score')} (taps {row.get('wrong_tap_count')}, "
                f"repeats {row.get('repeat_query_count')}, distress {row.get('distress_detected')})")
    if t == "freeze":
        return f"*** FREEZE: {row.get('reason')}"
    if t in ("call_started", "call_no_answer", "call_connected", "whatsapp_sent"):
        return f"  > {t} {row.get('contact', '')}"
    if t == "escalation_finished":
        return f"*** escalation: {row.get('outcome')}"
    if t in ("unfreeze", "step_completed", "workflow_completed"):
        return f"  . {t}"
    if t == "error":
        return f"  ! error: {row.get('code')}"
    return None


def main(argv: list[str]) -> int:
    files = sorted(LOG_DIR.glob("*.jsonl"), reverse=True) if LOG_DIR.exists() else []
    if "--list" in argv:
        for f in files:
            print(f"{f.name}  ({sum(1 for _ in f.open(encoding='utf-8'))} events)")
        return 0
    args = [a for a in argv if not a.startswith("--")]
    path = Path(args[0]) if args else (files[0] if files else None)
    if path is None or not path.exists():
        print(f"No conversation logs yet in {LOG_DIR}")
        return 1
    print(f"# {path.name}")
    for line in path.open(encoding="utf-8"):
        try:
            text = render(json.loads(line))
        except ValueError:
            continue
        if text:
            print(text)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv[1:]))
