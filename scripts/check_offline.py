"""Offline demo self-check: does the whole story run with the network OFF, from cached audio?

  python scripts/check_offline.py             # uses a temporary data folder and mock-generated audio
  python scripts/check_offline.py --data-dir data   # checks YOUR real cache (run prewarm_cache.py --live first)

It blocks every non-loopback socket and DNS lookup inside this process, starts the app with OFFLINE_DEMO=true,
plays the Marwadi story and the Hindi story over the real WebSocket, and fetches the audio of every line the
helper speaks. Exit code 0 = the demo would work with Wi-Fi switched off. It never calls Gnani or Groq.
"""
from __future__ import annotations

import argparse
import asyncio
import socket
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app import prewarm  # noqa: E402
from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass


def block_network() -> None:
    real_connect = socket.socket.connect

    def guarded(self, address):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise OSError(f"NETWORK BLOCKED by check_offline.py: {host}")
        return real_connect(self, address)

    def no_dns(*_a, **_k):
        raise OSError("DNS BLOCKED by check_offline.py")

    socket.socket.connect = guarded  # type: ignore[assignment]
    socket.getaddrinfo = no_dns  # type: ignore[assignment]


def play(ws, story: Path) -> list[dict]:
    seen: list[dict] = []

    def until(kind: str) -> dict:
        for _ in range(500):
            msg = ws.receive_json()
            seen.append(msg)
            if msg["type"] == kind:
                return msg
        raise RuntimeError(f"never received {kind}")

    until("speak")
    for cmd, rest in prewarm.parse_story(story.read_text(encoding="utf-8")):
        if cmd == "say":
            ws.send_json({"type": "utterance", "text": rest})
        elif cmd == "tap":
            ws.send_json({"type": "tap", "element_id": None if rest in ("", "none") else rest})
        elif cmd == "type":
            el, _, value = rest.partition(" ")
            ws.send_json({"type": "input", "element_id": el, "value": value})
        elif cmd == "wait":
            until("escalation_finished")
        elif cmd == "resume":
            ws.send_json({"type": "resume"})
            until("unfreeze")
    until("workflow_completed")
    return seen


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", type=Path, help="use this data folder (default: a temporary one with mock audio)")
    args = ap.parse_args()

    temp = None if args.data_dir else tempfile.TemporaryDirectory()
    data_dir = args.data_dir or Path(temp.name)  # type: ignore[union-attr]
    base = Settings.from_env()
    settings = replace(base, live_apis=False, offline_demo=True, ring_seconds_scale=0.0, escalate_after_s=0.0, data_dir=data_dir,
                       conversation_log=False)
    block_network()

    app = create_app(settings)
    gnani = app.state.gnani
    texts = asyncio.run(prewarm.collect_texts(settings))
    if not args.data_dir:
        prewarm.write_mock(gnani, texts)
    cached, missing = prewarm.plan(gnani, texts)
    print(f"offline self-check | data folder: {data_dir}")
    print(f"spoken lines: {len(texts)} | cached: {len(cached)} | missing: {len(missing)}")
    problems = [f"{len(missing)} lines are not cached (they would play as a beep)"] if missing else []

    stories_dir = ROOT / "scripts" / "stories"
    with TestClient(app) as client:
        health = client.get("/api/health").json()
        if not health.get("offline_demo"):
            problems.append("backend does not report offline_demo")
        for pack_id in ("marwadi-hindi", "hindi"):
            story = stories_dir / f"mom_story.{pack_id}.txt"
            with client.websocket_connect(f"/ws/session?pack={pack_id}") as ws:
                seen = play(ws, story)
            done = any(m["type"] == "workflow_completed" for m in seen)
            lines = [m for m in seen if m["type"] == "speak"]
            bad = [m["text"][:30] for m in lines if client.get(m["audio_url"]).status_code != 200]
            print(f"  {pack_id}: story completed={done}, spoken lines={len(lines)}, audio failures={len(bad)}")
            if not done:
                problems.append(f"{pack_id}: the story did not complete")
            if bad:
                problems.append(f"{pack_id}: audio failed for {bad[:3]}")
        if gnani._http is not None or app.state.groq._http is not None:
            problems.append("an HTTP client was created (network use was attempted)")
    if temp:
        temp.cleanup()
    if problems:
        print("OFFLINE CHECK FAILED:")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("OFFLINE CHECK PASSED: the whole demo runs with the network off, from cached audio.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
