"""Real speech-to-text probe: send your recorded clips to Gnani with different language settings and compare.

  LIVE_APIS=true python scripts/stt_probe.py                 # uses inputs/benchmark (CLEAN clips, no added noise)
  LIVE_APIS=true python scripts/stt_probe.py --pack hindi

REAL calls: clips x settings. Refuses without LIVE_APIS=true, a key and LIVE_CALL_LIMIT. Writes a dated table to
data/benchmark/results/ (transcripts redacted). Numbers are a small exploratory check on YOUR clips, not a benchmark.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import benchmark as bm  # noqa: E402
from app.config import Settings  # noqa: E402
from app.credit_guard import CreditGuard  # noqa: E402
from app.errors import ApiError  # noqa: E402
from app.gnani import GnaniClient  # noqa: E402
from app.languages import load_all  # noqa: E402
from app.redact import Redactor  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pack", default="marwadi-hindi")
    ap.add_argument("--clips", type=Path, default=ROOT / "inputs" / "benchmark")
    args = ap.parse_args()
    env = Settings.from_env()
    problems = []
    if not env.live_apis:
        problems.append("LIVE_APIS is not true (set it for this run only)")
    if not env.gnani_api_key:
        problems.append("GNANI_API_KEY is not set")
    if env.live_call_limit is None:
        problems.append("LIVE_CALL_LIMIT is not set")
    if not (args.clips / bm.SPEECH_FILE).is_file():
        problems.append(f"no clips in {args.clips}")
    if problems:
        print("REFUSING:", "; ".join(problems))
        return 2

    pack = load_all(env.languages_dir)[args.pack]
    clips = bm.load_manifest(args.clips)
    base_terms = pack.stt.keyterms or None
    base_subs = [r.model_dump() for r in pack.stt.substitution_map] or None
    hint = pack.stt.language_code
    # (label, language_code, format, keyterms, substitution_map)
    settings = [
        (f"pack default ({hint}, {pack.stt.format}, keyterms+subs)", hint, pack.stt.format, base_terms, base_subs),
        ("hi-IN,en-IN + keyterms+subs", "hi-IN,en-IN", pack.stt.format, base_terms, base_subs),
        ("indic-auto + keyterms+subs", "indic-auto", pack.stt.format, base_terms, base_subs),
        ("hi-IN only + keyterms+subs", "hi-IN", pack.stt.format, base_terms, base_subs),
        (f"pack default hint, NO keyterms/subs", hint, pack.stt.format, None, None),
        (f"pack default hint, codemix", hint, "codemix", base_terms, base_subs),
    ]
    guard = CreditGuard(env.live_calls_path, env.live_call_limit, env.live_call_warn_fraction)
    total = len(clips) * len(settings)
    if not guard.can_afford(total):
        print(f"REFUSING: needs {total} calls, only {guard.remaining()} remain under the limit")
        return 2
    print(f"{len(clips)} clips x {len(settings)} settings = {total} live speech-to-text calls (used so far {guard.used}, limit {env.live_call_limit})")
    redactor = Redactor(pack.redaction.secret_words, pack.redaction.digit_words)

    async def go():
        gnani = GnaniClient(replace(env, offline_demo=False), guard=guard)
        rows = []
        try:
            for label, lang, fmt, terms, subs in settings:
                per = []
                for clip in clips:
                    try:
                        heard = await gnani.transcribe(clip.audio(), lang, keyterms=terms, substitution_map=subs, fmt=fmt,
                                                       filename=f"{clip.id}.wav")
                        err = None
                    except ApiError as e:
                        heard, err = "", f"{type(e).__name__}: {e}"
                    per.append({"clip": clip.id, "reference": clip.reference, "expected_intent": clip.intent,
                                "heard": redactor.redact(heard), "intent_got": bm.classify_intent(pack, heard), "error": err,
                                "scorable": not clip.needs_conversion,
                                "edits": bm.word_errors(clip.reference, heard)[0] if not clip.needs_conversion else None,
                                "ref_words": bm.word_errors(clip.reference, heard)[1] if not clip.needs_conversion else None})
                rows.append({"setting": label, "language_code": lang, "format": fmt, "keyterms": bool(terms), "substitution": bool(subs), "clips": per})
        finally:
            await gnani.aclose()
        return rows

    rows = asyncio.run(go())
    when = bm.utc_now()
    lines = [f"# Speech-to-text probe: LIVE, clean clips (no added noise)", "",
             f"- Date (UTC): {when.strftime('%Y-%m-%d %H:%M:%S')}", f"- Pack: {pack.pack_id}; model prisma-v3.0; {len(clips)} real clips from {args.clips}",
             "- Small exploratory check on a handful of clips: it shows what works on THIS voice, it is not a benchmark.", "",
             "| Setting | Word accuracy (clips with Devanagari reference) | Intent class right | Errors |", "|---|---|---|---|"]
    for r in rows:
        sc = [c for c in r["clips"] if c["scorable"] and c["error"] is None]
        tot_ref = sum(c["ref_words"] for c in sc)
        acc = f"{max(0.0, 1 - sum(c['edits'] for c in sc) / tot_ref) * 100:.0f}% ({len(sc)} clips)" if tot_ref else "-"
        ok = sum(c["intent_got"] == c["expected_intent"] for c in r["clips"] if c["error"] is None)
        n = sum(1 for c in r["clips"] if c["error"] is None)
        lines.append(f"| {r['setting']} | {acc} | {ok}/{n} | {sum(1 for c in r['clips'] if c['error'])} |")
    lines += ["", "## What Gnani heard (pack default setting)", "", "| Clip | You said | Gnani wrote | Intent |", "|---|---|---|---|"]
    for c in rows[0]["clips"]:
        lines.append(f"| {c['clip']} | {c['reference']} | {c['heard'] or c['error']} | {c['intent_got']} (want {c['expected_intent']}) |")
    md = "\n".join(lines) + "\n"
    out = env.data_dir / "benchmark" / "results"
    path = bm.write_results(out, md, {"date_utc": when.isoformat(), "pack": pack.pack_id, "rows": rows}, "stt-probe", when)
    print(md)
    print(f"wrote {path} | live calls used now: {guard.used} of {env.live_call_limit}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
