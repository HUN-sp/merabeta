"""The Hindi demo pack must speak Hindi and show English.

Regression for a content bug (docs/REVIEW.md, P0 #1): 27 help/simple lines of four scenarios had
Marwadi words in the spoken text and half-Devanagari captions. The older "written surfaces are
Devanagari-free" test only covered the lines the leave-approval story plays.
"""
import json
import re
from pathlib import Path

PACK = Path(__file__).resolve().parents[2] / "languages" / "hindi.json"
DEVANAGARI = re.compile("[ऀ-ॿ]")
# Marwadi markers that do not occur in standard Hindi. "ळ" (retroflex LLA) is not a Hindi letter.
MARWADI_MARKERS = ["ळ", "कोनी", "जठे", "वठे", "रयो", "उण ", "करणो", "मती"]


def _lines():
    return json.loads(PACK.read_text(encoding="utf-8"))["lines"]


def test_every_hindi_caption_is_english():
    bad = {k: v["caption"] for k, v in _lines().items() if DEVANAGARI.search(v.get("caption", ""))}
    assert not bad, f"captions with Devanagari: {bad}"


def test_no_marwadi_in_hindi_spoken_lines():
    bad = {k: v["text"] for k, v in _lines().items() if any(m in v["text"] for m in MARWADI_MARKERS)}
    assert not bad, f"Marwadi words in the Hindi pack: {bad}"
