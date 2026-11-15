import json
import re
from pathlib import Path

import pytest

from app.config import PROJECT_ROOT
from app.languages import LanguagePackError, load_all, load_pack

LANG_DIR = PROJECT_ROOT / "languages"


def good():
    return json.loads((LANG_DIR / "hindi.json").read_text(encoding="utf-8"))


def write(tmp_path, data, name="hindi.json"):
    p = tmp_path / name
    p.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


def test_shipped_packs_are_valid_and_marked_for_review():
    packs = load_all(LANG_DIR)
    assert set(packs) == {"marwadi-hindi", "hindi"}
    assert packs["marwadi-hindi"].kind == "dialect"
    assert packs["marwadi-hindi"].stt.language_code == "hi-IN,gu-IN,en-IN"
    for p in packs.values():
        assert p.needs_review_count() == len(p.lines)  # all placeholders until a speaker checks


def _mutated(fn):
    d = good()
    fn(d)
    return d


BROKEN = {
    "missing refusal": lambda d: d["lines"].pop("refusal"),
    "no distress phrases": lambda d: d.update(distress_phrases=[]),
    "gloss in replacement": lambda d: d["stt"].update(
        substitution_map=[{"patterns": ["koni"], "replacement": "कोनी (नहीं)"}]
    ),
    "unsupported language code": lambda d: d["stt"].update(language_code="mwr-IN"),
    "too many codes": lambda d: d["stt"].update(language_code="hi-IN,en-IN,gu-IN,bn-IN,ta-IN"),
    "too many substitution rules": lambda d: d["stt"].update(
        substitution_map=[{"patterns": ["a"], "replacement": "b"}] * 11
    ),
    "line missing needs_review": lambda d: d["lines"].update(refusal={"text": "x"}),
    "misspelled key": lambda d: d.update(distres_phrases=["x"]),
    "bad kind": lambda d: d.update(kind="other"),
    "missing relation": lambda d: d["relation_words"].pop("mother"),
}


@pytest.mark.parametrize("name", list(BROKEN))
def test_broken_packs_are_rejected(tmp_path, name):
    with pytest.raises(LanguagePackError):
        load_pack(write(tmp_path, _mutated(BROKEN[name])))


def test_pack_id_must_match_filename_and_json_must_parse(tmp_path):
    with pytest.raises(LanguagePackError, match="match the file name"):
        load_pack(write(tmp_path, good(), name="other.json"))
    with pytest.raises(LanguagePackError, match="not valid JSON"):
        load_pack(write(tmp_path, "{not json"))
    with pytest.raises(LanguagePackError, match="not found"):
        load_pack(Path(tmp_path) / "nope.json")


def test_load_all_fails_loudly_on_one_bad_pack(tmp_path):
    write(tmp_path, good())
    write(tmp_path, "{}", name="bad.json")
    with pytest.raises(LanguagePackError):
        load_all(tmp_path)


def test_app_code_contains_no_spoken_lines():
    """Pack content stays in data files: no Devanagari in non-mock application code."""
    for py in (PROJECT_ROOT / "backend" / "app").glob("*.py"):
        if py.name == "mock.py":
            continue
        assert not re.search(r"[ऀ-ॿ]", py.read_text(encoding="utf-8")), py.name


# ---------------------------------------------------------------- Marwadi phrases from the user's own list (Session 6)
@pytest.mark.parametrize("said,expected", [
    ("मने डर लागे", "DISTRESS"),
    ("म्हारे समझ सूं बाहर है", "DISTRESS"),
    ("मूं ना कर सकूं", "DISTRESS"),
    ("मने तो कुछ दिखे ही कोनी", "DISTRESS"),
    ("पासवर्ड तो मने याद कोनी", "DISTRESS"),
    ("धीरे धीरे बता, इत्ती तेजी सूं समझ कोनी आवे", "DISTRESS"),
    ("ओड़ दे", "DISTRESS"),
    ("तू ही कर देजे", "DELEGATE_ACTION_TO_AI"),
    ("बेटा तू कर दे", "DELEGATE_ACTION_TO_AI"),
    ("tu hi kar deje", "DELEGATE_ACTION_TO_AI"),
    ("तू ही करते भाई।", "DELEGATE_ACTION_TO_AI"),          # how Gnani actually wrote one real recording of "tu hi kar de"
    # ordinary requests must NOT trigger the safety paths
    ("आवाज थोड़ी तेज कर दे", None),
    ("यो फोन आपे ही बंद हो गयो", None),
    ("तू आजे जद ही कर देजे", None),
])
def test_marwadi_phrases_from_the_users_list_hit_the_right_safety_class(packs, said, expected):
    from app.brain import normalize, phrase_matches

    pack = packs["marwadi-hindi"]
    norm = normalize(said)
    got = ("DELEGATE_ACTION_TO_AI" if phrase_matches(norm, pack.delegate_phrases)
           else "DISTRESS" if phrase_matches(norm, pack.distress_phrases) else None)
    assert got == expected


def test_marwadi_stt_settings_respect_the_api_limits_and_the_no_gloss_rule(packs):
    stt = packs["marwadi-hindi"].stt
    assert len(stt.keyterms) <= 200 and len(set(stt.keyterms)) == len(stt.keyterms)
    assert len(stt.substitution_map) <= 10
    assert all(not any(c in r.replacement for c in "()[]{}") for r in stt.substitution_map)
