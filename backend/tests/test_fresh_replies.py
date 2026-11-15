"""Replies should feel alive: Groq writes a fresh answer from context, the state machine stays in charge."""
import json

from tests.conftest import FakeGroq
from tests.test_session import spoken


async def test_fresh_answer_beats_a_canned_line(make_session):
    g = FakeGroq({"intent": "ASK_HELP", "reply_line": "parent_leave.open_messages.help",
                  "reply_text": "Koi baat nahi, laal gole mein jo Messages hai, bas use dabaiye.",
                  "reply_text_en": "No problem, just press Messages in the red circle."})
    h = await make_session(groq=g)
    mark = h.last_seq
    await h.say("mujhe samajh nahi aa raha ye kya hai")
    sp = [e for e in h.since(mark) if e["type"] == "speak" and e["reason"] == "generated_answer"]
    assert len(sp) == 1 and sp[0]["text"].startswith("Koi baat nahi")
    assert sp[0]["caption"] == "No problem, just press Messages in the red circle."


async def test_groq_sees_context_and_the_last_helper_lines(make_session):
    g = FakeGroq({"intent": "ASK_HELP"})
    h = await make_session(groq=g)
    greeting = spoken(h)[0]
    await h.say("ab kya karun")
    sent = json.loads(g.calls[-1][1])
    assert sent["recent_helper_lines"] and greeting in sent["recent_helper_lines"]
    assert sent["reply_language"] == h.session.pack.display_name
    assert sent["struggle_level"] == 0 and sent["button_she_must_press"]


async def test_repeated_questions_do_not_get_the_same_reply_twice(make_session):
    g = FakeGroq()
    replies = iter(["Pehla jawab, laal gola dekhiye.", "Doosra jawab, bas yahan dabaiye."])

    async def varying(system, user):
        g.calls.append((system, user))
        return {"intent": "ASK_HELP", "reply_text": next(replies)}

    g.complete_json = varying
    h = await make_session(groq=g)
    mark = h.last_seq
    await h.say("phir se batao")
    await h.say("phir se batao")
    texts = [t for t in spoken(h, mark) if "jawab" in t]
    assert len(texts) == 2 and texts[0] != texts[1]
    # the second request was told what the first answer was
    assert "Pehla jawab, laal gola dekhiye." in json.loads(g.calls[-1][1])["recent_helper_lines"]


async def test_distress_understood_by_groq_gets_comfort_then_a_fresh_answer(make_session):
    g = FakeGroq({"intent": "DISTRESS", "reply_text": "Ghabrao mat, main yahin hoon. Laal gola dekhiye."})
    h = await make_session(groq=g)
    mark = h.last_seq
    await h.say("mhane kuch aawe koni")        # not in any phrase list: only Groq understands it
    lines = spoken(h, mark)
    assert lines[0] == h.session.pack.render("comfort")
    assert lines[1].startswith("Ghabrao mat")
    assert h.session.step.id == "open_messages"   # nothing advanced; only a real tap can do that


async def test_a_fresh_answer_can_never_advance_or_act(make_session):
    g = FakeGroq({"intent": "CONFIRM_DONE", "reply_text": "Bilkul, ho gaya, main aage badha deta hoon."})
    h = await make_session(groq=g)
    await h.say("ho gaya")
    assert h.session.step.id == "open_messages"
    assert not h.of("step_completed")
