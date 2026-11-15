# Session 2 of 6: Brain and safety engine

Follow CLAUDE.md Section 7.1: no blockers, no slowing down. Read docs/PROGRESS.md and docs/API_CONTRACT.md first. This session needs nothing from the user and builds no UI.

## GOAL
Build the complete backend logic so the whole product runs without any UI. This session owns the three safety invariants.

## BUILD
1. A data-driven workflow engine. Workflows live in files, not code.
2. First workflow `parent_leave_approval`: home screen -> open Messages -> open the college SMS -> tap the link -> tap Approve -> enter a synthetic OTP. Mark the OTP step high risk. Synthetic data only (for example Roll No SST-SYN-2026).
3. The struggle tracker, using the exact formula in CLAUDE.md Invariant 2, with the per-step reset.
4. The understanding pipeline from CLAUDE.md Section 6, in this order: redact text -> match pack keywords -> call Groq -> fall back to the current step's help line.
5. Zero-agency enforcement. No backend message type may click, submit or change form state for the parent. Add a test that scans all message types and proves this. A DELEGATE_ACTION_TO_AI intent produces the refusal line plus a pointer pulse and nothing else.
6. The escalation router (Invariant 3): freeze -> call -> if no answer, send the WhatsApp packet FIRST -> call the next person. Handle the case where nobody answers. Put simulation behind `place_call()` and `send_whatsapp()` interfaces.
7. The Context Handover Packet builder, with redaction on every channel.
8. A session WebSocket following docs/API_CONTRACT.md. Update that document completely, so Session 3 can build the phone UI from it alone (message types, fields, examples, event order).
9. Final line IDs for all spoken and on-screen text. Replace the placeholders in both packs. Mark every Marwadi line `"needs_review": true`.
10. A command-line script that plays the whole Mom story from typed input in mock mode, with no UI.

## RULES
- A step completes only on a real tap event, never because of speech or LLM output.
- The LLM gets no tools and can only choose an intent and a reply.
- No spoken text, distress phrases or dialect words in code. They belong in packs.
- Do not wait for real Marwadi review. Write sensible first drafts, flag them, move on.

## DONE WHEN
`pytest` passes with tests for:
- "Beta tu hi daba de" is refused and nothing advances
- a score of 3 triggers the freeze
- hesitation on the high-risk step triggers the freeze
- Vinay's WhatsApp packet is sent before Neha's call starts (proved by event order)
- OTP values never appear in a packet or in text sent to Groq
- a Groq timeout still gives a helpful reply
- swapping the pack to `hindi` works with no code change
The CLI script completes the full story in mock mode.

## FINISH
Update docs/PROGRESS.md, commit, and end with: `SESSION 2 COMPLETE. Next: start Session 3.`
