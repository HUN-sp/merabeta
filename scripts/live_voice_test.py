"""First real voice test (Session 6): make the cloned voice from a reference recording, then speak ONE pack line.

  LIVE_APIS=true LIVE_CALL_LIMIT=5 python scripts/live_voice_test.py
  ... --reference reference_voice.combined.wav --embedding data/embedding_combined.json --line comfort --out data/voice_test/combined.wav

REAL calls (spends credits): 1 for the embedding (skipped if the embedding file already exists) + 1 for the sentence.
Refuses to run unless LIVE_APIS=true, a key is set, and a call limit is set. Never prints keys or the embedding itself.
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

from app import noise  # noqa: E402
from app.config import Settings  # noqa: E402
from app.credit_guard import CreditGuard  # noqa: E402
from app.errors import ApiError  # noqa: E402
from app.gnani import GnaniClient  # noqa: E402
from app.languages import load_all  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reference", type=Path, default=ROOT / "reference_voice.wav")
    ap.add_argument("--embedding", type=Path, help="where to keep this voice's embedding (default data/speaker_embedding.json)")
    ap.add_argument("--pack", default="marwadi-hindi")
    ap.add_argument("--line", default="comfort", help="pack line id to speak")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "voice_test" / "test1.wav")
    args = ap.parse_args()

    env = Settings.from_env()
    problems = []
    if not env.live_apis:
        problems.append("LIVE_APIS is not true (set it for this run only)")
    if not env.gnani_api_key:
        problems.append("GNANI_API_KEY is not set in .env")
    if env.live_call_limit is None:
        problems.append("LIVE_CALL_LIMIT is not set (set it, for example 5)")
    if not args.reference.is_file():
        problems.append(f"reference recording not found: {args.reference}")
    if problems:
        print("REFUSING to make live calls:")
        for p in problems:
            print(f"  - {p}")
        return 2

    embedding_file = args.embedding or env.embedding_path
    settings = replace(env, offline_demo=False)
    pack = load_all(settings.languages_dir)[args.pack]
    text = pack.render(args.line)
    guard = CreditGuard(settings.live_calls_path, settings.live_call_limit, settings.live_call_warn_fraction)
    print(f"live calls so far: {guard.used} | limit: {settings.live_call_limit}")
    print(f"reference: {args.reference.name} | sentence ({args.pack}/{args.line}, {len(text)} characters): {text}")

    async def go() -> int:
        gnani = GnaniClient(settings, guard=guard)
        try:
            if embedding_file.is_file():
                print(f"embedding already exists ({embedding_file.name}): reusing it, 0 calls")
                emb = json.loads(embedding_file.read_text(encoding="utf-8"))
            else:
                print("creating the speaker embedding (1 live call)...")
                emb = await gnani.create_embedding(args.reference, force=(embedding_file != env.embedding_path))  # also writes data/speaker_embedding.json
                if embedding_file != env.embedding_path:                     # a candidate voice: keep it under its own name
                    embedding_file.parent.mkdir(parents=True, exist_ok=True)
                    embedding_file.write_text(json.dumps(emb), encoding="utf-8")
                    if env.embedding_path.is_file():
                        env.embedding_path.unlink()                          # do not let a candidate become the app's voice
            print(f"embedding ok: shape={emb.get('shape')} dtype={emb.get('dtype')}")
            print("speaking the sentence in the cloned voice (1 live call)...")
            audio = await gnani.synthesize_cloned(text, emb)
        except ApiError as e:
            print(f"FAILED: {type(e).__name__}: {e}")
            return 1
        finally:
            await gnani.aclose()
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(audio)
        try:
            samples, rate = noise.read_wav(audio)
            print(f"saved {args.out} | {len(audio)} bytes | WAV {rate} Hz, {len(samples) / rate:.1f} s")
        except ValueError:
            print(f"saved {args.out} | {len(audio)} bytes | NOT a readable PCM WAV (first bytes: {audio[:12]!r})")
        return 0

    code = asyncio.run(go())
    status = guard.status()
    print(f"live calls used now: {status['used']} of {status['limit']} | by kind: {status['by_kind']}")
    return code


if __name__ == "__main__":
    sys.exit(main())
