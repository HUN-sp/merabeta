"""Session 4: family setup (saved by the backend), reset_demo, pacing of the escalation display."""
import json

import pytest
from fastapi.testclient import TestClient

from app.escalation import EscalationRouter
from app.family import Contact, SimBehaviour
from app.main import create_app

from .test_ws import recv_until


@pytest.fixture
def client(fast_settings):
    with TestClient(create_app(fast_settings)) as c:
        yield c


def contacts_of(view):
    return view["contacts"]


def test_default_setup_view(client):
    view = client.get("/api/setup").json()
    assert view["pack_id"] == "marwadi-hindi" and view["relation_words"] == {}
    assert [c["name"] for c in view["contacts"]] == ["Vinay", "Neha Didi", "Rakesh Mama", "Sunita Bua", "Amit Chacha"]
    assert {p["pack_id"] for p in view["packs"]} == {"marwadi-hindi", "hindi"}
    assert view["number_format"] == "+91-90000-xxxxx"
    # no "sim" internals leak into the setup view
    assert all(set(c) == {"id", "name", "role", "number"} for c in view["contacts"])


def test_reordering_is_saved_by_the_backend_and_survives_a_restart(fast_settings):
    with TestClient(create_app(fast_settings)) as c:
        view = c.get("/api/setup").json()
        a, b, *rest = view["contacts"]
        saved = c.put("/api/setup", json={**view, "contacts": [b, a, *rest], "relation_words": {"mother": "Mummy"}})
        assert saved.status_code == 200
        assert [x["id"] for x in saved.json()["contacts"]] == [b["id"], a["id"], *[x["id"] for x in rest]]
    assert (fast_settings.data_dir / "family_setup.json").exists()
    with TestClient(create_app(fast_settings)) as c2:  # a fresh app process reads the saved file
        again = c2.get("/api/setup").json()
        assert [x["id"] for x in again["contacts"]] == [b["id"], a["id"], *[x["id"] for x in rest]]
        assert again["relation_words"] == {"mother": "Mummy"}


def test_numbers_outside_the_synthetic_range_are_rejected_and_nothing_is_saved(client, fast_settings):
    view = client.get("/api/setup").json()
    bad = [*view["contacts"][:-1], {"name": "Real Person", "role": "other", "number": "+91-11111-22222"}]
    r = client.put("/api/setup", json={**view, "contacts": bad})
    assert r.status_code == 422
    assert any("synthetic" in p for p in r.json()["detail"])
    assert not (fast_settings.data_dir / "family_setup.json").exists()
    assert len(client.get("/api/setup").json()["contacts"]) == 5
    for number in ("+91-90000-1", "9000000001", "+91-90000-0000a", "+91-90001-00001", ""):
        worse = [{"name": "X", "role": "other", "number": number}]
        assert client.put("/api/setup", json={**view, "contacts": worse}).status_code == 422


def test_other_setup_mistakes_are_rejected(client):
    view = client.get("/api/setup").json()
    v1 = view["contacts"][0]
    assert client.put("/api/setup", json={**view, "pack_id": "klingon"}).status_code == 422
    assert client.put("/api/setup", json={**view, "contacts": []}).status_code == 422
    dup = [v1, {"name": "Twin", "role": "other", "number": v1["number"]}]
    assert client.put("/api/setup", json={**view, "contacts": dup}).status_code == 422
    assert client.put("/api/setup", json={**view, "relation_words": {"cousin": "x"}}).status_code == 422
    assert client.put("/api/setup", json={**view, "relation_words": {"mother": "{evil}"}}).status_code == 422
    too_many = [{"name": f"P{i}", "role": "other", "number": f"+91-90000-0010{i}"} for i in range(6)]
    assert client.put("/api/setup", json={**view, "contacts": too_many}).status_code == 422
    assert client.put("/api/setup", json=[1, 2]).status_code == 422


def test_add_remove_and_new_contact_defaults(client):
    view = client.get("/api/setup").json()
    kept = view["contacts"][:2]
    added = {"name": "Chacha", "role": "other", "number": "+91-90000-00077"}
    out = client.put("/api/setup", json={**view, "contacts": [*kept, added]}).json()
    assert [c["name"] for c in out["contacts"]] == ["Vinay", "Neha Didi", "Chacha"]
    new_id = out["contacts"][2]["id"]
    assert new_id and new_id not in {c["id"] for c in kept}
    with client.websocket_connect("/ws/session") as ws:
        ready = ws.receive_json()
        assert [c["name"] for c in ready["contacts"]] == ["Vinay", "Neha Didi", "Chacha"]


def test_changing_the_contact_order_changes_who_is_called(client):
    view = client.get("/api/setup").json()
    vinay, neha, *rest = view["contacts"]
    client.put("/api/setup", json={**view, "contacts": [neha, vinay, *rest]})
    with client.websocket_connect("/ws/session?pack=hindi") as ws:
        recv_until(ws, "speak")
        for _ in range(3):
            ws.send_json({"type": "tap", "element_id": "app_chat"})
        _, seen = recv_until(ws, "escalation_finished")
        calls = [m["contact"]["id"] for m in seen if m["type"] == "call_started"]
        assert calls == [neha["id"]]                       # Neha first, and she picks up
        assert not [m for m in seen if m["type"] == "whatsapp_sent"]


def test_saved_pack_and_relation_words_reach_the_session(client):
    view = client.get("/api/setup").json()
    client.put("/api/setup", json={**view, "pack_id": "hindi", "relation_words": {"mother": "Mummy"}})
    with client.websocket_connect("/ws/session") as ws:
        ready = ws.receive_json()
        assert ready["pack_id"] == "hindi"
        assert ready["strings"]["family.incoming_call"] == "Mom is stuck and needs help"   # on screen: English
        greeting = next(m for m in iter(ws.receive_json, None) if m["type"] == "speak")
        assert greeting["text"].startswith("नमस्ते Mummy")                                    # spoken: her word
        assert "packet.title" in ready["strings"] and "family.resume" in ready["strings"]


def test_delete_restores_the_shipped_defaults(client, fast_settings):
    view = client.get("/api/setup").json()
    client.put("/api/setup", json={**view, "pack_id": "hindi", "contacts": list(reversed(view["contacts"]))})
    assert (fast_settings.data_dir / "family_setup.json").exists()
    out = client.delete("/api/setup").json()
    assert out["pack_id"] == "marwadi-hindi" and out["contacts"][0]["name"] == "Vinay"
    assert not (fast_settings.data_dir / "family_setup.json").exists()


def test_a_damaged_saved_file_falls_back_to_defaults(fast_settings):
    fast_settings.data_dir.mkdir(parents=True, exist_ok=True)
    (fast_settings.data_dir / "family_setup.json").write_text('{"pack_id": "hindi", "contacts": [{"id": "x"', encoding="utf-8")
    with TestClient(create_app(fast_settings)) as c:
        assert c.get("/api/setup").json()["contacts"][0]["name"] == "Vinay"
    bad_number = {"pack_id": "hindi", "contacts": [{"id": "x", "name": "X", "role": "other", "number": "+91-11111-22222"}]}
    (fast_settings.data_dir / "family_setup.json").write_text(json.dumps(bad_number), encoding="utf-8")
    with TestClient(create_app(fast_settings)) as c:
        assert c.get("/api/setup").json()["pack_id"] == "marwadi-hindi"  # a real number can never be loaded


def test_languages_endpoint_lists_relation_words(client):
    packs = {p["pack_id"]: p for p in client.get("/api/languages").json()}
    assert packs["hindi"]["relation_words"]["mother"]


async def test_reset_demo_clears_who_answers_and_restarts(make_session):
    h = await make_session()
    await h.session.handle({"type": "configure", "answers": {"neha": False, "rakesh": False}})
    assert h.session.telephony.answer_overrides == {"neha": False, "rakesh": False}
    await h.tap("app_messages")
    assert h.session.step_index == 1
    await h.session.handle({"type": "reset_demo"})
    assert h.session.telephony.answer_overrides == {}
    assert h.session.step_index == 0 and not h.session.frozen
    assert h.events[-3]["type"] in {"pointer_pulse", "speak", "struggle_update"}
    assert h.of("session_ready")[-1]["caused_by"] == "restart"


async def test_nobody_answers_when_the_operator_says_so(make_session):
    h = await make_session()
    await h.session.handle({"type": "configure", "answers": {"neha": False, "rakesh": False, "sunita": False, "amit": False}})
    for _ in range(3):
        await h.tap("app_chat")
    await h.session.wait_escalation()
    assert [e["contact"]["id"] for e in h.of("whatsapp_sent")] == ["vinay", "neha", "rakesh", "sunita", "amit"]
    assert h.of("escalation_finished")[-1]["outcome"] == "nobody_answered"
    assert h.of("freeze_update")[-1]["phase"] == "informed"


class _Tel:
    def __init__(self, log):
        self.log = log

    async def place_call(self, contact, packet):
        from app.escalation import CallResult
        self.log.append(f"call:{contact.id}")
        return CallResult(answered=contact.id == "b")

    async def send_whatsapp(self, contact, packet):
        self.log.append(f"wa:{contact.id}")


async def test_router_pauses_between_missed_packet_and_next_ring():
    log: list[str] = []

    async def fake_sleep(s):
        log.append(f"sleep:{s}")

    async def emit(t, d):
        log.append(t)

    contacts = [Contact(id=i, name=i.upper(), role="other", number=f"+91-90000-0000{n}", sim=SimBehaviour())
                for n, i in enumerate("ab", 1)]
    router = EscalationRouter(_Tel(log), emit, pause_after_missed=1.5, pause_after_packet=2.5, sleep=fake_sleep)
    await router.run(contacts, {"packet_id": "p"}, lambda c: {"briefing_text": "brief"})
    assert log == [
        "escalation_started", "call_started", "call:a", "call_no_answer", "sleep:1.5",
        "wa:a", "whatsapp_sent", "sleep:2.5",
        "call_started", "call:b", "call_connected", "escalation_finished",
    ]


async def test_the_packet_on_a_family_phone_never_holds_the_otp(make_session):
    h = await make_session()
    await h.advance_to("enter_otp")
    await h.type("otp_field", "482916")
    await h.say("mera otp 482916 hai")
    await h.session.handle({"type": "hesitate", "seconds": 15})   # hesitation on the OTP screen freezes it
    assert h.session.frozen
    await h.session.wait_escalation()
    for event in h.events:
        if event["type"] in {"whatsapp_sent", "call_connected", "freeze", "freeze_update", "escalation_started"} \
                or (event["type"] == "speak" and event["audience"] != "mom"):
            assert "482916" not in json.dumps(event, ensure_ascii=False), event["type"]
    assert h.of("whatsapp_sent"), "Vinay's packet was sent"
