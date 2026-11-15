"""Disk cache for synthesized audio, keyed by SHA-256 of text + model + voice."""
from __future__ import annotations

import hashlib
from pathlib import Path


def cache_key(text: str, model: str, voice: str) -> str:
    h = hashlib.sha256()
    for part in (text, model, voice):
        h.update(part.encode("utf-8"))
        h.update(b"\x00")  # separator so ("ab","c") != ("a","bc")
    return h.hexdigest()


class AudioCache:
    def __init__(self, directory: Path):
        self.directory = directory

    def path_for(self, key: str) -> Path:
        return self.directory / f"{key}.wav"

    def get(self, key: str) -> bytes | None:
        p = self.path_for(key)
        return p.read_bytes() if p.is_file() else None

    def put(self, key: str, audio: bytes) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        tmp = self.path_for(key).with_suffix(".tmp")
        tmp.write_bytes(audio)
        tmp.replace(self.path_for(key))
