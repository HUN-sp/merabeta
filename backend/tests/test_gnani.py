import asyncio
import json

import httpx
import pytest

from app.errors import (
    GnaniAuthError,
    GnaniCreditLimitError,
    GnaniCreditsError,
    GnaniForbiddenError,
    GnaniRateLimitError,
)
from app.gnani import GnaniClient, build_stt_fields
from .conftest import FAKE_KEY, http_client

EMB = {"embedding": "abc", "shape": [1, 768], "dtype": "torch.bfloat16"}


async def test_tts_lock_never_allows_two_concurrent_calls(live_settings):
    active = 0
    peak = 0
    calls = 0

    async def handler(request):
        nonlocal active, peak, calls
        active += 1
        calls += 1
        peak = max(peak, active)
        await asyncio.sleep(0.02)
        active -= 1
        return httpx.Response(200, content=b"RIFFfake-wav")

    client = GnaniClient(live_settings, http=http_client(handler))
    jobs = [client.synthesize_cloned(f"line {i}", EMB) for i in range(4)]
    jobs += [client.synthesize_timbre(f"timbre {i}") for i in range(4)]
    await asyncio.gather(*jobs)
    assert calls == 8
    assert peak == 1


async def test_identical_concurrent_requests_hit_api_once(live_settings):
    calls = 0

    async def handler(request):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.01)
        return httpx.Response(200, content=b"WAV")

    client = GnaniClient(live_settings, http=http_client(handler))
    await asyncio.gather(*[client.synthesize_cloned("same", EMB) for _ in range(5)])
    assert calls == 1


async def test_cache_hit_makes_no_api_call(live_settings):
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(200, content=b"WAV-1")

    first = GnaniClient(live_settings, http=http_client(handler))
    assert await first.synthesize_cloned("नमस्ते", EMB) == b"WAV-1"
    assert calls == 1

    # new client, same disk cache => still no call
    def forbidden(request):
        raise AssertionError("API called despite cache hit")

    second = GnaniClient(live_settings, http=http_client(forbidden))
    assert await second.synthesize_cloned("नमस्ते", EMB) == b"WAV-1"
    # a different voice must NOT share the entry
    other = {**EMB, "embedding": "different"}
    with pytest.raises(AssertionError):
        await second.synthesize_cloned("नमस्ते", other)


@pytest.mark.parametrize(
    "status,exc",
    [(401, GnaniAuthError), (402, GnaniCreditsError), (403, GnaniForbiddenError)],
)
async def test_clear_errors(live_settings, status, exc):
    client = GnaniClient(live_settings, http=http_client(lambda r: httpx.Response(status)))
    with pytest.raises(exc) as info:
        await client.synthesize_timbre("hi")
    assert str(status) in str(info.value)
    assert FAKE_KEY not in str(info.value)


async def test_429_backs_off_then_succeeds(live_settings):
    sleeps = []
    attempts = 0

    def handler(request):
        nonlocal attempts
        attempts += 1
        return httpx.Response(429) if attempts < 3 else httpx.Response(200, content=b"WAV")

    async def fake_sleep(s):
        sleeps.append(s)

    client = GnaniClient(live_settings, http=http_client(handler), sleep=fake_sleep)
    assert await client.synthesize_timbre("hi") == b"WAV"
    assert sleeps == [1.0, 2.0]


async def test_429_gives_up_with_clear_error(live_settings):
    async def fake_sleep(s):
        pass

    client = GnaniClient(live_settings, http=http_client(lambda r: httpx.Response(429)), sleep=fake_sleep)
    with pytest.raises(GnaniRateLimitError):
        await client.synthesize_timbre("hi")


async def test_local_credit_limit(live_settings):
    from dataclasses import replace

    s = replace(live_settings, gnani_credit_limit=10)
    client = GnaniClient(s, http=http_client(lambda r: httpx.Response(200, content=b"W")))
    await client.synthesize_timbre("12345678")  # 8 chars used
    with pytest.raises(GnaniCreditLimitError):
        await client.synthesize_timbre("abcdef")


async def test_embedding_created_once_and_cached_on_disk(live_settings):
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        assert request.url.path == "/api/v1/tts/voice-clone/embeddings"
        assert request.headers["x-api-key-id"] == FAKE_KEY
        return httpx.Response(200, json=EMB)

    wav = live_settings.data_dir.parent / "ref.wav"
    wav.parent.mkdir(parents=True, exist_ok=True)
    wav.write_bytes(b"RIFF0000")
    client = GnaniClient(live_settings, http=http_client(handler))
    assert await client.create_embedding(wav) == EMB
    assert await client.create_embedding(wav) == EMB
    assert calls == 1
    assert json.loads(live_settings.embedding_path.read_text(encoding="utf-8")) == EMB


async def test_stt_sends_multipart_with_context_fields(live_settings):
    seen = {}

    def handler(request):
        seen["body"] = request.content
        seen["ct"] = request.headers["content-type"]
        return httpx.Response(200, json={"transcript": "समझ कोनी आवे"})

    client = GnaniClient(live_settings, http=http_client(handler))
    text = await client.transcribe(
        b"RIFFxx",
        "hi-IN,gu-IN,en-IN",
        keyterms=["कोनी"],
        substitution_map=[{"patterns": ["koni"], "replacement": "कोनी"}],
    )
    assert text == "समझ कोनी आवे"
    assert seen["ct"].startswith("multipart/form-data")
    body = seen["body"]
    assert b'name="audio_file"' in body and b"prisma-v3.0" in body
    assert b"enable_substitution" in body and b"speaker_names" not in body


def test_keyterms_and_speaker_names_never_together():
    with pytest.raises(ValueError):
        build_stt_fields("hi-IN", keyterms=["a"], speaker_names=["b"])
    assert "speaker_names" in build_stt_fields("hi-IN", speaker_names=["b"])
    with pytest.raises(ValueError):
        build_stt_fields("hi-IN", keyterms=["k"] * 201)
    with pytest.raises(ValueError):
        build_stt_fields("hi-IN", substitution_map=[{"patterns": ["a"], "replacement": "b"}] * 11)


DOCUMENTED_EMBEDDING_RESPONSE = {
    "success": True, "message": "Voice embeddings generated successfully",
    "data": {"voice_clone_embedding": {"embedding": "QUJD", "shape": [1, 768], "dtype": "torch.bfloat16"}},
}


async def test_embedding_in_the_documented_nested_shape_is_saved_and_reused(live_settings, tmp_path):
    ref = tmp_path / "ref.wav"
    ref.write_bytes(b"RIFFfake")
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(200, json=DOCUMENTED_EMBEDDING_RESPONSE)

    client = GnaniClient(live_settings, http=http_client(handler))
    emb = await client.create_embedding(ref)
    assert emb == {"embedding": "QUJD", "shape": [1, 768], "dtype": "torch.bfloat16"}      # exactly what /tts/inference wants back
    assert json.loads(live_settings.embedding_path.read_text(encoding="utf-8")) == emb
    assert await client.create_embedding(ref) == emb and calls == ["/api/v1/tts/voice-clone/embeddings"]   # second time: no call


async def test_flat_embedding_shape_is_still_accepted_and_a_wrong_shape_names_its_keys(live_settings, tmp_path):
    from app.gnani import extract_embedding

    assert extract_embedding({"embedding": "x", "shape": [1, 768], "dtype": "d"}) == {"embedding": "x", "shape": [1, 768], "dtype": "d"}
    ref = tmp_path / "ref.wav"
    ref.write_bytes(b"RIFFfake")
    client = GnaniClient(live_settings, http=http_client(lambda r: httpx.Response(200, json={"success": True, "result": {}})))
    with pytest.raises(Exception, match=r"top-level keys: \['result', 'success'\]"):
        await client.create_embedding(ref)
    assert not live_settings.embedding_path.exists()
