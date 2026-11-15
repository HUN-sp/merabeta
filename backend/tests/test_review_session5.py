"""Session 5 review checklist, kept as tests so it cannot quietly regress:
the three invariants still hold with the new code, no real-looking data, and no secrets in output."""
import json
import logging
import re
import subprocess
from dataclasses import replace

import httpx
import pytest

from app import benchmark as bm
from app.brain import Brain, normalize
from app.config import PROJECT_ROOT
from app.gnani import GnaniClient
from app.groq_client import GroqClient
from app.mock import make_wav
from app.session import Session
from .conftest import FAKE_KEY, http_client


# ---------------------------------------------------------------- Invariant 1: nothing in the frontend acts for Mom
FRONTEND_SRC = PROJECT_ROOT / "frontend" / "src"
ACTING_CALLS = re.compile(r"\.click\(|\.submit\(|requestSubmit|dispatchEvent|\.requestSubmit|execCommand|new MouseEvent|new KeyboardEvent|new PointerEvent")


def test_no_frontend_code_can_click_submit_or_fill_for_the_parent():
    offenders = []
    for path in list(FRONTEND_SRC.rglob("*.ts")) + list(FRONTEND_SRC.rglob("*.tsx")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if ACTING_CALLS.search(line):
                offenders.append(f"{path.relative_to(PROJECT_ROOT)}:{n}: {line.strip()}")
    assert not offenders, offenders


def test_the_noise_feature_only_touches_audio_never_the_phone():
    src = (FRONTEND_SRC / "audio" / "noise.ts").read_text(encoding="utf-8")
    assert "sendTap" not in src and "document." not in src and "querySelector" not in src


async def test_reconnect_replay_cannot_complete_a_step(make_session):
    h = await make_session()
    sent = []
    h.session.sink = sent.append
    index = h.session.step_index
    await h.session.resume_after_reconnect()
    await h.session.resume_after_reconnect()
    assert h.session.step_index == index
    assert not [e for e in sent if e["type"] in ("step_completed", "tap_result")]
    assert all(e.get("replayed") or e["type"] == "session_ready" for e in sent)


# ---------------------------------------------------------------- Invariant 3: redaction still applies to the new surfaces
async def test_otp_is_never_in_replayed_events_or_new_error_events(make_session):
    h = await make_session()
    await h.advance_to("enter_otp")
    await h.type("otp_field", "482916")
    await h.say("mera otp 482916 hai")
    await h.session.handle_audio(b"")
    h.session.sink = (sent := []).append
    await h.session.resume_after_reconnect()
    for event in [*h.events, *sent]:
        if event["type"] in ("screen_changed", "session_ready"):
            continue                       # Mom's own screen shows her synthetic code exactly as a real phone would
        assert "482916" not in json.dumps(event, ensure_ascii=False), event["type"]


async def test_benchmark_results_are_redacted_before_they_are_written(live_settings, packs):
    pack = packs["marwadi-hindi"]
    gnani = GnaniClient(
        replace(live_settings, live_call_limit=5),
        http=http_client(lambda r: httpx.Response(200, json={"transcript": "mera otp 482916 hai"})),
    )
    clip = bm.Clip("c", "mera otp hai", bm.INTENT_HELP, wav=make_wav("x", 16000))
    results, _ = await bm.run([clip], [bm.Condition(None, None)], gnani, pack, live=True)
    assert "482916" not in results[0].hypothesis and results[0].hypothesis


def test_words_stay_whole_when_text_is_normalised():
    assert normalize("बेटा, यो मैसेज कैसे खोलूँ।") == "बेटा यो मैसेज कैसे खोलूँ"
    assert normalize("Beta TU-hi  DABA de!") == "beta tu hi daba de"


# ---------------------------------------------------------------- secrets: never in output, errors, events or logs
async def test_api_keys_never_appear_in_errors_events_or_logs(packs, workflows, family, live_settings, caplog):
    settings = replace(live_settings, ring_seconds_scale=0.0, gnani_stt_timeout_s=0.5, groq_timeout_s=0.5)
    secret_headers = []

    def failing(request):
        secret_headers.append(dict(request.headers))
        return httpx.Response(500, text="server error")

    events = []
    session = Session(
        packs=packs, workflows=workflows, family=family, settings=settings, sink=events.append,
        brain=Brain(GroqClient(settings, http=http_client(failing, "https://api.groq.com/openai/v1"))),
        gnani=GnaniClient(settings, http=http_client(failing)),
    )
    with caplog.at_level(logging.DEBUG):
        await session.start()
        await session.handle_audio(make_wav("x"))
        await session.handle({"type": "utterance", "text": "kuch samajh nahi aaya"})
        with pytest.raises(Exception) as err:
            await session.gnani.synthesize_timbre("a line")
    assert secret_headers, "the fakes were never called, so this test proved nothing"
    leaked = json.dumps(events, ensure_ascii=False) + caplog.text + str(err.value) + repr(settings) + repr(session.gnani.settings)
    assert FAKE_KEY not in leaked


def test_secret_files_and_audio_are_never_tracked_by_git():
    tracked = subprocess.run(["git", "ls-files"], cwd=PROJECT_ROOT, capture_output=True, text=True, encoding="utf-8").stdout.splitlines()
    forbidden = re.compile(r"(^|/)\.env($|\.(?!example))|reference_voice|speaker_embedding|(^|/)inputs/|audio_cache|\.wav$|node_modules/|\.venv/")
    assert [t for t in tracked if forbidden.search(t) and not t.startswith("backend/app/audio_cache.py")] == []
    ignored = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
    for needed in (".env", "reference_voice.wav", "inputs/", "data/speaker_embedding.json", "data/audio_cache/",
                   "data/audio_cache_mock/", "data/benchmark/", "node_modules/", ".venv/"):
        assert needed in ignored, needed


# ---------------------------------------------------------------- 100% synthetic data
PHONE = re.compile(r"\+91[- ]?\d{5}[- ]?\d{5}|\b[6-9]\d{9}\b")
TEXT_SUFFIXES = {".py", ".ts", ".tsx", ".json", ".md", ".ps1", ".txt", ".css", ".html", ".example"}


def tracked_text_files():
    out = subprocess.run(["git", "ls-files"], cwd=PROJECT_ROOT, capture_output=True, text=True, encoding="utf-8").stdout.splitlines()
    for rel in out:
        path = PROJECT_ROOT / rel
        if path.suffix in TEXT_SUFFIXES and path.is_file() and "package-lock" not in rel:
            yield rel, path


def test_every_phone_number_in_the_repo_is_synthetic():
    bad = []
    for rel, path in tracked_text_files():
        for match in PHONE.finditer(path.read_text(encoding="utf-8", errors="ignore")):
            number = match.group(0)
            digits = re.sub(r"\D", "", number)[-10:]
            # 9000xxxxxx is the synthetic block (+91-90000-0000x); 11111xxxxx is the deliberately "looks wrong" example
            if not digits.startswith(("9000", "11111")):
                bad.append(f"{rel}: {number}")
    assert not bad, bad


def test_seed_data_uses_only_synthetic_identifiers():
    family = json.loads((PROJECT_ROOT / "config" / "family_circle.json").read_text(encoding="utf-8"))
    assert all(re.fullmatch(r"\+91-90000-\d{5}", c["number"]) for c in family["contacts"])
    workflow = (PROJECT_ROOT / "workflows" / "parent_leave_approval.json").read_text(encoding="utf-8")
    assert "SST-SYN-2026" in workflow and "482916" in workflow           # the synthetic Roll No and OTP
    assert not re.search(r"[A-Z]{5}\d{4}[A-Z]|\b\d{4} \d{4} \d{4}\b", workflow)   # no PAN / Aadhaar shapes


def test_benchmark_clips_and_results_stay_out_of_git():
    ignored = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "inputs/" in ignored and "*.wav" in ignored and "data/benchmark/" in ignored
