"""Fails if the Android helper app could ever act for the person (Invariant 1, zero agency, on a real phone).

It scans the Kotlin sources, the manifest and the accessibility config for anything that presses, swipes, types,
pastes, scrolls or grants the service permission to do so. Run by the backend test suite and by hand:
    python scripts/check_android_zero_agency.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "android" / "app" / "src" / "main"

# Code that would let the app act on another app's screen.
FORBIDDEN_CODE = [
    r"\bperformAction\b", r"\bdispatchGesture\b", r"\bGestureDescription\b", r"\bperformGlobalAction\b",
    r"ACTION_CLICK", r"ACTION_LONG_CLICK", r"ACTION_SET_TEXT", r"ACTION_PASTE", r"ACTION_SCROLL", r"ACTION_FOCUS",
    r"ACTION_ACCESSIBILITY_FOCUS", r"ACTION_SET_SELECTION", r"\bInstrumentation\b", r"\binjectInputEvent\b",
    r"\bsendKeyEvent\b", r"\bRuntime\.getRuntime\(\)", r"\bProcessBuilder\b", r"input\s+tap", r"input\s+text",
]
# Accessibility-config switches that would let Android allow acting.
FORBIDDEN_CONFIG = [r"canPerformGestures", r"canRequestTouchExplorationMode", r"canRequestFilterKeyEvents",
                    r"canControlMagnification", r"canTakeScreenshot", r"flagRequestTouchExplorationMode",
                    r"flagRequestFilterKeyEvents"]


def problems() -> list[str]:
    found: list[str] = []
    if not ROOT.is_dir():
        return [f"{ROOT} not found"]
    for path in sorted(ROOT.rglob("*.kt")):
        raw = path.read_text(encoding="utf-8")
        text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), raw, flags=re.S)  # block comments
        for n, line in enumerate(text.splitlines(), 1):
            code = line.split("//")[0]
            for pat in FORBIDDEN_CODE:
                if re.search(pat, code):
                    found.append(f"{path.relative_to(ROOT)}:{n}: forbidden `{pat}`")
    for path in sorted(ROOT.rglob("*.xml")):
        text = re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.S)
        for pat in FORBIDDEN_CONFIG:
            if re.search(pat, text):
                found.append(f"{path.relative_to(ROOT)}: forbidden `{pat}`")
    return found


if __name__ == "__main__":
    issues = problems()
    for issue in issues:
        print("FAIL", issue)
    print("android zero-agency check:", "FAILED" if issues else "passed")
    sys.exit(1 if issues else 0)
