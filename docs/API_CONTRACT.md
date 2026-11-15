# API Contract

Single source of truth for everything between the frontend and the backend. Written so the phone UI
(Session 3) and the family phones (Session 4) can be built from this document alone.

The frontend talks only to `/api/*` and `/ws/*` on its own origin; the Vite dev server proxies these to
the backend on `127.0.0.1:8000`. In mock mode (`LIVE_APIS=false`) nothing here touches Gnani or Groq.

**Golden rules for the frontend**
1. The backend decides everything. The UI only reports what Mom really did (`tap`, `utterance`, `input`,
   `hesitate`) and renders what comes back.
2. There is **no message that makes the UI click, submit or fill anything.** A step completes only when the
   backend receives a real `tap` on that step's target. The UI must never synthesize a `tap` itself.
3. **Written text is English; only the voice is in the family's language.** All user-facing text comes from the server
   (`speak.caption`, `freeze.title`, `session_ready.strings`, `call_connected.briefing_caption`) and is ENGLISH. `speak.text` is what the
   audio says (the family's language) and must never be shown as a caption. The UI contains no Hindi/Marwadi strings. (Simulated phone content such as `Element.label` is English,
   synthetic, and part of the workflow file.)
4. Redaction is done by the backend. The UI never redacts, and never shows `screen_changed` content on a
   family phone (see "Who may render what").

---

## HTTP

### `GET /api/health`
```json
{ "status": "ok", "live_apis": false, "offline_demo": false, "audio_cleanup": false, "version": "0.5.0" }
```
`live_apis` is the EFFECTIVE value: true only when real Gnani/Groq calls can happen (`LIVE_APIS=true` and not `OFFLINE_DEMO`).

### `GET /api/usage`
The live-call counter (Session 5). Counts REAL calls to Gnani (speech-to-text, synthesis, embedding) and Groq; mock mode,
offline mode and cache hits are never counted. Persisted in `data/live_call_usage.json`.
```json
{ "used": 8, "limit": 10, "remaining": 2, "warn_at": 8, "warning": true, "reached": false,
  "by_kind": { "gnani_stt": 6, "gnani_tts": 2 }, "live_apis": true, "offline_demo": false }
```
`limit` comes from `LIVE_CALL_LIMIT` (null = none). `warning` turns true at 80% of the limit (also logged once). When the limit
is reached the call is refused BEFORE it is sent; speech-to-text then fails calmly (`stt_failed`) and Groq falls back to the help line.

### Record page (your own voice files), `/api/recordings/*`
Saves the reference voice and the benchmark sentences as real WAV files, on the computer running the app. **Local only:** every
endpoint answers 403 unless the caller is the same computer. File names are chosen by the backend, never taken from the request.
- `GET /api/recordings` -> `{reference: {exists, seconds, sample_rate, has_previous}, clips: [{id, file, reference, intent, needs_conversion, seconds}], counts, recommended_clips, limits, intents, embedding_exists}`
- `POST /api/recordings/reference` body = WAV bytes (`Content-Type: audio/wav`). 5-30 s. Saved to `reference_voice.wav` (the previous take is kept as `reference_voice.previous.wav`). `422 {"detail": "plain English reason"}` for too short / too long / silent / unreadable.
  Stored as plain 16-bit mono PCM at the recording's own rate (browser records up to 44.1 kHz, without noise suppression, and NEVER with the household-noise test mixed in).
- `POST /api/recordings/clips?intent=HELP|DELEGATE_ACTION_TO_AI|DISTRESS&said=<exact words>` body = WAV bytes. 1-30 s. Saved as `inputs/benchmark/help1.wav`, `daba1.wav`, `darr1.wav`... and added to `inputs/benchmark/clips.json`. `needs_conversion: true` when the words were typed with no Devanagari: the live benchmark refuses until they are converted.
- `GET /api/recordings/suggestions?pack=` -> delegate/distress phrases from the language pack (ideas to read aloud).
- `GET /api/recordings/reference.wav`, `GET /api/recordings/clips/{id}.wav` (playback), `DELETE /api/recordings/reference`, `DELETE /api/recordings/clips/{id}`.
- Paths: `MERABETA_REFERENCE_VOICE` and `MERABETA_BENCHMARK_DIR` override the defaults (the e2e tests use them).

### `GET /api/noise` and `GET /api/noise/{kind}?seconds=8`
Household noise for the Noise Canceller test, generated in code (numpy), no recordings. `kind`: `ceiling_fan`, `pressure_cooker`,
`tv_voices` (TV-style babble, no real words). Returns `audio/wav`, 16 kHz mono, RMS 0.1, deterministic, loops without a click.
`seconds` 1-30 (422 outside), 404 for an unknown kind. The browser plays it and mixes the same samples into every recording.

### `GET /api/languages`
Packs loaded at startup (a broken pack, workflow or family file stops startup).
```json
[
  { "pack_id": "marwadi-hindi", "display_name": "मारवाड़ी-हिंदी (Marwadi + Hindi)", "kind": "dialect",   "relation_words": {"mother": "मम्मी", "...": "..."}, "lines_needing_review": 71 },
  { "pack_id": "hindi",         "display_name": "हिंदी (Hindi)",                    "kind": "supported", "relation_words": {"mother": "माँ", "...": "..."},   "lines_needing_review": 71 }
]
```

### `GET /api/workflows`
The tasks (scenarios) Mom can be helped with. `title` is the English caption of the workflow title in the saved pack.
```json
[ { "workflow_id": "pay_bill", "title": "Pay the electricity bill", "steps": 4, "high_risk": true, "real_ready": false }, "..." ]
```
Shipped: `parent_leave_approval` (SMS + link + OTP), `send_message_to_son`, `read_email` (risky: the email asks for payment), `share_photo`,
`pay_bill` (Demo Bank, risky: money screen + PIN). `real_ready: true` means the Android helper has find-rules for every step.
Choose one with `/ws/session?workflow=<id>`.

### Real Android phone (`/api/phone/info`, `/leave*`)
- `GET /api/phone/info` -> `{server_url, leave_url, sms_text, workflows (real_ready only), phone_sessions}`: the LAN address a phone on the same Wi-Fi can use, and the synthetic SMS text to send to the test phone.
- `GET /leave`, `/leave/otp`, `/leave/done`, `/leave/declined`: small synthetic web pages (the college approval site) opened by the real phone's browser. Demo OTP only.

### Family setup (saved by the backend)
Language pack, relation words and the trusted contacts in calling order. Saved to `data/family_setup.json` (git-ignored;
a damaged or non-synthetic saved file is ignored and the shipped defaults in `config/family_circle.json` apply). **New sessions
start from it** (`/ws/session` without `?pack=` uses the saved pack, relation words and contact order).
- `GET /api/setup` ->
  ```json
  { "pack_id": "marwadi-hindi", "relation_words": { "mother": "Mummy" },
    "contacts": [ { "id": "vinay", "name": "Vinay", "role": "son", "number": "+91-90000-00001" }, "..." ],
    "packs": [ { "pack_id": "hindi", "display_name": "...", "kind": "supported", "relation_words": { "mother": "..." } } ],
    "max_contacts": 5, "number_format": "+91-90000-xxxxx" }
  ```
  `relation_words` holds only the family's overrides (empty = the pack's own words).
- `PUT /api/setup` with `{pack_id, relation_words, contacts: [{id?, name, role, number}]}`. **List order = calling order.**
  `id` is kept for existing contacts (their simulation behaviour stays with them) and generated for new ones.
  Everything is validated first and nothing is saved unless all of it is acceptable; otherwise `422 {"detail": ["...", ...]}` (plain-English reasons).
  Rejected: any number outside `+91-90000-xxxxx`, duplicate numbers/ids, 0 or more than 5 contacts, unknown pack, a `role` that
  is not a relation word of the pack (or `other`), unknown relation keys, relation words over 40 characters or containing `{}`.
- `DELETE /api/setup` restores the shipped defaults (used by the demo operator and the tests).

### `GET /api/speech/{speech_id}`
The helper's voice for one `speak` event: `audio/wav` (`speak.audio_url` is exactly this path).
- Cloned voice (`vachana-vc-v1`) if `data/speaker_embedding.json` exists, otherwise Timbre fallback.
  Mock mode returns a short generated beep (length follows the text).
- **Fallbacks:** if the cloned voice fails for a reason of its own (timeout, 5xx, 400/422 bad embedding) the same line is spoken with
  the Timbre voice, and the clone is skipped for 60 s so a slow endpoint cannot delay every line. The response header `X-Voice` says
  `cloned` or `timbre`. 401/402/403 and our own call limit are not retried with another voice (the account is the problem).
- Offline demo mode: served from the audio cache (real, then mock-generated); an uncached line is a generated beep, never a network call.
- Goes through the single TTS lock and the disk cache, so replays cost zero credits. **First play of a new
  line can take a few seconds in live mode**: fetch the audio when `speak` arrives, queue playback, never
  overlap two lines.
- `404` unknown id (ids live in server memory for the process lifetime); `502` synthesis failed
  (show the caption anyway; the text is always in the `speak` event).

---

## WebSocket `/ws/session?pack=<pack_id>&workflow=<workflow_id>&session=<session_id>&client=phone&observe=latest`

One socket per session. All query params are optional (defaults: `marwadi-hindi`, `parent_leave_approval`).
`start=child` (REVIEW P1 #5): the session waits on Mom's home screen (`session_ready.waiting: true`, plus `tasks: [{id, title}]`; no step, ring or
voice; taps are `ignored` with `reason: "waiting"`) until the child sends `start_task`.
An unknown pack/workflow gets one `error` message (`code: "bad_request"`) and the socket closes with code 4400.

**Reconnecting keeps the story (Session 5).** When the socket drops, the backend keeps the session (and any running family
escalation) for 5 minutes (`session_grace_s`). Reconnect with `session=<session_id>` (from the last `session_ready`) and you get the SAME
story: `session_ready` with `resumed: true`, then the current screen, step, struggle, pointer and, if frozen, the freeze and the
escalation events since it started (so the family phones look as before). These replayed events have `caused_by: "reconnect"` and
`replayed: true`, are never stored again, and **no `speak` is replayed**. An unknown or expired id simply starts a fresh story
(`resumed: false`). A second socket for the same session takes it over. Replays can show state but cannot complete a step.

**`client=phone`** marks the session as owned by the Android helper. **`observe=latest|<session_id>`** opens a READ-ONLY connection to a
phone-owned session (the laptop stage uses it to show the family phones): it gets the story so far (`replayed: true`, no speech) and every new event except
`speak` for Mom; it may send only `ping` and `resume` (the family releasing the freeze). Taps, utterances, restarts and everything else are ignored. With no
phone session yet it gets `error no_session` and the socket closes (4404); retry.

**`step_started.real`** (only when the step has find-rules): `{find: [needle...], done_when: [needle...], allow: {element_id: [needle...]}}`. Needles are matched
on the phone only (text/description/view-id contains it; `=text` exact; `class:EditText` class suffix). The phone then reports `tap` with the target id when the
touched element is the target, an `allow` id for a harmless tap, or `__other__` for anything else. No screen text is ever sent to the server.

* Client frames: **text = JSON object with `type`**, or **binary = a WAV recording** (16 kHz mono,
  recorded by the browser; the server runs speech-to-text and treats the result like an `utterance`).
* Server frames: JSON objects, always with the common fields below.

### Common fields on every server message
| Field | Meaning |
|---|---|
| `type` | message type (below) |
| `seq` | integer, strictly increasing per session; render in `seq` order |
| `ts` | server unix time in seconds |
| `caused_by` | what triggered it: `session_start`, `tap`, `utterance`, `audio`, `input`, `hesitate`, `resume`, `restart`, `configure`, `ping`, `escalation`, `reconnect`, `client` |

### Client -> server

| `type` | Fields | Notes |
|---|---|---|
| `tap` | `element_id: string \| null` | Mom really tapped this element (`null` = empty space). The ONLY way a step completes. Send one per real touch. |
| `utterance` | `text: string`, `source?: "typed"\|"voice"` | Typed text (main test path and demo backup). |
| *(binary)* | WAV bytes | Push-to-talk recording. Reply: `transcript` then the usual reply events. On STT failure: `error` (`stt_failed`) then the step's help line is repeated. |
| `input` | `element_id`, `value` | Mom typed into a text field. Only for elements of `kind: "input"` on the current screen. Never echoed back. |
| `hesitate` | `seconds: number` | Send when Mom has been idle on a screen (suggested: 15 s). On a high-risk step this freezes the screen; elsewhere it gives a gentle nudge. |
| `resume` | - | Release the freeze (family finished helping / demo control). Gives the step a fresh struggle score. |
| `restart` | - | Back to step 1. |
| `reset_demo` | - | Demo control: forget any "who answers" choices and go back to step 1 (fresh `session_ready`). |
| `configure` | `pack_id?`, `relation_words?: {mother, father, son, elder_sister, ...}`, `contact_order?: string[]`, `answers?: {contact_id: bool}` | Change language pack / relation words / who is called first / who answers (simulation), then restart. Replies with a fresh `session_ready`. Unknown pack -> `error`. |
| `ping` | - | Replies `pong`. |
| `start_task` | `workflow_id`, `contact_id` | REVIEW P1 #5, only with `?start=child` while `session_ready.waiting` is true: the child sends Mom this task from their phone. Restarts the story (`session_ready.started_by` set, greeting `greeting_child_sent`). Refused (`bad_request`) once a task runs; `reset_demo` goes back to waiting. |
| `family_guide` | `contact_id` | REVIEW P1 #9: the family member who answered (only while `freeze_update.phase` is `connected`) unlocks Mom's screen and guides it: `unfreeze {guided_by}` then `family_view`. While guided, struggle never re-freezes the screen. |
| `family_point` | `contact_id`, `element_id` | The guiding person points at an element of Mom's CURRENT screen: `pointer_pulse {reason: "family", by: {id,name}}` + `family_view`. Only the ring moves; nothing is tapped and no step can complete. |

Anything else -> `error` (`unknown_message`, or `bad_json` for a non-JSON text frame).

### Server -> client

#### Session and screens
- **`session_ready`** - first message, and again after `restart`/`configure`.
  ```json
  { "type": "session_ready", "session_id": "a1b2c3d4e5f6", "resumed": false, "pack_id": "marwadi-hindi", "pack_kind": "dialect",
    "workflow": { "id": "parent_leave_approval", "title": "कॉलेज की छुट्टी की मंजूरी",
                  "steps": [ { "id": "open_messages", "high_risk": false }, "... 5 steps, last is enter_otp (high_risk: true)" ] },
    "live_apis": false, "offline_demo": false,
    "strings": { "ui.hold_to_talk": "...", "ui.listening": "...", "ui.thinking": "...", "ui.speaking": "...",
                 "ui.type_placeholder": "...", "ui.send": "...", "ui.connection_lost": "...", "ui.reconnecting": "...",
                 "family.sim_label": "...", "family.incoming_call": "...", "family.ringing": "...", "family.no_answer": "...",
                 "family.connected": "...", "family.answer": "...", "family.decline": "...", "family.chat_title": "...",
                 "family.sim_in_lecture": "...", "family.sim_busy": "...", "family.missed_call": "...", "family.packet_sent": "...",
                 "family.idle": "...", "family.call_ended": "...", "family.resume": "...",
                 "packet.title": "...", "packet.workflow": "...", "packet.stuck": "...", "packet.screen": "...", "packet.said": "...",
                 "packet.reason": "...", "packet.reason.struggle": "...", "packet.reason.high_risk": "...", "packet.footer": "..." },
    "contacts": [ { "id": "vinay", "name": "Vinay", "role": "son", "number": "+91-90000-00001", "priority": 1, "answers": false }, "..." ],
    "stt": { "language_code": "hi-IN,gu-IN,en-IN" } }
  ```
  `strings` holds every on-screen UI string in the active pack (`ui.*`, `family.*` except the spoken `family.briefing`, and the
  `packet.*` labels; relation words already filled in). Use it for all labels; show nothing before it arrives except the
  "connecting" state. `contacts[].answers` is a simulation setting (will that simulated phone pick up?) for the demo control panel only.
- **`screen_changed`** - show this screen on Mom's phone.
  ```json
  { "type": "screen_changed", "screen": { "id": "home", "title": "Home", "elements": [
      { "id": "app_messages", "kind": "app_icon", "label": "Messages", "decoy": false, "secret": false },
      { "id": "app_chat", "kind": "app_icon", "label": "Chatty", "decoy": true, "secret": false } ] } }
  ```
  `kind`: `app_icon | list_item | text | link | button | input | banner`. `decoy` is a hint for design only
  (tempting wrong targets); `secret` inputs must be rendered as dots. Every element must report its own `id`
  in `tap`. The shipped screens are `home`, `messages_list`, `sms_thread`, `approval_page`, `otp_screen`, `chat_list`, `chat_thread`, `inbox`, `email_view`,
  `gallery`, `photo_view`, `share_sheet`, `bank_home`, `bill_details`, `pin_screen`, and
  the final `done` screen (shown with `workflow_completed`). Element ids: see `workflows/parent_leave_approval.json`.
- **`step_started`** - `{step_id, index (0-based), total, high_risk, target_element_id}`. Sent right after
  the screen for that step.
- **`step_completed`** - `{step_id, index}`; only ever caused by a real `tap`.
- **`workflow_completed`** - `{workflow_id}`; only ever caused by a real `tap`.

#### Mom's taps, typing and words
- **`tap_result`** - `{element_id, correct, ignored, neutral?, reason}`
  - `correct: true` - the target; the step completes (`step_completed` follows).
  - `reason: "wrong_tap"` (`correct:false, ignored:false, neutral:false`) - make the ring bigger, flash gently.
  - `reason: "allowed"` (`neutral: true`) - harmless tap such as focusing the OTP box; not counted.
  - `ignored: true` (`reason: "frozen"` or `"completed"`) - the backend dropped it. The UI must also stop
    taps from reaching the screen while frozen.
- **`field_state`** - `{element_id, filled, length, secret}`. The typed value is never sent back.
- **`transcript`** - `{text, source}`. What Mom said, **already redacted**; show it as her caption.
- **`intent_detected`** - `{intent, source: "keyword"|"llm"|"fallback", distress, note}`. Debug/timeline only.
  `intent`: `ASK_HELP, ASK_EXPLAIN, ASK_WHERE, REPEAT, CONFIRM_DONE, DISTRESS, DELEGATE_ACTION_TO_AI, CHITCHAT, UNKNOWN`.
- **`struggle_update`** - after every change and at every step start:
  `{step_id, wrong_tap_count, repeat_query_count, distress_detected, struggle_score, level (0-2), pointer_size, escalate}`.
  `struggle_score = wrong_tap_count + repeat_query_count + (1 if distress_detected)`. For the demo panel.

#### The helper's voice and pointer
- **`pointer_pulse`** - draw a high-contrast pulsing ring + arrow on `target_element_id`. This is visual only.
  `{target_element_id, size: "normal"|"large"|"xlarge", level, arrow: true, reason}` where `reason` is one of
  `intro, help, wrong_tap, refusal, nudge, resume, stt_failed, next, family`. The ring stays until the next `pointer_pulse`
  or the next `step_started`. Position it from the element's real on-screen rectangle, not from fixed pixels.
- **`speak`** - the helper says this line in the child's voice.
  ```json
  { "type": "speak", "speech_id": "9f2c...", "audio_url": "/api/speech/9f2c...", "line_id": "refusal",
    "source": "pack", "needs_review": true, "text": "<spoken, family language>", "caption": "<English, shown on screen>",
    "reason": "refusal", "audience": "mom" }
  ```
  - `caption` is the large on-screen caption (English). `text` is exactly what the voice says (the audio is synthesised from it);
    it is also what the backend speech endpoint uses. For an LLM-written line `caption` is the model's English version (or `text` if it gave none). `line_id` is `null` and `source` is `"generated"` for an LLM-written line.
  - `audience: "mom"` plays on Mom's phone. `audience: "<contact_id>"` (e.g. `"neha"`) is the spoken briefing
    for that family member's phone (never play it on Mom's phone).
  - `reason`: `greeting, step_intro, step_done, wrong_tap, wrong_tap_help, help, comfort, encourage, refusal,
    generated_answer, llm_choice, nudge, resume, stt_failed, workflow_done, freeze, calling_next, briefing,
    family_connected, family_informed`.
  - Several `speak` messages can arrive back to back: **queue them and play one at a time**.

#### Safety freeze and family escalation
- **`freeze`** - show the calm protective overlay and block all taps: `{reason: "struggle"|"high_risk", phase: "calling", packet_id, title, body}`.
  `title`/`body` are the overlay text. A `speak` (`reason: "freeze"`) with the same body follows.
- **`freeze_update`** - `{phase: "connected"|"informed", contact_id, contact: {id,name,role}|null, title, body}`. `connected`: a family member is on the
  call; the overlay shows WHO (name, avatar) with the English `title`/`body` (REVIEW P1 #8). `informed`: nobody answered, but everyone has
  the packet; keep the screen frozen and calm (`contact: null`).
- **`unfreeze`** - overlay off (after a `resume`, or `family_guide`: then `{guided_by: {id, name}}` and Mom's phone shows "<name> is guiding you").
- **`family_view`** - `{contact_id, active, snapshot, ring_on, step: {index,total,name}|null}`: the guiding family member's live view of Mom's
  screen, redacted exactly like the packet's `screen_snapshot` (secret fields masked). Sent after every ring move / screen change while someone
  guides; `active: false` (snapshot null) when she finishes. Render ONLY on that contact's phone, never on Mom's.
- **`escalation_started`** - `{packet_id, contacts: [...]}` (priority order used).
- **`call_started`** - `{contact: {id,name,role,number,priority}, ring_seconds}` - this contact's phone starts ringing.
  Show the countdown from `ring_seconds` (5 for Vinay).
- **`call_no_answer`** - `{contact, reason_line}`. `reason_line` is a string id (e.g. `family.sim_in_lecture`);
  look it up in `session_ready.strings`.
- **`whatsapp_sent`** - `{contact, packet}` - the Context Handover Packet arrives on that contact's chat.
- **`call_connected`** - `{contact, briefing_text, briefing_caption}` - that contact answered. `briefing_text` is the spoken
  briefing (family language, also delivered as a `speak` with `audience: contact.id`); `briefing_caption` is the English text for that phone's screen.
- **`escalation_finished`** - `{outcome: "connected"|"nobody_answered", contact}`.

#### Housekeeping
- **`error`** - `{code, message}`. Never fatal; keep the session open. Codes:
  `bad_json, unknown_message, bad_request, bad_input_target, internal` (a bug while handling one message: the session carries on) and
  the audio codes below. Every audio problem except `audio_trimmed` is followed by the current step's help line (`pointer_pulse`
  reason `stt_failed`, `speak` reason `stt_failed`) unless the screen is frozen, so Mom is never left in silence:
  - `stt_failed`: speech-to-text failed for any reason (timeout, HTTP error, offline demo, call limit). `message` is only the error class name.
  - `stt_empty`: it worked but heard nothing usable.
  - `audio_empty`: empty, header-only or all-silent recording (no call is made). `audio_invalid`: not a readable PCM WAV (no call).
    `audio_too_large`: over 10 MB (no call).
  - `audio_trimmed`: the recording was over 30 s (Gnani's REST limit); only the first 30 s are used. Informational, processing continues.
- **`pong`**.

### Context Handover Packet (`whatsapp_sent.packet`)
Fully redacted (OTPs, passwords, PINs, account/card/phone-length numbers are replaced by `••••`).
```json
{ "packet_id": "0a1b2c3d4e5f", "reason": "struggle",
  "workflow": { "id": "parent_leave_approval", "name": "कॉलेज की छुट्टी की मंजूरी" },
  "step": { "id": "tap_link", "index": 2, "total": 5, "high_risk": false },
  "stuck_on": { "element_id": "link_approval", "label": "https://leave.sst-syn.example/approve",
                "spoken_name": "<how it is said aloud>", "display_name": "the blue link" },
  "screen_snapshot": { "screen_id": "sms_thread", "title": "SST-COLLEGE", "elements": [
      { "id": "sms_body", "kind": "text", "label": "Leave request for Roll No SST-SYN-•••• ...", "target": false },
      { "id": "link_approval", "kind": "link", "label": "https://...", "target": true } ] },
  "last_transcripts": [ "... up to 3, oldest first, redacted ..." ],
  "struggle": { "struggle_score": 3, "wrong_tap_count": 1, "repeat_query_count": 1, "distress_detected": true, "...": "..." },
  "text": "full chat message, in ENGLISH, ready to show in the chat bubble (only Mom's own last words stay as she said them)",
  "briefing_args": { "workflow": "...", "button": "...", "screen": "...", "said": "..." },
  "briefing_caption_args": { "...": "the same four values in English, for the written briefing" } }
```
Render `packet.text` as the chat bubble (preserve line breaks); use the structured fields for a scannable card
(task name, stuck button, last 3 sentences). `reason` is `struggle` or `high_risk`.
Note: digit runs of 4+ are masked everywhere, so the roll number's `2026` shows as `••••` by design.

### Who may render what
| Surface | May render |
|---|---|
| Mom's phone | everything except `call_*`, `whatsapp_sent`, `escalation_*`, and `speak` with `audience != "mom"` |
| Family phone for contact `X` | only `call_started/no_answer/connected` and `whatsapp_sent` for `X`, `speak` with `audience == X`, `session_ready.strings`. **Never `screen_changed`, `transcript` or `field_state`** (Mom's screen can show her synthetic OTP exactly as a real phone would). |
| Demo control panel | everything, including `struggle_update`, `intent_detected`, `caused_by` |

**How the family phones attach (Session 4):** there is still exactly one socket per session. The demo stage page opens that one
socket and feeds Mom's phone, the family phones and the control panel from it. Each surface gets its own slice of state:
`FamilyPhoneState` (frontend `protocol.ts`) has fields only for call phase, ring countdown, missed reason, packet and
the contact's own briefing, so a family phone cannot render Mom's screen, transcripts or typed values. A separate observer socket
was not needed for the prototype; a real deployment would give each family phone its own authenticated connection.

---

## Event order (guaranteed)

**Session start** (and after `restart`/`configure`):
`session_ready, screen_changed, step_started, struggle_update, pointer_pulse, speak(greeting), speak(step_intro)`

**Correct tap** (not the last step):
`tap_result(correct), step_completed, speak(step_done), screen_changed, step_started, struggle_update, pointer_pulse, speak(step_intro)`

**Correct tap on the last step:**
`tap_result(correct), step_completed, screen_changed(done), workflow_completed, speak(step_done), speak(workflow_done) x2`

**Wrong tap** (score still < 3): `tap_result(wrong_tap), struggle_update, pointer_pulse(wrong_tap), speak(wrong_tap), speak(wrong_tap_help)`

**Utterance:** `transcript, intent_detected, struggle_update, [pointer_pulse, speak ...]`

**"Tu hi daba de" (zero-agency refusal):** `transcript, intent_detected, struggle_update, pointer_pulse(refusal), speak(refusal)` - and nothing else:
no `step_completed`, no `screen_changed`, no `field_state`. If it pushes the score to 3, `freeze` follows.

**Freeze + escalation** (Vinay misses, Neha answers):
```
freeze, speak(freeze)
escalation_started
call_started(vinay)                 <- ringing, 5 s
call_no_answer(vinay)
whatsapp_sent(vinay)                <- the packet reaches Vinay FIRST ...
call_started(neha)                <- ... only then is Neha called
speak(calling_next)
call_connected(neha)
escalation_finished(connected)
freeze_update(connected)
speak(briefing, audience=neha)
speak(family_connected, audience=mom)
```
**Pacing (display only):** the backend waits `pause_after_missed_s` (1.5 s) after `call_no_answer` and `pause_after_packet_s` (2.5 s)
after `whatsapp_sent` (both scaled by `ring_seconds_scale`) so a person, or a screen recording, can SEE the missed call and the
packet arrive before the next phone rings. The order never depends on these pauses.

**Nobody answers:** each contact gets `call_started, call_no_answer, whatsapp_sent` in turn, then
`escalation_finished(nobody_answered), freeze_update(informed), speak(family_informed)`. The screen stays frozen
until a `resume`.

While frozen: `tap` -> `tap_result(ignored)`; `utterance` -> only `transcript`; `input`/`hesitate` are ignored.

**High-risk step (OTP):** `hesitate`, or a distress phrase, freezes immediately (`freeze.reason = "high_risk"`).

---

## Language pack file format (`languages/<pack_id>.json`)

Validated at startup by `backend/app/languages.py`; unknown keys are rejected. A new language is just a new file.

| Key | Type | Notes |
|---|---|---|
| `pack_id` | string | `[a-z0-9-]+`, must equal the file name |
| `display_name` | string | |
| `kind` | `"supported"` \| `"dialect"` | |
| `stt.language_code` | string | 1-4 supported codes comma-separated, or `indic-auto` |
| `stt.format` | string | `transcribe` (default), `verbatim`, `codemix`, `transliterate` |
| `stt.keyterms` | string[] | max 200 |
| `stt.substitution_map` | `{patterns[], replacement}[]` | max 10; replacement is a clean spelling (no brackets/gloss) |
| `relation_words` | object | must include `mother`, `father`; also `son`, `elder_sister` are used by the shipped lines |
| `distress_phrases` | string[] | matched (normalised) before the LLM; include Latin spellings for typed input |
| `delegate_phrases` | string[] | same; "tu hi daba de" style requests |
| `redaction.digit_words` | string[] (optional) | spoken digit words; 4+ in a row are masked |
| `redaction.secret_words` | string[] (optional) | words that introduce a secret ("ओटीपी", "पासवर्ड") |
| `lines` | `{line_id: {text, caption?, needs_review}}` | `text` is SPOKEN (family language). `caption` is the English text SHOWN on screen (falls back to `text` if missing). `needs_review` mandatory on every line |

Line text may use `{mother} {father} {son} {elder_sister}` (from `relation_words`, overridable per session) and
`{name} {workflow} {button} {said} {screen} {role}` (filled by the backend). Unknown placeholders are rejected (in `text` and `caption`).
Captions say "Mom" literally (relation words only change what is spoken).

Required line IDs (`SYSTEM_LINE_IDS` in `languages.py`):
`greeting, refusal, wrong_tap, comfort, encourage, all_done, freeze_title, freeze_body, calling_next, family_informed, family_connected`,
`ui.hold_to_talk, ui.listening, ui.thinking, ui.speaking, ui.type_placeholder, ui.send, ui.connection_lost, ui.reconnecting`,
`family.sim_label, family.incoming_call, family.ringing, family.no_answer, family.connected, family.answer, family.decline, family.chat_title, family.sim_in_lecture, family.sim_busy, family.briefing, family.missed_call, family.packet_sent, family.idle, family.call_ended, family.resume`,
`packet.title, packet.workflow, packet.stuck, packet.screen, packet.said, packet.reason, packet.reason.struggle, packet.reason.high_risk, packet.footer`.
Plus every line a workflow names (checked at startup against all packs), e.g. for `parent_leave_approval`:
`parent_leave.title`, `parent_leave.finish`, and for each step `<workflow prefix>.<step>.{intro,help,simple,done,target}`.

## Workflow file format (`workflows/<workflow_id>.json`)
`workflow_id` (= file name), `title_line`, `finish_line`, `screens` (`{id, title, elements[{id, kind, label, decoy, secret}]}`),
`done_screen`, and `steps[{id, screen, target, allow_taps[], high_risk, lines{intro,help,simple,done,target}}]`.
Validated at startup: every step's screen/target/allow_taps must exist. A step completes only on a real tap of `target`.

## Family circle (`config/family_circle.json`)
`contacts[{id, name, role, number, sim{answers, ring_seconds, no_answer_line}}]` in priority order. Numbers must match
`+91-90000-xxxxx` (synthetic only) or the file is rejected. `sim` is read only by the simulated provider.
The setup screen (`/api/setup`) saves an overriding copy to `data/family_setup.json`.

## Backend interfaces (Python, not HTTP)
- `GnaniClient.transcribe / create_embedding / synthesize_cloned / synthesize_timbre`: one shared TTS lock, disk cache, mock mode.
- `GroqClient.complete_json(system, user) -> dict`: JSON only, temperature 0, no tools, raises `GroqError` on any failure.
- `Telephony` protocol (`app/escalation.py`): `await place_call(contact, packet) -> CallResult(answered, detail)` and
  `await send_whatsapp(contact, packet)`. `SimulatedTelephony` is the only implementation; a real provider just implements these two.
- `Session` (`app/session.py`) is transport-independent: `await session.handle(message_dict)`, events go to the `sink` callable.
  `scripts/play_story.py` drives it with no UI.

---

## Frontend behaviour (Mom's phone, Session 3)
Not part of the wire format, but the other surfaces and the tests rely on it.
- `tap` is sent once per real click/touch on the phone screen, with the touched element's id (`null` for anything else on the phone, including the status and navigation bars). It is **not sent** while the freeze or connection overlay is showing.
- Any user action (tap, typed line, push-to-talk) stops the helper mid-line and drops queued `speak` audio; the reply to that action then plays.
- `hesitate` (15 s, overridable with `?hesitate=N`) is sent after Mom has been idle and the helper has finished talking.
- A dropped socket is retried (1-5 s backoff) and a new socket is a new session (`session_ready`, back to step 1).
- URL options: `?pack=<id>`, `?workflow=<id>`, `?hesitate=<seconds>`, `?dev=1` (score + resume/restart for the operator).
- Test hooks (`data-testid`): `phone-screen` (`data-screen-id`, `data-frozen`), `el-<element_id>`, `pointer-ring` (`data-size`, `data-target`, `data-reason`), `freeze-overlay`, `connection-overlay`, `ptt`, `type-input`, `type-send`, `helper` (the conversation view; `data-status`, `data-conn`), `status`, `caption` (the latest helper bubble: `data-line-id`, `data-reason`), `heard` (the latest bubble of Mom's own words), `unmute`.
- **Conversation view (UI polish pass):** the helper's lines (one bubble each, added when that line's voice starts, with a moving voice-note bar while it plays) and Mom's own words (`transcript` events, right-hand bubbles) are kept as a chat, newest at the bottom, with a typing indicator while the brain thinks and a "listening" bubble while she holds the talk button. The helper wears the avatar of the first son/daughter in `session_ready.contacts` (the child whose voice is cloned). The composer is a full-width hold-to-talk bar plus a type box. Written text is English; only audio is in the family's language. A reconnect to the same story (`session_ready.resumed`) keeps the conversation; a new story clears it.
- **Phone realism (UI only):** opening an app grows the new screen from the icon that was really touched, going back shrinks it, other taps slide it in; a touch ripple shows where she touched; both are visual only (the old screen is kept for half a second as a ghost with no `data-el`, so it can never be tapped, measured by the pointer or found by a test). The pointer ring is positioned from layout offsets (they ignore transforms) so it is right while a screen is still opening.

---

## Demo stage, family phones, setup and control panel (Session 4)
URL views: `/` demo stage, `/?view=mom` Mom's phone and helper only (the Session 3 layout), `/?view=setup` family setup.
`?panel=1` opens the demo control panel at start; otherwise it is hidden (toggle: Ctrl+Alt+D or the faint dot in the bottom-right corner).
`?pack=<id>` overrides the saved pack for that page only.

- **Stage layout (UI polish pass, replaces the three-phones-per-side layout):** Mom's phone on the left and the conversation view next to it. Once a call has
  started a third column glides open on the right (`family-col`, `data-revealed`; the whole picture re-centres): the **family circle** (`order-strip`,
  one chip per contact in calling order with the order number, a state ring - waiting / ringing / no answer / message delivered / on the call / finished -
  and arrows between them) above ONE simulated family phone, the one for whoever the call has reached most recently. When the focus moves on, the old
  phone slides away and the next one slides in. All five phones stay mounted (each keeps its own call state); clicking a chip shows that person's phone
  until the call moves on to someone new (a review aid; it sends nothing).
- **Family phone phases** (`data-phase` on `fp-<contact_id>`): `idle` -> `ringing` (incoming call, countdown from `ring_seconds`, 5 s for Vinay)
  -> `missed` (reason from `call_no_answer.reason_line`) -> `chat` (the packet card) or `connected` (briefing text + spoken audio,
  and a button that sends `resume` so the family member releases Mom's screen) -> `ended` (after `unfreeze`).
  Every phone carries the pack's `family.sim_label` as one discreet caption under it (`fp-sim-<id>`), and the header says "Prototype · simulated phone":
  calls and WhatsApp are simulations. The chat is an original design (indigo and white, no WhatsApp logo, colours or wallpaper); the call screens show
  an incoming call with a countdown ring, a missed call with the reason chip, and a connected call with a running timer.
- **Packet card** (from `whatsapp_sent.packet`, already redacted by the backend): task name, the button she is stuck on (spoken name + label),
  the redacted screen snapshot with the target highlighted, and Mom's last 3 sentences. All labels come from `packet.*` pack strings.
- **Briefing audio:** `speak` with `audience == contact id` plays on its own playback queue (never Mom's), and its text shows on that phone.
- **Demo control panel (English, operator only):** Reset demo (`reset_demo`), Resume Mom (`resume`), who answers per contact
  (`configure.answers`, restarts the story), language pack switch (`configure.pack_id` with `relation_words: {}`, restarts the story),
  live struggle score and breakdown, and the event timeline (every message with `seq`, type, `caused_by` and a one-line summary;
  never the text of Mom's screen).
- **Setup screen (English labels):** language pack, relation words (empty = the pack's own word), contacts with up/down reordering,
  add and remove; saved with `PUT /api/setup`; backend validation errors are shown as returned.
- Test hooks: `stage`, `family-col` (`data-revealed`), `fp-stage`, `order-strip`, `order-<id>` (`data-status`, `data-focus`; contains a `button`), `fp-<id>` (`data-phase`, `data-priority`, `data-focus`; every contact has one, only the focused one is visible), `fp-sim-<id>`,
  `fp-countdown-<id>`, `fp-reason-<id>`, `fp-briefing-<id>`, `fp-resume-<id>`, `fp-delivered-<id>`, `packet-card`, `packet-task`,
  `packet-stuck`, `packet-snapshot`, `packet-said`, `panel-toggle`, `demo-panel`, `dp-reset`, `dp-resume`, `dp-answer-<id>`,
  `dp-noanswer-<id>`, `dp-pack`, `dp-score` (`data-score`), `dp-timeline`, `setup`, `setup-pack`, `setup-word-<key>`, `setup-name-<i>`,
  `setup-role-<i>`, `setup-number-<i>`, `setup-up-<i>`, `setup-down-<i>`, `setup-remove-<i>`, `setup-add`, `setup-save`, `setup-saved`,
  `setup-errors`, `setup-defaults`, `setup-open-demo`.


---

## Noise test, hardening and offline demo (Session 5)

- **Household noise toggle (demo panel, English, operator only):** choose Off / Ceiling fan / Pressure cooker whistle / TV-style background
  voices and a level. The noise (`GET /api/noise/{kind}`) is (1) played out loud, looped, and (2) mixed digitally into every push-to-talk
  recording **before** the WAV is sent to the backend (so before speech-to-text): `out = clip(speech + level * 1.5 * noise)`, noise RMS 0.1.
  The panel also shows the mode (mock / live / offline) and the live-call counter (`/api/usage`).
  Test hooks: `dp-noise`, `dp-noise-level`, `dp-noise-state` (`data-kind`, `data-playing`, `data-loading`, `data-error`, `data-output-rms`), `dp-usage` (`data-mode`, `data-warning`).
- **Recording limits:** the talk button stops by itself after 28 s (`?maxrec=N` overrides, for tests). The backend also cuts anything
  over 30 s to its first 30 s and refuses empty / silent / unreadable audio without making a call. If the microphone is refused the type
  box is highlighted and focused (the browser moves focus after the press, so focus is asked for again a moment later and when the finger lifts).
- **Optional audio cleanup** (`AUDIO_CLEANUP=true`, OFF by default): zero-phase 100 Hz high-pass + a gentle noise gate before speech-to-text.
  Unmeasured; Session 6 decides from `scripts/noise_benchmark.py --cleanup`.
- **Offline demo (`OFFLINE_DEMO=true`, `scripts/dev.ps1 -Offline`):** nothing touches the network, even if `LIVE_APIS=true`. Speech comes from
  `data/audio_cache` (real), then `data/audio_cache_mock` (mock-generated by `scripts/prewarm_cache.py --mock`), then a generated beep.
  Speech-to-text is unavailable (`stt_failed`, help line repeated); typing, taps, keywords, the freeze and the family escalation all work.
  `scripts/check_offline.py` proves it end to end with all non-loopback sockets blocked.

## REVIEW.md P1 changes (2026-11-09)
- **Escalation time window** (`ESCALATE_AFTER_SECONDS`, default 45; 0 in tests and in the scripted stories): on an ordinary step a struggle
  score of 3 freezes the screen only once Mom has also been on that step that long; before that the helper keeps helping (simple line,
  biggest ring) and the freeze happens by itself when the window ends if she is still stuck. High-risk steps escalate at once.
- **Ring on the empty box first:** on a step whose `allow_taps` include an empty `input` (OTP, PIN, message box), `pointer_pulse` targets that
  box; once it is filled a `pointer_pulse {reason: "next"}` moves the ring to the step's button. `step_started.target_element_id` is unchanged
  and the step still completes only on a real tap of it.
- **Arrow placement** (frontend): the arrow goes below/above (centre or shifted along the target) or beside the ring, whichever hides the
  least TEXT of other elements. Dock icons are labelled. The simulated phones show the real local time and date.
- New messages: `start_task`, `family_guide`, `family_point` (client), `family_view` (server). New fields: `session_ready.waiting/started_by/tasks`,
  `freeze_update.contact/title/body`, `unfreeze.guided_by`, `pointer_pulse.by`.

## REVIEW.md P2 changes (2026-11-09)
- **Approval gate** (only for tasks the child sent with `start_task`): before a high-risk step, the backend sends `gate {phase: "waiting", contact, title, body,
  title_spoken, body_spoken}` (Mom's overlay: taps blocked, `tap_result.reason "awaiting_approval"`) and `approval_requested {contact_id, workflow: {id, name},
  step: {id, index, total, button}}` (the child's phone). The child answers with client `gate_answer {contact_id, ok}`: `ok: true` gives
  `gate {phase: "approved"}`, `gate_approved` speech, then the step's ring and intro. `ok: false` gives `gate {phase: "declined"}` and `freeze {reason: "declined",
  phase: "declined"}`; nobody else is called (the child already knows) until `reset_demo`. Only the sender may answer.
- **Explain this message:** client `explain {}` (Mom's "Read this message to me" button, shown when her screen has text/banner/link elements). The backend
  reads the screen's text/banner/link labels (redacted), finds warning signs from `config/scam_signals.json` (`link`, `code`, `money`, `urgent`), optionally asks
  Groq for a 1-2 sentence summary in the family's language (dropped on any failure, and in mock mode), and speaks `explain.start`, the summary,
  `explain.signal.<name>` for each sign (or `explain.no_signal`), then `explain.sent`. Server `message_forwarded {contact, message: {from, text, signals}}` puts the
  redacted message on the child's phone. Nothing on Mom's phone changes.
- **Family-language text on Mom's screen:** `freeze`, `freeze_update` and `gate` also carry `title_spoken`/`body_spoken`; `session_ready.workflow.title_spoken`;
  `unfreeze.guided_by.chip/chip_spoken`. The frontend shows them only with `?mom_text=family` (family language big, English small). The default stays English.
- **Benchmark:** `--telephone` passes every condition through a simulated narrowband phone line (300-3400 Hz, 8 kHz, G.711 mu-law) after the noise.

