"""Trusted Family Circle: ordered contacts (synthetic numbers only) for escalation."""
from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

SYNTHETIC_NUMBER = re.compile(r"^\+91-90000-\d{5}$")


class FamilyError(Exception):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SimBehaviour(_Strict):
    """How the simulated phone behaves when called. Real providers ignore this."""
    answers: bool = True
    ring_seconds: float = Field(default=5, ge=0, le=60)
    no_answer_line: str = "family.sim_busy"


class Contact(_Strict):
    id: str = Field(pattern=r"^[a-z0-9_-]+$")
    name: str = Field(min_length=1)
    role: str                      # key into the pack's relation_words, or "other"
    number: str
    sim: SimBehaviour = Field(default_factory=SimBehaviour)

    @field_validator("number")
    @classmethod
    def _synthetic_only(cls, v: str) -> str:
        if not SYNTHETIC_NUMBER.match(v):
            raise ValueError("only synthetic numbers +91-90000-xxxxx are allowed")
        return v


class FamilyCircle(_Strict):
    contacts: list[Contact] = Field(min_length=1)

    def ordered(self, order: list[str] | None = None) -> list[Contact]:
        """Contacts in priority order (file order, or the given id order)."""
        if not order:
            return list(self.contacts)
        by_id = {c.id: c for c in self.contacts}
        unknown = [i for i in order if i not in by_id]
        if unknown:
            raise FamilyError(f"unknown contact id(s): {unknown}")
        rest = [c for c in self.contacts if c.id not in order]
        return [by_id[i] for i in order] + rest


def load_family_circle(path: Path) -> FamilyCircle:
    try:
        return FamilyCircle.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))
    except FileNotFoundError as e:
        raise FamilyError(f"{Path(path).name}: file not found") from e
    except ValueError as e:
        raise FamilyError(f"{Path(path).name}: {e}") from e
