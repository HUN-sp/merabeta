# MeraBeta

**A voice helper that guides an elderly parent through a phone task in their child's own cloned voice. It never taps anything for them, and it calls the family when they get stuck.**

**[Read the one-page solution pitch →](PITCH.md)**

Many Indian parents in their late 50s are capable but were never taught smartphone UI. They get stuck on one-off tasks: a college approval link in an SMS, an OTP, an English insurance email, a bill payment. Today the fix is a video call where the child says "tap the green icon… now the blue link…". MeraBeta automates that call, without handing control of the phone to an AI.

> **Prototype.** The demo runs on a **simulated Android phone in the browser**. The family phone calls and WhatsApp messages are **simulated** too, on synthetic numbers (`+91-90000-0000x`). Speech recognition (Gnani), the cloned voice (Gnani) and the language model (Groq) are **real** when live mode is on.

Built solo for Gnani.ai's Great Indian AI Internship Challenge 2026.

---

## Contents
- [Overview](#overview)
- [Key features](#key-features)
- [How it works](#how-it-works)
- [Technology stack](#technology-stack)
- [Project structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Installation and setup](#installation-and-setup)
- [Running the project](#running-the-project)
- [Usage examples](#usage-examples)
- [Testing and evaluation](#testing-and-evaluation)
- [Design decisions and limitations](#design-decisions-and-limitations)
- [Contributing](#contributing)
- [License](#license)
- [Acknowledgements](#acknowledgements)

## Overview
The project started with a real incident. My college sent a parent-leave approval link by SMS to my mother. She could not find the SMS app, so I talked her through every tap over a screen-shared video call.

Two things stood out:
1. She did not want anything to tap **for** her. On a phone with banking, UPI and OTPs, an agent that clicks on its own is not trusted, and it shouldn't be.
2. She needed a **patient, familiar voice** that points at the right button, in the language spoken at home, and that brings in the family when she is truly stuck.

MeraBeta is built around those two points:
- **Guide, never act.** The helper looks at the (simulated) screen, draws a pulsing ring around the next button and explains it by voice. Only the parent's own tap moves the task forward.
- **Escalate with context.** When the parent struggles, or reaches a risky screen (OTP, PIN, payment), the screen is frozen safely and family members are called in order. Each person gets a redacted briefing of where she is stuck.

It is meant for families who currently do this guidance by phone or video call, and as a reference design for "assistive, zero-agency" AI on sensitive devices.

## Key features
- **Zero agency, enforced by structure.** No server message can click, type or submit on the phone. A step completes only when the parent really taps the target element. "Just press it for me" is refused kindly and the ring is shown again. Tests scan the protocol and the frontend source for anything that could act.
- **Child's cloned voice.** Every helper line is spoken with Gnani `vachana-vc-v1`, using an embedding from 5–30 s of the child's voice. Timbre TTS is the fallback.
- **Five scripted tasks** on the simulated phone: college leave approval (with OTP), send a message, read an English email (with a "Pay now" decoy), share a photo, pay a bill (with PIN).
- **Struggle tracking.** Wrong taps, repeated questions and distress phrases add up to a per-step score. The ring grows and the explanation gets simpler as the score rises.
- **Safe freeze and family cascade.** A score of 3 (after a configurable time window on ordinary screens), or hesitation on a high-risk screen, freezes the screen. Contacts are then called in priority order. Anyone who misses the call gets the handover packet on (simulated) WhatsApp **before** the next person is called.
- **Context handover packet.** Contains the task, the button she is stuck on, a redacted screen snapshot and her last three sentences.
- **Remote pointer.** The family member who answers sees a redacted live view of her screen and can move the ring on her phone. They still cannot tap for her.
- **Child-sent tasks and approval gate.** The child can start a task from their phone. Before an OTP/PIN/payment step, the child confirms the task is genuine.
- **"Read this message to me."** Explains an SMS or email aloud and flags scam signals (links, codes, money, urgency) from an editable JSON file.
- **Redaction everywhere.** OTPs, PINs, passwords and long digit runs are masked before text reaches the language model, the packet or the logs.
- **Language packs as data.** All spoken lines, keyword phrases and STT hints live in `languages/<pack>.json`. Adding a language needs no code change. Shipped: `hindi` (demo default) and `marwadi-hindi` (dialect pack, unreviewed drafts).
- **Household-noise test harness.** Ceiling fan, pressure cooker and TV-style babble generated in code (no recordings). They can be mixed into live recordings and used in an STT benchmark, with an optional simulated 8 kHz telephone line.
- **Mock, live and offline modes.** Mock mode (the default) makes no network calls. Live mode has a hard call counter. Offline mode replays only cached audio.

## How it works

```mermaid
flowchart LR
  subgraph Browser["Browser - React + Vite"]
    Mom["Mom's simulated phone<br/>taps, hold-to-talk, pointer ring"]
    Fam["Simulated family phones<br/>calls, chat, packet card"]
  end
  subgraph Backend["FastAPI backend"]
    S["Session state machine<br/>session.py"]
    W["Workflow engine<br/>workflow.py"]
    ST["Struggle tracker<br/>struggle.py"]
    R["Redaction<br/>redact.py"]
    B["Brain<br/>keywords first, then Groq"]
    E["Escalation router<br/>place_call / send_whatsapp"]
    G["Gnani client<br/>STT, voice clone, Timbre<br/>one TTS lock + SHA-256 cache"]
  end
  Mom <-->|"WebSocket /ws/session"| S
  Fam <-->|"same session socket"| S
  S --> W
  S --> ST
  S --> E
  S -->|"text"| R --> B
  S -->|"audio"| G
  G --> Gnani[("Gnani API")]
  B --> Groq[("Groq API")]
  D[("languages/*.json<br/>workflows/*.json<br/>config/*.json")] --> S
```

**One session, step by step:**
1. The browser opens one WebSocket (`/ws/session`). The backend loads the chosen workflow (`workflows/*.json`) and language pack (`languages/*.json`). It sends the first screen, the target element for the pointer ring, and a `speak` message.
2. **A tap** sends `tap {element id}`. If it is the step's target, the step completes and the next screen is sent. Any other element, or empty space, counts as a wrong tap and raises the struggle score.
3. **Speech** (hold-to-talk) is recorded in the browser as 16 kHz mono WAV and sent to Gnani `prisma-v3.0` with the pack's keyterms and substitution rules.
4. The transcript is **redacted**, then matched against the pack's *delegate* and *distress* phrases. Only if nothing matches does Groq classify it, as JSON with no tools. The state machine, not the LLM, picks the reply, preferably a pre-written pack line.
5. Replies are sent as `speak {text, caption, audio_url}`. The browser fetches `/api/speech/{id}`, which synthesises the line in the cloned voice. Synthesis is serialised behind one `asyncio.Lock` (Gnani allows one TTS request at a time) and cached on disk by SHA-256, so repeat runs cost nothing.
6. When the escalation rule fires, the screen is **frozen** and the escalation router walks the family list through the `Telephony` interface: `place_call()`, then `send_whatsapp()` with the packet if missed, then the next contact. The interface is implemented by `SimulatedTelephony` in this prototype.

Every message type is documented in [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md).

## Technology stack
| Layer | Technologies |
|---|---|
| Backend | Python 3.12, FastAPI, Uvicorn, httpx, Pydantic, NumPy, python-dotenv |
| Frontend | React 19, TypeScript, Vite, Web Audio API (AudioWorklet recorder, WAV encoder) |
| Speech (Gnani.ai) | `prisma-v3.0` speech-to-text, `vachana-vc-v1` voice cloning, `timbre-v2.5` TTS fallback |
| Language model | Groq, `openai/gpt-oss-120b` (JSON output, temperature 0, no tools) |
| Testing | pytest, pytest-asyncio, Playwright, oxlint |
| Android helper (experimental) | Kotlin, Android Accessibility Service, OkHttp |

## Project structure
```text
merabeta/
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app: REST routes + /ws/session
│   │   ├── session.py         # the state machine that decides everything
│   │   ├── workflow.py        # data-driven task steps
│   │   ├── struggle.py        # per-step struggle score
│   │   ├── brain.py           # keyword matching, then Groq
│   │   ├── escalation.py      # Telephony interface + cascading router (simulated)
│   │   ├── packet.py          # context handover packet
│   │   ├── redact.py          # OTP / PIN / digit masking
│   │   ├── gnani.py           # STT, voice clone, Timbre, TTS lock, disk cache
│   │   ├── groq_client.py     # JSON-only LLM client
│   │   ├── noise.py           # synthetic household noise + telephone line
│   │   ├── benchmark.py       # STT-under-noise benchmark logic
│   │   └── ...                # config, credit guard, setup store, recordings, explain
│   ├── tests/                 # pytest suite (mock mode, no network)
│   └── requirements*.txt
├── frontend/
│   ├── src/                   # React app: phone, pointer, conversation, family phones, setup, record page
│   ├── e2e/                   # Playwright tests
│   └── package.json
├── languages/                 # language packs: hindi.json, marwadi-hindi.json
├── workflows/                 # the five task definitions
├── config/                    # family_circle.json (synthetic contacts), scam_signals.json
├── scripts/                   # dev/test launchers, CLI story player, benchmark, cache tools
├── android/                   # experimental Android accessibility helper (untested on a device)
├── docs/
│   ├── API_CONTRACT.md        # every WebSocket and HTTP message
│   ├── PROGRESS.md            # build log, decisions, what is still untested
│   ├── REVIEW.md              # internal review and prioritised fixes
│   ├── screenshots/           # images captured by the Playwright tests
│   └── ...                    # video script, recording/holdout sentence lists
├── prompts/, CLAUDE.md        # build specification used for the AI-assisted, session-by-session build
└── .env.example               # configuration template
```

## Prerequisites
- **Python 3.12**
- **Node.js 22 or newer** (developed with Node 24 / npm 11; Vite 8 needs at least 20.19)
- **Windows PowerShell** for the one-command scripts in `scripts/*.ps1`. The manual commands below work in any shell. The project was developed and tested on Windows 11 only.
- **Optional:** a Gnani.ai API key and a Groq API key for live mode. Without keys the app runs fully in mock mode.
- **Not needed:** ffmpeg. Audio is recorded and mixed with the Web Audio API in the browser, and with NumPy plus the `wave` module in Python.

## Installation and setup
```bash
git clone https://github.com/HUN-sp/merabeta.git
cd merabeta
```

**Backend** (virtual environment + dependencies):
```bash
python -m venv .venv
# Windows PowerShell:  .venv\Scripts\Activate.ps1
# macOS / Linux:       source .venv/bin/activate
pip install -r backend/requirements-dev.txt
```

**Frontend:**
```bash
cd frontend
npm ci
cd ..
```

**Configuration:**
```bash
cp .env.example .env        # Windows: copy .env.example .env
```

| Variable | Default | Meaning |
|---|---|---|
| `LIVE_APIS` | `false` | `false` = mock mode: no Gnani or Groq calls, generated placeholder audio |
| `GNANI_API_KEY`, `GROQ_API_KEY` | empty | needed only when `LIVE_APIS=true` |
| `LIVE_CALL_LIMIT` | empty | hard cap on real API calls (counted in `data/live_call_usage.json`) |
| `DEFAULT_PACK_ID` | empty (code default `marwadi-hindi`) | set to `hindi` for the demo pack |
| `ESCALATE_AFTER_SECONDS` | `45` | on ordinary screens, how long she must be stuck before the family is called |
| `CONVERSATION_LOG` | `true` | redacted session logs in `data/conversation_logs/` |

**Live mode only:** cloning needs a 5–30 s recording of the child's voice saved as `reference_voice.wav` in the project root. The app's Record page (`?view=record`) can create it. The speaker embedding is made on first use and cached in `data/speaker_embedding.json`. Both are git-ignored.

## Running the project
**Option A, one command (Windows):**
```powershell
powershell -File scripts/dev.ps1
```
This creates a virtual environment at `%USERPROFILE%\.venvs\merabeta` if it does not exist, kept outside the project because OneDrive file locking can break installs (override with `MERABETA_VENV`). It then starts the backend on `127.0.0.1:8000` and the frontend on `http://127.0.0.1:5173`. Ctrl+C stops both. `-Offline` serves only cached audio. `-Lan` exposes the backend to a phone on the same Wi-Fi.

**Option B, two terminals (any OS),** with the virtual environment active:
```bash
# terminal 1
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# terminal 2
cd frontend
npm run dev
```

Open **http://127.0.0.1:5173/**. The Vite dev server proxies `/api` and `/ws` to port 8000. Check the backend with:
```bash
curl http://127.0.0.1:8000/api/health
# {"status":"ok","live_apis":false,"offline_demo":false,"audio_cleanup":false,"version":"0.5.0"}
```

## Usage examples
**In the browser** (all URLs on `http://127.0.0.1:5173`):

| URL | What you get |
|---|---|
| `/?start=child&pack=hindi` | The full story: the child's phone sends a task, Mom is guided, the family is called if she gets stuck |
| `/` | Demo stage; pick the task from the header |
| `/?panel=1` | Demo control panel (also Ctrl+Alt+D): reset, who answers, language pack, live struggle score, household-noise toggle |
| `/?view=mom` | Mom's phone and the conversation only |
| `/?view=setup` | Language pack, relation words and the trusted family list (only `+91-90000-xxxxx` numbers are accepted) |
| `/?view=record` | Record the reference voice and benchmark sentences |
| `&mom_text=family` | Show Mom's overlays in Hindi with small English underneath |

Things to try on the stage:
- Type *"बेटा, तुम ही दबा दो"* ("just press it for me") in the type box. The helper refuses and the ring pulses. Nothing advances.
- Tap the wrong icon three times. The ring grows, then the screen freezes and the family cascade starts. The first contact misses the call and gets the packet, then the second answers.
- On the OTP screen, wait without tapping. Hesitation on a high-risk step freezes the screen at once.

**Without a browser.** Play the whole story from typed commands, in mock mode:
```bash
python scripts/play_story.py --pack hindi
python scripts/play_story.py --pack hindi --nobody-answers
python scripts/play_story.py --interactive
```

**HTTP API examples:**
```bash
curl http://127.0.0.1:8000/api/workflows     # the five tasks
curl http://127.0.0.1:8000/api/languages     # installed language packs
curl http://127.0.0.1:8000/api/setup         # saved family setup (synthetic numbers)
```

## Testing and evaluation
**Backend unit and integration tests** (mock mode, network blocked, never call live APIs):
```bash
cd backend
python -m pytest -q
```
They cover:
- **Zero agency:** no message type can act, only a real tap completes a step, and the frontend source has no `.click()`, `.submit()` or synthetic events.
- **Struggle and escalation:** the struggle formula, freeze triggers, and the cascade order (WhatsApp packet before the next call).
- **Redaction:** the OTP never reaches Groq or a family-bound event.
- **TTS lock and cache.**
- **Failure handling:** fallbacks for every Gnani and Groq failure.
- **Packs:** validation of language packs, and that every task completes through real taps.

**Frontend type-check, build and lint:**
```bash
cd frontend
npm run build
npm run lint
```

**Browser end-to-end tests** (Playwright, mock mode; about 5 minutes because a simulated contact rings for a real 5 s):
```bash
cd frontend
npx playwright install chromium
npm run e2e
```
The config starts both servers through `scripts/dev.ps1` (Windows) with `LIVE_APIS=false` and a separate `data/e2e` folder. It **reuses** a server already running on port 5173, so stop any live-mode dev server first.

Both test suites at once (Windows): `powershell -File scripts/test.ps1`.

### Speech-to-text under household noise
`scripts/noise_benchmark.py` mixes recorded clips with the synthetic noises at several SNRs, sends them to Gnani STT, and reports word accuracy (1 − WER) and intent accuracy. Intent accuracy checks whether the transcript still triggers the same keyword class: delegate, distress or help.
```bash
python scripts/noise_benchmark.py --pack hindi                    # dry run: prints the plan, sends nothing
python scripts/noise_benchmark.py --pack hindi --mock             # whole pipeline with the mock client
python scripts/noise_benchmark.py --export-noise data/noise       # write the noise WAVs to listen to
# live: needs LIVE_APIS=true, keys, your own clips and a call limit
python scripts/noise_benchmark.py --pack hindi --clips inputs/benchmark_hindi --live --max-calls 200 [--telephone]
```

**Results from a live run on 2026-11-09:** 14 Hindi sentences recorded by the author, `prisma-v3.0`, `hi-IN,en-IN`, no audio cleanup, 182 calls, none failed. Word accuracy:

| Noise | Clean | 20 dB | 10 dB | 5 dB | 0 dB |
|---|---|---|---|---|---|
| Ceiling fan | 78.6% | 75.7% | 71.4% | 71.4% | 64.3% |
| Pressure cooker whistle | 78.6% | 78.6% | 77.1% | 74.3% | 77.1% |
| TV-style background voices | 78.6% | 78.6% | 77.1% | 68.6% | 67.1% |

Over the simulated phone line (300–3400 Hz, 8 kHz, μ-law, applied after the noise; 98 calls), word accuracy is:
- **Clean:** 75.7%
- **Ceiling fan:** 75.7% at 10 dB, 61.4% at 0 dB
- **Pressure cooker whistle:** 77.1% at 10 dB, 72.9% at 0 dB
- **TV-style voices:** 71.4% at 10 dB, 44.3% at 0 dB

**Read these numbers with care:**
- 14 clips from one speaker is indicative, not statistically strong.
- The noise and the phone line are synthetic.
- Some keyword phrases were added after looking at these same clips, so intent accuracy on them is optimistic. Fresh holdout sentences for a fair re-test are in `docs/HOLDOUT_SENTENCES.md`.
- The recordings themselves are not in the repository.

## Design decisions and limitations
**Decisions**
- **The LLM has no powers.** Groq only classifies and may draft a reply. It has no tools, and the state machine decides every action, so the zero-agency rule never depends on model behaviour. Safety-critical phrases (delegate, distress) are matched by keyword before the LLM is called.
- **Pre-written lines over generated ones.** Pack lines can be reviewed and cached. Generated replies are used only for questions the pack does not cover. If Groq fails, the current step's help line is repeated.
- **Taps decide progress, not speech.** Saying "done" never completes a step.
- **Calls and WhatsApp sit behind `place_call()` / `send_whatsapp()`**, so a real provider can replace `SimulatedTelephony` without touching the session logic.
- **Screen text is English, speech is in the family's language.** This keeps the demo readable for a mixed audience. `mom_text=family` switches Mom's overlays to Hindi.
- **Credits are protected:** one TTS lock, an on-disk audio cache, a hard live-call counter and a dry-run default on every script that can spend credits.

**Limitations**
- The phone, calls, WhatsApp messages and family members are **simulated**. The browser cannot see or guide a real phone.
- The **Android helper** in `android/` reads the screen and draws the ring, and has no permission to tap. It has **not been tested on a real device**.
- The real-microphone path, speaker playback and autoplay in a normal browser have had only limited manual testing. Automated tests use Chromium's fake audio device.
- All spoken lines are flagged `needs_review`. The **Marwadi pack is an unreviewed draft** and is not the demo default.
- The WebSocket has no authentication and accepts any origin. That is fine for a local prototype, but a deployment needs auth and per-phone connections.
- Four different questions on a risky screen count as repeat queries and reach the escalation threshold, even if the parent is engaged rather than stuck.

**Possible next steps**
- Test the Android helper on real devices.
- Add an AI step that matches task checkpoints to elements in the real accessibility tree.
- Run the holdout benchmark.
- Get native-speaker review of the packs.
- Add real telephony and WhatsApp providers behind the existing interfaces.

## Contributing
Issues and pull requests are welcome. Before opening a PR:
1. Keep all seed data synthetic: phone numbers in the `+91-90000-xxxxx` block, no real names, IDs or recordings. A test enforces the phone-number rule.
2. Never commit `.env`, voice recordings, embeddings or anything under `data/`.
3. Run `python -m pytest -q` in `backend/` and `npm run build` in `frontend/`.
4. New languages are added as a `languages/<id>.json` file. No code change should be needed.

## License
No license file is included, so the code is under default copyright by the author. Ask before reusing it.

## Acknowledgements
- [Gnani.ai](https://www.gnani.ai/) for the speech APIs (Prisma STT, Vachana voice cloning, Timbre TTS) and for hosting the challenge.
- [Groq](https://groq.com/) for the language-model inference.
- The project was built with AI pair-programming (Claude Code). The session-by-session specification it worked from is in `prompts/` and `CLAUDE.md`.
- All people, phone numbers, IDs and OTPs in this repository are fictional.
