"""Keeps sessions alive for a while after the browser's connection drops, so a reconnect continues the SAME story.

Without this a dropped Wi-Fi would restart Mom at step 1 and forget a running family escalation. A session that
nobody re-attaches to is closed after `grace_s` seconds.
"""
from __future__ import annotations

import asyncio
import logging

from .session import Session

log = logging.getLogger("merabeta.sessions")
MAX_SESSIONS = 50


class SessionRegistry:
    def __init__(self, grace_s: float = 300.0):
        self.grace_s = grace_s
        self._sessions: dict[str, Session] = {}
        self._timers: dict[str, asyncio.TimerHandle] = {}
        self._closing: set[asyncio.Task] = set()

    def __len__(self) -> int:
        return len(self._sessions)

    def get(self, session_id: str | None) -> Session | None:
        return self._sessions.get(session_id) if session_id else None

    def latest(self, client: str) -> Session | None:
        """The most recently started session owned by this kind of client ("phone" or "web")."""
        matches = [s for s in self._sessions.values() if s.client == client]
        return matches[-1] if matches else None

    def add(self, session: Session) -> None:
        self._sessions[session.session_id] = session
        self._trim()

    def attach(self, session: Session, token: str) -> None:
        """A WebSocket now owns the session: cancel any pending expiry."""
        timer = self._timers.pop(session.session_id, None)
        if timer:
            timer.cancel()
        session.conn_token = token

    def detach(self, session: Session, token: str) -> None:
        """The WebSocket that owned `token` is gone. Expire the session later unless a newer socket took over."""
        if session.conn_token != token:
            return  # a reconnect already attached a newer socket
        session.sink = lambda _event: None
        self._timers[session.session_id] = asyncio.get_running_loop().call_later(
            self.grace_s, self._expire, session.session_id
        )

    def _expire(self, session_id: str) -> None:
        self._timers.pop(session_id, None)
        task = asyncio.ensure_future(self.drop(session_id))
        self._closing.add(task)
        task.add_done_callback(self._closing.discard)

    async def drop(self, session_id: str) -> None:
        timer = self._timers.pop(session_id, None)
        if timer:
            timer.cancel()
        session = self._sessions.pop(session_id, None)
        if session is not None:
            await session.close_tasks()

    async def close_all(self) -> None:
        for session_id in list(self._sessions):
            await self.drop(session_id)

    def _trim(self) -> None:
        # Never hold on to an unbounded number of sessions: drop the longest-detached ones first.
        while len(self._sessions) > MAX_SESSIONS:
            detached = [sid for sid in self._sessions if sid in self._timers]
            victim = detached[0] if detached else next(iter(self._sessions))
            self._expire(victim)
            self._sessions.pop(victim, None)
