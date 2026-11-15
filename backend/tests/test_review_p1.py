"""REVIEW.md P1 items: escalation time window (#6) and the ring pointing at an empty box first (#7)."""
import asyncio
from dataclasses import replace

from app.config import Settings


def with_window(h, seconds):
    h.session.settings = replace(h.session.settings, escalate_after_s=seconds)
    h.session.step_started_at = __import__("time").monotonic()
    return h


# ------------------------------------------------------------- #6 escalation time window
async def test_score_three_inside_the_window_keeps_helping_then_freezes_when_it_ends(make_session):
    h = with_window(await make_session(pack_id="hindi"), 1.5)
    for el in ("app_chat", "app_clock", None):
        await h.tap(el)
    assert h.session.tracker.get("open_messages").score == 3
    assert not h.session.frozen, "an ordinary step must not call the family within seconds"
    assert h.of("speak")[-1]["reason"] == "wrong_tap_help"           # she is still being helped
    assert h.of("pointer_pulse")[-1]["size"] == "xlarge"
    await asyncio.sleep(1.8)
    assert h.session.frozen, "still stuck when the window ends: freeze and call the family"
    assert h.of("freeze")[-1]["reason"] == "struggle"
    await h.session.wait_escalation()


async def test_finishing_the_step_inside_the_window_cancels_the_escalation(make_session):
    h = with_window(await make_session(pack_id="hindi"), 1.5)
    for el in ("app_chat", "app_clock", None):
        await h.tap(el)
    await h.tap("app_messages")                                       # she got it
    await asyncio.sleep(1.8)
    assert not h.session.frozen and not h.of("freeze")


async def test_score_three_after_the_window_freezes_at_once(make_session):
    h = with_window(await make_session(pack_id="hindi"), 0.2)
    await asyncio.sleep(0.3)
    for el in ("app_chat", "app_clock", None):
        await h.tap(el)
    assert h.session.frozen


async def test_high_risk_step_ignores_the_window(make_session):
    h = await make_session(pack_id="hindi")
    await h.advance_to("enter_otp")
    with_window(h, 60)
    for el in ("otp_header", None, None):
        await h.tap(el)
    assert h.session.frozen, "OTP/PIN/money screens escalate at once"
    await h.session.wait_escalation()


def test_window_defaults():
    assert Settings().escalate_after_s == 0.0                          # tests / scripts: instant, as before


def test_window_from_env(monkeypatch):
    monkeypatch.setenv("ESCALATE_AFTER_SECONDS", "20")
    assert Settings.from_env().escalate_after_s == 20.0
    monkeypatch.setenv("ESCALATE_AFTER_SECONDS", "nonsense")
    assert Settings.from_env().escalate_after_s == 45.0


# ------------------------------------------------------------- #7 ring on the empty box first
async def test_otp_ring_points_at_the_box_until_it_is_filled(make_session):
    h = await make_session(pack_id="hindi")
    await h.advance_to("enter_otp")
    assert h.of("pointer_pulse")[-1]["target_element_id"] == "otp_field"
    await h.type("otp_field", "482916")
    last = h.of("pointer_pulse")[-1]
    assert last["target_element_id"] == "btn_verify" and last["reason"] == "next"
    await h.type("otp_field", "")
    assert h.of("pointer_pulse")[-1]["target_element_id"] == "otp_field"
    await h.type("otp_field", "482916")
    await h.tap("btn_verify")                                        # the step still completes only on the button
    assert h.session.completed


async def test_pin_ring_points_at_the_box_first(make_session, workflows):
    h = await make_session(pack_id="hindi")
    h.session.workflow_id = "pay_bill"
    await h.session.restart()
    await h.advance_to("enter_pin")
    assert h.of("pointer_pulse")[-1]["target_element_id"] == "pin_field"
    assert h.of("step_started")[-1]["target_element_id"] == "btn_confirm"   # the real target is unchanged


# ------------------------------------------------------------- #8 the frozen screen says who is on the phone
async def test_freeze_update_names_who_is_on_the_phone(make_session):
    import re
    h = await make_session(pack_id="hindi")
    for el in ("app_chat", "app_clock", None):
        await h.tap(el)
    await h.session.wait_escalation()
    upd = h.of("freeze_update")[-1]
    assert upd["phase"] == "connected"
    assert upd["contact"]["id"] == upd["contact_id"] and upd["contact"]["name"]
    assert upd["contact"]["name"] in upd["body"]
    assert upd["title"] and not re.search("[ऀ-ॿ]", upd["title"] + upd["body"])   # shown text is English


async def test_freeze_update_when_nobody_answers(make_session):
    h = await make_session(pack_id="hindi")
    await h.session.handle({"type": "configure", "answers": {c.id: False for c in h.session.family.contacts}})
    for el in ("app_chat", "app_clock", None):
        await h.tap(el)
    await h.session.wait_escalation()
    upd = h.of("freeze_update")[-1]
    assert upd["phase"] == "informed" and upd["contact"] is None and upd["body"]


# ------------------------------------------------------------- #5 the child starts the task
async def child_session(make_session):
    h = await make_session(pack_id="hindi", start=False)
    h.session.child_mode = h.session.waiting = True
    await h.session.start()
    return h


async def test_child_mode_waits_on_the_home_screen_with_no_voice(make_session):
    h = await child_session(make_session)
    ready = h.of("session_ready")[-1]
    assert ready["waiting"] is True and ready["started_by"] is None
    assert {t["id"] for t in ready["tasks"]} >= {"parent_leave_approval", "pay_bill"}
    assert [e["type"] for e in h.events] == ["session_ready", "screen_changed"]   # no step, no ring, no speech
    await h.tap("app_messages")
    await h.say("tu hi daba de")
    assert h.of("tap_result")[-1]["ignored"] and h.of("tap_result")[-1]["reason"] == "waiting"
    assert not h.of("step_started", "step_completed", "speak", "pointer_pulse")


async def test_child_sends_a_task_and_greets_in_their_own_name(make_session):
    h = await child_session(make_session)
    mark = h.last_seq
    await h.session.handle({"type": "start_task", "workflow_id": "pay_bill", "contact_id": "vinay"})
    new = h.since(mark)
    ready = next(e for e in new if e["type"] == "session_ready")
    assert ready["waiting"] is False and ready["started_by"]["id"] == "vinay"
    assert ready["workflow"]["id"] == "pay_bill"
    greet = next(e for e in new if e["type"] == "speak")
    assert greet["line_id"] == "greeting_child_sent"
    assert "Vinay" in greet["caption"] and "electricity" in greet["caption"].lower()
    assert "{" not in greet["text"] + greet["caption"]
    assert not [e for e in new if e["type"] in ("step_completed", "workflow_completed")]   # nothing done for her
    assert h.session.step_index == 0


async def test_start_task_is_refused_while_a_task_runs_and_reset_waits_again(make_session):
    h = await child_session(make_session)
    await h.session.handle({"type": "start_task", "workflow_id": "parent_leave_approval", "contact_id": "vinay"})
    await h.session.handle({"type": "start_task", "workflow_id": "pay_bill", "contact_id": "vinay"})
    assert h.of("error")[-1]["code"] == "bad_request" and h.session.workflow_id == "parent_leave_approval"
    await h.session.handle({"type": "start_task", "workflow_id": "nope", "contact_id": "vinay"})
    await h.session.handle({"type": "reset_demo"})
    assert h.session.waiting and h.of("session_ready")[-1]["waiting"] is True


async def test_start_task_rejects_unknown_ids(make_session):
    h = await child_session(make_session)
    await h.session.handle({"type": "start_task", "workflow_id": "nope", "contact_id": "vinay"})
    await h.session.handle({"type": "start_task", "workflow_id": "pay_bill", "contact_id": "stranger"})
    assert [e["code"] for e in h.of("error")] == ["bad_request", "bad_request"] and h.session.waiting


# ------------------------------------------------------------- #9 remote pointer for the family member on the call
async def connected(make_session):
    h = await make_session(pack_id="hindi")
    for el in ("app_chat", "app_clock", None):
        await h.tap(el)
    await h.session.wait_escalation()
    assert h.session.freeze_phase == "connected"
    return h, h.session.connected_contact.id


async def test_family_member_guides_and_moves_only_the_ring(make_session):
    h, who = await connected(make_session)
    await h.session.handle({"type": "family_guide", "contact_id": who})
    assert not h.session.frozen and h.session.guide.id == who
    view = h.of("family_view")[-1]
    assert view["active"] and view["contact_id"] == who and view["snapshot"]["screen_id"] == "home"
    mark = h.last_seq
    await h.session.handle({"type": "family_point", "contact_id": who, "element_id": "app_messages"})
    new = h.since(mark)
    assert [e["type"] for e in new] == ["pointer_pulse", "family_view"]          # visual only
    assert new[0]["target_element_id"] == "app_messages" and new[0]["reason"] == "family"
    assert new[0]["by"]["id"] == who and new[1]["ring_on"] == "app_messages"
    assert h.session.step_index == 0                                              # nothing done for her
    await h.tap("app_messages")                                                  # SHE taps it
    assert h.session.step.id == "open_sms"
    assert h.of("family_view")[-1]["snapshot"]["screen_id"] == "messages_list"   # the view follows her screen


async def test_while_guided_struggle_does_not_call_the_family_again(make_session):
    h, who = await connected(make_session)
    await h.session.handle({"type": "family_guide", "contact_id": who})
    for el in ("app_chat", "app_clock", None, "app_camera"):
        await h.tap(el)
    assert not h.session.frozen


async def test_guide_view_masks_the_otp(make_session):
    h = await make_session(pack_id="hindi")
    await h.advance_to("enter_otp")
    await h.type("otp_field", "482916")
    await h.session.handle({"type": "hesitate", "seconds": 15})                   # risky screen: freeze + call
    await h.session.wait_escalation()
    who = h.session.connected_contact.id
    await h.session.handle({"type": "family_guide", "contact_id": who})
    import json
    views = json.dumps(h.of("family_view"), ensure_ascii=False)
    assert "482916" not in views and h.of("family_view")[-1]["snapshot"]["screen_id"] == "otp_screen"


async def test_only_the_connected_person_can_guide_or_point(make_session):
    h, who = await connected(make_session)
    other = next(c.id for c in h.session.family.contacts if c.id != who)
    await h.session.handle({"type": "family_point", "contact_id": who, "element_id": "app_messages"})   # not guiding yet
    await h.session.handle({"type": "family_guide", "contact_id": other})
    assert h.session.frozen and h.session.guide is None
    await h.session.handle({"type": "family_guide", "contact_id": who})
    await h.session.handle({"type": "family_point", "contact_id": who, "element_id": "not_on_screen"})
    assert [e["code"] for e in h.of("error")] == ["bad_request"] * 3


async def test_guide_view_ends_when_she_finishes(make_session):
    h, who = await connected(make_session)
    await h.session.handle({"type": "family_guide", "contact_id": who})
    await h.advance_to("enter_otp")
    await h.type("otp_field", "482916")
    await h.tap("btn_verify")
    assert h.session.completed and h.of("family_view")[-1]["active"] is False and h.session.guide is None


# ------------------------------------------------------------- P2: approval gate before risky steps (child-sent tasks)
async def child_task(make_session, workflow="parent_leave_approval"):
    h = await child_session(make_session)
    await h.session.handle({"type": "start_task", "workflow_id": workflow, "contact_id": "vinay"})
    return h


async def test_risky_step_waits_for_the_childs_approval(make_session):
    h = await child_task(make_session)
    await h.advance_to("enter_otp")
    assert h.session.gate_pending == "enter_otp"
    gate = h.of("gate")[-1]
    req = h.of("approval_requested")[-1]
    assert gate["phase"] == "waiting" and "Vinay" in gate["body"]
    assert req["contact_id"] == "vinay" and req["step"]["id"] == "enter_otp" and req["workflow"]["name"]
    await h.tap("btn_verify")
    await h.type("otp_field", "482916")
    assert h.of("tap_result")[-1]["reason"] == "awaiting_approval" and not h.session.completed
    assert "otp_field" not in h.session.field_values
    await h.session.handle({"type": "gate_answer", "contact_id": "vinay", "ok": True})
    assert h.session.gate_pending is None and h.of("gate")[-1]["phase"] == "approved"
    assert h.of("pointer_pulse")[-1]["target_element_id"] == "otp_field"
    await h.type("otp_field", "482916")
    await h.tap("btn_verify")
    assert h.session.completed


async def test_child_says_no_and_mom_is_stopped_safely(make_session):
    h = await child_task(make_session, "pay_bill")
    await h.advance_to("confirm_bill")
    assert h.session.gate_pending == "confirm_bill"
    await h.session.handle({"type": "gate_answer", "contact_id": "vinay", "ok": False})
    assert h.session.frozen and h.of("freeze")[-1]["reason"] == "declined"
    assert not h.of("call_started")                     # the child already knows: nobody else is called
    await h.tap("btn_pay_now")
    assert h.of("tap_result")[-1]["ignored"] and not h.of("step_completed")[-1]["step_id"] == "confirm_bill"


async def test_only_the_sender_can_approve_and_no_gate_without_a_sender(make_session):
    h = await child_task(make_session)
    await h.advance_to("enter_otp")
    await h.session.handle({"type": "gate_answer", "contact_id": "neha", "ok": True})
    assert h.session.gate_pending == "enter_otp" and h.of("error")[-1]["code"] == "bad_request"
    plain = await make_session(pack_id="hindi")                # operator-picked task: nobody to ask, no gate
    await plain.advance_to("enter_otp")
    assert plain.session.gate_pending is None and not plain.of("gate")


# ------------------------------------------------------------- P2: explain this message
async def test_explain_reads_the_email_warns_and_tells_the_son(make_session):
    h = await make_session(pack_id="hindi")
    h.session.workflow_id = "read_email"
    await h.session.restart()
    await h.advance_to("forward_to_son")                              # the insurance email is open
    mark = h.last_seq
    await h.session.handle({"type": "explain"})
    new = h.since(mark)
    lines = [e["line_id"] for e in new if e["type"] == "speak"]
    assert lines[0] == "explain.start" and lines[-1] == "explain.sent"
    assert {"explain.signal.money", "explain.signal.urgent"} <= set(lines)
    fwd = next(e for e in new if e["type"] == "message_forwarded")
    assert fwd["contact"]["id"] == "vinay" and "money" in fwd["message"]["signals"]
    assert "884210" not in fwd["message"]["text"]                     # the policy number is masked
    assert not [e for e in new if e["type"] in ("step_completed", "screen_changed", "tap_result")]


async def test_explain_on_the_otp_screen_never_reads_the_code(make_session):
    import json
    h = await make_session(pack_id="hindi")
    await h.advance_to("enter_otp")
    mark = h.last_seq
    await h.session.handle({"type": "explain"})
    new = h.since(mark)
    assert "482916" not in json.dumps(new, ensure_ascii=False)
    assert "explain.signal.code" in [e["line_id"] for e in new if e["type"] == "speak"]


async def test_explain_with_nothing_to_read(make_session):
    h = await make_session(pack_id="hindi")
    await h.session.handle({"type": "explain"})
    assert h.of("speak")[-1]["line_id"] == "explain.nothing" and not h.of("message_forwarded")


def test_signal_matching_is_whole_word():
    from app.explain import find_signals
    sig = {"code": ["pin"], "money": ["rs"], "link": ["http"], "urgent": ["today"]}
    assert find_signals("Shopping list: spinach and cheers", sig) == []
    assert find_signals("Your PIN is due, pay Rs 40 today http://x", sig) == ["link", "code", "money", "urgent"]


# ------------------------------------------------------------- P2: family-language text for Mom's own screen
async def test_overlays_carry_the_family_language_next_to_the_english(make_session):
    import re
    dev = re.compile("[ऀ-ॿ]")
    h = await make_session(pack_id="hindi")
    assert dev.search(h.of("session_ready")[-1]["workflow"]["title_spoken"])
    for el in ("app_chat", "app_clock", None):
        await h.tap(el)
    await h.session.wait_escalation()
    for ev in (h.of("freeze")[-1], h.of("freeze_update")[-1]):
        assert dev.search(ev["title_spoken"] + ev["body_spoken"]) and not dev.search(ev["title"] + ev["body"])
    await h.session.handle({"type": "family_guide", "contact_id": h.session.connected_contact.id})
    g = h.of("unfreeze")[-1]["guided_by"]
    assert dev.search(g["chip_spoken"]) and not dev.search(g["chip"]) and g["name"] in g["chip"]


# ------------------------------------------------------------- feedback 2026-11-10: context-aware answers, no repeating
async def test_brain_gets_the_task_the_done_steps_and_the_screen(make_session):
    import json
    from .conftest import FakeGroq
    h = await make_session(pack_id="hindi", groq=FakeGroq({"intent": "ASK_EXPLAIN", "reply_text": "ठीक है", "reply_text_en": "ok"}))
    h.session.workflow_id = "pay_bill"
    await h.session.restart()
    await h.advance_to("confirm_bill")
    await h.say("yeh kitne paise hain")
    sent = json.loads(h.groq.calls[-1][1])
    ctx = sent["context"]
    assert ctx["task"] == "Pay the electricity bill"
    assert [s["status"] for s in ctx["steps"]] == ["done", "done", "current", "upcoming"]
    assert ctx["steps"][0]["she_presses"] and ctx["steps"][2]["status"] == "current"
    assert any("Amount due" in e["label"] for e in ctx["screen_content"])         # the bill is on her screen
    assert "yeh kitne paise hain" in ctx["mom_recent_words"]


async def test_brain_context_never_holds_the_otp_or_the_typed_pin(make_session):
    import json
    from .conftest import FakeGroq
    h = await make_session(pack_id="hindi", groq=FakeGroq({"intent": "ASK_HELP"}))
    await h.advance_to("enter_otp")
    await h.type("otp_field", "482916")
    await h.say("ab kya karun")
    assert "482916" not in json.dumps(h.groq.calls, ensure_ascii=False)
    ctx = json.loads(h.groq.calls[-1][1])["context"]
    assert next(e for e in ctx["screen_content"] if e["kind"] == "input")["filled"] is True


async def test_a_nudge_never_repeats_the_line_she_already_heard(make_session):
    h = await make_session(pack_id="hindi")
    spoken = []
    for _ in range(4):
        await h.session.handle({"type": "hesitate", "seconds": 15})
        spoken.append(h.of("speak")[-1]["line_id"])
    step = h.session.step.lines
    assert spoken[0] == step.help and spoken[1] == step.simple               # help, then the simpler version
    assert spoken[2] == spoken[3] == "encourage"                             # then only a short encouragement
    assert step.intro not in spoken


async def test_wrong_tap_after_the_help_line_says_something_new(make_session):
    h = await make_session(pack_id="hindi")
    await h.tap("app_chat")
    await h.tap("app_clock")
    helps = [e["line_id"] for e in h.of("speak") if e["reason"] == "wrong_tap_help"]
    assert len(helps) == 2 and helps[0] != helps[1]


async def test_a_new_step_forgets_what_was_said_on_the_old_one(make_session):
    h = await make_session(pack_id="hindi")
    await h.session.handle({"type": "hesitate", "seconds": 15})
    await h.tap("app_messages")
    assert h.session._said == {h.session.step.lines.intro}                     # only what the NEW step has said so far


async def test_groq_retries_once_when_rate_limited(live_settings):
    import httpx
    from app.groq_client import GroqClient
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "0.2"})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"intent": "ASK_HELP"}'}}]})

    from .conftest import http_client
    client = GroqClient(live_settings)
    client._http = http_client(handler)
    assert (await client.complete_json("s", "u"))["intent"] == "ASK_HELP" and len(calls) == 2
    calls.clear()

    def always_429(request):
        calls.append(1)
        return httpx.Response(429, headers={"retry-after": "0.2"})

    client._http = http_client(always_429)
    import pytest
    from app.errors import GroqError
    with pytest.raises(GroqError):
        await client.complete_json("s", "u")
    assert len(calls) == 2                                   # one retry only, then the safe fallback


# ------------------------------------------------------------- once someone connects (feedback 2026-11-10)
async def test_connected_person_sees_moms_screen_and_the_others_are_told(make_session):
    h = await make_session(pack_id="hindi")
    for el in ("app_chat", "app_clock", None):
        await h.tap(el)
    await h.session.wait_escalation()
    who = h.session.connected_contact
    view = next(e for e in h.of("family_view") if e["contact_id"] == who.id)
    assert view["paused"] is True and view["active"] and view["snapshot"]["screen_id"] == "home" and h.session.guide is None
    taken = h.of("call_taken_over")[-1]
    assert taken["contact"]["id"] == who.id and who.name in taken["text"]
    events = [e["type"] for e in h.events]
    assert events.index("call_taken_over") < events.index("speak", events.index("call_connected"))
    # still frozen: seeing her screen does not unlock it, and pointing is refused until she is unlocked
    assert h.session.frozen
    await h.session.handle({"type": "family_point", "contact_id": who.id, "element_id": "app_messages"})
    assert h.of("error")[-1]["code"] == "bad_request"


async def test_nobody_answers_means_nobody_is_told_someone_took_over(make_session):
    h = await make_session(pack_id="hindi")
    await h.session.handle({"type": "configure", "answers": {c.id: False for c in h.session.family.contacts}})
    for el in ("app_chat", "app_clock", None):
        await h.tap(el)
    await h.session.wait_escalation()
    assert not h.of("call_taken_over") and not [e for e in h.of("family_view")]


async def test_briefing_has_no_blank_she_just_said(make_session):
    h = await make_session(pack_id="hindi")
    for el in ("app_chat", "app_clock", None):                       # taps only: she said nothing
        await h.tap(el)
    await h.session.wait_escalation()
    briefing = next(e for e in h.of("speak") if e["reason"] == "briefing")
    assert "just said" not in briefing["caption"] and not briefing["caption"].rstrip().endswith(":")
    h2 = await make_session(pack_id="hindi")
    await h2.say("samajh nahi aa raha")
    await h2.tap("app_chat"); await h2.tap("app_clock")
    await h2.session.wait_escalation()
    spoken = next(e for e in h2.of("speak") if e["reason"] == "briefing")
    assert "just said" in spoken["caption"]


# ------------------------------------------------------------- /code-review findings (2026-11-10)
async def test_packet_text_has_no_dangling_she_said_heading(make_session):
    h = await make_session(pack_id="hindi")
    for el in ("app_chat", "app_clock", None):                       # she said nothing
        await h.tap(el)
    await h.session.wait_escalation()
    text = h.of("whatsapp_sent")[0]["packet"]["text"]
    assert "last words" not in text.lower()                          # no heading with nothing under it
    h2 = await make_session(pack_id="hindi")
    await h2.say("samajh nahi aa raha")
    await h2.tap("app_chat"); await h2.tap("app_clock")
    await h2.session.wait_escalation()
    assert "last words:" in h2.of("whatsapp_sent")[0]["packet"]["text"].lower()


async def test_template_lines_are_not_sent_raw_to_the_client(make_session):
    h = await make_session(pack_id="hindi")
    strings = h.of("session_ready")[-1]["strings"]
    assert not [k for k, v in strings.items() if "{" in v], "a line with unfilled placeholders reached the client"
    assert "family.taken_over" not in strings and "family.briefing_quiet" not in strings


def test_every_pack_has_the_family_notice_lines(packs):
    for pid, pack in packs.items():
        assert "family.taken_over" in pack.lines and "family.briefing_quiet" in pack.lines, pid


async def test_resume_during_the_call_means_no_late_connected_events(make_session):
    h = await make_session(pack_id="hindi")
    for el in ("app_chat", "app_clock", None):
        await h.tap(el)
    await h.session.handle({"type": "resume"})                       # Mom unlocked before the router finished
    await asyncio.sleep(0.2)
    types = [e["type"] for e in h.events]
    after = types[types.index("unfreeze"):]
    assert not {"call_taken_over", "family_view"} & set(after) and not h.session.frozen
    assert h.session.connected_contact is None
