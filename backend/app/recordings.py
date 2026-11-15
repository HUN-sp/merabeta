"""Record-your-own-voice-files: the reference voice (for cloning) and the benchmark test sentences.

The browser records and sends a WAV; this module checks it and saves it where the rest of the project looks for it:
  reference_voice.wav            the voice to clone (5-30 s), project folder
  inputs/benchmark/<n>.wav       short test sentences for the noise benchmark
  inputs/benchmark/clips.json    the index the benchmark reads (file, what was said, what kind of sentence)
All of it is git-ignored. File names are chosen HERE (never taken from the browser), so nothing can be written
outside those two places.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .audio_input import inspect_wav
from .benchmark import INTENT_CLASSES, INTENT_DELEGATE, INTENT_DISTRESS, INTENT_HELP, SPEECH_FILE
from .noise import read_wav, write_wav

REFERENCE_MIN_S = 5.0
REFERENCE_MAX_S = 30.0
CLIP_MIN_S = 1.0
CLIP_MAX_S = 30.0
MAX_TEXT_CHARS = 300
RECOMMENDED_CLIPS = 10
_PREFIX = {INTENT_HELP: "help", INTENT_DELEGATE: "daba", INTENT_DISTRESS: "darr"}
_DEVANAGARI = re.compile("[" + chr(0x0900) + "-" + chr(0x097F) + "]")  # any Devanagari letter or sign
_CLIP_ID = re.compile(r"^(help|daba|darr)\d{1,3}$")

INTENT_LABELS = {
    INTENT_HELP: "Asks for help",
    INTENT_DELEGATE: "Asks the AI to do it for her",
    INTENT_DISTRESS: "Scared or confused",
}


class RecordingError(Exception):
    """A problem the person recording can fix. The message is plain English and is shown to them."""


@dataclass
class Saved:
    seconds: float
    path: Path
    sample_rate: int


def _wav_facts(data: bytes) -> tuple[float, int]:
    samples, rate = read_wav(data)
    return len(samples) / rate, rate


def _check(data: bytes, min_s: float, max_s: float, what: str) -> tuple[float, int]:
    check = inspect_wav(data, max_seconds=10_000, max_bytes=40 * 1024 * 1024)
    if not check.ok:
        reasons = {
            "audio_empty": "That recording is silent or empty. Check that the right microphone is selected and try again.",
            "audio_invalid": "That is not a readable WAV recording. Please record again.",
            "audio_too_large": "That recording is too large. Please record a shorter one.",
        }
        raise RecordingError(reasons.get(check.problem or "", "That recording could not be used."))
    seconds, rate = _wav_facts(data)
    if seconds < min_s:
        raise RecordingError(f"{what} must be at least {min_s:g} seconds; this one is {seconds:.1f} s. Please record a little longer.")
    if seconds > max_s:
        raise RecordingError(f"{what} can be at most {max_s:g} seconds; this one is {seconds:.0f} s. Please record a shorter one.")
    return seconds, rate


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


class RecordingStore:
    def __init__(self, reference_path: Path, benchmark_dir: Path):
        self.reference_path = Path(reference_path)
        self.benchmark_dir = Path(benchmark_dir)

    # ------------------------------------------------------------------ reference voice
    def save_reference(self, data: bytes) -> Saved:
        seconds, rate = _check(data, REFERENCE_MIN_S, REFERENCE_MAX_S, "The reference voice")
        data = normalise_for_storage(data)
        if self.reference_path.is_file():  # never destroy the previous take
            previous = self.reference_path.with_name(self.reference_path.stem + ".previous.wav")
            previous.write_bytes(self.reference_path.read_bytes())
        _atomic_write(self.reference_path, data)
        return Saved(seconds, self.reference_path, rate)

    def delete_reference(self) -> bool:
        if self.reference_path.is_file():
            self.reference_path.unlink()
            return True
        return False

    # ------------------------------------------------------------------ benchmark clips
    @property
    def manifest_path(self) -> Path:
        return self.benchmark_dir / SPEECH_FILE

    def _read_manifest(self) -> list[dict]:
        try:
            entries = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            return [e for e in entries if isinstance(e, dict) and "file" in e] if isinstance(entries, list) else []
        except (OSError, ValueError):
            return []

    def _write_manifest(self, entries: list[dict]) -> None:
        _atomic_write(self.manifest_path, json.dumps(entries, ensure_ascii=False, indent=2).encode("utf-8"))

    def add_clip(self, data: bytes, intent: str, said: str) -> dict:
        if intent not in INTENT_CLASSES:
            raise RecordingError(f"Choose what kind of sentence this is: {', '.join(INTENT_CLASSES)}.")
        said = " ".join(said.split())
        if not said:
            raise RecordingError("Type the exact words you said, so the test knows what the right answer is.")
        if len(said) > MAX_TEXT_CHARS:
            raise RecordingError(f"Please keep the sentence under {MAX_TEXT_CHARS} characters.")
        seconds, rate = _check(data, CLIP_MIN_S, CLIP_MAX_S, "A test sentence")
        data = normalise_for_storage(data)
        entries = self._read_manifest()
        used = {e["file"] for e in entries}
        n = 1
        while f"{_PREFIX[intent]}{n}.wav" in used or (self.benchmark_dir / f"{_PREFIX[intent]}{n}.wav").exists():
            n += 1
        name = f"{_PREFIX[intent]}{n}.wav"
        _atomic_write(self.benchmark_dir / name, data)
        entry = {
            "file": name, "reference": said, "intent": intent,
            # English letters are fine to type, but the benchmark compares words with what Gnani writes (Devanagari),
            # so a reference with no Devanagari must be converted before a live run.
            "needs_conversion": not _DEVANAGARI.search(said),
        }
        entries.append(entry)
        self._write_manifest(entries)
        return {**entry, "id": name[:-4], "seconds": round(seconds, 1), "sample_rate": rate}

    def clip_path(self, clip_id: str) -> Path | None:
        if not _CLIP_ID.fullmatch(clip_id):
            return None
        path = self.benchmark_dir / f"{clip_id}.wav"
        return path if path.is_file() else None

    def delete_clip(self, clip_id: str) -> bool:
        path = self.clip_path(clip_id)
        if path is None:
            return False
        path.unlink()
        self._write_manifest([e for e in self._read_manifest() if e.get("file") != f"{clip_id}.wav"])
        return True

    # ------------------------------------------------------------------ overview
    def overview(self, embedding_exists: bool = False) -> dict:
        reference: dict = {"exists": False}
        if self.reference_path.is_file():
            try:
                seconds, rate = _wav_facts(self.reference_path.read_bytes())
                reference = {"exists": True, "seconds": round(seconds, 1), "sample_rate": rate,
                             "has_previous": self.reference_path.with_name(self.reference_path.stem + ".previous.wav").is_file()}
            except ValueError:
                reference = {"exists": True, "seconds": None, "unreadable": True}
        clips = []
        for e in self._read_manifest():
            path = self.benchmark_dir / e["file"]
            if not path.is_file():
                continue
            try:
                seconds, _ = _wav_facts(path.read_bytes())
            except ValueError:
                seconds = None
            clips.append({
                "id": Path(e["file"]).stem, "file": e["file"], "reference": e.get("reference", ""),
                "intent": e.get("intent", INTENT_HELP), "needs_conversion": bool(e.get("needs_conversion")),
                "seconds": None if seconds is None else round(seconds, 1),
            })
        counts = {k: sum(1 for c in clips if c["intent"] == k) for k in INTENT_CLASSES}
        return {
            "reference": reference, "clips": clips, "counts": counts, "recommended_clips": RECOMMENDED_CLIPS,
            "limits": {"reference_seconds": [REFERENCE_MIN_S, REFERENCE_MAX_S], "clip_seconds": [CLIP_MIN_S, CLIP_MAX_S]},
            "intents": [{"value": k, "label": INTENT_LABELS[k]} for k in INTENT_CLASSES],
            # An older voice embedding was made from a previous reference recording and must be rebuilt in Session 6.
            "embedding_exists": embedding_exists,
        }


def normalise_for_storage(data: bytes) -> bytes:
    """Re-encode as plain 16-bit mono PCM WAV (whatever the browser sent), keeping the sample rate."""
    samples, rate = read_wav(data)
    return write_wav(samples, rate)
