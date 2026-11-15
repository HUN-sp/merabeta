"""Groq brain client: JSON-only, temperature 0, no tools (CLAUDE.md section 6)."""
from __future__ import annotations

import asyncio
import json

import httpx

from .config import Settings
from .credit_guard import CreditGuard
from .errors import GroqError, LiveCallLimitError


class GroqClient:
    def __init__(self, settings: Settings, *, http: httpx.AsyncClient | None = None, guard: CreditGuard | None = None):
        self.settings = settings
        self._http = http
        self.guard = guard or CreditGuard(
            settings.live_calls_path, settings.live_call_limit, settings.live_call_warn_fraction
        )

    @property
    def live(self) -> bool:
        return self.settings.live

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(
                base_url=self.settings.groq_base_url, timeout=self.settings.groq_timeout_s
            )
        return self._http

    async def complete_json(self, system: str, user: str) -> dict:
        """Return the model's JSON object. Raises GroqError on any failure so callers can
        fall back to repeating the step's help line. Callers must redact `user` first."""
        if not self.live:
            return {"intent": "UNKNOWN", "mock": True}
        if not self.settings.groq_api_key:
            raise GroqError("GROQ_API_KEY is not set (check .env)")
        try:
            self.guard.count("groq")  # raises BEFORE anything is sent once the live-call limit is reached
        except LiveCallLimitError as e:
            raise GroqError(str(e)) from e
        body = {
            "model": self.settings.groq_model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        resp = None
        for attempt in range(2):
            try:
                resp = await self._client().post(
                    "/chat/completions",
                    json=body,
                    headers={"Authorization": f"Bearer {self.settings.groq_api_key}"},
                )
            except httpx.TimeoutException as e:
                raise GroqError("Groq request timed out.") from e
            except httpx.HTTPError as e:
                raise GroqError(f"Groq network error: {type(e).__name__}") from e
            if resp.status_code == 429 and attempt == 0:
                # Rate limited: one short retry (Mom is waiting), honouring Retry-After but never longer than 3 s.
                try:
                    wait = float(resp.headers.get("retry-after", "1.5"))
                except ValueError:
                    wait = 1.5
                await asyncio.sleep(min(max(wait, 0.2), 3.0))
                continue
            break
        assert resp is not None
        if resp.status_code >= 400:
            raise GroqError(f"Groq request failed with HTTP {resp.status_code}.")
        try:
            content = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(content)
        except (KeyError, IndexError, ValueError, TypeError) as e:
            raise GroqError("Groq returned unparseable JSON.") from e
        if not isinstance(parsed, dict):
            raise GroqError("Groq JSON was not an object.")
        return parsed

    async def aclose(self) -> None:
        if self._http is not None:
            await self._http.aclose()
