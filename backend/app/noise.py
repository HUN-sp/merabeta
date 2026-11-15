"""Household noise, generated in code (numpy) so there are no licence problems and no real recordings.

Three sources for the Noise Canceller test:
  ceiling_fan      motor hum (50 Hz mains + harmonics), airy broadband rush, blade-pass flutter
  pressure_cooker  steam hiss with a pulsing ~2.9 kHz whistle
  tv_voices        TV-style background chatter: several synthetic "talkers" (glottal source shaped by
                   moving vowel formants, syllable rhythm, pauses). It sounds like voices in the next room
                   but contains NO words and NO real speech, in any language.

Everything is deterministic for a given (kind, seconds, seed), so a benchmark can be repeated exactly.
The same WAVs are served to the browser (`GET /api/noise/{kind}`), so the live toggle and the benchmark use
one noise source. Each noise is normalised to RMS 0.1 (-20 dBFS); the level is then a gain on top.
"""
from __future__ import annotations

import io
import wave
import zlib

import numpy as np

SAMPLE_RATE = 16000
NOISE_KINDS = ("ceiling_fan", "pressure_cooker", "tv_voices")
TARGET_RMS = 0.1
GENERATOR_VERSION = "1"
LOOP_CROSSFADE_S = 0.25
MAX_NOISE_SECONDS = 30.0

NOISE_LABELS = {
    "ceiling_fan": "Ceiling fan",
    "pressure_cooker": "Pressure cooker whistle",
    "tv_voices": "TV-style background voices",
}


# ------------------------------------------------------------------------------------------------ helpers
def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) if len(x) else 0.0


def _rng(kind: str, seed: int) -> np.random.Generator:
    return np.random.default_rng([seed, zlib.crc32(kind.encode())])


def _shape(x: np.ndarray, sr: int, response) -> np.ndarray:
    """Zero-phase spectral shaping: multiply the spectrum by response(freqs)."""
    spectrum = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1.0 / sr)
    return np.fft.irfft(spectrum * response(freqs), n=len(x))


def _normalise(x: np.ndarray, target_rms: float = TARGET_RMS) -> np.ndarray:
    current = rms(x)
    if current < 1e-12:
        return x.astype(np.float32)
    x = x * (target_rms / current)
    peak = float(np.max(np.abs(x)))
    if peak > 0.95:  # protect against clipping on spiky sources; level control stays relative
        x = x * (0.95 / peak)
    return x.astype(np.float32)


def _make_loopable(x: np.ndarray, sr: int) -> np.ndarray:
    xf = min(int(LOOP_CROSSFADE_S * sr), len(x) // 4)
    if xf <= 0:
        return x
    w = np.linspace(0.0, 1.0, xf)
    out = x[: len(x) - xf].copy()
    out[:xf] = out[:xf] * w + x[len(x) - xf:] * (1.0 - w)
    return out


# ------------------------------------------------------------------------------------------------ sources
def _ceiling_fan(n: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n) / sr
    air = _shape(rng.standard_normal(n), sr, lambda f: 1.0 / np.sqrt(np.maximum(f, 30.0) / 30.0) / (1.0 + (f / 2500.0) ** 4))
    phases = rng.uniform(0, 2 * np.pi, 4)
    hum = sum(a * np.sin(2 * np.pi * k * 50.0 * t + p) for (k, a), p in zip(((1, 0.5), (2, 0.35), (3, 0.2), (4, 0.1)), phases))
    # blade-pass flutter: ~4.5 rotations/s x 3 blades, with a slow speed wander
    wander = 0.02 * np.sin(2 * np.pi * 0.17 * t + rng.uniform(0, 6.28))
    blade_phase = 2 * np.pi * np.cumsum((13.5 * (1.0 + wander)) / sr)
    am = 1.0 + 0.22 * np.sin(blade_phase) + 0.08 * np.sin(2 * np.pi * 4.5 * t)
    return (0.8 * air / max(rms(air), 1e-9) + 0.3 * hum / max(rms(hum), 1e-9)) * am


def _pressure_cooker(n: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n) / sr
    hiss = _shape(rng.standard_normal(n), sr, lambda f: f / (f + 1500.0))
    hiss = hiss / max(rms(hiss), 1e-9) * (1.0 + 0.25 * np.sin(2 * np.pi * 0.31 * t))
    # whistle pulses: roughly 1 s on, 1.6 s off, with jitter, soft edges
    gate = np.zeros(n)
    pos = rng.uniform(0.2, 0.8)
    while pos < n / sr:
        on = rng.uniform(0.8, 1.3)
        a, b = int(pos * sr), int(min(n / sr, pos + on) * sr)
        edge = min(int(0.04 * sr), (b - a) // 2)
        if b > a:
            seg = np.ones(b - a)
            if edge > 0:
                ramp = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, edge))
                seg[:edge], seg[-edge:] = ramp, ramp[::-1]
            gate[a:b] = seg
        pos += on + rng.uniform(1.2, 2.0)
    freq = 2900.0 + 25.0 * np.sin(2 * np.pi * 6.0 * t) + 40.0 * np.sin(2 * np.pi * 0.9 * t)
    phase = 2 * np.pi * np.cumsum(freq) / sr
    whistle = np.sin(phase) + 0.25 * np.sin(2 * phase) + 0.08 * np.sin(3 * phase)
    breath = _shape(rng.standard_normal(n), sr, lambda f: np.exp(-0.5 * ((f - 3000.0) / 500.0) ** 2))
    breath = breath / max(rms(breath), 1e-9)
    return 0.35 * hiss + gate * (1.0 * whistle / max(rms(whistle), 1e-9) * 1.4 + 0.3 * breath)


_VOWELS = (  # (F1, F2, F3) in Hz
    (700, 1220, 2600), (480, 1900, 2500), (300, 2300, 3000), (500, 950, 2500), (350, 1000, 2400), (550, 1800, 2550),
)
_FRAME, _HOP = 1024, 256


def _talker(n: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n) / sr
    f0 = rng.choice([100.0, 120.0, 175.0, 210.0]) * (1.0 + 0.08 * np.sin(2 * np.pi * rng.uniform(0.4, 1.0) * t + rng.uniform(0, 6.28)))
    f0 = f0 * (1.0 + 0.03 * np.sin(2 * np.pi * 5.5 * t))
    phase = 2 * np.pi * np.cumsum(f0) / sr
    source = np.zeros(n)
    for h in range(1, 45):
        mask = (h * f0) < 4500.0
        source += np.where(mask, np.sin(h * phase) / h, 0.0)
    # syllable table: (start_time, vowel_index or -1 for silence)
    marks, now = [], 0.0
    while now < n / sr + 1.0:
        if rng.random() < 0.22:  # pause between words / sentences
            marks.append((now, -1))
            now += rng.uniform(0.15, 0.5) if rng.random() < 0.8 else rng.uniform(0.6, 1.2)
        else:
            marks.append((now, int(rng.integers(len(_VOWELS)))))
            now += rng.uniform(0.12, 0.28)
    starts = np.array([m[0] for m in marks])
    frame_centres = (np.arange(0, n, _HOP) + _FRAME / 2) / sr
    idx = np.clip(np.searchsorted(starts, frame_centres, side="right") - 1, 0, len(marks) - 1)
    vowel_ids = np.array([marks[i][1] for i in idx])
    formants = np.array([_VOWELS[v] if v >= 0 else (500, 1500, 2500) for v in vowel_ids], dtype=float)
    # glide between neighbouring vowels, and smooth the loudness so syllables have soft edges
    kernel = np.ones(5) / 5.0
    for k in range(3):
        formants[:, k] = np.convolve(formants[:, k], kernel, mode="same")
    loudness = np.convolve((vowel_ids >= 0).astype(float), np.ones(7) / 7.0, mode="same")
    loudness *= 0.7 + 0.3 * np.sin(2 * np.pi * 4.0 * frame_centres + rng.uniform(0, 6.28)) ** 2  # syllable beat

    window = np.hanning(_FRAME)
    padded = np.concatenate([np.zeros(_FRAME), source, np.zeros(_FRAME + _HOP)])
    out = np.zeros(len(padded))
    freqs = np.fft.rfftfreq(_FRAME, 1.0 / sr)
    for i, start in enumerate(range(0, n, _HOP)):
        f1, f2, f3 = formants[i]
        env = (np.exp(-0.5 * ((freqs - f1) / (f1 / 8.0)) ** 2) + 0.6 * np.exp(-0.5 * ((freqs - f2) / (f2 / 10.0)) ** 2)
               + 0.35 * np.exp(-0.5 * ((freqs - f3) / (f3 / 12.0)) ** 2) + 0.02)
        frame = padded[start + _FRAME // 2: start + _FRAME // 2 + _FRAME] * window
        if len(frame) < _FRAME:
            break
        spec = np.fft.rfft(frame) * env * loudness[i]
        out[start + _FRAME // 2: start + _FRAME // 2 + _FRAME] += np.fft.irfft(spec, n=_FRAME) * window
    return out[_FRAME: _FRAME + n]


def _tv_voices(n: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    chatter = sum(_talker(n, sr, rng) * rng.uniform(0.6, 1.0) for _ in range(3))
    # small TV speaker: no deep bass, rolls off above ~6 kHz; plus faint room hiss
    chatter = _shape(chatter, sr, lambda f: (f / (f + 180.0)) / (1.0 + (f / 6000.0) ** 4))
    hiss = _shape(rng.standard_normal(n), sr, lambda f: f / (f + 2000.0)) * 0.03
    return chatter / max(rms(chatter), 1e-9) + hiss


_GENERATORS = {"ceiling_fan": _ceiling_fan, "pressure_cooker": _pressure_cooker, "tv_voices": _tv_voices}


def generate(kind: str, seconds: float = 8.0, sr: int = SAMPLE_RATE, seed: int = 0) -> np.ndarray:
    """Float32 mono noise, RMS 0.1, deterministic, loops without a click."""
    if kind not in _GENERATORS:
        raise ValueError(f"unknown noise kind {kind!r}; choose from {', '.join(NOISE_KINDS)}")
    seconds = min(max(float(seconds), 0.5), MAX_NOISE_SECONDS)
    n = int(seconds * sr) + int(LOOP_CROSSFADE_S * sr)  # the crossfade shortens the result back to `seconds`
    raw = _GENERATORS[kind](n, sr, _rng(kind, seed))
    return _normalise(_make_loopable(raw, sr))


# ------------------------------------------------------------------------------------------------ WAV I/O
def read_wav(data: bytes) -> tuple[np.ndarray, int]:
    """PCM WAV bytes -> (float32 mono in [-1, 1], sample rate). Raises ValueError for anything else."""
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            channels, width, rate, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            raw = w.readframes(frames)
    except (wave.Error, EOFError, OSError) as e:
        raise ValueError(f"not a readable PCM WAV file: {e}") from e
    if width == 2:
        x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 1:
        x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif width == 4:
        x = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"unsupported sample width {width}")
    if channels > 1:
        usable = len(x) - len(x) % channels
        x = x[:usable].reshape(-1, channels).mean(axis=1)
    return x.astype(np.float32), int(rate)


def write_wav(samples: np.ndarray, sr: int = SAMPLE_RATE) -> bytes:
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


def resample(x: np.ndarray, from_rate: int, to_rate: int) -> np.ndarray:
    if from_rate == to_rate or len(x) == 0:
        return x
    m = max(1, int(round(len(x) * to_rate / from_rate)))
    spectrum = np.fft.rfft(x)
    keep = m // 2 + 1
    if keep <= len(spectrum):
        spectrum = spectrum[:keep]
    else:
        spectrum = np.concatenate([spectrum, np.zeros(keep - len(spectrum), dtype=spectrum.dtype)])
    return (np.fft.irfft(spectrum, n=m) * (m / len(x))).astype(np.float32)


TELEPHONE_RATE = 8000
TELEPHONE_BAND = (300.0, 3400.0)


def _mu_law_roundtrip(x: np.ndarray, mu: float = 255.0) -> np.ndarray:
    """G.711 mu-law: compress, quantise to 8 bits, expand (the distortion of a classic phone line)."""
    x = np.clip(x, -1.0, 1.0)
    compressed = np.sign(x) * np.log1p(mu * np.abs(x)) / np.log1p(mu)
    quantised = np.round((compressed + 1.0) * 127.5) / 127.5 - 1.0
    return (np.sign(quantised) * np.expm1(np.abs(quantised) * np.log1p(mu)) / mu).astype(np.float32)


def telephone_line(samples: np.ndarray, rate: int) -> tuple[np.ndarray, int]:
    """Make a clip sound like a narrowband phone call: 300-3400 Hz band, 8 kHz sampling, 8-bit mu-law.
    A SIMULATION of the line (no real call recording is used anywhere, as the challenge rules require)."""
    lo, hi = TELEPHONE_BAND

    def band(freqs: np.ndarray) -> np.ndarray:
        # Smooth 100 Hz skirts instead of a brick wall, so there is no ringing.
        rise = np.clip((freqs - (lo - 100.0)) / 100.0, 0.0, 1.0)
        fall = np.clip(((hi + 100.0) - freqs) / 100.0, 0.0, 1.0)
        return rise * fall

    narrow = _shape(samples.astype(np.float64), rate, band).astype(np.float32)
    narrow = resample(narrow, rate, TELEPHONE_RATE)
    return _mu_law_roundtrip(narrow), TELEPHONE_RATE


# ------------------------------------------------------------------------------------------------ mixing
def _tile(noise: np.ndarray, length: int, offset: int = 0) -> np.ndarray:
    if len(noise) == 0:
        raise ValueError("empty noise")
    idx = (np.arange(length) + offset) % len(noise)
    return noise[idx]


def mix_at_snr(speech: np.ndarray, noise: np.ndarray, snr_db: float, *, offset: int = 0) -> np.ndarray:
    """Add `noise` (looped) to `speech` so that 20*log10(rms(speech)/rms(noise_added)) == snr_db.

    SNR is measured over the whole clip, silence included, so every clip in a benchmark gets the same
    definition. The result is scaled down only if it would clip (SNR is unchanged by that)."""
    p_speech = rms(speech)
    if p_speech < 1e-6:
        raise ValueError("cannot set a signal-to-noise ratio on silent audio")
    n = _tile(noise, len(speech), offset).astype(np.float64)
    n *= (p_speech / (10.0 ** (snr_db / 20.0))) / max(rms(n), 1e-12)
    out = speech.astype(np.float64) + n
    peak = float(np.max(np.abs(out)))
    if peak > 0.99:
        out *= 0.99 / peak
    return out.astype(np.float32)


def mix_with_gain(speech: np.ndarray, noise: np.ndarray, gain: float, *, offset: int = 0) -> np.ndarray:
    """What the browser does: speech + gain * noise (noise is RMS 0.1), clipped to [-1, 1]."""
    return np.clip(speech + gain * _tile(noise, len(speech), offset), -1.0, 1.0).astype(np.float32)


def noise_info() -> list[dict]:
    return [{"kind": k, "label": NOISE_LABELS[k]} for k in NOISE_KINDS]
