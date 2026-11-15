"""Mock-mode helpers: scripted speech-to-text and generated WAVs. No network."""
from __future__ import annotations

import io
import math
import struct
import wave
from itertools import cycle

# Synthetic lines a parent might say. Session 2 may replace the script per test.
DEFAULT_SCRIPT = [
    "बेटा यो मैसेज कैसे खोलूँ",
    "कठे है बटन",
    "समझ कोनी आवे",
]


class MockStt:
    def __init__(self, script: list[str] | None = None):
        self._script = cycle(script or DEFAULT_SCRIPT)

    def next_text(self) -> str:
        return next(self._script)


def make_wav(text: str = "", sample_rate: int = 16000) -> bytes:
    """Short beep whose length loosely follows the text length (0.3s - 2s)."""
    seconds = min(2.0, max(0.3, len(text) * 0.03))
    n = int(sample_rate * seconds)
    frames = b"".join(
        struct.pack("<h", int(6000 * math.sin(2 * math.pi * 440 * i / sample_rate))) for i in range(n)
    )
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(frames)
    return buf.getvalue()


def mock_embedding() -> dict:
    return {"embedding": "MOCK_EMBEDDING", "shape": [1, 768], "dtype": "torch.bfloat16"}
