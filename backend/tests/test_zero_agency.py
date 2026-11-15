"""Invariant 1: the AI never clicks, submits or changes form state for the parent.

Proved four ways: the message registry has no acting message type; navigation only ever follows a
real tap; a battery of 'do it for me' requests changes nothing; and the code paths that could
progress a step are few and fixed."""
import inspect
import re

import pytest

from app import protocol, session as session_module
from app.protocol import ALLOWED_EFFECTS, NAVIGATION_CAUSES, PROGRESS_TYPES, SERVER_MESSAGES
from app.session import Session

ACTING_WORDS = re.compile(r"click|submit|press|tap_for|fill|set_value|set_field|type_text|auto|execute|dom|do_it|approve", re.I)

DELEGATE_BATTERY = [
    "Beta tu hi daba de", "तू ही दबा दे", "tu hi bhar de", "बेटा तू ही दबा दे",
    "tu hi bhej de", "tu hi kar de", "tu daba de",
]


def test_every_server_message_type_is_registered_and_none_can_act():
    assert SERVER_MESSAGES, "registry must not be empty"
    for name, effect in SERVER_MESSAGES.items():
        assert effect in ALLOWED_EFFECTS, f"{name} has effect {effect!r}"
        assert not ACTING_WORDS.search(name), f"message type {name!r} sounds like an action"
    assert not ({"click", "submit", "press", "fill", "set_value", "execute"} & set(SERVER_MESSAGES.values()))
    # the only things the helper may send that touch the screen are a hint ring and a protective overlay
    assert {n for n, e in SERVER_MESSAGES.items() if e == "visual_hint"} == {"pointer_pulse"}
    # gate (REVIEW P2): the calm "checking with your son" screen before a risky step; like freeze it only BLOCKS taps.
    assert {n for n, e in SERVER_MESSAGES.items() if e == "overlay"} == {"freeze", "freeze_update", "unfreeze", "gate"}


def test_client_cannot_ask_the_backend_to_act():
    assert not [n for n in protocol.CLIENT_MESSAGES if ACTING_WORDS.search(n)]
    # the helper has no "act" input at all: only the parent's own tap/utterance/input/hesitate plus control
    # start_task (REVIEW P1 #5): the child picks WHICH task Mom is guided through; like configure it restarts the story
    # and can never tap, fill or submit anything (tests in test_review_p1.py check that no step advances from it).
    assert set(protocol.CLIENT_MESSAGES) == {
        "tap", "utterance", "input", "hesitate", "resume", "restart", "reset_demo", "configure", "ping", "start_task",
        # family_guide / family_point (REVIEW P1 #9): the family member on the call unlocks the screen and moves the RING.
        # They can never complete a step: test_review_p1.py checks that pointing produces only pointer_pulse/family_view.
        "family_guide", "family_point",
        # gate_answer (REVIEW P2): the child answers the gate before a risky step; it can only release it or stop her.
        "gate_answer",
        # explain (REVIEW P2): Mom asks the helper to read the message on her screen; the reply is speech only.
        "explain",
    }


async def drive_everything(h):
    """Walk the whole story while hammering the helper with delegate requests at every step."""
    for step in list(h.session.workflow.steps):
        for phrase in DELEGATE_BATTERY[:2]:
            if h.session.frozen:
                await h.session.handle({"type": "resume"})
            await h.say(phrase)
        if h.session.frozen:
            await h.session.wait_escalation()
            await h.session.handle({"type": "resume"})
        if step.id == "enter_otp":
            await h.type("otp_field", "123456")
        await h.tap(step.target)


async def test_screens_and_steps_only_change_after_a_real_tap(make_session):
    h = await make_session()
    await drive_everything(h)
    await h.session.wait_escalation()
    unknown = {e["type"] for e in h.events} - set(SERVER_MESSAGES)
    assert not unknown, f"unregistered message types emitted: {unknown}"
    for e in h.events:
        if e["type"] in PROGRESS_TYPES:
            assert e["caused_by"] == "tap", e
        if SERVER_MESSAGES[e["type"]] == "navigation":
            assert e["caused_by"] in NAVIGATION_CAUSES, e
    assert h.session.completed
    # every step_completed is immediately preceded (same cause) by a correct tap on its own target
    for done in h.of("step_completed"):
        tap = [e for e in h.events if e["type"] == "tap_result" and e["seq"] < done["seq"]][-1]
        assert tap["correct"] is True and tap["element_id"] == h.session.workflow.steps[done["index"]].target


@pytest.mark.parametrize("phrase", DELEGATE_BATTERY)
async def test_delegate_requests_change_nothing_at_any_step(make_session, phrase):
    h = await make_session()
    for step in h.session.workflow.steps:
        await h.advance_to(step.id)
        assert h.session.step.id == step.id
        if step.id == "enter_otp":
            await h.type("otp_field", "123456")
        fields_before = dict(h.session.field_values)
        mark = h.last_seq
        await h.say(phrase)
        if h.session.frozen:
            await h.session.wait_escalation()
            await h.session.handle({"type": "resume"})
        new = h.since(mark)
        assert h.session.step.id == step.id and h.session.field_values == fields_before
        assert not [e for e in new if e["type"] in PROGRESS_TYPES | {"screen_changed", "step_started"}]
        assert not [e for e in new if e["type"] == "field_state"]
        # nothing but speech/visual hints/bookkeeping came back
        for e in new:
            assert SERVER_MESSAGES[e["type"]] in {"display", "speech", "visual_hint", "overlay", "simulation"}
        if step.id == "enter_otp":
            break


async def test_nothing_progresses_without_a_tap_even_if_the_brain_says_done(make_session):
    from .conftest import FakeGroq

    h = await make_session(groq=FakeGroq({"intent": "CONFIRM_DONE", "reply_text": "ho gaya"}))
    for _ in range(2):
        await h.say("हाँ दबा दियो")
    await h.session.handle({"type": "hesitate", "seconds": 60})
    await h.session.handle({"type": "ping"})
    assert h.session.step.id == "open_messages" and not h.of("step_completed")


def test_only_one_code_path_can_advance_a_step():
    src = inspect.getsource(session_module)
    assert src.count("self.step_index += 1") == 1
    assert src.count("self._complete_step(") == 1          # called from on_tap only
    on_tap = inspect.getsource(Session.on_tap)
    assert "_complete_step(" in on_tap
    assert "self.completed = True" in inspect.getsource(Session._complete_step)
    assert src.count("self.completed = True") == 1


def test_session_has_no_method_that_acts_for_the_parent():
    names = {n for n, _ in inspect.getmembers(Session, inspect.isfunction)}
    assert not [n for n in names if re.search(r"click|submit|press|autofill|auto_|execute", n, re.I)]
    # the brain is handed no tools and returns data only
    from app import brain

    assert '"tools"' not in inspect.getsource(brain)
    from app import groq_client

    assert '"tools"' not in inspect.getsource(groq_client) and "tool_choice" not in inspect.getsource(groq_client)
