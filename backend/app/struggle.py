"""Struggle tracker (CLAUDE.md Invariant 2).

struggle_score = wrong_tap_count + repeat_query_count + (1 if distress_detected else 0)
Tracked per step; resets when the step completes. A DELEGATE_ACTION_TO_AI request counts
as a repeat query. The first ordinary help request on a step is free; each further one
counts as a repeat.
"""
from __future__ import annotations

from dataclasses import dataclass, field

ESCALATION_THRESHOLD = 3
POINTER_SIZES = ("normal", "large", "xlarge")


@dataclass
class StepStruggle:
    wrong_tap_count: int = 0
    repeat_query_count: int = 0
    distress_detected: bool = False
    help_requests: int = 0  # ordinary help asks so far on this step

    @property
    def score(self) -> int:
        return self.wrong_tap_count + self.repeat_query_count + (1 if self.distress_detected else 0)

    @property
    def level(self) -> int:
        """0-2: how much to slow down / simplify / enlarge the pointer (only meaningful below 3)."""
        return min(self.score, 2)

    @property
    def pointer_size(self) -> str:
        return POINTER_SIZES[self.level]

    def as_dict(self, step_id: str) -> dict:
        return {
            "step_id": step_id,
            "wrong_tap_count": self.wrong_tap_count,
            "repeat_query_count": self.repeat_query_count,
            "distress_detected": self.distress_detected,
            "struggle_score": self.score,
            "level": self.level,
            "pointer_size": self.pointer_size,
            "escalate": self.score >= ESCALATION_THRESHOLD,
        }


@dataclass
class StruggleTracker:
    _steps: dict[str, StepStruggle] = field(default_factory=dict)

    def get(self, step_id: str) -> StepStruggle:
        return self._steps.setdefault(step_id, StepStruggle())

    def wrong_tap(self, step_id: str) -> StepStruggle:
        s = self.get(step_id)
        s.wrong_tap_count += 1
        return s

    def help_request(self, step_id: str) -> StepStruggle:
        s = self.get(step_id)
        s.help_requests += 1
        if s.help_requests > 1:
            s.repeat_query_count += 1
        return s

    def delegate_request(self, step_id: str) -> StepStruggle:
        s = self.get(step_id)
        s.repeat_query_count += 1
        return s

    def distress(self, step_id: str) -> StepStruggle:
        s = self.get(step_id)
        s.distress_detected = True
        return s

    def reset(self, step_id: str) -> None:
        self._steps[step_id] = StepStruggle()
