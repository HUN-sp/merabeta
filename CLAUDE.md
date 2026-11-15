# CLAUDE.md — Master Context & Architecture Specification
**Project Name:** MeraBeta — Zero-Agency Voice & Visual Digital Companion for Elderly Indian Parents  
**Competition:** The Great Indian AI Internship Challenge 2026 (Hosted by Gnani.ai)  
**Hard Deadline:** November 10, 2026, at 11:59 PM IST (No extensions)  
**Builder Mode:** Solo Ninja (1-Person Full-Stack Build)

---

## 1. WHY WE ARE BUILDING THIS (THE REAL-WORLD ORIGIN STORY)
This project comes from a real incident yesterday:
- My parents are 56+ years old and speak a mix of **Marwadi and Hindi** at home. Like millions of Indian parents in this age group, they are intelligent and capable, but were never exposed to modern smartphone UI patterns (identifying the SMS messaging app vs. WhatsApp, clicking approval hyperlinks, reading English-heavy insurance/bank emails, or filling out digital forms).
- Yesterday, my college leave system sent a mandatory **Parent Leave Approval link** via SMS to my mother's phone. She did not know where the default SMS messaging app was on her phone. I had to get on a video call, ask her to share her screen, and verbally guide her step-by-step ("tap that green icon, click the blue link, tap Approve") while she performed every tap herself.
- **Core Insight:** Elderly parents do not want or trust an AI that hijacks their screen and clicks buttons autonomously (especially on phones with banking/UPI/OTP access). They want a **patient, familiar voice (their own child's voice)** that looks at their screen, points to the exact button they need to press, explains things in household **Marwadi-Hindi**, refuses to click anything on their behalf, and automatically calls their children (cascading trusted family list) if they remain stuck.

---

## 2. CHALLENGE CONTEXT, RULES & TARGET AWARD CATEGORIES
We are building this for **Gnani.ai's Great Indian AI Internship Challenge** (up to 100 paid internships starting Jan 1, 2027, up to ₹1L/month stipend + ten ₹50,000 special category awards).

### Target Award Categories We Are Explicitly Optimizing For:
1. **Solo Ninja:** Best solo-engineered end-to-end working prototype.
2. **Real Deal:** Most useful real-world problem solved with concrete end-to-end utility.
3. **Noise Canceller:** Best performance on noisy telephone/household audio (we are building a live household noise injector—TV serials, kitchen pressure cooker, ceiling fan at 75–80dB—directly into the test harness).
4. **Mixed Vibes / Jugaad Genius:** Adapting Gnani's `prisma-v3.0` (`hi-IN,gu-IN,en-IN`) using `keyterms`, `format="transliterate"`/`"transcribe"`, and `substitution_map` to understand and respond in **Marwadi + Hindi + Hinglish**, spoken back in the **child's cloned voice** (`vachana-vc-v1`).
5. **Demo Day Drop & Crowd Favourite:** Best 60-second demo video + highest verified organic engagement on LinkedIn and X (`#GreatIndianAIInternshipChallenge` and `#GnaniAI`).

### Strict Disqualification Guardrails (MUST OBEY IN ALL CODE & SEED DATA):
- **100% Synthetic Data Only:** Never use real phone numbers, real Aadhaar/PAN numbers, real bank accounts, or real private call recordings anywhere in seed data, UI mocks, or logs. Use strictly synthetic identifiers (e.g., `+91-90000-00001`, Policy `#SYN-LIC-884210`, Roll No `SST-SYN-2026`).
- **Concurrency Limit on Gnani TTS:** Gnani allows **only 1 active TTS/Voice-Clone synthesis request at a time** per account. The backend MUST serialize/lock TTS calls (using an `asyncio.Lock()`) so concurrent requests never trigger HTTP 429/concurrency errors.
- **Credit Conservation:** The account has 5,000 free credits. Cache synthesized audio clips (by SHA-256 hash of `text + model + voice/embedding`) on disk so repeated demo runs cost zero extra credits.

---

## 3. NON-NEGOTIABLE PRODUCT ARCHITECTURE & SAFETY INVARIANTS

### Invariant 1: Strict Zero-Agency Guardrail (AI NEVER Clicks or Submits)
- Even if the parent explicitly says *"Beta tu hi daba de"* or *"Tu hi form bhar ke bhej de"*, the AI **MUST NEVER** trigger `click()`, `submit()`, or mutate form state on the parent's behalf.
- When `intent == "DELEGATE_ACTION_TO_AI"` is detected, the state machine intercepts it, blocks any DOM execution, pulses a high-contrast visual ring + arrow around the target element on the parent's screen, and speaks a comforting refusal in the child's cloned voice:
  > *"मम्मी घबराओ मती, मैं बटन कोनी दबा सकूँ—आपने खुद दबाणो पड़सी। नीचे जठे लाल गोळो चमक रयो है, बस वठे आंगळी लगाओ, मैं देख रयो हूँ।"*

### Invariant 2: Infinite Patience Loop + Stateful Struggle Tracker
- Every workflow is broken into deterministic state nodes (`Step 1 -> Step 2 -> Step 3`).
- The backend tracks parent struggle metrics per step:
  1. `wrong_tap_count`: Increments whenever the parent taps outside the target UI element.
  2. `repeat_query_count`: Increments if the parent asks for help on the same step repeatedly.
  3. `distress_detected`: Triggered if STT transcript contains frustration/confusion phrases (*"समझ कोनी आवे"*, *"कठे है"*, *"छोड़ दे"*, *"डर लागे"*).
- `struggle_score = wrong_tap_count + repeat_query_count + (1 if distress_detected else 0)`. It is tracked per step and resets when the step is completed. A `DELEGATE_ACTION_TO_AI` request counts as a repeat query.
- For `struggle_score < 3`: The AI slows down, simplifies the Marwadi-Hindi explanation, enlarges the pulsing visual pointer ring on screen, and encourages the parent.

### Invariant 3: Cascading "Trusted Family Circle" Escalation (`struggle_score >= 3` or High-Risk Screen)
- When `struggle_score >= 3` (or if an OTP/Password/Financial screen is encountered and the parent hesitates):
  1. **Safe Screen Freeze:** The UI puts a calm protective overlay on the parent's screen ("रुक जाओ मम्मी, अभी कुछ मत दबाना—मैं भैया/दीदी ने कॉल लगा रयो हूँ").
  2. **Cascading Call + WhatsApp Router:** Automatically initiates an escalation sequence across a pre-configured Trusted Family List (using synthetic numbers). **Rule for every contact: if they do not answer the call, send the full Context Handover Packet to their WhatsApp FIRST, and only then call the next person.** Do not wait for a WhatsApp reply before moving on.
     - **Priority 1:** Son (Vinay — `+91-90000-00001`) -> *Simulates "In College Lecture / No Answer after 5s"* -> WhatsApp packet sent to Vinay -> Auto-failover!
     - **Priority 2:** Elder Sister (Neha Didi — `+91-90000-00002`) -> *Simulates "Connected!"* -> Packet spoken to her on the call.
     - **Priority 3-5:** Rakesh Mama, Sunita Bua, Amit Chacha (`+91-90000-00003` to `+91-90000-00005`) -> Same rule if reached. All names are fictional.
     - **Nobody answers:** All contacts have the packet on WhatsApp. The screen stays safely frozen and the parent is calmly told that the family has been informed.
  3. **Automated Context Handover Packet:** The same structured incident briefing is sent on WhatsApp to anyone who missed the call and spoken to whoever connects: exact workflow name, current screen snapshot, last 3 spoken transcripts from Mom, and which button she is stuck on.
  4. **Packet Redaction:** The packet leaves the parent's phone, so OTPs, passwords, PINs, and account/card numbers MUST be masked in both the snapshot and the transcripts, on every channel.

---

## 4. EXACT GNANI.AI API SPECIFICATIONS (`api.vachana.ai`)
We use all three hosted capabilities in the Gnani API playground. Authenticate all calls with header `X-API-Key-ID: <GNANI_API_KEY>`.

### 4.1 Speech-to-Text (`Prisma v3.0`)
- **REST Endpoint (Short clips <= 30s):** `POST https://api.vachana.ai/stt/v3` (`multipart/form-data`)
  - `audio_file`: WAV/MP3/OGG/WebM file (8kHz–44.1kHz).
  - `model`: `"prisma-v3.0"`
  - `language_code`: 1–4 hint codes, or `indic-auto` to listen for all supported languages. Supported: `bn-IN`, `en-IN`, `gu-IN`, `hi-IN`, `kn-IN`, `ml-IN`, `mr-IN`, `pa-IN`, `ta-IN`, `te-IN`. Codes are hints, not locks. Marwadi is not a supported language: the Marwadi pack uses `"hi-IN,gu-IN,en-IN"` as an untested best guess (see Section 5).
  - `format`: `"transcribe"` (native script, English in Latin, digits), `"verbatim"`, `"codemix"`, or `"transliterate"` (all Latin letters).
  - `keyterms`: JSON array string or comma-separated string of up to 200 domain & local-language terms.
    - *CRITICAL API RULE:* On `prisma-v3.0`, you can send `keyterms` OR `topic` OR `keyterms + topic` OR `speaker_names` alone. **NEVER send `keyterms` and `speaker_names` together** (returns `400 INVALID_CONFIG`). The REST docs say all context fields may be combined, but the dashboard makes Keyterms and Names mutually exclusive. We do not need `speaker_names`, so keep this rule.
  - `enable_substitution`: `"true"`
  - `substitution_map`: JSON string of up to 10 post-ASR phonetic normalization rules:
    ```json
    [
      {"patterns": ["masej", "masaj", "मेसेज"], "replacement": "message"},
      {"patterns": ["apruv", "अपरूव"], "replacement": "approve"},
      {"patterns": ["kathe"], "replacement": "कठे"},
      {"patterns": ["koni"], "replacement": "कोनी"}
    ]
    ```
    - *RULE:* Replacements must be clean spellings only, never glosses like `कोनी (नहीं)`. The API returns only the substituted transcript, so a gloss would stop distress phrases like `समझ कोनी आवे` from matching.
- **Realtime WebSocket Endpoint (Optional streaming):** `wss://api.vachana.ai/stt/v3/stream`
  - Headers: `x-api-key-id`, `x-model: prisma-v3.0`, `lang_code: hi-IN,en-IN`.
  - Sends 1,024-byte binary PCM frames (512 samples @ 16-bit mono) paced at 32ms per frame (16kHz).

### 4.2 Voice Cloning (`vachana-vc-v1`) — Speaking in the Child's Own Voice
Voice cloning works in two steps:
1. **Step 1: Generate Speaker Embedding (Run once & cache to `data/speaker_embedding.json`):**
   - Endpoint: `POST https://api.vachana.ai/api/v1/tts/voice-clone/embeddings`
   - Headers: `X-API-Key-ID: <GNANI_API_KEY>` (`multipart/form-data`)
   - Form field: `audio_file=@reference_voice.wav` (5–30 seconds of clean speech from the son/daughter).
   - Response returns the speaker embedding object:
     ```json
     {
       "embedding": "<base64_or_serialized_tensor>",
       "shape": [1, 768],
       "dtype": "torch.bfloat16"
     }
     ```
2. **Step 2: Synthesize Speech with Cloned Voice (REST or SSE):**
   - REST Endpoint: `POST https://api.vachana.ai/api/v1/tts/inference` (returns binary WAV audio)
   - SSE Streaming Endpoint: `POST https://api.vachana.ai/api/v1/tts/sse` (streams `event: chunk` with base64 `audio`)
   - JSON Payload:
     ```json
     {
       "text": "मम्मी घबराओ मती, नीचे हरे रंग को मैसेज बटन दिख रयो है? बस वठे आंगळी लगाओ।",
       "model": "vachana-vc-v1",
       "speaker_embedding": {
         "embedding": "<cached_embedding_string>",
         "shape": [1, 768],
         "dtype": "torch.bfloat16"
       },
       "audio_config": {
         "sample_rate": 44100,
         "num_channels": 1,
         "sample_width": 2,
         "encoding": "linear_pcm",
         "container": "wav"
       }
     }
     ```

### 4.3 Standard Text-to-Speech Fallback (`Timbre v3.0` / `v2.5`)
- Endpoint: `POST https://api.vachana.ai/api/v1/tts/inference`
- JSON Payload:
  ```json
  {
    "text": "नमस्ते मम्मी, मैं आपकी मदद के लिए तैयार हूँ।",
    "voice": "Nalini",
    "model": "timbre-v2.5",
    "language": "hi-IN",
    "speed": 0.95,
    "audio_config": {
      "sample_rate": 48000,
      "num_channels": 1,
      "sample_width": 2,
      "encoding": "linear_pcm",
      "container": "wav"
    }
  }
  ```
- Valid models: `timbre-v3.0` (13 voices, each speaks all 10 languages) and `timbre-v2.5` (42 voices, one preferred language each). Voices are not interchangeable: `Nalini` works only with `timbre-v2.5`.

---

## 5. LANGUAGE PACKS (NO LANGUAGE IS HARDCODED)
Marwadi is Vinay's family's language, not a product assumption. Every family should be able to use their own home language.

- All language-specific content lives in one data file per language: `languages/<pack_id>.json`. Adding a language means adding a file, with **no code changes**. Application code MUST NOT contain spoken lines, distress phrases, or dialect words.
- Each pack contains: display name, STT `language_code` hints, `keyterms`, `substitution_map`, distress phrases, delegate phrases (*"tu hi daba de"*), spoken lines for each workflow step, the refusal line, and the freeze-screen text.
- The family chooses the pack during setup, along with the relation words used in speech (मम्मी, पापा, etc.).
- **Two kinds of pack:**
  - **Supported language** (Hindi, Bengali, Gujarati, Kannada, Malayalam, Marathi, Punjabi, Tamil, Telugu, English): Gnani handles these directly.
  - **Local dialect** (Marwadi, Bhojpuri, etc.): Gnani has no language code for these, so the pack borrows the nearest supported languages and adds `keyterms` + `substitution_map`. Quality must be tested per dialect and is not guaranteed.
- **Shipped packs:** `marwadi-hindi` (primary demo) and `hindi` (fallback, and proof that packs are swappable). If Marwadi testing fails, the demo falls back to `hindi`.
- Voice cloning has no `language` field and its docs list no languages, so the text alone decides what is spoken. Test each pack's pronunciation before relying on it.

---

## 6. PROTOTYPE SCOPE DECISIONS
- **Simulated phone (decided):** The demo runs in a browser on a simulated Android phone (home screen, SMS app, approval page). It cannot see or control a real phone, and must be described as a prototype.
- **Simulated calls and WhatsApp (decided):** Calls and WhatsApp messages are shown on simulated family phones using synthetic numbers. Keep them behind `place_call()` and `send_whatsapp()` interfaces so real providers can be added later.
- **Brain (decided):** Groq (`GROQ_API_KEY`), model `openai/gpt-oss-120b`, using JSON output at temperature 0. Gnani provides speech only; the brain understands what the parent said. Rules:
  - **No powers:** The brain gets no tools and returns only JSON (intent + which reply to use). The state machine decides everything, so Invariant 1 never depends on the LLM behaving.
  - **Keywords first:** Match the active pack's distress and delegate phrases before calling the LLM. A smoke test scored 5/7, misreading `समझ कोनी आवे` as `ASK_EXPLAIN` and `हाँ दबा दियो` as a delegate request.
  - **Taps decide progress:** A step completes only on a real tap on the target, never because the parent said it is done.
  - **Replies:** Use pre-written pack lines (cached, checked by a speaker) wherever possible. Generate new text only for questions the pack does not cover; those lines cost TTS credits and are not language-checked.
  - **Failure:** If Groq fails or times out, repeat the current step's help line. The demo must still work.
  - **Privacy:** Apply Packet Redaction rules to all text before sending it to Groq.

---

## 7. TECH STACK & BUILD PROCESS
- **Backend:** Python 3.12, FastAPI, httpx and pytest, in `backend/`.
- **Frontend:** React, TypeScript and Vite, in `frontend/`.
- **Realtime:** One WebSocket per session. All message formats are defined in `docs/API_CONTRACT.md`.
- **`LIVE_APIS` switch:** `false` by default. When `false`, no Gnani or Groq calls are made. Automated tests never call live APIs.
- **Build order:** Follow the files in `prompts/` in order, one Claude session per file. Read `docs/PROGRESS.md` at the start of a session and update it at the end.
- **Never commit:** `.env`, `reference_voice.wav`, `inputs/`, `data/speaker_embedding.json`, cached audio, `node_modules/`, `.venv/`.
- **Secrets:** Never print or log API keys.

### 7.1 Session Working Rules (apply to every build session)
- **No blockers:** Sessions 1–5 need nothing from the user. When something is ambiguous, pick the most sensible option, note it under "Decisions" in `docs/PROGRESS.md`, and keep going. Never stop to ask unless the work is truly impossible.
- **Don't slow down:** No long explanations, no asking for confirmation, no re-checking work that already passed, no extras beyond the session's goal. When the goal is met, commit and stop.
- **Finish cleanly:** End with the line `SESSION N COMPLETE. Next: start Session N+1.` followed by a short summary and anything the user must do. The user then starts a fresh session with the matching line in `prompts/START_HERE.md`.
- **Environment:** Windows 11, project inside OneDrive (file locking can break installs: retry, or place `.venv` and `node_modules` outside the synced folder, and note it). Python 3.12 and Node are installed. **ffmpeg is NOT installed:** do not depend on it. The browser records 16 kHz mono WAV itself, and audio mixing uses numpy and the `wave` module.
- **Browser testing:** Use Playwright (install it as a dev dependency). If its browser download fails, fall back to API-level tests, record that in `docs/PROGRESS.md`, and continue.
- **Untested is not done:** Anything that can only be verified with real credentials, a real microphone or a real voice goes into "Needs real testing" in `docs/PROGRESS.md` for Session 6. Never claim it works.
