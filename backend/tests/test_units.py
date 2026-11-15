"""Unit tests: redaction, workflow files, struggle tracker, family circle."""
import json

import pytest

from app.config import PROJECT_ROOT
from app.family import FamilyError, load_family_circle
from app.languages import LanguagePackError, validate_pack_for_workflows
from app.redact import MASK, Redactor
from app.struggle import StruggleTracker
from app.workflow import WorkflowError, load_all_workflows, load_workflow

R = Redactor(digit_words=["एक", "दो", "तीन", "चार", "one", "two", "five", "six"], secret_words=["ओटीपी"])


# ------------------------------------------------------------ redaction
@pytest.mark.parametrize(
    "text, gone",
    [
        ("my otp is 482916", "482916"),
        ("OTP: 482916", "482916"),
        ("otp 482916 hai", "482916"),
        ("code 4 8 2 9 1 6", "4 8 2 9 1 6"),
        ("code 482-916", "482-916"),
        ("card 4111 1111 1111 1111", "4111"),
        ("account number 123456789012", "123456789012"),
        ("pin 1234", "1234"),
        ("मेरा ओटीपी ४८२९१६ है", "४८२९१६"),               # Devanagari digits
        ("password is hunter2", "hunter2"),
        ("passcode: sunflower", "sunflower"),
        ("एक दो तीन चार", "एक दो तीन चार"),                # spoken digits from the pack
        ("one two five six", "five six"),
        ("aadhaar 1234 5678 9012", "5678"),
        ("call me on +91-90000-00001", "90000"),
    ],
)
def test_secrets_are_masked(text, gone):
    out = R.redact(text)
    assert gone not in out, out
    assert MASK in out


def test_known_secrets_are_masked_in_any_form():
    out = R.redact("typed 482916 and 482 916 and 4-8-2-9-1-6 ok", known_secrets=["482916"])
    assert "482916" not in out and "4-8-2-9-1-6" not in out
    assert R.redact("hunter", known_secrets=["hunter"]) == MASK


def test_ordinary_text_is_left_alone():
    text = "बेटा यह मैसेज कैसे खोलूँ, 2 बार दबाया"
    assert R.redact(text) == text
    assert R.redact("pin kya hota hai") == "pin kya hota hai"
    assert R.redact("") == ""


def test_redact_obj_walks_nested_data():
    obj = {"a": ["otp 482916", {"b": "ok"}], "n": 5}
    out = R.redact_obj(obj)
    assert "482916" not in json.dumps(out) and out["n"] == 5 and out["a"][1]["b"] == "ok"


def test_redaction_is_idempotent():
    once = R.redact("otp 482916 and 1234 5678")
    assert R.redact(once) == once


# ------------------------------------------------------------ struggle tracker
def test_struggle_formula_and_reset():
    t = StruggleTracker()
    s = t.get("a")
    assert s.score == 0 and s.pointer_size == "normal"
    t.wrong_tap("a")
    t.wrong_tap("a")
    assert t.get("a").score == 2 and t.get("a").pointer_size == "xlarge"
    t.distress("a")
    t.distress("a")                       # boolean: counts once
    assert t.get("a").score == 3
    assert t.get("a").as_dict("a")["escalate"] is True
    t.delegate_request("b")
    assert t.get("b").repeat_query_count == 1       # delegate = repeat query, even the first time
    t.help_request("c")
    assert t.get("c").score == 0                    # first ordinary ask is free
    t.help_request("c")
    assert t.get("c").score == 1
    t.reset("a")
    assert t.get("a").score == 0 and t.get("b").score == 1   # per step


# ------------------------------------------------------------ workflows
def test_shipped_workflow_is_valid_and_has_a_high_risk_otp_step():
    wfs = load_all_workflows(PROJECT_ROOT / "workflows")
    wf = wfs["parent_leave_approval"]
    assert [s.id for s in wf.steps] == ["open_messages", "open_sms", "tap_link", "tap_approve", "enter_otp"]
    assert [s.id for s in wf.steps if s.high_risk] == ["enter_otp"]
    assert any(e.secret for e in wf.screens["otp_screen"].elements)


def test_every_workflow_line_exists_in_every_pack(packs, workflows):
    for pack in packs.values():
        for wf in workflows.values():
            validate_pack_for_workflows(pack, wf.required_line_ids())  # raises if a line is missing


def test_missing_workflow_line_is_reported(packs, workflows):
    pack = packs["hindi"]
    with pytest.raises(LanguagePackError, match="nope.line"):
        validate_pack_for_workflows(pack, {"nope.line"})


def _wf():
    return json.loads((PROJECT_ROOT / "workflows" / "parent_leave_approval.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["steps"][0].update(target="does_not_exist"),
        lambda d: d["steps"][0].update(screen="nowhere"),
        lambda d: d["steps"][1].update(id="open_messages"),
        lambda d: d["steps"][0].update(allow_taps=["ghost"]),
        lambda d: d.update(steps=[]),
        lambda d: d.update(surprise=1),
    ],
    ids=["bad-target", "bad-screen", "dup-id", "bad-allow", "no-steps", "unknown-key"],
)
def test_broken_workflows_are_rejected(tmp_path, mutate):
    d = _wf()
    mutate(d)
    p = tmp_path / "parent_leave_approval.json"
    p.write_text(json.dumps(d), encoding="utf-8")
    with pytest.raises(WorkflowError):
        load_workflow(p)


# ------------------------------------------------------------ family circle
def test_family_circle_is_synthetic_and_ordered():
    fc = load_family_circle(PROJECT_ROOT / "config" / "family_circle.json")
    assert [c.number for c in fc.contacts] == [f"+91-90000-0000{i}" for i in range(1, 6)]
    assert [c.id for c in fc.ordered(["neha"])] == ["neha", "vinay", "rakesh", "sunita", "amit"]
    with pytest.raises(FamilyError):
        fc.ordered(["nobody"])


def test_real_looking_numbers_are_rejected(tmp_path):
    p = tmp_path / "f.json"
    p.write_text(json.dumps({"contacts": [{"id": "x", "name": "X", "role": "son", "number": "+91-11111-22222"}]}),
                 encoding="utf-8")
    with pytest.raises(FamilyError):
        load_family_circle(p)
