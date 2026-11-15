# Session 4 of 6: Family phones, WhatsApp and setup

Follow CLAUDE.md Section 7.1: no blockers, no slowing down. Read docs/PROGRESS.md and docs/API_CONTRACT.md first. This session needs nothing from the user.

## GOAL
Make the family escalation visible and the product configurable for any family. This is the emotional high point of the demo.

## BUILD
1. A demo stage layout: Mom's phone in the centre and family phones beside it, all visible together for screen recording.
2. Simulated family phones for Vinay, Neha Didi and the third contact, with:
   - incoming call with ringing state
   - a 5 second no-answer countdown
   - connected call, where the briefing is spoken
   - a simulated chat app showing the Context Handover Packet (ORIGINAL design, no WhatsApp logo or exact look, labelled as a simulation)
3. A packet message that is easy to scan: task name, redacted screen snapshot, Mom's last 3 sentences, and the button she is stuck on.
4. An obvious order on screen: Vinay misses the call -> the packet arrives on his phone -> only then does Neha's phone ring.
5. A family setup screen: choose the language pack, set relation words (Mummy, Papa, etc.), add, remove and reorder trusted contacts. Reject any number outside the synthetic `+91-90000-xxxxx` range. Settings are saved by the backend.
6. A small demo control panel, hidden from the main view: reset the demo, choose who answers, switch language pack, show the live struggle score and event timeline.

## RULES
Numbers stay synthetic. Calls and messages stay behind `place_call()` and `send_whatsapp()`. Redaction is done by the backend, never the frontend.

## DONE WHEN
Using Playwright in mock mode, with screenshots saved in `docs/screenshots/`:
- the full story works from a single reset, in the correct order
- the "nobody answers" path works
- changing the contact order changes who is called
- switching to the `hindi` pack changes all spoken and on-screen text with no code changes
- a synthetic OTP never appears on any family phone

## FINISH
Update docs/PROGRESS.md, commit, and end with: `SESSION 4 COMPLETE. Next: start Session 5.`
