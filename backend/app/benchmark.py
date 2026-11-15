"""Household-noise benchmark for the Noise Canceller award.

Takes test clips, mixes each with every noise type at several signal-to-noise levels, sends them to
speech-to-text, scores word accuracy and intent accuracy, and writes a results table.

Three modes (see scripts/noise_benchmark.py):
  dry-run  (default)  prints how many API calls it WOULD make; sends and spends nothing
  --mock              runs the whole pipeline with the mock client (scripted transcripts, no network).
                      The table contains NO accuracy numbers, because mock transcripts say nothing about
                      recognition quality.
  --live              spends credits. Needs LIVE_APIS=true, a key, a call limit, and real clips.

RULE: this module never invents a number. A number appears in a results table only if it was measured by a
live run, and every table is labelled with its date and settings.

Intent accuracy here means: after noise, does the transcript still trigger the same pack-keyword class
(DELEGATE_ACTION_TO_AI / DISTRESS / HELP) that the clean reference does? That is the safety-critical first
layer of the brain (keywords before Groq). It makes no Groq calls.
"""
from __future__ import annotations

import json
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import noise as noise_mod
from .audio_input import inspect_wav
from .brain import INTENT_DELEGATE, INTENT_DISTRESS, normalize, phrase_matches
from .cleanup import CleanupConfig, clean
from .errors import ApiError
from .gnani import STT_MODEL, GnaniClient
from .languages import LanguagePack
from .redact import Redactor

DEFAULT_SNRS = (20.0, 10.0, 5.0, 0.0)
INTENT_HELP = "HELP"
INTENT_CLASSES = (INTENT_DELEGATE, INTENT_DISTRESS, INTENT_HELP)
MOCK_CELL = "n/a (mock)"
SPEECH_FILE = "clips.json"


# ------------------------------------------------------------------------------------------------ plan
@dataclass(frozen=True)
class Clip:
    id: str
    reference: str
    intent: str          # one of INTENT_CLASSES
    path: Path | None = None
    needs_conversion: bool = False   # reference typed in English letters; convert to the script STT writes first
    wav: bytes | None = field(default=None, repr=False)

    def audio(self) -> bytes:
        return self.wav if self.wav is not None else Path(self.path).read_bytes()  # type: ignore[arg-type]


@dataclass(frozen=True)
class Condition:
    noise: str | None    # None = clean baseline
    snr_db: float | None
    telephone: bool = False   # then passed through a simulated 8 kHz phone line AFTER the noise is mixed in

    @property
    def label(self) -> str:
        base = "clean" if self.noise is None else f"{self.noise}@{self.snr_db:g}dB"
        return f"phone:{base}" if self.telephone else base


def build_conditions(noises: list[str], snrs: list[float], include_clean: bool = True,
                     telephone: bool = False) -> list[Condition]:
    conditions = [Condition(None, None, telephone)] if include_clean else []
    conditions += [Condition(n, float(s), telephone) for n in noises for s in snrs]
    return conditions


@dataclass(frozen=True)
class Plan:
    clips: int
    conditions: int
    repeats: int = 1

    @property
    def stt_calls(self) -> int:
        return self.clips * self.conditions * self.repeats

    # The benchmark scores intent with the pack's keywords, so it never calls Groq or synthesises speech.
    groq_calls = 0
    tts_calls = 0

    @property
    def live_calls(self) -> int:
        return self.stt_calls + self.groq_calls + self.tts_calls


# ------------------------------------------------------------------------------------------------ clips
def load_manifest(directory: Path) -> list[Clip]:
    """`<directory>/clips.json`: [{"file": "a.wav", "reference": "...", "intent": "HELP"}, ...]"""
    manifest = Path(directory) / SPEECH_FILE
    entries = json.loads(manifest.read_text(encoding="utf-8"))
    clips = []
    for i, e in enumerate(entries):
        intent = e.get("intent", INTENT_HELP)
        if intent not in INTENT_CLASSES:
            raise ValueError(f"{manifest}: clip {i} has intent {intent!r}; use one of {', '.join(INTENT_CLASSES)}")
        path = Path(directory) / e["file"]
        if not path.is_file():
            raise ValueError(f"{manifest}: clip file not found: {path}")
        clips.append(Clip(id=Path(e["file"]).stem, reference=str(e["reference"]), intent=intent, path=path,
                          needs_conversion=bool(e.get("needs_conversion"))))
    if not clips:
        raise ValueError(f"{manifest} lists no clips")
    return clips


def make_mock_clips(pack: LanguagePack, limit_each: int = 3) -> list[Clip]:
    """Placeholder clips (generated beeps) whose references are the pack's own phrases.
    They exercise the pipeline; they are NOT speech and say nothing about recognition."""
    from .mock import DEFAULT_SCRIPT, make_wav

    items: list[tuple[str, str]] = [(DEFAULT_SCRIPT[0], INTENT_HELP)]   # app code holds no spoken lines of its own
    items += [(p, INTENT_DELEGATE) for p in pack.delegate_phrases[:limit_each]]
    items += [(p, INTENT_DISTRESS) for p in pack.distress_phrases[:limit_each]]
    return [
        Clip(id=f"mock{i:02d}", reference=text, intent=intent, wav=make_wav(text, 16000))
        for i, (text, intent) in enumerate(items)
    ]


# ------------------------------------------------------------------------------------------------ scoring
def _words(text: str) -> list[str]:
    return normalize(text).split()


def edit_distance(ref: list[str], hyp: list[str]) -> int:
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i]
        for j, h in enumerate(hyp, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h)))
        prev = cur
    return prev[-1]


def word_errors(reference: str, hypothesis: str) -> tuple[int, int]:
    """(word edits, reference word count) after normalisation."""
    ref, hyp = _words(reference), _words(hypothesis)
    return edit_distance(ref, hyp), len(ref)


def classify_intent(pack: LanguagePack, text: str) -> str:
    norm = normalize(text)
    if phrase_matches(norm, pack.delegate_phrases):
        return INTENT_DELEGATE
    if phrase_matches(norm, pack.distress_phrases):
        return INTENT_DISTRESS
    return INTENT_HELP


@dataclass
class ClipResult:
    clip: str
    condition: str
    hypothesis: str = ""
    error: str | None = None
    edits: int = 0
    ref_words: int = 0
    intent_expected: str = ""
    intent_got: str = ""


@dataclass
class Row:
    condition: str
    noise: str | None
    snr_db: float | None
    clips: int
    errors: int
    word_accuracy: float | None
    intent_accuracy: float | None


def aggregate(results: list[ClipResult], conditions: list[Condition], *, scored: bool) -> list[Row]:
    rows = []
    for c in conditions:
        mine = [r for r in results if r.condition == c.label]
        ok = [r for r in mine if r.error is None]
        word_acc = intent_acc = None
        if scored and ok:
            total_ref = sum(r.ref_words for r in ok)
            word_acc = max(0.0, 1.0 - sum(r.edits for r in ok) / total_ref) if total_ref else None
            intent_acc = sum(r.intent_got == r.intent_expected for r in ok) / len(ok)
        rows.append(Row(c.label, c.noise, c.snr_db, len(mine), len(mine) - len(ok), word_acc, intent_acc))
    return rows


# ------------------------------------------------------------------------------------------------ running
def mixed_audio(clip: Clip, cond: Condition, noises: dict[str, np.ndarray], *, cleanup: bool,
                cfg: CleanupConfig = CleanupConfig()) -> bytes:
    """The clip as it is sent to speech-to-text under `cond` (optionally cleaned up afterwards)."""
    samples, rate = noise_mod.read_wav(clip.audio())
    if cond.noise is not None:
        bed = noise_mod.resample(noises[cond.noise], noise_mod.SAMPLE_RATE, rate)
        offset = zlib.crc32(f"{clip.id}|{cond.label}".encode()) % max(1, len(bed))
        samples = noise_mod.mix_at_snr(samples, bed, cond.snr_db or 0.0, offset=offset)
    if cond.telephone:   # the room noise reaches the phone's microphone first, then goes down the line
        samples, rate = noise_mod.telephone_line(samples, rate)
    if cleanup:
        samples = clean(samples, rate, cfg)
    return noise_mod.write_wav(samples, rate)


async def run(
    clips: list[Clip],
    conditions: list[Condition],
    gnani: GnaniClient,
    pack: LanguagePack,
    *,
    live: bool,
    cleanup: bool = False,
    repeats: int = 1,
    seed: int = 0,
    progress=lambda done, total: None,
) -> tuple[list[ClipResult], int]:
    """Send every (clip, condition) to speech-to-text. Returns (results, calls_made)."""
    redactor = Redactor(pack.redaction.secret_words, pack.redaction.digit_words)
    noises = {k: noise_mod.generate(k, 8.0, noise_mod.SAMPLE_RATE, seed)
              for k in {c.noise for c in conditions if c.noise}}
    results: list[ClipResult] = []
    total = len(clips) * len(conditions) * repeats
    done = calls = 0
    for clip in clips:
        check = inspect_wav(clip.audio())
        for cond in conditions:
            for _ in range(repeats):
                done += 1
                res = ClipResult(clip.id, cond.label, intent_expected=clip.intent)
                if not check.ok:
                    res.error = check.problem
                else:
                    try:
                        audio = mixed_audio(clip, cond, noises, cleanup=cleanup)
                        calls += 1
                        heard = await gnani.transcribe(
                            audio, pack.stt.language_code,
                            keyterms=pack.stt.keyterms or None,
                            substitution_map=[r.model_dump() for r in pack.stt.substitution_map] or None,
                            fmt=pack.stt.format,
                        )
                        if live:  # scores are only meaningful for real recognition
                            res.edits, res.ref_words = word_errors(clip.reference, heard)
                            res.intent_got = classify_intent(pack, heard)
                        # What is written to the results file is redacted like everything else that leaves the phone.
                        res.hypothesis = redactor.redact(heard)
                    except ApiError as e:
                        res.error = type(e).__name__
                        if type(e).__name__ == "LiveCallLimitError":
                            results.append(res)
                            return results, calls
                results.append(res)
                progress(done, total)
    return results, calls


# ------------------------------------------------------------------------------------------------ output
def _pct(value: float | None, mock: bool) -> str:
    if mock:
        return MOCK_CELL
    return "-" if value is None else f"{value * 100:.1f}%"


def render_markdown(
    rows: list[Row], *, mode: str, pack: LanguagePack, plan: Plan, calls_made: int, cleanup: bool,
    clip_source: str, when: datetime, seed: int, errors: int,
) -> str:
    mock = mode != "live"
    title = ("# Noise benchmark: MOCK RUN (no accuracy numbers)" if mock else "# Noise benchmark: LIVE RUN")
    lines = [
        title, "",
        f"- Date (UTC): {when.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- Mode: {mode}" + ("  (scripted transcripts, nothing was recognised: accuracy cells are intentionally empty)" if mock else ""),
        f"- Speech-to-text: {STT_MODEL}, language_code `{pack.stt.language_code}`, format `{pack.stt.format}`, "
        f"{len(pack.stt.keyterms)} keyterms, {len(pack.stt.substitution_map)} substitution rules (pack `{pack.pack_id}`)",
        f"- Audio cleanup (high-pass 100 Hz + noise gate): {'ON' if cleanup else 'off'}",
        f"- Noise: generated in code (backend/app/noise.py v{noise_mod.GENERATOR_VERSION}, seed {seed}); "
        "SNR = speech RMS / added-noise RMS over the whole clip",
        *(["- Phone line: SIMULATED in code after the noise is mixed in: 300-3400 Hz band, 8 kHz sampling, 8-bit "
           "G.711 mu-law (no real call audio is used)"] if any(r.condition.startswith("phone:") for r in rows) else []),
        f"- Clips: {plan.clips} ({clip_source}); conditions: {plan.conditions}; repeats: {plan.repeats}",
        f"- Speech-to-text calls made: {calls_made}" + ("  (mock: no network, no credits)" if mock else ""),
        f"- Calls that failed or were skipped: {errors}",
        "",
        "| Noise | SNR (dB) | Clips | Word accuracy | Intent accuracy | Failed |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        noise_name = noise_mod.NOISE_LABELS.get(r.noise or "", "None (clean)")
        if r.condition.startswith("phone:"):
            noise_name = f"Phone line (8 kHz) + {noise_name}"
        snr = "-" if r.snr_db is None else f"{r.snr_db:g}"
        lines.append(f"| {noise_name} | {snr} | {r.clips} | {_pct(r.word_accuracy, mock)} | "
                     f"{_pct(r.intent_accuracy, mock)} | {r.errors} |")
    lines += ["", "Word accuracy = 1 - (word edits / reference words), pooled over the clips in the row. "
              "Intent accuracy = share of clips whose transcript triggers the same pack-keyword class as the reference "
              "(delegate / distress / ordinary help)."]
    return "\n".join(lines) + "\n"


def write_results(out_dir: Path, markdown: str, payload: dict, mode: str, when: datetime) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{when.strftime('%Y%m%d-%H%M%S')}-{mode}"
    (out_dir / f"{stem}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    path = out_dir / f"{stem}.md"
    path.write_text(markdown, encoding="utf-8")
    return path


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)
