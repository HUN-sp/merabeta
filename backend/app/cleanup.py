"""Optional audio cleanup before speech-to-text. OFF by default (`AUDIO_CLEANUP=false`).

Two simple, explainable steps, both pure numpy:
  1. high-pass filter  removes rumble and mains hum below ~100 Hz (ceiling-fan motor, table thumps)
  2. noise gate        turns down stretches that are only as loud as the background; speech passes untouched

Whether this HELPS Gnani's recogniser is unknown: modern speech models are often trained on noisy audio and
can do worse on gated audio. It can only be measured with real speech-to-text, so Session 6 runs the
benchmark with and without `--cleanup` and decides. Nothing here is a claim about accuracy.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .noise import read_wav, rms, write_wav


@dataclass(frozen=True)
class CleanupConfig:
    highpass_hz: float = 100.0
    gate: bool = True
    gate_frame_s: float = 0.02
    gate_margin_db: float = 6.0       # open the gate this far above the estimated background level
    gate_floor: float = 0.15          # how far a closed gate turns the sound down (0.15 = -16 dB), never fully silent
    gate_smooth_s: float = 0.05       # attack/release smoothing so there are no clicks


def high_pass(x: np.ndarray, sr: int, cutoff_hz: float) -> np.ndarray:
    """Zero-phase 2nd-order-style high-pass in the frequency domain."""
    if cutoff_hz <= 0 or len(x) == 0:
        return x
    spectrum = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1.0 / sr)
    ratio = (freqs / cutoff_hz) ** 4
    return np.fft.irfft(spectrum * (ratio / (1.0 + ratio)), n=len(x)).astype(np.float32)


def noise_gate(x: np.ndarray, sr: int, cfg: CleanupConfig = CleanupConfig()) -> np.ndarray:
    frame = max(1, int(cfg.gate_frame_s * sr))
    count = len(x) // frame
    if count < 4:
        return x
    levels = np.array([rms(x[i * frame:(i + 1) * frame]) for i in range(count)])
    background = float(np.percentile(levels, 15))  # the quietest frames are the room, not the speaker
    threshold = max(background * 10.0 ** (cfg.gate_margin_db / 20.0), 1e-5)
    target = np.where(levels >= threshold, 1.0, cfg.gate_floor)
    # smooth the gate (moving average over the smoothing window) and stretch to sample rate
    k = max(1, int(cfg.gate_smooth_s / cfg.gate_frame_s))
    smooth = np.convolve(np.pad(target, (k, k), mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), mode="valid")
    env = np.interp(np.arange(len(x)), (np.arange(count) + 0.5) * frame, smooth)
    return (x * env).astype(np.float32)


def clean(samples: np.ndarray, sr: int, cfg: CleanupConfig = CleanupConfig()) -> np.ndarray:
    out = high_pass(samples, sr, cfg.highpass_hz)
    return noise_gate(out, sr, cfg) if cfg.gate else out


def clean_wav(data: bytes, cfg: CleanupConfig = CleanupConfig()) -> bytes:
    samples, sr = read_wav(data)
    return write_wav(clean(samples, sr, cfg), sr)
