# Session 1 of 6: Foundation and API clients

Follow CLAUDE.md Section 7.1: no blockers, no slowing down. Decide sensibly, note decisions in docs/PROGRESS.md, keep going. This session needs nothing from the user.

## GOAL
Create the project foundation so later sessions build features without touching setup.

## BUILD
1. Run `git init`. Create `.gitignore` BEFORE the first commit, covering everything in CLAUDE.md Section 7 "Never commit". Confirm with `git status` that `.env` is not tracked.
2. Fill in `.env.example` with variable names and empty values only (GNANI_API_KEY, GROQ_API_KEY, LIVE_APIS, credit limit). Do not change `.env` and never print its values.
3. Create `backend/` (FastAPI) and `frontend/` (React + TypeScript + Vite). The frontend only needs a placeholder page showing backend health.
4. One command that starts backend and frontend together (for example `scripts/dev.ps1`), plus a one-command test script.
5. Gnani client:
   - speech-to-text (follow CLAUDE.md Section 4.1, including the keyterms/speaker_names rule)
   - voice-clone embedding creation, cached to `data/speaker_embedding.json`
   - cloned-voice synthesis
   - Timbre fallback synthesis
   - ONE shared `asyncio.Lock` around every synthesis call
   - disk cache keyed by SHA-256 of text + model + voice/embedding
   - clear errors for 401, 402, 403 and 429, with backoff on 429
6. Groq client: model `openai/gpt-oss-120b`, JSON output, temperature 0, timeout, parsed JSON result.
7. The `LIVE_APIS` switch (default false). In mock mode, speech-to-text returns scripted text and synthesis returns a short generated WAV, with no network calls.
8. Language pack loader and validator. Create `languages/marwadi-hindi.json` and `languages/hindi.json` in the CLAUDE.md Section 5 format, with placeholder lines marked `"needs_review": true`. Session 2 defines the final line IDs.
9. `docs/API_CONTRACT.md` (start it, with the HTTP endpoints so far) and `docs/PROGRESS.md` (sections: Done, Decisions, How to run, Needs real testing, Notes for next session).

## DO NOT BUILD
Workflow logic, escalation, real UI screens. Make no live Gnani or Groq calls.

## DONE WHEN
- Backend and frontend start with one command and the page shows the backend is healthy.
- `pytest` passes, with tests proving: the TTS lock never allows two concurrent calls, a cache hit makes no API call, a broken language pack is rejected, and mock mode makes no network calls.
- No secret appears in git, logs or test output.

## FINISH
Update docs/PROGRESS.md, commit, and end with: `SESSION 1 COMPLETE. Next: start Session 2.`
