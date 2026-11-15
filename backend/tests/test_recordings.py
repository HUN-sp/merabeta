"""The Record page's backend: saves the reference voice and the benchmark sentences, nothing else, only locally."""
import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app import benchmark as bm
from app import noise
from app.main import create_app
from .test_noise import wav_of


@pytest.fixture
def paths(tmp_path):
    return tmp_path / "reference_voice.wav", tmp_path / "inputs" / "benchmark"


@pytest.fixture
def client(mock_settings, paths):
    reference, bench = paths
    settings = replace(mock_settings, reference_voice_path=reference, benchmark_dir=bench)
    with TestClient(create_app(settings)) as c:
        yield c


def post(client, url, data, **kw):
    return client.post(url, content=data, headers={"content-type": "audio/wav"}, **kw)


# ---------------------------------------------------------------- reference voice
def test_reference_voice_is_saved_as_a_real_wav_where_the_project_expects_it(client, paths):
    reference, _ = paths
    r = post(client, "/api/recordings/reference", wav_of(8.0, rate=44100))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["saved"] and body["seconds"] == pytest.approx(8.0, abs=0.1) and body["sample_rate"] == 44100
    samples, rate = noise.read_wav(reference.read_bytes())
    assert rate == 44100 and len(samples) / rate == pytest.approx(8.0, abs=0.05)
    assert reference.read_bytes()[:4] == b"RIFF"
    assert client.get("/api/recordings").json()["reference"]["exists"] is True
    assert client.get("/api/recordings/reference.wav").content == reference.read_bytes()


@pytest.mark.parametrize("data,words", [
    (wav_of(3.0), "at least 5"),
    (wav_of(40.0, rate=8000), "at most 30"),
    (wav_of(8.0, amp=0.0), "silent"),
    (b"", "silent or empty"),
    (b"not audio at all " * 100, "not a readable WAV"),
])
def test_reference_voice_problems_are_explained_in_plain_english_and_save_nothing(client, paths, data, words):
    reference, _ = paths
    r = post(client, "/api/recordings/reference", data)
    assert r.status_code == 422 and words in r.json()["detail"]
    assert not reference.exists()


def test_a_new_take_keeps_the_previous_one(client, paths):
    reference, _ = paths
    first, second = wav_of(6.0, rate=16000), wav_of(7.0, rate=16000)
    post(client, "/api/recordings/reference", first)
    post(client, "/api/recordings/reference", second)
    previous = reference.with_name("reference_voice.previous.wav")
    assert noise.read_wav(previous.read_bytes())[0].shape[0] == 6 * 16000
    assert noise.read_wav(reference.read_bytes())[0].shape[0] == 7 * 16000
    assert client.get("/api/recordings").json()["reference"]["has_previous"] is True
    assert client.delete("/api/recordings/reference").json() == {"deleted": True}
    assert client.get("/api/recordings/reference.wav").status_code == 404


def test_stereo_or_other_formats_are_stored_as_plain_mono_16_bit(client, paths):
    reference, _ = paths
    assert post(client, "/api/recordings/reference", wav_of(6.0, rate=48000, stereo=True)).status_code == 200
    samples, rate = noise.read_wav(reference.read_bytes())
    assert rate == 48000 and samples.ndim == 1


# ---------------------------------------------------------------- benchmark clips
def add(client, intent, said, seconds=3.0):
    return post(client, "/api/recordings/clips", wav_of(seconds), params={"intent": intent, "said": said})


def test_clips_are_saved_with_an_index_the_benchmark_can_read(client, paths):
    _, bench = paths
    one = add(client, "HELP", "beta yo message kaise kholu").json()["clip"]
    two = add(client, "DELEGATE_ACTION_TO_AI", "tu hi daba de").json()["clip"]
    three = add(client, "HELP", "kathe hai button").json()["clip"]
    assert [one["file"], two["file"], three["file"]] == ["help1.wav", "daba1.wav", "help2.wav"]
    assert (bench / "help1.wav").read_bytes()[:4] == b"RIFF"
    manifest = json.loads((bench / "clips.json").read_text(encoding="utf-8"))
    assert [(m["file"], m["intent"]) for m in manifest] == [("help1.wav", "HELP"), ("daba1.wav", "DELEGATE_ACTION_TO_AI"), ("help2.wav", "HELP")]
    clips = bm.load_manifest(bench)                              # the benchmark tool understands what was written
    assert [c.id for c in clips] == ["help1", "daba1", "help2"] and clips[0].reference == "beta yo message kaise kholu"
    assert all(c.needs_conversion for c in clips)                # typed in English letters: must be converted before a live run


def test_devanagari_references_need_no_conversion_and_unicode_survives(client, paths):
    _, bench = paths
    said = "समझ कोनी आवे"
    clip = add(client, "DISTRESS", said).json()["clip"]
    assert clip["needs_conversion"] is False and clip["file"] == "darr1.wav"
    assert json.loads((bench / "clips.json").read_text(encoding="utf-8"))[0]["reference"] == said


@pytest.mark.parametrize("intent,said,seconds,words", [
    ("MAKE_COFFEE", "hello", 3.0, "kind of sentence"),
    ("HELP", "   ", 3.0, "exact words"),
    ("HELP", "x" * 301, 3.0, "under 300"),
    ("HELP", "hello", 0.4, "at least 1"),
    ("HELP", "hello", 40.0, "at most 30"),
])
def test_clip_problems_are_explained_and_nothing_is_saved(client, paths, intent, said, seconds, words):
    _, bench = paths
    r = add(client, intent, said, seconds)
    assert r.status_code == 422 and words in r.json()["detail"]
    assert not list(bench.glob("*.wav")) if bench.exists() else True


def test_deleting_a_clip_removes_the_file_and_its_index_entry(client, paths):
    _, bench = paths
    add(client, "HELP", "one")
    add(client, "HELP", "two")
    assert client.delete("/api/recordings/clips/help1").status_code == 200
    assert not (bench / "help1.wav").exists()
    assert [m["file"] for m in json.loads((bench / "clips.json").read_text(encoding="utf-8"))] == ["help2.wav"]
    assert add(client, "HELP", "three").json()["clip"]["file"] == "help1.wav"      # the free number is reused
    overview = client.get("/api/recordings").json()
    assert overview["counts"] == {"HELP": 2, "DELEGATE_ACTION_TO_AI": 0, "DISTRESS": 0} and len(overview["clips"]) == 2


def test_overview_ignores_index_entries_whose_file_is_gone(client, paths):
    _, bench = paths
    add(client, "HELP", "one")
    (bench / "help1.wav").unlink()
    assert client.get("/api/recordings").json()["clips"] == []


def test_suggestions_come_from_the_language_pack(client, packs):
    body = client.get("/api/recordings/suggestions?pack=marwadi-hindi").json()
    assert body["DELEGATE_ACTION_TO_AI"] == packs["marwadi-hindi"].delegate_phrases[:6]
    assert body["DISTRESS"] == packs["marwadi-hindi"].distress_phrases[:6]


# ---------------------------------------------------------------- safety
@pytest.mark.parametrize("bad_id", ["../../etc/passwd", "..%2F..%2Fsecret", "help1.wav/../x", "HELP1", "other1", "help"])
def test_clip_ids_cannot_reach_other_files(client, bad_id):
    assert client.get(f"/api/recordings/clips/{bad_id}.wav").status_code in (404, 405, 422)
    assert client.delete(f"/api/recordings/clips/{bad_id}").status_code in (404, 405, 422)


def test_file_names_are_never_taken_from_the_browser(client, paths):
    _, bench = paths
    r = post(client, "/api/recordings/clips", wav_of(3.0), params={"intent": "HELP", "said": "x", "file": "../../evil.wav"})
    assert r.status_code == 200 and r.json()["clip"]["file"] == "help1.wav"
    assert [p.name for p in bench.iterdir()] == ["help1.wav", "clips.json"] or {p.name for p in bench.iterdir()} == {"help1.wav", "clips.json"}


def test_only_the_local_computer_may_read_or_write_recordings(mock_settings, paths):
    reference, bench = paths
    settings = replace(mock_settings, reference_voice_path=reference, benchmark_dir=bench)
    with TestClient(create_app(settings), client=("203.0.113.9", 50000)) as remote:
        assert post(remote, "/api/recordings/reference", wav_of(8.0)).status_code == 403
        assert remote.get("/api/recordings").status_code == 403
        assert remote.get("/api/recordings/reference.wav").status_code == 403
        assert remote.delete("/api/recordings/reference").status_code == 403
        assert add(remote, "HELP", "x").status_code == 403
    assert not reference.exists() and not bench.exists()


def test_the_embedding_warning_shows_when_a_voice_was_already_cloned(client, mock_settings):
    assert client.get("/api/recordings").json()["embedding_exists"] is False
    mock_settings.embedding_path.parent.mkdir(parents=True, exist_ok=True)
    mock_settings.embedding_path.write_text(json.dumps({"embedding": "x", "shape": [1, 768], "dtype": "d"}), encoding="utf-8")
    assert client.get("/api/recordings").json()["embedding_exists"] is True


def test_a_live_benchmark_refuses_references_still_in_english_letters(tmp_path):
    import subprocess
    import sys

    from app.config import PROJECT_ROOT
    bench = tmp_path / "bench"
    store = __import__("app.recordings", fromlist=["RecordingStore"]).RecordingStore(tmp_path / "r.wav", bench)
    store.add_clip(wav_of(3.0), "HELP", "beta yo message kaise kholu")
    out = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "scripts" / "noise_benchmark.py"), "--live", "--clips", str(bench), "--max-calls", "500"],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
        env={**__import__("os").environ, "MERABETA_DATA_DIR": str(tmp_path), "LIVE_APIS": "true", "GNANI_API_KEY": "fake", "LIVE_CALL_LIMIT": ""},
    )
    assert out.returncode == 2 and "English letters" in out.stdout and not (tmp_path / "live_call_usage.json").exists()
