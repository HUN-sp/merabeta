"""Real Android phone support: the `real` find rules, the pages its browser opens, and the read-only watcher."""
import json

import pytest
from fastapi.testclient import TestClient

from app.config import PROJECT_ROOT
from app.main import create_app
from app.workflow import WorkflowError, load_workflow


@pytest.fixture
def client(fast_settings):
    with TestClient(create_app(fast_settings)) as c:
        yield c


def recv_until(ws, type_, limit=200):
    seen = []
    for _ in range(limit):
        msg = ws.receive_json()
        seen.append(msg)
        if msg["type"] == type_:
            return msg, seen
    raise AssertionError(f"never received {type_}; got {[m['type'] for m in seen]}")


def test_leave_workflow_is_ready_for_a_real_phone():
    wf = load_workflow(PROJECT_ROOT / "workflows" / "parent_leave_approval.json")
    assert wf.real_ready
    assert all(s.real and s.real.find for s in wf.steps)
    assert wf.steps[-1].real.allow == {"otp_field": ["class:EditText"]}


def test_real_allow_must_match_allow_taps(tmp_path):
    raw = json.loads((PROJECT_ROOT / "workflows" / "parent_leave_approval.json").read_text(encoding="utf-8"))
    raw["steps"][0]["real"]["allow"] = {"app_phone": ["x"]}
    bad = tmp_path / "parent_leave_approval.json"
    bad.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(WorkflowError):
        load_workflow(bad)


def test_step_started_carries_the_find_rules(client):
    with client.websocket_connect("/ws/session?pack=hindi&client=phone") as ws:
        step, _ = recv_until(ws, "step_started")
        assert step["real"]["find"] == ["=Messages", "Messages"]
        assert step["target_element_id"] == "app_messages"


def test_demo_pages_for_the_phone_browser(client):
    assert "Please approve or decline" in client.get("/leave").text
    assert ">Approve<" in client.get("/leave").text
    otp = client.get("/leave/otp").text
    assert "Verify OTP" in otp and ">Verify<" in otp and "482916" in otp   # synthetic demo code
    assert "Leave approved" in client.get("/leave/done").text


def test_phone_info_gives_sms_text_with_the_leave_url(client):
    info = client.get("/api/phone/info").json()
    assert "parent_leave_approval" in info["workflows"]
    if info["server_url"]:
        assert info["leave_url"] in info["sms_text"] and "Parent leave approval" in info["sms_text"]


def test_observer_sees_the_story_but_cannot_move_it(client):
    with client.websocket_connect("/ws/session?pack=hindi&client=phone") as phone:
        recv_until(phone, "speak")
        with client.websocket_connect("/ws/session?observe=latest") as watcher:
            first, seen = recv_until(watcher, "pointer_pulse")
            assert seen[0]["type"] == "session_ready" and seen[0]["resumed"] is True
            assert all(m.get("replayed") for m in seen)
            assert not any(m["type"] == "speak" for m in seen)           # no speech is replayed
            # the watcher tries everything it should NOT be allowed to do
            for msg in ({"type": "tap", "element_id": "app_messages"}, {"type": "restart"},
                        {"type": "utterance", "text": "tu hi daba de"}, {"type": "reset_demo"}):
                watcher.send_json(msg)
            watcher.send_json({"type": "ping"})
            assert recv_until(watcher, "pong")[0]["type"] == "pong"
            # the phone taps for real: the watcher sees it, Mom's own voice is not sent to the watcher
            phone.send_json({"type": "tap", "element_id": "app_messages"})
            done, seen2 = recv_until(watcher, "step_completed")
            assert done["step_id"] == "open_messages" and done["caused_by"] == "tap"
            _, more = recv_until(watcher, "pointer_pulse")
            assert not any(m["type"] == "speak" and m["audience"] == "mom" for m in seen2 + more)
        # the watcher's taps never reached the story: the phone is on step 2, not step 3 or restarted
        phone.send_json({"type": "tap", "element_id": "thread_college"})
        completed = []
        while not completed or completed[-1] != "open_sms":
            step, _ = recv_until(phone, "step_completed")
            completed.append(step["step_id"])
        assert completed == ["open_messages", "open_sms"]   # exactly the two real taps, nothing from the watcher


def test_observer_can_release_the_freeze(client):
    with client.websocket_connect("/ws/session?pack=hindi&client=phone") as phone:
        recv_until(phone, "speak")
        for _ in range(3):
            phone.send_json({"type": "tap", "element_id": "app_chat"})
        recv_until(phone, "freeze")
        recv_until(phone, "escalation_finished")
        with client.websocket_connect("/ws/session?observe=latest") as watcher:
            recv_until(watcher, "freeze")
            watcher.send_json({"type": "resume"})
            recv_until(watcher, "unfreeze")
        recv_until(phone, "unfreeze")


def test_observer_without_a_phone_gets_a_calm_error(client):
    with client.websocket_connect("/ws/session?observe=latest") as watcher:
        msg = watcher.receive_json()
        assert msg["type"] == "error" and msg["code"] == "no_session"


def test_android_helper_cannot_act_for_the_person():
    """Invariant 1 on a real phone: no click/gesture/typing API and no gesture permission anywhere in the app."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("zero_agency", PROJECT_ROOT / "scripts" / "check_android_zero_agency.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.problems() == []
    # and the check itself really catches things (so a pass means something)
    assert any("performAction" in p for p in [x for x in ["performAction"] if mod.re.search(mod.FORBIDDEN_CODE[0], "node.performAction(1)")])
