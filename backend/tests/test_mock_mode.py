import httpx

from app.gnani import GnaniClient
from app.groq_client import GroqClient
from .conftest import http_client


async def test_mock_mode_makes_no_network_calls(mock_settings, no_network, tmp_path):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(500)

    gnani = GnaniClient(mock_settings, http=http_client(handler), stt_script=["एक", "दो"])
    groq = GroqClient(mock_settings, http=http_client(handler))

    assert await gnani.transcribe(b"audio") == "एक"
    assert await gnani.transcribe(b"audio") == "दो"
    assert await gnani.transcribe(b"audio") == "एक"
    emb = await gnani.create_embedding(tmp_path / "missing.wav")
    wav1 = await gnani.synthesize_cloned("नमस्ते", emb)
    wav2 = await gnani.synthesize_timbre("नमस्ते")
    assert wav1[:4] == wav2[:4] == b"RIFF"
    assert (await groq.complete_json("sys", "user"))["intent"] == "UNKNOWN"

    assert requests == []


async def test_mock_mode_leaves_no_files_behind(mock_settings):
    gnani = GnaniClient(mock_settings)
    await gnani.synthesize_timbre("hi")
    await gnani.create_embedding(mock_settings.data_dir / "x.wav")
    assert not mock_settings.audio_cache_dir.exists()
    assert not mock_settings.embedding_path.exists()
