"""Data-driven workflow engine. Workflows live in workflows/<workflow_id>.json, not in code.

A workflow is a list of deterministic steps. Each step names the screen shown, the one
element that completes it (`target`), taps that are harmless (`allow_taps`, e.g. focusing a
text box), and the pack line IDs used to talk about it. A step completes ONLY on a real tap
event for its target (CLAUDE.md Section 6, "Taps decide progress").
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


class WorkflowError(Exception):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Element(_Strict):
    id: str
    kind: Literal["app_icon", "list_item", "text", "link", "button", "input", "banner"]
    label: str = ""          # simulated phone text (English, synthetic); NOT assistant speech
    decoy: bool = False      # a tempting wrong target (e.g. another chat app)
    secret: bool = False     # typed values are never echoed, logged or put in packets


class Screen(_Strict):
    id: str
    title: str
    elements: list[Element] = Field(min_length=1)


class StepLines(_Strict):
    """Pack line IDs for one step."""
    intro: str      # spoken when the step starts
    help: str       # spoken when asked / on wrong tap, struggle level 0-1
    simple: str     # slower, simpler version, struggle level 2
    done: str       # spoken when the step is completed
    target: str     # how the target button is named when speaking to family


class RealSpec(_Strict):
    """How the Android helper finds this step's button on a REAL phone screen.

    Needles are matched (case-insensitive) against a node's text, content description and view id.
    `contains` by default; a leading `=` means the whole text must equal it; `class:X` matches the
    widget class name's ending. Only the phone sees the screen: none of this text goes back to the server.
    """
    find: list[str] = Field(min_length=1)                       # where the ring goes
    done_when: list[str] = Field(default_factory=list)          # text that appears once she has tapped it herself
    allow: dict[str, list[str]] = Field(default_factory=dict)   # harmless taps: allow_taps id -> needles


class Step(_Strict):
    id: str
    screen: str
    target: str
    allow_taps: list[str] = Field(default_factory=list)
    high_risk: bool = False
    lines: StepLines
    real: RealSpec | None = None


class Workflow(_Strict):
    workflow_id: str
    title_line: str
    finish_line: str
    done_screen: Screen
    screens: dict[str, Screen]
    steps: list[Step] = Field(min_length=1)
    # Optional set-up help for testing on a real phone: the SMS text to send to the test phone ({leave_url} is filled in).
    real_setup: dict[str, str] = Field(default_factory=dict)

    @property
    def real_ready(self) -> bool:
        """True when every step says how to find its button on a real phone."""
        return all(s.real is not None for s in self.steps)

    @model_validator(mode="after")
    def _consistent(self) -> "Workflow":
        seen = set()
        for step in self.steps:
            if step.id in seen:
                raise ValueError(f"duplicate step id '{step.id}'")
            seen.add(step.id)
            screen = self.screens.get(step.screen)
            if screen is None:
                raise ValueError(f"step '{step.id}' uses unknown screen '{step.screen}'")
            ids = {e.id for e in screen.elements}
            if step.target not in ids:
                raise ValueError(f"step '{step.id}' target '{step.target}' is not on screen '{step.screen}'")
            bad = [t for t in step.allow_taps if t not in ids]
            if bad:
                raise ValueError(f"step '{step.id}' allow_taps {bad} not on screen '{step.screen}'")
            if step.real:
                unknown = [k for k in step.real.allow if k not in step.allow_taps]
                if unknown:
                    raise ValueError(f"step '{step.id}' real.allow {unknown} must be listed in allow_taps")
        for sid, screen in self.screens.items():
            if sid != screen.id:
                raise ValueError(f"screen key '{sid}' != screen.id '{screen.id}'")
        return self

    def required_line_ids(self) -> set[str]:
        ids = {self.title_line, self.finish_line}
        for step in self.steps:
            ids.update(step.lines.model_dump().values())
        return ids

    def screen_for(self, step: Step) -> Screen:
        return self.screens[step.screen]

    def element(self, screen: Screen, element_id: str | None) -> Element | None:
        return next((e for e in screen.elements if e.id == element_id), None)


def load_workflow(path: Path) -> Workflow:
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        wf = Workflow.model_validate(raw)
    except FileNotFoundError as e:
        raise WorkflowError(f"{path.name}: file not found") from e
    except ValueError as e:  # includes JSON errors and pydantic ValidationError
        raise WorkflowError(f"{path.name}: {e}") from e
    if wf.workflow_id != path.stem:
        raise WorkflowError(f"{path.name}: workflow_id '{wf.workflow_id}' must match the file name")
    return wf


def load_all_workflows(directory: Path) -> dict[str, Workflow]:
    return {p.stem: load_workflow(p) for p in sorted(Path(directory).glob("*.json"))}
