"""Safety checks on a recording BEFORE it is sent to speech-to-text (and before it costs a live call).

- empty / header-only / all-silent audio       -> problem "audio_empty"   (no call is made)
- not a readable PCM WAV                       -> problem "audio_invalid" (no call is made)
- bigger than the byte limit                   -> problem "audio_too_large"
- longer than 30 s (Gnani's REST limit)        -> the FIRST 30 s are kept and `trimmed` is set
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .noise import read_wav, rms, write_wav

SILENCE_PEAK = 1.0 / 2000.0  # below this the whole clip is treated as silence (about -66 dBFS)


@dataclass
class AudioCheck:
    ok: bool
    problem: str | None = None       # audio_empty | audio_invalid | audio_too_large
    wav: bytes = b""                 # what to send on (possibly trimmed)
    seconds: float = 0.0             # length of what will be sent
    original_seconds: float = 0.0
    trimmed: bool = False


def inspect_wav(data: bytes, *, max_seconds: float = 30.0, max_bytes: int = 10 * 1024 * 1024) -> AudioCheck:
    if not data or len(data) <= 44:
        return AudioCheck(False, "audio_empty")
    if len(data) > max_bytes:
        return AudioCheck(False, "audio_too_large")
    try:
        samples, rate = read_wav(data)
    except ValueError:
        return AudioCheck(False, "audio_invalid")
    if rate < 8000 or rate > 48000:
        return AudioCheck(False, "audio_invalid")
    if len(samples) == 0 or float(np.max(np.abs(samples))) < SILENCE_PEAK or rms(samples) == 0.0:
        return AudioCheck(False, "audio_empty")
    original = len(samples) / rate
    if original > max_seconds:
        keep = int(max_seconds * rate)
        return AudioCheck(True, None, write_wav(samples[:keep], rate), keep / rate, original, True)
    return AudioCheck(True, None, data, original, original, False)
