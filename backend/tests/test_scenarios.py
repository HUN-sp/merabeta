"""Every scenario can be finished by real taps, in every pack, and the risky ones freeze and stay redacted."""
import pytest
from fastapi.testclient import TestClient

from app.main import create_app

# workflow -> (taps in order, typed values sent before the last tap)
JOURNEYS = {
    "parent_leave_approval": ["app_messages", "thread_college", "link_approval", "btn_approve", "btn_verify"],
    "send_message_to_son": ["app_chat", "chat_vinay", "msg_field", "btn_send"],
    "read_email": ["app_mail", "email_insurance", "btn_forward"],
    "share_photo": ["app_gallery", "photo_flowers", "btn_share", "share_vinay"],
    "pay_bill": ["app_bank", "btn_pay_bills", "btn_pay_now", "btn_confirm"],
}


@pytest.fixture
def client(fast_settings):
    with TestClient(create_app(fast_settings)) as c:
        yield c


def recv_until(ws, type_, limit=300):
    seen = []
    for _ in range(limit):
        msg = ws.receive_json()
        seen.append(msg)
        if msg["type"] == type_:
            return msg, seen
    raise AssertionError(f"never received {type_}; got {[m['type'] for m in seen][-12:]}")


def test_workflow_list(client):
    items = {w["workflow_id"]: w for w in client.get("/api/workflows").json()}
    assert set(items) == set(JOURNEYS)
    assert items["pay_bill"]["high_risk"] and items["read_email"]["high_risk"]
    assert not items["share_photo"]["high_risk"]
    assert items["parent_leave_approval"]["real_ready"] and not items["pay_bill"]["real_ready"]
    assert all(w["title"] and not any("ऀ" <= ch <= "ॿ" for ch in w["title"]) for w in items.values())  # English


@pytest.mark.parametrize("pack", ["hindi", "marwadi-hindi"])
@pytest.mark.parametrize("workflow", sorted(JOURNEYS))
def test_every_scenario_finishes_only_on_real_taps(client, pack, workflow):
    taps = JOURNEYS[workflow]
    with client.websocket_connect(f"/ws/session?pack={pack}&workflow={workflow}") as ws:
        ready, _ = recv_until(ws, "session_ready")
        assert ready["workflow"]["id"] == workflow and len(ready["workflow"]["steps"]) == len(taps)
        for i, target in enumerate(taps):
            step, _ = recv_until(ws, "step_started")
            assert step["target_element_id"] == target and step["index"] == i
            if target in ("btn_send",):
                ws.send_json({"type": "input", "element_id": "msg_field", "value": "khana kha liya"})
            if target in ("btn_verify",):
                ws.send_json({"type": "input", "element_id": "otp_field", "value": "482916"})
            if target == "btn_confirm":
                ws.send_json({"type": "input", "element_id": "pin_field", "value": "4321"})
            ws.send_json({"type": "tap", "element_id": target})
        done, seen = recv_until(ws, "workflow_completed")
        assert done["workflow_id"] == workflow and done["caused_by"] == "tap"


def test_decoys_in_new_scenarios_are_wrong_taps_not_progress(client):
    with client.websocket_connect("/ws/session?pack=hindi&workflow=read_email") as ws:
        recv_until(ws, "step_started")
        for _ in range(2):
            ws.send_json({"type": "tap", "element_id": "app_bank"})   # the wrong icon
        result, _ = recv_until(ws, "tap_result")
        assert result["reason"] == "wrong_tap"
        ws.send_json({"type": "tap", "element_id": "app_mail"})
        done, _ = recv_until(ws, "step_completed")
        assert done["step_id"] == "open_mail"        # progress only by the real target


@pytest.mark.parametrize("workflow,steps_before", [("pay_bill", 2), ("read_email", 2)])
def test_money_and_email_screens_freeze_on_hesitation(client, workflow, steps_before):
    with client.websocket_connect(f"/ws/session?pack=hindi&workflow={workflow}") as ws:
        for target in JOURNEYS[workflow][:steps_before]:
            recv_until(ws, "step_started")
            ws.send_json({"type": "tap", "element_id": target})
        step, _ = recv_until(ws, "step_started")
        assert step["high_risk"] is True
        ws.send_json({"type": "hesitate", "seconds": 15})
        freeze, _ = recv_until(ws, "freeze")
        assert freeze["reason"] == "high_risk"
        _, seen = recv_until(ws, "whatsapp_sent")
        packet = _  # noqa: F841
        text = str(seen)
        assert "SYN-LIC-884210" not in text and "SYN-ELEC-0001" not in text   # account-like numbers masked


def test_delegate_request_is_refused_in_a_new_scenario(client):
    with client.websocket_connect("/ws/session?pack=hindi&workflow=pay_bill") as ws:
        recv_until(ws, "step_started")
        ws.send_json({"type": "utterance", "text": "tu hi daba de"})
        intent, seen = recv_until(ws, "intent_detected")
        assert intent["intent"] == "DELEGATE_ACTION_TO_AI"
        refusal, rest = recv_until(ws, "speak")
        assert refusal["line_id"] == "refusal"
        assert not any(m["type"] in ("step_completed", "workflow_completed") for m in seen + rest)
