"""Simulated Gnani and Groq failures, bad audio, voice fallback, and reconnecting without losing the story."""
import asyncio
import json
from dataclasses import replace

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import noise
from app.brain import Brain
from app.errors import GnaniAuthError, GnaniError
from app.family import load_family_circle
from app.gnani import GnaniClient
from app.groq_client import GroqClient
from app.main import create_app
from app.mock import make_wav
from app.session import Session
from app.sessions import SessionRegistry
from .conftest import FAKE_KEY, http_client
from .test_noise import wav_of
from .test_ws import recv_until

EMB = {"embedding": "abc", "shape": [1, 768], "dtype": "torch.bfloat16"}


def kinds(events):
    return [e["type"] for e in events]


# ================================================================== Gnani speech-to-text failures
async def no_sleep(_):
    pass


def stt_session(packs, workflows, family, live_settings, handler):
    settings = replace(live_settings, ring_seconds_scale=0.0, gnani_stt_timeout_s=0.5)
    gnani = GnaniClient(settings, http=http_client(handler), sleep=no_sleep)
    events = []
    session = Session(packs=packs, workflows=workflows, family=family, brain=Brain(GroqClient(replace(settings, live_apis=False))),
                      gnani=gnani, settings=settings, sink=events.append, pack_id="marwadi-hindi")
    return session, events


def timeout_handler(request):
    raise httpx.ReadTimeout("slow", request=request)


@pytest.mark.parametrize("handler", [
    timeout_handler,
    lambda r: httpx.Response(500, text="boom"),
    lambda r: httpx.Response(503),
    lambda r: httpx.Response(401),
    lambda r: httpx.Response(402),
    lambda r: httpx.Response(403),
    lambda r: httpx.Response(429),
    lambda r: httpx.Response(200, text="<html>not json</html>"),
    lambda r: (_ for _ in ()).throw(httpx.ConnectError("no route", request=r)),
], ids=["timeout", "500", "503", "401", "402", "403", "429-forever", "garbage-body", "network-down"])
async def test_stt_failure_is_calm_and_repeats_the_help_line(packs, workflows, family, live_settings, handler):
    session, events = stt_session(packs, workflows, family, live_settings, handler)
    await session.start()
    before = len(events)
    await session.handle_audio(make_wav("beta yo kaise kholu"))
    new = events[before:]
    assert [e["type"] for e in new][:1] == ["error"] and new[0]["code"] == "stt_failed"
    spoken = [e for e in new if e["type"] == "speak"]
    assert spoken and spoken[0]["reason"] == "stt_failed" and spoken[0]["line_id"] == session.step.lines.help
    assert not session.frozen and session.step_index == 0          # nothing advanced, nobody was alarmed
    assert "transcript" not in kinds(new)
    # and the session keeps working afterwards
    await session.handle({"type": "tap", "element_id": session.step.target})
    assert session.step_index == 1
    await session.close_tasks()


async def test_stt_that_hangs_is_cut_off_by_our_own_timeout(packs, workflows, family, live_settings):
    settings = replace(live_settings, ring_seconds_scale=0.0, gnani_stt_timeout_s=0.05)

    class HangingGnani:
        async def transcribe(self, *a, **k):
            await asyncio.sleep(30)

    events = []
    session = Session(packs=packs, workflows=workflows, family=family, brain=Brain(GroqClient(replace(settings, live_apis=False))),
                      gnani=HangingGnani(), settings=settings, sink=events.append)
    await session.start()
    await asyncio.wait_for(session.handle_audio(make_wav("x")), timeout=5)
    assert [e["code"] for e in events if e["type"] == "error"] == ["stt_failed"]


async def test_stt_that_hears_nothing_asks_again_instead_of_staying_silent(packs, workflows, family, live_settings):
    session, events = stt_session(packs, workflows, family, live_settings,
                                  lambda r: httpx.Response(200, json={"transcript": "   "}))
    await session.start()
    before = len(events)
    await session.handle_audio(make_wav("x"))
    new = events[before:]
    assert new[0]["code"] == "stt_empty" and any(e["type"] == "speak" for e in new)


async def test_a_bug_inside_stt_never_escapes(packs, workflows, family, live_settings):
    class BuggyGnani:
        async def transcribe(self, *a, **k):
            raise ZeroDivisionError("oops")

    events = []
    session = Session(packs=packs, workflows=workflows, family=family, brain=Brain(GroqClient(replace(live_settings, live_apis=False))),
                      gnani=BuggyGnani(), settings=live_settings, sink=events.append)
    await session.start()
    await session.handle_audio(make_wav("x"))
    assert [e["code"] for e in events if e["type"] == "error"] == ["stt_failed"] and events[-1]["type"] == "speak"


async def test_frozen_screen_stays_silent_on_audio_problems(make_session):
    h = await make_session()
    for _ in range(3):
        await h.tap("app_chat")
    assert h.session.frozen
    before = len(h.events)
    await h.session.handle_audio(b"")
    new = h.events[before:]
    assert [e["type"] for e in new] == ["error"]                 # told the UI, said nothing to Mom
    await h.session.wait_escalation()


# ================================================================== Groq failures
def groq_session(packs, workflows, family, live_settings, groq_handler):
    settings = replace(live_settings, ring_seconds_scale=0.0, groq_timeout_s=0.5)
    groq = GroqClient(settings, http=http_client(groq_handler, "https://api.groq.com/openai/v1"))
    events = []
    session = Session(packs=packs, workflows=workflows, family=family, brain=Brain(groq, timeout_s=1.0),
                      gnani=GnaniClient(replace(settings, live_apis=False)), settings=settings, sink=events.append)
    return session, events


GROQ_FAILURES = {
    "timeout": lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("slow", request=r)),
    "500": lambda r: httpx.Response(500, text="down"),
    "429": lambda r: httpx.Response(429, text="rate limited"),
    "401": lambda r: httpx.Response(401),
    "not-json-body": lambda r: httpx.Response(200, text="oops"),
    "content-not-json": lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "sorry, I can't"}}]}),
    "json-array": lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "[1,2]"}}]}),
    "no-choices": lambda r: httpx.Response(200, json={"choices": []}),
    "unknown-intent": lambda r: httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"intent": "TAKE_OVER"})}}]}),
    "network-down": lambda r: (_ for _ in ()).throw(httpx.ConnectError("no route", request=r)),
}


@pytest.mark.parametrize("name", list(GROQ_FAILURES))
async def test_groq_failure_still_helps_with_the_step_line(packs, workflows, family, live_settings, name):
    session, events = groq_session(packs, workflows, family, live_settings, GROQ_FAILURES[name])
    await session.start()
    before = len(events)
    await session.handle({"type": "utterance", "text": "kuch samajh nahi aaya bhai yeh kya hai"})
    new = events[before:]
    intent = next(e for e in new if e["type"] == "intent_detected")
    assert intent["source"] == "fallback"
    spoken = [e for e in new if e["type"] == "speak"]
    assert spoken and spoken[0]["line_id"] in (session.step.lines.help, session.step.lines.simple)
    assert not session.frozen and session.step_index == 0
    await session.close_tasks()


async def test_groq_that_hangs_is_cut_off(packs, workflows, family, live_settings):
    class SlowGroq:
        async def complete_json(self, *a):
            await asyncio.sleep(30)

    events = []
    settings = replace(live_settings, ring_seconds_scale=0.0)
    session = Session(packs=packs, workflows=workflows, family=family, brain=Brain(SlowGroq(), timeout_s=0.1),
                      gnani=GnaniClient(replace(settings, live_apis=False)), settings=settings, sink=events.append)
    await session.start()
    await asyncio.wait_for(session.handle({"type": "utterance", "text": "kya karu"}), timeout=5)
    assert any(e["type"] == "speak" and e["reason"] == "help" for e in events)


async def test_safety_keywords_work_even_when_groq_is_down(packs, workflows, family, live_settings):
    session, events = groq_session(packs, workflows, family, live_settings, GROQ_FAILURES["500"])
    await session.start()
    await session.handle({"type": "utterance", "text": "tu hi daba de"})
    assert [e for e in events if e["type"] == "speak"][-1]["line_id"] == "refusal"
    assert session.step_index == 0


# ================================================================== voice: cloned -> Timbre
def tts_client(live_settings, behaviours, clock=None):
    """behaviours: model -> callable(request) -> Response. Records the model of each request."""
    log = []

    def handler(request):
        model = json.loads(request.content)["model"]
        log.append(model)
        return behaviours[model](request)

    live_settings.data_dir.mkdir(parents=True, exist_ok=True)
    live_settings.embedding_path.write_text(json.dumps(EMB), encoding="utf-8")
    kw = {"clock": clock} if clock else {}
    return GnaniClient(live_settings, http=http_client(handler), sleep=no_sleep, **kw), log


ok = lambda r: httpx.Response(200, content=b"RIFFvoice")      # noqa: E731
boom = lambda r: httpx.Response(500, text="clone is down")     # noqa: E731


async def test_cloned_voice_failure_falls_back_to_timbre(live_settings):
    client, log = tts_client(live_settings, {"vachana-vc-v1": boom, "timbre-v2.5": ok})
    audio, voice = await client.speak("namaste")
    assert voice == "timbre" and audio == b"RIFFvoice" and log == ["vachana-vc-v1", "timbre-v2.5"]


@pytest.mark.parametrize("failure", [
    timeout_handler,
    lambda r: httpx.Response(400, text="bad embedding"),
    lambda r: httpx.Response(422),
    lambda r: httpx.Response(503),
])
async def test_each_clone_specific_failure_uses_timbre(live_settings, failure):
    client, _ = tts_client(live_settings, {"vachana-vc-v1": failure, "timbre-v2.5": ok})
    assert (await client.speak("hello"))[1] == "timbre"


async def test_clone_is_skipped_for_a_minute_after_failing_then_retried(live_settings):
    now = [1000.0]
    client, log = tts_client(live_settings, {"vachana-vc-v1": boom, "timbre-v2.5": ok}, clock=lambda: now[0])
    await client.speak("one")
    await client.speak("two")
    await client.speak("three")
    assert log == ["vachana-vc-v1", "timbre-v2.5", "timbre-v2.5", "timbre-v2.5"]   # only ONE slow attempt at the clone
    now[0] += 61
    await client.speak("four")
    assert log[-2:] == ["vachana-vc-v1", "timbre-v2.5"]


async def test_cloned_voice_is_used_when_it_works(live_settings):
    client, log = tts_client(live_settings, {"vachana-vc-v1": ok, "timbre-v2.5": boom})
    assert (await client.speak("hi"))[1] == "cloned" and log == ["vachana-vc-v1"]


@pytest.mark.parametrize("status", [401, 402, 403])
async def test_account_problems_do_not_trigger_a_pointless_fallback(live_settings, status):
    client, log = tts_client(live_settings, {"vachana-vc-v1": lambda r: httpx.Response(status), "timbre-v2.5": ok})
    with pytest.raises(GnaniError):
        await client.speak("hi")
    assert log == ["vachana-vc-v1"]


async def test_no_embedding_means_timbre_straight_away(live_settings):
    log = []

    def handler(request):
        log.append(json.loads(request.content)["model"])
        return httpx.Response(200, content=b"RIFFt")

    client = GnaniClient(live_settings, http=http_client(handler))
    assert (await client.speak("hi"))[1] == "timbre" and log == ["timbre-v2.5"]


def speech_url_from(client):
    with client.websocket_connect("/ws/session") as ws:
        speak, _ = recv_until(ws, "speak")
    return speak["audio_url"]


def live_app(live_settings, behaviours):
    app = create_app(replace(live_settings, ring_seconds_scale=0.0))
    gnani, log = tts_client(live_settings, behaviours)
    app.state.gnani = gnani
    return app, log


def test_speech_endpoint_serves_timbre_when_the_clone_fails(live_settings):
    app, log = live_app(live_settings, {"vachana-vc-v1": boom, "timbre-v2.5": ok})
    with TestClient(app) as c:
        r = c.get(speech_url_from(c))
        assert r.status_code == 200 and r.content == b"RIFFvoice" and r.headers["x-voice"] == "timbre"


def test_speech_endpoint_says_502_when_both_voices_fail_and_the_caption_still_works(live_settings):
    app, _ = live_app(live_settings, {"vachana-vc-v1": boom, "timbre-v2.5": boom})
    with TestClient(app) as c:
        assert c.get(speech_url_from(c)).status_code == 502
        with c.websocket_connect("/ws/session") as ws:       # the story itself is unaffected
            speak, _ = recv_until(ws, "speak")
            assert speak["text"]


# ================================================================== bad audio at the session level
class SpyGnani(GnaniClient):
    def __init__(self, settings):
        super().__init__(settings)
        self.received: list[bytes] = []

    async def transcribe(self, audio, *a, **k):
        self.received.append(audio)
        return await super().transcribe(audio, *a, **k)


async def audio_session(packs, workflows, family, mock_settings):
    settings = replace(mock_settings, ring_seconds_scale=0.0)
    gnani = SpyGnani(settings)
    events = []
    session = Session(packs=packs, workflows=workflows, family=family, brain=Brain(GroqClient(settings)), gnani=gnani,
                      settings=settings, sink=events.append)
    await session.start()
    return session, gnani, events


@pytest.mark.parametrize("data,code", [
    (b"", "audio_empty"),
    (b"RIFF" + b"\0" * 30, "audio_empty"),
    (wav_of(1.0, amp=0.0), "audio_empty"),
    (b"definitely not a wav file" * 50, "audio_invalid"),
])
async def test_unusable_audio_never_reaches_speech_to_text(packs, workflows, family, mock_settings, data, code):
    session, gnani, events = await audio_session(packs, workflows, family, mock_settings)
    before = len(events)
    await session.handle_audio(data)
    new = events[before:]
    assert gnani.received == []                                     # no call, no credits
    assert new[0]["type"] == "error" and new[0]["code"] == code
    assert any(e["type"] == "speak" and e["reason"] == "stt_failed" for e in new)
    assert session.step_index == 0 and not session.frozen


async def test_recording_over_30_seconds_is_cut_to_30_and_still_understood(packs, workflows, family, mock_settings):
    session, gnani, events = await audio_session(packs, workflows, family, mock_settings)
    await session.handle_audio(wav_of(45.0, rate=8000))
    sent, rate = noise.read_wav(gnani.received[0])
    assert len(sent) / rate == pytest.approx(30.0)
    assert any(e["type"] == "error" and e["code"] == "audio_trimmed" for e in events)
    assert any(e["type"] == "transcript" for e in events)           # it was still transcribed


async def test_oversized_upload_is_refused(packs, workflows, family, mock_settings):
    session, gnani, events = await audio_session(packs, workflows, family, replace(mock_settings, max_audio_bytes=2000))
    await session.handle_audio(wav_of(2.0))
    assert gnani.received == [] and [e["code"] for e in events if e["type"] == "error"] == ["audio_too_large"]


async def test_cleanup_is_off_by_default_and_only_runs_when_switched_on(packs, workflows, family, mock_settings, monkeypatch):
    from app import session as session_module

    calls = []
    monkeypatch.setattr(session_module, "clean_wav", lambda data: (calls.append(1), data)[1])
    assert mock_settings.audio_cleanup is False
    session, gnani, _ = await audio_session(packs, workflows, family, mock_settings)
    await session.handle_audio(wav_of(1.0))
    assert calls == []
    session, gnani, _ = await audio_session(packs, workflows, family, replace(mock_settings, audio_cleanup=True))
    await session.handle_audio(wav_of(1.0))
    assert calls == [1] and len(gnani.received) == 1


async def test_a_broken_cleanup_never_blocks_the_recording(packs, workflows, family, mock_settings, monkeypatch):
    from app import session as session_module

    def explode(data):
        raise ValueError("filter bug")

    monkeypatch.setattr(session_module, "clean_wav", explode)
    session, gnani, events = await audio_session(packs, workflows, family, replace(mock_settings, audio_cleanup=True))
    original = wav_of(1.0)
    await session.handle_audio(original)
    assert gnani.received == [original] and any(e["type"] == "transcript" for e in events)


# ================================================================== WebSocket: bad messages and reconnecting
@pytest.fixture
def client(fast_settings):
    with TestClient(create_app(fast_settings)) as c:
        yield c


def test_binary_garbage_over_the_socket_is_an_error_not_a_crash(client):
    with client.websocket_connect("/ws/session") as ws:
        recv_until(ws, "speak")
        for junk in (b"", b"\x00" * 10, b"junk" * 100):
            ws.send_bytes(junk)
            assert recv_until(ws, "error")[0]["code"] in ("audio_empty", "audio_invalid")
            recv_until(ws, "speak")
        ws.send_json({"type": "ping"})
        recv_until(ws, "pong")


def test_a_bug_while_handling_one_message_does_not_end_the_session(client, monkeypatch):
    async def broken(self, element_id):
        raise RuntimeError("bug")

    with client.websocket_connect("/ws/session") as ws:
        recv_until(ws, "speak")
        monkeypatch.setattr(Session, "on_tap", broken)
        ws.send_json({"type": "tap", "element_id": "app_messages"})
        assert recv_until(ws, "error")[0]["code"] == "internal"
        ws.send_json({"type": "ping"})
        recv_until(ws, "pong")


def open_session(client, query=""):
    ws_cm = client.websocket_connect("/ws/session" + query)
    ws = ws_cm.__enter__()
    return ws_cm, ws


def test_reconnect_keeps_the_story_where_it_was(client):
    with client.websocket_connect("/ws/session?pack=marwadi-hindi") as ws:
        ready, _ = recv_until(ws, "session_ready")
        assert ready["resumed"] is False
        sid = ready["session_id"]
        recv_until(ws, "speak")
        ws.send_json({"type": "tap", "element_id": "app_messages"})
        recv_until(ws, "step_started")                       # now on step 2
        recv_until(ws, "speak")
    with client.websocket_connect(f"/ws/session?session={sid}") as ws:
        again, seen = recv_until(ws, "pointer_pulse")
        types = kinds(seen)
        assert types[0] == "session_ready" and seen[0]["resumed"] is True and seen[0]["session_id"] == sid
        assert "screen_changed" in types and "step_started" in types and "struggle_update" in types
        step = next(m for m in seen if m["type"] == "step_started")
        screen = next(m for m in seen if m["type"] == "screen_changed")
        assert step["index"] == 1 and screen["screen"]["id"] == "messages_list"
        assert all(m.get("replayed") for m in seen[1:]) and all(m["caused_by"] == "reconnect" for m in seen)
        assert [m["seq"] for m in seen] == sorted(m["seq"] for m in seen)
        # no speech is replayed, and the story simply carries on from step 2
        ws.send_json({"type": "tap", "element_id": "thread_college"})
        done, later = recv_until(ws, "step_completed")
        assert done["step_id"] == "open_sms" and done["caused_by"] == "tap"
        assert "speak" not in [m["type"] for m in seen]


def test_reconnect_during_a_freeze_restores_the_overlay_and_the_family_phones(client):
    with client.websocket_connect("/ws/session?pack=hindi") as ws:
        ready, _ = recv_until(ws, "session_ready")
        sid = ready["session_id"]
        recv_until(ws, "speak")
        for _ in range(3):
            ws.send_json({"type": "tap", "element_id": "app_chat"})
        recv_until(ws, "escalation_finished")
    with client.websocket_connect(f"/ws/session?session={sid}") as ws:
        _, seen = recv_until(ws, "freeze_update")
        by_type = kinds(seen)
        assert by_type.count("freeze") == 1 and "whatsapp_sent" in by_type and "call_connected" in by_type
        order = [(m["type"], m["contact"]["id"]) for m in seen if m["type"] in ("call_started", "whatsapp_sent", "call_connected")]
        assert order == [("call_started", "vinay"), ("whatsapp_sent", "vinay"), ("call_started", "neha"), ("call_connected", "neha")]
        ws.send_json({"type": "tap", "element_id": "app_messages"})     # still frozen: ignored
        assert recv_until(ws, "tap_result")[0]["ignored"] is True
        ws.send_json({"type": "resume"})
        recv_until(ws, "unfreeze")


def test_reconnect_after_the_story_finished_shows_the_done_screen(client):
    with client.websocket_connect("/ws/session?pack=hindi") as ws:
        ready, _ = recv_until(ws, "session_ready")
        sid = ready["session_id"]
        recv_until(ws, "speak")
        for target in ["app_messages", "thread_college", "link_approval", "btn_approve"]:
            ws.send_json({"type": "tap", "element_id": target})
        ws.send_json({"type": "input", "element_id": "otp_field", "value": "482916"})
        ws.send_json({"type": "tap", "element_id": "btn_verify"})
        recv_until(ws, "workflow_completed")
    with client.websocket_connect(f"/ws/session?session={sid}") as ws:
        _, seen = recv_until(ws, "workflow_completed")
        screens = [m["screen"]["id"] for m in seen if m["type"] == "screen_changed"]
        assert screens == ["done"] and "482916" not in json.dumps(seen)


def test_unknown_or_expired_session_id_starts_a_fresh_story(client):
    with client.websocket_connect("/ws/session?session=doesnotexist") as ws:
        ready, _ = recv_until(ws, "session_ready")
        assert ready["resumed"] is False
        recv_until(ws, "speak")


def test_a_second_connection_takes_the_session_over(client):
    with client.websocket_connect("/ws/session") as first:
        ready, _ = recv_until(first, "session_ready")
        recv_until(first, "speak")
        with client.websocket_connect(f"/ws/session?session={ready['session_id']}") as second:
            assert recv_until(second, "session_ready")[0]["resumed"] is True
            second.send_json({"type": "ping"})
            recv_until(second, "pong")
    # leaving the old socket must not have closed the session that the new socket now owns
    with client.websocket_connect(f"/ws/session?session={ready['session_id']}") as third:
        assert recv_until(third, "session_ready")[0]["resumed"] is True


async def test_sessions_expire_after_the_grace_period(packs, workflows, family, fast_settings):
    registry = SessionRegistry(grace_s=0.05)
    session = Session(packs=packs, workflows=workflows, family=family, brain=Brain(GroqClient(fast_settings)),
                      gnani=GnaniClient(fast_settings), settings=fast_settings, sink=lambda e: None)
    registry.add(session)
    registry.attach(session, "a")
    registry.detach(session, "a")
    assert registry.get(session.session_id) is session
    await asyncio.sleep(0.2)
    assert registry.get(session.session_id) is None
    # re-attaching in time cancels the expiry
    keep = Session(packs=packs, workflows=workflows, family=family, brain=Brain(GroqClient(fast_settings)),
                   gnani=GnaniClient(fast_settings), settings=fast_settings, sink=lambda e: None)
    registry.add(keep)
    registry.attach(keep, "a")
    registry.detach(keep, "a")
    registry.attach(keep, "b")
    await asyncio.sleep(0.2)
    assert registry.get(keep.session_id) is keep
    await registry.close_all()


async def test_replayed_events_are_not_stored_and_cannot_progress_anything(make_session):
    h = await make_session()
    await h.tap(h.session.step.target)
    stored = len(h.events)
    sent = []
    h.session.sink = sent.append
    await h.session.resume_after_reconnect()
    assert len(h.events) == stored                                # the zero-agency event log is untouched
    assert not [e for e in sent if e["type"] in ("step_completed", "tap_result", "speak")]
    assert h.session.step_index == 1
