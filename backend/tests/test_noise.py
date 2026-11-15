"""Household noise generation, mixing, optional cleanup and audio-input checks. No network anywhere."""
import io
import wave

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import noise
from app.audio_input import inspect_wav
from app.cleanup import CleanupConfig, clean, clean_wav, high_pass, noise_gate
from app.main import create_app

SR = noise.SAMPLE_RATE


def tone(freq, seconds=2.0, amp=0.1, sr=SR):
    t = np.arange(int(seconds * sr)) / sr
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def level_db(x):
    return 20 * np.log10(max(noise.rms(x), 1e-12))


# ---------------------------------------------------------------- generation
@pytest.mark.parametrize("kind", noise.NOISE_KINDS)
def test_each_noise_is_normalised_deterministic_and_clean(kind):
    x = noise.generate(kind, 4.0)
    assert x.dtype == np.float32 and len(x) == 4 * SR
    assert np.isfinite(x).all()
    assert noise.rms(x) == pytest.approx(noise.TARGET_RMS, rel=0.02)
    assert float(np.abs(x).max()) <= 0.95
    assert np.array_equal(x, noise.generate(kind, 4.0))                 # same inputs, same noise
    assert not np.array_equal(x, noise.generate(kind, 4.0, seed=1))     # another seed, another noise


@pytest.mark.parametrize("kind", noise.NOISE_KINDS)
def test_noise_loops_without_a_click(kind):
    x = noise.generate(kind, 4.0)
    step = np.abs(np.diff(np.concatenate([x[-3:], x[:3]]))).max()       # jump across the loop point
    typical = np.abs(np.diff(x)).std() * 6 + 0.02
    assert step < typical


def spectrum(x):
    mag = np.abs(np.fft.rfft(x)) ** 2
    return np.fft.rfftfreq(len(x), 1 / SR), mag


def test_noise_types_have_their_own_character():
    f, fan = spectrum(noise.generate("ceiling_fan", 6.0))
    assert fan[f < 500].sum() / fan.sum() > 0.5                          # a low rumble and hum
    assert 40 < f[np.argmax(fan)] < 160
    f, cooker = spectrum(noise.generate("pressure_cooker", 6.0))
    assert 2600 < f[np.argmax(cooker)] < 3200                            # the whistle
    assert cooker[f > 1500].sum() / cooker.sum() > 0.8
    f, tv = spectrum(noise.generate("tv_voices", 6.0))
    centroid = (np.sqrt(tv) * f).sum() / np.sqrt(tv).sum()
    assert 500 < centroid < 2500                                         # voice-band energy
    # voices come in syllables with pauses: loudness varies a lot from 100 ms to 100 ms
    x = noise.generate("tv_voices", 6.0)
    frames = x[: len(x) // 1600 * 1600].reshape(-1, 1600)
    levels = np.sqrt((frames ** 2).mean(axis=1))
    assert levels.max() / max(levels.min(), 1e-6) > 2.5


def test_unknown_kind_is_rejected():
    with pytest.raises(ValueError):
        noise.generate("jet_engine")


# ---------------------------------------------------------------- WAV + mixing
def test_wav_round_trip_and_bad_input():
    x = tone(440, 0.5)
    y, sr = noise.read_wav(noise.write_wav(x, SR))
    assert sr == SR and len(y) == len(x) and np.abs(x - y).max() < 1e-3
    with pytest.raises(ValueError):
        noise.read_wav(b"not a wav at all")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:   # stereo is averaged to mono
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(8000)
        w.writeframes(np.array([1000, 3000] * 100, dtype="<i2").tobytes())
    y, sr = noise.read_wav(buf.getvalue())
    assert sr == 8000 and len(y) == 100 and y[0] == pytest.approx(2000 / 32768)


def test_resample_keeps_the_pitch():
    x = tone(1000, 1.0, sr=44100)
    y = noise.resample(x, 44100, 16000)
    assert abs(len(y) - 16000) <= 1
    f, mag = spectrum(y)
    assert abs(f[np.argmax(mag)] - 1000) < 5


@pytest.mark.parametrize("snr", [20.0, 10.0, 5.0, 0.0, -5.0])
def test_mix_at_snr_hits_the_requested_ratio(snr):
    speech = tone(300, 3.0, amp=0.04)
    bed = noise.generate("tv_voices", 2.0)
    mixed = noise.mix_at_snr(speech, bed, snr, offset=777)
    added = mixed - speech
    assert 20 * np.log10(noise.rms(speech) / noise.rms(added)) == pytest.approx(snr, abs=0.05)


def test_mix_never_clips_and_refuses_silence():
    loud = tone(300, 1.0, amp=0.9)
    mixed = noise.mix_at_snr(loud, noise.generate("pressure_cooker", 2.0), -3.0)
    assert float(np.abs(mixed).max()) <= 0.9901
    with pytest.raises(ValueError):
        noise.mix_at_snr(np.zeros(1000, dtype=np.float32), noise.generate("ceiling_fan", 1.0), 10.0)


def test_mix_with_gain_matches_what_the_browser_does():
    speech, bed = tone(300, 1.0, amp=0.05), noise.generate("ceiling_fan", 1.0)
    out = noise.mix_with_gain(speech, bed, 0.5, offset=10)
    assert np.allclose(out, np.clip(speech + 0.5 * bed[(np.arange(len(speech)) + 10) % len(bed)], -1, 1), atol=1e-6)


# ---------------------------------------------------------------- HTTP
def test_noise_endpoint_serves_looping_wavs(fast_settings):
    with TestClient(create_app(fast_settings)) as c:
        assert [n["kind"] for n in c.get("/api/noise").json()] == list(noise.NOISE_KINDS)
        r = c.get("/api/noise/ceiling_fan?seconds=2")
        assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
        x, sr = noise.read_wav(r.content)
        assert sr == SR and len(x) == 2 * SR and noise.rms(x) == pytest.approx(0.1, rel=0.03)
        assert c.get("/api/noise/jet_engine").status_code == 404
        assert c.get("/api/noise/tv_voices?seconds=999").status_code == 422   # no way to ask for a huge job


# ---------------------------------------------------------------- optional cleanup
def test_high_pass_removes_rumble_and_keeps_speech_band():
    mixed = tone(50, 2.0, amp=0.1) + tone(1000, 2.0, amp=0.1)
    out = high_pass(mixed, SR, 100.0)
    f, mag = spectrum(out)
    low = np.sqrt(mag[(f > 40) & (f < 60)].max())
    mid = np.sqrt(mag[(f > 950) & (f < 1050)].max())
    f0, mag0 = spectrum(mixed)
    assert 20 * np.log10(low / np.sqrt(mag0[(f0 > 40) & (f0 < 60)].max())) < -20
    assert 20 * np.log10(mid / np.sqrt(mag0[(f0 > 950) & (f0 < 1050)].max())) > -1


def test_noise_gate_quietens_background_but_keeps_loud_speech():
    rng = np.random.default_rng(0)
    x = (0.005 * rng.standard_normal(2 * SR)).astype(np.float32)
    x[SR // 2: SR // 2 + SR // 2] += tone(400, 0.5, amp=0.3)[: SR // 2]   # a loud burst in the middle
    out = noise_gate(x, SR, CleanupConfig())
    assert level_db(out[: SR // 4]) < level_db(x[: SR // 4]) - 10          # background turned down
    burst = slice(SR // 2 + 2000, SR - 2000)
    assert abs(level_db(out[burst]) - level_db(x[burst])) < 1.0            # speech passes untouched


def test_clean_wav_returns_a_valid_wav_of_the_same_length():
    wav = noise.write_wav(tone(440, 1.0, amp=0.2) + 0.01 * noise.generate("ceiling_fan", 1.0), SR)
    out = clean_wav(wav)
    x, sr = noise.read_wav(out)
    assert sr == SR and len(x) == SR
    assert np.isfinite(x).all()


# ---------------------------------------------------------------- input checks
def wav_of(seconds, rate=16000, amp=0.2, stereo=False):
    t = np.arange(int(seconds * rate)) / rate
    pcm = (amp * 32767 * np.sin(2 * np.pi * 300 * t)).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(2 if stereo else 1), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes((np.repeat(pcm, 2) if stereo else pcm).tobytes())
    return buf.getvalue()


def test_inspect_wav_accepts_normal_audio_untouched():
    data = wav_of(2.0)
    check = inspect_wav(data)
    assert check.ok and check.wav is data and not check.trimmed and check.seconds == pytest.approx(2.0)


@pytest.mark.parametrize("data,problem", [
    (b"", "audio_empty"),
    (b"RIFF" + b"\0" * 40, "audio_empty"),                       # header-sized, no audio
    (wav_of(0.0), "audio_empty"),                                  # valid WAV with zero frames
    (wav_of(1.0, amp=0.0), "audio_empty"),                         # muted microphone
    (b"this is not audio, " * 100, "audio_invalid"),
])
def test_inspect_wav_rejects_unusable_audio(data, problem):
    check = inspect_wav(data)
    assert not check.ok and check.problem == problem


def test_inspect_wav_cuts_long_recordings_to_30_seconds():
    check = inspect_wav(wav_of(40.0, rate=8000))
    assert check.ok and check.trimmed
    assert check.original_seconds == pytest.approx(40.0) and check.seconds == pytest.approx(30.0)
    x, sr = noise.read_wav(check.wav)
    assert len(x) / sr == pytest.approx(30.0)


def test_inspect_wav_refuses_enormous_uploads():
    assert inspect_wav(b"\0" * 5000, max_bytes=1000).problem == "audio_too_large"


# ---- simulated telephone line (REVIEW P2)
def test_telephone_line_is_8khz_narrowband():
    import numpy as np
    from app import noise
    sr = 16000
    t = np.arange(sr) / sr
    low, mid, high = (np.sin(2 * np.pi * f * t).astype(np.float32) * 0.3 for f in (100, 1000, 6000))
    for tone, kept in ((low, False), (mid, True), (high, False)):
        out, rate = noise.telephone_line(tone, sr)
        assert rate == 8000 and abs(len(out) - sr // 2) <= 1
        assert (noise.rms(out) > 0.15) == kept


def test_benchmark_phone_condition_sends_8khz_wav():
    from app import benchmark as bm, noise
    conds = bm.build_conditions(["ceiling_fan"], [10.0], telephone=True)
    assert [c.label for c in conds] == ["phone:clean", "phone:ceiling_fan@10dB"]
    wav = noise.write_wav(noise.generate("tv_voices", 2.0) * 0.5, 16000)
    clip = bm.Clip("x", "ref", "HELP", wav=wav)
    beds = {"ceiling_fan": noise.generate("ceiling_fan", 8.0)}
    _, rate = noise.read_wav(bm.mixed_audio(clip, conds[1], beds, cleanup=False))
    assert rate == 8000
