"""Settings loaded from environment / .env. Secrets never appear in repr or logs."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    live_apis: bool = False
    gnani_api_key: str = field(default="", repr=False)
    groq_api_key: str = field(default="", repr=False)
    gnani_credit_limit: int | None = None
    data_dir: Path = PROJECT_ROOT / "data"
    languages_dir: Path = PROJECT_ROOT / "languages"
    workflows_dir: Path = PROJECT_ROOT / "workflows"
    family_circle_path: Path = PROJECT_ROOT / "config" / "family_circle.json"
    default_pack_id: str = "marwadi-hindi"
    default_workflow_id: str = "parent_leave_approval"
    ring_seconds_scale: float = 1.0  # tests/CLI set 0 so simulated ringing does not wait
    # Display pacing between "missed call" -> "packet arrives" -> "next phone rings" (scaled by ring_seconds_scale).
    pause_after_missed_s: float = 1.5
    pause_after_packet_s: float = 0.0  # 0: the packet goes out and the next phone rings at the same time
    # Escalation time window (REVIEW P1 #6). On an ordinary (not high-risk) step, a struggle score of 3 freezes the
    # screen and calls the family only once Mom has also been on that step this many seconds. Before that the helper
    # keeps helping (simplest line, biggest ring), and the freeze happens by itself when the window ends if she is
    # still stuck. High-risk steps (OTP, PIN, money) always escalate at once. 0 = the old instant behaviour (tests).
    # From the environment: ESCALATE_AFTER_SECONDS, default 45.
    escalate_after_s: float = 0.0
    gnani_base_url: str = "https://api.vachana.ai"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "openai/gpt-oss-120b"
    groq_timeout_s: float = 8.0
    gnani_timeout_s: float = 60.0
    # Tighter limits for the calls a person is waiting on (CLAUDE.md: the demo must still work when Gnani is slow).
    gnani_stt_timeout_s: float = 12.0
    gnani_tts_timeout_s: float = 30.0
    # Live-call counter (Session 5): hard limit on live API calls, warning at this fraction of it.
    live_call_limit: int | None = None
    live_call_warn_fraction: float = 0.8
    # Offline demo: NO network at all. Speech comes from the audio cache, typed words still work.
    offline_demo: bool = False
    # Optional audio cleanup (high-pass + noise gate) before speech-to-text. OFF until Session 6 measures it.
    audio_cleanup: bool = False
    # Conversation log: a redacted JSONL file per session in data/conversation_logs/ (git-ignored).
    # Off when Settings is built directly (tests); on by default when loaded from the environment.
    conversation_log: bool = False
    # Recording limits: Gnani REST takes clips up to 30 s.
    max_audio_seconds: float = 30.0
    max_audio_bytes: int = 10 * 1024 * 1024
    # How long a dropped browser connection may come back to the same session.
    session_grace_s: float = 300.0
    # Where the Record page saves your own voice files (both git-ignored).
    reference_voice_path: Path = PROJECT_ROOT / "reference_voice.wav"
    benchmark_dir: Path = PROJECT_ROOT / "inputs" / "benchmark"

    @property
    def live(self) -> bool:
        """True only when real Gnani/Groq calls may be made."""
        return self.live_apis and not self.offline_demo

    @property
    def mock_mode(self) -> bool:
        """The default: scripted speech-to-text and generated beeps, no network."""
        return not self.live_apis and not self.offline_demo

    @property
    def audio_cache_dir(self) -> Path:
        return self.data_dir / "audio_cache"

    @property
    def embedding_path(self) -> Path:
        return self.data_dir / "speaker_embedding.json"

    @property
    def mock_audio_cache_dir(self) -> Path:
        """Mock-generated audio for the offline demo. Kept apart so beeps never mix with real cached speech."""
        return self.data_dir / "audio_cache_mock"

    @property
    def usage_path(self) -> Path:
        return self.data_dir / "credit_usage.json"

    @property
    def live_calls_path(self) -> Path:
        return self.data_dir / "live_call_usage.json"

    @property
    def conversation_log_dir(self) -> Path:
        return self.data_dir / "conversation_logs"

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(PROJECT_ROOT / ".env")
        limit_raw = os.getenv("GNANI_CREDIT_LIMIT", "").strip()
        calls_raw = os.getenv("LIVE_CALL_LIMIT", "").strip()
        try:
            escalate_after = max(0.0, float(os.getenv("ESCALATE_AFTER_SECONDS", "45").strip() or 45))
        except ValueError:
            escalate_after = 45.0
        return cls(
            live_apis=_truthy(os.getenv("LIVE_APIS")),
            live_call_limit=int(calls_raw) if calls_raw.isdigit() else None,
            escalate_after_s=escalate_after,
            default_pack_id=os.getenv("DEFAULT_PACK_ID", "").strip() or cls.default_pack_id,
            offline_demo=_truthy(os.getenv("OFFLINE_DEMO")),
            audio_cleanup=_truthy(os.getenv("AUDIO_CLEANUP")),
            conversation_log=os.getenv("CONVERSATION_LOG", "true").strip().lower() not in {"0", "false", "no", "off"},
            gnani_api_key=os.getenv("GNANI_API_KEY", "").strip(),
            groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
            gnani_credit_limit=int(limit_raw) if limit_raw.isdigit() else None,
            data_dir=Path(os.getenv("MERABETA_DATA_DIR") or PROJECT_ROOT / "data"),
            reference_voice_path=Path(os.getenv("MERABETA_REFERENCE_VOICE") or PROJECT_ROOT / "reference_voice.wav"),
            benchmark_dir=Path(os.getenv("MERABETA_BENCHMARK_DIR") or PROJECT_ROOT / "inputs" / "benchmark"),
        )
