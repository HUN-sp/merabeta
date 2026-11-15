"""The real WebSocket + HTTP surface, in mock mode, exactly as the phone UI will use it."""
import subprocess
import sys
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.config import PROJECT_ROOT
from app.main import create_app


@pytest.fixture
def client(fast_settings):
    with TestClient(create_app(fast_settings)) as c:
        yield c


def recv_until(ws, type_, limit=200):
    seen = []
    for _ in range(limit):
        msg = ws.receive_json()
        seen.append(msg)
        if msg["type"] == type_:
            return msg, seen
    raise AssertionError(f"never received {type_}; got {[m['type'] for m in seen]}")


def test_session_start_event_order(client):
    with client.websocket_connect("/ws/session?pack=marwadi-hindi") as ws:
        _, seen = recv_until(ws, "speak")
        types = [m["type"] for m in seen]
        assert types[:5] == ["session_ready", "screen_changed", "step_started", "struggle_update", "pointer_pulse"]
        ready = seen[0]
        assert ready["pack_id"] == "marwadi-hindi" and ready["live_apis"] is False
        assert ready["workflow"]["id"] == "parent_leave_approval" and len(ready["workflow"]["steps"]) == 5
        assert "ui.hold_to_talk" in ready["strings"] and "family.briefing" not in ready["strings"]
        assert [c["priority"] for c in ready["contacts"]] == [1, 2, 3, 4, 5]
        assert [m["seq"] for m in seen] == sorted(m["seq"] for m in seen)


def test_full_story_over_websocket_with_freeze_and_family_order(client):
    with client.websocket_connect("/ws/session?pack=hindi") as ws:
        recv_until(ws, "speak")
        for _ in range(3):
            ws.send_json({"type": "tap", "element_id": "app_chat"})
        recv_until(ws, "freeze")
        _, seen = recv_until(ws, "escalation_finished")
        order = [(m["type"], m["contact"]["id"]) for m in seen if m["type"] in ("call_started", "whatsapp_sent", "call_connected")]
        assert order == [("call_started", "vinay"), ("whatsapp_sent", "vinay"), ("call_started", "neha"), ("call_connected", "neha")]
        ws.send_json({"type": "resume"})
        recv_until(ws, "unfreeze")
        # finish the story using the correct targets
        for target in ["app_messages", "thread_college", "link_approval", "btn_approve"]:
            ws.send_json({"type": "tap", "element_id": target})
        ws.send_json({"type": "input", "element_id": "otp_field", "value": "482916"})
        ws.send_json({"type": "tap", "element_id": "btn_verify"})
        done, seen = recv_until(ws, "workflow_completed")
        assert done["caused_by"] == "tap"


def test_bad_messages_get_an_error_not_a_crash(client):
    with client.websocket_connect("/ws/session") as ws:
        recv_until(ws, "speak")
        ws.send_text("not json")
        assert recv_until(ws, "error")[0]["code"] == "bad_json"
        ws.send_json({"type": "make_it_so"})
        assert recv_until(ws, "error")[0]["code"] == "unknown_message"
        ws.send_json({"type": "input", "element_id": "app_messages", "value": "x"})
        assert recv_until(ws, "error")[0]["code"] == "bad_input_target"
        ws.send_json({"type": "ping"})
        assert recv_until(ws, "pong")[0]["type"] == "pong"
        ws.send_json({"type": "configure", "pack_id": "klingon"})
        assert recv_until(ws, "error")[0]["code"] == "bad_request"


def test_unknown_pack_in_url_is_rejected_cleanly(client):
    with client.websocket_connect("/ws/session?pack=klingon") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error" and msg["code"] == "bad_request"


def test_audio_frame_goes_through_stt_then_the_brain(client):
    from app.mock import make_wav

    with client.websocket_connect("/ws/session") as ws:
        recv_until(ws, "speak")
        ws.send_bytes(make_wav("hello"))
        heard, _ = recv_until(ws, "transcript")
        assert heard["source"] == "voice" and heard["text"]  # scripted mock STT text
        recv_until(ws, "intent_detected")


def test_speech_urls_serve_wav_audio(client):
    with client.websocket_connect("/ws/session") as ws:
        speak, _ = recv_until(ws, "speak")
    r = client.get(speak["audio_url"])
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content[:4] == b"RIFF"
    assert client.get("/api/speech/doesnotexist").status_code == 404


def test_speech_endpoint_goes_through_the_one_tts_lock(fast_settings):
    """The endpoint must call GnaniClient (which owns the lock + cache), never Gnani directly."""
    import inspect

    from app import main
    from app.gnani import GnaniClient

    src = inspect.getsource(main)
    assert "gnani.speak(" in src and "api.vachana.ai" not in src
    speak_src = inspect.getsource(GnaniClient.speak)
    assert "synthesize_cloned" in speak_src and "synthesize_timbre" in speak_src


def test_cli_plays_the_whole_story_in_mock_mode():
    script = PROJECT_ROOT / "scripts" / "play_story.py"
    for args, code in (([], 0), (["--pack", "hindi"], 0), (["--nobody-answers"], 0)):
        out = subprocess.run(
            [sys.executable, str(script), *args], capture_output=True, text=True, encoding="utf-8",
            env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"}, timeout=60,
        )
        assert out.returncode == code, out.stdout[-2000:] + out.stderr[-2000:]
        assert "mock mode" in out.stdout
        # the typed command echo shows the demo code, but nothing the system reports back may
        leaks = [ln for ln in out.stdout.splitlines() if "482916" in ln and not ln.startswith(">>>")]
        assert not leaks, leaks
    full = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60).stdout
    assert "workflow completed=True" in full and "WHATSAPP packet sent to Vinay" in full
    assert full.index("WHATSAPP packet sent to Vinay") < full.index("#2 Neha Didi")
