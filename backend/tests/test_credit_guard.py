"""Live-call counter: counts real calls only, enforces a limit BEFORE sending, warns before the limit."""
import json
import logging
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.credit_guard import CreditGuard
from app.errors import GroqError, LiveCallLimitError
from app.gnani import GnaniClient
from app.groq_client import GroqClient
from app.main import create_app
from app.mock import make_wav
from .conftest import http_client

EMB = {"embedding": "abc", "shape": [1, 768], "dtype": "torch.bfloat16"}


def test_counts_persist_and_are_shared_between_guard_objects(tmp_path):
    path = tmp_path / "usage.json"
    a, b = CreditGuard(path, limit=10), CreditGuard(path, limit=10)
    a.count("gnani_stt")
    b.count("groq", 2)
    assert a.used == b.used == 3
    assert a.status()["by_kind"] == {"gnani_stt": 1, "groq": 2}


def test_limit_raises_before_the_call_is_counted(tmp_path):
    g = CreditGuard(tmp_path / "u.json", limit=2)
    g.count("gnani_stt")
    g.count("gnani_stt")
    with pytest.raises(LiveCallLimitError):
        g.count("gnani_stt")
    assert g.used == 2 and g.status()["reached"] and g.remaining() == 0
    assert not g.can_afford(1) and CreditGuard(tmp_path / "u2.json", limit=None).can_afford(10**9)


def test_warning_appears_before_the_limit(tmp_path, caplog):
    g = CreditGuard(tmp_path / "u.json", limit=10, warn_fraction=0.8)
    with caplog.at_level(logging.WARNING, logger="merabeta.credit_guard"):
        for _ in range(7):
            g.count("gnani_stt")
        assert not g.status()["warning"] and not caplog.records
        g.count("gnani_stt")                       # 8 of 10 = 80%
        assert g.status()["warning"] and not g.status()["reached"]
        assert any("close to the limit" in r.message for r in caplog.records)
        g.count("gnani_stt")
        assert len([r for r in caplog.records if "close to the limit" in r.message]) == 1   # said once
    assert g.warn_at == 8


def test_reset_and_damaged_file(tmp_path):
    path = tmp_path / "u.json"
    path.write_text("{not json", encoding="utf-8")
    g = CreditGuard(path, limit=5)
    assert g.used == 0
    g.count("groq")
    g.reset()
    assert g.used == 0


async def test_every_live_gnani_call_is_counted_and_stops_at_the_limit(live_settings):
    live_settings = replace(live_settings, live_call_limit=3)
    seen = []

    def handler(request):
        seen.append(request.url.path)
        if request.url.path == "/stt/v3":
            return httpx.Response(200, json={"transcript": "namaste"})
        return httpx.Response(200, content=b"RIFFwav")

    client = GnaniClient(live_settings, http=http_client(handler))
    await client.transcribe(make_wav("x"))
    await client.synthesize_cloned("line one", EMB)
    await client.synthesize_cloned("line one", EMB)           # disk cache hit: costs nothing, not counted
    await client.synthesize_timbre("line two")
    assert client.guard.used == 3 and client.guard.status()["by_kind"] == {"gnani_stt": 1, "gnani_tts": 2}
    with pytest.raises(LiveCallLimitError):
        await client.transcribe(make_wav("y"))
    with pytest.raises(LiveCallLimitError):
        await client.synthesize_timbre("a new line")
    assert len(seen) == 3                                       # the refused calls never left the machine


async def test_429_retries_count_as_one_call(live_settings):
    attempts = []

    def handler(request):
        attempts.append(1)
        return httpx.Response(429 if len(attempts) < 3 else 200, content=b"WAV")

    async def no_sleep(_):
        pass

    client = GnaniClient(live_settings, http=http_client(handler), sleep=no_sleep)
    await client.synthesize_timbre("retry me")
    assert len(attempts) == 3 and client.guard.used == 1


async def test_groq_calls_are_counted_and_limited(live_settings):
    live_settings = replace(live_settings, live_call_limit=1)
    sent = []

    def handler(request):
        sent.append(1)
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"intent": "ASK_HELP"})}}]})

    groq = GroqClient(live_settings, http=http_client(handler, "https://api.groq.com/openai/v1"))
    assert (await groq.complete_json("s", "u"))["intent"] == "ASK_HELP"
    with pytest.raises(GroqError):
        await groq.complete_json("s", "u")
    assert len(sent) == 1 and groq.guard.used == 1


async def test_mock_and_offline_modes_count_nothing(mock_settings, no_network):
    client = GnaniClient(mock_settings)
    await client.transcribe(make_wav("x"))
    await client.synthesize_timbre("mock line")
    await GroqClient(mock_settings).complete_json("s", "u")
    offline = GnaniClient(replace(mock_settings, offline_demo=True))
    await offline.synthesize_timbre("offline line")
    assert not mock_settings.live_calls_path.exists()


def test_usage_endpoint_reports_the_counter(mock_settings):
    settings = replace(mock_settings, live_call_limit=10)
    with TestClient(create_app(settings)) as c:
        c.app.state.guard.count("gnani_stt", 8)
        body = c.get("/api/usage").json()
        assert body["used"] == 8 and body["limit"] == 10 and body["warning"] is True and body["reached"] is False
        assert body["warn_at"] == 8 and body["live_apis"] is False
