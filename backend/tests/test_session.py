"""Session 2 'done when' tests: refusal, struggle, freeze, escalation order, redaction, Groq failure,
pack swap. Everything runs in mock mode; no network."""
import json

import httpx
import pytest

from app.brain import Brain
from app.config import PROJECT_ROOT
from app.errors import GroqError
from app.groq_client import GroqClient
from app.languages import load_all, load_pack

from .conftest import FAKE_KEY, FakeGroq, http_client

SECRET_OTP = "482916"


def spoken(h, since=0):
    return [e["text"] for e in h.since(since) if e["type"] == "speak" and e["audience"] == "mom"]


# ------------------------------------------------------------- delegate is refused
@pytest.mark.parametrize("phrase", ["Beta tu hi daba de", "तू ही दबा दे", "बेटा तू ही दबा दे", "tu hi bhar de"])
async def test_delegate_is_refused_and_nothing_advances(make_session, phrase):
    h = await make_session()
    await h.advance_to("tap_link")
    step_before, fields_before = h.session.step.id, dict(h.session.field_values)
    mark = h.last_seq
    await h.say(phrase)
    new = h.since(mark)
    assert [e["type"] for e in new if e["type"] not in ("transcript", "intent_detected", "struggle_update")] == [
        "pointer_pulse", "speak"
    ]
    refusal = h.session.pack.render("refusal")
    assert spoken(h, mark) == [refusal]
    pulse = next(e for e in new if e["type"] == "pointer_pulse")
    assert pulse["target_element_id"] == h.session.step.target and pulse["arrow"] is True
    assert h.session.step.id == step_before and h.session.field_values == fields_before
    assert not [e for e in new if e["type"] in ("step_completed", "screen_changed", "workflow_completed", "tap_result")]
    assert h.session.tracker.get(step_before).repeat_query_count == 1  # counts as a repeat query


async def test_saying_it_is_done_does_not_advance(make_session):
    h = await make_session(groq=FakeGroq({"intent": "CONFIRM_DONE"}))
    await h.say("हाँ दबा दियो")
    assert h.session.step.id == "open_messages"
    assert not h.of("step_completed")


# ------------------------------------------------------------- struggle score and freeze
async def test_score_of_three_triggers_freeze_from_wrong_taps(make_session):
    h = await make_session()
    await h.tap("app_chat")
    await h.tap("app_clock")
    assert not h.session.frozen
    assert h.session.tracker.get("open_messages").score == 2
    await h.tap(None)  # tapping empty space is outside the target too
    assert h.session.frozen
    freeze = h.of("freeze")[0]
    assert freeze["reason"] == "struggle" and freeze["title"] and freeze["body"]
    await h.session.wait_escalation()


async def test_score_of_three_mixed_signals(make_session):
    h = await make_session()
    await h.tap("app_chat")                    # wrong tap -> 1
    await h.say("tu hi daba de")               # delegate = repeat query -> 2
    assert not h.session.frozen
    await h.say("samajh koni aave")            # distress -> 3
    assert h.session.frozen
    s = h.session.tracker.get("open_messages")
    assert (s.wrong_tap_count, s.repeat_query_count, s.distress_detected, s.score) == (1, 1, True, 3)
    await h.session.wait_escalation()


async def test_delegate_that_reaches_three_still_refuses_then_freezes(make_session):
    h = await make_session()
    await h.tap("app_chat")
    await h.tap("app_clock")
    mark = h.last_seq
    await h.say("tu hi daba de")
    kinds = [e["type"] for e in h.since(mark)]
    assert "freeze" in kinds
    assert h.session.pack.render("refusal") in spoken(h, mark)
    assert kinds.index("speak") < kinds.index("freeze")
    assert not h.of("step_completed")
    await h.session.wait_escalation()


async def test_pointer_grows_as_struggle_grows_and_help_gets_simpler(make_session):
    h = await make_session()
    await h.tap("app_chat")
    await h.tap("app_clock")
    sizes = [e["size"] for e in h.of("pointer_pulse")]
    assert sizes == ["normal", "large", "xlarge"]
    pack = h.session.pack
    assert pack.render("parent_leave.open_messages.simple") in spoken(h)


async def test_first_help_request_is_free_second_counts(make_session):
    h = await make_session()
    await h.say("ye kya hai")
    assert h.session.tracker.get("open_messages").score == 0
    await h.say("phir se bolo")
    assert h.session.tracker.get("open_messages").score == 1


async def test_struggle_resets_when_step_completes(make_session):
    h = await make_session()
    await h.tap("app_chat")
    await h.tap("app_clock")
    assert h.session.tracker.get("open_messages").score == 2
    await h.tap("app_messages")
    assert h.session.tracker.get("open_messages").score == 0
    assert h.session.tracker.get("open_sms").score == 0
    last = h.of("struggle_update")[-1]
    assert last["step_id"] == "open_sms" and last["struggle_score"] == 0


async def test_hesitation_on_high_risk_step_freezes(make_session):
    h = await make_session()
    await h.session.handle({"type": "hesitate", "seconds": 15})
    assert not h.session.frozen  # ordinary step: only a gentle nudge
    await h.advance_to("enter_otp")
    assert h.session.step.high_risk and not h.session.frozen
    await h.session.handle({"type": "hesitate", "seconds": 15})
    assert h.session.frozen
    assert h.of("freeze")[0]["reason"] == "high_risk"
    await h.session.wait_escalation()


async def test_fear_on_high_risk_step_freezes_even_at_low_score(make_session):
    h = await make_session()
    await h.advance_to("enter_otp")
    await h.say("dar lage")
    assert h.session.frozen and h.of("freeze")[0]["reason"] == "high_risk"
    await h.session.wait_escalation()


async def test_taps_are_blocked_while_frozen(make_session):
    h = await make_session()
    for _ in range(3):
        await h.tap("app_chat")
    assert h.session.frozen
    await h.tap("app_messages")  # the right button, but the screen is frozen
    assert h.session.step.id == "open_messages"
    assert h.of("tap_result")[-1]["ignored"] is True
    await h.session.wait_escalation()


# ------------------------------------------------------------- escalation order
async def freeze_with(h):
    for _ in range(3):
        await h.tap("app_chat")
    await h.session.wait_escalation()


async def test_vinay_whatsapp_is_sent_before_neha_call_starts(make_session):
    h = await make_session()
    await freeze_with(h)
    esc = [(e["type"], e.get("contact", {}).get("id")) for e in h.events
           if e["type"] in ("call_started", "call_no_answer", "whatsapp_sent", "call_connected")]
    assert esc == [
        ("call_started", "vinay"),
        ("call_no_answer", "vinay"),
        ("whatsapp_sent", "vinay"),
        ("call_started", "neha"),
        ("call_connected", "neha"),
    ]
    seq = {(e["type"], e["contact"]["id"]): e["seq"] for e in h.of("call_started", "whatsapp_sent")}
    assert seq[("whatsapp_sent", "vinay")] < seq[("call_started", "neha")]
    # the freeze comes before any call, and the connected contact hears the briefing
    assert h.of("freeze")[0]["seq"] < h.of("call_started")[0]["seq"]
    briefing = [e for e in h.of("speak") if e["audience"] == "neha"]
    assert len(briefing) == 1 and briefing[0]["reason"] == "briefing"
    assert h.session.telephony.whatsapps == ["vinay"]  # Neha answered, so no WhatsApp for her


async def test_nobody_answers_everyone_has_the_packet_and_screen_stays_frozen(make_session):
    h = await make_session()
    h.session.telephony.answer_overrides.update({k: False for k in ["vinay", "neha", "rakesh", "sunita", "amit"]})
    await freeze_with(h)
    assert h.session.telephony.calls == ["vinay", "neha", "rakesh", "sunita", "amit"]
    assert h.session.telephony.whatsapps == ["vinay", "neha", "rakesh", "sunita", "amit"]
    order = [(e["type"], e["contact"]["id"]) for e in h.of("call_started", "whatsapp_sent")]
    assert order == [
        ("call_started", "vinay"), ("whatsapp_sent", "vinay"),
        ("call_started", "neha"), ("whatsapp_sent", "neha"),
        ("call_started", "rakesh"), ("whatsapp_sent", "rakesh"),
        ("call_started", "sunita"), ("whatsapp_sent", "sunita"),
        ("call_started", "amit"), ("whatsapp_sent", "amit"),
    ]
    assert h.of("escalation_finished")[0]["outcome"] == "nobody_answered"
    assert h.session.frozen and h.session.freeze_phase == "informed"
    assert h.session.pack.render("family_informed") in spoken(h)
    # the same packet went to everybody
    assert len({e["packet"]["packet_id"] for e in h.of("whatsapp_sent")}) == 1


async def test_changing_contact_order_changes_who_is_called(make_session):
    h = await make_session()
    await h.session.configure(contact_order=["neha", "vinay", "rakesh", "sunita", "amit"])
    await freeze_with(h)
    assert h.session.telephony.calls == ["neha"]  # Neha answers first now
    assert h.of("call_connected")[0]["contact"]["id"] == "neha"


async def test_packet_contents(make_session):
    h = await make_session()
    await h.advance_to("tap_link")
    await h.say("beta ye kya hai")
    await h.say("tu hi daba de")
    await h.tap("btn_back")
    await h.tap("sms_body")
    await h.session.wait_escalation()
    packet = h.of("whatsapp_sent")[0]["packet"]
    assert packet["workflow"]["id"] == "parent_leave_approval"
    assert packet["stuck_on"]["element_id"] == "link_approval"
    assert packet["step"]["id"] == "tap_link" and packet["step"]["total"] == 5
    assert packet["last_transcripts"] == ["beta ye kya hai", "tu hi daba de"]
    assert packet["screen_snapshot"]["screen_id"] == "sms_thread"
    assert packet["text"].count("\n") > 5


async def test_resume_releases_freeze_and_gives_fresh_start(make_session):
    h = await make_session()
    await freeze_with(h)
    await h.session.handle({"type": "resume"})
    assert not h.session.frozen and h.session.tracker.get("open_messages").score == 0
    await h.tap("app_messages")
    assert h.session.step.id == "open_sms"


# ------------------------------------------------------------- redaction
async def test_otp_never_appears_in_packet_or_in_text_sent_to_groq(make_session):
    groq = FakeGroq({"intent": "ASK_HELP"})
    h = await make_session(groq=groq)
    await h.advance_to("enter_otp")
    await h.type("otp_field", SECRET_OTP)
    await h.say(f"mera otp {SECRET_OTP} hai kya karun")
    await h.say("code 4 8 2 9 1 6 hai")
    await h.say("password is hunter2")
    await h.say("chaar aath do nau ek chhe")  # spoken digits (Marwadi pack digit words)
    await h.session.handle({"type": "hesitate", "seconds": 20})  # high-risk -> freeze + packet
    await h.session.wait_escalation()

    assert groq.calls, "Groq should have been called for the free-form sentences"
    for system, user in groq.calls:
        for leak in (SECRET_OTP, "4 8 2 9 1 6", "hunter2", "482916"):
            assert leak not in user and leak not in system
    assert "chaar aath do nau" not in groq.calls[-1][1]

    packet = h.of("whatsapp_sent")[0]["packet"]
    blob = json.dumps(packet, ensure_ascii=False)
    for leak in (SECRET_OTP, "4 8 2 9 1 6", "hunter2"):
        assert leak not in blob
    assert "•" in blob  # it was masked, not just dropped

    # no event other than Mom's own screen definition carries the code (family phones never see it)
    for e in h.events:
        if e["type"] != "screen_changed":
            assert SECRET_OTP not in json.dumps(e, ensure_ascii=False), e["type"]
    briefing = [e["text"] for e in h.of("speak") if e["audience"] != "mom"]
    assert briefing and all(SECRET_OTP not in b for b in briefing)


async def test_typed_field_value_is_never_echoed(make_session):
    h = await make_session()
    await h.advance_to("enter_otp")
    await h.type("otp_field", SECRET_OTP)
    ev = h.of("field_state")[-1]
    assert ev["filled"] is True and ev["length"] == 6 and "value" not in ev
    await h.session.handle({"type": "hesitate", "seconds": 20})
    await h.session.wait_escalation()
    snap = h.of("whatsapp_sent")[0]["packet"]["screen_snapshot"]
    field = next(e for e in snap["elements"] if e["id"] == "otp_field")
    assert field["filled"] is True and field["value"] == "••••"
    banner = next(e for e in snap["elements"] if e["id"] == "otp_notice")
    assert SECRET_OTP not in banner["label"]


# ------------------------------------------------------------- Groq failure still helps
@pytest.mark.parametrize(
    "groq",
    [
        FakeGroq(exc=GroqError("Groq request timed out.")),
        FakeGroq(exc=TimeoutError()),
        FakeGroq(delay=5.0),                               # slower than the brain's own timeout
        FakeGroq({"intent": "NOT_A_REAL_INTENT"}),
        FakeGroq({"not": "even close"}),
    ],
    ids=["groq-timeout", "timeout-error", "too-slow", "bad-intent", "bad-shape"],
)
async def test_groq_failure_repeats_the_step_help_line(make_session, groq):
    h = await make_session(groq=groq)
    mark = h.last_seq
    await h.say("yeh kya likha hai")
    assert spoken(h, mark) == [h.session.pack.render("parent_leave.open_messages.help")]
    assert h.of("pointer_pulse")[-1]["target_element_id"] == "app_messages"
    assert h.of("intent_detected")[-1]["source"] == "fallback"


async def test_real_groq_client_timeout_gives_helpful_reply(live_settings, make_session):
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    client = GroqClient(live_settings, http=http_client(handler, "https://api.groq.com/openai/v1"))
    h = await make_session()
    h.session.brain = Brain(client)
    mark = h.last_seq
    await h.say("yeh kya likha hai")
    assert spoken(h, mark) == [h.session.pack.render("parent_leave.open_messages.help")]


async def test_mock_mode_groq_is_never_called_over_network(make_session, no_network):
    h = await make_session()
    h.session.brain = Brain(GroqClient(h.session.settings))  # LIVE_APIS=false -> mock client
    await h.say("yeh kya likha hai")
    assert h.of("intent_detected")[-1]["source"] == "fallback"


async def test_groq_valid_answers_are_used_but_state_machine_decides(make_session):
    ok = FakeGroq({"intent": "ASK_WHERE", "reply_line": "parent_leave.open_messages.simple"})
    h = await make_session(groq=ok)
    mark = h.last_seq
    await h.say("kaha hai")  # Hinglish: keyword 'kahan hai' absent in Marwadi pack, so Groq decides
    assert spoken(h, mark) == [h.session.pack.render("parent_leave.open_messages.simple")]
    assert h.of("intent_detected")[-1]["source"] == "llm"

    # an LLM claiming a line id that is not allowed for this step is ignored
    bad = FakeGroq({"intent": "ASK_HELP", "reply_line": "parent_leave.enter_otp.help"})
    h2 = await make_session(groq=bad)
    mark = h2.last_seq
    await h2.say("kuch bhi")
    assert spoken(h2, mark) == [h2.session.pack.render("parent_leave.open_messages.help")]


async def test_llm_generated_text_is_flagged_and_redacted(make_session):
    g = FakeGroq({"intent": "ASK_EXPLAIN", "reply_text": f"Yeh ek lamba code {SECRET_OTP} hota hai"})
    h = await make_session(groq=g)
    await h.say("link kya hota hai")
    sp = [e for e in h.of("speak") if e["reason"] == "generated_answer"][0]
    assert sp["source"] == "generated" and sp["needs_review"] is True and sp["line_id"] is None
    assert SECRET_OTP not in sp["text"]


async def test_llm_saying_delegate_is_also_refused(make_session):
    h = await make_session(groq=FakeGroq({"intent": "DELEGATE_ACTION_TO_AI", "reply_text": "ok main daba deta hoon"}))
    mark = h.last_seq
    await h.say("tum is par kuch kar do")  # no keyword; the LLM decides
    assert spoken(h, mark) == [h.session.pack.render("refusal")]
    assert h.session.step.id == "open_messages"


async def test_keywords_beat_the_llm(make_session):
    """Groq misread these two in the smoke test; keywords are checked first and Groq is not asked."""
    g = FakeGroq({"intent": "ASK_EXPLAIN"})
    h = await make_session(groq=g)
    await h.say("समझ कोनी आवे")
    assert not g.calls
    assert h.of("intent_detected")[-1]["intent"] == "DISTRESS"
    await h.say("Beta tu hi daba de")
    assert not g.calls
    assert h.of("intent_detected")[-1]["intent"] == "DELEGATE_ACTION_TO_AI"


# ------------------------------------------------------------- language packs are data only
async def test_swapping_to_hindi_pack_changes_all_text_with_no_code_change(make_session, packs):
    m, hi = packs["marwadi-hindi"], packs["hindi"]
    h = await make_session(pack_id="hindi")
    texts = spoken(h)
    assert hi.render("greeting") in texts and hi.render("parent_leave.open_messages.intro") in texts
    assert m.render("greeting") not in texts
    # full flow incl. refusal and escalation in Hindi
    await h.say("Beta tu hi daba de")
    assert hi.render("refusal") in spoken(h)
    await h.say("समझ नहीं आ रहा")
    await h.tap("app_chat")
    assert h.session.frozen
    await h.session.wait_escalation()
    assert hi.render("freeze_body") in spoken(h)
    assert h.of("freeze")[0]["title"] == hi.render_caption("freeze_title")   # on screen: English
    ready = h.of("session_ready")[0]
    assert ready["pack_id"] == "hindi" and ready["strings"]["ui.send"] == hi.render_caption("ui.send")


DEVANAGARI = __import__("re").compile("[ऀ-ॿ]")


async def test_everything_written_on_screen_is_english_while_the_voice_stays_in_the_family_language(make_session):
    for pack_id in ("marwadi-hindi", "hindi"):
        h = await make_session(pack_id=pack_id)
        await h.say("Beta tu hi daba de")
        await h.tap("app_chat")
        await h.tap("app_chat")
        await h.session.wait_escalation()
        speaks = h.of("speak")
        assert speaks and all(DEVANAGARI.search(e["text"]) for e in speaks if e["line_id"])      # spoken: Hindi/Marwadi
        assert not [e["caption"] for e in speaks if DEVANAGARI.search(e["caption"])]             # shown: English only
        ready = h.of("session_ready")[0]
        assert not [k for k, v in ready["strings"].items() if DEVANAGARI.search(v)]
        assert not DEVANAGARI.search(ready["workflow"]["title"])
        for ev in h.of("freeze"):
            assert not DEVANAGARI.search(ev["title"] + ev["body"])
        for ev in h.of("call_connected"):
            assert not DEVANAGARI.search(ev["briefing_caption"]) and DEVANAGARI.search(ev["briefing_text"])
        for ev in h.of("whatsapp_sent"):
            packet = ev["packet"]
            assert not DEVANAGARI.search(packet["workflow"]["name"] + packet["stuck_on"]["display_name"])


async def test_configure_switches_pack_mid_session(make_session, packs):
    h = await make_session()
    await h.tap("app_messages")
    await h.session.configure(pack_id="hindi")
    assert h.session.step.id == "open_messages" and h.session.pack_id == "hindi"
    assert h.of("session_ready")[-1]["pack_id"] == "hindi"
    assert packs["hindi"].render("greeting") in spoken(h, h.of("session_ready")[-1]["seq"])


async def test_relation_words_can_be_changed(make_session, packs):
    h = await make_session()
    await h.session.configure(relation_words={"mother": "मां"})
    texts = spoken(h, h.of("session_ready")[-1]["seq"])
    assert any("मां" in t for t in texts) and not any("मम्मी" in t for t in texts)


async def test_a_new_language_is_just_a_file(tmp_path, make_session, packs):
    """Copy the Hindi pack under a new id, change a line, load it: works with zero code changes."""
    src = json.loads((PROJECT_ROOT / "languages" / "hindi.json").read_text(encoding="utf-8"))
    src["pack_id"] = "test-lang"
    src["display_name"] = "Test language"
    src["lines"]["greeting"]["text"] = "TESTLANG greeting for {mother}"
    (tmp_path / "test-lang.json").write_text(json.dumps(src, ensure_ascii=False), encoding="utf-8")
    custom = load_all(tmp_path)
    h = await make_session(pack_id="test-lang", packs_override=custom)
    assert "TESTLANG greeting for मम्मी" in spoken(h)
    await h.tap("app_messages")
    assert h.session.step.id == "open_sms"


async def test_unknown_pack_is_a_clean_error(make_session):
    h = await make_session()
    await h.session.handle({"type": "configure", "pack_id": "klingon"})
    assert h.of("error")[-1]["code"] == "bad_request"
    assert h.session.pack_id == "marwadi-hindi"


async def test_every_marwadi_line_is_flagged_for_review(packs):
    assert all(line.needs_review for line in packs["marwadi-hindi"].lines.values())
    for p in packs.values():
        assert p.lines  # no placeholder ids left behind
        assert "placeholder_step_help" not in p.lines


async def test_full_story_completes(make_session):
    h = await make_session()
    for _ in range(5):
        await h.tap(h.session.step.target)
    assert h.session.completed and h.of("workflow_completed")
    await h.tap("app_messages")
    assert h.of("tap_result")[-1]["ignored"] is True
