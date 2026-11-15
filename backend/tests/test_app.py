import json
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.errors import GnaniAuthError, GroqError
from app.gnani import GnaniClient
from app.groq_client import GroqClient
from app.main import create_app
from .conftest import FAKE_KEY, http_client

GROQ_URL = "https://api.groq.com/openai/v1"


def test_health_and_languages(mock_settings):
    with TestClient(create_app(mock_settings)) as c:
        r = c.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok" and r.json()["live_apis"] is False
        langs = {x["pack_id"] for x in c.get("/api/languages").json()}
        assert langs == {"marwadi-hindi", "hindi"}


def test_settings_repr_hides_secrets(live_settings):
    assert FAKE_KEY not in repr(live_settings)


async def test_missing_key_error_has_no_secret(live_settings):
    client = GnaniClient(replace(live_settings, gnani_api_key=""))
    with pytest.raises(GnaniAuthError):
        await client.synthesize_timbre("hi")


async def test_groq_live_parses_json_and_sends_correct_request(live_settings):
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"intent": "ASK_EXPLAIN"}'}}]})

    g = GroqClient(live_settings, http=http_client(handler, GROQ_URL))
    assert await g.complete_json("s", "u") == {"intent": "ASK_EXPLAIN"}
    assert seen["body"]["model"] == "openai/gpt-oss-120b"
    assert seen["body"]["temperature"] == 0
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert "tools" not in seen["body"]


async def test_groq_failures_raise_groq_error(live_settings):
    bad_responses = (
        httpx.Response(500),
        httpx.Response(200, json={"choices": [{"message": {"content": "no"}}]}),
    )
    for resp in bad_responses:
        g = GroqClient(live_settings, http=http_client(lambda r, resp=resp: resp, GROQ_URL))
        with pytest.raises(GroqError) as info:
            await g.complete_json("s", "u")
        assert FAKE_KEY not in str(info.value)

    def timeout(request):
        raise httpx.ReadTimeout("slow")

    g = GroqClient(live_settings, http=http_client(timeout, GROQ_URL))
    with pytest.raises(GroqError, match="timed out"):
        await g.complete_json("s", "u")
