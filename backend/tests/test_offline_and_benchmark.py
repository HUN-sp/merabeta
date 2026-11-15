"""Offline demo mode (whole story, network off, cached audio) and the noise benchmark tool (dry-run + mock only)."""
import asyncio
import importlib.util
import json
import re
import subprocess
import sys
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from app import benchmark as bm
from app import noise, prewarm
from app.config import PROJECT_ROOT, Settings
from app.errors import OfflineError
from app.gnani import GnaniClient
from app.main import create_app
from app.mock import make_wav
from .conftest import http_client
from .test_noise import wav_of
from .test_ws import recv_until


# ================================================================== offline demo
@pytest.fixture
def offline_settings(mock_settings):
    return replace(mock_settings, offline_demo=True, ring_seconds_scale=0.0)


def story_over_websocket(ws, story_file):
    """Drive a story file through the real WebSocket; returns every message received."""
    seen = []

    def until(type_):
        msg, got = recv_until(ws, type_, limit=400)
        seen.extend(got)
        return msg

    until("speak")
    for cmd, rest in prewarm.parse_story(story_file.read_text(encoding="utf-8")):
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


def test_whole_story_runs_offline_with_cached_audio(offline_settings, no_network):
    """The headline check: network disabled, audio served from the cache, story completes."""
    settings = offline_settings
    texts = asyncio.run(prewarm.collect_texts(settings, ["marwadi-hindi"]))
    app = create_app(settings)
    gnani: GnaniClient = app.state.gnani
    # "Real" cached audio for the first half (distinct sentinel bytes), mock-generated beeps for the rest.
    real = {}
    for i, text in enumerate(texts[: len(texts) // 2]):
        real[text] = b"RIFF-REAL-CACHED-" + str(i).encode()
        gnani.cache.put(gnani.speech_cache_key(text), real[text])
    assert prewarm.write_mock(gnani, [t for t in texts if t not in real]) == len(texts) - len(real)
    assert prewarm.plan(gnani, texts)[1] == []                           # nothing missing

    story = PROJECT_ROOT / "scripts" / "stories" / "mom_story.marwadi-hindi.txt"
    with TestClient(app) as c:
        health = c.get("/api/health").json()
        assert health["offline_demo"] is True and health["live_apis"] is False
        with c.websocket_connect("/ws/session?pack=marwadi-hindi") as ws:
            seen = story_over_websocket(ws, story)
        done = [m for m in seen if m["type"] == "workflow_completed"]
        assert done and done[0]["caused_by"] == "tap"
        order = [(m["type"], m["contact"]["id"]) for m in seen if m["type"] in ("call_started", "whatsapp_sent", "call_connected")]
        assert order[:3] == [("call_started", "vinay"), ("whatsapp_sent", "vinay"), ("call_started", "neha")]
        spoken = [m for m in seen if m["type"] == "speak"]
        assert len(spoken) > 15
        for m in spoken:                                                    # every line plays, from the cache
            r = c.get(m["audio_url"])
            assert r.status_code == 200 and r.content[:4] == b"RIFF"
            expected = real.get(m["text"]) or gnani.mock_cache.get(gnani.speech_cache_key(m["text"]))
            assert expected is not None, f"line was not cached by the pre-warm: {m['text'][:30]}"
            assert r.content == expected
        assert gnani._http is None and app.state.groq._http is None          # no HTTP client was ever even built
    assert not settings.live_calls_path.exists()                             # nothing counted: nothing was called


def test_offline_session_reports_itself_and_still_understands_typed_words(offline_settings, no_network):
    with TestClient(create_app(offline_settings)) as c:
        with c.websocket_connect("/ws/session?pack=hindi") as ws:
            ready, _ = recv_until(ws, "session_ready")
            assert ready["offline_demo"] is True and ready["live_apis"] is False
            recv_until(ws, "speak")
            ws.send_json({"type": "utterance", "text": "tu hi daba de"})
            recv_until(ws, "transcript")
            assert recv_until(ws, "speak")[0]["line_id"] == "refusal"        # keywords work with no Groq at all


def test_voice_input_offline_fails_calmly_and_the_type_box_still_works(offline_settings, no_network):
    with TestClient(create_app(offline_settings)) as c:
        with c.websocket_connect("/ws/session") as ws:
            recv_until(ws, "speak")
            ws.send_bytes(make_wav("hello"))
            assert recv_until(ws, "error")[0]["code"] == "stt_failed"
            assert recv_until(ws, "speak")[0]["reason"] == "stt_failed"       # the help line is repeated
            ws.send_json({"type": "tap", "element_id": "app_messages"})
            assert recv_until(ws, "step_completed")[0]["step_id"] == "open_messages"


def test_offline_audio_never_poisons_the_real_cache(offline_settings):
    async def go():
        gnani = GnaniClient(offline_settings)
        await gnani.synthesize_timbre("a line that was never cached")
        return gnani

    gnani = asyncio.run(go())
    assert not offline_settings.audio_cache_dir.exists() and not offline_settings.mock_audio_cache_dir.exists()
    assert gnani.cache.get(gnani.speech_cache_key("a line that was never cached")) is None


async def test_offline_client_refuses_every_network_path(offline_settings):
    def forbidden(request):
        raise AssertionError("network used in offline mode")

    live_like = replace(offline_settings, live_apis=True, gnani_api_key="k")      # even if LIVE_APIS=true is set
    client = GnaniClient(live_like, http=http_client(forbidden))
    with pytest.raises(OfflineError):
        await client.transcribe(make_wav("x"))
    with pytest.raises(OfflineError):
        await client.create_embedding(PROJECT_ROOT / "nothing.wav")
    with pytest.raises(OfflineError):
        await client._request("POST", "/anything")
    assert (await client.speak("line"))[0][:4] == b"RIFF"                      # cached/generated audio, no request


def test_offline_switch_comes_from_the_environment(monkeypatch):
    monkeypatch.setattr("app.config.load_dotenv", lambda *a, **k: None)   # the real .env (keys, limit) must not leak into this test
    monkeypatch.setenv("OFFLINE_DEMO", "true")
    monkeypatch.setenv("AUDIO_CLEANUP", "true")
    monkeypatch.setenv("LIVE_CALL_LIMIT", "42")
    s = Settings.from_env()
    assert s.offline_demo and s.audio_cleanup and s.live_call_limit == 42 and s.live is False
    monkeypatch.delenv("OFFLINE_DEMO"), monkeypatch.delenv("AUDIO_CLEANUP"), monkeypatch.delenv("LIVE_CALL_LIMIT")
    s = Settings.from_env()
    assert not s.offline_demo and not s.audio_cleanup and s.live_call_limit is None   # off / unset by default


def test_prewarm_tool_dry_run_writes_nothing(tmp_path):
    out = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "scripts" / "prewarm_cache.py")], capture_output=True, text=True,
        encoding="utf-8", env={**__import__("os").environ, "MERABETA_DATA_DIR": str(tmp_path), "LIVE_APIS": "false"}, timeout=90,
    )
    assert out.returncode == 0 and "DRY RUN" in out.stdout and "distinct spoken lines" in out.stdout
    assert not list(tmp_path.iterdir())


# ================================================================== benchmark scoring
HELP_LINE = "बेटा यो मैसेज कैसे खोलूँ"


def test_word_error_counting():
    assert bm.word_errors("a b c d", "a b c d") == (0, 4)
    assert bm.word_errors("a b c d", "a x c d") == (1, 4)           # substitution
    assert bm.word_errors("a b c d", "a c d") == (1, 4)             # deletion
    assert bm.word_errors("a b", "a b c d") == (2, 2)               # insertions can exceed the reference length
    assert bm.word_errors("Beta, KAISE?", "beta kaise") == (0, 2)   # case and punctuation do not count
    # Words stay whole (vowel signs are not punctuation), and a different spelling IS a recognition error.
    assert bm.word_errors(HELP_LINE, HELP_LINE) == (0, 5)
    assert bm.word_errors(HELP_LINE, HELP_LINE.replace("खोलूँ", "खोलू")) == (1, 5)


def test_intent_classes_follow_the_pack_keywords(packs):
    pack = packs["marwadi-hindi"]
    assert bm.classify_intent(pack, pack.delegate_phrases[0]) == bm.INTENT_DELEGATE
    assert bm.classify_intent(pack, pack.distress_phrases[0]) == bm.INTENT_DISTRESS
    assert bm.classify_intent(pack, HELP_LINE) == bm.INTENT_HELP


def test_aggregation_pools_edits_over_reference_words():
    conditions = [bm.Condition(None, None), bm.Condition("ceiling_fan", 10.0)]
    results = [
        bm.ClipResult("a", "clean", edits=0, ref_words=4, intent_expected="HELP", intent_got="HELP"),
        bm.ClipResult("b", "clean", edits=1, ref_words=4, intent_expected="DISTRESS", intent_got="HELP"),
        bm.ClipResult("a", "ceiling_fan@10dB", error="GnaniError"),
    ]
    rows = bm.aggregate(results, conditions, scored=True)
    assert rows[0].word_accuracy == pytest.approx(0.875) and rows[0].intent_accuracy == pytest.approx(0.5)
    assert rows[1].word_accuracy is None and rows[1].errors == 1 and rows[1].clips == 1
    assert all(r.word_accuracy is None for r in bm.aggregate(results, conditions, scored=False))


async def test_live_scoring_path_with_a_faked_gnani(live_settings, packs):
    """Scoring is exercised with a fake HTTP transport that returns known text. The numbers below come from
    that fake, not from any recogniser: this proves the arithmetic, not Gnani's accuracy."""
    pack = packs["marwadi-hindi"]
    said = {"c1": pack.delegate_phrases[0], "c2": HELP_LINE}
    clips = [bm.Clip("c1", pack.delegate_phrases[0], bm.INTENT_DELEGATE, wav=make_wav("one", 16000)),
             bm.Clip("c2", HELP_LINE, bm.INTENT_HELP, wav=make_wav("two", 16000))]
    order = iter(["c1", "c1", "c2", "c2"])           # clip by clip: clean, then pressure cooker

    def handler(request):
        return httpx.Response(200, json={"transcript": said[next(order)]})

    gnani = GnaniClient(replace(live_settings, live_call_limit=4), http=http_client(handler))
    conditions = [bm.Condition(None, None), bm.Condition("pressure_cooker", 5.0)]
    results, calls = await bm.run(clips, conditions, gnani, pack, live=True)
    assert calls == 4 == gnani.guard.used
    rows = bm.aggregate(results, conditions, scored=True)
    assert all(r.word_accuracy is not None for r in rows)
    # a fifth call would pass the limit: the run stops cleanly instead of spending more
    more, made = await bm.run(clips, conditions, gnani, pack, live=True)
    assert made == 0 or any(r.error == "LiveCallLimitError" for r in more)


def test_mixed_audio_has_the_requested_snr_and_cleanup_is_optional():
    clip = bm.Clip("x", "ref", "HELP", wav=wav_of(2.0, amp=0.1))
    noises = {"tv_voices": noise.generate("tv_voices", 4.0)}
    cond = bm.Condition("tv_voices", 5.0)
    plain = bm.mixed_audio(clip, cond, noises, cleanup=False)
    speech, sr = noise.read_wav(clip.audio())
    mixed, _ = noise.read_wav(plain)
    assert 20 * __import__("math").log10(noise.rms(speech) / noise.rms(mixed - speech)) == pytest.approx(5.0, abs=0.2)
    assert plain == bm.mixed_audio(clip, cond, noises, cleanup=False)                # repeatable
    cleaned = bm.mixed_audio(clip, cond, noises, cleanup=True)
    assert cleaned != plain and noise.read_wav(cleaned)[1] == sr
    assert bm.mixed_audio(clip, bm.Condition(None, None), noises, cleanup=False) == noise.write_wav(speech, sr)


def test_markdown_labels_every_table_and_never_shows_numbers_for_mock(packs):
    pack = packs["marwadi-hindi"]
    conditions = bm.build_conditions(["ceiling_fan"], [10.0])
    plan = bm.Plan(2, len(conditions))
    rows = bm.aggregate([bm.ClipResult("a", "clean", intent_expected="HELP")], conditions, scored=False)
    when = bm.utc_now()
    md = bm.render_markdown(rows, mode="mock", pack=pack, plan=plan, calls_made=4, cleanup=False,
                            clip_source="placeholder", when=when, seed=0, errors=0)
    assert "MOCK RUN" in md and "n/a (mock)" in md and when.strftime("%Y-%m-%d") in md
    assert not re.search(r"\d+(\.\d+)?%", md)                                        # not a single percentage
    live_rows = bm.aggregate([bm.ClipResult("a", "clean", edits=1, ref_words=4, intent_expected="HELP", intent_got="HELP")],
                             conditions, scored=True)
    md = bm.render_markdown(live_rows, mode="live", pack=pack, plan=plan, calls_made=1, cleanup=True,
                            clip_source="real clips", when=when, seed=3, errors=0)
    assert "LIVE RUN" in md and "75.0%" in md and "Audio cleanup (high-pass 100 Hz + noise gate): ON" in md
    assert "seed 3" in md and pack.stt.language_code in md


def test_plan_counts_calls():
    conditions = bm.build_conditions(list(noise.NOISE_KINDS), [20, 10, 5, 0])
    assert len(conditions) == 13
    plan = bm.Plan(clips=7, conditions=13, repeats=2)
    assert plan.stt_calls == 182 and plan.live_calls == 182 and plan.groq_calls == 0 and plan.tts_calls == 0
    assert len(bm.build_conditions(["ceiling_fan"], [10], include_clean=False)) == 1


def test_manifest_loading_and_its_errors(tmp_path):
    (tmp_path / "a.wav").write_bytes(wav_of(1.0))
    (tmp_path / "clips.json").write_text(json.dumps([{"file": "a.wav", "reference": "x y", "intent": "DISTRESS"}]), encoding="utf-8")
    clip, = bm.load_manifest(tmp_path)
    assert clip.id == "a" and clip.intent == "DISTRESS" and clip.audio()[:4] == b"RIFF"
    (tmp_path / "clips.json").write_text(json.dumps([{"file": "missing.wav", "reference": "x"}]), encoding="utf-8")
    with pytest.raises(ValueError, match="not found"):
        bm.load_manifest(tmp_path)
    (tmp_path / "clips.json").write_text(json.dumps([{"file": "a.wav", "reference": "x", "intent": "WHATEVER"}]), encoding="utf-8")
    with pytest.raises(ValueError, match="intent"):
        bm.load_manifest(tmp_path)


# ================================================================== benchmark CLI: dry-run, mock, and refusing live
def load_cli():
    spec = importlib.util.spec_from_file_location("noise_benchmark_cli", PROJECT_ROOT / "scripts" / "noise_benchmark.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_cli(args, tmp_path, **env):
    if "--clips" not in args:   # never depend on whatever real recordings happen to be in the project's inputs/ folder
        args = [*args, "--clips", str(tmp_path / "no_such_clips_folder")]
    return subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "scripts" / "noise_benchmark.py"), *args], capture_output=True, text=True,
        encoding="utf-8", timeout=120,
        env={**__import__("os").environ, "MERABETA_DATA_DIR": str(tmp_path), "LIVE_APIS": "false",
             "GNANI_API_KEY": "", "LIVE_CALL_LIMIT": "", **env},
    )


def test_dry_run_prints_the_planned_number_of_calls_and_sends_nothing(tmp_path):
    out = run_cli([], tmp_path)
    assert out.returncode == 0, out.stderr
    assert "planned Gnani speech-to-text calls: 91" in out.stdout            # 7 clips x (1 clean + 3 noises x 4 SNRs)
    assert "DRY RUN" in out.stdout and "no credits were spent" in out.stdout
    assert not list(tmp_path.iterdir())                                       # nothing written, nothing counted
    out = run_cli(["--noise", "ceiling_fan,tv_voices", "--snr", "10,0", "--no-clean-baseline", "--repeats", "2"], tmp_path)
    assert "planned Gnani speech-to-text calls: 56" in out.stdout            # 7 x 4 conditions x 2 repeats


def test_mock_run_writes_a_table_without_any_accuracy_numbers(tmp_path):
    out = run_cli(["--mock", "--noise", "ceiling_fan", "--snr", "10,0"], tmp_path)
    assert out.returncode == 0, out.stdout + out.stderr
    results = list((tmp_path / "benchmark" / "results").glob("*-mock.md"))
    assert len(results) == 1
    md = results[0].read_text(encoding="utf-8")
    assert "MOCK RUN" in md and md.count("n/a (mock)") == 6                   # 3 conditions x 2 cells
    assert not re.search(r"\d+(\.\d+)?%", md)
    data = json.loads(results[0].with_suffix(".json").read_text(encoding="utf-8"))
    assert data["calls_made"] == 21 and data["mode"] == "mock"
    assert not (tmp_path / "live_call_usage.json").exists()                  # mock calls are not live calls


def test_live_refuses_without_every_safeguard(tmp_path):
    out = run_cli(["--live"], tmp_path)
    assert out.returncode == 2 and "REFUSING to spend credits" in out.stdout
    for reason in ("LIVE_APIS is not true", "GNANI_API_KEY is not set", "no real clips", "no call limit"):
        assert reason in out.stdout
    assert not (tmp_path / "live_call_usage.json").exists()
    # real clips + key + LIVE_APIS but no limit: still refuses
    clips = tmp_path / "clips"
    clips.mkdir()
    (clips / "a.wav").write_bytes(wav_of(1.0))
    (clips / "clips.json").write_text(json.dumps([{"file": "a.wav", "reference": "x"}]), encoding="utf-8")
    out = run_cli(["--live", "--clips", str(clips)], tmp_path, LIVE_APIS="true", GNANI_API_KEY="fake-key")
    assert out.returncode == 2 and "no call limit" in out.stdout and "fake-key" not in out.stdout + out.stderr
    # a limit smaller than the plan: refuses too
    out = run_cli(["--live", "--clips", str(clips), "--max-calls", "5"], tmp_path, LIVE_APIS="true", GNANI_API_KEY="fake-key")
    assert out.returncode == 2 and "only 5 remain" in out.stdout


def test_noise_can_be_exported_for_listening(tmp_path):
    out = run_cli(["--export-noise", str(tmp_path / "wavs")], tmp_path)
    assert out.returncode == 0
    for kind in noise.NOISE_KINDS:
        x, sr = noise.read_wav((tmp_path / "wavs" / f"{kind}.wav").read_bytes())
        assert sr == 16000 and len(x) == 8 * 16000


def test_in_process_mock_run_makes_no_network_calls(tmp_path, no_network, monkeypatch):
    monkeypatch.setenv("MERABETA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("LIVE_APIS", "false")
    cli = load_cli()
    assert cli.main(["--mock", "--noise", "pressure_cooker", "--snr", "5", "--out", str(tmp_path / "out")]) == 0
    assert list((tmp_path / "out").glob("*.md"))


def test_offline_self_check_script_passes_with_the_network_blocked(tmp_path):
    out = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "scripts" / "check_offline.py")], capture_output=True, text=True,
        encoding="utf-8", timeout=120,
        env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8", "OFFLINE_DEMO": "", "LIVE_APIS": "true", "GNANI_API_KEY": "x"},
    )
    assert out.returncode == 0, out.stdout + out.stderr
    assert "OFFLINE CHECK PASSED" in out.stdout and "marwadi-hindi: story completed=True" in out.stdout
