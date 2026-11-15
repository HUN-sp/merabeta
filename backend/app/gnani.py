"""Gnani (api.vachana.ai) client: STT, voice-clone embedding, cloned + Timbre synthesis.

Rules enforced here (see CLAUDE.md sections 2 and 4):
- ONE asyncio.Lock around every synthesis/embedding call (Gnani allows 1 at a time).
- Disk cache keyed by SHA-256(text + model + voice) so repeat runs cost nothing.
- Clear errors for 401/402/403/429, with exponential backoff on 429.
- LIVE_APIS=false -> no network at all; scripted STT text and generated WAVs.
- OFFLINE_DEMO=true -> no network at all either; speech comes from the audio cache (real, then mock-generated).
- Every real call is counted by the CreditGuard (live-call limit + warning) before it is sent.
- Cloned voice failing falls back to Timbre; a short circuit-breaker stops a slow clone endpoint from
  delaying every line.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Awaitable, Callable

import httpx

from . import mock
from .audio_cache import AudioCache, cache_key
from .config import Settings
from .credit_guard import CreditGuard
from .errors import (
    GnaniAuthError,
    GnaniCreditLimitError,
    GnaniCreditsError,
    GnaniError,
    GnaniForbiddenError,
    GnaniRateLimitError,
    LiveCallLimitError,
    OfflineError,
)

log = logging.getLogger("merabeta.gnani")
CLONE_BREAKER_S = 60.0  # after a cloned-voice failure, go straight to Timbre for this long

CLONE_MODEL = "vachana-vc-v1"
STT_MODEL = "prisma-v3.0"
MAX_KEYTERMS = 200
MAX_SUBSTITUTIONS = 10
MAX_RETRIES_429 = 3
BACKOFF_BASE_S = 1.0

CLONE_AUDIO_CONFIG = {
    "sample_rate": 44100,
    "num_channels": 1,
    "sample_width": 2,
    "encoding": "linear_pcm",
    "container": "wav",
}
TIMBRE_AUDIO_CONFIG = {**CLONE_AUDIO_CONFIG, "sample_rate": 48000}


def build_stt_fields(
    language_code: str,
    *,
    keyterms: list[str] | None = None,
    topic: str | None = None,
    speaker_names: list[str] | None = None,
    substitution_map: list[dict] | None = None,
    fmt: str = "transcribe",
) -> dict[str, str]:
    """Build the multipart form fields for POST /stt/v3 (CLAUDE.md 4.1)."""
    if keyterms and speaker_names:
        # The API answers 400 INVALID_CONFIG for this combination.
        raise ValueError("keyterms and speaker_names must never be sent together")
    if keyterms and len(keyterms) > MAX_KEYTERMS:
        raise ValueError(f"at most {MAX_KEYTERMS} keyterms allowed")
    if substitution_map and len(substitution_map) > MAX_SUBSTITUTIONS:
        raise ValueError(f"at most {MAX_SUBSTITUTIONS} substitution rules allowed")
    fields = {"model": STT_MODEL, "language_code": language_code, "format": fmt}
    if keyterms:
        fields["keyterms"] = json.dumps(keyterms, ensure_ascii=False)
    if topic:
        fields["topic"] = topic
    if speaker_names:
        fields["speaker_names"] = json.dumps(speaker_names, ensure_ascii=False)
    if substitution_map:
        fields["enable_substitution"] = "true"
        fields["substitution_map"] = json.dumps(substitution_map, ensure_ascii=False)
    return fields


def parse_transcript(payload: object) -> str:
    """The STT response shape is unverified; accept the likely keys. Needs real testing."""
    if isinstance(payload, dict):
        for key in ("transcript", "text", "transcription"):
            if isinstance(payload.get(key), str):
                return payload[key]
        for value in payload.values():
            if isinstance(value, (dict, list)):
                found = parse_transcript(value)
                if found:
                    return found
    elif isinstance(payload, list):
        return " ".join(t for t in (parse_transcript(p) for p in payload) if t)
    return ""


def extract_embedding(payload: object) -> dict | None:
    """Pull {embedding, shape, dtype} out of the embeddings response.

    Documented shape (docs.gnani.ai, checked 2026-11-05):
      {"success": true, "message": "...", "data": {"voice_clone_embedding": {"embedding": "...", "shape": [1, 768], "dtype": "..."}}}
    The flat shape CLAUDE.md first assumed is still accepted."""
    if not isinstance(payload, dict):
        return None
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    for candidate in (data.get("voice_clone_embedding"), payload.get("voice_clone_embedding"), data, payload):
        if isinstance(candidate, dict) and all(k in candidate for k in ("embedding", "shape", "dtype")):
            return {"embedding": candidate["embedding"], "shape": candidate["shape"], "dtype": candidate["dtype"]}
    return None


class GnaniClient:
    def __init__(
        self,
        settings: Settings,
        *,
        http: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        stt_script: list[str] | None = None,
        guard: CreditGuard | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.settings = settings
        self._http = http
        self._sleep = sleep
        self._clock = clock
        self.guard = guard or CreditGuard(
            settings.live_calls_path, settings.live_call_limit, settings.live_call_warn_fraction
        )
        self._clone_down_until = 0.0
        self.cache = AudioCache(settings.audio_cache_dir)
        self.mock_cache = AudioCache(settings.mock_audio_cache_dir)  # offline demo only
        # The ONE lock shared by every synthesis / embedding call.
        self.tts_lock = asyncio.Lock()
        self._mock_stt = mock.MockStt(stt_script)

    # ---------- plumbing ----------
    @property
    def live(self) -> bool:
        return self.settings.live

    @property
    def offline(self) -> bool:
        return self.settings.offline_demo

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(
                base_url=self.settings.gnani_base_url, timeout=self.settings.gnani_timeout_s
            )
        return self._http

    def _headers(self) -> dict[str, str]:
        if not self.settings.gnani_api_key:
            raise GnaniAuthError("GNANI_API_KEY is not set (check .env)", 401)
        return {"X-API-Key-ID": self.settings.gnani_api_key}

    async def aclose(self) -> None:
        if self._http is not None:
            await self._http.aclose()

    @staticmethod
    def _raise_for_status(resp: httpx.Response) -> None:
        s = resp.status_code
        if s < 400:
            return
        if s == 401:
            raise GnaniAuthError("Gnani rejected the API key (401). Check GNANI_API_KEY.", s)
        if s == 402:
            raise GnaniCreditsError("Gnani credits exhausted or payment required (402).", s)
        if s == 403:
            raise GnaniForbiddenError("Gnani denied access (403): key lacks permission for this API.", s)
        if s == 429:
            raise GnaniRateLimitError("Gnani rate/concurrency limit (429) persisted after retries.", s)
        raise GnaniError(f"Gnani request failed with HTTP {s}.", s)

    async def _request(self, method: str, path: str, *, kind: str = "gnani_tts", **kwargs) -> httpx.Response:
        """Count the live call, send with auth, retry 429 with exponential backoff, map errors."""
        if self.offline:  # belt and braces: nothing may reach the network in offline demo mode
            raise OfflineError("Offline demo mode: no network calls are made.")
        headers = {**self._headers(), **kwargs.pop("headers", {})}
        self.guard.count(kind)  # raises LiveCallLimitError BEFORE anything is sent
        for attempt in range(MAX_RETRIES_429 + 1):
            try:
                resp = await self._client().request(method, path, headers=headers, **kwargs)
            except httpx.TimeoutException as e:
                raise GnaniError("Gnani request timed out.") from e
            except httpx.HTTPError as e:
                raise GnaniError(f"Gnani network error: {type(e).__name__}") from e
            if resp.status_code == 429 and attempt < MAX_RETRIES_429:
                await self._sleep(BACKOFF_BASE_S * (2**attempt))
                continue
            self._raise_for_status(resp)
            return resp
        raise AssertionError("unreachable")

    # ---------- credit guard ----------
    def _charge(self, text: str) -> None:
        """Local safety net: stop before the configured limit. Assumes ~1 credit per
        character, which is UNVERIFIED (see PROGRESS.md 'Needs real testing')."""
        limit = self.settings.gnani_credit_limit
        if limit is None:
            return
        path = self.settings.usage_path
        used = 0
        if path.is_file():
            used = int(json.loads(path.read_text(encoding="utf-8")).get("estimated_credits_used", 0))
        if used + len(text) > limit:
            raise GnaniCreditLimitError(
                f"Local credit limit reached ({used}/{limit} estimated). Raise GNANI_CREDIT_LIMIT to continue."
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"estimated_credits_used": used + len(text)}), encoding="utf-8")

    # ---------- speech to text ----------
    async def transcribe(
        self,
        audio: bytes,
        language_code: str = "hi-IN,gu-IN,en-IN",
        *,
        keyterms: list[str] | None = None,
        topic: str | None = None,
        substitution_map: list[dict] | None = None,
        fmt: str = "transcribe",
        filename: str = "audio.wav",
    ) -> str:
        fields = build_stt_fields(
            language_code, keyterms=keyterms, topic=topic, substitution_map=substitution_map, fmt=fmt
        )  # validate even in mock mode so bugs show up early
        if self.offline:
            raise OfflineError("Offline demo mode: speech recognition needs the network.")
        if not self.live:
            return self._mock_stt.next_text()
        resp = await self._request(
            "POST", "/stt/v3", kind="gnani_stt", data=fields, files={"audio_file": (filename, audio, "audio/wav")},
            timeout=self.settings.gnani_stt_timeout_s,
        )
        return parse_transcript(resp.json())

    # ---------- voice-clone embedding ----------
    def load_embedding(self) -> dict | None:
        p = self.settings.embedding_path
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None

    async def create_embedding(self, reference_wav: Path, *, force: bool = False) -> dict:
        """Create once, then reuse data/speaker_embedding.json (saves credits)."""
        if self.offline:
            if existing := self.load_embedding():
                return existing
            raise OfflineError("Offline demo mode: cannot create a voice embedding without the network.")
        if not self.live:
            return mock.mock_embedding()  # never written to disk: would poison the real cache
        if not force and (existing := self.load_embedding()):
            return existing
        audio = Path(reference_wav).read_bytes()
        async with self.tts_lock:
            resp = await self._request(
                "POST",
                "/api/v1/tts/voice-clone/embeddings",
                kind="gnani_embedding",
                files={"audio_file": (Path(reference_wav).name, audio, "audio/wav")},
            )
        body = resp.json()
        emb = extract_embedding(body)
        if emb is None:
            keys = sorted(body) if isinstance(body, dict) else type(body).__name__
            raise GnaniError(f"Embedding response had an unexpected shape (top-level keys: {keys}).")
        self.settings.embedding_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings.embedding_path.write_text(json.dumps(emb), encoding="utf-8")
        return emb

    # ---------- synthesis ----------
    async def _synthesize(self, text: str, model: str, voice_id: str, payload: dict) -> bytes:
        key = cache_key(text, model, voice_id)
        if self.offline:
            # Real cached speech first, then mock-generated cache, then a generated beep so the story never stalls.
            return self.cache.get(key) or self.mock_cache.get(key) or mock.make_wav(text)
        if not self.live:
            return mock.make_wav(text)  # no cache, no network, no lock needed
        if (hit := self.cache.get(key)) is not None:
            return hit  # zero credits, no API call
        async with self.tts_lock:
            if (hit := self.cache.get(key)) is not None:  # filled while we waited
                return hit
            self._charge(text)
            resp = await self._request(
                "POST", "/api/v1/tts/inference", kind="gnani_tts", json=payload, timeout=self.settings.gnani_tts_timeout_s
            )
            audio = resp.content
            if not audio:
                raise GnaniError("Gnani returned empty audio.")
            self.cache.put(key, audio)
            return audio

    async def synthesize_cloned(self, text: str, embedding: dict | None = None) -> bytes:
        emb = embedding or self.load_embedding() or (mock.mock_embedding() if self.settings.mock_mode else None)
        if emb is None:
            raise GnaniError("No speaker embedding yet. Run create_embedding() with reference_voice.wav first.")
        voice_id = "clone:" + hashlib.sha256(json.dumps(emb, sort_keys=True).encode()).hexdigest()
        payload = {
            "text": text,
            "model": CLONE_MODEL,
            "speaker_embedding": emb,
            "audio_config": CLONE_AUDIO_CONFIG,
        }
        return await self._synthesize(text, CLONE_MODEL, voice_id, payload)

    async def synthesize_timbre(
        self,
        text: str,
        *,
        voice: str = "Nalini",
        model: str = "timbre-v2.5",
        language: str = "hi-IN",
        speed: float = 0.95,
    ) -> bytes:
        payload = {
            "text": text,
            "voice": voice,
            "model": model,
            "language": language,
            "speed": speed,
            "audio_config": TIMBRE_AUDIO_CONFIG,
        }
        return await self._synthesize(text, model, f"timbre:{voice}:{language}:{speed}", payload)

    # ---------- the helper's voice, with fallbacks ----------
    # Failures that mean "the whole account is the problem": another voice would fail the same way.
    _NO_FALLBACK = (GnaniAuthError, GnaniCreditsError, GnaniForbiddenError, GnaniCreditLimitError, LiveCallLimitError)

    def speech_cache_key(self, text: str) -> str:
        """The disk-cache key `speak()` would use for `text` (cloned key if an embedding exists, else Timbre)."""
        emb = self.load_embedding()
        if emb is not None:
            voice_id = "clone:" + hashlib.sha256(json.dumps(emb, sort_keys=True).encode()).hexdigest()
            return cache_key(text, CLONE_MODEL, voice_id)
        return cache_key(text, "timbre-v2.5", "timbre:Nalini:hi-IN:0.95")

    def is_cached(self, text: str) -> bool:
        key = self.speech_cache_key(text)
        return self.cache.get(key) is not None or self.mock_cache.get(key) is not None

    async def speak(self, text: str) -> tuple[bytes, str]:
        """The helper's voice for one line: (wav, which_voice).

        which_voice is "cloned" (the child's cloned voice) or "timbre" (the fallback voice); in mock and
        offline mode the audio is a cached or generated stand-in but the label follows the same rule.
        Order: cloned voice if an embedding exists, else Timbre. If the cloned voice fails for a reason
        specific to it (timeout, server error, bad embedding), Timbre is used and the clone is skipped for a
        minute so a slow endpoint cannot delay every line. If both fail, the Timbre error is raised and the
        caller shows the caption without sound."""
        want_clone = self.load_embedding() is not None or self.settings.mock_mode
        if want_clone and self._clock() >= self._clone_down_until:
            try:
                return await self.synthesize_cloned(text), "cloned"
            except self._NO_FALLBACK:
                raise
            except GnaniError as e:
                self._clone_down_until = self._clock() + CLONE_BREAKER_S
                log.warning("Cloned voice failed (%s); using the Timbre voice for the next %ds.",
                            type(e).__name__, int(CLONE_BREAKER_S))
        return await self.synthesize_timbre(text), "timbre"
