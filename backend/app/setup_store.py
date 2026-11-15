"""Family setup: which language pack, which relation words, which trusted contacts in which order.

The family edits this on the setup screen; the backend validates and saves it to
`data/family_setup.json`. New sessions start from it. The shipped defaults stay in
`config/family_circle.json` and `Settings.default_pack_id`.

Only synthetic numbers (`+91-90000-xxxxx`) are ever accepted (CLAUDE.md, disqualification guardrails).
"""
from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path

from pydantic import ValidationError

from .family import SYNTHETIC_NUMBER, Contact, FamilyCircle, FamilyError, SimBehaviour, load_family_circle
from .languages import LanguagePack

MAX_CONTACTS = 5
NUMBER_FORMAT = "+91-90000-xxxxx"
_KEY = re.compile(r"^[a-z][a-z_]{0,30}$")
_NEW_CONTACT_SIM = SimBehaviour(answers=True, ring_seconds=3, no_answer_line="family.sim_busy")


class SetupError(Exception):
    """The submitted setup is not acceptable. `problems` lists every reason in plain English."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s[:20] or "contact"


class SetupStore:
    def __init__(self, *, default_circle_path: Path, saved_path: Path, packs: dict[str, LanguagePack], default_pack_id: str):
        self.default_circle_path = Path(default_circle_path)
        self.saved_path = Path(saved_path)
        self.packs = packs
        self.default_pack_id = default_pack_id
        self.pack_id = default_pack_id
        self.relation_words: dict[str, str] = {}
        self.circle: FamilyCircle = load_family_circle(self.default_circle_path)
        self._load_saved()

    # ------------------------------------------------------------------ load / save
    def _load_saved(self) -> None:
        if not self.saved_path.exists():
            return
        try:
            raw = json.loads(self.saved_path.read_text(encoding="utf-8"))
            pack_id = raw["pack_id"]
            if pack_id not in self.packs:
                raise SetupError([f"unknown language pack '{pack_id}'"])
            circle = FamilyCircle.model_validate({"contacts": raw["contacts"]})
            relation_words = {k: v for k, v in raw.get("relation_words", {}).items() if isinstance(v, str)}
        except (OSError, ValueError, KeyError, TypeError, SetupError):
            return  # a damaged saved file never stops the app: the shipped defaults stay in force
        self.pack_id, self.circle, self.relation_words = pack_id, circle, relation_words

    def _save(self) -> None:
        self.saved_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "pack_id": self.pack_id,
            "relation_words": self.relation_words,
            "contacts": [c.model_dump() for c in self.circle.contacts],
        }
        tmp = self.saved_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.saved_path)

    def reset(self) -> None:
        """Back to the shipped defaults."""
        self.saved_path.unlink(missing_ok=True)
        self.pack_id = self.default_pack_id
        self.relation_words = {}
        self.circle = load_family_circle(self.default_circle_path)

    # ------------------------------------------------------------------ view
    def view(self) -> dict:
        return {
            "pack_id": self.pack_id,
            "relation_words": dict(self.relation_words),
            "contacts": [
                {"id": c.id, "name": c.name, "role": c.role, "number": c.number} for c in self.circle.contacts
            ],
            "packs": [
                {"pack_id": p.pack_id, "display_name": p.display_name, "kind": p.kind,
                 "relation_words": dict(p.relation_words)}
                for p in self.packs.values()
            ],
            "max_contacts": MAX_CONTACTS,
            "number_format": NUMBER_FORMAT,
        }

    # ------------------------------------------------------------------ update
    def update(self, payload: dict) -> dict:
        """Validate everything, then save. Nothing changes unless the whole payload is acceptable."""
        problems: list[str] = []
        if not isinstance(payload, dict):
            raise SetupError(["send a JSON object"])

        pack_id = payload.get("pack_id")
        pack = self.packs.get(pack_id) if isinstance(pack_id, str) else None
        if pack is None:
            problems.append(f"unknown language pack {pack_id!r}")

        relation_words: dict[str, str] = {}
        raw_words = payload.get("relation_words", {})
        if not isinstance(raw_words, dict):
            problems.append("relation_words must be an object")
            raw_words = {}
        for key, value in raw_words.items():
            if not isinstance(key, str) or not _KEY.match(key):
                problems.append(f"relation word key {key!r} is not valid")
                continue
            if pack is not None and key not in pack.relation_words:
                problems.append(f"relation word '{key}' does not exist in the {pack.pack_id} pack")
                continue
            if not isinstance(value, str):
                problems.append(f"relation word '{key}' must be text")
                continue
            word = value.strip()
            if not word:
                continue  # empty = use the pack's own word
            if len(word) > 40 or re.search(r"[{}\x00-\x1f]", word):
                problems.append(f"relation word '{key}' is too long or has odd characters")
                continue
            relation_words[key] = word

        contacts = self._contacts_from(payload.get("contacts"), pack, problems)
        if problems:
            raise SetupError(problems)

        self.pack_id = pack_id
        self.relation_words = relation_words
        self.circle = FamilyCircle(contacts=contacts)
        self._save()
        return self.view()

    def _contacts_from(self, raw: object, pack: LanguagePack | None, problems: list[str]) -> list[Contact]:
        if not isinstance(raw, list) or not raw:
            problems.append("add at least one trusted contact")
            return []
        if len(raw) > MAX_CONTACTS:
            problems.append(f"at most {MAX_CONTACTS} trusted contacts")
            return []
        existing = {c.id: c for c in self.circle.contacts}
        roles = set(pack.relation_words) | {"other"} if pack else {"other"}
        used_ids: set[str] = set()
        used_numbers: set[str] = set()
        out: list[Contact] = []
        for position, item in enumerate(raw, 1):
            label = f"contact {position}"
            if not isinstance(item, dict):
                problems.append(f"{label}: must be an object")
                continue
            name = str(item.get("name", "")).strip()
            number = str(item.get("number", "")).strip()
            role = str(item.get("role", "other")).strip() or "other"
            if not name or len(name) > 40:
                problems.append(f"{label}: name is required (up to 40 characters)")
            if not SYNTHETIC_NUMBER.match(number):
                problems.append(f"{label} ({name or '?'}): only synthetic numbers {NUMBER_FORMAT} are allowed")
            if role not in roles:
                problems.append(f"{label} ({name or '?'}): unknown relation '{role}'")
            if number in used_numbers:
                problems.append(f"{label} ({name or '?'}): number {number} is listed twice")
            used_numbers.add(number)
            cid = str(item.get("id") or "").strip()
            known = existing.get(cid)
            if not known:
                cid = f"{_slug(name)}-{uuid.uuid4().hex[:4]}"
            if cid in used_ids:
                problems.append(f"{label} ({name or '?'}): listed twice")
            used_ids.add(cid)
            try:
                out.append(Contact(id=cid, name=name, role=role, number=number,
                                   sim=known.sim if known else _NEW_CONTACT_SIM))
            except ValidationError:
                pass  # already reported above in plain English
        return out


__all__ = ["MAX_CONTACTS", "NUMBER_FORMAT", "SetupError", "SetupStore", "FamilyError"]
