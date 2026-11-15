"""Household-noise benchmark (Noise Canceller award).

  python scripts/noise_benchmark.py                     # DRY RUN (default): prints how many calls it would make
  python scripts/noise_benchmark.py --mock              # runs the whole pipeline with the mock client; no network,
                                                        # no accuracy numbers in the table
  python scripts/noise_benchmark.py --live --max-calls 150   # SPENDS CREDITS (needs LIVE_APIS=true and real clips)

Clips: put your own recordings in inputs/benchmark/ (git-ignored) with a clips.json:
  [{"file": "help1.wav", "reference": "what was said", "intent": "HELP"},      # intent: HELP | DISTRESS | DELEGATE_ACTION_TO_AI
   {"file": "daba.wav",  "reference": "tu hi daba de", "intent": "DELEGATE_ACTION_TO_AI"}]
Without them, dry-run and --mock use generated placeholder clips (beeps, not speech). --live refuses placeholders.

Other options: --pack, --noise ceiling_fan,pressure_cooker,tv_voices, --snr 20,10,5,0, --no-clean-baseline,
--repeats N, --cleanup (apply the optional high-pass + gate before speech-to-text), --out DIR,
--export-noise DIR (write the three noise WAVs so you can listen to them).
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import asdict, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import benchmark as bm  # noqa: E402
from app import noise  # noqa: E402
from app.config import Settings  # noqa: E402
from app.credit_guard import CreditGuard  # noqa: E402
from app.gnani import GnaniClient  # noqa: E402
from app.languages import load_all  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001
    pass


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pack", default="marwadi-hindi")
    ap.add_argument("--clips", type=Path, default=ROOT / "inputs" / "benchmark", help="folder with clips.json")
    ap.add_argument("--noise", default=",".join(noise.NOISE_KINDS))
    ap.add_argument("--snr", default=",".join(f"{s:g}" for s in bm.DEFAULT_SNRS), help="comma-separated dB values")
    ap.add_argument("--no-clean-baseline", action="store_true", help="skip the no-noise baseline condition")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--cleanup", action="store_true", help="apply the optional high-pass + noise gate before STT")
    ap.add_argument("--telephone", action="store_true",
                    help="pass every condition through a simulated 8 kHz phone line (300-3400 Hz, mu-law) after the noise")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--mock", action="store_true", help="run the pipeline with the mock client (no network)")
    mode.add_argument("--live", action="store_true", help="REALLY call Gnani speech-to-text (spends credits)")
    ap.add_argument("--max-calls", type=int, help="live-call limit for this run (or set LIVE_CALL_LIMIT)")
    ap.add_argument("--out", type=Path, help="where to write results (default data/benchmark/results)")
    ap.add_argument("--export-noise", type=Path, help="write the noise WAVs to this folder and exit")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.export_noise:
        args.export_noise.mkdir(parents=True, exist_ok=True)
        for kind in noise.NOISE_KINDS:
            path = args.export_noise / f"{kind}.wav"
            path.write_bytes(noise.write_wav(noise.generate(kind, 8.0, seed=args.seed)))
            print(f"wrote {path}")
        return 0

    env = Settings.from_env()
    settings = replace(env, offline_demo=False, live_apis=bool(args.live and env.live_apis))
    packs = load_all(settings.languages_dir)
    if args.pack not in packs:
        print(f"unknown pack {args.pack!r}; available: {', '.join(packs)}")
        return 2
    pack = packs[args.pack]
    noises = [n.strip() for n in args.noise.split(",") if n.strip()]
    bad = [n for n in noises if n not in noise.NOISE_KINDS]
    if bad:
        print(f"unknown noise {bad}; choose from {', '.join(noise.NOISE_KINDS)}")
        return 2
    try:
        snrs = [float(x) for x in args.snr.split(",") if x.strip()]
    except ValueError:
        print("--snr must be comma-separated numbers, e.g. 20,10,5,0")
        return 2

    manifest = args.clips / bm.SPEECH_FILE
    real_clips = manifest.is_file()
    try:
        clips = bm.load_manifest(args.clips) if real_clips else bm.make_mock_clips(pack)
    except ValueError as e:
        print(f"clip problem: {e}")
        return 2
    clip_source = f"real clips from {args.clips}" if real_clips else "generated placeholder beeps, NOT speech"
    conditions = bm.build_conditions(noises, snrs, include_clean=not args.no_clean_baseline, telephone=args.telephone)
    plan = bm.Plan(len(clips), len(conditions), max(1, args.repeats))
    limit = args.max_calls if args.max_calls is not None else settings.live_call_limit
    guard = CreditGuard(settings.live_calls_path, limit, settings.live_call_warn_fraction)

    mode = "live" if args.live else "mock" if args.mock else "dry-run"
    print(f"=== MeraBeta noise benchmark: {mode.upper()} ===")
    print(f"pack {pack.pack_id} | clips: {plan.clips} ({clip_source})")
    print(f"conditions: {plan.conditions} = {'1 clean + ' if not args.no_clean_baseline else ''}"
          f"{len(noises)} noise types x {len(snrs)} SNR levels ({', '.join(f'{s:g}' for s in snrs)} dB)")
    print(f"planned Gnani speech-to-text calls: {plan.stt_calls}  ({plan.clips} clips x {plan.conditions} conditions x {plan.repeats})")
    print(f"planned Groq calls: {plan.groq_calls} (intent is scored with the pack's keywords only)")
    print(f"planned Gnani TTS calls: {plan.tts_calls}")
    print(f"live calls used so far: {guard.used} | limit: {limit if limit is not None else 'not set'}")

    if mode == "dry-run":
        print("DRY RUN: nothing was sent and no credits were spent.")
        print("Next: --mock to test the pipeline, or --live --max-calls N to spend credits (needs real clips).")
        return 0

    if mode == "live":
        problems = []
        if not env.live_apis:
            problems.append("LIVE_APIS is not true in .env")
        if not settings.gnani_api_key:
            problems.append("GNANI_API_KEY is not set in .env")
        if not real_clips:
            problems.append(f"no real clips: put recordings and {bm.SPEECH_FILE} in {args.clips}")
        unconverted = [c.id for c in clips if c.needs_conversion]
        if unconverted:
            problems.append(f"{len(unconverted)} clip reference(s) are in English letters ({', '.join(unconverted[:4])}...): "
                            "convert them to the script Gnani writes (Devanagari) and remove needs_conversion in clips.json")
        if limit is None:
            problems.append("no call limit: pass --max-calls N or set LIVE_CALL_LIMIT")
        elif not guard.can_afford(plan.live_calls):
            problems.append(f"plan needs {plan.live_calls} calls but only {guard.remaining()} remain under the limit {limit}")
        if problems:
            print("REFUSING to spend credits:")
            for p in problems:
                print(f"  - {p}")
            return 2
        print(f"LIVE: about to make {plan.stt_calls} real speech-to-text calls (limit {limit}).")

    async def go():
        gnani = GnaniClient(settings, guard=guard)
        try:
            return await bm.run(
                clips, conditions, gnani, pack, live=(mode == "live"), cleanup=args.cleanup,
                repeats=plan.repeats, seed=args.seed,
                progress=lambda d, t: print(f"  {d}/{t}", end="\r") if d % 10 == 0 or d == t else None,
            )
        finally:
            await gnani.aclose()

    results, calls = asyncio.run(go())
    print()
    when = bm.utc_now()
    rows = bm.aggregate(results, conditions, scored=(mode == "live"))
    errors = sum(1 for r in results if r.error)
    markdown = bm.render_markdown(
        rows, mode=mode, pack=pack, plan=plan, calls_made=calls, cleanup=args.cleanup,
        clip_source=clip_source, when=when, seed=args.seed, errors=errors,
    )
    out_dir = args.out or (settings.data_dir / "benchmark" / "results")
    path = bm.write_results(out_dir, markdown, {
        "mode": mode, "date_utc": when.isoformat(), "pack": pack.pack_id, "cleanup": args.cleanup, "seed": args.seed,
        "clip_source": clip_source, "calls_made": calls, "rows": [asdict(r) for r in rows],
        "results": [asdict(r) for r in results],
    }, mode, when)
    print(markdown)
    print(f"wrote {path}")
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
