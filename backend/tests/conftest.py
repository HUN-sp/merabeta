import os
import socket
from dataclasses import replace

# Tests (including the scripts they launch) must never write into the real data/conversation_logs.
os.environ["CONVERSATION_LOG"] = "false"

import httpx
import pytest
import pytest_asyncio

from app.brain import Brain
from app.config import PROJECT_ROOT, Settings
from app.family import load_family_circle
from app.gnani import GnaniClient
from app.languages import load_all
from app.session import Session
from app.workflow import load_all_workflows

FAKE_KEY = "test-key-not-a-real-secret"


@pytest.fixture
def live_settings(tmp_path):
    return Settings(
        live_apis=True, gnani_api_key=FAKE_KEY, groq_api_key=FAKE_KEY, data_dir=tmp_path / "data"
    )


@pytest.fixture
def mock_settings(tmp_path):
    return Settings(live_apis=False, gnani_api_key="", groq_api_key="", data_dir=tmp_path / "data")


@pytest.fixture
def no_network(monkeypatch):
    """Any attempt to reach a non-loopback host fails the test.
    (Loopback is allowed because asyncio itself uses it on Windows.)"""
    real_connect = socket.socket.connect

    def guarded_connect(self, address):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"network access attempted: {host}")
        return real_connect(self, address)

    def no_dns(*a, **k):
        raise AssertionError("DNS lookup attempted")

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket, "getaddrinfo", no_dns)


def http_client(handler, base_url="https://api.vachana.ai"):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url=base_url)


# ---------------------------------------------------------------- brain / session helpers
class FakeGroq:
    """Stands in for GroqClient. Records exactly what would have been sent to Groq."""

    def __init__(self, reply=None, exc: Exception | None = None, delay: float = 0.0):
        self.reply, self.exc, self.delay = reply, exc, delay
        self.calls: list[tuple[str, str]] = []

    async def complete_json(self, system: str, user: str) -> dict:
        import asyncio

        self.calls.append((system, user))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.exc:
            raise self.exc
        return self.reply if self.reply is not None else {"intent": "ASK_HELP"}


@pytest.fixture(scope="session")
def packs():
    return load_all(PROJECT_ROOT / "languages")


@pytest.fixture(scope="session")
def workflows():
    return load_all_workflows(PROJECT_ROOT / "workflows")


@pytest.fixture(scope="session")
def family():
    return load_family_circle(PROJECT_ROOT / "config" / "family_circle.json")


@pytest.fixture
def fast_settings(mock_settings):
    return replace(mock_settings, ring_seconds_scale=0.0)


class Harness:
    def __init__(self, session: Session, groq: FakeGroq):
        self.session, self.groq = session, groq

    @property
    def events(self) -> list[dict]:
        return self.session.events

    def of(self, *types: str) -> list[dict]:
        return [e for e in self.events if e["type"] in types]

    def since(self, seq: int) -> list[dict]:
        return [e for e in self.events if e["seq"] > seq]

    @property
    def last_seq(self) -> int:
        return self.events[-1]["seq"]

    async def tap(self, element_id):
        await self.session.handle({"type": "tap", "element_id": element_id})

    async def say(self, text):
        await self.session.handle({"type": "utterance", "text": text})

    async def type(self, element_id, value):
        await self.session.handle({"type": "input", "element_id": element_id, "value": value})

    async def advance_to(self, step_id: str):
        """Complete steps with real taps until `step_id` is the current step."""
        while self.session.step.id != step_id:
            await self.tap(self.session.step.target)


@pytest_asyncio.fixture
async def make_session(packs, workflows, family, fast_settings):
    created: list[Session] = []

    async def _make(pack_id="marwadi-hindi", groq: FakeGroq | None = None, packs_override=None, start=True) -> Harness:
        groq = groq or FakeGroq()
        session = Session(
            packs=packs_override or packs, workflows=workflows, family=family,
            brain=Brain(groq, timeout_s=0.3), gnani=GnaniClient(fast_settings), settings=fast_settings,
            sink=lambda e: None, pack_id=pack_id,
        )
        created.append(session)
        if start:
            await session.start()
        return Harness(session, groq)

    yield _make
    for session in created:
        await session.close_tasks()
