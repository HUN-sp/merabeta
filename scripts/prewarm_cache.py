"""Fill the audio cache so the demo can run with the network OFF.

  python scripts/prewarm_cache.py              # DRY RUN (default): counts lines and how many would need an API call
  python scripts/prewarm_cache.py --mock       # writes generated beeps to data/audio_cache_mock (no network, free)
  python scripts/prewarm_cache.py --live --max-calls N   # synthesises the REAL voice (spends credits)

Then run the app with OFFLINE_DEMO=true (powershell -File scripts/dev.ps1 -Offline) and switch the network off.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import prewarm  # noqa: E402
from app.config import Settings  # noqa: E402
from app.credit_guard import CreditGuard  # noqa: E402
from app.gnani import GnaniClient  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pack", action="append", help="limit to this pack (repeatable); default: all packs")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--mock", action="store_true")
    mode.add_argument("--live", action="store_true")
    ap.add_argument("--max-calls", type=int, help="live-call limit for this run (or LIVE_CALL_LIMIT)")
    args = ap.parse_args(argv)

    env = Settings.from_env()
    settings = replace(env, offline_demo=False, live_apis=bool(args.live and env.live_apis))
    texts = asyncio.run(prewarm.collect_texts(settings, args.pack))
    limit = args.max_calls if args.max_calls is not None else settings.live_call_limit
    guard = CreditGuard(settings.live_calls_path, limit, settings.live_call_warn_fraction)
    gnani = GnaniClient(settings, guard=guard)
    cached, missing = prewarm.plan(gnani, texts)
    voice = "cloned voice" if gnani.load_embedding() else "Timbre fallback voice (no speaker embedding yet)"
    mode_name = "live" if args.live else "mock" if args.mock else "dry-run"
    print(f"=== MeraBeta cache pre-warm: {mode_name.upper()} ===")
    print(f"distinct spoken lines: {len(texts)} | already cached: {len(cached)} | missing: {len(missing)} | voice: {voice}")
    print(f"a live run would make {len(missing)} Gnani TTS calls and an estimated {sum(len(t) for t in missing)} characters")
    print(f"live calls used so far: {guard.used} | limit: {limit if limit is not None else 'not set'}")

    if mode_name == "dry-run":
        print("DRY RUN: nothing was written and nothing was sent.")
        return 0
    if mode_name == "mock":
        n = prewarm.write_mock(gnani, missing)
        print(f"wrote {n} generated beeps to {settings.mock_audio_cache_dir} (stand-ins, not speech).")
        return 0

    problems = []
    if not env.live_apis:
        problems.append("LIVE_APIS is not true in .env")
    if not settings.gnani_api_key:
        problems.append("GNANI_API_KEY is not set in .env")
    if limit is None:
        problems.append("no call limit: pass --max-calls N or set LIVE_CALL_LIMIT")
    elif not guard.can_afford(len(missing)):
        problems.append(f"needs {len(missing)} calls but only {guard.remaining()} remain under the limit {limit}")
    if problems:
        print("REFUSING to spend credits:")
        for p in problems:
            print(f"  - {p}")
        return 2
    done, failures = asyncio.run(prewarm.synthesize_live(gnani, missing))
    print(f"synthesised {done} of {len(missing)} lines into {settings.audio_cache_dir}")
    for f in failures:
        print(f"  stopped: {f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
