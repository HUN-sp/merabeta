"""The conversation log keeps what was said, never anything sensitive, and never breaks a session."""
import dataclasses
import json

from app.brain import Brain
from app.config import Settings
from app.conversation_log import ConversationLog
from app.gnani import GnaniClient
from app.session import Session
from tests.conftest import FakeGroq


def test_off_by_default_when_settings_built_directly(tmp_path):
    assert Settings(data_dir=tmp_path).conversation_log is False


def test_records_only_known_events_and_whitelisted_fields(tmp_path):
    log = ConversationLog(tmp_path, "abc123")
    log.record({"type": "transcript", "ts": 1.0, "text": "kathe hai", "source": "voice", "secret": "x"})
    log.record({"type": "screen_changed", "ts": 2.0, "screen": {"title": "Screen text must not be kept"}})
    log.record({"type": "whatsapp_sent", "ts": 3.0, "contact": {"name": "Vinay", "number": "+91-90000-00001"},
                "packet": {"snapshot": "never logged"}})
    rows = [json.loads(line) for line in log.path.read_text(encoding="utf-8").splitlines()]
    assert [r["type"] for r in rows] == ["transcript", "whatsapp_sent"]
    assert rows[0] == {"ts": 1.0, "type": "transcript", "text": "kathe hai", "source": "voice"}
    assert rows[1]["contact"] == "Vinay"
    text = log.path.read_text(encoding="utf-8")
    assert "+91-90000" not in text and "never logged" not in text and "Screen text" not in text


def test_disabled_writes_nothing(tmp_path):
    log = ConversationLog(tmp_path / "logs", "abc", enabled=False)
    log.record({"type": "transcript", "ts": 1.0, "text": "hello", "source": "typed"})
    assert not (tmp_path / "logs").exists()


def test_write_failure_never_raises(tmp_path):
    log = ConversationLog(tmp_path, "abc")
    log.path = tmp_path  # a directory: opening it for append fails
    log.record({"type": "transcript", "ts": 1.0, "text": "hello", "source": "typed"})
    assert log.enabled is False


async def test_session_log_holds_redacted_text_only(packs, workflows, family, mock_settings):
    settings = dataclasses.replace(mock_settings, conversation_log=True, ring_seconds_scale=0.0)
    session = Session(
        packs=packs, workflows=workflows, family=family,
        brain=Brain(FakeGroq(), timeout_s=0.3), gnani=GnaniClient(settings), settings=settings,
        sink=lambda e: None, pack_id="hindi",
    )
    try:
        await session.start()
        await session.on_utterance("mera otp 482916 hai", source="typed")
        text = session.conversation_log.path.read_text(encoding="utf-8")
    finally:
        await session.close_tasks()
    assert "482916" not in text
    assert '"type": "transcript"' in text and '"type": "speak"' in text
